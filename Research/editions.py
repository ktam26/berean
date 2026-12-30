"""Install public-domain HelloAO verse entries into the historical reading index."""
from contextlib import closing
from http.client import HTTPException
import json
import os
import re
from pathlib import Path
import sqlite3
import sys
from urllib.request import urlopen

from corpus import OT, NT

BASE = "https://bible.helloao.org/api/c"
PD = "https://creativecommons.org/publicdomain/mark/1.0/"
EDITIONS = {
    "john-calvin": "John Calvin · Calvin Translation Society via CCEL",
    "keil-delitzsch": "Keil & Delitzsch · Old Testament Commentary via Worthy Bible",
}
CODES = """GEN EXO LEV NUM DEU JOS JDG RUT 1SA 2SA 1KI 2KI 1CH 2CH EZR NEH EST
JOB PSA PRO ECC SNG ISA JER LAM EZK DAN HOS JOL AMO OBA JON MIC NAM HAB ZEP HAG ZEC MAL
MAT MRK LUK JHN ACT ROM 1CO 2CO GAL EPH PHP COL 1TH 2TH 1TI 2TI TIT PHM HEB JAS 1PE
2PE 1JN 2JN 3JN JUD REV""".split()
BOOKS = dict(zip(CODES, [*OT.values(), *NT]))


def body(parts):
    """Render ChapterVerse content only. Note text and headings are separate material."""
    pieces = []
    for part in parts:
        if isinstance(part, str):
            pieces.append(part)
        elif "noteId" in part:
            continue
        elif "heading" in part or part.get("lineBreak"):
            pieces.append("\n")
        elif isinstance(part.get("text"), str):
            pieces.append(part["text"])
        else:
            raise ValueError("unrecognized commentary fragment")
    return "".join(pieces).strip()


def readings(work, data):
    meta = data["commentary"]
    if meta["id"] != work or meta["licenseUrl"].rstrip("/") != PD.rstrip("/"):
        raise ValueError("unexpected commentary or rights")
    edition = f"{EDITIONS[work]} · HelloAO · Public domain"
    seen = set()
    chapters = entries = 0
    for book in data["books"]:
        code = book["id"]
        name = BOOKS[code]
        if code in seen:
            raise ValueError("duplicate book")
        seen.add(code)
        for item in book["chapters"]:
            chapter = item["chapter"]
            number = chapter["number"]
            chapters += 1
            url = f"{BASE}/{work}/{code}/{number}.json"
            for verse in chapter["content"]:
                if verse["type"] != "verse":
                    continue
                entries += 1
                anchor = verse["number"]
                if any(type(n) is not int or n < 0 for n in (number, anchor)):
                    raise ValueError("invalid commentary coordinate")
                text = body(verse["content"])
                if text:
                    # Extend only for an explicit matching heading in this same entry.
                    last = anchor
                    label = "Psalm" if name == "Psalms" else name
                    heading = re.match(rf"^{re.escape(label)}s? {number}:{anchor}[-–](\d{{1,3}})[ \t]*(?:\r?\n|$)", text)
                    if heading and anchor < int(heading[1]) <= 176:
                        last = int(heading[1])
                    suffix = f"–{last}" if last != anchor else ""
                    yield (work, name, number, anchor, last, text, url, edition,
                           f"{name} {number}:{anchor}{suffix}")
    if (len(seen), chapters, entries) != (meta["numberOfBooks"],
            meta["totalNumberOfChapters"], meta["totalNumberOfVerses"]):
        raise ValueError("incomplete commentary download")


def install(db, work, data):
    """Refresh one work atomically, preserving other works on any failure."""
    with db:
        db.execute("""CREATE TABLE IF NOT EXISTS readings(
            id INTEGER PRIMARY KEY, work TEXT, book TEXT, chapter INTEGER,
            start INTEGER, end INTEGER, body TEXT, url TEXT, edition TEXT, locator TEXT)""")
        db.execute("CREATE INDEX IF NOT EXISTS readings_ref ON readings(book, chapter, work, start)")
        db.execute("DELETE FROM readings WHERE work=?", (work,))
        count = db.executemany("""INSERT INTO readings
            (work,book,chapter,start,end,body,url,edition,locator)
            VALUES (?,?,?,?,?,?,?,?,?)""", readings(work, data)).rowcount
        if not count:
            raise ValueError("empty commentary")
    return count


def main():
    home = Path(os.getenv("BEREAN_HOME", Path.home() / ".berean"))
    home.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(home / "history.db")) as db:
        for work in EDITIONS:
            try:
                with urlopen(f"{BASE}/{work}/complete.json", timeout=120) as response:
                    count = install(db, work, json.load(response))
                print(f"{work}: installed {count} verse entries")
            except (OSError, HTTPException, ValueError, KeyError, TypeError, AttributeError) as exc:
                print(f"{work}: skipped update ({exc})", file=sys.stderr)


if __name__ == "__main__":
    main()
