"""Bounded, read-only study evidence. Every citation comes from an edition tool."""
from collections import Counter, defaultdict
import re

import preferences
import research


def _fields(row, keys):
    return {k: row[k] for k in keys.split() if k in row}


def _excerpt(row, key, limit):
    record = _fields(row, 'source edition title locator lemma entry page sense work citation')
    record[key] = row[key][:limit]
    if len(row[key]) > limit:
        record['truncated'] = True
    return record


def _lemma(t):
    return t.get('strong') or t['lemma']


def _content(t):
    return bool(re.search(r'\b(verb|noun|adjective)\b', t['grammar'], re.I))


def _token(t):
    return _fields(t, 'source book chapter verse position surface lemma strong morph grammar citation')


def _read(api, book, chapter, start, end):
    page = api.study_passage(book, chapter, start, end)
    tokens = list(page['tokens'])
    first = page
    while 'next_offset' in page:
        page = api.study_passage(book, chapter, start, end, offset=page['next_offset'])
        tokens.extend(page['tokens'])
    return first, tokens


def _lines(tokens, source):
    groups = defaultdict(list)
    for t in tokens:
        if t['source'] == source:
            groups[t['requested_verse']].append(t)
    return groups


def _line(words, anchor=None):
    # The ID belongs to one word. Never present it as a citation for the entire verse.
    anchor = anchor or next((t for t in words if _content(t)), words[0])
    line = _fields(words[0], 'source book chapter verse requested_verse')
    text = ' '.join(t['surface'] for t in words)
    line.update(text=text[:600], anchor=_fields(anchor, 'position surface citation'))
    if len(text) > 600:
        line['truncated'] = True
    return line


def _lexical(api, words, active, focus, word):
    source = words[0]['source']
    dictionary = 'bdb' if source == 'oshb' else 'abbott-smith'
    counts = Counter(map(_lemma, words))
    choices = [t for t in words if t['requested_verse'] == focus] if focus else words
    if word is not None:
        choices = [t for t in choices if t['position'] == word]
        if not choices:
            raise ValueError('Word position unavailable in the selected edition and verse.')
    else:
        choices = sorted((t for t in choices if _content(t)),
                         key=lambda t: (-counts[_lemma(t)], 'verb' not in t['grammar'].lower()))
    seen, rows = set(), []
    for t in choices:
        key = _lemma(t)
        if key in seen:
            continue
        seen.add(key)
        row = dict(_token(t), passage_count=counts[key], entries=[])
        if dictionary in active and key:
            result = api.lookup_lexicon(key, dictionary)
            candidates = result['entries']
            if dictionary == 'bdb':
                import bdb_detail
                outlines = [e for e in candidates if e.get('sense') == 'entry outline']
                head = bdb_detail.headword(outlines[0]['text']) if outlines else ''
                matches = [e for e in candidates if e.get('revision') == bdb_detail.REV and
                           'part 1/' in e['sense'] and head and bdb_detail.headword(e['text']) == head]
                candidates = outlines + matches
                if len(candidates) < len(result['entries']):
                    row['lookup_hint'] = 'Inspect lookup_lexicon for other parts or candidate entries. Check the sense.'
            row['entries'] = [_excerpt(e, 'text', 440) for e in candidates[:2]]
            row['more_senses'] = len(result['entries']) > 2 or 'next_offset' in result
        rows.append(row)
        if len(rows) == 4:
            break
    return rows


def _grammar(words, focus):
    # Keep particles and commands even when a range contains many narrative verbs.
    def priority(t):
        if t['lemma'] in ('εἰ', 'ἐάν', 'ἵνα', 'ὅτι', 'μή', 'οὐ') or _lemma(t) in ('518', '3808'):
            return 0
        if re.search(r'\b(imperative|subjunctive|jussive|cohortative)\b', t['grammar']):
            return 1
        if re.search(r'\bverb\b', t['grammar'], re.I):
            return 2
        return 3

    ranked = [(priority(t), i, t) for i, t in enumerate(words)
              if focus is None or t['requested_verse'] == focus]
    selected = sorted(ranked)[:20]
    return [_token(t) for rank, _, t in sorted(selected, key=lambda item: item[1]) if rank < 3]


def _sample(groups, focus):
    if focus:
        return [focus]
    # Include possible citation formulas as well as the beginning, middle and end.
    verses = list(groups)
    marked = [v for v, row in groups.items()
              if any(t['lemma'] in ('γράφω', 'γραφή', 'βίβλος') for t in row)]
    return list(dict.fromkeys([*marked[:3], verses[0], verses[-1],
                               verses[len(verses)//2]]))[:6]


# Superscription offsets checked against SIL's English versification, v2.0:
# https://github.com/sillsdev/libpalaso/blob/master/SIL.Scripture/Resources/eng.vrs.txt
# Psalm 13 is not one-to-one: English 5 and 6 share the final Hebrew verse.
_SINGLE_HEADING = frozenset({
    3, 4, 5, 6, 7, 8, 9, 12, 13, 18, 19, 20, 21, 22, 30, 31, 34, 36, 38,
    39, 40, 41, 42, 44, 45, 46, 47, 48, 49, 53, 55, 56, 57, 58, 59, 61,
    62, 63, 64, 65, 67, 68, 69, 70, 75, 76, 77, 80, 81, 83, 84, 85, 88,
    89, 92, 102, 108, 140, 142,
})


def _psalm(book):
    return book.strip().casefold() in ('psalm', 'psalms')


def _heading(book, chapter):
    if not _psalm(book):
        return 0
    if chapter in (51, 52, 54, 60):
        return 2
    return int(chapter in _SINGLE_HEADING)


def _english(book, chapter, native):
    """Emmaus references use English coordinates. Never guess at split verses."""
    if _psalm(book) and chapter == 13 and native >= 6:
        return None
    value = native - _heading(book, chapter)
    return value if value > 0 else None


def _related(api, book, chapter, sample, groups, tokens, source, out):
    # Query by verse. A single Emmaus range page can contain only the first verse.
    refs = []
    for v in sample:
        english = _english(book, chapter, v)
        if english is None:
            continue
        try:
            page = api.emmaus_study('cross_refs', book=book, chapter=chapter, start=english,
                                     limit=8, requested=False)
        except ValueError as exc:
            out['limitations'].append('Cross-reference coverage unavailable: '+str(exc))
            break
        for rank, r in enumerate(page.get('entries', [])):
            match = re.fullmatch(r'(.+) (\d+):(\d+)(?: ff\.)?', r['target'])
            if match:
                refs.append((rank, v, match[1], int(match[2]), int(match[3]), r))
    seen = set()
    for _, v, target, ch, first, r in sorted(refs, key=lambda item: item[0]):
        if (target, ch, first) in seen:
            continue
        seen.add((target, ch, first))
        out['cross_references'].append(_fields(r, 'locator target range_note citation'))
        if len(seen) == 8:
            break
        if len(seen) > 6 or len(out['parallels']) == 3:
            continue
        # A range endpoint may be in another chapter. Read only the recorded start.
        if ch > 151 or first > 176 or not ch or not first:
            continue
        if _psalm(target) and (ch > 150 or (ch == 13 and first >= 5)):
            continue
        page = api.study_passage(target, ch, first + _heading(target, ch))
        if 'next_offset' in page:
            continue
        right = page['tokens']
        # Prefer the base language. For Hebrew/NT comparisons use the actual Greek
        # OT wording, never a positional match or a translated Hebrew lemma.
        left_sources = [source] + (['lxx'] if source == 'oshb' else [])
        pair = next(((s, other) for s in left_sources for other in (s, 'lxx', 'morphgnt')
                     if (s == 'oshb') == (other == 'oshb')
                     and any(t['source'] == s and t['requested_verse'] == v for t in tokens)
                     and any(t['source'] == other for t in right)), None)
        if not pair:
            continue
        left_words = groups[v] if pair[0] == source else _lines(tokens, pair[0])[v]
        right_words = [t for t in right if t['source'] == pair[1]]

        def coordinates(t):
            return dict(_fields(t, 'source book chapter'), start=t['verse'])

        comparison = api.compare_passages(coordinates(left_words[0]), coordinates(right_words[0]))
        shared = {s['lemma'] for s in comparison['shared']}
        matches = [t for t in left_words if _content(t) and _lemma(t) in shared]
        if not matches:
            continue
        a = matches[0]
        b = next((t for t in right_words if _lemma(t) == _lemma(a)),None)
        if not b:
            continue
        out['parallels'].append(dict(left=_line(left_words, a), right=_line(right_words, b),
                                     shared=list(dict.fromkeys(map(_lemma, matches)))[:8],
                                     warnings=page['warnings']))
    if out['cross_references']:
        out['limitations'].append('Emmaus links are candidates in its own numbering. Only target starts are checked. Shared lemmas alone cannot establish quotation or dependence.')


def gather(api, book, chapter, start, end=None, verse=None, word=None, numbering="hebrew"):
    """Collect a passage and selected evidence under the current reader's automatic permissions."""
    end = start if end is None else end
    if verse is not None and not start <= verse <= end:
        raise ValueError('Focus verse must be in the study range.')
    if word is not None:
        if word < 1 or (verse is None and start != end):
            raise ValueError('Choose a verse and a one-based word position.')
        verse = start if verse is None else verse

    if numbering not in ('hebrew', 'english'):
        raise ValueError('Choose hebrew or english numbering.')
    offset = _heading(book, chapter)
    if numbering == 'english':
        if not _psalm(book) or not (1 <= chapter <= 150 and 1 <= start <= end):
            raise ValueError('English numbering requires a Psalm 1–150 with positive verse numbers.')
        if chapter == 13 and end >= 5:
            raise ValueError('English Psalm 13:5–6 share Hebrew 13:6. Request Hebrew 13:6 together.')
        start += offset
        end += offset
        if verse is not None:
            verse += offset

    page, tokens = _read(api, book, chapter, start, end)
    p = page['profile']
    active = api.active(p)
    limits = list(page['warnings'])
    out = dict(passage=dict(book=book, chapter=chapter, start=start, end=end),
               verses=[], questions=[], lexical=[], grammar_landmarks=[], syntax=[], cross_references=[], parallels=[],
               commentary=[], limitations=limits, guidance=p['guidance'])
    if _psalm(book):
        out['passage'].update(numbering=numbering, hebrew_start=start, hebrew_end=end)
        if offset:
            limits.append(f'Psalm {chapter} has {offset} Hebrew heading verse(s). '
                          'Native citations, syntax, question wording and study_passage use edition numbers. '
                          'Use numbering="english" in research_passage for ordinary English Psalm references.')
        if numbering == 'english':
            out['passage'].update(start=start-offset, end=end-offset)
    available = {t['source'] for t in tokens if t['source'] in active}
    if not available:
        limits.append('No original text in automatically permitted coverage for this passage.')
        return out
    source = min(available, key=lambda s: (p.get('levels', {}).get(s) == 'secondary',
                                           research.TEXTS.index(s)))
    groups = _lines(tokens, source)
    if verse is not None and verse not in groups:
        raise ValueError('Focus verse unavailable in the selected edition.')
    words = [t for row in groups.values() for t in row]
    book = words[0]['book']
    edition = next(s for s in page['sources'] if s['id'] == source)
    out['passage'].update(book=book, source=source, edition=edition['edition'],
                          scope=edition.get('scope'), words=len(words),
                          missing_verses=page['missing_verses'].get(source, []),
                          focus_verse=verse, focus_word=word)
    out['verses'] = [_line(row) for row in groups.values()]
    if _psalm(book):
        for line in out['verses']:
            line['hebrew_verse'] = line['requested_verse']
            line['english_verse'] = _english(book, chapter, line['hebrew_verse'])
            if numbering == 'english':
                line['requested_verse'] = line['english_verse']
        if numbering == 'english':
            out['passage']['focus_verse'] = verse-offset if verse is not None else None
            out['passage']['missing_verses'] = [v-offset for v in out['passage']['missing_verses']]
    out['grammar_landmarks'] = _grammar(words, verse)
    import study_questions
    scoped=[t for t in words if verse is None or t['requested_verse']==verse]
    out['questions']=study_questions.questions(api,book,chapter,verse or start,verse or end,tokens=scoped)
    out['lexical'] = _lexical(api, words, active, verse, word)
    limits.append('Verse anchors identify one word. Grammar landmarks are selective. Counts cover this passage only. Evaluate dictionary senses in context.')
    if not any(row['entries'] for row in out['lexical']):
        limits.append('No exact permitted dictionary evidence for the selected forms.')
    sample = _sample(groups, verse)
    out['sampled_verses'] = [v-offset for v in sample] if numbering == 'english' else sample
    if 'macula' in active and source in ('morphgnt', 'oshb'):
        for v in sample[:3]:
            result = api.syntax_study(book, chapter, v)
            out['syntax'].extend(_excerpt(r, 'body', 1250) for r in result['entries'][:1])
    if out['syntax']:
        limits.append('MACULA roles may describe a phrase. Syntax uses its own word numbering.')
    else:
        limits.append('No permitted clause analysis retrieved. Morphology alone cannot establish syntax.')
    if preferences.permitted(p, 'cross_refs', False):
        _related(api, book, chapter, sample, groups, tokens, source, out)
    if not out['cross_references']:
        limits.append('No permitted cross-references retrieved for the sampled verses.')
    first = _english(book, chapter, verse or max(start, offset + 1))
    last = _english(book, chapter, verse or end)
    if first and last and preferences.permitted(p, 'commentary', False):
        core = next(s for s in page['sources'] if s['id'] == 'emmaus')
        works = [w for w in core['commentators'] if preferences.permitted(p, 'commentary', False, w)]
        works.sort(key=lambda w: p['commentators'].get(w, p['collections']['commentary']) == 'secondary')
        for work in works[:6]:
            try:
                result = api.emmaus_study('commentary', query=work, book=book, chapter=chapter,
                                          start=first, end=last, limit=1, requested=False)
            except ValueError:
                break
            out['commentary'].extend(_excerpt(r, 'body', 700) for r in result.get('entries', [])[:1])
            if len(out['commentary']) == 2:
                break
    if not out['commentary']:
        limits.append('No automatic commentary retrieved under current preferences and coverage.')
    return out
