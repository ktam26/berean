import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import server


class PsalmHistory(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.enterContext(patch.dict(os.environ, dict(BEREAN_HOME=tmp.name, EMMAUS_DB_SOURCE='', EMMAUS_PACKS_DIR='')))
        home = patch.object(server, "HOME", Path(tmp.name))
        home.start()
        self.addCleanup(home.stop)

    def lookup(self, **args):
        return server.search_history(reference="Psalm 46:10", commentary=True, **args)["results"]

    def test_two_authors(self):
        self.assertEqual({r["author"] for r in self.lookup()},
                         {"John Calvin", "Charles Haddon Spurgeon"})

    def test_quote_scope(self):
        for phrase, expected in [("enemies of the Church", "Not found in excerpt"),
                                 ("enemies of the people of God", "Exact match in excerpt")]:
            row, = self.lookup(author="Calvin", query="enemies", exact_quote=phrase)
            self.assertEqual(row["quote_check"], expected)
            self.assertEqual(row["origin"], "curated")

    def test_previous_excerpt(self):
        result = server.search_history(reference="Psalm 23:1", commentary=True, author="Calvin")
        self.assertEqual(result["status"], "found")

    def test_inventory(self):
        items = server.list_sources()["history_inventory"]["commentary"]
        self.assertTrue(any("Psalm 46:10" in r["references"] for r in items))

    def test_unrelated_query(self):
        self.assertFalse(self.lookup(author="Spurgeon", query="unrelated"))
