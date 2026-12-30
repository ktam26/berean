"""Attach separately verified reading aids to the words cited in a study."""
import json
import re
import unicodedata

import preferences

MAX_RECORDS = 128
MAX_EXTRA_BYTES = 400_000
LEXICONS = {'morphgnt': 'abbott-smith', 'lxx': 'abbott-smith', 'swete': 'abbott-smith',
            'oshb': 'bdb'}
# Abbreviations in Abbott-Smith. A verse citation can prioritize an entry,
# but never establishes a particular contextual sense.
NT = {'Matthew': 'Mt', 'Mark': 'Mk', 'Luke': 'Lk|Lu', 'John': 'Jo', 'Acts': 'Ac',
      'Romans': 'Ro', '1 Corinthians': 'I Co', '2 Corinthians': 'II Co',
      'Galatians': 'Ga', 'Ephesians': 'Eph', 'Philippians': 'Phl', 'Colossians': 'Col',
      '1 Thessalonians': 'I Th', '2 Thessalonians': 'II Th', '1 Timothy': 'I Ti',
      '2 Timothy': 'II Ti', 'Titus': 'Tit', 'Philemon': 'Phm', 'Hebrews': 'He',
      'James': 'Ja', '1 Peter': 'I Pe', '2 Peter': 'II Pe', '1 John': 'I Jo',
      '2 John': 'II Jo', '3 John': 'III Jo', 'Jude': 'Ju', 'Revelation': 'Re'}
GRAMMAR = re.compile(
    r'\b(verbs?|nouns?|adjectives?|imperatives?|indicative|subjunctive|optative|'
    r'infinitives?|participles?|aorist|imperfect|perfect|passive|conditionals?|'
    r'clauses?|syntax|gramma(?:r|tical)|nominative|accusative|dative|genitive|'
    r'qal|niphal|piel|pual|hiphil|hophal|hithpael|construct|suffix|qatal|yiqtol|wayyiqtol|weqatal|jussive|cohortative)\b', re.I)
LEXICAL = re.compile(r'\b(lexic\w+|lemma|headword|gloss|word study|'
                     r'translat\w+|Greek|Hebrew|semantic|rendered|meaning of|can mean|means)\b', re.I)
CONTENT = re.compile(r'\b(verb|noun|adjective)\b', re.I)


def _words(text):
    return set(re.findall(r'\w+', ''.join(c for c in unicodedata.normalize('NFD', text.casefold())
                                          if not unicodedata.combining(c))))


def _targets(section, cited):
    """Prefer named forms, then matching parses. Never infer new token positions."""
    text = ' '.join(section.get(k, '') for k in ('title', 'takeaway', 'note'))
    terms = _words(text)
    grammar = section['kind'] == 'Grammar' or GRAMMAR.search(text)
    lexical = LEXICAL.search(text)
    specific = {m.group().lower().removesuffix('s') for m in GRAMMAR.finditer(text)}
    specific -= {'grammar', 'grammatical', 'syntax', 'clause'}
    # A particle can be the central word even when the note uses English only.
    conditional = 'conditional' in specific
    ranked = []
    for t in cited:
        if t['source'] not in LEXICONS:
            continue
        forms = _words(t['surface'])
        if t['source'] != 'oshb':
            forms.update(_words(t['lemma']))
        named = bool(forms & terms)
        parse = t['grammar']
        particle = conditional and (t['lemma'] in ('εἰ', 'ἐάν') or t.get('strong') in ('518', '518a'))
        matches = any(m.group().lower() in specific for m in GRAMMAR.finditer(parse))
        content = bool(CONTENT.search(parse))
        if named or particle or matches or (content and (lexical or (grammar and not specific))):
            ranked.append(((named, particle or matches, particle or content), t))
    ranked.sort(key=lambda item: item[0], reverse=True)
    # A named or parsed form is a better target than other nouns in the same sentence.
    focused = [t for (named, matches, _), t in ranked if named or matches]
    return focused or [t for _, t in ranked]


def _place(t):
    return t['book'], t['chapter'], t['verse']


def _senses(entries, t):
    if t['source'] == 'oshb':
        # A long article is evidence to inspect, not an automatically selected sense.
        return [e for e in entries if e.get('sense') == 'entry outline'][:1]
    book, chapter, verse = _place(t)
    if book in NT:
        ref = re.compile(rf'(?<!I )\b(?:{NT[book]}) {chapter}:{verse}\b')
        matches = [e for e in entries if ref.search(e['text'])]
        if matches:
            return matches[:2]
    # Never choose a single arbitrary sense from a long list.
    return entries if len(entries) <= 2 else []


def enrich(api, rows, groups):
    """Run inside study_scope. Keep supplied numbers stable and share repeated records."""
    if not groups:
        return
    state = api._snapshot.get()
    profile = state['profile']
    active = set(api.active(profile))
    core = next((s for s in state['sources'] if s['id'] == 'emmaus'), {})
    works = [w for w in core.get('commentators', ())
             if preferences.permitted(profile, 'commentary', False, w)]
    works.sort(key=lambda w: profile['commentators'].get(w, profile['collections']['commentary'])
               == 'secondary')
    index = {r['citation']: r['number'] for r in rows}
    extra = 0
    cache = {}

    def attach(candidate, refs):
        nonlocal extra
        key = candidate['citation']
        if key not in index:
            if len(rows) >= MAX_RECORDS:
                return False
            checked = api.verify_citation(key)
            row = next((r for r in checked.get('entries', []) if r['citation'] == key), None)
            if not checked['verified'] or row != candidate:
                return False
            size = len(json.dumps(row, ensure_ascii=False).encode())
            if size > 64_000 or extra + size > MAX_EXTRA_BYTES:
                return False
            extra += size
            index[key] = len(rows) + 1
            rows.append(dict(row, number=index[key]))
        if index[key] not in refs:
            refs.append(index[key])
        return True

    for section in groups:
        refs = section['refs']
        cited = [rows[n - 1] for n in refs]
        targets = _targets(section, cited)
        for reading in section.get('alternatives', ()):
            words = [rows[n - 1] for n in reading['refs']]
            targets.extend(_targets(dict(title=reading['reading'], note=reading['reason'],
                                         kind='Interpretation'), words))
        places = list(dict.fromkeys(_place(t) for t in targets
                                    if t['source'] in ('morphgnt', 'oshb')))
        gaps = []
        for place in places[:2]:
            book, ch, v = place
            locator = f'{book} {ch}:{v}'
            if any(r['source'] == 'macula' and r['locator'] == locator for r in cited):
                continue
            if place not in cache:
                cache[place] = (api.syntax_study(*place)['entries'] if 'macula' in active else [])
            if not any(attach(e, refs) for e in cache[place] if e['locator'] == locator):
                gaps.append(f'No MACULA analysis attached for {locator}.')

        lemmas = {}
        for t in targets:
            source = LEXICONS[t['source']]
            key = t.get('strong') if source == 'bdb' else unicodedata.normalize('NFC', t['lemma'])
            if key:
                lemmas.setdefault((source, key), t)
        for pair, t in list(lemmas.items())[:4]:
            source, key = pair
            if any(r['source'] == source and r['lemma'] == key for r in cited):
                continue
            if pair not in cache:
                cache[pair] = (api.lookup_lexicon(key, source)['entries'] if source in active else [])
            senses = _senses([e for e in cache[pair] if e['lemma'] == key], t)
            attached = [attach(e, refs) for e in senses]  # Include both readings when documented.
            if not any(attached):
                gaps.append(f'No lexicon entry attached for {t["surface"]}.')
        if gaps:
            section['coverage'] = ' '.join(gaps)

        if not works or section['kind'] not in ('Context', 'Interpretation'):
            continue
        if any(r.get('kind') == 'commentary' for r in cited):
            continue
        anchor = next((r for r in cited if r['source'] in ('morphgnt', 'oshb')
                       or r.get('kind') in ('passage', 'interlinear')), None)
        if not anchor:
            continue
        book, ch, v = _place(anchor)
        if anchor['source'] == 'oshb' or anchor.get('translation') == 'HEB':
            from versification import eng
            ch, v = eng(book, ch, v)
            if v is None:
                continue
        for work in works[:6]:
            key = (work, book, ch, v)
            if key not in cache:
                try:
                    result = api.emmaus_study('commentary', query=work, book=book, chapter=ch,
                                               start=v, end=v, requested=False, limit=1)
                except ValueError:  # Some editions use different books or numbering.
                    break
                cache[key] = result.get('entries', [])
            if any(attach(e, refs) for e in cache[key] if e.get('work') == work):
                break
