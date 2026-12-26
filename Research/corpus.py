"""Build a local, edition-aware word index. No network activity unless --full is set."""
import argparse
from datetime import datetime, timezone
import hashlib
import os
import tempfile
from contextlib import closing
import json
from pathlib import Path
import re
import sqlite3
from urllib.request import Request, urlopen
from urllib.parse import quote
import xml.etree.ElementTree as ET

DATA = Path(__file__).resolve().parent / 'data'
REPOS = {'morphgnt': 'morphgnt/sblgnt', 'oshb': 'openscriptures/morphhb',
         'lxx': 'OpenScriptorium/lxx-morph'}
REVISIONS = {
    'morphgnt': 'aaed91e57c8e4a8dc9a2383e129ca5e75fe6393d',
    'oshb': 'db6c5c9b46b8f39346f10915ddb1a70dcd429901',
    'lxx': 'c91f6b1e8fb3ba37df701e6ae31f675ace71a2b2',
    'swete': 'judges-6-excerpts-v1',
}
CREDITS = {
    'morphgnt': 'Michael W. Holmes, ed. © 2010 Society of Biblical Literature and Logos Bible Software. Parsing and lemmas by J. K. Tauber, ed., MorphGNT: SBLGNT Edition.',
    'oshb': 'Westminster Leningrad Codex. Lemmas and morphology by the Open Scriptures Hebrew Bible Project.',
    'lxx': 'A. Rahlfs, ed. (1935), digital text via Eliran Wong. LXX morphology data by Seth Kushniryk, CC BY 4.0.',
    'swete': 'H. B. Swete, via Bible Hub. Selected phrases with local annotations.',
}
SWETE = 'https://biblehub.com/sepd/judges/6.htm'
LXX_DIR = 'db/seeds/lxx_morph'
GITHUB = 'https://github.com/'
SOURCES = [
    ('morphgnt', 'MorphGNT · Greek New Testament', 'SBLGNT · J. K. Tauber, ed.',
     'Text CC BY 4.0 · parsing and lemmas CC BY-SA 3.0', GITHUB + REPOS['morphgnt']),
    ('oshb', 'Open Scriptures Hebrew Bible', 'Westminster Leningrad Codex',
     'Text public domain · annotations CC BY 4.0', GITHUB + REPOS['oshb']),
    ('lxx', 'Septuagint · OpenScriptorium', 'Rahlfs 1935 · morphology by Seth Kushniryk',
     'Morphology CC BY 4.0', GITHUB + REPOS['lxx']),
    ('swete', 'Septuagint · Swete excerpts', 'H. B. Swete · Judges 6:12–16, selected phrases',
     'Greek text public domain · study annotations local', SWETE),
]

NT = ('Matthew|Mark|Luke|John|Acts|Romans|1 Corinthians|2 Corinthians|Galatians|'
      'Ephesians|Philippians|Colossians|1 Thessalonians|2 Thessalonians|1 Timothy|'
      '2 Timothy|Titus|Philemon|Hebrews|James|1 Peter|2 Peter|1 John|2 John|3 John|'
      'Jude|Revelation').split('|')
OT_CODES = 'Gen Exod Lev Num Deut Josh Judg Ruth 1Sam 2Sam 1Kgs 2Kgs 1Chr 2Chr Ezra Neh Esth Job Ps Prov Eccl Song Isa Jer Lam Ezek Dan Hos Joel Amos Obad Jonah Mic Nah Hab Zeph Hag Zech Mal'.split()
OT = dict(zip(OT_CODES, (
    'Genesis|Exodus|Leviticus|Numbers|Deuteronomy|Joshua|Judges|Ruth|1 Samuel|2 Samuel|'
    '1 Kings|2 Kings|1 Chronicles|2 Chronicles|Ezra|Nehemiah|Esther|Job|Psalms|Proverbs|'
    'Ecclesiastes|Song of Songs|Isaiah|Jeremiah|Lamentations|Ezekiel|Daniel|Hosea|Joel|'
    'Amos|Obadiah|Jonah|Micah|Nahum|Habakkuk|Zephaniah|Haggai|Zechariah|Malachi'
).split('|')))

# Brief, editorial lemma hints. A gloss is not a translation of each occurrence.
GREEK = {
    'μορφή': 'form', 'ἁρπαγμός': 'seizure, something grasped', 'κενόω': 'empty',
    'ἡγέομαι': 'consider, regard', 'ὑπάρχω': 'exist, be', 'ἴσος': 'equal',
    'ταπεινόω': 'humble, lower', 'δοῦλος': 'slave, servant', 'σταυρός': 'cross',
    'ἄγγελος': 'messenger, angel', 'κύριος': 'lord, master', 'θεός': 'God, god',
    'κατάλυμα': 'lodging place, guest room', 'φάτνη': 'manger, feeding trough',
    'εὐδοκία': 'favor, goodwill', 'εἰρήνη': 'peace', 'δόξα': 'glory, honor',
    'σωτήρ': 'savior, deliverer', 'Χριστός': 'Christ, anointed one',
    'εὐαγγελίζω': 'announce good news', 'τίκτω': 'give birth', 'ἐπιβλέπω': 'look upon',
}
HEBREW = {'3068': 'YHWH', '6437': 'turn', '4397': 'messenger, angel',
          '1961': 'be, become', '3478': 'Israel', '3467': 'save, deliver'}

SCHEMA = """
CREATE TABLE IF NOT EXISTS sources(
 id TEXT PRIMARY KEY, title TEXT, edition TEXT, license TEXT, url TEXT);
CREATE TABLE IF NOT EXISTS packs(
 source TEXT PRIMARY KEY REFERENCES sources(id), revision TEXT NOT NULL, attribution TEXT NOT NULL,
 retrieved TEXT NOT NULL, coverage TEXT NOT NULL, checksum TEXT NOT NULL, download_bytes INTEGER,
 installed_bytes INTEGER, scope TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS morphology(morph TEXT PRIMARY KEY, expansion TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS tokens(
 source TEXT NOT NULL REFERENCES sources(id), book TEXT NOT NULL,
 chapter INTEGER NOT NULL, verse INTEGER NOT NULL, position INTEGER NOT NULL CHECK(position>0),
 surface TEXT NOT NULL, lemma TEXT NOT NULL, morph TEXT NOT NULL, gloss TEXT NOT NULL, url TEXT NOT NULL,
 PRIMARY KEY(source,book,chapter,verse,position));
CREATE INDEX IF NOT EXISTS tokens_lemma ON tokens(lemma,source);
CREATE INDEX IF NOT EXISTS tokens_passage ON tokens(book,chapter,verse);
"""
INSERT = 'INSERT INTO tokens VALUES(?,?,?,?,?,?,?,?,?,?)'


def source_url(pack, path):
    return GITHUB + REPOS[pack] + f'/blob/{REVISIONS[pack]}/' + quote(path)


def parse_gnt(text, path, offset=0):
    position = 0
    previous = None
    for line_no, line in enumerate(text.splitlines(), offset + 1):
        if not line.strip():
            continue
        ref, pos, parsing, _, surface, _, lemma = line.split()
        book_no = int(ref[:2])
        if len(ref) != 6 or not 1 <= book_no <= len(NT):
            raise ValueError(f'{path}:{line_no}: unexpected reference {ref}')
        position = position + 1 if ref == previous else 1
        previous = ref
        yield ('morphgnt', NT[book_no - 1], int(ref[2:4]), int(ref[4:]), position,
               surface, lemma, pos + ' ' + parsing, GREEK.get(lemma, ''),
               f'{source_url("morphgnt", path)}#L{line_no}')


def parse_oshb(text, path):
    root = ET.fromstring(text)
    for verse in root.iter():
        if verse.tag.split('}')[-1] != 'verse':
            continue
        code, ch, v = verse.attrib['osisID'].split('.')
        # Keep the written line (ketiv). Nested qere/variant notes are not additional words.
        for n, word in enumerate(verse.findall('{*}w'), 1):
            lemma = word.get('lemma', '')
            surface = ''.join(word.itertext()).replace('/', '')
            yield ('oshb', OT[code], int(ch), int(v), n, surface, lemma, word.get('morph', ''),
                   HEBREW.get(lemma.split('/')[-1], ''),
                   source_url('oshb', path) + '#:~:text=' + quote(verse.attrib['osisID']))


def parse_lxx(text, path):
    # The upstream book file can contain verse subdivisions (e.g. 10:3a).
    # Their words follow the integer verse in file order, retaining exact references via URL.
    positions = {}
    for verse in json.loads(text):
        ref = verse['ref']
        match = re.fullmatch(r'(.+) (\d+):(\d+)[a-zA-Z]*', ref)
        if not match:
            raise ValueError(f'Unsupported LXX reference in {path}: {ref}')
        code, ch, v = match.groups()
        name = Path(path).stem
        # Separate both Greek witnesses and avoid collisions at the shared verse numbers.
        book = {
            'judges-vaticanus-b': 'Judges (Vaticanus B)', 'joshua-vaticanus-b': 'Joshua (Vaticanus B)',
            'tobit-sinaiticus': 'Tobit (Sinaiticus)', 'daniel-theodotion': 'Daniel (Theodotion)',
            'susanna-theodotion': 'Susanna (Theodotion)',
            'bel-and-the-dragon-theodotion': 'Bel and the Dragon (Theodotion)',
            'esther-greek': 'Esther', 'bel-and-the-dragon': 'Bel and the Dragon',
            'psalms-of-solomon': 'Psalms of Solomon', 'letter-of-jeremiah': 'Letter of Jeremiah',
        }.get(name, OT.get(code.replace(' ', ''), name.replace('-', ' ').title()))
        key = book, int(ch), int(v)
        for w in verse['words']:
            positions[key] = positions.get(key, 0) + 1
            lemma = w.get('lemma') or ''
            morph = ' '.join(filter(None, [w.get('pos'), w.get('parsing')]))
            if w.get('confidence'):
                morph += f" [{w['confidence']} confidence]"
            yield ('lxx', *key, positions[key], w['surface'], lemma, morph, GREEK.get(lemma, ''),
                   source_url('lxx', path) + '#:~:text=' + quote(ref))


def bundled():
    for path, offset in [('63-Lk-morphgnt.txt', 1186), ('71-Php-morphgnt.txt', 501)]:
        yield from parse_gnt((DATA / path).read_text('utf-8'), path, offset)
    yield from parse_oshb((DATA / 'Judg.6.xml').read_text('utf-8'), 'wlc/Judg.xml')
    yield from parse_lxx((DATA / 'judges.json').read_text('utf-8'), LXX_DIR + '/judges.json')
    for line in (DATA / 'swete.tsv').read_text('utf-8').splitlines():
        v, n, surface, lemma, morph, gloss = line.split('\t')
        yield ('swete', 'Judges', 6, int(v), int(n), surface, lemma, morph, gloss,
               SWETE + '#:~:text=' + quote(surface))


# Tauber's original eight fields, in source order. Keep the source string separately.
POS = dict(zip('A- C- D- I- N- P- RA RD RI RP RR V- X-'.split(), (
    'adjective', 'conjunction', 'adverb', 'interjection', 'noun', 'preposition',
    'definite article', 'demonstrative pronoun', 'interrogative or indefinite pronoun',
    'personal pronoun', 'relative pronoun', 'verb', 'particle')))
FIELDS = [
    dict(zip('123', ['first person', 'second person', 'third person'])),
    dict(zip('PIFAXY', 'present imperfect future aorist perfect pluperfect'.split())),
    dict(zip('AMP', 'active middle passive'.split())),
    dict(zip('IDSONP', 'indicative imperative subjunctive optative infinitive participle'.split())),
    dict(zip('NGDAV', 'nominative genitive dative accusative vocative'.split())),
    dict(zip('SP', ['singular', 'plural'])), dict(zip('MFN', 'masculine feminine neuter'.split())),
    dict(zip('CS', ['comparative', 'superlative'])),
]


def decode_morph(raw):
    """Expand a MorphGNT tag. Return no analysis for other tag sets or unknown fields."""
    parts = raw.split()
    if len(parts) != 2 or parts[0] not in POS or len(parts[1]) != len(FIELDS):
        return ''
    try:
        values = [mapping[code] if code != '-' else '' for mapping, code in zip(FIELDS, parts[1])]
    except KeyError:
        return ''
    return ', '.join(filter(None, [POS[parts[0]]] + [values[i] for i in (1, 2, 3, 4, 6, 0, 5, 7)]))


def fetch(url, limit):
    with urlopen(Request(url, headers={'User-Agent': 'Berean-Corpus/1'}), timeout=120) as res:
        data = res.read(limit + 1)
    if len(data) > limit:
        raise ValueError(f'Unexpected download size for {url}')
    return data


def manifest(pack):
    entries = json.loads((DATA / f'{pack}.lock.json').read_text('utf-8'))
    count = {'morphgnt': 27, 'lxx': 59, 'oshb': 39, 'samples': 5}[pack]
    if len(entries) != count or len({e['path'] for e in entries}) != count:
        raise ValueError(f'Incomplete {pack} manifest')
    return entries


def checked(data, entry):
    sha = hashlib.sha256(data).hexdigest()
    if sha != entry['sha256'] or len(data) != entry['bytes']:
        raise ValueError(f"Size or checksum mismatch: {entry['path']}")


def payload(pack, entry, cache):
    local = cache / pack / Path(entry['path']).name if cache else None
    if local and local.is_file():
        data = local.read_bytes()
    else:
        url = f"https://raw.githubusercontent.com/{REPOS[pack]}/{REVISIONS[pack]}/{quote(entry['path'])}"
        data = fetch(url, entry['bytes'])
    checked(data, entry)
    if local and not local.exists():
        local.parent.mkdir(exist_ok=True, parents=True)
        with tempfile.NamedTemporaryFile(dir=local.parent, delete=False) as f:
            f.write(data)
        os.replace(f.name, local)
    return data.decode('utf-8-sig')


def coverage(db, pack):
    return {book: dict(tokens=words, chapters=ch, verses=v) for book, words, ch, v in db.execute(
        'SELECT book,count(*),count(distinct chapter),count(distinct chapter*10000+verse) '
        'FROM tokens WHERE source=? GROUP BY book ORDER BY book', (pack,))}


def record_pack(db, pack, entries, full):
    stats = coverage(db, pack)
    if full:
        expected = {e['book']: {k: e[k] for k in ('tokens', 'chapters', 'verses')} for e in entries}
        if len(expected) != len(entries) or expected != stats:
            raise ValueError(f'Unexpected {pack} coverage')
    checksum = hashlib.sha256(''.join(e['sha256'] for e in entries).encode()).hexdigest()
    # Allocated sizes are shared across sources. Report logical UTF-8 payload bytes per pack.
    size = db.execute("""SELECT sum(length(cast((source||book||chapter||verse||position||
        surface||lemma||morph||gloss||url) as blob))) FROM tokens WHERE source=?""", (pack,)).fetchone()[0]
    db.execute('INSERT OR REPLACE INTO packs VALUES (?,?,?,?,?,?,?,?,?)',
               (pack, REVISIONS[pack], CREDITS[pack], datetime.now(timezone.utc).date().isoformat()
                if full else '2026-12-26', json.dumps(stats, sort_keys=True), checksum,
                sum(e['bytes'] for e in entries), size, 'full' if full else 'sample'))


def validate(db):
    if db.execute('PRAGMA quick_check').fetchone() != ('ok',) or db.execute('PRAGMA foreign_key_check').fetchone():
        raise ValueError('Damaged SQLite database')
    if db.execute("""SELECT 1 FROM tokens GROUP BY source,book,chapter,verse
                      HAVING min(position)<>1 OR max(position)<>count(*) LIMIT 1""").fetchone():
        raise ValueError('Discontinuous word positions')
    if db.execute("""SELECT 1 FROM tokens t LEFT JOIN morphology m ON m.morph=t.morph
                    WHERE t.source='morphgnt' AND coalesce(m.expansion,'')='' LIMIT 1""").fetchone():
        raise ValueError('Unknown MorphGNT tag')
    if db.execute("SELECT 1 FROM packs WHERE source='morphgnt' AND scope='full'").fetchone():
        row = db.execute("""SELECT count(*), count(distinct book), count(distinct lemma),
            count(distinct morph) FROM tokens WHERE source='morphgnt'""").fetchone()
        if row != (137554, 27, 5461, 602):
            raise ValueError(f'Unexpected MorphGNT totals {row}')


def populate(db, full, cache):
    db.execute('PRAGMA foreign_keys=ON')
    db.executescript(SCHEMA)
    db.executemany('INSERT INTO sources VALUES(?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET '
                   'title=excluded.title,edition=excluded.edition,license=excluded.license,url=excluded.url',
                   SOURCES)
    files = manifest('samples')
    for e in files:
        checked((DATA / e['path']).read_bytes(), e)
    samples = list(bundled())
    for pack, *_ in SOURCES:
        if pack in full:
            entries = manifest(pack)
            parser = {'morphgnt': parse_gnt, 'oshb': parse_oshb, 'lxx': parse_lxx}[pack]
            db.execute('DELETE FROM tokens WHERE source=?', (pack,))
            for e in entries:
                body = payload(pack, e, cache)
                count = db.executemany(INSERT, parser(body, e['path'])).rowcount
                if not count or count != e['tokens']:
                    raise ValueError(f"Unexpected word count in {e['path']}")
            record_pack(db, pack, entries, True)
        else:
            prior = db.execute('SELECT scope FROM packs WHERE source=?', (pack,)).fetchone()
            if prior == ('full',):
                continue
            if prior is None:
                old_count = db.execute('SELECT count(*) FROM tokens WHERE source=?', (pack,)).fetchone()[0]
                if old_count > sum(r[0] == pack for r in samples):
                    raise ValueError(f'Unversioned {pack} data. Rebuild this source with --full {pack}.')
            db.execute('DELETE FROM tokens WHERE source=?', (pack,))
            db.executemany(INSERT, (r for r in samples if r[0] == pack))
            names = {'morphgnt': [0, 1], 'oshb': [2], 'lxx': [3], 'swete': [4]}[pack]
            record_pack(db, pack, [files[i] for i in names], False)
    tags = db.execute("SELECT distinct morph FROM tokens WHERE source='morphgnt'").fetchall()
    db.execute('DELETE FROM morphology')
    db.executemany('INSERT INTO morphology VALUES (?,?)', ((raw, decode_morph(raw)) for raw, in tags))
    import lexicon
    lexicon.copy_to(db)
    validate(db)


def build(path, full=(), cache=None):
    """Build beside the destination, verify the closed file, then publish in one rename."""
    if set(full) - REPOS.keys():
        raise ValueError('Unknown pack')
    path = Path(path).resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as d:
        stage = Path(d) / 'stage.db'
        with closing(sqlite3.connect(stage)) as db:
            if path.exists():
                with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as old:
                    old.backup(db)
            db.execute('PRAGMA journal_mode=DELETE')
            with db:
                populate(db, full, Path(cache) if cache else None)
        with closing(sqlite3.connect(stage.as_uri() + '?mode=ro', uri=True)) as check:
            counts = dict(check.execute('SELECT source, count(*) FROM tokens GROUP BY source'))
            if not counts or check.execute('PRAGMA quick_check').fetchone() != ('ok',):
                raise ValueError('Staging database did not reopen cleanly')
        os.replace(stage, path)
    return counts


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('path', type=Path)
    cli.add_argument('--cache', type=Path, help='Reuse and store checksum-verified downloads')
    cli.add_argument('--full', nargs='+', choices=tuple(REPOS), default=(),
                     help='Download complete source books from GitHub and replace selected packs')
    args = cli.parse_args()
    print(json.dumps(build(args.path, args.full, args.cache), sort_keys=True))
