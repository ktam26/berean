import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import server, syntax_data, install_emmaus


class Research(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home=Path(tmp.name)
        home=patch.object(server,'HOME',self.home)
        home.start()
        self.addCleanup(home.stop)
        self.source=Path(os.environ.get('BEREAN_TEST_DB','')).resolve()
        if self.source.is_file():
            (self.home/'library.db').symlink_to(self.source)
            if (self.source.parent/'syntax.db').is_file():
                (self.home/'syntax.db').symlink_to(self.source.parent/'syntax.db')

    def test_concordance(self):
        result=server.concordance('morphgnt',book='Philippians',chapter=2,
            features=['noun','accusative'],lemma='ἁρπαγμός',near_lemma='ἡγέομαι',direction='after')
        self.assertEqual(result['matches'],1)
        self.assertEqual(result['distribution'],{'Philippians':1})
        self.assertEqual(result['tokens'][0]['position'],7)
        self.assertEqual(server.concordance('morphgnt',book='Philippians',chapter=2,lemma='ἁρπαγμός',
                                         near_lemma='ἡγέομαι',direction='before')['matches'],0)
        self.assertEqual(server.concordance('morphgnt',features=['noun'],surface='ἁρπαγμὸν')['matches'],1)
        self.assertEqual(server.concordance('morphgnt',lemma="' OR 1=1 --")['matches'],0)
        with self.assertRaises(ValueError):
            server.concordance('oshb',lemma='3068',direction='wrong')

    def test_limits_and_permissions(self):
        server.configure_sources('Custom',['morphgnt'])
        self.assertFalse(server.emmaus_study('translations')['tokens'])
        self.assertFalse(server.verify_citation('emmaus:invalid')['verified'])
        self.assertFalse(server.verify_citation('macula:invalid')['verified'])
        for call in [lambda:server.concordance('oshb',lemma='853'),
                     lambda:server.study_context('lxx','Judges',6,14),
                     lambda:server.study_context('morphgnt','Luke',4,1,30),
                     lambda:server.syntax_study('Judges',6,14),
                     lambda:server.compare_readings('Luke',4,4),
                     lambda:server.compare_passages({}, {})]:
            with self.assertRaises(ValueError): call()

    def test_pins(self):
        self.assertEqual(len(install_emmaus.PACKS),38)
        self.assertEqual(len(syntax_data.FILES),956)
        (self.home/'bible.db').write_bytes(b'wrong')
        with self.assertRaises(ValueError): install_emmaus.install(self.home,'bible.db')
        with self.assertRaises(ValueError): list(syntax_data.parse('18-philemon.xml',b'bad'))
        self.assertEqual((self.home/'bible.db').read_bytes(),b'wrong')

    @unittest.skipUnless(os.environ.get('BEREAN_TEST_DB'),'Full edition required')
    def test_release(self):
        ps=server.study_passage('Psalms',23,1)
        self.assertEqual({(t['source'],t['chapter'],t['requested_chapter']) for t in ps['tokens']},
                         {('lxx',22,23),('oshb',23,23)})
        ps=server.study_passage('Psalms',116,9,11)
        self.assertEqual({(t['chapter'],t['verse'],t['requested_verse']) for t in ps['tokens'] if t['source']=='lxx'},
                         {(114,9,9),(115,1,10),(115,2,11)})
        self.assertEqual(server.study_passage('John',7,52,53)['missing_verses'],{'morphgnt':[53]})
        self.assertEqual(server.search_lemma('853','oshb',exact=True)['matches'],8730)
        matches=server.search_lemma('H853','oshb')['matches']
        self.assertGreaterEqual(matches,10961)
        self.assertEqual(matches,server.concordance('oshb',lemma='853')['matches'])
        self.assertEqual(server.search_lemma('3068','oshb')['matches'],6521)
        self.assertIn('Judges (Vaticanus B)',server.study_passage('Judges',6,14)['witnesses'])
        for source in ('oshb','lxx'):
            words=server.study_passage('Judges',6,14,sources=[source])['tokens']
            self.assertTrue(words and all(t['grammar'] for t in words))
        context=server.study_context('morphgnt','Luke',4,1,13)
        self.assertEqual(context['passage']['words'],203)
        self.assertGreater(context['verbal_total'],0)
        self.assertTrue(context['repeated_lemmas'])
        def ref(source,book,chapter,start):
            return dict(source=source,book=book,chapter=chapter,start=start)
        shared=server.compare_passages(ref('morphgnt','Luke',4,4),ref('lxx','Deuteronomy',8,3))
        self.assertIn('ἄρτος',[row['lemma'] for row in shared['shared']])
        with self.assertRaises(ValueError):
            server.compare_passages(ref('morphgnt','Luke',4,4),ref('oshb','Deuteronomy',8,3))

    @unittest.skipUnless(os.getenv('EMMAUS_DB_SOURCE') and os.getenv('BEREAN_TEST_DB'),'Emmaus and expanded index required')
    def test_interlinear_and_readings(self):
        for name,fn,total in [('SBLGNT',server.study_passage,203),('TAGNT',server.emmaus_study,224)]:
            offset=0
            words=[]
            while True:
                args=dict(book='Luke',chapter=4,start=1,end=13,offset=offset)
                result=fn(**args) if name=='SBLGNT' else fn(kind='interlinear',**args)
                words.extend(result['tokens'])
                if 'next_offset' not in result: break
                self.assertGreater(result['next_offset'],offset)
                offset=result['next_offset']
            self.assertEqual(len(words),total)
            self.assertEqual(len({t['citation'] for t in words}),total)
            if name=='TAGNT':
                self.assertTrue(all(t['gloss'] and t['translit'] and t['strongs'] for t in words))
            for t in words:
                self.assertTrue(server.verify_citation(t['citation'])['verified'])
        r=server.compare_readings('Luke',4,4)
        self.assertTrue(r['changes_against_sblgnt']['GRK'])
        self.assertTrue(server.verify_citation(r['entries'][0]['citation'])['verified'])
        self.assertIn('No SBLGNT',server.compare_readings('John',5,4)['message'])
        self.assertEqual(server.study_context('oshb','Psalm',23,1)['passage']['book'],'Psalms')
        self.assertEqual(server.study_context('oshb','Joel',4,1,5)['passage']['words'],74)
        ctx=server.study_context('morphgnt','Luke',4,4)
        self.assertTrue(any('Deuteronomy 8:3' in row['target'] for row in ctx['entries']))
        server.configure_sources('Custom',['morphgnt'])
        self.assertFalse(server.verify_citation(r['entries'][0]['citation'])['verified'])
        self.assertNotIn('entries',server.study_context('morphgnt','Luke',4,4))

    def test_syntax(self):
        if not (self.home/'syntax.db').is_file(): self.skipTest('Syntax data required')
        for book in ('Ezekiel','Joel','Nahum'):
            row=server.syntax_study(book,1,1)['entries'][0]
            self.assertTrue(all(item['english'] for item in row['analysis']))
            self.assertTrue(server.verify_citation(row['citation'])['verified'])
        for book,c,v in [('Judges',6,14),('Philemon',1,1)]:
            result=server.syntax_study(book,c,v)
            row=result['entries'][0]
            self.assertTrue(any(t['role']=='subject' for t in row['analysis']))
            self.assertTrue(server.verify_citation(row['citation'])['verified'])
            self.assertFalse(server.verify_citation(row['citation']+'a')['verified'])
            self.assertNotIn('github.com',str(server.evidence_result(result).structuredContent))
