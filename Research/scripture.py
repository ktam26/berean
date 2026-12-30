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
    try:
        hebrew = book in corpus.OT.values()
        native_ch, first, last = versification.span(book, chapter, start, end, to_native=True)
        native = dict(zip(range(start, end + 1), range(first, last + 1), strict=True))
        edition = native if code == 'HEB' else {v: v for v in native}
        by_number = {}
        offset = 0
        while True:
            page = emmaus.query('passage', book=book, chapter=native_ch if code=='HEB' else chapter, start=edition[start],
                                end=edition[end], translation=code, offset=offset, limit=80)
            for row in page['entries']:
                if row['translation'] == code and row['body'].strip():
                    by_number[row['verse']] = row
            if 'next_offset' not in page:
                break
            offset = page['next_offset']
        source = 'oshb' if hebrew else 'morphgnt'
        originals = {}
        if source in api.active(profile):
            for lo in range(native[start], native[end]+1, 25):
                offset = 0
                while True:
                    page = api.study_passage(book, native_ch, lo, min(lo+24, native[end]),
                                             offset=offset, sources=[source], numbering='source')
                    for token in page['tokens']:
                        originals.setdefault(token['verse'], []).append({
                            k:token[k] for k in ('surface','lemma','grammar','citation','position')})
                    if 'next_offset' not in page:
                        break
                    offset = page['next_offset']
        for v, number in edition.items():
            row = by_number.get(number)
            if not row:
                result['missing'].append(v)
                continue
            if not result['verses']:
                result.update(edition=row['edition'], attribution=row['attribution'],
                              license=row['license'], direction=row['direction'], source=source)
            result['verses'].append(dict(verse=v, native=native[v], native_chapter=native_ch, body=row['body'],
                                         citation=row['citation'], locator=row['locator'],
                                         words=originals.get(native[v], [])))
        if result['missing']:
            result['notice'] = f'{code} has no text at these verse numbers: ' + ', '.join(map(str,result['missing']))
    except (ValueError, OSError, sqlite3.Error) as exc:
        result['notice'] = f'Unable to align this reading in {code}. Check the edition and verse numbering.'
    return result
