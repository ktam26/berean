"""Public-domain BDB, Wong CSV edition. Strong numbers index candidates, not senses."""
from contextlib import closing
from hashlib import sha256
from html.parser import HTMLParser
from io import BytesIO
import json
import re
import sqlite3
import unicodedata
from urllib.request import urlopen
from zipfile import ZipFile

import lexicon

REV = '6e8326c6884f8ef1399c7a365d660da9bb9e2d01'
REPO = 'eliranwong/unabridged-BDB-Hebrew-lexicon'
FILE = 'unabridged-BDB-Hebrew-lexicon.csv'
SIZE = 6735645
DIGEST = '056276bd606cb394a8b5026dfd3401c3a8e27e9d3f858e45a20a48ce520a98e6'
URL = f'https://github.com/{REPO}/blob/{REV}/{FILE}.zip'


class Plain(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)

    def handle_starttag(self, tag, attrs):
        if tag in ('p', 'div', 'br', 'h2', 'li', 'sup'):
            self.parts.append(' ')

    def handle_endtag(self, tag):
        if tag in ('sup', 'div', 'p'):
            self.parts.append(' ')


def chunks(markup):
    # Ignore the dictionary's HTML controls and retain only readable content.
    parser = Plain()
    parser.feed(re.sub(r'<h1>.*?</h1>|<div class="navigation">.*?</div>', ' ', markup, flags=re.S))
    parser.close()
    text = ' '.join(''.join(parser.parts).split())
    while len(text) > 3600:
        stop = text.rfind(' ', 0, 3600)
        if stop < 1:
            stop = 3600
        yield text[:stop]
        text = text[stop:].lstrip()
    if text:
        yield text


def record(key, entry, pos, count, text):
    row = dict(source='bdb', lemma=key, entry=entry, text=text, page='', revision=REV,
               sense=f'Strong’s H{key} · {entry} · part {pos}/{count} · check sense in context',
               edition='Brown–Driver–Briggs · unabridged Hebrew and Aramaic lexicon',
               attribution='Eliran Wong digital edition · plain text in numbered parts',
               license='Public domain text', url=URL)
    digest = sha256(json.dumps(row, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:20]
    row['citation'] = f'bdb:{REV[:12]}:{key}:{entry}:{pos}:{digest}'
    return row


def headword(text):
    letters = ''.join(c for c in unicodedata.normalize('NFD', text[:80])
                      if not unicodedata.combining(c))
    match = re.search(r'[א-ת]+', letters[:26])
    return match.group() if match else ''


def install(db, folder=None):
    if folder:
        data = (folder / (FILE + '.zip')).read_bytes()
    else:
        with urlopen(f'https://raw.githubusercontent.com/{REPO}/{REV}/{FILE}.zip', timeout=120) as stream:
            data = stream.read(SIZE + 1)
    if len(data) != SIZE or sha256(data).hexdigest() != DIGEST:
        raise ValueError('Unexpected unabridged BDB archive')
    db.execute('CREATE TABLE detail (lemma TEXT, entry TEXT, part INTEGER, total INTEGER, body TEXT, PRIMARY KEY(lemma,entry,part))')
    with ZipFile(BytesIO(data)) as archive:
        lines = archive.read(FILE).decode('utf-8-sig').split('\n')
    if lines[0].strip() != 'BDBid\tStrongNumber\tcontent':
        raise ValueError('Changed BDB headings')
    for line in lines[1:]:
        if not line.strip():
            continue
        entry, ids, markup = line.split('\t', 2)
        if not re.fullmatch(r'BDB\d+', entry):
            raise ValueError('Invalid BDB coordinate')
        keys = sorted(set(re.findall(r'H([1-9]\d{0,3})\b', ids)))
        if not keys:
            continue
        parts = list(chunks(markup))
        db.executemany('INSERT INTO detail VALUES(?,?,?,?,?)',
                       ((key, entry, i, len(parts), part) for key in keys for i, part in enumerate(parts, 1)))
    count = db.execute('SELECT count(distinct lemma) FROM detail').fetchone()[0]
    # Order whole articles by agreement with the exact OSHB outline first.
    # Keep all alternatives discoverable. Never treat order as sense selection.
    db.execute('CREATE TABLE candidates (lemma TEXT, entry TEXT, rank INTEGER, PRIMARY KEY(lemma,entry))')
    heads = {key:headword(body) for key,body in db.execute('SELECT lemma,text FROM lexicon')}
    first = db.execute('SELECT lemma,entry,body,total FROM detail WHERE part=1').fetchall()
    db.executemany('INSERT INTO candidates VALUES (?,?,?)',
                   ((key, entry, (10000000 if heads.get(key) and headword(body)==heads[key] else 0)
                     + total*4000 + len(body)) for key, entry, body, total in first))
    print('Unabridged BDB mapped Strong numbers:', count)
    if count < 7000:
        raise ValueError('Incomplete BDB mapping')


def lookup(path, key, offset=0, limit=8):
    if not path.is_file() or not re.fullmatch(r'[1-9]\d{0,3}', key):
        return []
    with closing(lexicon._open(path)) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='detail'").fetchone():
            return []
        return [record(*r) for r in db.execute(
            'SELECT d.* FROM detail d JOIN candidates c USING(lemma,entry) WHERE d.lemma=? '
            'ORDER BY c.rank DESC,d.entry,d.part LIMIT ? OFFSET ?', (key, limit, offset))]


def verify(path, citation):
    match = re.fullmatch(fr'bdb:{REV[:12]}:(\d+):(BDB\d+):(\d{{1,6}}):[0-9a-f]{{20}}', citation)
    if not match or not path.is_file():
        return None
    with closing(lexicon._open(path)) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='detail'").fetchone():
            return None
        row = db.execute('SELECT * FROM detail WHERE lemma=? AND entry=? AND part=?', match.groups()).fetchone()
        result = record(*row) if row else None
        return result if result and result['citation'] == citation else None
