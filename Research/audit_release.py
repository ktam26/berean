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
        report['interlinear']=dict(db.execute('select lang,count(*) from interlinear group by lang'))
        report['missing_interlinear_books']=[r[0] for r in db.execute('select name from books where not exists(select 1 from interlinear where book=books.id)')]
        report['luke_glosses']=db.execute("select count(*) from interlinear where book=42 and chapter=4 and verse<=13 and trim(gloss)!=''").fetchone()[0]
        require(report['luke_glosses']==224,'Incomplete Luke 4 interlinear')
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
    print(json.dumps(report,ensure_ascii=False,indent=2))


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--complete',action='store_true')
    audit(parser.parse_args().complete)
