# Numa pilot archive

For the current implementation see [coverage and operations](CORPUS_MATRIX.md) and the [research release](CORPUS_PLAN.md). The following describes the earlier pilot.

# Historical search in Berean

## Pilot spec

A reader can ask “What did Augustine write about grace and free will?” or “Did Irenaeus cite Luke 4:3?” in the existing chat. Return at most three useful matches, with author, work, location, source link and a short original extract where available. A title match is a lead. A verified extract supports only its own wording. Keep ordinary studies, ESV, Emmaus preferences and sharing unchanged. Never search automatically or send private questions to a third party.

Start with a small, reviewed local selection from Numa. Use one read-only search tool and one versioned JSON file. Rank complete titles, title phrases and literal text deterministically. Match explicit Scripture references independently of topic similarity. Allow a specific author. Preserve actual verse ranges, distinguish incidental references from sermon subjects, and require direct evidence for a preaching date. Prefer no result over guessing. Only admit reviewed public-domain or CC0 material permitted for AI use, with provenance. Show coverage limits. Do not label metadata as verified quotation text.

## Critique

A curated selection can give a misleading impression of breadth. A good title hit cannot establish a writer's view. A verse citation index can miss alternate numbering and imply a work was about the verse. Editorial selection can skew the answer. Semantic retrieval could find paraphrases but cannot establish exact wording. A matching score is never a citation.

## Strongest alternative and decision

Numa's hosted search plus its author catalog is the shortest route to broad coverage and fresh corrections. Prefer it if coverage proves more important than private, reproducible research. Its documented search example returned zero results for an available Augustine title. That single case supports an exact lookup fallback, not a claim of overall superiority. Local search of a bounded selection lets us test the actual user experience before adding a hosted dependency. No embeddings, second database, new settings screen, mass download or automatic commentary. Expand only after collecting real misses from the pilot.

## How ChatGPT helps

Extract a named author and passage separately. On a remembered phrase, ChatGPT may supply up to two equivalent keyword variants. Stop at the first successful search and display the wording that matched. Keep the author and verse fixed. For example, “limitless affection” can lead to Spurgeon’s *Immeasurable Love* on John 3:16. Only words in the source excerpt can be quoted. An unsuccessful lookup leaves the question open.

When asked for installed commentary on a verse, pass commentary=true with a verse and optional author. Show up to three permitted public-domain entries with full ranges and the opening excerpt. Use emmaus_study for the full text. Keep these entries out of sermon searches. No additional account, remote query or index is required.

## Acceptance

Find Augustine's A Treatise on Grace and Free Will by author and phrase. Honor exclusions. Distinguish title-only hits from extracts. Check a positive and negative verse lookup, source links, false attributions, bounded results and no traffic during normal study. Run the server protocol and regression tests. The pilot is successful if readers can open and check a source and can see when the selection cannot answer.

## What ships in this pilot

The local search tool is `search_history` in Research/server.py. It reads a Git-versioned selection in Research/data/numa.json. The 66 records span 12 authors. Of those, 46 contain title information only, including 42 Augustine titles. Five short passages come from Ante-Nicene Fathers I. Fifteen more come from Spurgeon, Calvin, Henry, Maclaren, Edwards and Wesley. This selection tests lookup behavior and is heavily weighted toward Augustine. It cannot represent the range or relative popularity of Christian traditions.

| Ask in chat | Expected evidence |
| --- | --- |
| Which work did Augustine write about grace and free will? | [A Treatise on Grace and Free Will](https://numabible.com/works/npnf105/), catalog only. No conclusion about Augustine’s argument. |
| Where does Irenaeus quote Luke 4:6? | [Against Heresies V.21.2](https://numabible.com/works/irenaeus-against-heresies-book-v/22/), covering Luke 4:6–7. The tempter is speaking. |
| Did Ignatius cite John 3:8? | [Philadelphians 7](https://numabible.com/works/ignatius-to-the-philadelphians/7/). An editor links the wording to John. The passage does not name John. |
| Did Irenaeus cite Luke 4:3? | No match in this selection. Do not substitute a nearby verse. |

For additional records, verify the [Numa source and use flags](https://numabible.com/developers/) before adding any text. The [author index](https://numabible.com/authors/augustine-of-hippo/) and CC0 catalog metadata do not grant permission to copy an underlying edition. Keep one stable id per record, retain the rights URL, describe the source and record the precise locator. Mark the reference as explicit or editorial. Require an exact check against the linked page before including an excerpt. A date printed on an edition is not a preaching date.

Run from Research with `python3 -B -m unittest discover`. Before release, run the complete installation workflow and check the new tool in a fresh ChatGPT session after refreshing Berean. The pilot does not require a Christian Open Library key.
