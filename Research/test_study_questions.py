"""Check editorial prompts against the same edition records the reader can open."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import server
import study_questions


class StudyQuestions(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        for mock in (patch.object(server, 'HOME', self.home),
                     patch.dict(os.environ, EMMAUS_DB_SOURCE=str(self.home / 'missing.db'),
                                EMMAUS_PACKS_DIR='')):
            mock.start()
            self.addCleanup(mock.stop)

    def prompts(self, *args):
        with server.study_scope():
            prompts = study_questions.questions(server, *args)
            self.assertLessEqual(len(prompts), 3)
            for q in prompts:
                self.assertEqual(q['kind'], 'editorial')
                self.assertTrue(q['question'].endswith('?') and q['weigh'])
                first, second = q['alternatives']
                self.assertNotEqual(first['reading'], second['reading'])
                self.assertEqual(set(q['citations']), set(first['citations'] + second['citations']))
                for alt in q['alternatives']:
                    self.assertTrue(alt['reason'] and alt['citations'])
                for key in q['citations']:
                    self.assertTrue(server.verify_citation(key)['verified'], key)
            return prompts

    def test_one_verse_focus(self):
        phil, = self.prompts('Philippians', 2, 6)
        for alt in phil['alternatives']:
            self.assertTrue(any('|2|6|7|' in key for key in alt['citations']))
        judges, = self.prompts('Judges', 6, 1, 16)
        self.assertEqual(judges['verse'], 14)
        self.assertTrue(all(key.startswith('oshb|Judges|6|14|') for key in judges['citations']))
        focused = server.research_passage('Judges', 6, 12, 16, verse=14)
        self.assertEqual(focused['questions'], [judges])
        self.assertEqual(server.research_passage('Judges', 6, 12, 16, verse=15)['questions'], [])

    def test_permissions_and_missing_coverage(self):
        self.assertEqual(self.prompts('Luke', 4, 1, 13), [])
        server.configure_sources('Custom', ['oshb', 'morphgnt'], levels={'morphgnt': 'request'})
        self.assertEqual(self.prompts('Philippians', 2, 6), [])
        server.configure_sources('Custom', ['lxx'])
        self.assertEqual(self.prompts('Judges', 6, 14), [])

    def test_changed_record_suppresses_reading(self):
        page = server.study_passage('Philippians', 2, 6)
        word = next(t for t in page['tokens'] if t['position'] == 7)
        word['lemma'] = 'changed'
        with patch.object(server, 'study_passage', return_value=page):
            self.assertEqual(self.prompts('Philippians', 2, 6), [])

    def test_general_question_needs_two_shared_terms(self):
        q, = self.prompts('Luke', 2, 1, 20)
        records = [server.verify_citation(key)['tokens'][0] for key in q['citations']]
        self.assertEqual(len({r['verse'] for r in records}), 2)
        self.assertEqual(len({r['lemma'] for r in records}), 2)
        self.assertEqual(self.prompts('Luke', 2, 1), [])

    @unittest.skipUnless(os.getenv('BEREAN_TEST_DB'), 'Full edition required')
    def test_installed_editions(self):
        (self.home / 'library.db').symlink_to(Path(os.environ['BEREAN_TEST_DB']).resolve())
        luke = self.prompts('Luke', 4, 1, 13)
        self.assertEqual([q['verse'] for q in luke], [3, 6, 13])
        for q, positions in zip(luke, [{6, 8, 11}, {5, 18, 23}, {7, 10, 11}]):
            self.assertTrue(positions <= {int(key.split('|')[4]) for key in q['citations']})
            self.assertEqual([q], self.prompts('Luke', 4, q['verse']))
        deut = self.prompts('Deuteronomy', 8, 2, 5)
        self.assertEqual([q['verse'] for q in deut], [2, 3])
        self.assertTrue(all(key.startswith('oshb|') for q in deut for key in q['citations']))
