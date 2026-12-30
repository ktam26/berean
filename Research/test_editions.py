import io
import json
import os
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import editions


def sample(work="john-calvin"):
    return {
        "commentary": {"id": work, "licenseUrl": editions.PD, "numberOfBooks": 1,
                       "totalNumberOfChapters": 1, "totalNumberOfVerses": 2},
        "books": [{"id": "PSA", "chapters": [{"chapter": {"number": 46, "content": [
            {"type": "verse", "number": 8, "content": ["First."]},
            {"type": "verse", "number": 10, "content": [
                "Be ", {"text": "still"}, {"noteId": 1, "text": "Editor's note"},
                {"lineBreak": True}, "הַרְפּוּ"]},
        ]}}]}],
    }


class EditionsTest(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)

    def test_readings(self):
        for work in editions.EDITIONS:
            self.assertEqual(editions.install(self.db, work, sample(work)), 2)
        rows = self.db.execute("SELECT book,chapter,start,end,body FROM readings ORDER BY id").fetchall()
        self.assertEqual(rows, [("Psalms", 46, 8, 8, "First."),
                                ("Psalms", 46, 10, 10, "Be still\nהַרְפּוּ")] * 2)

    def test_ranges_require_a_matching_heading(self):
        data = sample()
        items = data["books"][0]["chapters"][0]["chapter"]["content"]
        items[0]["content"] = ["Psalm 46:8-9\nAn entry"]
        items[1]["content"] = ["Psalm 47:10-11\nA different chapter"]
        editions.install(self.db, "john-calvin", data)
        self.assertEqual(self.db.execute("SELECT start,end FROM readings ORDER BY id").fetchall(),
                         [(8, 9), (10, 10)])

    def test_rollback(self):
        editions.install(self.db, "john-calvin", sample())
        for key, value in (("licenseUrl", "restricted"), ("id", "other"),
                           ("totalNumberOfVerses", 3)):
            data = sample()
            data["commentary"][key] = value
            data["books"][0]["chapters"][0]["chapter"]["content"][0]["content"] = ["Changed"]
            with self.assertRaises(ValueError):
                editions.install(self.db, "john-calvin", data)
            self.assertEqual(self.db.execute("SELECT body FROM readings WHERE start=8").fetchone(),
                             ("First.",))

    def test_partial_network_failure(self):
        response = io.BytesIO(json.dumps(sample("keil-delitzsch")).encode())
        with tempfile.TemporaryDirectory() as home, patch.dict(os.environ, BEREAN_HOME=home), \
                patch.object(editions, "urlopen", side_effect=[OSError("offline"), response]), \
                patch("sys.stderr", new_callable=io.StringIO) as errors:
            editions.main()
            self.assertIn("offline", errors.getvalue())
            with editions.closing(sqlite3.connect(os.path.join(home, "history.db"))) as db:
                self.assertEqual(db.execute("SELECT DISTINCT work FROM readings").fetchall(),
                                 [("keil-delitzsch",)])
