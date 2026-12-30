"""Offline checks for derived grammar, concordance and edition coordinates."""
import os
from pathlib import Path
import sqlite3
import unittest

import accuracy
import corpus


class GrammarTest(unittest.TestCase):
    def test_language_and_segments(self):
        explain = accuracy.grammar
        self.assertEqual(explain('oshb', 'HC/Vqw3ms'),
                         'Hebrew · conjunction + verb, qal, sequential imperfect (wayyiqtol), '
                         'third person, masculine, singular')
        self.assertEqual(explain('oshb', 'HR/Ncfsc/Sp1cs'),
                         'Hebrew · preposition + common noun, feminine, singular, construct '
                         '+ pronominal suffix, first person, common gender, singular')
        self.assertIn('Aramaic · verb, peal', explain('oshb', 'AVqp3ms'))
        self.assertIn('passive participle, masculine, singular, absolute', explain('oshb', 'HTd/Vqsmsa'))
        self.assertIn('infinitive construct', explain('oshb', 'HR/Vqc'))
        self.assertIn('demonstrative pronoun, masculine, singular', explain('oshb', 'HPdxms'))
        for raw in ('', 'H', 'HC/', 'XX', 'H?', 'HVqw', 'HVqw3mZ', 'HNcmsa/Bad'):
            self.assertFalse(explain('oshb', raw), raw)

    def test_greek_confidence_and_ambiguity(self):
        raw = 'verb aor ind mid/pass 3rd sg [low confidence]'
        self.assertEqual(accuracy.grammar('lxx', raw),
                         'verb, aorist, indicative, middle or passive, third person, singular [low confidence]')
        raw = 'participle perf ptc mid/pass neut nom/voc/acc sg [medium confidence]'
        self.assertEqual(accuracy.grammar('lxx', raw),
                         'participle, perfect, middle or passive, neuter, nominative or vocative or '
                         'accusative, singular [medium confidence]')
        self.assertEqual(accuracy.grammar('lxx', 'proper noun [medium confidence]'),
                         'proper noun [medium confidence]')
        self.assertEqual(accuracy.grammar('morphgnt', 'N- ----ASM-'), 'noun, accusative, masculine, singular')
        self.assertEqual(accuracy.grammar('swete', 'Proper name, Indeclinable'), 'Proper name, Indeclinable')
        self.assertFalse(accuracy.grammar('unknown', 'HNp'))

    def test_all_bundled_tags(self):
        for source, *_, raw, gloss, url in corpus.bundled():
            self.assertTrue(accuracy.grammar(source, raw), (source, raw))


class IndexTest(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.db.executescript(corpus.SCHEMA)
        self.db.executemany(corpus.INSERT, corpus.bundled())

    def add(self, source, book, chapter, verse, lemma=''):
        self.db.execute(corpus.INSERT, (source, book, chapter, verse, 1, 'test', lemma, '', '', ''))

    def lemmas(self, key, source='oshb', alias='t', exact=False):
        where, args = accuracy.lemma_filter(self.db, source, key, alias, exact)
        query = f'SELECT DISTINCT lemma FROM tokens {alias} WHERE source=? AND ' + where
        return {v for v, in self.db.execute(query, [source, *args])}

    def test_strong_prefixes_subentries_and_literal_search(self):
        for i, key in enumerate(['1254 a', 'b/1254 a', 'c/b/1254 a', 'l/1254 b', '125', '1255'], 1):
            self.add('oshb', 'Genesis', 1, i, key)
        self.assertEqual(self.lemmas('H1254'), {'1254 a', 'b/1254 a', 'c/b/1254 a', 'l/1254 b'})
        self.assertEqual(self.lemmas('h01254A', alias='n'), {'1254 a', 'b/1254 a', 'c/b/1254 a'})
        self.assertEqual(self.lemmas('c/b/1254 a', exact=True), {'c/b/1254 a'})
        self.assertEqual(self.lemmas('1254b'), {'l/1254 b'})
        self.assertEqual(self.lemmas('H3068'), {'3068', 'l/3068'})
        self.assertEqual(self.lemmas('33'), {'33+', '33'})
        self.assertEqual(self.lemmas('c/l'), {'c/l'})
        self.assertEqual(self.lemmas('125'), {'125'})
        self.assertFalse(self.lemmas('9999'))
        self.assertFalse(self.lemmas('G3068'))
        self.assertFalse(self.lemmas('3068', source='lxx'))
        self.assertEqual(self.lemmas('ἁρπαγμός', source='morphgnt'), {'ἁρπαγμός'})
        self.assertFalse(self.lemmas("3068' OR 1=1 --"))
        with self.assertRaises(ValueError):
            accuracy.lemma_filter(self.db, 'oshb', '3068', 'bad')

    def lookup(self, book, chapter, start, end=None, ids=('oshb', 'lxx'), numbering='hebrew'):
        where, args, meta = accuracy.passage(self.db, ids, book, chapter, start, end or start, numbering)
        rows = self.db.execute('SELECT DISTINCT source,book,chapter,verse FROM tokens t WHERE ' + where, args)
        return set(rows), meta

    def test_english_coordinates_with_gaps_and_lxx_split(self):
        self.add('oshb', 'Psalms', 46, 11)
        self.add('lxx', 'Psalms', 45, 11)
        rows, meta = self.lookup('Psalm', 46, 10, 11, numbering='english')
        self.assertEqual(rows, {('oshb', 'Psalms', 46, 11), ('lxx', 'Psalms', 45, 11)})
        self.assertEqual(meta['missing_verses'], {'oshb': [11], 'lxx': [11]})
        self.assertTrue(all(r['requested_start'] == 10 for r in meta['references']))
        self.add('lxx', 'Psalms', 114, 9)
        self.add('lxx', 'Psalms', 115, 1)
        _, meta = self.lookup('Psalms', 116, 9, 10, ids=['lxx'], numbering='english')
        self.assertEqual([r['requested_start'] for r in meta['references']], [9, 10])
        with self.assertRaises(ValueError):
            self.lookup('Psalms', 46, 12, numbering='english')

    def test_psalm_coordinates(self):
        self.add('oshb', 'Psalms', 23, 1)
        self.add('lxx', 'Psalms', 22, 1)
        self.add('lxx', 'Psalms', 23, 1)
        rows, meta = self.lookup(' Psalm ', 23, 1)
        self.assertEqual(rows, {('oshb', 'Psalms', 23, 1), ('lxx', 'Psalms', 22, 1)})
        self.assertFalse(meta['missing_verses'])
        self.assertIn('22:1', meta['warnings'][0])
        self.assertIn('unverified', meta['warnings'][0])
        rows, _ = self.lookup('Psalms', 23, 1, ids=['lxx'], numbering='source')
        self.assertEqual(rows, {('lxx', 'Psalms', 23, 1)})
        with self.assertRaises(ValueError):
            self.lookup('Psalms', 23, 1, numbering='guess')

    def test_merged_and_split_psalms(self):
        for ch, v in ((9, 22), (113, 9), (114, 9), (115, 1), (115, 6), (146, 11), (147, 1), (151, 1)):
            self.add('lxx', 'Psalms', ch, v)
        for ch, v, dest, verse in ((10, 1, 9, 22), (115, 1, 113, 9), (147, 12, 147, 1)):
            rows, _ = self.lookup('Psalms', ch, v)
            self.assertEqual(rows, {('lxx', 'Psalms', dest, verse)})
        for ch, v in ((9, 22), (114, 9), (151, 1)):
            self.assertFalse(self.lookup('Psalms', ch, v)[0])
        self.assertTrue(self.lookup('Psalms', 151, 1, numbering='source')[0])
        rows, meta = self.lookup('Psalms', 116, 9, 15, ids=['lxx'])
        self.assertEqual(len(rows), 3)
        self.assertEqual(meta['missing_verses'], {'lxx': [11, 12, 13, 14]})
        self.assertEqual([(r['chapter'], r['start'], r['requested_start']) for r in meta['references']],
                         [(114, 9, 9), (115, 1, 10)])

    def test_witness_discovery_respects_scope_and_range(self):
        alt = 'Joshua (Vaticanus B)'
        self.add('lxx', alt, 1, 1)
        rows, meta = self.lookup('Joshua', 1, 1)
        self.assertFalse(rows)
        self.assertEqual(meta['witnesses'], [alt])
        self.assertEqual(self.lookup(alt, 1, 1)[0], {('lxx', alt, 1, 1)})
        self.assertFalse(self.lookup('Joshua', 1, 1, ids=['oshb'])[1]['witnesses'])
        self.assertFalse(self.lookup('Joshua', 1, 2)[1]['witnesses'])
        _, meta = self.lookup('Judges', 6, 14, ids=['oshb', 'swete', 'lxx', 'morphgnt', 'bdb'])
        self.assertFalse(meta['missing_verses'])
        self.assertTrue(any('excerpt' in text for text in meta['warnings']))
        self.assertTrue(any('alignment' in text for text in meta['warnings']))


@unittest.skipUnless(os.getenv('BEREAN_TEST_DB'), 'Full read-only index not supplied')
class FullIndexTest(unittest.TestCase):
    def test_pinned_packs(self):
        path = Path(os.environ['BEREAN_TEST_DB']).resolve()
        db = sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)
        self.addCleanup(db.close)
        for source, raw in db.execute('SELECT DISTINCT source,morph FROM tokens'):
            self.assertTrue(accuracy.grammar(source, raw), (source, raw))
        for key, expected in [('H3068', 6521), ('1254', 54), ('1254a', 53), ('1254b', 1)]:
            where, args = accuracy.lemma_filter(db, 'oshb', key)
            count = db.execute("SELECT count(*) FROM tokens t WHERE source='oshb' AND " + where, args)
            self.assertEqual(count.fetchone()[0], expected)
        where, args, _ = accuracy.passage(db, ['oshb', 'lxx'], 'Psalms', 23, 1, 1)
        words = list(db.execute('SELECT source,chapter,surface FROM tokens t WHERE ' + where, args))
        self.assertIn(('lxx', 22, 'ποιμαίνει'), words)
        self.assertEqual({(s, c) for s, c, _ in words}, {('oshb', 23), ('lxx', 22)})
        _, _, meta = accuracy.passage(db, ['oshb', 'lxx'], 'Psalms', 116, 9, 15)
        self.assertEqual(meta['missing_verses'], {'lxx': [14]})


if __name__ == '__main__':
    unittest.main()
