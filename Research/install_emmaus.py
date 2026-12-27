"""Install only pinned official Emmaus release assets. Never repackage their contents."""
import argparse
import hashlib
import json
import os
import sqlite3
from contextlib import closing
from pathlib import Path
import tempfile
import time
from urllib.request import urlopen

BASE = "https://github.com/helioryn/emmaus/releases/download/packs-v2/"
PINS = json.loads(Path(__file__).with_name("emmaus-pins.json").read_text())
PACKS = sorted(name[:-3] for name in PINS if name != "bible.db")


REF_PIN = "f523e924010000d5627a1676c410e670a20fa59e86fbf155356b0ebe43cf12c7"


def reference_index(home):
    """v3 importer uses the destination book index as the starting verse."""
    with tempfile.TemporaryDirectory(dir=home) as tmp:
        path=Path(tmp)
        prior=download(path,"bible.db",REF_PIN,BASE)
        index=path/"refs-v2.sqlite"
        with closing(sqlite3.connect(index)) as db:
            db.execute("ATTACH DATABASE ? AS prior",(str(prior),))
            db.execute("CREATE TABLE cross_refs AS SELECT rowid AS original_id,* FROM prior.cross_refs ORDER BY rowid")
            db.execute("CREATE INDEX cr_from ON cross_refs(from_book,from_chapter,from_verse)")
            if db.execute("SELECT 1 FROM cross_refs WHERE original_id!=rowid LIMIT 1").fetchone():
                raise ValueError("Invalid reference identifiers")
            if not db.execute("SELECT 1 FROM cross_refs WHERE from_book=42 AND from_chapter=4 AND from_verse=4 AND to_book=5 AND to_chapter=8 AND to_verse_start=3").fetchone():
                raise ValueError("Reference check failed")
            db.commit()
        os.replace(index,home/index.name)


def install(home, name):
    origin = BASE.replace('packs-v2','packs-v3') if name=='bible.db' else BASE
    if name=='bible.db':
        if (home/name).exists():
            with (home/name).open('rb') as f:
                if hashlib.file_digest(f,'sha256').hexdigest() not in (REF_PIN,PINS[name]):
                    raise ValueError("Existing core differs, left unchanged")
        home.mkdir(parents=True,exist_ok=True)
        if not (home/'refs-v2.sqlite').is_file():
            reference_index(home)
    return download(home,name,PINS[name],origin)


def download(home,name,digest,origin):
    target = (home if name == "bible.db" else home/"packs") / name
    target.parent.mkdir(parents=True, exist_ok=True)
    upgrade = False
    if target.exists():
        with target.open("rb") as f:
            existing=hashlib.file_digest(f, "sha256").hexdigest()
            upgrade=name=='bible.db' and existing==REF_PIN
            if existing != digest and not upgrade:
                raise ValueError(f"Existing file differs, left unchanged: {target}")
        if not upgrade: return target
    for attempt in range(3):
        try:
            with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
                staged = Path(tmp)/name
                with urlopen(origin + name, timeout=90) as src, staged.open("wb") as out:
                    check = hashlib.sha256()
                    while chunk := src.read(1024*1024):
                        check.update(chunk)
                        out.write(chunk)
                        if out.tell() > 280_000_000:
                            raise ValueError("Unexpected size")
                if check.hexdigest() != digest:
                    raise ValueError(f"Checksum mismatch for {name}")
                if upgrade:
                    with target.open("rb") as old:
                        if hashlib.file_digest(old,"sha256").hexdigest()!=existing:
                            raise ValueError("Core changed during upgrade")
                    os.replace(staged,target)
                else:
                    os.link(staged,target)
                return target
        except OSError:
            if attempt == 2:
                raise
            time.sleep(2**attempt)


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("home", type=Path)
    parser.add_argument("--packs", nargs="+", choices=["all",*PACKS], default=[])
    args=parser.parse_args()
    print(install(args.home, "bible.db"))
    for code in (PACKS if "all" in args.packs else args.packs):
        print(install(args.home, code+".db"))
