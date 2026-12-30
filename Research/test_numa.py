"""Offline checks for the reviewed historical selection and its search rules."""
import json
import unittest
import tempfile
from pathlib import Path
from unittest.mock import patch

import numa


def work(key, **changes):
    record = dict(id=key, author="René Martin", title="Grace", locator="Chapter 1",
                  url=f"https://numabible.com/works/{key}/", license="pd",
                  ai_allowed=True, text="", references=[])
    record.update(changes)
    return record


class NumaTest(unittest.TestCase):
    def test_offline_and_request_only(self):
        import server
        with tempfile.TemporaryDirectory() as folder, patch.object(server, "HOME", Path(folder)), \
                patch("socket.socket.connect", side_effect=AssertionError("Unexpected outbound call")), \
                patch.object(numa, "search", wraps=numa.search) as lookup:
            server.research_passage("Luke", 4, 3)
            lookup.assert_not_called()
            result = server.search_history(author="Polycarp", reference="Ephesians 2:8")
            self.assertEqual(result["results"][0]["references"], ["Ephesians 2:8-9"])
            lookup.assert_called_once()

    def test_catalog_integrity(self):
        records = json.loads(numa.DATA.read_text(encoding="utf-8"))
        self.assertEqual(len(records), len({row["id"] for row in records}))
        for row in records:
            with self.subTest(record=row["id"]):
                self.assertTrue(numa.search(author=row["author"], records=[row]))
                self.assertRegex(row["rights_url"], (
                    r"^https://(?:numabible\.com|(?:www\.)?ccel\.org|"
                    r"www\.gutenberg\.org|www\.spurgeon\.org|archive\.spurgeon\.org/treasury)/"))
                self.assertTrue(row["provenance"])
                if row["text"]:
                    self.assertIn(row["reference_kind"], ("explicit", "editorial"))
                    self.assertTrue(row["resource_id"])
                else:
                    self.assertEqual(row["scope"], "metadata only")
                    self.assertTrue(row["catalog_url"].startswith("https://numabible.com/authors/"))
                    self.assertFalse(row["references"])

    def test_psalm_46_reviewed_excerpts(self):
        for author, phrase in (("Calvin", "enemies of the people"), ("Spurgeon", "wait in patience")):
            for ref in ("Psalm 46:10", "Psalms 46:10", "Psa 46:9–11"):
                hits = numa.search(phrase, author, ref)
                self.assertEqual([hit["genre"] for hit in hits], ["commentary"])
                self.assertIn(phrase, hits[0]["text"])
            self.assertFalse(numa.search(phrase, author, "Psalm 46:11"))
            self.assertFalse(numa.search(phrase, author, "Psalm 46:10", excluded_authors=[author]))
        for url in ("https://archive.spurgeon.org.evil/treasury/ps046.php",
                    "https://archive.spurgeon.org/random/path"):
            self.assertFalse(numa.SOURCE.fullmatch(url))

    def test_reviewed_augustine_title(self):
        hits = numa.search("grace and free will", author="Augustine")
        self.assertTrue(hits)
        hit = hits[0]
        self.assertEqual(hit["title"], "A Treatise on Grace and Free Will")
        self.assertIn("Augustine", hit["author"])
        self.assertEqual(hit["match"], "title")
        self.assertTrue(hit["locator"])
        self.assertTrue(hit["url"].startswith("https://numabible.com/works/"))

    def test_author_variants_and_mixed_queries(self):
        records = [work("one", author="Charles Haddon Spurgeon", title="All of Grace"),
                   work("two", author="Augustine of Hippo", title="The Confessions")]
        for query in ("Charles Spurgeon’s All of Grace", "All of Grace by C.H. Spurgeon",
                      "Spurgeon all of grace"):
            with self.subTest(query=query):
                hit, = numa.search(query, records=records)
                self.assertEqual((hit["id"], hit["match"]), ("one", "title"))
                self.assertFalse(numa.search(query, author="Augustine", records=records))
                self.assertFalse(numa.search(query, excluded_authors="Charles Spurgeon",
                                             records=records))
        self.assertEqual(numa.search("St. Augustine's Confessions", records=records),
                         numa.search("Confessions", author="Saint Augustine", records=records))
        self.assertTrue(numa.search(author="St. Augustine", records=records))
        self.assertFalse(numa.search("Spurgeon confessions", records=records))

    def test_abbreviations_preserve_verse_boundaries(self):
        records = [work("one", text="See Eph 2:10", references=["Ephesians 2:8-9"]),
                   work("two", text="See John", references=["1 John 3:8"])]
        for ref in ("Eph. 2:9", "Eph2:8–10", "EPH 2:8"):
            self.assertEqual(numa.search(reference=ref, records=records)[0]["id"], "one")
        self.assertEqual(numa.search("1 Jn. 3:8", records=records)[0]["id"], "two")
        for ref in ("Jn 3:8", "2Jn 3:8", "Eph 2:10", "Eph 2:8–3:1", "Eph 2:9–8"):
            self.assertFalse(numa.search(reference=ref, records=records))
            self.assertFalse(numa.search(ref, records=records))

    def test_only_reviewed_source_hosts_and_paths(self):
        for host in ("www.gutenberg.org", "www.spurgeon.org", "ccel.org/ccel",
                     "www.ccel.org/ccel"):
            self.assertTrue(numa.search("grace", records=[work("x", url=f"https://{host}/x")]))
        for host in ("ccel.org/other", "ccel.org.fake/ccel", "www.gutenberg.org@fake.org",
                     "www.spurgeon.org.example.com"):
            self.assertFalse(numa.search("grace", records=[work("x", url=f"https://{host}/x")]))

    def test_rank_before_limiting_and_distinguish_evidence(self):
        records = [
            work("extract", title="Notes", text="We read of grace and free will."),
            work("long", title="On Grace and Free Will", license="cc0"),
            work("exact", title="Grace and Free Will"),
        ]
        hits = numa.search("GRACE and free will", records=records)
        self.assertEqual([(h["id"], h["match"], h["text"]) for h in hits], [
            ("exact", "title", ""), ("long", "title", ""),
            ("extract", "text", records[0]["text"])])
        self.assertEqual(numa.search("grace and free will", limit=1, records=records),
                         hits[:1])

    def test_specific_author_and_limits(self):
        records = [work(f"work-{i}") for i in range(5)]
        hits = numa.search(author="rene", limit=100, records=records)
        self.assertEqual(len(hits), 3)
        self.assertTrue(all(h["match"] == "author" for h in hits))
        self.assertEqual(hits, numa.search(author="RENÉ", records=records))
        self.assertEqual(numa.search("grace", author="Mart", records=records), [])
        self.assertEqual(numa.search("grace", limit=0, records=records), [])

    def test_no_partial_or_inferred_matches(self):
        records = [work("notes", title="Grace", text="A grateful reader cites Luke 4:3.")]
        for filters in ({}, {"query": "  "}, {"query": "grate"},
                        {"query": "grace and free will"}, {"reference": "Luke 4:3"}):
            with self.subTest(filters=filters):
                self.assertEqual(numa.search(records=records, **filters), [])

    def test_exclusions_precede_ranking_and_limit(self):
        records = [work("best"), work("allowed", author="René Martinez", title="On Grace")]
        hits = numa.search("grace", limit=1, records=records, excluded_authors=["rene martin"])
        self.assertEqual([hit["id"] for hit in hits], ["allowed"])

    def test_references_require_an_excerpt(self):
        records = [work("empty", references=["Luke 4:3"])]
        self.assertEqual(numa.search(reference="Luke 4:3", records=records), [])
        self.assertEqual(numa.search("grace", records=records), [])

    def test_reference_overlap_preserves_the_original_range(self):
        records = [work("range", text="See Luke 4:1-13.", references=["Luke 4:1-13"])]
        for ref in ("Luke 4:1", "Luke 4:3", "Luke 4:13", "Luke 4:13-15"):
            with self.subTest(ref=ref):
                hit, = numa.search(reference=ref, records=records)
                self.assertEqual(hit["match"], "reference")
                self.assertEqual(hit["references"], ["Luke 4:1-13"])
        for ref in ("Luke 4:14", "Luke 4:7-3", "Luke 5:3", "Matthew 4:3"):
            with self.subTest(ref=ref):
                self.assertEqual(numa.search("grace", reference=ref, records=records), [])

    def test_single_verse_and_author_must_belong_to_the_same_work(self):
        records = [work("one", text="See 1 John 4:3.", references=["1 John 4:3"]),
                   work("two", author="Jane Smith", text="See John 4:30.", references=["John 4:30"])]
        hit, = numa.search(author="Martin", reference="1 John 4:2-4", records=records)
        self.assertEqual(hit["id"], "one")
        self.assertEqual(numa.search(reference="John 4:3", records=records), [])
        self.assertEqual(numa.search(author="Smith", reference="1 John 4:3",
                                     records=records), [])

    def test_rights_and_source_are_required(self):
        for field, value in (("license", "cc-by"), ("ai_allowed", False),
                             ("ai_allowed", "true"), ("ai_allowed", 1),
                             ("url", "https://numabible.com.example.org/works/bad/")):
            for missing in (False, True):
                with self.subTest(field=field, value=value, missing=missing):
                    bad = work("bad")
                    if missing:
                        del bad[field]
                    else:
                        bad[field] = value
                    hits = numa.search("grace", records=[bad, work("good")])
                    self.assertEqual([h["id"] for h in hits], ["good"])


if __name__ == "__main__":
    unittest.main()
