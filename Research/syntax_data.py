"""Import pinned MACULA clause analyses as separate, citable verse records."""
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import argparse, hashlib, json, os, re, sqlite3, tempfile, time, zlib
from pathlib import Path
from xml.etree import ElementTree as ET
import corpus

PINS=json.loads(Path(__file__).with_name('syntax-pins.json').read_text())
FILES={Path(path).name:(repo,data['revision'],path,sha)
       for repo,data in PINS.items() for path,sha in data['files'].items()}
CREDIT='MACULA Greek and Hebrew Linguistic Datasets, © 2022–2024 Biblica, Inc. CC BY 4.0. Clause paths and selected annotations extracted by Berean. Cherith English glosses by Andi Wu, © 2022–2023 Cherith Analytics, CC BY 4.0. Hebrew syntax includes Westminster Hebrew Syntax, Groves Center, CC BY 4.0.'
ROLES={'s':'subject','v':'verb','o':'object','io':'indirect object','adv':'adverbial','p':'predicate'}


def parse(name, data):
    repo,revision,path,sha=FILES[name]
    if hashlib.sha1(b'blob '+str(len(data)).encode()+b'\0'+data).hexdigest()!=sha:
        raise ValueError('Changed MACULA file: '+name)
    nt=repo.endswith('greek')
    book=(corpus.NT if nt else list(corpus.OT.values()))[int(name[:2])-1]
    groups=defaultdict(list)
    counter=0
    def visit(node, clauses, role, group):
        nonlocal counter
        if node.tag=='wg' and node.get('class')=='cl':
            counter+=1
            clauses=clauses+[(counter,node.get('rule',''),node.get('clauseType',''))]
            role=''
        if node.get('role'):
            role=node.get('role')
        if node.tag=='wg' and node.get('class'):
            group=node.get('class')
        if node.tag=='w':
            ref=node.get('ref','')
            m=re.search(r'(\d+):(\d+)!(\d+)',ref)
            if not m:
                raise ValueError('Unexpected MACULA reference '+ref+' in '+name)
            chapter,verse,word=map(int,m.groups())
            # Use Clear/Biblica features, not third-party Greek MARBLE domain data.
            fields=('lemma','english','transliteration','frame','referent','subjref','SenseNumber','greek','greekstrong','lexdomain','coredomain','contextualdomain')
            item={k:node.get(k) for k in fields if node.get(k)}
            item.update(word=word,form=node.get('unicode') or node.text or '',node=node.get('{http://www.w3.org/XML/1998/namespace}id'),
                        role=ROLES.get(role,role),group=group,clauses=clauses)
            groups[chapter,verse].append(item)
        for child in node:
            visit(child,clauses,role,group)
    visit(ET.fromstring(data),[],'','')
    if not groups:
        raise ValueError('No words in '+name)
    for (chapter,verse),items in groups.items():
        items.sort(key=lambda item:item['word'])
        yield book,chapter,verse,name,zlib.compress(json.dumps(items,ensure_ascii=False).encode())


def download(name):
    repo,revision,path,_=FILES[name]
    for n in range(4):
        try:
            return corpus.fetch(f'https://raw.githubusercontent.com/{repo}/{revision}/{path}',20_000_000)
        except OSError:
            if n==3: raise
            time.sleep(2**n)


def build(home, names, cache=None):
    home.mkdir(exist_ok=True,parents=True)
    def load(name):
        return (cache/name).read_bytes() if cache else download(name)
    with tempfile.TemporaryDirectory(dir=home) as tmp:
        path=Path(tmp)/'syntax.db'
        with closing(sqlite3.connect(path)) as db, ThreadPoolExecutor(max_workers=4) as pool:
            db.execute('CREATE TABLE readings(book text collate nocase,chapter int,verse int,file text,content blob,primary key(book,chapter,verse))')
            for i in range(0,len(names),4):
                batch=names[i:i+4]
                for name,data in zip(batch,pool.map(load,batch)):
                    db.executemany('INSERT INTO readings VALUES (?,?,?,?,?)',parse(name,data))
                if i%80==0: print(i+len(batch),'of',len(names),flush=True)
            db.commit()
            print('MACULA verses',db.execute('SELECT count(*) FROM readings').fetchone()[0])
        os.replace(path,home/'syntax.db')


def status(home):
    with closing(sqlite3.connect((home/'syntax.db').as_uri()+'?mode=ro',uri=True)) as db:
        count=db.execute('SELECT count(*) FROM readings').fetchone()[0]
    return dict(id='macula',title='MACULA · syntax',edition='SBLGNT and WLC clause analyses',scope=f'{count} indexed verses',
                attribution=CREDIT,license='CC BY 4.0',url='https://github.com/Clear-Bible')


def entry(book,chapter,verse,name,blob):
    repo,revision,path,_=FILES[name]
    data=json.loads(zlib.decompress(blob))
    title='MACULA '+('Greek · SBLGNT' if repo.endswith('greek') else 'Hebrew · WLC')
    body=[]
    for item in data:
        clauses=' / '.join(f'#{n} {rule} {kind}'.strip() for n,rule,kind in item['clauses'])
        body.append(' · '.join(filter(None,[str(item['word']),item['form'],item.get('english'),item['role'],clauses,item.get('greek')])))
    ident=hashlib.sha256(revision.encode()+json.dumps(data,sort_keys=True).encode()).hexdigest()[:24]
    return dict(source='macula',kind='syntax',edition=title,title=title,locator=f'{book} {chapter}:{verse}',
                body='\n'.join(body),analysis=data,attribution=CREDIT,
                url=f'https://github.com/{repo}/blob/{revision}/{path}',citation=f'macula:{book}:{chapter}:{verse}:{ident}')


def query(home,book,chapter,verse):
    if len(book)>64 or not 1<=chapter<=151 or not 1<=verse<=176:
        raise ValueError('Choose one verse')
    with closing(sqlite3.connect((home/'syntax.db').as_uri()+'?mode=ro',uri=True)) as db:
        row=db.execute('SELECT * FROM readings WHERE book=? AND chapter=? AND verse=?',(book.strip(),chapter,verse)).fetchone()
    return entry(*row) if row else None


def verify(home,citation):
    try:
        _,book,c,v,_=citation.split(':')
        record=query(home,book,int(c),int(v))
        if record and record['citation']==citation:
            return record
    except ValueError:
        return None


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('home',type=Path)
    parser.add_argument('--cache',type=Path)
    parser.add_argument('--files',nargs='+',choices=FILES)
    opt=parser.parse_args()
    build(opt.home,opt.files or list(FILES),opt.cache)
