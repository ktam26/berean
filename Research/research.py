"""Read-only analytical tools. Never infer semantic relationships from frequency."""
from collections import defaultdict
from difflib import SequenceMatcher
from functools import lru_cache
import re
import unicodedata

import accuracy
import emmaus
import versification

TEXTS = ('morphgnt', 'oshb', 'lxx', 'swete')


def require(result, source):
    if source not in TEXTS or source not in result['profile']['enabled']:
        raise ValueError("Choose an enabled original-language edition")


@lru_cache(maxsize=16000)
def terms(source, tag):
    return re.sub(r'\[.*?\]', '', accuracy.grammar(source, tag)).casefold()


def filters(db, source, lemma='', morph='', surface='', book='', chapter=0,
            features=None, near_lemma='', distance=5, direction='either', exact=False):
    features = [f.strip().casefold() for f in features or []]
    bounds = {'before':(-distance,-1), 'after':(1,distance), 'either':(-distance,distance)}
    if (source not in TEXTS or not any([lemma, morph, surface, features, book])
            or not 0 <= chapter <= 151 or (chapter and not book)
            or not 1 <= distance <= 25 or direction not in bounds
            or len(features)>10 or '' in features
            or any(len(s)>128 for s in (lemma,morph,surface,book,near_lemma,*features))):
        raise ValueError('Invalid filter. Use a term, grammar feature, morphology or book.')
    clauses, args = ['t.source=?'], [source]
    if lemma:
        sql, values = accuracy.lemma_filter(db, source, lemma, exact=exact)
        clauses.append(sql)
        args.extend(values)
    if surface:
        clauses.append('t.surface=?')
        args.append(unicodedata.normalize('NFC',surface))
    if morph:
        clauses.append('substr(t.morph,1,length(?))=?')
        args.extend([morph,morph])
    if book:
        clauses.append('t.book=? collate nocase')
        args.append('Psalms' if book.strip().lower()=='psalm' else book.strip())
    if chapter:
        clauses.append('t.chapter=?')
        args.append(chapter)
    if features:
        patterns = [re.compile(r'(?<!\w)' + re.escape(f) + r'(?!\w)') for f in features]
        tags = db.execute('select distinct morph from tokens where source=?',(source,))
        matches = [t for t, in tags if all(p.search(terms(source,t)) for p in patterns)]
        if not matches:
            return '0', []
        accepted = set(matches)
        db.create_function('grammar_match',1,lambda code: int(code in accepted),deterministic=True)
        clauses.append('grammar_match(t.morph)')
    if near_lemma:
        sql, values = accuracy.lemma_filter(db, source, near_lemma, alias='n',exact=exact)
        clauses.append("""EXISTS (SELECT 1 FROM tokens n WHERE n.source=t.source AND n.book=t.book
          AND n.chapter=t.chapter AND n.verse=t.verse AND n.position!=t.position
          AND n.position BETWEEN t.position+? AND t.position+? AND (""" + sql + '))')
        args.extend([*bounds[direction],*values])
    return ' AND '.join(clauses),args


def window(db, source, book, chapter, start, end=None):
    if end is None:
        end=start
    if (not isinstance(book,str) or not book.strip() or len(book)>65
            or not all(type(v) is int for v in (chapter,start,end))
            or not 1<=chapter<=151 or not 1<=start<=end<=176 or end-start>=25):
        raise ValueError('Use a single chapter, 1–25 consecutive verses')
    if book.strip().casefold()=="psalm": book="Psalms"
    records = db.execute("""select book,verse,position,surface,lemma,morph from tokens
       where source=? and book=? collate nocase and chapter=? and verse between ? and ?
       order by verse,position""",(source,book.strip(),chapter,start,end)).fetchall()
    if not records:
        raise ValueError('No data for this passage in the selected edition')
    groups=defaultdict(list)
    for t in records:
        lemma=t['lemma']
        if source=='oshb':
            lemma=accuracy.strong_id(lemma) or lemma
        if lemma:
            groups[lemma].append([t['verse'], t['position']])
    scope=db.execute('select scope from packs where source=?',(source,)).fetchone()[0]
    meta=dict(source=source,scope=scope,book=records[0]['book'],chapter=chapter,start=start,end=end,
              words=len(records),missing_verses=sorted(set(range(start,end+1))-{t['verse'] for t in records}))
    return records,groups,meta


def context(db,source,book,chapter,start,end,include_refs):
    records,groups,meta=window(db,source,book,chapter,start,end)
    repeated=[dict(lemma=k,count=len(v),locations=v[:10]) for k,v in
              sorted(groups.items(),key=lambda pair:-len(pair[1])) if len(v)>1]
    verbs=[]
    for t in records:
        grammar=accuracy.grammar(source,t['morph'])
        if re.search(r'\bverb\b',grammar,re.I):
            verbs.append(dict(verse=t['verse'],word=t['position'],form=t['surface'],lemma=t['lemma'],grammar=grammar))
    adjacent={}
    for key,op,direction,point in [('before','<','desc',start),('after','>','asc',end)]:
        row=db.execute(f"""select chapter,verse from tokens where source=? and book=?
            and (chapter,verse) {op} (?,?) order by chapter {direction},verse {direction} limit 1""",
            (source,meta['book'],chapter,point)).fetchone()
        adjacent[key]=list(row) if row else None
    out=dict(passage=meta,adjacent_indexed_references=adjacent,
             repeated_lemmas=repeated[:25],repeated_total=len(repeated),verbal_forms=verbs[:40],
             verbal_total=len(verbs),location_format='[verse, word], one-based in this edition',
             guidance=['Inspect the surrounding unit and repeated vocabulary before proposing a structure.',
                       'Trace subjects, conjunctions and finite verbs. Distinguish possible clause relationships from morphology.',
                       'Read both source passages before proposing an echo. Distinguish historical setting and later reception.',
                       'State a competing reading and identify which words would support it.'])
    if include_refs and source in ('morphgnt','oshb'):
        eng_ch, first, last = versification.span(meta['book'], chapter, start, end)
        if first is None or last is None:
            out['reference_note'] = 'No matching English verse range for this heading or passage.'
            return out
        try:
            refs=emmaus.query('cross_refs',book=meta['book'],chapter=eng_ch,start=first,end=last,limit=10)
        except ValueError:
            out['reference_note']='No comparable Emmaus reference available. Check chapter and verse numbering.'
            return out
        out.update(entries=refs.get('entries',[]),reference_note='Candidate references in Emmaus numbering. Check versification, especially Psalms. Voting is not evidence of quotation.')
    return out


def compare(db,result,left,right):
    windows=[]
    for request in (left,right):
        if not {'book','chapter','start','source'}<=request.keys() or request.keys()-{'book','chapter','start','end','source'}:
            raise ValueError('Each side requires source, book, chapter, start and optionally end')
        require(result,request['source'])
        windows.append(window(db,**request))
    if (left['source']=='oshb') != (right['source']=='oshb'):
        raise ValueError('Compare Greek with Greek or Hebrew with Hebrew. Use separate evidence for translation equivalents.')
    (_,a,x),(_,b,y)=windows
    shared=sorted(a.keys() & b.keys(),key=lambda k:(-min(len(a[k]),len(b[k])),k))
    return dict(left=x,right=y,shared_count=len(shared),
                shared=[dict(lemma=k,left_count=len(a[k]),right_count=len(b[k]),
                             left_positions=a[k][:10],right_positions=b[k][:10]) for k in shared[:40]],
                caution='Exact lemma overlap only. Coordinates are [verse, word]. Common words, spelling differences and tagging practices affect results. No inferred quotation or word alignment.')


def readings(tokens,book,chapter,verse,editions):
    if not 1<=chapter<=28 or not 1<=verse<=176 or len(book)>60:
        raise ValueError('Choose a New Testament verse')
    if editions is None:
        editions=['GRK','TR','BYZ']
    if not editions or len(editions)>3 or not set(editions)<={'GRK','TR','BYZ'}:
        raise ValueError('Choose GRK, TR or BYZ')
    base=[t['surface'] for t in tokens]
    entries, differences, absent=[],{},[]
    def normal(words):
        return [''.join(c for c in unicodedata.normalize('NFD',w.casefold()) if c.isalpha()) for w in words]
    for code in dict.fromkeys(editions):
        try:
            result=emmaus.query('passage',translation=code,book=book,chapter=chapter,start=verse,end=verse)
        except ValueError as exc:
            absent.append([code,str(exc)])
            continue
        rows=result.get('entries',[])
        if not rows:
            absent.append([code,result.get('message') or 'Verse unavailable'])
            continue
        entries.extend(rows)
        words=rows[0]['body'].split()
        if base:
            differences[code]=[dict(sbl=base[i:j],other=words[k:l],sbl_words_before=i,other_words_before=k)
                for op,i,j,k,l in SequenceMatcher(None,normal(base),normal(words),autojunk=False).get_opcodes()
                if op!='equal']
    message='' if base else 'No SBLGNT base reading in this index. Other editions are shown separately.'
    return dict(message=message,entries=entries,changes_against_sblgnt=differences,unavailable=absent,base_present=bool(base),
                caution='Accent, case and punctuation insensitive word comparison. STEPBible GRK combines readings. Differences can reflect tokenization or editorial decisions. This is not a manuscript apparatus.')
