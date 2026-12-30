"""Replay an exact window from an identifiable record under current permissions."""
from contextlib import closing
from hashlib import sha256
import json
import re
import sqlite3
from urllib.parse import quote, unquote

import emmaus
import history_search
import numa


def inventory(home):
    path = home / "history.db"
    if not path.is_file():
        return []
    try:
        with closing(sqlite3.connect(path.as_uri()+"?mode=ro", uri=True)) as db:
            return [dict(work=work, books=books, entries=entries, scope="Indexed entries. Ranges follow the edition.")
                    for work, books, entries in db.execute(
                        "SELECT work,count(distinct book),count(*) FROM readings GROUP BY work ORDER BY work")]
    except sqlite3.Error:
        return [dict(status="unavailable")]


def _record(home, origin, key):
    if origin == 'curated':
        records = json.loads(numa.DATA.read_text(encoding='utf-8'))
        row = next((r for r in records if r.get('id') == key and numa._eligible(r) and r['text']), None)
        return history_search.curated_record(row) if row else None
    if origin == 'emmaus' and key.startswith('emmaus:commentary:'):
        row = emmaus.verify(key)
        return history_search.emmaus_record(row) if row and row['work'] in history_search.HISTORICAL else None
    if origin == 'edition':
        work, book, chapter, first, last, _ = key.split('|')
        if work not in history_search.WORKS:
            return None
        path = home / 'history.db'
        with closing(sqlite3.connect(path.as_uri()+'?mode=ro', uri=True)) as db:
            db.row_factory = sqlite3.Row
            rows = db.execute('SELECT * FROM readings WHERE work=? AND book=? AND chapter=? AND start=? AND end=?',
                              (work, book, chapter, first, last))
            for row in rows:
                if history_search.edition_key(row) == key:
                    return history_search.edition_record(row)


def _window(home, profile, origin, key, start, length):
    if not (0 <= start and 0 < length <= 4000):
        return None
    row = _record(home, origin, key)
    if not row or not history_search.permitted(profile, row):
        return None
    # Hash the entire stored record, even when a change lies outside the displayed excerpt.
    encoded = json.dumps([row, start, length], sort_keys=True, ensure_ascii=False).encode()
    digest = sha256(encoded).hexdigest()[:32]
    citation = f'history:{origin}:{quote(key, safe="")}:{start}:{length}:{digest}'
    body = row['excerpt'][start:start+length]
    if len(body) != length:
        return None
    return dict(row, source='history', kind='historical', citation=citation,
                body=body, excerpt=body, excerpt_start=start,
                verification='Verbatim in stored excerpt' if origin == 'curated' else 'Verbatim in stored entry')


def verify(home, profile, citation):
    if len(citation) > 1200:
        return None
    try:
        _, origin, key, start, length, _ = citation.split(':')
        row = _window(home, profile, origin, unquote(key), int(start), int(length))
        if row and row['citation'] == citation:
            return row
    except (OSError, ValueError, sqlite3.Error, KeyError, TypeError, IndexError):
        return None


def attach(home, profile, response):
    for result in response['results']:
        if not result.get('excerpt'):
            result['verification'] = 'Metadata only'
            continue
        try:
            row = _window(home, profile, result['origin'], str(result['record_id']),
                          result.get('excerpt_start', 0), len(result['excerpt']))
        except (OSError, ValueError, sqlite3.Error, KeyError, TypeError, IndexError):
            row = None
        if not row or row['body'] != result['excerpt']:
            return dict(response, status='unavailable', results=[],
                        message='Source changed or could not be rechecked. Retry before quoting.')
        result.update(citation=row['citation'], verification=row['verification'])
    return response


def validate_quotes(groups, rows):
    """Prevent newly written quotations in historical notes from becoming attributed evidence."""
    for section in groups:
        for part in [section, *section.get('alternatives', [])]:
            cited = [rows[i-1] for i in part['refs']]
            if not any(row.get('kind') in ('historical', 'commentary') for row in cited):
                continue
            for field in ('title', 'takeaway', 'note', 'question', 'reading', 'reason', 'weigh'):
                text = part.get(field) or ''
                literals = re.findall(r'[“"]([^”"]+)[”"]', text) + re.findall(r"(?<!\w)['‘](.+?)['’](?!\w)", text, re.S)
                for literal in literals:
                    history = [row for row in cited if row.get('kind') in ('historical', 'commentary')]
                    if len({row.get("author") or row.get("work") for row in history}) > 1:
                        raise ValueError("Cite one author per quoted reading. Put comparisons in separate readings.")
                    if not any(literal in (row.get('body') or row.get('surface') or row.get('text') or '')
                               for row in history):
                        raise ValueError('Quoted wording is absent from the cited records. Paraphrase without '
                                         'quotation marks or supply a verified verbatim excerpt.')
