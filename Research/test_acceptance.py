"""Read-only acceptance checks against the installed editions, with a fresh reader per test."""
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from contextlib import closing
from unittest.mock import patch

import server


@unittest.skipIf(server.REMOTE, 'Acceptance tests require a disposable local reader')
@unittest.skipUnless(os.getenv('BEREAN_TEST_DB') and os.getenv('EMMAUS_DB_SOURCE'),
                     'Supply BEREAN_TEST_DB and EMMAUS_DB_SOURCE for installed-edition tests')
class InstalledStudy(unittest.TestCase):
    def setUp(self):
        home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        index = Path(os.environ['BEREAN_TEST_DB']).resolve(strict=True)
        self.core = Path(os.environ['EMMAUS_DB_SOURCE']).resolve(strict=True)
        (home / 'library.db').symlink_to(index)
        for name in ('syntax.db', 'history.db'):
            path = index.with_name(name)
            if path.is_file():
                (home / name).symlink_to(path)
        self.enterContext(patch.object(server, 'HOME', home))
        self.enterContext(patch.dict(os.environ, BEREAN_HOME=str(home),
                                     EMMAUS_PACKS_DIR=str(self.core.with_name('packs'))))

    def reading(self, citation, passage):
        data = server.show_evidence([citation], passage=passage, sections=[
            dict(title=passage, kind='Observation', note='Read the wording in context.', refs=[1])])
        full = server.evidence_result(data).meta['fullStudy']
        self.assertEqual(full['shareInput']['passage'], passage)
        self.assertEqual(full['reading']['missing'], [])
        return full['reading']

    def test_psalm_46_command_and_numbering(self):
        result = server.research_passage('Psalm', 46, 1, 11, verse=10, word=1)
        self.assertEqual([(r['requested_verse'], r['verse']) for r in result['verses']],
                         [(v, v + 1) for v in range(1, 12)])
        word, = result['lexical']
        self.assertEqual((word['source'], word['verse'], word['surface'], word['morph']),
                         ('oshb', 11, 'הַרְפּ֣וּ', 'HVhv2mp'))
        for part in ('hiphil', 'imperative', 'second person', 'masculine', 'plural'):
            self.assertIn(part, word['grammar'])
        greek = server.study_passage('Psalms', 46, 10, sources=['lxx'], numbering='english')['tokens'][0]
        self.assertEqual((greek['chapter'], greek['verse'], greek['surface']), (45, 11, 'σχολάσατε'))
        self.assertTrue(server.verify_citation(greek['citation'])['verified'])
        native = server.study_passage('Psalms', 46, 10, sources=['oshb'], numbering='hebrew')['tokens']
        self.assertEqual(native[0]['english_verse'], 9)
        self.assertIn('מִלְחָמוֹת֮', [t['surface'] for t in native])
        reading = self.reading(word['citation'], 'Psalm 46:1–11')
        self.assertEqual([(v['verse'], v['native']) for v in reading['verses']],
                         [(v, v + 1) for v in range(1, 12)])
        command = reading['verses'][9]
        self.assertIn('Be still', command['body'])
        self.assertEqual(command['words'][0]['citation'], word['citation'])
        server.configure_sources('Custom', ['oshb', 'emmaus'], translation='HEB')
        hebrew = self.reading(word['citation'], 'Psalm 46:10')
        self.assertEqual(hebrew['translation'], 'HEB')
        self.assertTrue(hebrew['verses'][0]['body'].startswith(word['surface']))

    def test_psalm_46_audience(self):
        for author, phrase in [('John Calvin', 'enemies of the people of God'),
                               ('Charles Haddon Spurgeon', 'Sit down and wait in patience, ye believers!')]:
            with self.subTest(author=author):
                response = server.search_history(author=author, reference='Psalm 46:10',
                                                 commentary=True, exact_quote=phrase)
                row = next(r for r in response['results'] if phrase in r['excerpt'])
                self.assertEqual(row['author'], author)
                self.assertIn('Exact match', row['quote_check'])
                verified = server.verify_citation(row['citation'])
                self.assertTrue(verified['verified'])
                self.assertEqual(verified['entries'][0]['body'], row['excerpt'])
                self.assertTrue(row['url'].startswith('https://'))
                self.assertTrue(row['locator'])
        # Calcom09, printed p. 175 (PDF 184) uses BOTH descriptions, in different
        # sentences. The shorter curated witness contains only the first one.
        args = dict(author='Calvin', reference='Psalm 46:10', commentary=True)
        later = server.search_history(**args, exact_quote='enemies of the Church')
        row = next(r for r in later['results'] if r['origin'] == 'edition')
        self.assertIn('Exact match', row['quote_check'])
        self.assertIn('enemies of the Church', row['excerpt'])
        self.assertTrue(server.verify_citation(row['citation'])['verified'])
        miss = server.search_history(**args, exact_quote='turn his discourse to the enemies of the Church')
        self.assertTrue(miss['results'])
        for row in miss['results']:
            self.assertIn('Not found', row['quote_check'])

    def test_psalm_23_calvin(self):
        hits = server.search_history(author='Calvin', reference='Psalm 23:1',
                                     commentary=True, query='shepherd')['results']
        self.assertTrue(any(r['author'] == 'John Calvin' and 'similitude of a shepherd' in r['excerpt']
                            and 'Psalm 23:1' in r['references'] for r in hits))

    def test_spurgeon_alternative_keeps_author_and_reference(self):
        args = dict(query='Limitless Affection', author='Spurgeon', reference='John 3:16')
        self.assertEqual(server.search_history(**args)['status'], 'no_match')
        args['alternatives'] = ['Immeasurable Love']
        answer = server.search_history(**args)
        self.assertEqual(answer['matched_query'], 'Immeasurable Love')
        row, = answer['results']
        self.assertEqual((row['author'], row['title']), ('Charles Haddon Spurgeon', 'Immeasurable Love'))
        self.assertIn('June 7, 1885', row['context'])
        for change in (dict(author='Calvin'), dict(reference='1 John 3:16')):
            self.assertEqual(server.search_history(**(args | change))['status'], 'no_match')

    def test_luke_complete_translation_and_greek_from_one_citation(self):
        token = server.study_passage('Luke', 4, 3, sources=['morphgnt'])['tokens'][0]
        reading = self.reading(token['citation'], 'Luke 4:1-13')
        self.assertEqual(reading['translation'], 'BSB')
        self.assertEqual([r['verse'] for r in reading['verses']], list(range(1, 14)))
        with closing(sqlite3.connect(self.core.as_uri() + '?mode=ro', uri=True)) as db:
            expected = dict(db.execute("""SELECT verse,text FROM verses WHERE translation='BSB'
                                          AND book=42 AND chapter=4 AND verse BETWEEN 1 AND 13"""))
        with server.library() as db, server.study_scope():
            for row in reading['verses']:
                v = row['verse']
                self.assertEqual(row['native'], v)
                self.assertEqual(row['body'], expected[v])
                self.assertTrue(row['body'].strip())
                self.assertTrue(server.verify_citation(row['citation'])['verified'])
                greek = db.execute("""SELECT surface FROM tokens WHERE source='morphgnt'
                                      AND book='Luke' AND chapter=4 AND verse=? ORDER BY position""", (v,))
                self.assertTrue(row['words'])
                self.assertEqual([w['surface'] for w in row['words']], [t[0] for t in greek])
        self.assertEqual(reading['verses'][2]['words'][0]['citation'], token['citation'])

    def test_judges_distinct_witnesses(self):
        page = server.study_passage('Judges', 6, 14)
        self.assertIn('Judges (Vaticanus B)', page['witnesses'])
        lines = {s: [t for t in page['tokens'] if t['source'] == s] for s in ('oshb', 'lxx', 'swete')}
        alt = server.study_passage('Judges (Vaticanus B)', 6, 14, sources=['lxx'])['tokens']
        self.assertEqual(lines['oshb'][2]['strong'], '3068')
        self.assertEqual(lines['lxx'][1]['surface'], 'ἐπέβλεψεν')
        self.assertEqual(alt[1]['surface'], 'ἐπέστρεψεν')
        self.assertIn('Μαδιαμ', [t['surface'] for t in alt])
        self.assertNotIn('Μαδιαμ', [t['surface'] for t in lines['lxx']])
        self.assertEqual((len(lines['swete']), lines['swete'][0]['surface']), (6, 'ἐπέστρεψεν'))
        self.assertTrue(any('excerpt' in message for message in page['warnings']))
        self.assertNotEqual(alt[1]['citation'], lines['swete'][0]['citation'])
        self.assertTrue(server.verify_citation(alt[1]['citation'])['verified'])

    def test_other_books_and_commentators_beyond_the_opening(self):
        cases = [('Micah', 6, 8, 13, 'מִשְׁפָּט֙', 'John Gill', 'to exercise public judgment'),
                 ('James', 1, 5, 7, 'αἰτείτω', 'Matthew Henry', 'To be wise in trying times')]
        for book, chapter, verse, position, form, author, phrase in cases:
            with self.subTest(book=book, author=author):
                result = server.research_passage(book, chapter, verse, word=position)
                self.assertEqual(result['lexical'][0]['surface'], form)
                answer = server.search_history(author=author, reference=f'{book} {chapter}:{verse}',
                                               commentary=True, query=phrase, exact_quote=phrase)
                hit, = answer['results']
                self.assertEqual(hit['author'], author)
                self.assertIn(phrase, hit['excerpt'])
                self.assertIn('Exact match', hit['quote_check'])
                self.assertEqual(hit['quote_scope'], 'complete installed entry')
                self.assertGreater(hit['excerpt_start'] + hit['excerpt'].index(phrase), 520)
                verified = server.verify_citation(hit['citation'])
                self.assertTrue(verified['verified'])
                self.assertEqual(verified['entries'][0]['body'], hit['excerpt'])

    def test_chapter_and_entry_scope(self):
        for author, ref, work in [('Spurgeon','Psalm 121:6','treasury'),
                                  ('Calvin','Psalm 23:3','john-calvin'),
                                  ('Keil','Genesis 1:1','keil-delitzsch')]:
            hits = server.search_history(author=author, reference=ref, commentary=True)['results']
            row = next(hit for hit in hits if hit.get('work') == work)
            self.assertTrue(server.verify_citation(row['citation'])['verified'])
            if work == 'treasury':
                self.assertIn('whole psalm', row['locator'])

    def test_history_rechecks_exclusions(self):
        args = dict(author='Matthew Henry', reference='James 1:5', commentary=True)
        citation = server.search_history(**args)['results'][0]['citation']
        self.assertTrue(server.verify_citation(citation)['verified'])
        server.configure_sources('Custom', ['emmaus'], commentators={'matthew-henry': 'excluded'})
        self.assertFalse(server.verify_citation(citation)['verified'])
        self.assertFalse(server.search_history(**args)['results'])
