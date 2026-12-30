"""Exercise search against both optional databases without downloading data."""
from contextlib import closing
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import editions
import emmaus
import history_search as history
import numa
from test_editions import sample
from test_emmaus import SCHEMA


class HistorySearch(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = self.home / "bible.db"
        self.enterContext(patch.dict(os.environ, EMMAUS_DB_SOURCE=str(self.path)))
        self.profile = dict(collections={"commentary": "request"}, enabled=[], commentators={})
        self.snapshot = dict(profile=self.profile, sources=[])

    def search(self, **kwargs):
        kwargs.setdefault("commentary", True)
        return history.lookup(self.home, self.snapshot, **kwargs)

    def install_core(self, rows):
        with closing(sqlite3.connect(self.path)) as db:
            db.executescript(SCHEMA + "INSERT INTO books VALUES (43,'John','Jn','John',21);")
            db.executemany("INSERT INTO commentaries VALUES (?,?,43,3,?,?,?)", rows)
            db.commit()
        self.profile["enabled"].append("emmaus")
        self.snapshot["sources"].append(emmaus.status())

    def install_edition(self, work, body):
        data = sample(work)
        data["books"][0]["chapters"][0]["chapter"]["content"][1]["content"] = [body]
        with closing(sqlite3.connect(self.home / "history.db")) as db:
            editions.install(db, work, data)

    def assert_window(self, item, body, target):
        start = item["excerpt_start"]
        self.assertGreater(start, 0)
        self.assertLessEqual(len(item["excerpt"]), history.WINDOW)
        self.assertEqual(item["excerpt"], body[start:start + len(item["excerpt"])])
        self.assertIn(target, item["excerpt"])
        self.assertTrue(item["truncated"])

    def test_all_works_and_long_late_entry(self):
        target = "Thén, LOVE\n  descended."
        full = ("Opening. " * 120) + target + (" Later." * 180)
        self.install_core([(3, "john-gill", 16, 16, "one"), (4, "scofield", 16, 16, "two"),
                           (5, "matthew-henry", 16, 16, "three"),
                           *[(i, "lightfoot", 16, 16, "four") for i in range(6, 95)],
                           (95, "lightfoot", 16, 18, full)])
        item, = self.search(reference="John 3:16", query="love descended")["results"]
        self.assertEqual(item["author"], "John Lightfoot")
        self.assertEqual(item["references"], ["John 3:16–18"])
        self.assertEqual(item["origin"], "emmaus")
        self.assertEqual(emmaus.verify(item["record_id"])["body"], full)
        self.assert_window(item, full, "LOVE\n  descended")
        result = self.search(reference="John 3:16", exact_quote=target)["results"]
        self.assertLessEqual(len(result), history.LIMIT)
        self.assertEqual(result[0]["quote_check"], "Exact match in excerpt")
        self.assert_window(result[0], full, target)
        for query in ("", target):
            item, = self.search(author="Lightfoot", query=query, exact_quote=target)["results"]
            self.assert_window(item, full, target)
        self.assertFalse(self.search(author="Gill", query="descended")["results"])
        self.assertFalse(self.search(author="Lightfoot", reference="John 3:19", query="love")["results"])
        self.assertFalse(self.search(author="Lightfoot", reference="John 3:17", commentary=False)["results"])

    def test_edition_retrieval_and_literal_quote(self):
        target = "A shepherd’s word.\n  Keep  still!"
        text = "Watch. " * 210 + target + " After this." * 95
        self.install_edition("keil-delitzsch", text)
        item, = self.search(reference="Ps 46:9–11", author="Keil & Delitzsch", exact_quote=target)["results"]
        self.assertEqual(item["origin"], "edition")
        self.assertTrue(item["record_id"].startswith("keil-delitzsch|Psalms|46|10|10|"))
        self.assertEqual(item["rights_url"], editions.PD)
        self.assertEqual(item["locator"], "Psalms 46:10")
        self.assertEqual(item["quote_scope"], "complete installed entry")
        self.assert_window(item, text, target)
        for change in [target.lower(), target.replace("’", "'"), target.replace("  ", " "), " " + target + "  "]:
            hit, = self.search(author="Delitzsch", query="keep still", exact_quote=change)["results"]
            self.assertEqual(hit["quote_check"], "Not found in excerpt")
            self.assert_window(hit, text, "Keep  still")
        alt = self.search(author="Keil", query="unrelated", alternatives=["keep still"])
        self.assertEqual(alt["matched_query"], "keep still")
        self.assertEqual(alt["results"][0]["record_id"], item["record_id"])
        for args in [dict(reference="Psalm 46:9"), dict(reference="Psalm 46:11"),
                     dict(reference="Psalm 47:10"), dict(author="Calvin", query="keep still")]:
            self.assertFalse(self.search(**dict({"author": "Keil"}, **args))["results"])

    def test_shared_anchor_does_not_merge_distinct_notes_or_keywords(self):
        self.install_core([(4, "scofield", 16, 16, "Love at the beginning."),
                           (5, "scofield", 16, 16, "Grace at the end."),
                           (6, "john-gill", 16, 16, "Grace is mentioned before love.")])
        self.profile["commentators"] = {"scofield": "secondary", "john-gill": "primary"}
        hits = self.search(reference="John 3:16")["results"]
        self.assertEqual([r["work"] for r in hits if r["origin"] == "emmaus"],
                         ["john-gill", "scofield", "scofield"])
        item, = self.search(reference="John 3:16", query="love grace")["results"]
        self.assertEqual(item["work"], "john-gill")
        self.assertFalse(self.search(author="Scofield", query="love grace")["results"])

    def test_reviewed_extract_priority_unless_full_record_is_needed(self):
        target = "Fixture beyond the reviewed selection."
        self.install_edition("john-calvin", "enemies " * 120 + target)
        args = dict(author="Calvin", reference="Psalm 46:10", query="enemies")
        for quote, origin in [("", "curated"), ("enemies of the people of God", "curated"),
                              ("not a real quotation", "curated"), (target, "edition")]:
            item, = self.search(**args, exact_quote=quote)["results"]
            self.assertEqual(item["origin"], origin)
        self.assertFalse(self.search(author="Calvin", reference="Psalm 46:10", query="unrelated")["results"])

    def test_missing_excluded_and_failed_sources(self):
        args = dict(reference="Psalm 46:10", author="Keil")
        unknown = self.search(**args)
        self.assertEqual(unknown["coverage"]["status"], "absent")
        self.assertFalse((self.home / "history.db").exists())
        self.install_edition("keil-delitzsch", "Still")
        self.assertEqual(self.search(**args, query="unrelated")["coverage"]["status"], "no_match")
        self.profile["commentators"] = {"keil-delitzsch": "excluded", "john-calvin": "excluded"}
        self.assertEqual(self.search(**args)["status"], "excluded")
        self.assertEqual(self.search(reference="Ps 46:10", author="Calvin")["status"], "excluded")
        self.profile["commentators"].clear()
        (self.home / "history.db").write_bytes(b"corrupt database")
        failed = self.search(**args)
        self.assertEqual(failed["coverage"]["status"], "failure")
        self.assertEqual(failed["status"], "unavailable")
        partial = self.search(reference="Psalm 46:10")
        self.assertEqual(partial["coverage"]["status"], "partial")
        self.assertEqual(partial["coverage"]["sources"]["edition"], "failure")
        self.assertEqual({r["origin"] for r in partial["results"]}, {"curated"})
        self.profile["collections"]["commentary"] = "excluded"
        self.assertEqual(self.search(**args)["status"], "excluded")

    def test_emmaus_preferences_and_failure(self):
        self.install_core([(5, "john-gill", 16, 17, "A long supper.")])
        args = dict(author="Gill", reference="John 3:16")
        self.profile["commentators"]["john-gill"] = "excluded"
        self.assertEqual(self.search(**args)["status"], "excluded")
        self.profile["commentators"].clear()
        self.profile["enabled"].clear()
        self.assertEqual(self.search(**args)["status"], "excluded")
        self.profile["enabled"].append("emmaus")
        self.path.write_bytes(b"corrupt")
        self.assertEqual(self.search(**args)["coverage"]["status"], "failure")

    def test_catalog_only_and_missing_reviewed_file(self):
        args = dict(author="Augustine", query="grace and free will", commentary=False)
        result = self.search(**args)
        self.assertEqual(result["coverage"]["status"], "catalog_only")
        self.assertNotIn("excerpt", result["results"][0])
        with patch.object(numa, "DATA", self.home / "missing.json"):
            self.assertEqual(self.search(**args)["coverage"]["status"], "failure")

    def test_bounds_and_alternative_filters(self):
        for args in [dict(author="Calvin"), dict(query="love"), dict(reference="John 3:1–4:5"),
                     dict(reference="John 3:177"), dict(reference="Jn 3:1", exact_quote="x" * 501),
                     dict(author="Keil", query="faith", alternatives=["love", "hope", "peace"]),
                     dict(author="Keil", query="faith", alternatives=["Calvin grace"]),
                     dict(query="John 3:16", reference="Psalm 46:10")]:
            with self.subTest(args=args), self.assertRaises(ValueError):
                self.search(**args)
