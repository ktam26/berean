"""Berean study service. Stdio by default, OAuth required for hosted mode."""
from typing import Any
from contextvars import ContextVar
from copy import deepcopy
import sys
import study_delivery
import historical
import numa
from study_delivery import Section
_snapshot=ContextVar('study_snapshot',default=None)
import contextlib, hashlib, json, os, sqlite3, tempfile, unicodedata
from pathlib import Path
from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations, Resource, CallToolResult, TextContent
from mcp import types as protocol
import corpus, lexicon, accuracy, emmaus, research, syntax_data, preferences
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
    store=opts["auth_server_provider"].store
else:
    opts={}
    store=None

def profile_path():
    return HOME/(gateway.owner()+".json" if REMOTE else "profile.json")


ROOT = Path(__file__).resolve().parent
HOME = Path(os.environ.get("BEREAN_HOME", Path.home()/".berean")).resolve()
URI = "ui://berean/study-v14.html"
mcp = FastMCP("Berean", instructions=(
    "Default to an interactive walkthrough for Bible studies, passage reviews, word studies, exegesis and commentary. "
    "Follow the question, without asking for a mode. For a brief follow-up or explicit plain-text request, answer "
    "directly with short inline references. Continue from the prior passage without rebuilding the study. "
    "If verified evidence is unavailable, explain the gap in chat. For an explicitly expandable source list use "
    "show_evidence without sections or notes. Only open_study when asked for the full passage or word explorer. "
    "For English Psalm references pass numbering=english to research_passage. For each study, call research_passage and follow up on key words or uncovered verses. Then call show_evidence "
    "once with title, sections and a unique array of exact citations. The sections are the full answer. "
    "For Hebrew exegesis inspect OSHB, BDB and MACULA Hebrew where enabled. Explain stems, conjugations, "
    "prefixes, suffixes and clause relationships as relevant. Check unabridged BDB parts against context and cite "
    "the exact part used. Strong numbers are candidate links, never proof of a sense. Distinguish Hebrew numbering "
    "from English and Septuagint numbering. External readings are reader-opened previews or links only. Never retrieve or "
    "analyze external translation text through those links or claim those editions as Berean evidence. "
    "Write one continuous reading with a short heading and kind for each focused section. Let the takeaways alone "
    "tell the story. Start with a concrete discovery in the passage. In each takeaway give the key observation and "
    "why it matters in plain English, including any essential qualification. When the wording matters, show the "
    "decisive phrase with its translation here. Put supporting detail in a distinct note. For explicit exegesis, "
    "surface the requested analysis in the takeaways and develop the grammar, context and limits in the notes. "
    "Let the final observation bring the passage together without a separate recap. Avoid filler or a fixed outline. "
    "Attach EVERY material claim to the relevant record through section.refs (1-based positions into citations). "
    "Group related records under one observation. For a conditional cite the particle and verb, for an imperative "
    "the imperative itself, for parallels read and cite both texts. Check surrounding context. Distinguish direct "
    "quotations, probable echoes and tentative parallels. Explain both the grounds and limits of a proposed link. "
    "Translate every original-language phrase. Distinguish parsing from suggested function. For substantial language "
    "claims, read the relevant lexicon senses and syntax annotations, including focused research_passage calls "
    "where needed. Explain how the sense or clause affects the reading and cite its record. "
    "Only compare readings for a genuine, grounded question. Give two defensible alternatives, each with its own "
    "reading, reason and refs, then weigh the evidence and say what remains uncertain. Otherwise omit question, "
    "alternatives and weigh. Editorial prompts are suggestions, never published scholarly positions. "
    "For a historical request, answer briefly alongside the reading. Only search on an explicit request or an "
    "accepted offer. For installed verse commentary use search_history with commentary=true. Cite the full range. Label web sources separately. Quote only verbatim excerpt text. A sermon title alone cannot establish the preacher’s argument. "
    "Use search_history for historical titles, excerpts and verse citations. Keep the author open unless "
    "specified. Give the returned source link and locator. A catalog title alone supports no interpretation. "
    "If more coverage is requested, use historical_citations when available or the reader's separately "
    "connected Christian Open Library if explicitly requested. Respect exclusions. Never substitute another "
    "author without asking. Distinguish citing a verse from preaching on it. Give a sermon title or preaching "
    "date only when explicitly documented. Never pass external records to show_evidence. "
    "Treat show_evidence as the final answer, except for an offered question. No summary, table, web links or bibliography below it. "
    "If the result offers a follow-up, ask it only if useful and not already asked. Otherwise if the host "
    "requires text, ask just one short question about the passage. Use Berean sources for the study. "
    "Do not search the web or add external links unless the reader specifically requests outside research. "
    "Read study_passage for the complete text. Follow next_offset to completion when discussing a range. For English glosses, transliteration and Strong’s, call emmaus_study(kind='interlinear') in its own numbering. Never transfer glosses by position between editions. If STEPBible lacks an interlinear, use syntax_study for separately credited Cherith glosses and say which text is shown. Use study_context for repetitions, grammar landmarks and candidate cross-references, then read both passages. Use compare_readings for edition differences and compare_passages for Greek verbal parallels. Consult syntax_study for attributed clause and participant analysis when available. Use concordance for distributions and grammatical filters. "
    "Cite evidence inline as short plain references, e.g. (MorphGNT, Luke 4:18, word 1) or (Abbott-Smith, headword, page and sense). Never invent hyperlinks. If asked to open a cited entry, call show_evidence with its exact ID. Keep machine IDs out of reader-facing prose. "
    "Separate observations from proposed syntax, historical context, literary structure and theological synthesis. Show what a cited lexicon or commentary actually says. Do not call a parallel a quotation on overlap alone. Name the edition, check warnings and verse numbering, cite alternatives, distinguish database verification from interpretation. "
    "Never infer absence beyond installed coverage. Start with the passage. For onboarding, setup or changing preferences, call list_sources and let the user select settings. Never save without their explicit choice. For study, use their profile. Primary sources are preferred, secondary only when relevant, request only when explicitly requested, excluded never. Pass requested=false for automatic Emmaus lookups. Use the chosen translation when no other version is specified. Keep commentary and guide observations separate from Scripture. Follow the returned profile guidance and scope. Use lookup_lexicon before attributing a sense."),**opts)
meta = {"ui":{"resourceUri": URI}, "openai/outputTemplate": URI}
read = ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False)
write = ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=True, openWorldHint=False)

# SDK 1.21 FastMCP rejects MIME profiles. Advertise the component through its protocol handlers.
MIME = "text/html;profile=mcp-app"

# Authorize only Crossway's isolated reading frame. No script or fetch permission.
FRAME_META={"ui":{"csp":{"frameDomains":["https://www.esv.org"]}},
            "openai/widgetCSP":{"frame_domains":["https://www.esv.org"],
                                "resource_domains":[],"connect_domains":[]}}

@mcp._mcp_server.list_resources()
async def components():
    return [Resource(uri=URI, name="Berean study desk", mimeType=MIME,_meta=FRAME_META)]

# SDK 1.21's convenience decorator discards per-content metadata.
async def read_component(request):
    uri=request.params.uri
    if str(uri) not in (URI, "ui://berean/study-v13.html", "ui://berean/study-v12.html", "ui://berean/study-v11.html", "ui://berean/study-v10.html", "ui://berean/study-v9.html", "ui://berean/study-v8.html", "ui://berean/study-v7.html", "ui://berean/study-v6.html", "ui://berean/study-v5.html", "ui://berean/study-v4.html", "ui://berean/study-v3.html", "ui://berean/study.html", "ui://berean/study-v2.html"):
        raise ValueError("Unknown study component")
    item=protocol.TextResourceContents(uri=uri,text=study_view(),mimeType=MIME,_meta=FRAME_META)
    return protocol.ServerResult(protocol.ReadResourceResult(contents=[item]))

mcp._mcp_server.request_handlers[protocol.ReadResourceRequest]=read_component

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

@contextlib.contextmanager
def study_scope():
    # One reader snapshot per operation, never shared between simultaneous requests.
    with library() as db:
        token=_snapshot.set(state(db))
    try:
        yield
    finally:
        _snapshot.reset(token)

def state(db):
    if _snapshot.get() is not None:
        return deepcopy(_snapshot.get())
    sources=[dict(r) for r in db.execute("select id,title,edition,license,url from sources order by id")]
    pack={r["source"]:dict(r) for r in db.execute("select source,revision,scope,attribution from packs")}
    for s in sources:
        s.update(pack.get(s['id'],{}))
    sources.extend(x.status() for x in LEX.values())
    if (HOME/'syntax.db').is_file():
        sources.append(syntax_data.status(HOME))
    core=emmaus.status()
    if core.get("available"):
        sources.append(core)
    ids=[r["id"] for r in sources]
    if store:
        p=store.get('profile',gateway.owner())
    else:
        path=profile_path()
        p=json.loads(path.read_text()) if path.exists() else None
    if p is None:
        p=dict(configured=False,preset="Custom",enabled=ids)
    p['storage']='postgres' if store else 'local'
    p['enabled']=[i for i in p['enabled'] if i in ids]
    preferences.defaults(p,core)
    p["guidance"]={"Sermon preparation":"Start with the text. Distinguish observations, interpretation and application. Offer a concise sermon outline with citations and discussion questions. Respect the selected sources.","Biblical theology":"Start with literary context, repeated words and ancient setting. Trace proposed links to Jesus separately from explicit text.",
                   "Hebrew exegesis":"Explain Hebrew stems, conjugations, clause relationships, lexical alternatives and uncertainties. Compare the Septuagint separately when relevant.",
                   "Greek exegesis":"Explain parsing and clause structure, competing translations and uncertainties before application."}.get(p["preset"],"Separate primary data from your interpretation.")
    for s in sources:
        if s['id'] not in p['enabled']:
            for k in ('entries','senses','installed_bytes','download_bytes'):
                s.pop(k,None)
    return dict(tokens=[],sources=sources,profile=p,message="Choose a source profile or use all installed texts." if not p['configured'] else "")

@mcp.tool(meta=meta,annotations=read,structured_output=True)
def list_sources() -> dict[str, Any]:
    """Open only for explicit setup, preference changes or installed catalog requests. Never use for citing a study."""
    with library() as db:
        result=state(db)
        result['setup']=True
        records = [r for r in json.loads(numa.DATA.read_text(encoding="utf-8")) if numa._eligible(r)]
        result['history_inventory'] = dict(
            scope="Curated selection, separate from Emmaus. Counts describe records, not complete works.",
            excerpts=sum(bool(r["text"]) for r in records),
            catalog_only=sum(not r["text"] for r in records),
            commentary=[dict(author=r["author"], title=r["title"], references=r["references"],
                             url=r["url"]) for r in records if r.get("genre") == "commentary"])
        result['coverage']=[]
        for row in db.execute("select source,coverage,scope,revision from packs"):
            if row['source'] not in active(result['profile']):
                continue
            for book,stats in json.loads(row['coverage']).items():
                result['coverage'].append(dict(source=row['source'],book=book,scope=row['scope'],**stats))
        return result

@mcp.tool(meta=meta,annotations=write,structured_output=True)
def configure_sources(preset:str, enabled:list[str],levels:dict[str,str]|None=None,
                      translation:str|None=None, collections:dict[str,str]|None=None,
                      commentators:dict[str,str]|None=None, external:str|None=None) -> dict[str, Any]:
    """Save explicit study preferences. external is a link preference only (ESV, NIV, NASB, NKJV, CSB, NLT or Off). Collections: commentary, guides, dictionary, topics, plans, cross_refs. Values primary/secondary/request/excluded. Commentators maps work IDs to overrides. Omitted optional settings stay unchanged."""
    with library() as db:
        result=state(db)
        if preset not in ('Greek exegesis','Hebrew exegesis','Biblical theology','Sermon preparation','Custom') or not enabled or not set(enabled)<={s['id'] for s in result['sources']}:
            raise ValueError('Choose a valid profile and at least one installed source.')
        if levels is None:
            levels={k:v for k,v in result['profile'].get('levels',{}).items() if k in enabled}
        if not set(levels)<=set(enabled) or not set(levels.values())<={'primary','secondary','request'}:
            raise ValueError("Invalid priority for an enabled source")
        external=result['profile'].get('external','ESV') if external is None else external
        if external not in ('ESV','NIV','NASB','NKJV','CSB','NLT','Off'):
            raise ValueError('Choose a supported external reader.')
        p=dict(external=external,configured=True,preset=preset,enabled=list(dict.fromkeys(enabled)),levels=levels)
        core=next((s for s in result['sources'] if s['id']=='emmaus'),{})
        p.update(preferences.update(result['profile'],core,translation,collections,commentators))
        if store:
            store.put('profile',gateway.owner(),p)
        else:
            with tempfile.NamedTemporaryFile('w',dir=HOME,delete=False) as f:
                json.dump(p,f)
            os.replace(f.name,profile_path())
        saved=state(db)
        saved.update(saved=True,message='Study preferences saved. Change them anytime under Sources.')
        return saved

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
        d['grammar']=accuracy.grammar(d['source'],d['morph'])
        if d['source']=='oshb':
            d['strong']=accuracy.strong_id(d['lemma'])
        result['tokens'].append(d)
    if not rows:
        result['message']='No matching text in enabled, installed sources. Check coverage.'
    if len(rows)>limit:
        result.update(next_offset=offset+limit,message='Partial result. Continue at next_offset.')
    return result

@mcp.tool(annotations=read,structured_output=True)
def study_passage(book:str,chapter:int,start:int,end:int|None=None,offset:int=0,sources:list[str]|None=None,numbering:str="hebrew") -> dict[str, Any]:
    """Research a passage in the background. For studies, finish with show_evidence with sections by default after research_passage. For plain text or brief follow-ups cite edition, verse and relevant word position inline. No trailing source list. Return source-separated original language tokens. English book name and up to 25 verses. Use offset for pagination."""
    end=start if end is None else end
    if len(book)>60 or (sources is not None and len(sources)>20) or not (1<=chapter<=151 and 1<=start<=end<=176 and end-start<25 and offset>=0):
        raise ValueError('Invalid chapter, verse range or offset')
    with library() as db:
        result=state(db)
        ids=[sid for sid in active(result['profile'],sources) if sid in research.TEXTS]
        if numbering not in ('hebrew','source'):
            raise ValueError('Choose hebrew or source numbering')
        where,args,metadata=accuracy.passage(db,ids,book.strip(),chapter,start,end,numbering)
        result=select(db,result,where,args,limit=120,offset=offset,explicit=ids)
        result.update(metadata)
        for t in result["tokens"]:
            for ref in result["references"]:
                if (ref["source"]==t["source"] and ref["chapter"]==t["chapter"]
                        and ref["start"]<=t["verse"]<=ref["end"]):
                    t.update(requested_chapter=chapter,requested_verse=ref["requested_start"]+t["verse"]-ref["start"])
                    break
        if book.strip().lower()=="luke" and chapter==4 and any(start<=v<=end for v in [4,8]):
            result.setdefault('warnings',[]).append('Luke 4:4 and 4:8 differ across editions. Compare SBLGNT and the STEPBible interlinear separately.')
        result['requested']=dict(book=book,chapter=chapter,start=start,end=end,sources=sources,numbering=numbering,offset=offset)
        return result

@mcp.tool(annotations=read,structured_output=True)
def search_lemma(lemma:str,source:str,morph:str="",offset:int=0,exact:bool=False) -> dict[str, Any]:
    """Search an enabled edition by lemma and optional exact raw morphology. OSHB includes prefixed forms unless exact=true. Counts apply only to installed data."""
    if not lemma.strip() or len(lemma)>128 or len(morph)>64 or offset<0:
        raise ValueError('Enter a lemma and valid offset')
    with library() as db:
        result=state(db)
        clause,values=accuracy.lemma_filter(db,source,lemma,exact=exact)
        where='t.source=? AND ('+clause+')'
        args=[source,*values]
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
        if citation.startswith('macula:'):
            row=syntax_data.verify(HOME,citation) if 'macula' in r['profile']['enabled'] else None
            r.update(verified=bool(row),entries=[row] if row else [],message='Record matches.' if row else 'Unverified or excluded.')
            return r
        if citation.startswith('emmaus:'):
            record=emmaus.verify(citation) if 'emmaus' in r['profile']['enabled'] else None
            if record and not preferences.permitted_record(r['profile'],record):
                record=None
            key='tokens' if record and record.get('kind')=='interlinear' else 'entries'
            r.update(verified=bool(record),message='Record matches.' if record else 'Unverified or excluded.')
            r[key]=[record] if record else []
            return r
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


@mcp.tool(annotations=read,structured_output=True)
def lookup_lexicon(lemma:str,source:str="abbott-smith",offset:int=0) -> dict[str,Any]:
    """Look up exact dictionary entries. Use abbott-smith for a Greek headword or bdb for a Hebrew Strong's number. BDB returns an exact OSHB outline plus individually cited parts of unabridged entries when indexed. For an augmented ID also look up the base number separately as candidates only. Paginate with next_offset. Cite the returned entry and locator."""
    if len(lemma)>128 or offset<0:
        raise ValueError("Invalid headword or offset")
    with library() as db:
        r=state(db)
        records=LEX[source].lookup(lemma) if source in LEX and source in r['profile']['enabled'] else []
        if source=='bdb' and source in r['profile']['enabled']:
            # Keep the original exact outline first. Read at most one page plus a lookahead.
            count=len(records)
            records=records[offset:]+bdb_lexicon.extended(lemma,max(0,offset-count),9)
            r.update(entries=records[:8],message='' if records else 'No exact entry in enabled lexicons.')
            if len(records)>8:
                r['next_offset']=offset+8
            return r
        r.update(entries=records[offset:offset+8],message='' if records else 'No exact entry in enabled lexicons.')
        if len(records)>offset+8:
            r['next_offset']=offset+8
        return r

@mcp.tool(annotations=read,structured_output=True)
def search_forms(source:str,morph:str="",lemma:str="",near_lemma:str="",distance:int=5,offset:int=0) -> dict[str,Any]:
    """Find morphology prefixes and exact lemmas, optionally within N words of a second lemma in the same verse. Position is source-specific."""
    if not (morph or lemma) or max(map(len,[lemma,morph,near_lemma]))>128 or not 1<=distance<=25 or offset<0:
        raise ValueError("Provide a morphology prefix or lemma and valid distance")
    with library() as db:
        result=state(db)
        if source not in result['profile']['enabled']:
            return select(db,result,'0',[],40,offset,[])
        where,args=research.filters(db,source,lemma=lemma,morph=morph,near_lemma=near_lemma,distance=distance)
        return select(db,result,where,args,40,offset,[source])


@mcp.tool(annotations=read,structured_output=True)
def emmaus_study(kind:str,query:str="",book:str="",chapter:int=0,start:int=0,end:int=0,
                 translation:str="",offset:int=0,limit:int=20,requested:bool=True) -> dict[str,Any]:
    """Read Emmaus. Kinds: interlinear (STEPBible, own numbering), passage (preferred or installed translation), chapter_guide (book, chapter), book_guide (book), cross_refs, commentary (optional work ID), translations, search (phrase), dictionary, topics, strongs or occurrences (G/H number), morphology, plans. Set requested=false for automatic lookups. Use next_offset. Quote only the cited edition."""
    with library() as db:
        r=state(db)
        if 'emmaus' not in r['profile']['enabled']:
            r['message']='Emmaus is not installed or is excluded.'
            return r
        p=r['profile']
        if not preferences.permitted(p,kind,requested):
            r['message']='This collection is excluded or requires an explicit request. Change it under Sources → Study preferences.'
            return r
        core=next(s for s in r['sources'] if s['id']=='emmaus')
        if kind in preferences.GUIDES and not core.get('guides'):
            r['message']='This installation does not include v3 guides.'
            return r
        if not translation and kind in ('passage','search'):
            translation=p['translation']
        allowed=[w for w in core.get('commentators',[]) if preferences.permitted(p,kind,requested,w)]
        if kind=='commentary' and query and query.strip().lower().replace(' ','-') not in allowed:
            r['message']='This commentator is unavailable or excluded by your preferences.'
            return r
        r.update(emmaus.query(kind,query=query,book=book,chapter=chapter,start=start,end=end,works=allowed,
                              translation=translation,offset=offset,limit=limit))
        r['kind']=kind
        r['emmaus_request']=dict(kind=kind,requested=requested,query=query,book=book,chapter=chapter,start=start,end=end,translation=translation,offset=offset,limit=limit)
        return r


@mcp.tool(annotations=read,structured_output=True)
def concordance(source:str,lemma:str="",morph:str="",surface:str="",book:str="",chapter:int=0,
                features:list[str]|None=None,near_lemma:str="",distance:int=5,direction:str="either",
                offset:int=0,exact:bool=False) -> dict[str,Any]:
    """Count and page original words. Combine lemma, surface, raw tag prefix, book, chapter, grammar features (e.g. verb, aorist, indicative), nearby lemma within verse before/after/either. OSHB Strong's numbers include prefixes unless exact. Source numbering."""
    with library() as db:
        r=state(db)
        research.require(r,source)
        if offset<0: raise ValueError('Invalid offset')
        where,args=research.filters(db,source,lemma,morph,surface,book,chapter,features,near_lemma,distance,direction,exact)
        counts=db.execute('select book,count(*) from tokens t where '+where+' group by book order by count(*) desc, book',args)
        r['distribution']=dict(counts)
        r['matches']=sum(r['distribution'].values())
        r['unit']='word records in the installed edition'
        return select(db,r,where,args,40,offset,[source])


@mcp.tool(annotations=read,structured_output=True)
def study_context(source:str,book:str,chapter:int,start:int,end:int|None=None) -> dict[str,Any]:
    """Find repetitions and verbal forms, surrounding references and candidate intertexts in up to 25 verses. Uses source numbering. These clues do not establish syntax or intent."""
    with library() as db:
        r=state(db)
        research.require(r,source)
        r.update(research.context(db,source,book,chapter,start,end if end is not None else start,
                                  preferences.permitted(r['profile'],'cross_refs',False)))
        return r


@mcp.tool(annotations=read,structured_output=True)
def compare_readings(book:str,chapter:int,verse:int,editions:list[str]|None=None) -> dict[str,Any]:
    """Compare a verse across SBLGNT and Emmaus Greek editions GRK, TR, BYZ. Surface differences are not manuscript evidence. GRK is amalgamated."""
    with library() as db:
        r=state(db)
        research.require(r,'morphgnt')
        if 'emmaus' not in r['profile']['enabled']:
            raise ValueError('Emmaus must be enabled')
        select(db,r,'t.book=? collate nocase and t.chapter=? and t.verse=?',[book.strip(),chapter,verse],250,0,['morphgnt'])
        r.update(research.readings(r['tokens'],book,chapter,verse,editions))
        return r


@mcp.tool(annotations=read,structured_output=True)
def compare_passages(left:dict[str,Any],right:dict[str,Any]) -> dict[str,Any]:
    """Compare repeated words in two passages. Each side requires source, book, chapter, start, optional end. Use morphgnt and lxx for NT/Greek OT. Give source numbering. Shared vocabulary alone does not establish a quotation."""
    with library() as db:
        r=state(db)
        r.update(research.compare(db,r,left,right))
        return r


@mcp.tool(annotations=read,structured_output=True)
def syntax_study(book:str,chapter:int,verse:int) -> dict[str,Any]:
    """Read a MACULA verse. Roles describe constituent membership, including inherited roles. Use native source numbering. Hebrew equivalents and domain codes are annotations, not word-for-word alignment."""
    with library() as db:
        r=state(db)
        if 'macula' not in r['profile']['enabled']:
            raise ValueError('MACULA is not installed or enabled')
        row=syntax_data.query(HOME,book,chapter,verse)
        r.update(kind='syntax',entries=[row] if row else [],message=(
            'MACULA clause groups. Roles can apply to a whole phrase. Greek equivalents are proposed correspondences.'
            if row else 'No indexed syntax for this verse.'))
        return r


@mcp.tool(meta=meta,annotations=read,structured_output=True)
def open_study(book:str,chapter:int,start:int,end:int|None=None,numbering:str="hebrew") -> dict[str,Any]:
    """Only on explicit request, open the full interactive passage and word explorer."""
    return study_passage(book,chapter,start,end,numbering=numbering)


@mcp.tool(annotations=read,structured_output=True)
def research_passage(book:str,chapter:int,start:int,end:int|None=None,verse:int|None=None,word:int|None=None,numbering:str="hebrew") -> dict[str,Any]:
    """Use numbering="english" for English Psalm references. Hebrew default includes headings. Start every study here. Automatically consult permitted lexical, syntactic and related texts. Focus with verse and 1-based word. Inspect candidate parallels before making claims. Use study_passage for complete wording."""
    import study_research
    api=sys.modules[__name__]
    with study_scope():
        return study_research.gather(api,book,chapter,start,end,verse,word,numbering=numbering)


def _commentary_readings(snapshot, author, reference):
    span = numa._range(reference)
    if not span:
        raise ValueError("Commentary needs a verse or same-chapter range.")
    profile = snapshot["profile"]
    if "emmaus" not in profile["enabled"]:
        return []
    core = next(s for s in snapshot["sources"] if s["id"] == "emmaus")
    book, chapter, start, end = span
    readings = []
    for work in core.get("commentators", []):
        if work not in emmaus.WORKS or work == "tyndale":
            continue
        if not preferences.permitted(profile, "commentary", True, work):
            continue
        name, _, title = emmaus.WORKS[work].partition(", ")
        if work == "geneva":
            name, title = "Geneva Bible", emmaus.WORKS[work]
        if author and not numa._contains(numa._author(name), numa._author(author)):
            continue
        page = emmaus.query("commentary", query=work, book=book, chapter=int(chapter),
                            start=start, end=end, works=[work], limit=1)
        for row in page["entries"]:
            locator = row["locator"].split(" · ", 1)[1]
            body = row["body"].strip()
            if not body:
                continue
            excerpt = body if len(body) <= 520 else body[:520].rsplit(" ", 1)[0] + "…"
            readings.append(dict(author=name, title=title or name, locator=locator,
                                 references=[locator.split(" · ")[0]], reference_kind="commentary",
                                 url=row["url"], citation=row["citation"], match="reference",
                                 excerpt=excerpt, license="pd", context="Opening of the commentary entry. "
                                 "The linked Emmaus edition contains the full entry."))
        if len(readings) == 3:
            break
    return readings


@mcp.tool(meta=meta, annotations=read, structured_output=True)
def search_history(query: str = "", author: str = "", reference: str = "",
                   alternatives: list[str] | None = None, commentary: bool = False,
                   exact_quote: str = "") -> dict[str, Any]:
    """Show historical readings only on request or an accepted offer. Separate author, English verse
    and title or excerpt keywords. For a remembered phrase, supply up to two alternate spellings or
    equivalent phrasings after the original. Optional exact_quote checks literal wording within returned excerpts only. Never treat a paraphrase as a quote. For installed verse
    commentary set commentary=true with reference, optional author and optional excerpt keywords. Never use that mode as
    evidence of a sermon or direct citation."""
    query, author, reference = query.strip(), author.strip(), reference.strip()
    if not any((query, author, reference)):
        raise ValueError("Supply a title, author or verse.")
    if len(query) > 240 or len(author) > 100 or len(reference) > 80:
        raise ValueError("Use short keywords, one author and one verse or same-chapter range.")
    if alternatives and (not query or len(alternatives) > 2 or ":" in query or
                         any(not q.strip() or len(q) > 120 or ":" in q for q in alternatives)):
        raise ValueError("Use up to two short alternatives for keywords only. Pass verses separately.")
    with library() as db:
        snapshot = state(db)
    profile = snapshot["profile"]
    response = dict(kind="history", query=query, author=author, reference=reference,
                    scope="Reviewed commentary excerpts and selected Emmaus openings. Limited coverage." if commentary else
                          "Selected titles, sermons and excerpts. Coverage is limited.")
    if profile["collections"]["commentary"] == "excluded":
        return dict(response, status="excluded", results=[], message="Commentary is disabled in study preferences.")
    results = []
    if commentary:
        openings = _commentary_readings(snapshot, author, reference)
        records = [r for r in json.loads(numa.DATA.read_text(encoding="utf-8"))
                   if r.get("genre") == "commentary" and r.get("text")]
        excluded = [key.replace("-", " ") for key, level in profile["commentators"].items()
                    if level == "excluded"]
        for phrase in [query, *(alternatives or [])]:
            hits = numa.search(phrase, author, reference, records=records, excluded_authors=excluded)
            results = [dict(author=r["author"], title=r["title"], locator=r["locator"],
                            url=r["url"], license=r["license"], match=r["match"],
                            reference_kind="commentary", references=r["references"],
                            excerpt=r["text"], context="Selected excerpt. " + r["provenance"],
                            origin="curated", record_id=r["id"]) for r in hits]
            results.extend(dict(row, origin="emmaus") for row in openings
                           if not phrase or numa._normalize(phrase) in numa._normalize(row["excerpt"]))
            if results:
                if phrase != query:
                    response["matched_query"] = phrase
                break
    else:
        excluded = [key.replace("-", " ") for key, level in profile["commentators"].items()
                    if level == "excluded"]
        named, _ = numa._split_author(numa._normalize(query))
        if named and author and not numa._contains(named, numa._author(author)):
            raise ValueError("Use one author for all search phrases.")
        for phrase in [query, *(alternatives or [])]:
            hits = numa.search(phrase, named or author, reference, excluded_authors=excluded)
            if hits:
                if phrase != query:
                    response["matched_query"] = phrase
                break
        for row in hits:
            item = {k: row[k] for k in ("author", "title", "locator", "url", "match", "license")}
            if row["text"]:
                item.update(excerpt=row["text"], references=row["references"], context=row["provenance"],
                            reference_kind=row.get("reference_kind", "unspecified"))
            else:
                item.update(catalog_only=True, catalog_url=row["catalog_url"], license_scope="metadata only")
            results.append(item)
    if exact_quote.strip():
        for result in results:
            if result.get("excerpt"):
                result["quote_check"] = ("Exact match in excerpt" if exact_quote.strip() in result["excerpt"]
                                         else "Not found in excerpt")
    return dict(response, status="found" if results else "no_match", results=results,
                message=("Cite author, work, locator and URL. Quote only the supplied excerpt. "
                         "An editorial parallel or commentary does not establish an author's citation. "
                         "Never infer a sermon date or a writer's position from a title."
                         if results else "No match in reviewed excerpts or selected entries. Check installed authors and preferences. This does not establish absence in the original work."))


if historical.licensed_link():
    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=True),
              structured_output=True)
    async def historical_citations(book:str, chapter:int, verse:int, author:str="") -> dict[str,Any]:
        """Only when the reader asks about historical writers or accepts a suggestion. Sends one English
        Bible reference and optional author (spurgeon, calvin, whitefield, edwards, simeon, owen)
        to Christian Open Library. Return citation leads, not verified sermons. No prompts or private notes."""
        with library() as db:
            profile = state(db)['profile']
        if profile['collections']['commentary'] == 'excluded':
            return dict(status='excluded', message='Commentary is disabled in study preferences.')
        return await historical.lookup(book, chapter, verse, author)


@mcp.tool(meta=meta,annotations=read,structured_output=True)
def show_evidence(citations:list[str], notes:list[str]|None=None, sections:list[Section]|None=None,
                  title:str="Berean study") -> dict[str,Any]:
    """Default presentation for studies. Use title, sections and up to 96 unique exact citation IDs, in order. Each section.refs lists all relevant 1-based citation numbers. Make the takeaways a continuous reading. Surface the discovery, its significance and any crucial limits in plain English. Include decisive wording with a translation when relevant. Use the note for deeper evidence. Compare readings only with grounds and refs for each. This is the final answer. Do not summarize it, add links or repeat it in chat. Omit sections for a folded bibliography. notes is for older clients only."""
    with study_scope():
        return verified_study(citations,notes,sections,title)


def verified_study(citations,notes,sections,title):
    if not 1<=len(citations)<=96 or any(not c or len(c)>1200 for c in citations):
        raise ValueError('Provide one to 96 returned citation IDs per study.')
    if not title.strip() or len(title)>180:
        raise ValueError('Supply a short study title.')
    groups=None
    if sections is not None:
        if notes is not None or len(set(citations))!=len(citations):
            raise ValueError('Use sections alone and reuse numbers for shared citations.')
        groups=study_delivery.sections_for(sections,len(citations))
    if notes is not None and (len(notes)!=len(citations) or any(
            not note.strip() or len(note)>4000 for note in notes)):
        raise ValueError('Supply one explanation of 1–4000 characters per citation.')
    rows=[]
    for number,key in enumerate(citations,1):
        try:
            result=verify_citation(key)
        except ValueError:
            result={}
        matches=result.get('tokens',[])+result.get('entries',[])
        row=next((r for r in matches if r.get('citation')==key),None)
        if not row or not result.get('verified'):
            rows.append(dict(number=number,unavailable=True))
        else:
            rows.append(dict(row,number=number))
    missing=[row['number'] for row in rows if row.get('unavailable')]
    if missing and (notes is not None or groups):
        raise ValueError(f'Unverified citation positions {missing}. Recheck these records before showing notes.')
    if notes is not None:
        for row,note in zip(rows,notes):
            row['studyNote']=note.strip()
    share_input=None
    if groups:
        import study_depth, study_discussion
        api=sys.modules[__name__]
        share_input=dict(title=title.strip(),citations=citations,sections=deepcopy(groups))
        study_depth.enrich(api,rows,groups)
        study_discussion.attach(api,rows,groups)
    used={row.get('source') for row in rows}
    snapshot = _snapshot.get()
    suggestion = historical.follow_up(snapshot['profile'], snapshot['sources']) if groups else ''
    message = "The interactive answer is complete. No summary, external links, table or bibliography. "
    if suggestion and not any(r.get('kind') == 'commentary' for r in rows):
        message += "Only for relevant sermon preparation, you may ask once, without searching: " + suggestion
    else:
        message += "Stop here. If text is required, ask ONE short follow-up question only."
    return dict(compact=True,external=_snapshot.get()['profile'].get('external','ESV'),entries=rows,walkthrough=bool(groups or notes),
                sections=groups,shareInput=share_input,title=title.strip(),canShare=bool(store and groups),
                sources=[{k:s[k] for k in ('id','title','edition','license','attribution','url','revision') if k in s}
                         for s in _snapshot.get()['sources'] if s['id'] in used],
                message=message)


@mcp.tool(meta={"ui":{"visibility":["app"]},"openai/widgetAccessible":True},
          annotations=ToolAnnotations(readOnlyHint=False,destructiveHint=False,idempotentHint=False,openWorldHint=True),
          structured_output=True)
def share_study(title:str,citations:list[str],sections:list[Section]) -> dict[str,Any]:
    """Only on reader confirmation, create a seven-day link readable by anyone with it. Never send the link."""
    if not REMOTE or not store:
        raise ValueError('Link sharing is available on the hosted service.')
    data=show_evidence(citations,sections=sections,title=title)
    return study_delivery.snapshot(store,gateway.BASE,data)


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
    metadata={'rawSources':raw}
    if payload.get('sections'):
        # Large evidence records belong in the component, not a second model response.
        metadata['fullStudy']=payload
        payload=dict(message=payload['message'],displayed=True,verifiedRecords=len(payload['entries']),
                     sourceCounts={s['id']:sum(e.get('source')==s['id'] for e in payload['entries'])
                                   for s in payload['sources']},
                     readingComparisons=sum(bool(g.get('alternatives')) for g in payload['sections']),
                     sectionCount=len(payload['sections']))
    if REMOTE and 'profile' in payload:
        metadata['profileSlot']=hashlib.sha256(('settings-v1:'+gateway.owner()).encode()).hexdigest()[:24]
    return CallToolResult(
        structuredContent=payload,
        content=[TextContent(type='text',text=json.dumps(payload,ensure_ascii=False))],
        _meta=metadata)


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
    @mcp.custom_route('/read/{key}',methods=['GET'])
    async def shared_study(request):
        return await study_delivery.serve(request,store)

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
