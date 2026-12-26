"""Add a compact, indexed copy of each MCP citation to the staged Mac bundle."""
import hashlib
import json
from pathlib import Path
import sqlite3
import sys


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
        db.execute("CREATE TABLE IF NOT EXISTS morphology(morph TEXT PRIMARY KEY, expansion TEXT)")
        db.execute("DROP TABLE IF EXISTS mac_citations")
        db.execute("CREATE TABLE mac_citations(rid INTEGER PRIMARY KEY, citation TEXT UNIQUE NOT NULL)")
        db.executemany("INSERT INTO mac_citations VALUES (?,?)", records(db))
        if db.execute("SELECT (SELECT count(*) FROM tokens) != (SELECT count(*) FROM mac_citations)").fetchone()[0]:
            raise ValueError("Incomplete citation table")
    db.close()
