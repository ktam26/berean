"""Generate a self-contained review page from an installed, read-only build."""
import json
import os
from pathlib import Path
import sys
import tempfile


def build(home):
    with tempfile.TemporaryDirectory() as tmp:
        # No registered profiles or credentials belong in the walkthrough.
        for name in ['library.db','syntax.db','bible.db']:
            (Path(tmp)/name).symlink_to((home/name).resolve(strict=True))
        os.environ.update(BEREAN_HOME=tmp,BEREAN_HTTP='0',EMMAUS_DB_SOURCE=str(home/'bible.db'))
        import server
        examples={}
        verified=[]
        def add(key,data):
            if data.get('next_offset') is not None:
                raise ValueError('Incomplete example: '+key)
            data.pop('emmaus_request',None)
            result=server.evidence_result(data)
            examples[key]={'structuredContent':result.structuredContent,'_meta':result.meta}
            for row in data['tokens']+data.get('entries',[]):
                if not server.verify_citation(row['citation'])['verified']:
                    raise ValueError('Unverified example: '+key)
                verified.append(row['citation'])
        for book,c,v in [('Luke',4,4),('Luke',4,8),('Judges',6,14),('Psalms',23,1)]:
            label=f'{book} {c}:{v}'
            step=server.emmaus_study('interlinear',book=book,chapter=c,start=v,limit=80)
            data=server.study_passage(book,c,v)
            data['tokens'].extend(step['tokens'])
            data['warnings'].extend(step.get('warnings',[]))
            data['profile']['enabled']=[x for x in data['profile']['enabled'] if x not in server.LEX]
            add(label+' · compare readings',data)
        for b,c,v in [('Judges',6,14),('Philemon',1,1),('Joel',1,1)]:
            add(f'{b} {c}:{v} · syntax',server.syntax_study(b,c,v))
        add('Strong’s · G2424',server.emmaus_study('strongs',query='G2424'))
        add('Abbott-Smith · ἁρπαγμός',server.lookup_lexicon('ἁρπαγμός'))
        add('BDB outline · 3068',server.lookup_lexicon('3068','bdb'))
        widget=server.study_view().replace('<html lang="en">','<html lang="en" data-sample>').replace('</style>','#change,#customize,#notes button{display:none}</style>')
        payload=json.dumps(dict(examples=examples,index={},widget=widget,verified=verified),ensure_ascii=False).replace('<',r'\u003c')
        return (Path(__file__).with_name('examples.html').read_text()
                .replace('Sample readings','Berean review')
                .replace('Open a numbered citation to inspect its source. Try Word study to explore a single word.',
                         'Open Word study under STEPBible for English glosses. Compare the separate readings and tap a numbered citation to inspect the source.')
                .replace('Read-only examples from the starter library.', 'Read-only examples from the review build.')
                .replace('/*FIXTURES*/null',payload))


if __name__=='__main__':
    Path(sys.argv[2]).write_text(build(Path(sys.argv[1]).resolve()))
