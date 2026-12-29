import os, sqlite3, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from contextlib import closing
import server, emmaus
from test_emmaus import SCHEMA

class Setup(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home=Path(temp.name)
        for mock in (patch.object(server,'HOME',self.home),patch.dict(os.environ,EMMAUS_DB_SOURCE=str(self.home/'bible.db'),EMMAUS_PACKS_DIR='')):
            mock.start()
            self.addCleanup(mock.stop)
        with closing(sqlite3.connect(self.home/'bible.db')) as db:
            db.executescript(SCHEMA+"""
                INSERT INTO books VALUES(43,'John','John','John',21);
                INSERT INTO books VALUES(45,'Romans','Rom','Rom',16);
                CREATE TABLE chapter_guides(book,chapter,section,position,body,detail,source, PRIMARY KEY(book,chapter,section,position));
                CREATE TABLE book_guides(book,section,position,body,detail,source, PRIMARY KEY(book,section,position));
                CREATE TABLE guide_sources(id,title,author,edition,licence,attribution,url);
                INSERT INTO guide_sources VALUES ('matthew-henry','Title','Matthew Henry','Edition','PD','Credit','url');
                INSERT INTO chapter_guides VALUES (43,3,'outline',1,'A section','vv. 1–5','matthew-henry');
                INSERT INTO book_guides VALUES (43,'christ',0,'A book study',NULL,'matthew-henry');
                INSERT INTO commentaries VALUES (3,'matthew-henry',43,3,16,17,'details');
                """.replace("book,chapter,section,position,body", "book INTEGER,chapter INTEGER,section,position INTEGER,body").replace("book,section,position,body","book INTEGER,section,position INTEGER,body"))
        self.first=server.list_sources()
        self.enabled=self.first['profile']['enabled']


    def test_hebrew_and_links(self):
        enabled=self.enabled
        result=server.configure_sources('Hebrew exegesis',enabled,external='NIV')
        self.assertTrue(result['saved'])
        self.assertIn('Hebrew stems',server.list_sources()['profile']['guidance'])
        server.configure_sources('Custom',enabled)
        self.assertEqual(server.list_sources()['profile']['external'],'NIV')
        self.assertEqual(server.list_sources()['profile']['translation'],'BSB')
        with self.assertRaises(ValueError):
            server.configure_sources('Custom',enabled,external='https://other.example')
        server.configure_sources('Hebrew exegesis',enabled,external='Off')
        self.assertEqual(server.list_sources()['profile']['external'],'Off')

    def test_setup(self):
        self.assertTrue(self.first['setup'])
        self.assertFalse(self.first['profile']['configured'])
        self.assertEqual(self.first['profile']['translation'],'BSB')
        self.assertEqual(server.emmaus_study('commentary',book='John',chapter=3,start=16,requested=False)['tokens'],[])
        self.assertFalse(server.emmaus_study('commentary',book='John',chapter=3,start=16,requested=False).get('entries'))
        result=server.configure_sources('Sermon preparation',self.enabled,translation='GRK',collections={'commentary':'secondary','plans':'excluded'},commentators={'tyndale':'excluded'})
        self.assertTrue(result['saved'])
        self.assertEqual(server.emmaus_study('passage',book='John',chapter=3,start=16)['entries'][0]['translation'],'GRK')
        self.assertFalse(server.emmaus_study('plans').get('entries'))
        rows=server.emmaus_study('commentary',book='John',chapter=3,start=16,requested=False)
        self.assertEqual(rows['matches'],1)
        self.assertEqual(rows['entries'][0]['work'],'matthew-henry')
        server.configure_sources('Custom',self.enabled,commentators={})
        self.assertEqual(server.list_sources()['profile']['translation'],'GRK')
        self.assertEqual(server.emmaus_study('commentary',book='John',chapter=3,start=16)['matches'],2)
        for kw in [dict(translation='XX'),dict(commentators={'x':'primary'}),dict(collections={'plans':'bad'})]:
            with self.assertRaises(ValueError): server.configure_sources('Custom',self.enabled,**kw)
        self.assertEqual(server.list_sources()['profile']['translation'],'GRK')

    def test_guides(self):
        for kind in emmaus.GUIDES:
            args=dict(book='John',chapter=3)
            row=server.emmaus_study(kind,**args)['entries'][0]
            self.assertEqual(row['attribution'],'Credit')
            self.assertTrue(server.verify_citation(row['citation'])['verified'])
            self.assertFalse(server.verify_citation(row['citation']+'0')['verified'])
            server.configure_sources('Custom',self.enabled,commentators={'matthew-henry':'excluded'})
            self.assertFalse(server.emmaus_study(kind,**args).get('entries'))
            self.assertFalse(server.verify_citation(row['citation'])['verified'])
            server.configure_sources('Custom',self.enabled,commentators={})

    def test_commentary_filter(self):
        args=dict(book='John',chapter=3,start=16)
        row=server.emmaus_study('commentary',query='tyndale',**args)['entries'][0]
        server.configure_sources('Custom',self.enabled,collections={'commentary':'primary'},commentators={'tyndale':'request'})
        self.assertEqual(server.emmaus_study('commentary',requested=False,**args)['matches'],1)
        self.assertTrue(server.verify_citation(row['citation'])['verified'])
        server.configure_sources('Custom',self.enabled,collections={'commentary':'excluded'})
        self.assertFalse(server.emmaus_study('commentary',query='tyndale',**args).get('entries'))
        self.assertFalse(server.verify_citation(row['citation'])['verified'])

    def test_no_unchecked_references(self):
        args=dict(book='John',chapter=3,start=16)
        with self.assertRaisesRegex(ValueError,'reference index'):
            emmaus.query('cross_refs',**args)
        with closing(sqlite3.connect(self.home/'refs-v2.sqlite')) as db:
            db.executescript(SCHEMA+"""
                ALTER TABLE cross_refs ADD COLUMN original_id;
                UPDATE cross_refs SET original_id=rowid;
            """)
        row=server.emmaus_study('cross_refs',**args)['entries'][0]
        self.assertEqual(row['url'],emmaus.PACKS)
        self.assertTrue(server.verify_citation(row['citation'])['verified'])
        server.configure_sources('Custom',self.enabled,collections={'cross_refs':'excluded'})
        self.assertFalse(server.verify_citation(row['citation'])['verified'])
