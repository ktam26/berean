"""Install only pinned official Emmaus release assets. Never repackage their contents."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import tempfile
import time
from urllib.request import urlopen

BASE = "https://github.com/helioryn/emmaus/releases/download/packs-v2/"
PINS = json.loads(Path(__file__).with_name("emmaus-pins.json").read_text())
PACKS = sorted(name[:-3] for name in PINS if name != "bible.db")


def install(home, name):
    digest = PINS[name]
    target = (home if name == "bible.db" else home/"packs") / name
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        with target.open("rb") as f:
            if hashlib.file_digest(f, "sha256").hexdigest() != digest:
                raise ValueError(f"Existing file differs, left unchanged: {target}")
        return target
    for attempt in range(3):
        try:
            with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
                staged = Path(tmp)/name
                with urlopen(BASE + name, timeout=90) as src, staged.open("wb") as out:
                    check = hashlib.sha256()
                    while chunk := src.read(1024*1024):
                        check.update(chunk)
                        out.write(chunk)
                        if out.tell() > 220_000_000:
                            raise ValueError("Unexpected size")
                if check.hexdigest() != digest:
                    raise ValueError(f"Checksum mismatch for {name}")
                os.link(staged, target)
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
