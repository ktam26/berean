from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import numa
import server
import study_export
from test_emmaus import SCHEMA


class Integrity(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(server, "HOME", self.home))
        self.enterContext(patch.dict(os.environ, dict(BEREAN_HOME=str(self.home),
                                                     EMMAUS_DB_SOURCE='', EMMAUS_PACKS_DIR='')))
        with closing(sqlite3.connect(self.home/'bible.db')) as db:
            db.executescript(SCHEMA+"""
            INSERT INTO books VALUES(43,'John','John','John',21);
            INSERT INTO commentaries VALUES(77,'john-gill',43,3,16,17,'A precise phrase.');
            """)
        server.configure_sources('Custom', ['emmaus','morphgnt'])

    def test_verified_window(self):
        r = server.search_history(author='Calvin', reference='Psalm 46:10', commentary=True)['results'][0]
        key = r['citation']
        self.assertEqual(server.verify_citation(key)['entries'][0]['body'],r['excerpt'])
        section = dict(kind='Interpretation', title='The audience', refs=[1],
                       note='Calvin writes “enemies of the Church”.')
        with self.assertRaisesRegex(ValueError, 'Quoted wording'):
            server.show_evidence([key],sections=[section])
        for line in ["“enemies of\nthe Church”", "‘the Church’s enemies’"]:
            with self.assertRaisesRegex(ValueError, 'Quoted wording'):
                server.show_evidence([key],sections=[dict(section, note=line)])
        section['note']='Calvin writes “enemies of the people of God”.'
        study = server.show_evidence([key],sections=[section])
        self.assertIn(r['excerpt'], study_export.render_study(study))
        path = self.home/'changed.json'
        records = json.loads(numa.DATA.read_text())
        for row in records:
            if row['id'] == r['record_id']:
                row['text'] += ' Extra.'
        path.write_text(json.dumps(records))
        with patch.object(numa,'DATA',path):
            self.assertFalse(server.verify_citation(key)['verified'])
        self.assertFalse(server.verify_citation(key+'0')['verified'])

    def test_preference_rechecked(self):
        r = server.search_history(author='Gill', reference='John 3:16', commentary=True)['results'][0]
        self.assertTrue(server.verify_citation(r['citation'])['verified'])
        server.configure_sources('Custom',['emmaus'],commentators={'john-gill':'excluded'})
        self.assertFalse(server.verify_citation(r['citation'])['verified'])

    def test_unavailable_verse_and_selected_translation(self):
        key=server.emmaus_study('passage',book='John',chapter=3,start=16)['entries'][0]['citation']
        def study():
            return server.show_evidence([key], passage='John 3:16-17',
                    sections=[dict(title='Read', kind='Observation', note='Read both verses.',refs=[1])])
        self.assertEqual(len(study()['reading']['verses']), 2)
        server.configure_sources('Custom',['emmaus'],translation='GRK')
        grk = study()
        self.assertEqual(grk['reading']['missing'],[17])
        self.assertEqual(grk['reading']['verses'][0]['body'],'ἠγάπησεν ὁ θεὸς')
        self.assertFalse(grk['reading']['verses'][0]['words'])
        self.assertEqual(server.show_evidence(**grk['shareInput'])['reading'],grk['reading'])

    def test_exclude_historical_author(self):
        key=server.search_history(author='Calvin', reference='Romans 8:28')['results'][0]['citation']
        server.configure_sources('Custom',['emmaus'],commentators={'john-calvin':'excluded'})
        self.assertFalse(server.verify_citation(key)['verified'])
        self.assertFalse(server.search_history(author='Calvin',reference='Romans 8:28',commentary=True)['results'])

    def test_numbering_crosses_chapters(self):
        import versification as vs
        for book, english, mt in [('Joel',(2,29),(3,2)), ('Malachi',(4,2),(3,20)),
                                   ('Isaiah',(9,1),(8,23)), ('Jonah',(1,17),(2,1))]:
            self.assertEqual(vs.mt(book,*english),mt)
            self.assertEqual(vs.eng(book,*mt),english)
        with self.assertRaises(ValueError):
            vs.span('Joel',2,27,28,to_native=True)

    def test_ambiguous_alignment_keeps_english(self):
        with closing(sqlite3.connect(self.home/'bible.db')) as db, db:
            db.execute("INSERT INTO books VALUES (19,'Psalms','Ps','Ps',150)")
            db.executemany("INSERT INTO verses VALUES ('BSB',19,13,?,?)",
                           [(n, f'Example {n}') for n in range(1,7)])
        with server.library() as db:
            snapshot = server.state(db)
        data = server.scripture.reading(server,snapshot,'Psalm 13:1–6',[])
        self.assertEqual(len(data['verses']),6)
        self.assertIsNone(data['verses'][-1]['native'])
        self.assertIn('No unique',data['notice'])
        snapshot['profile']['translation']='MISSING'
        missing = server.scripture.reading(server,snapshot,'Psalm 13:1–6',[])
        self.assertEqual(missing['verses'], [])
        self.assertIn('MISSING',missing['notice'])

    def test_quote_cannot_borrow_bible_wording(self):
        with self.assertRaises(ValueError):
            server.history_citations.validate_quotes(
                [dict(refs=[1,2],note='Calvin writes “I am God”.')],
                [dict(kind='historical',author='John Calvin',body='A different thought.'),
                 dict(kind='passage',body='I am God')])

    def test_new_edition_replay_uses_content(self):
        import editions
        from test_editions import sample
        with closing(sqlite3.connect(self.home/'history.db')) as db:
            editions.install(db, 'keil-delitzsch', sample('keil-delitzsch'))
            key = server.search_history(author='Keil', reference='Psalm 46:10',
                                        commentary=True)['results'][0]['citation']
            editions.install(db, 'john-calvin', sample())
            editions.install(db, 'keil-delitzsch', sample('keil-delitzsch'))
            self.assertTrue(server.verify_citation(key)['verified'])
            with db:
                db.execute("UPDATE readings SET body='revised' WHERE work='keil-delitzsch'")
            self.assertFalse(server.verify_citation(key)['verified'])
