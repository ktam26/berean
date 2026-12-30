"""Derived study aids. Source spellings, tags and citation coordinates stay intact."""
from functools import lru_cache
import re
import unicodedata

import corpus
import versification


# OSHB uses slash-separated prefixes, a space before an augmented letter and
# '+' on a nonfinal token of a multiword lemma. Counts are always of tokens.
_STRONG = re.compile(r'(?:[bcdiklms]/)*[Hh]?0*([1-9][0-9]{0,3})\s*([a-zA-Z]?)\+?')


def strong_id(lemma):
    match = _STRONG.fullmatch(lemma.strip())
    return match[1] + match[2].lower() if match else ''


def lemma_filter(db, source, lemma, alias='t', exact=False):
    """Return parameterized SQL for a caller that already restricts the source."""
    if alias not in ('t', 'n'):
        raise ValueError('Unknown token alias')
    lemma = unicodedata.normalize('NFC', lemma.strip())
    key = strong_id(lemma) if source == 'oshb' and not exact else ''
    if not key:
        return f'{alias}.lemma=?', [lemma]

    # Resolve just once, even for a correlated proximity query. Keep the final
    # token lookup indexable on (lemma,source) without migrating existing packs.
    number = key.rstrip('abcdefghijklmnopqrstuvwxyz')
    rows = db.execute("SELECT DISTINCT lemma FROM tokens WHERE source='oshb' AND instr(lemma,?)>0",
                      (number,))
    keys = re.compile(key + ('[a-z]?' if number == key else ''))
    forms = [raw for raw, in rows if keys.fullmatch(strong_id(raw))]
    if not forms:
        return '0', []
    return f"{alias}.lemma IN ({','.join('?' for _ in forms)})", forms


# Open Scriptures Hebrew Bible Project, CC BY 4.0, abbreviated/expanded here.
# https://hb.openscriptures.org/parsing/HebrewMorphologyCodes.html
_STEM = {
    'H': dict(zip('qNpPhHtoOrmMkKQlLfDjiucvwyz', (
        'qal niphal piel pual hiphil hophal hithpael polel polal hithpolel poel poal '
        'palel pulal qal-passive pilpel polpal hithpalpel nithpael pealal pilel '
        'hothpaal tiphil hishtaphel nithpalel nithpoel hithpoel').split())),
    'A': dict(zip('qQupPMahseHitvwozrfbcmlLOG', (
        'peal peil hithpeel pael ithpaal hithpaal aphel haphel saphel shaphel hophal '
        'ithpeel hishtaphel ishtaphel hithaphel polel ithpoel hithpolel hithpalpel '
        'hephal tiphel poel palpel ithpalpel ithpolel ittaphal').split())),
}
_CONJUGATION = {
    'p': 'perfect (qatal)', 'q': 'sequential perfect (weqatal)', 'i': 'imperfect (yiqtol)',
    'w': 'sequential imperfect (wayyiqtol)', 'h': 'cohortative', 'j': 'jussive',
    'v': 'imperative', 'r': 'active participle', 's': 'passive participle',
    'a': 'infinitive absolute', 'c': 'infinitive construct',
}
_TYPE = {
    'C': 'conjunction', 'D': 'adverb', 'R': 'preposition', 'Rd': 'preposition with definite article',
    'Aa': 'adjective', 'Ac': 'cardinal number', 'Ag': 'gentilic adjective', 'Ao': 'ordinal number',
    'Nc': 'common noun', 'Ng': 'gentilic noun', 'Np': 'proper noun', 'Nx': 'noun',
    'Pd': 'demonstrative pronoun', 'Pf': 'indefinite pronoun', 'Pi': 'interrogative pronoun',
    'Pp': 'personal pronoun', 'Pr': 'relative pronoun', 'Sp': 'pronominal suffix',
    'Sd': 'directional he', 'Sh': 'paragogic he', 'Sn': 'paragogic nun',
    'T': 'particle', 'Ta': 'particle of affirmation', 'Td': 'definite article',
    'Te': 'particle of exhortation', 'Ti': 'interrogative particle', 'Tj': 'interjection',
    'Tm': 'demonstrative particle', 'Tn': 'negative particle', 'To': 'direct object marker',
    'Tr': 'relative particle',
}
_PERSON = {'1': 'first person', '2': 'second person', '3': 'third person'}
_GENDER = {'m': 'masculine', 'f': 'feminine', 'b': 'both genders', 'c': 'common gender'}
_NUMBER = {'s': 'singular', 'p': 'plural', 'd': 'dual'}
_STATE = {'a': 'absolute', 'c': 'construct', 'd': 'determined'}
_NOMINAL = (_GENDER, _NUMBER, _STATE)
_PERSONAL = (_PERSON, _GENDER, _NUMBER)


def _segment(language, part):
    if part.startswith('V') and len(part) >= 3:
        kind = part[2]
        label = f'verb, {_STEM[language][part[1]]}, {_CONJUGATION[kind]}'
        fields = () if kind in 'ac' else _NOMINAL if kind in 'rs' else _PERSONAL
        codes = part[3:]
    else:
        label, codes = _TYPE[part[:2]], part[2:]
        if part[0] in 'AN' and part != 'Np':
            fields = _NOMINAL
        elif part.startswith('Sp') or (part[0] == 'P' and codes):
            fields = _PERSONAL
        else:
            fields = ()
    if len(fields) != len(codes):
        raise ValueError('Unexpected morphology length')
    return ', '.join([label] + [f[c] for f, c in zip(fields, codes) if c != 'x'])


# Expansions of the abbreviations present in the pinned OpenScriptorium pack.
_LXX = {
    'aor': 'aorist', 'imperf': 'imperfect', 'pres': 'present', 'perf': 'perfect',
    'fut': 'future', 'futperf': 'future perfect', 'plup': 'pluperfect',
    'ind': 'indicative', 'inf': 'infinitive', 'imperat': 'imperative', 'subj': 'subjunctive',
    'opt': 'optative', 'ptc': 'participle', 'act': 'active', 'mid': 'middle', 'pass': 'passive',
    '1st': 'first person', '2nd': 'second person', '3rd': 'third person',
    'masc': 'masculine', 'fem': 'feminine', 'neut': 'neuter', 'sg': 'singular', 'pl': 'plural',
    'nom': 'nominative', 'gen': 'genitive', 'dat': 'dative', 'acc': 'accusative',
    'voc': 'vocative', 'comp': 'comparative', 'superl': 'superlative',
}


@lru_cache(maxsize=8192)
def grammar(source, raw):
    """Explain supplied tags without resolving ambiguity or inferring new features."""
    if source == 'morphgnt':
        return corpus.decode_morph(raw)
    if source == 'swete':
        return raw
    if source == 'oshb' and raw:
        try:
            language = {'H': 'Hebrew', 'A': 'Aramaic'}[raw[0]]
            return language + ' · ' + ' + '.join(_segment(raw[0], p) for p in raw[1:].split('/'))
        except (ValueError, KeyError):
            return ''
    if source == 'lxx':
        body, bracket, confidence = raw.partition(' [')
        terms = []
        for word in body.replace('proper noun', 'proper_noun').split():
            if word == 'ptc' and 'participle' in terms:
                continue
            terms.append(' or '.join(_LXX.get(w, w.replace('_', ' ')) for w in word.split('/')))
        return ', '.join(terms) + bracket + confidence
    return ''


# Conventional Psalm numbering checked against the two pinned editions.
# https://www.oca.org/liturgics/outlines/septuagint-numbering-psalms
# Each interval is (first MT verse, last MT verse, Greek Psalm, verse offset).
# Bound both ends of merged Psalms so e.g. 9:22 never spills into Hebrew 10.
_PSALMS = {
    9: [(1, 21, 9, 0)], 10: [(1, 18, 9, 21)],
    114: [(1, 8, 113, 0)], 115: [(1, 18, 113, 8)],
    116: [(1, 9, 114, 0), (10, 19, 115, -9)],
    147: [(1, 11, 146, 0), (12, 20, 147, -11)],
    151: [],
}


def _psalm_ranges(chapter, start, end):
    shift = 11 <= chapter <= 113 or 117 <= chapter <= 146
    for lo, hi, ch, delta in _PSALMS.get(chapter, [(start, end, chapter - int(shift), 0)]):
        first, last = max(lo, start), min(hi, end)
        if first <= last:
            yield ch, first + delta, last + delta, first


@lru_cache(maxsize=1)
def _books():
    return {source: {name.casefold(): name for name in names}
            for source, names in [('oshb', corpus.OT.values()), ('morphgnt', corpus.NT),
                                  ('lxx', [e['book'] for e in corpus.manifest('lxx')]),
                                  ('swete', ['Judges'])]}


def _witnesses(db, book, chapter, start, end):
    base = book.partition(' (')[0]
    return [other for other in _books()['lxx'].values()
            if other != book and other.partition(' (')[0] == base and db.execute(
                "SELECT 1 FROM tokens WHERE source='lxx' AND book=? AND chapter=? "
                "AND verse BETWEEN ? AND ? LIMIT 1", (other, chapter, start, end)).fetchone()]


def _label(chapter, start, end):
    return f'{chapter}:{start}' + (f'–{end}' if start != end else '')


def passage(db, ids, book, chapter, start, end, numbering='hebrew'):
    """Build a source-restricted predicate. Report gaps in the requested numbering."""
    if numbering == 'english':
        if not versification.psalm(book) or start > end:
            raise ValueError('English numbering requires an ordered Psalm range.')
        first = versification.native(book, chapter, start)
        last = versification.native(book, chapter, end)
        where, args, meta = passage(db, ids, book, chapter, first, last, 'hebrew')
        # The SQL and edition references remain native. Only request coordinates change.
        shift = first - start
        for ref in meta['references']:
            ref['requested_start'] -= shift
            ref['requested_end'] -= shift
        for source, gaps in meta['missing_verses'].items():
            meta['missing_verses'][source] = [v - shift for v in gaps]
        meta['numbering'] = 'english'
        if shift:
            meta['warnings'].insert(0, f'English Psalm {_label(chapter, start, end)} corresponds to '
                                       f'Hebrew Psalm {_label(chapter, first, last)}.')
        return where, args, meta
    if numbering not in ('hebrew', 'source'):
        raise ValueError("Use numbering='english', 'hebrew' or 'source'")
    key = book.strip().casefold()
    if key == 'psalm':
        key = 'psalms'
    clauses, args, references, warnings, witnesses = [], [], [], [], []
    missing = {}
    for source in dict.fromkeys(ids):
        name = _books().get(source, {}).get(key)
        if not name:
            continue
        ranges = [(chapter, start, end, start)]
        if source == 'lxx':
            witnesses = _witnesses(db, name, chapter, start, end)
            if witnesses:
                warnings.append('Other Greek readings available separately under ' + ', '.join(witnesses) + '.')
            if key == 'psalms' and numbering == 'hebrew':
                ranges = list(_psalm_ranges(chapter, start, end))
                if ranges:
                    labels = ', '.join(_label(c, a, b) for c, a, b, _ in ranges)
                    warnings.append(f'Hebrew Psalm {_label(chapter, start, end)} uses LXX Psalm {labels} '
                                    'for comparison. Verse and word alignment is unverified.')
                else:
                    warnings.append('No Hebrew-to-LXX mapping for this range. Use source numbering for the Greek text.')
            elif key == 'psalms' or ('oshb' in ids and key in _books()['oshb']):
                warnings.append('Each edition uses its own numbering. Matching numbers do not establish verse or word alignment.')
        if source == 'swete' and chapter == 6 and start <= 16 and end >= 12:
            warnings.append('Swete contains selected phrases only. Word numbers restart within each excerpt.')
        gaps = set(range(start, end + 1))
        for ch, first, last, requested in ranges:
            references.append(dict(source=source, book=name, chapter=ch, start=first, end=last,
                                   requested_start=requested, requested_end=requested + last - first))
            clauses.append('(t.source=? AND t.book=? AND t.chapter=? AND t.verse BETWEEN ? AND ?)')
            params = (source, name, ch, first, last)
            args.extend(params)
            present = db.execute('SELECT DISTINCT verse FROM tokens WHERE source=? AND book=? '
                                 'AND chapter=? AND verse BETWEEN ? AND ?', params)
            gaps.difference_update(v + requested - first for v, in present)
        if gaps:
            missing[source] = sorted(gaps)
    where = '(' + ' OR '.join(clauses) + ')' if clauses else '0'
    return where, args, dict(missing_verses=missing, warnings=warnings, witnesses=witnesses,
                             references=references, numbering=numbering)
