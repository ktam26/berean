"""Invite-only email sign-in. Neon verifies the mailbox, Berean grants access."""
import hashlib
import json
import logging
import re
import time
from dataclasses import dataclass

import httpx
from starlette.responses import HTMLResponse, PlainTextResponse

LOG = logging.getLogger('berean.auth')
EMAIL = re.compile(r"[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,63}")
ENDPOINT = re.compile(r'https://ep-[a-z0-9-]+\.neonauth\.[a-z0-9.-]+\.neon\.tech/[a-zA-Z0-9_-]+/auth')


@dataclass
class Challenge:
    email: str
    expires: float
    attempts: int = 0
    busy: bool = False


class EmailLogin:
    def __init__(self, endpoint, origin, config, legacy):
        self.endpoint = endpoint.rstrip('/')
        if not ENDPOINT.fullmatch(self.endpoint):
            raise ValueError('Set the Neon Auth URL for this branch')
        self.origin = origin
        self.readers = {}
        entries = json.loads(config)
        if not isinstance(entries,dict) or not entries:
            raise ValueError('A private email invite list is required')
        for address, identifier in entries.items():
            email=address.strip().lower()
            if len(email)>254 or not EMAIL.fullmatch(email) or email in self.readers:
                raise ValueError('Invalid or duplicate invite')
            if identifier=='legacy':
                if len(legacy)!=1:
                    raise ValueError('Migration requires exactly one existing reader')
                profile=next(iter(legacy.values()))
            elif isinstance(identifier,str) and re.fullmatch('[a-z0-9-]{8,64}',identifier):
                profile=hashlib.sha256(('reader-v1:'+identifier).encode()).hexdigest()
            else:
                raise ValueError('Invalid reader ID')
            if profile in self.readers.values():
                raise ValueError('Each invite needs a separate profile')
            self.readers[email]=profile
        self.challenges={}
        self.sent={}

    async def post(self, path, body):
        try:
            async with httpx.AsyncClient(timeout=15,trust_env=False) as client:
                response=await client.post(self.endpoint+path,json=body,
                                           headers={'Origin':self.origin})
                if response.is_success:
                    result=response.json()
                    return result if isinstance(result,dict) else {}
                LOG.warning('Email verification returned HTTP %d',response.status_code)
        except (httpx.HTTPError,ValueError):
            LOG.warning('Email verification unavailable')
        return {}

    def page(self, headers, verify=False, error=''):
        if verify:
            title='Check your email'
            note='If this address is invited, you’ll receive a six-digit code. Enter it here to connect ChatGPT.'
            control="""<label>Email code<input name=otp type=text inputmode=numeric pattern="[0-9]{6}" maxlength=6 autocomplete=one-time-code required autofocus></label>
            <button>Verify and allow access</button></form><form method=post><button class=link name=reset value=1>Use another email or resend</button>"""
        else:
            title='Connect Berean'
            note='Use the email address on your invitation. We’ll send a one-time code.'
            control="""<label>Email address<input type=email name=email autocomplete=email maxlength=254 required autofocus></label><button>Send code</button>"""
        return HTMLResponse(f"""<!doctype html><html lang=en><meta charset=utf-8>
        <meta name=viewport content="width=device-width,initial-scale=1"><title>{title} · Berean</title>
        <style>:root{{color-scheme:light;--paper:#f4efe5;--ink:#2b241b;--accent:#80512a;--line:#d5c5ae;--field:#fffdf7}}
        @media(prefers-color-scheme:dark){{:root{{color-scheme:dark;--paper:#171614;--ink:#f5f0e7;--accent:#e4b980;--line:#544633;--field:#24221e}}}}
        body{{margin:10vh auto;max-width:380px;padding:24px;font:16px/1.5 system-ui;background:var(--paper);color:var(--ink)}}
        h1{{font: bold 32px Georgia;margin:12px 0}}small{{display:block;font-size:13px}}label{{font-weight:600}}
        form{{margin:18px 0}}input,button{{color:inherit;display:block;box-sizing:border-box;width:100%;border:1px solid var(--line);background:var(--field);padding:12px;border-radius:9px;font:inherit;margin-top:6px}}
        button{{cursor:pointer;margin-top:15px;background:var(--accent);color:var(--paper);font-weight:600;border:none}}
        .link{{background:transparent;color:var(--accent);padding:2px;font-size:14px}}[role=alert]{{color:var(--accent)}}</style>
        <main><small>Berean Study · Invite only</small><h1>{title}</h1><p>{note}</p><div role=alert>{error}</div>
        <form method=post>{control}</form><small>Connecting lets ChatGPT search your editions, check citations and update your study preferences. Keep your code out of chat.</small></main></html>""",headers=headers)

    async def handle(self,request,ticket,pending,headers):
        now=time.time()
        self.challenges={k:c for k,c in self.challenges.items() if k in pending and c.expires>now}
        challenge=self.challenges.get(ticket)
        if request.method=='GET':
            return self.page(headers,bool(challenge))
        if request.headers.get('origin')!=self.origin:
            return PlainTextResponse('Invalid origin',403,headers=headers)
        form=await request.form()
        if challenge and challenge.busy:
            return PlainTextResponse('Please wait.',429,headers=headers)
        if form.get('reset'):
            self.challenges.pop(ticket,None)
            return self.page(headers)
        if not challenge:
            email=str(form.get('email','')).strip().lower()
            if len(email)>254 or not EMAIL.fullmatch(email):
                return self.page(headers,error='Enter your invited email address.')
            challenge=Challenge(email,min(pending[ticket][0],now+300),busy=True)
            self.challenges[ticket]=challenge
            if email in self.readers and now-self.sent.get(email,0)>=60:
                self.sent[email]=now
                await self.post('/email-otp/send-verification-otp',{'email':email,'type':'sign-in'})
            challenge.busy=False
            return self.page(headers,True)
        challenge.attempts+=1
        email=challenge.email
        otp=str(form.get('otp','')).strip()
        if email in self.readers and re.fullmatch('[0-9]{6}',otp):
            challenge.busy=True
            result=await self.post('/sign-in/email-otp',{'email':email,'otp':otp})
            challenge.busy=False
            user=result.get('user') or {}
            if (isinstance(user,dict) and user.get('emailVerified') is True
                    and str(user.get('email','')).lower()==email and result.get('token')
                    and challenge.expires>time.time() and self.challenges.get(ticket) is challenge):
                self.challenges.pop(ticket,None)
                return self.readers[email]
        if challenge.attempts>=5:
            self.challenges.pop(ticket,None)
            pending.pop(ticket,None)
            return PlainTextResponse('Start again in ChatGPT to request a new code.',429,headers=headers)
        return self.page(headers,True,'Code invalid or expired. Check your latest email and try again.')
