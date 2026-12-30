"""Build the reader's continuous passage from installed editions, never generated prose."""
import sqlite3

import corpus
import emmaus
import numa
import preferences
import versification

BOOKS = {b.casefold(): b for b in (*corpus.OT.values(), *corpus.NT)}


def _span(reference, rows):
    if reference:
        parsed = numa._range(reference)
        if not parsed:
            raise ValueError("Give one chapter and verse range, such as Luke 4:1–13.")
        book, chapter, first, last = parsed
        if last > 176 or int(chapter) > 150:
            raise ValueError("Check the chapter and verse range.")
        return BOOKS[book], int(chapter), first, last
    # Legacy clients can supply multiple cross-references. Never bridge unrelated verses.
    places = []
    for row in rows:
        if row.get('source') not in ('oshb', 'morphgnt') and row.get('kind') != 'passage':
            continue
        book, ch, v = row['book'], row['chapter'], row['verse']
        if row['source'] == 'oshb' or row.get('translation') == 'HEB':
            ch, v = versification.eng(book, ch, v)
        if v and (not places or places[0][:2] == (book, ch)):
            places.append((book, ch, v))
    if places:
        book, ch, start = places[0]
        numbers = {v for _, _, v in places}
        end = start
        while end + 1 in numbers:
            end += 1
        return book, ch, start, end


def reading(api, snapshot, reference, rows):
    profile = snapshot['profile']
    if not preferences.permitted(profile, 'passage', False):
        return None
    span = _span(reference, rows)
    if not span:
        return None
    book, chapter, start, end = span
    code = profile['translation']
    label = f'{book} {chapter}:{start}' + (f'–{end}' if start != end else '')
    result = dict(label=label, book=book, chapter=chapter, start=start, end=end,
                  translation=code, verses=[], missing=[])
    if code not in next((s['translations'] for s in snapshot['sources'] if s['id']=='emmaus'), []):
        result['notice'] = f'Your saved translation {code} is unavailable. Choose another in preferences.'
        return result
    hebrew = book in corpus.OT.values()
    source = 'oshb' if hebrew else 'morphgnt'
    native = {}
    issues = []
    for v in range(start, end+1):
        try:
            native[v] = versification.mt(book, chapter, v)
        except ValueError:
            issues.append(f'No unique Hebrew alignment for verse {v}.')
    edition = native if code == 'HEB' else {v: (chapter,v) for v in range(start,end+1)}
    by_number = {}
    originals = {}
    try:
        for ch, first, last in _runs(edition.values(), 176):
            offset = 0
            while True:
                page = emmaus.query('passage', book=book, chapter=ch, start=first, end=last,
                                    translation=code, offset=offset, limit=80)
                for row in page['entries']:
                    if row['translation'] == code and row['body'].strip():
                        by_number[ch,row['verse']] = row
                if 'next_offset' not in page:
                    break
                offset = page['next_offset']
    except (ValueError, OSError, sqlite3.Error):
        issues.append(f'Unable to retrieve this reading in {code}.')
    if source in api.active(profile) and by_number:
        try:
            for ch, first, last in _runs(native.values(), 25):
                offset = 0
                while True:
                    page = api.study_passage(book, ch, first, last, offset=offset,
                                             sources=[source], numbering='source')
                    for token in page['tokens']:
                        originals.setdefault((ch,token['verse']), []).append({
                            k:token[k] for k in ('surface','lemma','grammar','citation','position')})
                    if 'next_offset' not in page:
                        break
                    offset = page['next_offset']
        except (ValueError, OSError, sqlite3.Error):
            issues.append('Some original-language evidence could not be retrieved.')
    for v in range(start, end+1):
        row = by_number.get(edition.get(v))
        if not row:
            result['missing'].append(v)
            continue
        if not result['verses']:
            result.update(edition=row['edition'], attribution=row['attribution'],
                          license=row['license'], direction=row['direction'], source=source)
        ch, number = native.get(v, (None,None))
        result['verses'].append(dict(verse=v, native=number, native_chapter=ch, body=row['body'],
                                     citation=row['citation'], locator=row['locator'],
                                     words=originals.get((ch,number), [])))
    if result['missing']:
        issues.append(f'{code} unavailable at verse(s) ' + ', '.join(map(str,result['missing'])))
    if issues:
        result['notice'] = ' '.join(issues)
    return result


def _runs(coordinates, limit):
    """Split at chapter boundaries, omitted verses and tool limits."""
    ch = first = last = None
    for chapter, verse in coordinates:
        if ch == chapter and verse == last + 1 and verse - first < limit:
            last = verse
        else:
            if ch is not None:
                yield ch, first, last
            ch, first, last = chapter, verse, verse
    if ch is not None:
        yield ch, first, last
