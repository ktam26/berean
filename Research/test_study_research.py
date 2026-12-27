"""Study the bundled samples offline and exercise installed editions in release CI."""
from contextlib import closing
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import server
from test_emmaus import SCHEMA


def citations(value):
    if isinstance(value, dict):
        for key, item in value.items():
            if key == 'citation':
                yield item
            else:
                yield from citations(item)
    elif isinstance(value, list):
        for item in value:
            yield from citations(item)


class StudyResearch(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.release = os.getenv('EMMAUS_DB_SOURCE')
        self.path = self.home / 'bible.db'
        for mock in (patch.object(server, 'HOME', self.home),
                     patch.dict(os.environ, EMMAUS_DB_SOURCE=str(self.path), EMMAUS_PACKS_DIR='')):
            mock.start()
            self.addCleanup(mock.stop)

    def check_ids(self, study):
        ids = set(citations(study))
        self.assertTrue(ids)
        with server.study_scope():
            for key in ids:
                self.assertTrue(server.verify_citation(key)['verified'], key)

    def test_word_focus(self):
        result = server.research_passage('Philippians', 2, 5, 11, verse=6, word=7)
        self.assertEqual(len(result['verses']), 7)
        term, = result['lexical']
        self.assertEqual(term['lemma'], 'ἁρπαγμός')
        self.assertEqual(term['entries'][0]['source'], 'abbott-smith')
        self.check_ids(result)
        for verse, word in [(None, 7), (6, 0), (6, 99), (12, None)]:
            with self.assertRaises(ValueError):
                server.research_passage('Philippians', 2, 5, 11, verse=verse, word=word)

    def test_hebrew_pagination(self):
        result = server.research_passage('Judges', 6, 1, 16, verse=14, word=8)
        self.assertEqual(result['passage']['source'], 'oshb')
        self.assertEqual(result['verses'][-1]['verse'], 16)
        term, = result['lexical']
        self.assertEqual(term['strong'], '3467')
        self.assertTrue(any(r['position'] == 5 and 'imperative' in r['grammar']
                            for r in result['grammar_landmarks']))
        self.assertEqual(term['entries'][0]['source'], 'bdb')
        self.check_ids(result)

    def test_automatic_permissions(self):
        with closing(sqlite3.connect(self.path)) as db:
            db.executescript(SCHEMA + """
                INSERT INTO books VALUES(50,'Philippians','Phil','Phil',4);
                INSERT INTO cross_refs VALUES(50,2,6,50,2,7,7,1);
                INSERT INTO commentaries VALUES (3,'tyndale',50,2,6,7,'excluded text'),
                                                (4,'geneva',50,2,6,7,'permitted text');
            """)
        args = ('Philippians', 2, 6)
        study = server.research_passage(*args)
        self.assertFalse(study['commentary'])
        self.assertIn('μορφή', study['parallels'][0]['shared'])
        self.check_ids(study)
        enabled = ['emmaus', 'morphgnt', 'abbott-smith']
        server.configure_sources('Custom', enabled, levels={'abbott-smith': 'request'},
                                 collections={'commentary': 'primary', 'cross_refs': 'excluded'},
                                 commentators={'tyndale': 'request'})
        study = server.research_passage(*args)
        self.assertFalse(study['cross_references'] or study['parallels'])
        self.assertEqual([r['work'] for r in study['commentary']], ['geneva'])
        self.assertFalse(any(r['entries'] for r in study['lexical']))
        self.check_ids(study)
        server.configure_sources('Custom', enabled, levels={'emmaus': 'request'})
        study = server.research_passage(*args)
        self.assertFalse(study['commentary'])

    def test_missing_coverage(self):
        result = server.research_passage('Luke', 4, 1, 13)
        self.assertFalse(list(citations(result)))
        self.assertTrue(result['limitations'])

    @unittest.skipUnless(os.getenv('BEREAN_TEST_DB') and os.getenv('EMMAUS_DB_SOURCE'), 'Full edition required')
    def test_luke_four(self):
        db = Path(os.environ['BEREAN_TEST_DB']).resolve()
        (self.home / 'library.db').symlink_to(db)
        self.path.symlink_to(Path(self.release).resolve())
        syntax = db.parent / 'syntax.db'
        if syntax.is_file():
            (self.home / 'syntax.db').symlink_to(syntax)
        result = server.research_passage('Luke', 4, 1, 13, verse=4)
        self.assertEqual(result['passage']['words'], 203)
        self.assertTrue(any(r['right']['book'] == 'Deuteronomy' and 'ἄρτος' in r['shared']
                            for r in result['parallels']))
        if syntax.is_file():
            self.assertEqual(result['syntax'][0]['locator'], 'Luke 4:4')
        self.check_ids(result)
