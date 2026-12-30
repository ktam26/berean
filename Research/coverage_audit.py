"""Aggregate-only census of staged SQLite files. No source text leaves this module."""
from collections import Counter, defaultdict
from contextlib import closing
import json
import unicodedata

import emmaus


def _normal(words):
    # Match research.readings, including editorial differences in tokenization.
    return [''.join(c for c in unicodedata.normalize('NFD', w.casefold()) if c.isalpha())
            for w in words]


def _summary(counts, names):
    return dict(books=len(counts), verses=sum(counts.values()),
                ot=sum(n for b,n in counts.items() if 1 <= b <= 39),
                nt=sum(n for b,n in counts.items() if 40 <= b <= 66),
                missing_books=[names[b] for b in sorted(names.keys()-counts.keys())])


def _translations(db, names, sbl):
    translations, comparisons = {}, {}
    for edition in emmaus._translations(db):
        code = edition['code']
        with emmaus._verses(db, edition, 'passage') as store:
            counts = Counter()
            blank = 0
            greek = {}
            for b,c,v,t in store.execute(
                    'SELECT book,chapter,verse,text FROM verses WHERE translation=?', (code,)):
                counts[b] += 1
                if not t or not t.strip():
                    blank += 1
                elif code in ('GRK','BYZ','TR'):
                    greek[names[b].casefold(),c,v] = _normal(t.split())
            translations[code] = dict(_summary(counts, names), blank=blank)
            if code in ('GRK','BYZ','TR'):
                shared = sbl.keys() & greek.keys()
                comparisons[code] = dict(shared=len(shared), sbl_only=len(sbl)-len(shared),
                                         edition_only=len(greek)-len(shared),
                                         different=sum(sbl[k]!=greek[k] for k in shared))
    return translations, comparisons


def _commentaries(db, names, baseline):
    # Compare ranges to actual BSB coordinates, avoiding double-counts across
    # overlapping entries or invented verse numbers in discontinuous chapters.
    result = {}
    for work,entries,books,chapters,blank in db.execute("""
            SELECT work,count(*),count(distinct book),count(distinct printf('%d:%d',book,chapter)),
                   sum(trim(coalesce(body,''),char(9,10,13,32))='')
            FROM commentaries GROUP BY work"""):
        covered = set()
        present = set()
        for b,c,start,end,text in db.execute(
                'SELECT book,chapter,verse_start,verse_end,body FROM commentaries WHERE work=?', (work,)):
            present.add(b)
            if text and text.strip() and start is not None and end is not None:
                covered.update((b,c,v) for v in baseline.get((b,c),()) if start <= v <= end)
        result[work] = dict(entries=entries, books=books, chapters=chapters, blank=blank,
                            missing_books=[names[b] for b in sorted(names.keys()-present)],
                            bsb_coordinates_covered=len(covered))
    return result


def census(db, library):
    names = dict(db.execute('SELECT id,name FROM books'))
    baseline = defaultdict(set)
    for b,c,v in db.execute("SELECT book,chapter,verse FROM verses WHERE translation='BSB'"):
        baseline[b,c].add(v)
    sbl = defaultdict(list)
    for b,c,v,t in library.execute("""SELECT book,chapter,verse,surface FROM tokens
            WHERE source='morphgnt' ORDER BY book,chapter,verse,position"""):
        sbl[b.casefold(),c,v].append(t)
    translations, comparisons = _translations(db, names, {k:_normal(v) for k,v in sbl.items()})
    interlinear = Counter()
    words = blank_glosses = shared = 0
    for b,c,v,n,empty in db.execute("""SELECT book,chapter,verse,count(*),
            sum(trim(coalesce(gloss,''))='') FROM interlinear GROUP BY book,chapter,verse"""):
        interlinear[b] += 1
        words += n
        blank_glosses += empty
        shared += v in baseline.get((b,c),())
    with emmaus._verses(db, None, 'cross_refs') as refs:
        edges, origins = refs.execute("""SELECT count(*),
            count(distinct printf('%d:%d:%d',from_book,from_chapter,from_verse)) FROM cross_refs""").fetchone()
    return dict(revision=db.execute("SELECT value FROM meta WHERE key='built'").fetchone()[0],
                translations=translations, total_verse_rows=sum(t['verses'] for t in translations.values()),
                commentaries=_commentaries(db, names, baseline),
                interlinear=dict(_summary(interlinear, names), tokens=words,
                                 blank_glosses=blank_glosses, bsb_coordinates_covered=shared),
                cross_refs=dict(rows=edges, distinct_origins=origins),
                dictionaries=dict(db.execute('SELECT source,count(*) FROM dictionary GROUP BY source')),
                strongs={src or 'unknown':dict(rows=n, extended=extra) for src,n,extra in db.execute(
                    """SELECT source,count(*),sum(trim(coalesce(extended,''))!='')
                       FROM strongs GROUP BY source""")},
                collections={table:db.execute('SELECT count(*) FROM '+table).fetchone()[0]
                             for table in ('topics','morph','occurrences','plan_days')},
                greek_surface_against_sblgnt=comparisons)


def emit(library, report):
    import lexicon
    import bdb_lexicon
    with emmaus._core() as (db, _):
        data = census(db, library)
    if set(data['translations']) != set(report['translations']):
        raise RuntimeError('Translation inventory changed during census')
    data['lexicons'] = {}
    for module in (lexicon, bdb_lexicon):
        with closing(lexicon._open(module.PACK)) as db:
            entries,senses = db.execute('SELECT count(distinct entry),count(*) FROM lexicon').fetchone()
            stats = dict(entries=entries, senses=senses)
            if module is bdb_lexicon:
                stats['mapped_strongs'] = db.execute('SELECT count(distinct lemma) FROM candidates').fetchone()[0]
                stats['detail_articles'] = db.execute('SELECT count(distinct entry) FROM detail').fetchone()[0]
            data['lexicons'][module.SOURCE] = stats
    data.update(words=report['words'], syntax_verses=report['syntax_verses'], core=report['v3'])
    line = 'COVERAGE_JSON='+json.dumps(data, sort_keys=True, separators=(',',':'))
    if len(line) >= 50000:
        raise RuntimeError('Coverage report too large for CI log')
    print(line)
