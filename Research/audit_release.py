"""Fail closed on missing production datasets. No access keys or network required."""
import argparse
from contextlib import closing
import sqlite3
import os
import json

if os.getenv('BEREAN_HTTP')=='1':
    raise RuntimeError("Run offline on a staged build, never with the production server environment")
import server
import emmaus
import install_emmaus


def require(condition,message):
    if not condition:
        raise RuntimeError(message)


def audit(complete=False):
    report={}
    home=server.HOME
    for name in ('library.db','bible.db','syntax.db'):
        require((home/name).is_file(),'Missing '+name)
        with closing(sqlite3.connect((home/name).as_uri()+'?mode=ro',uri=True)) as db:
            require(db.execute('pragma quick_check').fetchone()[0]=='ok','Invalid '+name)
    with server.library() as db:
        report['words']=dict(db.execute('select source,count(*) from tokens group by source'))
        require(report['words']==dict(swete=25,lxx=623440,morphgnt=137554,oshb=305507),'Unexpected word counts')
    with closing(sqlite3.connect((home/'bible.db').as_uri()+'?mode=ro',uri=True)) as db:
        report['v3']={k:db.execute('select count(*) from '+k).fetchone()[0] for k in ('commentaries','chapter_guides','book_guides','guide_sources')}
        report['works']=[r[0] for r in db.execute('select distinct work from commentaries')]
        print(report['v3'],report['works'])
        require(report['v3']==dict(commentaries=84805,chapter_guides=6100,book_guides=90,guide_sources=5),'Incomplete v3 core')
        require(set(report['works'])==set(emmaus.WORKS),'Unknown commentary work')
        for kind in emmaus.GUIDES:
            rows=server.emmaus_study(kind,book='Luke',chapter=4)['entries']
            require(rows and all(server.verify_citation(r['citation'])['verified'] for r in rows),'Guide citation failed')
        report['interlinear']=dict(db.execute('select lang,count(*) from interlinear group by lang'))
        report['missing_interlinear_books']=[r[0] for r in db.execute('select name from books where not exists(select 1 from interlinear where book=books.id)')]
        report['luke_glosses']=db.execute("select count(*) from interlinear where book=42 and chapter=4 and verse<=13 and trim(gloss)!=''").fetchone()[0]
        require(report['luke_glosses']==224,'Incomplete Luke 4 interlinear')
    refs=emmaus.query('cross_refs',book='Luke',chapter=4,start=4)['entries']
    require(any(row['target']=='Deuteronomy 8:3' and row['url']==emmaus.PACKS
                and emmaus.verify(row['citation'])==row for row in refs),'Invalid cross-reference source')
    codes=set(emmaus.status()['translations'])
    report['translations']=sorted(codes)
    with closing(sqlite3.connect((home/'syntax.db').as_uri()+'?mode=ro',uri=True)) as db:
        report['syntax_files'],report['syntax_verses']=db.execute('select count(distinct file),count(*) from readings').fetchone()
    report['complete_build']=complete
    if complete:
        require(codes==set(install_emmaus.PACKS)|{'KJV','HEB','GRK','BSB'},'Missing translation pack')
        require(report['syntax_files']==956,'Missing syntax file')
        for code in sorted(codes):
            book='Genesis' if code=='HEB' else 'John'
            rows=emmaus.query('passage',book=book,chapter=1,start=1,end=3,translation=code)['entries']
            require(rows and emmaus.verify(rows[0]['citation'])==rows[0],'No verifiable passage in '+code)
        require(not server.compare_readings('Luke',4,4)['unavailable'],'Greek comparison unavailable')
    for b,c,v in [('Judges',6,14),('Philemon',1,1)]:
        row=server.syntax_study(b,c,v)['entries'][0]
        require(server.verify_citation(row['citation'])['verified'],'Unverified syntax record')
    if complete:
        import bdb_detail
        for key in ('3467','6437','3068'):
            entries=server.lookup_lexicon(key,'bdb')['entries']
            parts=[r for r in entries if r['revision']==bdb_detail.REV]
            require(parts and all(server.verify_citation(r['citation'])['verified'] for r in parts),
                    'Unverified BDB material for '+key)
            print('BDB verified',key,parts[0]['entry'],parts[0]['text'][:120])
            expected={'3467':'ישע','6437':'פנה','3068':'יהוה'}[key]
            require(bdb_detail.headword(parts[0]['text'])==expected, 'Wrong primary BDB headword for '+key)
        for book,ch,v in [('Judges',6,14),('Psalms',46,10),('Genesis',1,1)]:
            data=server.research_passage(book,ch,v)
            require(data['passage']['source']=='oshb' and data['syntax'] and data['lexical'],
                    'Missing Hebrew analysis for '+book)
            print('Hebrew verified',book,ch,v)
        import history_citations
        works = history_citations.inventory(home)
        print('HISTORY_JSON='+json.dumps(works))
        require({w['work']: (w['books'], w['entries']) for w in works} ==
                {'john-calvin': (48, 7332), 'keil-delitzsch': (38, 6515), 'treasury': (1, 150)},
                'Unexpected historical coverage. Inspect the digital editions before release.')
        with closing(sqlite3.connect((home/'history.db').as_uri()+'?mode=ro',uri=True)) as history:
            for work in works:
                code = work['work']
                print(code, 'books', [r[0] for r in history.execute(
                    'select distinct book from readings where work=? order by book', (code,))])
                for book,ch,v in [('Psalms',23,1),('Psalms',46,10),('Psalms',110,1),('Psalms',150,6),
                                  ('Genesis',1,1),('John',3,16)]:
                    row = history.execute('select body from readings where work=? and book=? and chapter=? and start<=? and end>=?',
                                          (code,book,ch,v,v)).fetchone()
                    print('ANCHOR',code,book,ch,v,(len(row[0]),row[0][:48]) if row else 'no direct entry')
        import coverage_audit
        with server.library() as library:
            coverage_audit.emit(library, report)
    print(json.dumps(report,ensure_ascii=False,indent=2))


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--complete',action='store_true')
    audit(parser.parse_args().complete)
