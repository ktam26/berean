"""Offline Abbott-Smith lookup. Only the explicit --install command can download data."""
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
from unicodedata import normalize
from urllib.request import urlopen
from xml.etree.ElementTree import TreeBuilder
from xml.parsers import expat

ROOT = Path(__file__).resolve().parent / 'lexdata'
PACK = ROOT / 'abbott-smith.sqlite'
STARTER = ROOT / 'starter.json'
SOURCE = 'abbott-smith'
TITLE = 'Abbott-Smith · Greek New Testament lexicon'
REVISION = '8c00cb244761aa23659421a8cbbbf7a3b27b7d59'
REPO = 'translatable-exegetical-tools/Abbott-Smith'
FILE = 'abbott-smith.tei.xml'
DOWNLOAD = f'https://raw.githubusercontent.com/{REPO}/{REVISION}/{FILE}'
URL = f'https://github.com/{REPO}/blob/{REVISION}/{FILE}'
SHA256 = '99821bee411626b4aa3e674040297b54b267eff86cb4f9b7ef69a8bdb18b6f90'
SIZE = 5_698_817
EDITION = 'G. Abbott-Smith, A Manual Greek Lexicon of the New Testament, 1st ed. (1922)'
LICENSE = 'Public domain (text and TEI)'
ATTRIBUTION = 'G. Abbott-Smith · TEI by Translatable Exegetical Tools contributors'
COLUMNS = 'source lemma text url citation edition license entry sense page revision attribution'.split()
SCHEMA = 'CREATE TABLE IF NOT EXISTS lexicon (' + ','.join(
    c + (' TEXT PRIMARY KEY' if c == 'citation' else ' TEXT NOT NULL') for c in COLUMNS) + ')'
COUNTS = (5896, 7856)
STARTER_DIGEST = '1f6462eb725fe44d2ec7b724526747db62c21f10eb39808cc65179a7d937fba4'


def _citation(row):
    fields = [row[k] for k in COLUMNS if k != 'citation']
    digest = sha256(json.dumps(fields, ensure_ascii=False).encode()).hexdigest()[:16]
    return f"{SOURCE}:{REVISION[:12]}:{row['entry']}:p{row['page']}:{row['url'].split('#')[-1]}:{digest}"


def _record(entry, sense, page, line, text):
    lemma = re.sub(r'_\d+$', '', entry.partition('|')[0]).replace('_', ' ')
    row = dict(source=SOURCE, lemma=normalize('NFC', lemma), text=text, url=f'{URL}#L{line}',
               edition=EDITION, license=LICENSE, entry=entry, sense=sense, page=page,
               revision=REVISION, attribution=ATTRIBUTION)
    row['citation'] = _citation(row)
    return row


def _parse(data):
    """Retain printed page breaks and XML line numbers. Exclude the inflection appendix."""
    if len(data) != SIZE or sha256(data).hexdigest() != SHA256:
        raise ValueError('Incorrect Abbott-Smith file size or SHA-256')
    parser = expat.ParserCreate()
    tree = TreeBuilder()
    page = ''

    def start(name, attrs):
        nonlocal page
        if name == 'pb':
            page = attrs['n']
        if name in ('entry', 'sense'):
            attrs.update(line=str(parser.CurrentLineNumber), page=page)
        tree.start(name, attrs)

    parser.StartElementHandler = start
    parser.EndElementHandler = tree.end
    parser.CharacterDataHandler = tree.data
    parser.Parse(data, True)
    body = tree.close().find('text/body')
    for entry in body.iter('entry'):
        senses = entry.findall('sense')
        # Nested labels are attributes in TEI. Restore them before removing markup.
        for sub in entry.findall('sense//sense'):
            if sub.get('n'):
                sub.text = ' ' + sub.get('n') + ' ' + (sub.text or '')
        found = False
        for node in senses:
            text = ' '.join(''.join(node.itertext()).split())
            if text:
                found = True
                yield _record(entry.attrib['n'], node.get('n') or 'unnumbered',
                              node.get('page'), node.get('line'), text)
        if not found:
            # Keep source cross-references distinct from definitions and omit usage counts.
            text = ' '.join(' '.join(''.join(c.itertext()) for c in entry if c.tag != 'note').split())
            yield _record(entry.attrib['n'], 'entry', entry.get('page'), entry.get('line'), text)


@lru_cache(maxsize=1)
def _starter():
    data = STARTER.read_bytes()
    if sha256(data).hexdigest() != STARTER_DIGEST:
        raise ValueError('Damaged Abbott-Smith starter pack')
    return [_record(*item) for item in json.loads(data)]


def _open(path):
    return sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True)


def _records(key, value):
    if not PACK.is_file():
        rows = [r.copy() for r in _starter() if r[key] == value]
    else:
        with closing(_open(PACK)) as db:
            db.row_factory = sqlite3.Row
            rows = [dict(r) for r in db.execute(
                f'SELECT * FROM lexicon WHERE {key}=? ORDER BY rowid', (value,))]
    for r in rows:
        if r['revision'] != REVISION or _citation(r) != r['citation']:
            raise ValueError('Invalid or stale Abbott-Smith record')
    return rows


def lookup(lemma: str) -> list[dict]:
    """Exact, case-sensitive headwords, with canonical Unicode normalization only."""
    if not isinstance(lemma, str) or len(lemma) > 128:
        return []
    return _records('lemma', normalize('NFC', lemma.strip()))


def verify(citation: str):
    if not isinstance(citation, str) or len(citation) > 256 or not citation.startswith(SOURCE + ':'):
        return None
    rows = _records('citation', citation)
    return rows[0] if rows else None


def _counts(db):
    return tuple(db.execute('SELECT count(DISTINCT entry), count(*) FROM lexicon').fetchone())


@lru_cache(maxsize=2)
def _checked_counts(path, mtime_ns, size):
    with closing(_open(path)) as db:
        counts = _counts(db)
        if counts != COUNTS:
            raise ValueError('Incomplete Abbott-Smith database')
        return counts


def status():
    full = PACK.is_file()
    if full:
        stat = PACK.stat()
        entries, senses = _checked_counts(PACK, stat.st_mtime_ns, stat.st_size)
    else:
        entries, senses = len({r['entry'] for r in _starter()}), len(_starter())
    return dict(id=SOURCE, title=TITLE, source=SOURCE, entries=entries, senses=senses, full=full, edition=EDITION,
                url=URL, revision=REVISION, license=LICENSE, attribution=ATTRIBUTION,
                installed_bytes=(PACK if full else STARTER).stat().st_size, download_bytes=SIZE)


def _write(db, rows):
    db.execute(SCHEMA)
    db.execute('CREATE INDEX IF NOT EXISTS lexicon_lemma ON lexicon(lemma)')
    db.execute('DELETE FROM lexicon WHERE source=?', (SOURCE,))
    db.executemany('INSERT INTO lexicon VALUES (' + ','.join(':' + c for c in COLUMNS) + ')', rows)


def copy_to(db):
    """Copy lexical evidence to the native research database within the caller's transaction."""
    if PACK.is_file():
        with closing(_open(PACK)) as source:
            source.row_factory = sqlite3.Row
            if _counts(source) != COUNTS:
                raise ValueError('Incomplete Abbott-Smith database')
            rows = source.execute('SELECT * FROM lexicon ORDER BY rowid')
            _write(db, rows)
    else:
        _write(db, _starter())
    import bdb_lexicon
    bdb_lexicon.copy_to(db)
    return db.execute('SELECT count(*) FROM lexicon WHERE source=?', (SOURCE,)).fetchone()[0]


def _starter_bytes(data, lemmas):
    items = [[r['entry'], r['sense'], r['page'], r['url'].split('#L')[-1], r['text']]
             for r in _parse(data) if r['lemma'] in lemmas]
    return ('[\n' + ',\n'.join(json.dumps(item, ensure_ascii=False) for item in items) + '\n]\n').encode()


def install(data: bytes):
    """Accept only the pinned XML, then validate the staged database before replacement."""
    with TemporaryDirectory(dir=ROOT) as folder:
        staged = Path(folder) / PACK.name
        with closing(sqlite3.connect(staged)) as db, db:
            _write(db, _parse(data))
        with closing(_open(staged)) as db:
            if _counts(db) != COUNTS or db.execute('PRAGMA integrity_check').fetchone() != ('ok',):
                raise ValueError('Invalid Abbott-Smith import')
        os.replace(staged, PACK)


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--install', action='store_true', help='Install the pinned 5,698,817-byte XML')
    cli.add_argument('--xml', type=Path, help='Use a previously downloaded XML for --install')
    cli.add_argument('lemma', nargs='?')
    args = cli.parse_args()
    if args.install:
        if args.xml:
            install(args.xml.read_bytes())
        else:
            with urlopen(DOWNLOAD, timeout=90) as response:
                install(response.read(SIZE + 1))
    print(json.dumps(lookup(args.lemma) if args.lemma else status(), ensure_ascii=False, indent=2))
