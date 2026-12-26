"""Offline corpus checks. Run with python3 -m unittest test_corpus in Research."""
from contextlib import closing
import os
import hashlib
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import corpus


class CorpusTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / 'library.db'
        self.counts = corpus.build(self.path)

    def rows(self, sql):
        with closing(sqlite3.connect(self.path)) as db:
            return db.execute(sql).fetchall()

    def test_offline_coverage(self):
        self.assertEqual(self.counts, dict(lxx=1064, oshb=679, morphgnt=1280, swete=25))
        self.assertEqual(corpus.build(self.path), self.counts)
        self.assertEqual(self.rows('SELECT source, book, count(distinct verse) FROM tokens '
                                   'GROUP BY source,book ORDER BY source,book'), [
            ('lxx', 'Judges', 40), ('morphgnt', 'Luke', 52), ('morphgnt', 'Philippians', 30),
            ('oshb', 'Judges', 40), ('swete', 'Judges', 5)])
        self.assertEqual(self.rows('SELECT 1 FROM tokens GROUP BY source,book,chapter,verse '
                                   'HAVING min(position)<>1 OR max(position)<>count(*)'), [])
        self.assertEqual(self.rows('PRAGMA foreign_key_check'), [])

    def test_readings(self):
        self.assertEqual(self.rows("SELECT source,surface,lemma FROM tokens WHERE book='Judges' "
                                   "AND verse=14 AND (source='lxx' AND position=2 OR "
                                   "source='swete' AND position=1 OR source='oshb' AND position=3) "
                                   "ORDER BY source"), [
            ('lxx', 'ἐπέβλεψεν', 'ἐπιβλέπω'), ('oshb', 'יְהוָ֔ה', '3068'),
            ('swete', 'ἐπέστρεψεν', 'ἐπιστρέφω')])
        self.assertEqual(self.rows("SELECT surface,lemma,morph FROM tokens WHERE book='Philippians' "
                                   "AND verse=7 AND position=3"), [('ἐκένωσεν', 'κενόω', 'V- 3AAI-S--')])
        self.assertEqual(self.rows("SELECT surface FROM tokens WHERE lemma='κατάλυμα' AND verse=7"),
                         [('καταλύματι',)])

    def test_namespaced_osis(self):
        data = ('<osis xmlns="urn:example"><verse osisID="Judg.6.4"><w lemma="935">יבאו</w>'
                '<note><rdg><w lemma="c/935">וּ/בָ֤אוּ</w></rdg></note></verse></osis>')
        rows = list(corpus.parse_oshb(data, 'wlc/Judg.xml'))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][1:7], ('Judges', 6, 4, 1, 'יבאו', '935'))

    def test_decode(self):
        self.assertEqual(corpus.decode_morph('N- ----ASM-'), 'noun, accusative, masculine, singular')
        self.assertEqual(corpus.decode_morph('V- 3AAI-S--'), 'verb, aorist, active, indicative, third person, singular')
        for bad in ('', 'V- 3AZI-S--', 'HNp'):
            self.assertFalse(corpus.decode_morph(bad))

    def test_pack_checksums_and_pins(self):
        for name in ('morphgnt', 'oshb', 'lxx'):
            items = corpus.manifest(name)
            self.assertEqual(len(items), {'morphgnt': 27, 'oshb': 39, 'lxx': 59}[name])
            self.assertTrue(all(len(item['sha256']) == 64 for item in items))
            self.assertTrue(all(corpus.REVISIONS[name] in url for url, in self.rows(
                f"SELECT url FROM tokens WHERE source='{name}'")))
        self.assertEqual(self.rows('SELECT count(*) FROM packs WHERE scope="sample"'), [(4,)])

    def test_bad_pack_leaves_current_file_intact(self):
        before = self.path.read_bytes()
        with patch.object(corpus, 'fetch', return_value=b'broken'):
            with self.assertRaisesRegex(ValueError, 'checksum'):
                corpus.build(self.path, ['morphgnt'])
        self.assertEqual(self.path.read_bytes(), before)

    def test_interrupted_multi_pack_update(self):
        before = hashlib.sha256(self.path.read_bytes()).hexdigest()
        with patch.object(corpus, 'payload', side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                corpus.build(self.path, ['oshb', 'morphgnt'])
        self.assertEqual(hashlib.sha256(self.path.read_bytes()).hexdigest(), before)

    @unittest.skipUnless(os.getenv('BEREAN_TEST_CACHE'), 'Full pack cache not supplied')
    def test_full_import(self):
        with patch.object(corpus, 'fetch', side_effect=AssertionError('unexpected download')):
            counts = corpus.build(self.path, ['morphgnt', 'oshb', 'lxx'], os.environ['BEREAN_TEST_CACHE'])
        for pack in corpus.REPOS:
            self.assertEqual(counts[pack], sum(e['tokens'] for e in corpus.manifest(pack)))
        self.assertEqual(self.rows("SELECT book,chapter,verse,position,surface,morph FROM tokens "
                                   "WHERE source='morphgnt' AND lemma='ἁρπαγμός'"),
                         [('Philippians', 2, 6, 7, 'ἁρπαγμὸν', 'N- ----ASM-')])
        self.assertEqual(self.rows('SELECT count(*) FROM morphology'), [(602,)])
        self.assertEqual(self.rows("SELECT count(distinct book) FROM tokens WHERE source='oshb'"), [(39,)])
        self.assertEqual(self.rows("SELECT count(distinct book) FROM tokens WHERE source='lxx'"), [(59,)])

        # Audit every indexed Greek NT record against the seven original columns,
        # without calling the production parser to generate the expected row.
        cache = Path(os.environ['BEREAN_TEST_CACHE']) / 'morphgnt'
        with closing(sqlite3.connect(self.path)) as db:
            for item in corpus.manifest('morphgnt'):
                lines = (cache / item['path']).read_text('utf-8').splitlines()
                rows = db.execute("SELECT chapter,verse,position,surface,lemma,morph,url FROM tokens "
                                  "WHERE source='morphgnt' AND book=? ORDER BY chapter,verse,position",
                                  (item['book'],)).fetchall()
                self.assertEqual(len(rows), len(lines))
                previous, position = None, 0
                for number, (record, line) in enumerate(zip(rows, lines), 1):
                    ref, pos, tag, _, word, _, lemma = line.split()
                    position = 1 if previous != ref else position + 1
                    previous = ref
                    expected = (int(ref[2:4]), int(ref[4:]), position, word, lemma, pos + ' ' + tag)
                    self.assertEqual(record[:-1], expected)
                    self.assertTrue(record[-1].endswith(f"/{item['path']}#L{number}"))


if __name__ == '__main__':
    unittest.main()
