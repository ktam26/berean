import json
import secrets
import unittest
from unittest.mock import patch

import httpx
from reader_store import ReaderStore

class TransportTest(unittest.TestCase):
    def test_encrypted_profile_and_expiry(self):
        url='postgresql://test:example@ep-test-pooler.c-5.us-west-2.aws.neon.tech/neondb'
        records={}
        def send(request):
            self.assertEqual(str(request.url),'https://api.c-5.us-west-2.aws.neon.tech/sql')
            self.assertEqual(request.headers['Neon-Connection-String'],url)
            payload=json.loads(request.content)
            sql,args=payload['query'],payload['params']
            self.assertNotIn('%s',sql)
            self.assertNotIn('reader-secret',str(args))
            self.assertNotIn('Greek exegesis',str(args))
            rows=[]
            if sql.startswith('INSERT'):
                if len(args)>3:
                    self.assertTrue(args[3].isdigit())
                records[tuple(args[:2])]=[args[2],args[3] if len(args)>3 else None]
            if sql.startswith('SELECT count'):
                rows=[['0']]
            elif sql.startswith('SELECT') or 'RETURNING' in sql:
                self.assertIn('id=$2',sql)
                key=tuple(args)
                if key in records:
                    rows=[records.pop(key) if 'RETURNING' in sql else records[key]]
            return httpx.Response(200,json={'rows':rows})
        client=httpx.Client(transport=httpx.MockTransport(send),headers={'Neon-Connection-String':url})
        with client, patch('reader_store.httpx.Client',return_value=client):
            secret=secrets.token_urlsafe(36)
            first=ReaderStore(url,secret)
            p={'preset':'Greek exegesis'}
            first.put('profile','reader-secret',p)
            first.put('refresh','key',{'a':1},2000000000.0)
            second=ReaderStore(url,secret)
            self.assertEqual(second.get('profile','reader-secret'),p)
            self.assertIsNone(second.get('profile','another'))
            self.assertEqual(second.get('refresh','key',True),{'a':1})
            self.assertIsNone(second.get('refresh','key',True))
