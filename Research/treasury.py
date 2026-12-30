"""Import the public-domain CrossWire TDavid module without a SWORD installation."""
from contextlib import closing
from functools import lru_cache
from html.parser import HTMLParser
from http.client import HTTPException
from io import BytesIO
import os
from pathlib import Path
import re
import sqlite3
import struct
import sys
from urllib.request import urlopen
from zipfile import BadZipFile, ZipFile
import zlib

from versification import _LENGTHS as LENGTHS

URL = "https://www.crosswire.org/sword/modules/ModInfo.jsp?modName=TDavid"
DOWNLOAD = "https://www.crosswire.org/ftpmirror/pub/sword/packages/rawzip/TDavid.zip"
# SWORD include/canon.h and src/mgr/versificationmgr.cpp. KJV Ps 1 heading:
# testament heading + 19 book headings + 478 prior chapters + 13940 verses + 1.
FIRST = 14439
# SWORD src/modules/common/zverse4.cpp: findOffset and zReadText.
TRIPLE = struct.Struct("<III")


class Text(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)

    def handle_starttag(self, tag, attrs):
        if tag in {"br", "p", "div", "lb", "title", "h1", "h2", "h3", "li", "l"}:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        self.handle_starttag(tag, ())


def records(archive):
    if sum(item.file_size for item in archive.infolist()) > 64_000_000:
        raise ValueError("oversize module")
    files = {Path(n).name.lower(): n for n in archive.namelist()}
    conf = archive.read(files["tdavid.conf"]).decode("utf-8-sig", "replace")
    fields = {}
    for line in conf.splitlines():
        key, _, value = line.partition("=")
        fields[key.strip().lower()] = value.strip()
    version = fields.get("version", "?")
    print("TDavid", version, [fields.get(k) for k in
          ("moddrv", "compresstype", "encoding", "versification", "distributionlicense")])
    if (fields["moddrv"].lower() != "zcom4" or fields["compresstype"].lower() != "zip"
            or fields.get("versification", "KJV").upper() != "KJV"
            or fields["distributionlicense"].lower() != "public domain"):
        raise ValueError("unsupported TDavid edition")
    encoding = {"utf8": "utf8", "latin1": "latin1"}[
        fields.get("encoding", "Latin1").lower().replace("-", "")]
    stem = next(n[:-1] for n in files if re.fullmatch(r"ot\.[bcv]zv", n))
    verses, blocks, data = (archive.read(files[stem + suffix]) for suffix in "vsz")
    print("TDavid index, block index, compressed bytes:", len(verses), len(blocks), len(data))

    @lru_cache(maxsize=1)
    def block(index):
        offset, size, expected = TRIPLE.unpack_from(blocks, index * TRIPLE.size)
        if expected > 32_000_000:
            raise ValueError("oversize block")
        raw = zlib.decompressobj().decompress(data[offset:offset + size], expected + 1)
        if len(raw) != expected:
            raise ValueError("invalid block length")
        return raw

    edition = (f"CrossWire TDavid {version} · Public domain · C. H. Spurgeon, "
               "The Treasury of David, including collected notes by other authors")
    cursor = FIRST
    for psalm, length in enumerate(LENGTHS, 1):
        pointers = [TRIPLE.unpack_from(verses, (cursor + i) * TRIPLE.size)
                    for i in range(length + 1)]
        cursor += length + 1
        start = 0
        while start <= length:
            index, offset, size = pointers[start]
            end = start
            if size:
                while end < length and pointers[end + 1] == pointers[start]:
                    end += 1
                raw = block(index)[offset:offset + size]
                if len(raw) != size:
                    raise ValueError("invalid entry length")
                parser = Text()
                parser.feed(raw.rstrip(b"\0").decode(encoding))
                parser.close()
                body = "".join(parser.parts).strip()
                if body:
                    ref = f"Psalms {psalm}"
                    if end:
                        first = max(1, start)
                        ref += f":{first}" + (f"–{end}" if end > first else "")
                    yield ("treasury", "Psalms", psalm, start, end, body, URL, edition, ref)
            start = end + 1


def install(db, archive):
    rows = list(records(archive))
    psalms = {r[2] for r in rows}
    # CrossWire 2.1 stores a single essay at the first verse of each psalm.
    # The entire psalm is a retrieval range, never a verse-specific byline.
    if len(rows) == len(psalms) == 150 and all(r[3:5] == (1, 1) for r in rows):
        rows = [(*r[:3], 1, LENGTHS[r[2]-1], *r[5:8], f"Psalms {r[2]} (whole psalm)")
                for r in rows]
    print(f"TDavid: {len(rows)} entries across {len(psalms)} psalms",
          "Psalm 46 bounds:", [(r[3], r[4]) for r in rows if r[2] == 46])
    if len(psalms) != 150 or not any(
            r[2] == 46 and r[3] <= 10 <= r[4] and re.search(r"\bbe\s+still\b", r[5], re.I)
            for r in rows):
        raise ValueError("incomplete or misaligned Treasury")
    with db:
        db.execute("""CREATE TABLE IF NOT EXISTS readings(
            id INTEGER PRIMARY KEY, work TEXT, book TEXT, chapter INTEGER,
            start INTEGER, end INTEGER, body TEXT, url TEXT, edition TEXT, locator TEXT)""")
        db.execute("CREATE INDEX IF NOT EXISTS readings_ref ON readings(book, chapter, work, start)")
        db.execute("DELETE FROM readings WHERE work='treasury'")
        db.executemany("""INSERT INTO readings
            (work,book,chapter,start,end,body,url,edition,locator)
            VALUES (?,?,?,?,?,?,?,?,?)""", rows)


def main():
    home = Path(os.getenv("BEREAN_HOME", Path.home() / ".berean"))
    home.mkdir(parents=True, exist_ok=True)
    try:
        with urlopen(DOWNLOAD, timeout=120) as response:
            source = BytesIO(response.read(20_000_000))
        with ZipFile(source) as archive, closing(sqlite3.connect(home / "history.db")) as db:
            install(db, archive)
    except (BadZipFile, HTTPException, OSError, ValueError, KeyError, StopIteration,
            struct.error, zlib.error) as exc:
        print(f"TDavid: skipped update ({exc!r})", file=sys.stderr)


if __name__ == "__main__":
    main()
