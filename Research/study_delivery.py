"""Validated passage notes and opt-in, time-limited reader snapshots."""
import json
import re
import secrets
import time
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field
from starlette.responses import HTMLResponse, PlainTextResponse
from starlette.concurrency import run_in_threadpool

class Section(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    title: str = Field(min_length=1, max_length=160)
    kind: Literal['Observation','Grammar','Context','Literary connection','Interpretation','Application']
    note: str = Field(min_length=1, max_length=4000)
    refs: list[int] = Field(min_length=1, max_length=96, strict=True)

def sections_for(sections, count):
    if not sections or len(sections)>40:
        raise ValueError('Provide 1–40 sections per study. Split longer studies by passage.')
    output=[]
    used=set()
    for section in sections:
        row=Section.model_validate(section).model_dump()
        row['refs']=list(dict.fromkeys(row['refs']))
        used.update(row['refs'])
        output.append(row)
    if used!=set(range(1,count+1)):
        raise ValueError('Use every citation at least once. Reference numbers start at 1 and must exist.')
    return output

def snapshot(store, base, data):
    if not store:
        raise ValueError('Sharing requires hosted storage.')
    # Keep private account state, tokens and unrelated catalog rows out of the file.
    public={k:data[k] for k in ('title','sections','entries','sources')}
    if len(json.dumps(public,ensure_ascii=False).encode())>1_500_000:
        raise ValueError('This study is too large to share at once. Split it by passage.')
    key=secrets.token_urlsafe(32)
    expiry=int(time.time())+7*86400
    store.put('study-share',key,public,expiry)
    return dict(link=base+'/read/'+key,expires=expiry)

async def serve(request,store):
    from study_export import render_study
    headers={'Cache-Control':'private, no-store','Referrer-Policy':'no-referrer',
             'X-Content-Type-Options':'nosniff','X-Robots-Tag':'noindex, nofollow, noarchive',
             'Content-Security-Policy':"default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"}
    key=request.path_params['key']
    data=None
    if store and re.fullmatch('[A-Za-z0-9_-]{43}',key):
        data=await run_in_threadpool(store.get,'study-share',key)
    if not data:
        return PlainTextResponse('This study link is unavailable or has expired.',404,headers=headers)
    download=request.query_params.get('download')=='1'
    if download:
        headers['Content-Disposition']='attachment; filename="Berean-study.html"'
    return HTMLResponse(render_study(data,hosted=not download),headers=headers)
