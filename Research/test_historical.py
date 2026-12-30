"""Offline MCP round trip against a disposable stateless JSON transport."""
import json
import os
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import httpx
import historical as h
import server
from test_emmaus import SCHEMA

ENV = "BEREAN_COL_LICENSED_URL"
LINK = h.HOST + "/mcp/test-only"
SCHEMA_REF = {"type": "object", "properties": {
    "reference": {"type": "string"}, "author": {"type": "string"},
    "limit": {"type": "integer"}}, "required": ["reference"]}


class LibraryTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {ENV: LINK}))
        self.calls = []
        self.reply = "Fixture only. A citation index entry."
        self.schema = SCHEMA_REF

    def handle(self, request):
        self.assertEqual(str(request.url), h.HOST + "/mcp")
        data = json.loads(request.content)
        method = data["method"]
        self.calls.append(data)
        if method == "initialize":
            result = dict(protocolVersion=data["params"]["protocolVersion"],
                          capabilities={"tools": {}}, serverInfo=dict(name="fixture", version="1"))
        elif method == "notifications/initialized":
            return httpx.Response(202)
        elif method == "tools/list":
            result = {"tools": [dict(name="find_scripture_citations", inputSchema=self.schema),
                                dict(name="read_passage", inputSchema={"type":"object",
                                    "properties":{"ref":{"type":"string"}}, "required":["ref"]})]}
        elif method == "tools/call":
            reply = "Fixture passage" if data["params"]["name"] == "read_passage" else self.reply
            result = dict(content=[dict(type="text", text=reply)])
        else:
            self.fail(method)
        return httpx.Response(200, json=dict(jsonrpc="2.0", id=data["id"], result=result))

    async def search(self, **changes):
        args = dict(book="Luke", chapter=4, verse=3, author="spurgeon")
        args.update(changes)
        return await h.lookup(**args, transport=httpx.MockTransport(self.handle))

    async def test_wire(self):
        data = await self.search()
        self.assertEqual(data["status"], "candidates")
        self.assertNotIn("citation", data)
        self.assertEqual(self.calls[-1]["params"]["name"], "find_scripture_citations")
        self.assertEqual(self.calls[-1]["params"]["arguments"],
                         dict(reference="Luke 4:3", author="Charles Spurgeon", limit=3))
        self.assertNotIn(LINK, str(self.calls))

    async def test_open_search_does_not_pick_a_preacher(self):
        self.assertEqual((await self.search(author=""))["status"], "candidates")
        self.assertEqual(self.calls[-1]["params"]["arguments"], dict(reference="Luke 4:3", limit=3))

    async def test_read_only_first_passage(self):
        self.reply = "P123456 and P567890"
        result = await self.search()
        self.assertEqual(result["passage"]["text"], "Fixture passage")
        self.assertEqual(self.calls[-1]["params"]["arguments"], {"ref":"P123456"})
        self.assertEqual(len([c for c in self.calls if c["method"] == "tools/call"]), 2)

    async def test_empty_vs_failure(self):
        self.reply = "No passage in the library cites Luke 4:3."
        self.assertEqual((await self.search())["status"], "no_match")
        self.reply = "Error " + LINK
        data = await self.search()
        self.assertEqual(data["status"], "unavailable")
        self.assertNotIn(LINK, str(data))

    async def test_filter_cannot_be_dropped(self):
        self.schema = {"properties": {"reference": {"type": "string"}}}
        self.assertEqual((await self.search())["status"], "unavailable")
        self.assertNotIn("tools/call", [c["method"] for c in self.calls])

    async def test_no_unconfigured_traffic(self):
        for url in ("", h.HOST + "/mcp", h.HOST + ".example.org/private", "http://example.org"):
            with patch.dict(os.environ, {ENV: url}):
                self.assertEqual((await self.search())["status"], "unavailable")
        for args in [dict(book="my sermon notes"), dict(verse=0), dict(author="custom text")]:
            with self.assertRaises(ValueError):
                await self.search(**args)
        self.assertFalse(self.calls)

    def test_reader_controls(self):
        p = dict(enabled=["emmaus"], preset="Custom", collections={})
        self.assertFalse(h.follow_up(p, []))
        p["preset"] = "Sermon preparation"
        self.assertEqual(h.follow_up(p, []), "Want me to look for sermons that mention this verse?")
        p["collections"]["commentary"] = "excluded"
        self.assertFalse(h.follow_up(p, []))

    def test_local_follow_up(self):
        home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(server, "HOME", home))
        path = home / "bible.db"
        self.enterContext(patch.dict(os.environ, {ENV: "", "EMMAUS_DB_SOURCE": str(path), "EMMAUS_PACKS_DIR": ""}))
        with closing(sqlite3.connect(path)) as db:
            db.executescript(SCHEMA + """
                INSERT INTO books VALUES(50,'Philippians','Phil','Phil',4);
                INSERT INTO commentaries VALUES (4,'matthew-henry',50,2,6,7,'fixture only');
            """)
        enabled = ["morphgnt", "emmaus"]
        server.configure_sources("Sermon preparation", enabled)
        def reading():
            return server.search_history(author="Henry", reference="Phil 2:6", commentary=True)
        entry = reading()["results"][0]
        self.assertEqual(entry["excerpt"], "fixture only")
        self.assertEqual(entry["reference_kind"], "commentary")
        self.assertIn("2:6", entry["locator"])
        self.assertEqual(server.search_history(author="Henry", reference="Phil 2:6")["results"], [])
        passage = server.research_passage("Philippians", 2, 6)
        self.assertFalse(passage["commentary"])
        key = passage["verses"][0]["anchor"]["citation"]
        def question():
            study = server.show_evidence([key], sections=[
                dict(title="Philippians", kind="Observation", note="Read this verse.", refs=[1])])
            return server.evidence_result(study).structuredContent["message"]
        self.assertIn("how commentators", question())
        response = server.emmaus_study("commentary", "matthew-henry", "Philippians", 2, 6)
        self.assertTrue(server.verify_citation(response["entries"][0]["citation"])["verified"])
        server.configure_sources("Sermon preparation", enabled, commentators={"matthew-henry":"excluded"})
        self.assertEqual(reading()["results"], [])
        self.assertIn("how commentators", question())  # Geneva and Tyndale remain enabled.
        server.configure_sources("Sermon preparation", enabled,
                                 commentators={k:"excluded" for k in ("matthew-henry", "geneva", "tyndale")})
        self.assertNotIn("how commentators", question())
