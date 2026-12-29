import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unicodedata import normalize
import unittest
from unittest.mock import patch

import lexicon as lex


class LexiconTests(unittest.TestCase):
    def test_sources_and_verification(self):
        rows = lex.lookup(normalize('NFD', 'ἁρπαγμός'))
        self.assertEqual(['1.', '2.'], [r['sense'] for r in rows])
        self.assertIn('the act of seizing', rows[0]['text'])
        self.assertIn('a thing seized', rows[1]['text'])
        for row in rows:
            self.assertEqual(row['entry'], 'ἁρπαγμός|G725')
            self.assertEqual(row['page'], '60')
            self.assertIn('Phl 2:6', row['text'])
            self.assertEqual(row, lex.verify(row['citation']))
            self.assertIsNone(lex.verify(row['citation'] + 'x'))
        for missing in ('ἁρπαγμὸν', 'αρπαγμος', "' OR 1=1 --", 'α' * 129):
            self.assertEqual(lex.lookup(missing), [])

    def test_offline_copy_and_starter_parity(self):
        examples = ['ἡγέομαι', 'ἁρπαγμός', 'μορφή', 'πατήρ', 'ἐν', 'ἐπιστρέφω', 'ἐπιβλέπω']
        original = [lex.lookup(lemma) for lemma in examples]
        with TemporaryDirectory() as folder, patch.object(lex, 'PACK', Path(folder) / 'sample.sqlite'):
            self.assertFalse(lex.status()['full'])
            self.assertEqual(lex.status()['entries'], 77)
            self.assertTrue(all(original))
            self.assertEqual(original, [lex.lookup(lemma) for lemma in examples])
            with closing(sqlite3.connect(':memory:')) as db:
                self.assertEqual(lex.copy_to(db), 114)
                self.assertEqual(lex.copy_to(db), 114)
                db.row_factory = sqlite3.Row
                rows = db.execute("SELECT * FROM lexicon WHERE lemma='ἁρπαγμός' ORDER BY rowid")
                self.assertEqual(original[1], [dict(r) for r in rows])

    def test_rejected_update_keeps_previous_installation(self):
        with TemporaryDirectory() as folder, patch.object(lex, 'PACK', Path(folder) / 'previous.sqlite'):
            lex.PACK.write_bytes(b'prior contents')
            with self.assertRaises(ValueError):
                lex.install(b'broken')
            self.assertEqual(lex.PACK.read_bytes(), b'prior contents')


class BDBTests(unittest.TestCase):
    def test_hebrew_outline_mapping(self):
        import bdb_lexicon as bdb
        samples = [bdb.lookup(k) for k in ['3068', 'c/4397', 'H6437']]
        with TemporaryDirectory() as folder, patch.object(bdb, 'PACK', Path(folder) / 'sample.sqlite'):
            self.assertEqual(bdb.status()['senses'], 13)
            for rows, key, text in zip(samples, ['3068', 'c/4397', 'H6437'],
                                       ['Yahweh', 'messenger', 'turn']):
                self.assertEqual(rows, bdb.lookup(key))
                self.assertIn(text, rows[0]['text'])
                self.assertEqual(bdb.verify(rows[0]['citation']), rows[0])
                self.assertIsNone(bdb.verify(rows[0]['citation'] + 'x'))
            self.assertEqual(bdb.lookup('30 68'), [])
            self.assertEqual(bdb.lookup('3068b'), [])
            with closing(sqlite3.connect(':memory:')) as db:
                bdb.copy_to(db)
                self.assertEqual(db.execute('SELECT count(*) FROM lexicon').fetchone()[0], 13)

    def test_bdb_part_verification(self):
        import bdb_detail as detail
        with TemporaryDirectory() as temp:
            path=Path(temp)/'details.db'
            with closing(sqlite3.connect(path)) as db, db:
                db.execute('CREATE TABLE detail (entry TEXT,part INTEGER,total INTEGER,body TEXT)')
                db.execute('CREATE TABLE candidates (lemma TEXT,entry TEXT,rank INTEGER)')
                db.execute("INSERT INTO candidates VALUES('3467','BDB20',1)")
                db.executemany('INSERT INTO detail VALUES (?,?,?,?)',
                               [('BDB20',1,2,'one'),('BDB20',2,2,'two')])
            self.assertEqual(detail.strong_keys('H3068_H3069_H1961'),['1961','3068','3069'])
            self.assertEqual(detail.headword('[יָשַׁע] verb'),'ישע')
            self.assertEqual(detail.headword('I. פָּנָה 135 vb.'),'פנה')
            row,=detail.lookup(path,'3467',1,1)
            self.assertEqual(row['text'],'two')
            self.assertEqual(detail.lookup(path,'3467a'),[])
            self.assertEqual(detail.verify(path,row['citation']),row)
            self.assertIsNone(detail.verify(path,row['citation']+'x'))
            self.assertIsNone(detail.verify(path,row['citation'].replace(':2:',':1:')))
            parts=list(detail.chunks('<h1>omit</h1><div class="navigation">next</div><b>word</b> '*900))
            self.assertGreater(len(parts),1)
            self.assertEqual(' '.join(parts).split(),['word']*900)
