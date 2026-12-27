"""Exercise the hosted MCP over in-process HTTP, with disposable credentials and storage."""
import asyncio
from base64 import urlsafe_b64encode
from contextlib import contextmanager
from hashlib import sha256
import os
import logging
from pathlib import Path
import secrets
import sys
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import anyio
import httpx

BASE = 'https://berean.test'
CALLBACK = 'https://chatgpt.com/connector_platform_oauth_redirect'
RESOURCE = BASE + '/mcp'


@contextmanager
def pilot(home, keys, database='', registration=None):
    env = dict(BEREAN_HTTP='1', BEREAN_DATABASE_URL=database, RENDER='false',
               BEREAN_REGISTRATION=registration or secrets.token_urlsafe(32), BEREAN_ACCESS=','.join(keys), BEREAN_HOME=home,
               RENDER_EXTERNAL_URL=BASE, BEREAN_URL=BASE, PORT='10000')
    # FastMCP settings and routes are created once at import. Keep stdio tests independent.
    previous = {name: sys.modules.pop(name) for name in ('gateway', 'server') if name in sys.modules}
    try:
        with patch.dict(os.environ, env):
            from server import mcp
            yield mcp.streamable_http_app()
    finally:
        for name in ('gateway', 'server'):
            sys.modules.pop(name, None)
        sys.modules.update(previous)


class HostedTest(unittest.IsolatedAsyncioTestCase):
    async def register(self):
        unauth = await self.client.post('/mcp', json={})
        self.assertEqual(unauth.status_code, 401)
        self.assertIn('oauth-protected-resource', unauth.headers['www-authenticate'])
        resource = await self.client.get('/.well-known/oauth-protected-resource/mcp')
        self.assertEqual(resource.json()['resource'], RESOURCE)
        meta = (await self.client.get('/.well-known/oauth-authorization-server')).json()
        self.assertEqual(meta['issuer'].rstrip('/'), BASE)
        self.assertIn('S256', meta['code_challenge_methods_supported'])
        result = await self.client.post(meta['registration_endpoint'], json={
            'redirect_uris': [CALLBACK], 'client_name': 'Berean smoke test',
            'token_endpoint_auth_method': 'none', 'scope': 'study',
            'grant_types': ['authorization_code', 'refresh_token'], 'response_types': ['code']})
        self.assertEqual(result.status_code, 201, result.text)
        cid=result.json()['client_id']
        import gateway
        with tempfile.TemporaryDirectory() as fresh:
            provider=gateway.Provider(Path(fresh),BASE,{'x'*40:'u'})
            self.assertEqual((await provider.get_client(cid)).client_id,cid)
            self.assertIsNone(await provider.get_client('invalid'))
        return cid

    async def sign_in(self, key, email=False):
        verifier, state = secrets.token_urlsafe(48), secrets.token_urlsafe(24)
        challenge = urlsafe_b64encode(sha256(verifier.encode()).digest()).decode().rstrip('=')
        start = await self.client.get('/authorize', params={
            'response_type': 'code', 'client_id': self.client_id, 'redirect_uri': CALLBACK,
            'scope': 'study', 'state': state, 'resource': RESOURCE,
            'code_challenge': challenge, 'code_challenge_method': 'S256'})
        self.assertTrue(start.is_redirect, start.text)
        ticket = start.headers['location']
        self.assertTrue(ticket.startswith(BASE + '/connect?ticket='))
        form = await self.client.get(ticket)
        self.assertEqual(form.status_code, 200)
        self.assertIn('Send code' if email else 'Allow access', form.text)
        self.assertEqual(form.headers['referrer-policy'], 'same-origin')
        self.assertEqual(form.headers['cache-control'], 'no-store')
        if email:
            from email_login import EmailLogin
            async def submit(**fields):
                return await self.client.post(ticket,headers={'Origin':BASE},data=fields)
            self.assertNotIn('access key',form.text)
            self.assertEqual((await self.client.post(ticket,data={'email':key})).status_code,403)
            self.assertNotIn('location',(await submit(key=self.keys[0])).headers)
            with patch.object(EmailLogin,'post') as send:
                uninvited=await submit(email='uninvited@example.org')
                self.assertIn('Check your email',uninvited.text)
                self.assertNotIn('location',(await submit(otp='123456')).headers)
                send.assert_not_called()
                await submit(reset='1')
                invited=await submit(email=key.upper())
                self.assertEqual(invited.text,uninvited.text)
                send.assert_awaited_once_with('/email-otp/send-verification-otp',{'email':key,'type':'sign-in'})
                send.return_value={}
                self.assertNotIn('location',(await submit(otp='999999')).headers)
                send.return_value={'token':'test','user':{'email':'another@example.org','emailVerified':True}}
                self.assertNotIn('location',(await submit(otp='111111')).headers)
                send.return_value={'token':'test','user':{'email':key,'emailVerified':False}}
                self.assertNotIn('location',(await submit(otp='111111')).headers)
                send.return_value={'token':'test','user':{'email':key,'emailVerified':True}}
                consent=await submit(otp='123456')
                self.assertEqual((await submit(otp='123456')).status_code,400)
        else:
            consent = await self.client.post(ticket, headers={'Origin': BASE}, data={'key': key})
        self.assertEqual(consent.status_code, 303, consent.text)
        redirect = consent.headers['location']
        self.assertTrue(redirect.startswith(CALLBACK + '?'))
        args = parse_qs(urlsplit(redirect).query)
        self.assertEqual(args['state'], [state])
        exchange = await self.client.post('/token', data={
            'grant_type': 'authorization_code', 'client_id': self.client_id, 'resource': RESOURCE,
            'code': args['code'][0], 'redirect_uri': CALLBACK, 'code_verifier': verifier})
        self.assertEqual(exchange.status_code, 200, exchange.text)
        token = exchange.json()
        self.assertEqual(token['scope'], 'study')
        self.assertTrue(token['refresh_token'])
        return token

    async def rpc(self, token, method, params):
        message = {'jsonrpc': '2.0', 'method': method, 'params': params}
        if not method.startswith('notifications/'):
            message['id'] = 1
        response = await self.client.post('/mcp', headers={
            'Authorization': 'Bearer ' + token['access_token'],
            'Accept': 'application/json, text/event-stream', 'MCP-Protocol-Version': '2025-06-18'},
            json=message)
        if 'id' not in message:
            self.assertEqual(response.status_code, 202)
            return
        self.assertEqual(response.status_code, 200, response.text[:500])
        payload = response.json()
        self.assertNotIn('error', payload)
        return payload['result']

    async def call(self, token, name, **args):
        tool = await self.rpc(token, 'tools/call', dict(name=name, arguments=args))
        self.assertFalse(tool.get('isError'), str(tool.get('content'))[:500])
        self.assertNotIn('github.com',str(tool['structuredContent']))
        self.assertNotIn('github.com',str(tool['content']))
        for row in tool['structuredContent'].get('tokens',[]):
            self.assertIn(row['citation'],tool['_meta']['rawSources'])
        return tool['structuredContent']

    async def exercise(self):
        self.client_id = await self.register()
        first, second = [await self.sign_in(key) for key in self.keys]
        for token in (first, second):
            init = await self.rpc(token, 'initialize', {
                'protocolVersion': '2025-06-18', 'capabilities': {},
                'clientInfo': {'name': 'pilot-smoke', 'version': '1'}})
            self.assertIn('tools', init['capabilities'])
            await self.rpc(token, 'notifications/initialized', {})
            catalog = await self.rpc(token, 'tools/list', {})
            self.assertIn('study_passage', {t['name'] for t in catalog['tools']})
        if os.getenv('EMMAUS_DB_SOURCE'):
            result=await self.call(first,'emmaus_study',kind='interlinear',book='Luke',chapter=4,start=4)
            self.assertEqual(result['matches'],21)
            record=result['tokens'][0]['citation']
            self.assertTrue((await self.call(first,'verify_citation',citation=record))['verified'])
            self.assertTrue((await self.call(first,'concordance',source='morphgnt',lemma='ἁρπαγμός'))['matches'])
            self.assertTrue((await self.call(first,'study_context',source='morphgnt',book='Philippians',chapter=2,start=6))['verbal_total'])
            result=await self.call(first,'compare_readings',book='Philippians',chapter=2,verse=6)
            self.assertTrue(result['entries'])
            result=await self.call(first,'compare_passages',left={'source':'lxx','book':'Judges','chapter':6,'start':14},right={'source':'swete','book':'Judges','chapter':6,'start':14})
            self.assertTrue(result['shared_count'])
            if os.getenv('BEREAN_TEST_SYNTAX'):
                result=await self.call(first,'syntax_study',book='Judges',chapter=6,verse=14)
                self.assertTrue(result['entries'][0]['analysis'])
        await self.call(first, 'configure_sources', preset='Greek exegesis', enabled=['morphgnt'])
        if os.getenv('EMMAUS_DB_SOURCE'):
            self.assertFalse((await self.call(first,'verify_citation',citation=record))['verified'])
            self.assertTrue((await self.call(second,'verify_citation',citation=record))['verified'])
        self.assertFalse((await self.call(second, 'list_sources'))['profile']['configured'])
        await self.call(second, 'configure_sources', preset='Custom', enabled=['oshb'])
        a, b = await asyncio.gather(*(self.call(token, 'list_sources') for token in (first, second)))
        self.assertEqual(a['profile']['enabled'], ['morphgnt'])
        self.assertEqual(b['profile']['enabled'], ['oshb'])
        passage = dict(book='Philippians', chapter=2, start=6)
        greek = await self.call(first, 'study_passage', **passage)
        self.assertIn('ἁρπαγμός', {row['lemma'] for row in greek['tokens']})
        self.assertFalse((await self.call(second, 'study_passage', **passage))['tokens'])
        hebrew = await self.call(second, 'study_passage', book='Judges', chapter=6, start=14)
        self.assertEqual({r['source'] for r in hebrew['tokens']}, {'oshb'})
        citation = greek['tokens'][0]['citation']
        self.assertFalse((await self.call(second, 'verify_citation', citation=citation))['verified'])
        refresh = await self.client.post('/token', data={
            'client_id': self.client_id, 'grant_type': 'refresh_token', 'resource': RESOURCE,
            'refresh_token': first['refresh_token']})
        self.assertEqual(refresh.status_code, 200, refresh.text)
        renewed = refresh.json()
        self.assertNotEqual(first['refresh_token'], renewed['refresh_token'])
        self.assertTrue((await self.call(renewed, 'verify_citation', citation=citation))['verified'])

    async def test_hosted_profiles(self):
        self.keys = [secrets.token_urlsafe(36) for _ in range(2)]
        with tempfile.TemporaryDirectory() as home, pilot(home, self.keys) as app:
            if os.getenv('BEREAN_TEST_SYNTAX'):
                (Path(home)/'syntax.db').symlink_to(Path(os.environ['BEREAN_TEST_SYNTAX']).resolve())
            with self.assertLogs('mcp', level=logging.INFO) as logs, self.assertLogs('httpx', level=logging.INFO):
                async with app.router.lifespan_context(app):
                    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                                 base_url=BASE) as self.client:
                        await self.exercise()
            # SDK 1.21 closes each stateless stream while its router is still waiting.
            # Fail on any other SDK error, even if the client received a response.
            for record in logs.records:
                if record.levelno >= logging.ERROR:
                    self.assertEqual(record.name, 'mcp.server.streamable_http')
                    self.assertEqual(record.getMessage(), 'Error in message router')
                    self.assertIsInstance(record.exc_info[1], anyio.ClosedResourceError)
            self.assertEqual(len(list(Path(home).glob('*.json'))), 2)
            self.assertFalse((Path(home) / 'profile.json').exists())

    @unittest.skipUnless(os.getenv('BEREAN_TEST_POSTGRES'), 'Disposable Postgres required')
    async def test_redeploy(self):
        keys=[secrets.token_urlsafe(36) for _ in range(2)]
        secret=secrets.token_urlsafe(36)
        for generation in range(3):
            with tempfile.TemporaryDirectory() as home, pilot(
                    home,keys,os.environ['BEREAN_TEST_POSTGRES'],secret) as app:
                async with app.router.lifespan_context(app), httpx.AsyncClient(
                        transport=httpx.ASGITransport(app=app),base_url=BASE) as self.client:
                    if generation==0:
                        self.client_id=await self.register()
                        a,b=[await self.sign_in(key) for key in keys]
                        await self.call(a,'configure_sources',preset='Greek exegesis',
                                        enabled=['morphgnt'],collections={'guides':'excluded'})
                        await self.call(b,'configure_sources',preset='Custom',enabled=['oshb'])
                        tokens=(await self.call(a,'study_passage',book='Philippians',chapter=2,start=6))['tokens']
                        cites=[r['citation'] for r in tokens[:7]]
                        shared=await self.call(a,'share_study',title='Philippians study',citations=cites,
                            sections=[dict(title='Read carefully',kind='Observation',note='Study the wording.',refs=list(range(1,len(cites)+1)))])
                        self.assertTrue(shared['link'].startswith(BASE+'/read/'))
                    else:
                        page=await self.client.get(shared['link'])
                        self.assertEqual(page.status_code,200)
                        self.assertIn('Study the wording.',page.text)
                        self.assertNotIn('profileSlot',page.text)
                        self.assertIn('no-store',page.headers['Cache-Control'])
                        self.assertNotIn('<script',page.text)
                        self.assertIn('download=1',page.text)
                        offline=await self.client.get(shared['link']+'?download=1')
                        self.assertIn('attachment',offline.headers['Content-Disposition'])
                        self.assertNotIn('?download=1',offline.text)
                        self.assertEqual((await self.client.get(shared['link'][:-2]+'Zx' if not shared['link'].endswith('Zx') else shared['link'][:-2]+'Xz')).status_code,404)
                        first=(await self.call(a,'list_sources'))['profile']
                        second=(await self.call(b,'list_sources'))['profile']
                        self.assertEqual(first['storage'],'postgres')
                        self.assertTrue(first['configured'])
                        self.assertEqual(first['enabled'],['morphgnt'])
                        self.assertEqual(first['collections']['guides'],'excluded')
                        self.assertEqual(second['enabled'],['oshb'])
                        self.assertEqual(second['collections']['guides'],'request')
                        self.assertEqual(first['preset'],'Greek exegesis' if generation==1 else 'Sermon preparation')
                        if generation==1:
                            await self.call(a,'configure_sources',preset='Sermon preparation',enabled=['morphgnt'])
                            form=dict(client_id=self.client_id,grant_type='refresh_token',
                                      resource=RESOURCE,refresh_token=a['refresh_token'])
                            renewed=await self.client.post('/token',data=form)
                            self.assertEqual(renewed.status_code,200)
                            a=renewed.json()
                            self.assertEqual((await self.client.post('/token',data=form)).status_code,400)
                        else:
                            signed_in=await self.sign_in(keys[0])
                            self.assertEqual(first,(await self.call(signed_in,'list_sources'))['profile'])
                self.assertFalse(list(Path(home).glob('*.json')))
                self.assertFalse((Path(home)/'oauth.sqlite').exists())

    async def test_email_migration(self):
        self.keys=[secrets.token_urlsafe(36)]
        secret=secrets.token_urlsafe(36)
        with tempfile.TemporaryDirectory() as home:
            with pilot(home,self.keys,registration=secret) as app:
                async with app.router.lifespan_context(app), httpx.AsyncClient(
                        transport=httpx.ASGITransport(app=app),base_url=BASE) as self.client:
                    self.client_id=await self.register()
                    old=await self.sign_in(self.keys[0])
                    await self.call(old,'configure_sources',preset='Greek exegesis',enabled=['morphgnt'])
            conf={'BEREAN_EMAIL_INVITES':'{"reader@example.org":"legacy","guest@example.org":"reader-0002"}',
                  'BEREAN_AUTH_URL':'https://ep-example.neonauth.c-5.us-west-2.aws.neon.tech/neondb/auth'}
            with patch.dict(os.environ,conf),pilot(home,self.keys,registration=secret) as app:
                async with app.router.lifespan_context(app), httpx.AsyncClient(
                        transport=httpx.ASGITransport(app=app),base_url=BASE) as self.client:
                    self.assertEqual((await self.client.post('/mcp',headers={
                        'Authorization':'Bearer '+old['access_token']},json={})).status_code,401)
                    self.client_id=await self.register()
                    token=await self.sign_in('reader@example.org',email=True)
                    self.assertEqual((await self.call(token,'list_sources'))['profile']['preset'],'Greek exegesis')
                    other=await self.sign_in('guest@example.org',email=True)
                    self.assertFalse((await self.call(other,'list_sources'))['profile']['configured'])
