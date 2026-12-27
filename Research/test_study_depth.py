"""Evidence attached at presentation time must survive independent verification."""
from contextlib import closing
from copy import deepcopy
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
import zlib

import server
import study_depth
from test_emmaus import SCHEMA


class DepthTests(unittest.TestCase):
    def setUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.home = Path(home.name)
        self.path = self.home / 'bible.db'
        for mock in (patch.object(server, 'HOME', self.home),
                     patch.dict(os.environ, EMMAUS_DB_SOURCE=str(self.path), EMMAUS_PACKS_DIR='')):
            mock.start()
            self.addCleanup(mock.stop)

    def token(self, book, chapter, verse, key, source='morphgnt'):
        return next(t for t in server.study_passage(book, chapter, verse)['tokens']
                    if t['source'] == source and (t.get('strong') or t['lemma']) == key)

    def show(self, tokens, note, kind='Grammar', repeat=False):
        ids = [t['citation'] for t in tokens]
        group = dict(title='Study', kind=kind, note=note, refs=list(range(1, len(ids) + 1)))
        groups = [group] * (2 if repeat else 1)
        original = deepcopy(groups)
        result = server.show_evidence(ids, sections=groups)
        self.assertEqual(groups, original)
        rows = result['entries']
        self.assertEqual([r['number'] for r in rows], list(range(1, len(rows) + 1)))
        self.assertEqual(len(rows), len({r['citation'] for r in rows}))
        self.assertEqual([r['citation'] for r in rows[:len(ids)]], ids)
        with server.study_scope():
            for row in rows:
                self.assertTrue(server.verify_citation(row['citation'])['verified'])
        return result

    def test_matching_verse_and_sense(self):
        word = self.token('Philippians', 2, 6, 'ὑπάρχω')
        other = self.token('Philippians', 2, 7, 'δοῦλος')
        result = self.show([other, word], 'ὑπάρχων is a participle.', 'Observation', repeat=True)
        senses = [r for r in result['entries'] if r['source'] == 'abbott-smith']
        self.assertEqual([r['lemma'] for r in senses], ['ὑπάρχω'])
        self.assertIn('Phl 2:6', senses[0]['text'])
        for section in result['sections']:
            self.assertIn(senses[0]['number'], section['refs'])
            self.assertIn('Philippians 2:6', section['coverage'])
            self.assertNotIn('2:7', section['coverage'])

    def test_hebrew_and_greek_same_verse(self):
        heb = self.token('Judges', 6, 14, '3467', 'oshb')
        grk = self.token('Judges', 6, 14, 'πορεύομαι', 'lxx')
        # Minimal offline syntax fixture. The release test uses the installed text.
        with closing(sqlite3.connect(self.home / 'syntax.db')) as db, db:
            db.execute('CREATE TABLE readings(book,chapter,verse,file,content)')
            data = [dict(word=8, form=heb['surface'], clauses=[], role='verb')]
            db.execute('INSERT INTO readings VALUES (?,?,?,?,?)', (
                'Judges', 6, 14, '07-Jdg-006-lowfat.xml', zlib.compress(json.dumps(data).encode())))
        result = self.show([heb], 'The Hiphil verb has a second-person suffix.')
        self.assertIn('3467', [r['lemma'] for r in result['entries'] if r['source'] == 'bdb'])
        self.assertEqual([r['locator'] for r in result['entries'] if r['source'] == 'macula'],
                         ['Judges 6:14'])
        result = self.show([grk], 'πορεύου is imperative.')
        self.assertNotIn('macula', {r['source'] for r in result['entries']})
        server.configure_sources('Custom', ['oshb', 'macula', 'bdb'],
                                 levels={'macula': 'request', 'bdb': 'request'})
        with patch.object(server, 'lookup_lexicon', side_effect=AssertionError), \
             patch.object(server, 'syntax_study', side_effect=AssertionError):
            result = self.show([heb], 'The Hiphil verb is second person.')
        self.assertEqual({r['source'] for r in result['entries']}, {'oshb'})
        self.assertIn('lexicon', result['sections'][0]['coverage'])

    def test_preferences_and_verse_for_commentary(self):
        with closing(sqlite3.connect(self.path)) as db:
            db.executescript(SCHEMA + """
                INSERT INTO books VALUES(50,'Philippians','Phil','Phil',4);
                INSERT INTO commentaries VALUES (3,'tyndale',50,2,7,7,'excluded'),
                    (4,'geneva',50,2,7,7,'permitted'), (5,'geneva',50,2,6,6,'other verse');
            """)
        word = self.token('Philippians', 2, 7, 'κενόω')
        args = ([word], 'The emptying is explained by taking the form of a servant.', 'Interpretation')
        self.assertFalse(any(r.get('work') for r in self.show(*args)['entries']))
        server.configure_sources('Custom', ['morphgnt', 'emmaus'], collections={'commentary': 'primary'},
                                 commentators={'tyndale': 'excluded'})
        result = self.show(*args)
        self.assertEqual([r['body'] for r in result['entries'] if r.get('work')], ['permitted'])

    def test_limits_and_unverified_candidates(self):
        token = self.token('Philippians', 2, 7, 'κενόω')
        for guard in (patch.object(study_depth, 'MAX_RECORDS', 1),
                      patch.object(study_depth, 'MAX_EXTRA_BYTES', 1),
                      patch.object(server, 'verify_citation', return_value={'verified': False})):
            rows = [dict(token, number=1)]
            groups = [dict(title='Study', kind='Grammar', note='An aorist verb.', refs=[1])]
            with guard, server.study_scope():
                study_depth.enrich(server, rows, groups)
            self.assertEqual(len(rows), 1)
            self.assertIn('lexicon', groups[0]['coverage'])

    @unittest.skipUnless(os.getenv('BEREAN_TEST_DB') and os.getenv('BEREAN_TEST_SYNTAX'),
                         'Full text and syntax installation required')
    def test_release(self):
        for file, var in [('library.db', 'BEREAN_TEST_DB'), ('syntax.db', 'BEREAN_TEST_SYNTAX')]:
            (self.home / file).symlink_to(Path(os.environ[var]).resolve())
        for book, ch, v, source, key in [
                ('Luke', 4, 2, 'morphgnt', 'πειράζω'),
                ('Philippians', 2, 6, 'morphgnt', 'ἁρπαγμός'),
                ('Judges', 6, 14, 'oshb', '3467'),
                ('Deuteronomy', 8, 3, 'oshb', '3899')]:
            with self.subTest(book=book):
                word = self.token(book, ch, v, key, source)
                rows = self.show([word], f"Examine the meaning of {word['surface']}.")['entries']
                dictionary = 'bdb' if source == 'oshb' else 'abbott-smith'
                self.assertIn(key, [r['lemma'] for r in rows if r['source'] == dictionary])
                self.assertIn(f'{book} {ch}:{v}', [r['locator'] for r in rows if r['source'] == 'macula'])
                if book == 'Luke':
                    self.assertIn('Lk 4:2', next(r['text'] for r in rows if r['source'] == dictionary))
