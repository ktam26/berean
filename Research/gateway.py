"""Invite-only OAuth for a single-process pilot. The SDK handles DCR, token endpoints and PKCE.
No email, passwords, Bible searches or chat transcripts are stored here.
"""
import os, time, secrets, re, hashlib, sqlite3, json
from contextlib import closing
from pathlib import Path
from cryptography.fernet import Fernet, InvalidToken
from base64 import urlsafe_b64encode
from starlette.responses import HTMLResponse, RedirectResponse, PlainTextResponse
from mcp.server.auth.provider import (AccessToken, AuthorizationCode, RefreshToken,
    RegistrationError, AuthorizeError, TokenError, construct_redirect_uri)
from mcp.shared.auth import OAuthToken, OAuthClientInformationFull
from mcp.server.auth.settings import AuthSettings, ClientRegistrationOptions
from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.transport_security import TransportSecuritySettings

BASE = (os.environ.get('RENDER_EXTERNAL_URL') or os.environ.get('BEREAN_URL','')).rstrip('/')
HOME = Path(os.environ.get('BEREAN_HOME',Path.home()/'.berean')).resolve()
SCOPES=['study']
class Access(AccessToken):
    owner:str
class Code(AuthorizationCode):
    owner:str
class Refresh(RefreshToken):
    owner:str

def now():
    return int(time.time())

def valid_redirect(uri):
    return bool(re.fullmatch(r'https://chatgpt\.com/(?:connector_platform_oauth_redirect|connector/oauth/[a-zA-Z0-9_-]{1,150})',str(uri)))

def owner():
    a=get_access_token()
    if not isinstance(a,Access):
        raise PermissionError('Sign in to Berean')
    return a.owner

class Provider:
    def __init__(self,home,base,invites):
        self.email_login=None
        config=os.environ.get('BEREAN_EMAIL_INVITES')
        if config is not None:
            from email_login import EmailLogin
            self.email_login=EmailLogin(os.environ.get('BEREAN_AUTH_URL',''),base,config,invites)
            invites=self.email_login.readers
        if not re.fullmatch(r'https://[a-z0-9.-]+',base) or not invites or (not self.email_login and any(len(x)<32 or not x.isascii() for x in invites)):
            raise ValueError('HTTPS server URL and separate random access keys (32+ characters) required')
        self.base=base
        self.invites=invites
        registration=os.environ.get("BEREAN_REGISTRATION")
        self.registry=None
        if registration:
            if len(registration)<32:
                raise ValueError("Use a random registration key of at least 32 characters")
            self.registry=Fernet(urlsafe_b64encode(hashlib.sha256(registration.encode()).digest()))
        home.mkdir(parents=True,exist_ok=True,mode=0o700)
        self.path=home/'oauth.sqlite'
        self.pending={}
        self.failed=[]
        self.store=None
        url=os.environ.get("BEREAN_DATABASE_URL")
        if url:
            from reader_store import ReaderStore
            self.store=ReaderStore(url,registration)
            return
        if os.environ.get('RENDER')=='true':
            raise RuntimeError("Configure BEREAN_DATABASE_URL before starting Berean on Render")
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("CREATE TABLE IF NOT EXISTS records(kind TEXT,id TEXT,data TEXT,expiry INTEGER,PRIMARY KEY(kind,id))")
        self.path.chmod(0o600)

    def save(self,kind,key,obj,expiry):
        data=obj.model_dump(mode='json')
        if kind in ('access','refresh','code'):
            data.pop('code' if kind=='code' else 'token')
        if self.email_login and kind in ('code','access','refresh'):
            data['email_login']=True
        if self.store:
            self.store.put(kind,key,data,expiry)
            return
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute('delete from records where expiry<=?',(now(),))
            if db.execute('select count(*) from records where kind=?',(kind,)).fetchone()[0]>=4096:
                raise ValueError('Too many active registrations')
            db.execute('INSERT INTO records VALUES(?,?,?,?)',(kind,hashlib.sha256(key.encode()).hexdigest(),json.dumps(data),expiry))

    def get(self,kind,key,cls,consume=False):
        if self.store:
            data=self.store.get(kind,key,consume)
        else:
            sql='DELETE FROM records' if consume else 'SELECT data FROM records'
            sql+=' WHERE kind=? AND id=? AND expiry>?' + (' RETURNING data' if consume else '')
            with closing(sqlite3.connect(self.path)) as db, db:
                row=db.execute(sql,(kind,hashlib.sha256(key.encode()).hexdigest(),now())).fetchone()
            data=json.loads(row[0]) if row else None
        if data is not None:
            if kind!='client':
                if data.pop('email_login',False)!=bool(self.email_login):
                    return None
                data['code' if kind=='code' else 'token']=key
                if data['owner'] not in self.invites.values():
                    return None
            return cls.model_validate(data)

    async def register_client(self,client_info):
        if not client_info.redirect_uris or not all(map(valid_redirect,client_info.redirect_uris)):
            raise RegistrationError('invalid_redirect_uri','Use the ChatGPT callback.')
        # The SDK returns the updated client ID in its registration response.
        # Seal only the validated OAuth metadata, never the user's access key.
        if self.registry:
            data=dict(host=self.base,nonce=client_info.client_id,
                      callbacks=[str(u) for u in client_info.redirect_uris],
                      method=client_info.token_endpoint_auth_method,
                      secret=client_info.client_secret,expiry=client_info.client_secret_expires_at)
            raw=json.dumps(data,separators=(',',':')).encode()
            if len(raw)>1024:
                raise RegistrationError("invalid_client_metadata","Registration too large")
            client_info.client_id=self.registry.encrypt(raw).decode()
            return
        self.save('client',client_info.client_id,client_info,now()+90*86400)

    async def get_client(self,client_id):
        if self.registry:
            if not client_id or len(client_id)>1800:
                return None
            try:
                data=json.loads(self.registry.decrypt(client_id.encode()))
            except InvalidToken:
                return None
            if data['host']!=self.base or not all(map(valid_redirect,data['callbacks'])):
                return None
            return OAuthClientInformationFull(client_id=client_id,client_secret=data['secret'],
                client_secret_expires_at=data['expiry'],redirect_uris=data['callbacks'],
                token_endpoint_auth_method=data['method'],scope='study',
                grant_types=['authorization_code','refresh_token'],response_types=['code'])
        return self.get('client',client_id,OAuthClientInformationFull)

    async def authorize(self,client,params):
        if not valid_redirect(params.redirect_uri) or str(params.resource or self.base+'/mcp')!=self.base+'/mcp':
            raise AuthorizeError('invalid_request','Unexpected callback or audience')
        self.pending={k:v for k,v in self.pending.items() if v[0]>now()}
        if len(self.pending)>=256:
            raise AuthorizeError('temporarily_unavailable')
        ticket=secrets.token_urlsafe(32)
        self.pending[ticket]=(now()+300,client.client_id,params)
        return self.base+'/connect?ticket='+ticket

    async def consent(self,request):
        headers={'Cache-Control':'no-store','Referrer-Policy':'same-origin','Content-Security-Policy':"default-src 'none'; style-src 'unsafe-inline'; form-action 'self' https://chatgpt.com; frame-ancestors 'none'"}
        ticket=request.query_params.get('ticket','')
        item=self.pending.get(ticket)
        if not item or item[0]<=now():
            return PlainTextResponse('Expired. Start again in ChatGPT.',400,headers=headers)
        if self.email_login:
            user=await self.email_login.handle(request,ticket,self.pending,headers)
            if not isinstance(user,str):
                return user
            return self.complete(ticket,user,headers)
        if request.method=='GET':
            page="""<!doctype html><html lang=en><meta name=viewport content="width=device-width,initial-scale=1"><title>Connect Berean</title>
            <style>body{margin:12vh auto;padding:24px;max-width:460px;background:#F4EFE5;color:#2B241B;font:18px/1.6 Georgia}button,input{display:block;padding:12px;border-radius:6px;border:1px solid #DCD1BF;margin:12px 0;font-size:16px}button{background:#8A5A2B;color:white}</style>
            <h1>Connect Berean to ChatGPT</h1><p>Allow ChatGPT to search your selected editions, check citations and update your source preferences. The pilot stores your preferences and session credentials. Keep your personal access key out of chat.</p>
            <form method=post><label>Berean access key<input name=key type=password maxlength=256 required autocomplete=off></label><button>Allow access</button></form></html>"""
            return HTMLResponse(page,headers=headers)
        if request.headers.get('origin')!=self.base:
            return PlainTextResponse('Invalid origin',403)
        self.failed=[t for t in self.failed if t>now()-60]
        if len(self.failed)>60:
            return PlainTextResponse('Try again later',429)
        form=await request.form()
        key=str(form.get('key',''))
        user=next((u for k,u in self.invites.items() if key.isascii() and secrets.compare_digest(k,key)),None)
        if not user:
            self.failed.append(now())
            return PlainTextResponse('Invalid key. Go back and try again.',403,headers=headers)
        return self.complete(ticket,user,headers)

    def complete(self,ticket,user,headers):
        item=self.pending.pop(ticket,None)
        if not item or item[0]<=now() or user not in self.invites.values():
            return PlainTextResponse('Expired',400)
        _,client,p=item
        value=secrets.token_urlsafe(40)
        code=Code(code=value,client_id=client,owner=user,expires_at=now()+90,scopes=p.scopes or SCOPES,
                  redirect_uri=p.redirect_uri,redirect_uri_provided_explicitly=p.redirect_uri_provided_explicitly,
                  code_challenge=p.code_challenge,resource=self.base+'/mcp')
        self.save('code',value,code,code.expires_at)
        url=construct_redirect_uri(str(p.redirect_uri),code=value,state=p.state,iss=self.base)
        return RedirectResponse(url,status_code=303,headers=headers)

    async def load_authorization_code(self,client,authorization_code):
        c=self.get('code',authorization_code,Code)
        return c if c and c.client_id==client.client_id else None

    async def load_refresh_token(self,client,refresh_token):
        t=self.get('refresh',refresh_token,Refresh)
        return t if t and t.client_id==client.client_id else None

    def issue(self,client,user):
        token=Access(token=secrets.token_urlsafe(40),owner=user,client_id=client.client_id,scopes=SCOPES,expires_at=now()+3600,resource=self.base+'/mcp')
        refresh=Refresh(token=secrets.token_urlsafe(40),owner=user,client_id=client.client_id,scopes=SCOPES,expires_at=now()+2592000)
        self.save('access',token.token,token,token.expires_at)
        self.save('refresh',refresh.token,refresh,refresh.expires_at)
        return OAuthToken(access_token=token.token,refresh_token=refresh.token,expires_in=3600,scope='study')

    async def exchange_authorization_code(self,client,authorization_code):
        code=self.get('code',authorization_code.code,Code,True)
        if not code or code.client_id!=client.client_id:
            raise TokenError('invalid_grant')
        return self.issue(client,code.owner)

    async def exchange_refresh_token(self,client,refresh_token,scopes):
        t=self.get('refresh',refresh_token.token,Refresh,True)
        if not t or t.client_id!=client.client_id or set(scopes or [])-set(t.scopes):
            raise TokenError('invalid_grant')
        return self.issue(client,t.owner)

    async def load_access_token(self,token):
        t=self.get('access',token,Access)
        return t if t and str(t.resource)==self.base+'/mcp' else None

    async def revoke_token(self,token):
        if isinstance(token,RefreshToken):
            self.get('refresh',token.token,Refresh,True)
        else:
            self.get('access',token.token,Access,True)

def options():
    keys=[k.strip() for k in os.getenv('BEREAN_ACCESS',os.getenv('BEREAN_KEYS','')).split(',') if k.strip()]
    provider=Provider(HOME,BASE,{k:hashlib.sha256(k.encode()).hexdigest() for k in keys})
    reg=ClientRegistrationOptions(enabled=True,valid_scopes=SCOPES,default_scopes=SCOPES)
    auth=AuthSettings(issuer_url=BASE,resource_server_url=BASE+'/mcp',client_registration_options=reg,required_scopes=SCOPES)
    allowed=TransportSecuritySettings(enable_dns_rebinding_protection=True,allowed_hosts=[BASE[8:]],allowed_origins=[BASE,'https://chatgpt.com'])
    return dict(stateless_http=True,json_response=True,host='0.0.0.0',port=int(os.getenv('PORT',10000)),
                transport_security=allowed,auth_server_provider=provider,auth=auth)
