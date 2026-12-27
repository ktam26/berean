"""Offline schema-1 fixture and optional checks against the pinned release."""
from contextlib import closing
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import emmaus


SCHEMA = """
CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT);
INSERT INTO meta VALUES ('schema','1'), ('built','test');
CREATE TABLE translations(code TEXT PRIMARY KEY, name, language, lang_code, year, license, attribution, sort, direction);
INSERT INTO translations VALUES
    ('BSB','Berean Standard Bible','English','en','2022','CC0','BSB',1,'ltr'),
    ('GRK','Greek NT','Greek','grc','2017','CC BY','TAGNT',2,'ltr'),
    ('WEB','World English Bible','English','en','2000','PD','WEB',3,'ltr');
CREATE TABLE books(id INTEGER PRIMARY KEY, name, short, osis, chapters);
CREATE TABLE verses(translation TEXT, book INT, chapter INT, verse INT, text TEXT,
    PRIMARY KEY(translation, book, chapter, verse)) WITHOUT ROWID;
INSERT INTO verses VALUES ('BSB',43,3,16,'For God so loved the world'),
    ('BSB',43,3,17,'For God did not send'), ('GRK',43,3,16,'ἠγάπησεν ὁ θεὸς');
CREATE VIRTUAL TABLE search USING fts4(translation,book,chapter,verse,text,tokenize=unicode61);
INSERT INTO search SELECT * FROM verses WHERE translation='BSB';
CREATE TABLE interlinear(book INT,chapter INT,verse INT,seq INT,lang,text,translit,gloss,strongs,morph,
    PRIMARY KEY(book,chapter,verse,seq)) WITHOUT ROWID;
INSERT INTO interlinear VALUES (43,3,16,0,'grc','οὕτως','houtōs','Thus','G3779','ADV'),
    (43,3,16,1,'grc','γὰρ','gar','for','G1063','CONJ'),
    (43,3,16,2,'grc','ἠγάπησεν','ēgapēsen','loved','G25','V-AAI-3S'),
    (1,1,1,0,'he','בְּרֵאשִׁ֖ית','be./re.Shit','in/ beginning','H7225','HR/Ncfsa');
CREATE TABLE morph(codes TEXT PRIMARY KEY, lang, expansion);
INSERT INTO morph VALUES ('V-AAI-3S','grc','Function=Verb; Tense=Aorist'),
    ('HR','he','Function=Preposition'),('HNcfsa','he','Function=Noun');
CREATE TABLE strongs(id TEXT PRIMARY KEY, lang, lemma, translit, pronounce, derivation, definition, kjv_usage,
    gloss, morph, parent, source, extended);
INSERT INTO strongs VALUES ('G25','grc','ἀγαπάω','agapaō','','','to love','love','to love','G:V','','openScriptures','esteem');
CREATE TABLE occurrences(strongs TEXT,book INT,chapter INT,verse INT,form TEXT,morph,
    PRIMARY KEY(strongs,book,chapter,verse,form)) WITHOUT ROWID;
INSERT INTO occurrences VALUES ('G25',43,3,16,'loved','V-AAI-3S'),('G25',43,3,19,'loved','V-AAI-3P');
CREATE TABLE cross_refs(from_book INT,from_chapter INT,from_verse INT,to_book INT,to_chapter INT,
    to_verse_start INT,to_verse_end INT,votes INT);
INSERT INTO cross_refs VALUES (43,3,16,45,5,8,8,871),(43,3,16,45,5,21,2,1);
CREATE TABLE dictionary(id INTEGER PRIMARY KEY,source,headword,body);
INSERT INTO dictionary VALUES (1,'Easton','Aaron','name'), (2,'Smith','Aaronites','other');
CREATE TABLE topics(id INTEGER PRIMARY KEY,section,subject,entry);
INSERT INTO topics VALUES (1,'A','AARON','list of references');
CREATE TABLE commentaries(id INTEGER PRIMARY KEY,work,book INT,chapter INT,verse_start INT,verse_end INT,body);
INSERT INTO commentaries VALUES (1,'tyndale',43,3,15,18,'study note'),(2,'geneva',43,3,17,19,'other');
CREATE TABLE plan_days(plan TEXT,day INT,reading TEXT,PRIMARY KEY(plan,day));
"""
JOHN = dict(book="John", chapter=3, start=16)


class EmmausTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.path = self.root / "Bible #1?.db"
        env = patch.dict(os.environ, EMMAUS_DB_SOURCE=str(self.path), BEREAN_HOME=temp.name, EMMAUS_PACKS_DIR="")
        env.start()
        self.addCleanup(env.stop)
        with closing(sqlite3.connect(self.path)) as db:
            db.executescript(SCHEMA)
            names = {1: "Genesis", 40: "Matthew", 43: "John", 45: "Romans"}
            db.executemany("INSERT INTO books VALUES(?,?,?,?,?)",
                           [(i, names.get(i, str(i)), f"B{i}", f"B{i}", 20) for i in range(1, 67)])
            db.commit()

    def test_all_collections_and_verification(self):
        requests = dict(translations={}, passage=JOHN, interlinear=JOHN, cross_refs=JOHN,
                        commentary=JOHN, dictionary={"query": "aaron"}, topics={"query": "Aaron"},
                        strongs={"query": "g0025"}, occurrences={"query": "G25"},
                        morphology={"query": "V-AAI"}, plans={"query": "nt-90", "start": 1},
                        search={"query": "God so loved"})
        self.assertEqual(set(requests), set(emmaus.KINDS))
        for kind, kw in requests.items():
            with self.subTest(kind=kind):
                page = emmaus.query(kind, **kw)
                rows = page["tokens" if kind == "interlinear" else "entries"]
                self.assertTrue(rows)
                for row in rows:
                    self.assertEqual(row, emmaus.verify(row["citation"]))
                    self.assertIsNone(emmaus.verify(row["citation"] + "0"))
                    self.assertTrue(row["locator"])
                    self.assertEqual(row["kind"], kind)
        self.assertEqual(emmaus.query("commentary", **JOHN)["matches"], 1)
        cross = emmaus.query("cross_refs", **JOHN)["entries"]
        self.assertEqual(cross[0]["target"], "Romans 5:8")
        self.assertIn("range_note", cross[1])
        self.assertNotIn("21–2", cross[1]["locator"])
        self.assertEqual(emmaus.query("plans", query="nt-90", start=1)["entries"][0]["body"], "Matthew 1–6")

    def test_words_pagination_and_changed_join(self):
        page = emmaus.query("interlinear", **JOHN, limit=2)
        self.assertEqual(page["matches"], 3)
        self.assertEqual(page["next_offset"], 2)
        tail = emmaus.query("interlinear", **JOHN, offset=page["next_offset"])
        self.assertNotIn("next_offset", tail)
        word, = tail["tokens"]
        self.assertEqual((word["position"], word["gloss"], word["translit"], word["lemma"], word["strongs"]),
                         (3, "loved", "ēgapēsen", "ἀγαπάω", "G25"))
        self.assertIn("Aorist", word["grammar"])
        first, = emmaus.query("interlinear", book="Genesis", chapter=1, start=1)["tokens"]
        self.assertEqual(first["grammar"], "Function=Preposition / Function=Noun")
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("UPDATE strongs SET lemma='changed' WHERE id='G25'")
            db.commit()
        self.assertIsNone(emmaus.verify(word["citation"]))
        self.assertEqual(first, emmaus.verify(first["citation"]))

    def test_long_entries_page_whole_records(self):
        with closing(sqlite3.connect(self.path)) as db:
            db.executemany("INSERT INTO topics VALUES(?,'A','ART',?)", [(i, "x"*32767) for i in (2, 3)])
            db.commit()
        first = emmaus.query("topics", query="ART")
        self.assertEqual(first["matches"], 2)
        self.assertEqual(first["next_offset"], 1)
        last = emmaus.query("topics", query="ART", offset=1)
        self.assertEqual(len(last["entries"][0]["body"]), 32767)
        self.assertNotIn("next_offset", last)

    def test_missing_verses_ignore_page_boundaries(self):
        page = emmaus.query("passage", **JOHN, end=18, limit=1)
        self.assertEqual(page["missing_verses"], [18])
        self.assertEqual(page["next_offset"], 1)
        self.assertIn("BSB", page["warnings"][0])
        tail = emmaus.query("interlinear", **JOHN, end=18, limit=1, offset=2)
        self.assertEqual(tail["missing_verses"], [17, 18])
        self.assertEqual(len(tail["warnings"]), 2)
        self.assertEqual(emmaus.query("passage", **JOHN)["missing_verses"], [])
        self.assertEqual(emmaus.query("interlinear", book="Romans", chapter=1, start=1)["missing_verses"], [1])
        self.assertIn("Romans", emmaus.status()["scope"])

    def test_compound_morphology_preserves_order_and_verification(self):
        result = emmaus.query("morphology", query="HR/Ncfsa")
        self.assertEqual([r["morph"] for r in result["entries"]], ["HR", "HNcfsa"])
        for row in result["entries"]:
            self.assertEqual(row, emmaus.verify(row["citation"]))

    def test_search_and_untrusted_parameters(self):
        self.assertEqual(emmaus.query("search", query="θεος", translation="grk")["matches"], 1)
        self.assertEqual(emmaus.query("search", query="God so loved")["matches"], 1)
        self.assertEqual(emmaus.query("search", query='God" OR "send')["matches"], 0)
        self.assertEqual(emmaus.query("dictionary", query="%")["matches"], 0)
        self.assertEqual(emmaus.query("occurrences", query="G25", book="Romans")["matches"], 0)
        for kw in (dict(kind="unknown"), dict(kind="interlinear", book="John"), dict(kind="plans", start=366),
                   dict(kind="translations", offset=-1), dict(kind="translations", limit=81),
                   dict(kind="passage", **JOHN, end=15), dict(kind="passage", **JOHN, translation="../WEB"),
                   dict(kind="search", query="*"), dict(kind="strongs", query="G25' OR 1=1")):
            with self.assertRaises(ValueError):
                emmaus.query(**kw)
        for malformed in ("", "emmaus:", "emmaus:plans:nt-90:x:" + "a"*24, "emmaus:fake:1:" + "b"*24):
            self.assertIsNone(emmaus.verify(malformed))

    def test_optional_packs_and_catalog(self):
        self.assertEqual(emmaus.status()["translations"], ["BSB", "GRK"])
        with self.assertRaises(ValueError):
            emmaus.query("passage", **JOHN, translation="WEB")
        path = self.root / "packs" / "WEB.db"
        path.parent.mkdir()
        with closing(sqlite3.connect(path)) as db:
            db.executescript("""
                CREATE TABLE meta(key,value);
                INSERT INTO meta VALUES ('schema','1'),('translation','WEB');
                CREATE TABLE verses(translation TEXT, book INT, chapter INT, verse INT, text);
                INSERT INTO verses VALUES ('WEB',43,3,16,'Pack content');
            """)
        self.assertIn("WEB", emmaus.status()["translations"])
        verse, = emmaus.query("passage", **JOHN, translation="web")["entries"]
        self.assertEqual(verse["body"], "Pack content")
        self.assertEqual(verse, emmaus.verify(verse["citation"]))
        with closing(sqlite3.connect(path)) as db:
            db.execute("UPDATE meta SET value='BSB' WHERE key='translation'")
            db.commit()
        self.assertNotIn("WEB", emmaus.status()["translations"])
        self.assertIsNone(emmaus.verify(verse["citation"]))

    def test_read_only_and_no_empty_db_creation(self):
        with emmaus._open(self.path) as db, self.assertRaises(sqlite3.OperationalError):
            db.execute("DELETE FROM verses")
        self.path.unlink()
        self.assertFalse(emmaus.status()["available"])
        with self.assertRaises(ValueError):
            emmaus.query("translations")
        self.assertFalse(self.path.exists())
        self.path.write_bytes(b"not a database")
        self.assertFalse(emmaus.status()["available"])


@unittest.skipUnless(os.getenv("EMMAUS_DB_SOURCE"), "Set EMMAUS_DB_SOURCE to check the release")
class ReleaseTest(unittest.TestCase):
    def test_real_edition(self):
        self.assertTrue({"BSB", "GRK", "KJV", "HEB"} <= set(emmaus.status()["translations"]))
        self.assertEqual(emmaus.query("interlinear", **JOHN)["tokens"][2]["strongs"], "G25")
        self.assertEqual(emmaus.query("occurrences", query="G25")["matches"], 139)
        self.assertIn("Ezekiel", emmaus.status()["scope"])
        self.assertEqual(emmaus.query("passage", translation="HEB", book="Joel", chapter=4, start=1)["matches"], 1)
        self.assertEqual(emmaus.query("morphology", query="HC/Td/Ncfsa")["matches"], 3)
        self.assertIn("beginning", emmaus.query("interlinear", book="Genesis", chapter=1, start=1)["tokens"][0]["gloss"])
        self.assertEqual(emmaus.query("plans", query="bible-year", start=365)["entries"][0]["body"], "Revelation 20–22")
        for kind, kwargs in (("commentary", JOHN), ("cross_refs", JOHN), ("morphology", dict(query="HNcmpa")),
                             ("strongs", dict(query="H1254A")), ("dictionary", dict(query="Aaron")),
                             ("topics", dict(query="Aaron")), ("search", dict(query="God so loved"))):
            row = emmaus.query(kind, **kwargs)["entries"][0]
            self.assertEqual(emmaus.verify(row["citation"]), row)
