"""Stage token citations and derived lookup tables for the offline Mac reader."""
import hashlib
import json
from pathlib import Path
import sqlite3
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'Research'))
import accuracy


def lookups(db):
    db.execute("DROP TABLE IF EXISTS mac_grammar")
    db.execute("""CREATE TABLE mac_grammar(source TEXT, morph TEXT, expansion TEXT,
                  PRIMARY KEY(source,morph)) WITHOUT ROWID""")
    tags = db.execute("SELECT DISTINCT source,morph FROM tokens WHERE source!='swete'")
    db.executemany("INSERT INTO mac_grammar VALUES (?,?,?)",
                   ((s, m, accuracy.grammar(s, m)) for s, m in tags))

    db.execute("DROP TABLE IF EXISTS mac_hebrew")
    db.execute("""CREATE TABLE mac_hebrew(strong TEXT, lemma TEXT,
                  PRIMARY KEY(strong,lemma)) WITHOUT ROWID""")
    keys = db.execute("SELECT DISTINCT lemma FROM tokens WHERE source='oshb'")
    db.executemany("INSERT INTO mac_hebrew VALUES (?,?)",
                   ((key, raw) for raw, in keys if (augmented := accuracy.strong_id(raw))
                    for key in {augmented, augmented.rstrip('abcdefghijklmnopqrstuvwxyz')}))

    # Keep the citation in the Greek source numbering. Reading coordinates are
    # for navigation only and must never change the underlying record digest.
    db.execute("DROP TABLE IF EXISTS mac_psalms")
    db.execute("""CREATE TABLE mac_psalms(chapter INTEGER,verse INTEGER,
                  readingChapter INTEGER,readingVerse INTEGER,
                  PRIMARY KEY(chapter,verse), UNIQUE(readingChapter,readingVerse)) WITHOUT ROWID""")
    greek = set(map(tuple, db.execute(
        "SELECT DISTINCT chapter,verse FROM tokens WHERE source='lxx' AND book='Psalms'")))
    for chapter in range(1, 151):
        for ch, first, last, base in accuracy._psalm_ranges(chapter, 1, 176):
            for verse in range(first, last + 1):
                if (ch, verse) in greek:
                    db.execute("INSERT INTO mac_psalms VALUES (?,?,?,?)",
                               (ch, verse, chapter, base + verse - first))
                    greek.remove((ch, verse))
    if any(ch != 151 for ch, _ in greek):
        raise ValueError("Unmapped Greek Psalm reference")


def records(db):
    rows = db.execute("""SELECT t.rowid AS rid, t.source,t.book,t.chapter,t.verse,t.position,
        t.surface,t.lemma,t.morph,t.gloss,t.url,s.edition
        FROM tokens t JOIN sources s ON t.source=s.id""")
    for row in rows:
        token = dict(row)
        row_id = token.pop("rid")
        digest = hashlib.sha256(json.dumps(token, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:20]
        yield row_id, "|".join([str(token[k]) for k in ("source","book","chapter","verse","position")] + [digest])


if __name__ == "__main__":
    path = Path(sys.argv[1]).resolve(strict=True)
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    with db:
        if db.execute("pragma integrity_check").fetchone()[0] != "ok":
            raise ValueError("Damaged research database")
        lookups(db)
        db.execute("DROP TABLE IF EXISTS mac_citations")
        db.execute("CREATE TABLE mac_citations(rid INTEGER PRIMARY KEY, citation TEXT UNIQUE NOT NULL)")
        db.executemany("INSERT INTO mac_citations VALUES (?,?)", records(db))
        if db.execute("SELECT (SELECT count(*) FROM tokens) != (SELECT count(*) FROM mac_citations)").fetchone()[0]:
            raise ValueError("Incomplete citation table")
    db.close()
