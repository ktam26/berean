"""OSHB Brown–Driver–Briggs outline, indexed by exact augmented OSHB IDs."""
import argparse
from contextlib import closing
from functools import lru_cache
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sqlite3
from tempfile import TemporaryDirectory
from urllib.request import urlopen
import xml.etree.ElementTree as ET

import lexicon
import bdb_detail

SOURCE = 'bdb'
TITLE = 'Brown–Driver–Briggs · OSHB Hebrew outline'
EDITION = 'Brown, Driver & Briggs · Open Scriptures Hebrew Lexicon (incomplete outline)'
LICENSE = 'Text public domain · OSHB data CC BY 4.0 https://creativecommons.org/licenses/by/4.0/'
ATTRIBUTION = 'Open Scriptures Hebrew Bible Project · BDB outline, reformatted and indexed by Berean'
REVISION = '21c9add13bc727d3a951361778e97e3ff7afd1ce'
REPO = 'openscriptures/HebrewLexicon'
URL = f'https://github.com/{REPO}/blob/{REVISION}/BrownDriverBriggs.xml'
PACK = lexicon.ROOT / 'bdb.sqlite'
STARTER = lexicon.ROOT / 'bdb.json'
STARTER_DIGEST = 'd51819b0111e41e52eca1383caa6cf9a1490ec5f2c6790a5924df531045be442'
FILES = {
    'AugIndex.xml': (213975, 'e7217ca8ff8ff3f21f9cf1bbe87411adf55f6aa88bcf5ed9ddc886cc6b160c5d'),
    'LexicalIndex.xml': (1782592, '8f7a605c58899d2f44430149c143c00903976e1e91232476677972a69e5bc85f'),
    'BrownDriverBriggs.xml': (2911253, '2b52658a4323d91674cda4090ab8b3ebddfff640f4f18143c28300e80b2c38f8')
}
COUNTS = (8834, 9299)


def _parse(folder=None):
    roots = []
    for name, (size, digest) in FILES.items():
        if folder:
            data = (folder / name).read_bytes()
        else:
            with urlopen(f'https://raw.githubusercontent.com/{REPO}/{REVISION}/{name}', timeout=90) as r:
                data = r.read(size + 1)
        if len(data) != size or sha256(data).hexdigest() != digest:
            raise ValueError(f'Invalid OSHB file {name}')
        roots.append(ET.fromstring(data))
    aug, index, body = roots
    lines = {}
    for number, line in enumerate(data.decode('utf-8-sig').split('\n'), 1):
        for key in re.findall(r'<entry id="([^"]+)"', line):
            lines[key] = number
    mapping = {e.get('id'): e.find('{*}xref').get('bdb') for e in index.findall('.//{*}entry')
               if e.find('{*}xref') is not None}
    entries = {e.get('id'): e for e in body.findall('.//{*}entry')}
    for elem in entries.values():
        for sense in elem.findall('.//{*}sense'):
            sense.text = ' ' + sense.get('n', '') + ' ' + (sense.text or '')
    for word in aug:
        key = mapping.get(word.text)
        if key not in entries or key not in lines:
            continue
        elem = entries[key]
        marker = elem.find('{*}status')
        page = marker.get('p', '') if marker is not None else ''
        text = (elem.text or '') + ''.join(''.join(c.itertext()) + (c.tail or '')
                                            for c in elem if c is not marker)
        if text.strip():
            yield [word.get('aug'), key, page, lines[key], ' '.join(text.split())]


def _citation(row):
    values = [row[k] for k in lexicon.COLUMNS if k != 'citation']
    check = sha256(json.dumps(values, ensure_ascii=False).encode()).hexdigest()[:16]
    return f"{SOURCE}:{REVISION[:12]}:{row['lemma']}:{row['entry']}:{check}"


def _row(lemma, entry, page, line, text):
    row = dict(source=SOURCE, lemma=lemma, text=text, url=f'{URL}#L{line}', edition=EDITION,
               license=LICENSE, entry=entry, sense='entry outline', page=page,
               revision=REVISION, attribution=ATTRIBUTION)
    row['citation'] = _citation(row)
    return row


@lru_cache(maxsize=1)
def _starter():
    data = STARTER.read_bytes()
    if sha256(data).hexdigest() != STARTER_DIGEST:
        raise ValueError('Invalid BDB starter')
    return [_row(*r) for r in json.loads(data)]


def _records(key, value):
    if PACK.is_file():
        with closing(lexicon._open(PACK)) as db:
            db.row_factory = sqlite3.Row
            rows = [dict(r) for r in db.execute(f'SELECT * FROM lexicon WHERE {key}=?', (value,))]
    else:
        rows = [r.copy() for r in _starter() if r[key] == value]
    if any(r['revision'] != REVISION or _citation(r) != r['citation'] for r in rows):
        raise ValueError('Damaged OSHB outline record')
    return rows


def lookup(lemma: str) -> list[dict]:
    if not isinstance(lemma, str) or len(lemma) > 64:
        return []
    # Preserve augmented letters. Strip only OSHB prefix segments and optional H.
    key = lemma.strip().split('/')[-1].removeprefix('H')
    key = re.sub(r'(?<=\d) (?=[a-z]$)', '', key)
    return _records('lemma', key) if re.fullmatch('[0-9]{1,4}[a-z]?|[bcdiklms]', key) else []


def verify(citation: str):
    if not isinstance(citation, str) or len(citation) > 256 or not citation.startswith('bdb:'):
        return None
    if citation.startswith('bdb:' + bdb_detail.REV[:12] + ':'):
        return bdb_detail.verify(PACK, citation)
    return next(iter(_records('citation', citation)), None)


def extended(lemma, offset=0, limit=8):
    import accuracy
    return bdb_detail.lookup(PACK, accuracy.strong_id(lemma), offset, limit)



def status():
    full = PACK.is_file()
    detail = False
    if full:
        with closing(lexicon._open(PACK)) as db:
            detail = bool(db.execute("SELECT 1 FROM sqlite_master WHERE name='detail'").fetchone())
    entries, senses = COUNTS if full else (len({r['entry'] for r in _starter()}), len(_starter()))
    return dict(id=SOURCE, source=SOURCE, title="Brown–Driver–Briggs · Hebrew and Aramaic" if detail else TITLE, entries=entries, senses=senses,
                full=full, edition="OSHB outline + unabridged BDB by Strong’s number (Eliran Wong edition)" if detail else EDITION, license=LICENSE, attribution=ATTRIBUTION,
                url=URL, revision=REVISION, installed_bytes=(PACK if full else STARTER).stat().st_size,
                download_bytes=sum(size for size, digest in FILES.values()) + (bdb_detail.SIZE if detail else 0))


def copy_to(db):
    db.execute(lexicon.SCHEMA)
    db.execute('DELETE FROM lexicon WHERE source=?', (SOURCE,))
    if PACK.is_file():
        with closing(lexicon._open(PACK)) as source:
            if lexicon._counts(source) != COUNTS:
                raise ValueError('Incomplete OSHB BDB pack')
            db.executemany('INSERT INTO lexicon VALUES (?,?,?,?,?,?,?,?,?,?,?,?)',
                           source.execute('SELECT * FROM lexicon ORDER BY rowid'))
    else:
        db.executemany('INSERT INTO lexicon VALUES (' + ','.join(':' + c for c in lexicon.COLUMNS) + ')',
                       _starter())


def install(folder=None):
    with TemporaryDirectory(dir=lexicon.ROOT) as temp:
        stage = Path(temp) / PACK.name
        with closing(sqlite3.connect(stage)) as db, db:
            lexicon._write(db, (_row(*item) for item in _parse(folder)))
            if folder is None or (folder / (bdb_detail.FILE + '.zip')).is_file():
                bdb_detail.install(db, folder)
        with closing(lexicon._open(stage)) as db:
            if lexicon._counts(db) != COUNTS or db.execute('PRAGMA integrity_check').fetchone() != ('ok',):
                raise ValueError('Invalid OSHB outline database')
        os.replace(stage, PACK)


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--install', action='store_true')
    cli.add_argument('--folder', type=Path, help='Use previously downloaded XML files for --install')
    cli.add_argument('lemma', nargs='?')
    args = cli.parse_args()
    if args.install:
        install(args.folder)
    print(json.dumps(lookup(args.lemma) if args.lemma else status(), ensure_ascii=False, indent=2))
