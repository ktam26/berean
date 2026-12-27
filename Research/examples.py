"""Build the read-only walkthrough from public starter files in an isolated home."""
import json, os, tempfile
from pathlib import Path


def build():
    with tempfile.TemporaryDirectory() as tmp:
        os.environ.update(BEREAN_HTTP='0',BEREAN_HOME=tmp)
        import server
        for lex in server.LEX.values():
            lex.PACK=Path(tmp)/(lex.SOURCE+'.sqlite')
        def pack(data):
            result=server.evidence_result(data)
            return {'structuredContent':result.structuredContent,'_meta':result.meta}
        examples={}
        for book,chapter,verse in [('Philippians',2,6),('Judges',6,14),('Luke',2,49),('Judges',6,12)]:
            examples[f'{book} {chapter}:{verse}']=pack(server.study_passage(book,chapter,verse))
        index={}
        for item in examples.values():
            for token in item['structuredContent']['tokens']:
                lex='bdb' if token['source']=='oshb' else 'abbott-smith'
                lemma=token['lemma']
                if lemma:
                    index[lex+'|'+lemma]=pack(server.lookup_lexicon(lemma,lex))
        examples['Abbott-Smith · ἁρπαγμός']=index['abbott-smith|ἁρπαγμός']
        examples['BDB · 3068']=index['bdb|3068']
        verified=[]
        for item in [*examples.values(),*index.values()]:
            data=item['structuredContent']
            for row in data['tokens']+data.get('entries',[]):
                if server.verify_citation(row['citation'])['verified']:
                    verified.append(row['citation'])
        widget=server.study_view().replace('<html lang="en">','<html lang="en" data-sample>').replace('</style>','#change,#customize{display:none}</style>')
        contents=json.dumps(dict(examples=examples,index=index,widget=widget,verified=verified),ensure_ascii=False).replace('<',r'\u003c')
        return Path(__file__).with_name('examples.html').read_text().replace('/*FIXTURES*/null',contents)


if __name__=='__main__':
    import sys
    Path(sys.argv[1]).write_text(build())
