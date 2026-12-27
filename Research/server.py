"""Berean study service. Stdio by default, OAuth required for hosted mode."""
from typing import Any
import contextlib, hashlib, json, os, sqlite3, tempfile, unicodedata
from pathlib import Path
from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations, Resource, CallToolResult, TextContent
from mcp.server.lowlevel.helper_types import ReadResourceContents
import corpus, lexicon
from starlette.responses import JSONResponse, FileResponse
from functools import lru_cache
LEX={lexicon.SOURCE:lexicon}
try:
    import bdb_lexicon
except ModuleNotFoundError as exc:
    if exc.name != 'bdb_lexicon':
        raise
else:
    LEX['bdb']=bdb_lexicon
REMOTE=os.getenv("BEREAN_HTTP")=="1"
if REMOTE:
    import gateway
    opts=gateway.options()
else:
    opts={}

def profile_path():
    return HOME/(gateway.owner()+".json" if REMOTE else "profile.json")


ROOT = Path(__file__).resolve().parent
HOME = Path(os.environ.get("BEREAN_HOME", Path.home()/".berean")).resolve()
URI = "ui://berean/study-v3.html"
mcp = FastMCP("Berean", instructions=(
    "Use study_passage for text and search_lemma for exact token matches. "
    "Cite evidence inline as short plain references matching the Berean panel, e.g. (MorphGNT, Luke 4:18, word 1) or (Abbott-Smith, headword, page and sense). Never invent hyperlinks. Readers can open the entry in Berean and choose View raw data for the original file. Omit machine IDs unless requested. "
    "Distinguish published text and tags from your translation, exegesis or theology. "
    "Never infer absence beyond installed coverage. Start with the passage. Source preferences are optional under Sources at the bottom. Call list_sources only for explicit setup or coverage questions. Follow the returned profile guidance and scope. Use lookup_lexicon before attributing a sense."),**opts)
meta = {"ui":{"resourceUri": URI}, "openai/outputTemplate": URI}
read = ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False)
write = ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=True, openWorldHint=False)

# SDK 1.21 FastMCP rejects MIME profiles. Advertise the component through its protocol handlers.
MIME = "text/html;profile=mcp-app"

@mcp._mcp_server.list_resources()
async def components():
    return [Resource(uri=URI, name="Berean study desk", mimeType=MIME)]

@mcp._mcp_server.read_resource()
async def read_component(uri):
    if str(uri) not in (URI, "ui://berean/study.html", "ui://berean/study-v2.html"):
        raise ValueError("Unknown study component")
    return [ReadResourceContents(content=study_view(),mime_type=MIME)]

def study_view() -> str:
    """Interactive Berean study desk."""
    return (ROOT/"study.html").read_text(encoding="utf8")

@contextlib.contextmanager
def library():
    HOME.mkdir(mode=0o700,parents=True,exist_ok=True)
    path = HOME/"library.db"
    if not path.exists():
        with tempfile.TemporaryDirectory(dir=HOME) as d:
            tmp = Path(d)/"init.db"
            corpus.build(str(tmp))
            os.replace(tmp,path)
    with contextlib.closing(sqlite3.connect(path.as_uri()+"?mode=ro",uri=True)) as db:
        db.row_factory=sqlite3.Row
        yield db

def active(p, explicit=None):
    selected=list(p["enabled"])
    levels=p.get("levels",{})
    if explicit is not None:
        return [i for i in explicit if i in selected]
    return sorted([i for i in selected if levels.get(i)!="request"],key=lambda i:levels.get(i)=="secondary")

def state(db):
    sources=[dict(r) for r in db.execute("select id,title,edition,license,url from sources order by id")]
    pack={r["source"]:dict(r) for r in db.execute("select source,revision,scope,attribution from packs")}
    for s in sources:
        s.update(pack.get(s['id'],{}))
    sources.extend(x.status() for x in LEX.values())
    ids=[r["id"] for r in sources]
    path=profile_path()
    p=json.loads(path.read_text()) if path.exists() else dict(configured=False,preset="Custom",enabled=ids)
    p['enabled']=[i for i in p['enabled'] if i in ids]
    p["guidance"]={"Biblical theology":"Start with literary context, repeated words and ancient setting. Trace proposed links to Jesus separately from explicit text.",
                   "Greek exegesis":"Explain parsing and clause structure, competing translations and uncertainties before application."}.get(p["preset"],"Separate primary data from your interpretation.")
    for s in sources:
        if s['id'] not in p['enabled']:
            for k in ('entries','senses','installed_bytes','download_bytes'):
                s.pop(k,None)
    return dict(tokens=[],sources=sources,profile=p,message="Choose a source profile or use all installed texts." if not p['configured'] else "")

@mcp.tool(meta=meta,annotations=read,structured_output=True)
def list_sources() -> dict[str, Any]:
    """Open setup or inspect installed editions, current settings and verse coverage."""
    with library() as db:
        result=state(db)
        result['coverage']=[]
        for row in db.execute("select source,coverage,scope,revision from packs"):
            if row['source'] not in active(result['profile']):
                continue
            for book,stats in json.loads(row['coverage']).items():
                result['coverage'].append(dict(source=row['source'],book=book,scope=row['scope'],**stats))
        return result

@mcp.tool(meta=meta,annotations=write,structured_output=True)
def configure_sources(preset:str, enabled:list[str],levels:dict[str,str]|None=None) -> dict[str, Any]:
    """Save a user's explicit selection locally. Only listed editions will return text."""
    with library() as db:
        result=state(db)
        if preset not in ('Greek exegesis','Biblical theology','Custom') or not enabled or not set(enabled)<={s['id'] for s in result['sources']}:
            raise ValueError('Choose a valid profile and at least one installed source.')
        levels=levels or {}
        if not set(levels)<=set(enabled) or not set(levels.values())<={'primary','secondary','request'}:
            raise ValueError("Invalid priority for an enabled source")
        p=dict(configured=True,preset=preset,enabled=list(dict.fromkeys(enabled)),levels=levels)
        with tempfile.NamedTemporaryFile('w',dir=HOME,delete=False) as f:
            json.dump(p,f)
        os.replace(f.name,profile_path())
        return state(db)

def select(db,result,where,args,limit=1500,offset=0,explicit=None):
    ids=active(result['profile'],explicit)
    if not ids:
        result['message']='No selected sources installed. Choose another source.'
        return result
    sql='''select t.source,t.book,t.chapter,t.verse,t.position,t.surface,t.lemma,t.morph,t.gloss,t.url,
             s.edition from tokens t join sources s on t.source=s.id where t.source in ('''+','.join('?'*len(ids))+') AND '+where
    priority='case t.source '+ ' '.join('when ? then '+str(i) for i in range(len(ids)))+' end'
    rows=db.execute(sql+' order by t.book,t.chapter,t.verse,'+priority+',t.position limit ? offset ?',(*ids,*args,*ids,limit+1,offset)).fetchall()
    for row in rows[:limit]:
        d=dict(row)
        key=json.dumps(d,ensure_ascii=False,sort_keys=True).encode()
        d['citation']='{}|{}|{}|{}|{}|{}'.format(*[d[x] for x in ('source','book','chapter','verse','position')],hashlib.sha256(key).hexdigest()[:20])
        d['gloss_origin']='Editorial study hint' if d['gloss'] else None
        if d['source']=='morphgnt':
            d['grammar']=corpus.decode_morph(d['morph'])
        result['tokens'].append(d)
    if not rows:
        result['message']='No matching text in enabled, installed sources. Check coverage.'
    if len(rows)>limit:
        result.update(next_offset=offset+limit,message='Partial result. Continue at next_offset.')
    return result

@mcp.tool(meta=meta,annotations=read,structured_output=True)
def study_passage(book:str,chapter:int,start:int,end:int|None=None,offset:int=0,sources:list[str]|None=None) -> dict[str, Any]:
    """Show the study panel. Cite edition, reference and word number in plain text, without URLs. Return source-separated original language tokens. English book name and up to 25 verses. Use offset for pagination."""
    end=start if end is None else end
    if len(book)>60 or (sources is not None and len(sources)>20) or not (1<=chapter<=150 and 1<=start<=end<=176 and end-start<25 and offset>=0):
        raise ValueError('Invalid chapter, verse range or offset')
    with library() as db:
        result=select(db,state(db),'t.book=? collate nocase AND t.chapter=? AND t.verse between ? and ?',
                      (book.strip(),chapter,start,end),limit=120,offset=offset,explicit=sources)
        missing={}
        for sid in active(result['profile'],sources):
            if sid in LEX: continue
            present={r[0] for r in db.execute('select distinct verse from tokens where source=? and book=? collate nocase and chapter=? and verse between ? and ?', (sid,book.strip(),chapter,start,end))}
            gaps=sorted(set(range(start,end+1))-present)
            if gaps:
                missing[sid]=gaps
        result['missing_verses']=missing
        result['requested']=dict(book=book,chapter=chapter,start=start,end=end,sources=sources)
        return result

@mcp.tool(annotations=read,structured_output=True)
def search_lemma(lemma:str,source:str,morph:str="",offset:int=0) -> dict[str, Any]:
    """Search an enabled edition by exact lemma and optional exact raw morphology. Counts apply only to installed data."""
    if not lemma.strip() or len(lemma)>128 or len(morph)>64 or offset<0:
        raise ValueError('Enter a lemma and valid offset')
    with library() as db:
        result=state(db)
        where='t.source=? AND t.lemma=?'
        args=[source,unicodedata.normalize('NFC',lemma.strip())]
        if morph:
            where+=' AND t.morph=?'
            args.append(morph)
        if source in result['profile']['enabled']:
            result['matches']=db.execute('select count(*) from tokens t where '+where,args).fetchone()[0]
        return select(db,result,where,args,50,offset,[source])

@mcp.tool(annotations=read,structured_output=True)
def verify_citation(citation:str) -> dict[str, Any]:
    """Check a token citation against the enabled edition. A match does not validate a theological conclusion."""
    with library() as db:
        r=state(db)
        for sid,lex in LEX.items():
            if citation.startswith(sid+':'):
                record=lex.verify(citation) if sid in r['profile']['enabled'] else None
                r.update(verified=bool(record),entries=[record] if record else [],message='Entry matches.' if record else 'Unverified or excluded.')
                return r
    parts=citation.split('|')
    if len(parts)!=6:
        raise ValueError('Use the citation returned by study_passage')
    with library() as db:
        r=select(db,state(db),'t.source=? AND t.book=? AND t.chapter=? AND t.verse=? AND t.position=?',parts[:5],explicit=parts[:1])
        r['tokens']=[d for d in r['tokens'] if d['citation']==citation]
        r['verified']=bool(r['tokens'])
        r['message']='Record matches.' if r['verified'] else 'Unverified, changed or excluded record.'
        return r


@mcp.tool(meta=meta,annotations=read,structured_output=True)
def lookup_lexicon(lemma:str,source:str="abbott-smith",offset:int=0) -> dict[str,Any]:
    """Look up exact dictionary entries. Use abbott-smith for a Greek headword or bdb for a Hebrew Strong's number. Cite the returned entry and locator."""
    if len(lemma)>128 or offset<0:
        raise ValueError("Invalid headword or offset")
    with library() as db:
        r=state(db)
        records=LEX[source].lookup(lemma) if source in LEX and source in r['profile']['enabled'] else []
        r.update(entries=records[offset:offset+8],message='' if records else 'No exact entry in enabled lexicons.')
        if len(records)>offset+8:
            r['next_offset']=offset+8
        return r

@mcp.tool(annotations=read,structured_output=True)
def search_forms(source:str,morph:str="",lemma:str="",near_lemma:str="",distance:int=5,offset:int=0) -> dict[str,Any]:
    """Find morphology prefixes and exact lemmas, optionally within N words of a second lemma in the same verse. Position is source-specific."""
    if not (morph or lemma) or max(map(len,[lemma,morph,near_lemma]))>128 or not 1<=distance<=25 or offset<0:
        raise ValueError("Provide a morphology prefix or lemma and valid distance")
    where="t.source=?"
    args=[source]
    if morph:
        where+=" and substr(t.morph,1,length(?))=?"
        args.extend([morph,morph])
    if lemma:
        where+=" and t.lemma=?"
        args.append(unicodedata.normalize("NFC",lemma))
    if near_lemma:
        where+=" and exists (select 1 from tokens n where n.source=t.source and n.book=t.book and n.chapter=t.chapter and n.verse=t.verse and n.position between t.position-? and t.position+? and n.position!=t.position and n.lemma=?)"
        args.extend([distance,distance,unicodedata.normalize("NFC",near_lemma)])
    with library() as db:
        return select(db,state(db),where,args,40,offset,[source])

def evidence_result(data):
    """Only the component needs the downloadable source locations."""
    payload = dict(data)
    raw = {}
    for group in ('sources', 'tokens', 'entries'):
        if group not in data:
            continue
        payload[group] = []
        for item in data[group]:
            row = dict(item)
            url = row.pop('url', None)
            if url:
                raw[row.get('citation') or row['id']] = url
            payload[group].append(row)
    return CallToolResult(
        structuredContent=payload,
        content=[TextContent(type='text',text=json.dumps(payload,ensure_ascii=False))],
        _meta={'rawSources':raw})


@mcp._mcp_server.call_tool(validate_input=False)
async def deliver_evidence(name, arguments):
    # Preserve FastMCP argument validation, context and handler conversions.
    result = await mcp.call_tool(name, arguments)
    if isinstance(result,tuple) and len(result)==2 and isinstance(result[1],dict):
        return evidence_result(result[1])
    if isinstance(result,dict):
        return evidence_result(result)
    return result


if REMOTE:
    mcp.custom_route('/connect',methods=['GET','POST'])(opts['auth_server_provider'].consent)
    @mcp.custom_route('/examples',methods=['GET'])
    async def examples(request):
        return FileResponse(HOME/'examples.html',media_type='text/html',
                            headers={'Referrer-Policy':'no-referrer','X-Frame-Options':'DENY'})

    @mcp.custom_route('/healthz',methods=['GET'])
    async def health(request):
        with library() as db:
            return JSONResponse(dict(service="Berean",packs=dict(db.execute("select source,scope from packs"))))

if __name__=='__main__':
    mcp.run(transport='streamable-http' if REMOTE else 'stdio')
