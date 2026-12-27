# Berean

[Review candidate capabilities, reproducible tests and remaining device checks](Research/REVIEW.md)

A noncommercial study companion for ChatGPT and macOS. This is an independent fork of [Helioryn’s Emmaus](https://github.com/helioryn/emmaus). The upstream application and license remain in place. See the [original guide](https://github.com/helioryn/emmaus/blob/d896711fb071372fb7e11ed584e83a4127e093f0/README.md). Berean additions live in Native and Research. Source editions retain their own terms.

## Start with a question

Try “In Philippians 2:6, parse ἁρπαγμόν, show the Abbott-Smith entry and explain which translation choices the grammar leaves open.” Another starting point is “Compare Judges 6:14 in Hebrew and the two Greek readings. Cite each verb and separate your interpretation.”

Select a word to inspect its evidence. A citation includes the edition ID, location and a fingerprint of the returned record. A successful check confirms the data on this installation. It cannot establish a theological conclusion. Missing entries, variant book names and incomplete editions matter. The model supplies interpretation. There is no bundled AI or commercial BibleWorks library.

See the [book-by-book coverage and validation report](Research/COVERAGE.md).

## Mac

Follow the [Mac guide](Native/README.md) for the offline reader and the experimental full Emmaus build. The reader runs on macOS 14 or newer. Ad hoc builds are unnotarized.

## Local MCP

Use Python 3.11+ in a virtual environment. Install with `python3 -m pip install -r Research/requirements.txt`. Set a stdio client to run that Python executable with the absolute path to Research/server.py as its argument. Initial use builds a small sample in ~/.berean. For all editions follow [data instructions](Research/DATA.md) and [lexicon instructions](Research/LEXICON.md). Run tests from Research with `python3 -m unittest discover` in local mode.

## Hosted pilot

Deploy render.yaml as a free Render Blueprint and set BEREAN_DATABASE_URL to a dedicated Postgres connection in Render before starting. It builds a fresh read-only corpus and generates a private BEREAN_ACCESS value for sign-in. Keep the separate BEREAN_REGISTRATION secret server-side to preserve client registration across restarts. Check /healthz for installed packs. In ChatGPT open Plugins, then Add and Add custom MCP server. Name it Berean and enter the service HTTPS URL ending in /mcp. Choose OAuth, dynamic client registration and the study scope. Enter the key only on your own Render service’s consent screen. Never paste a key into chat. First ask Berean to list sources. Select a study focus, save settings and ask a passage question. Text clients can use list_sources and configure_sources directly. study_passage, search_lemma, search_forms, lookup_lexicon and verify_citation return structured evidence.

One key represents one reader. For additional readers configure separate random ASCII keys of at least 32 characters each, comma separated in BEREAN_ACCESS. Do not share keys between readers. The pilot accepts ChatGPT callbacks only and runs a single process. Free hosting may sleep. The service saves encrypted OAuth records and source preferences in Postgres. Keep the same reader keys and registration secret across deployments. See [reader setup](Research/ONBOARDING.md). It does not store study conversations. Hosting and client logs are outside the study database. Keep this pilot invite-only.

## Maintenance

Keep the upstream Git remote pointing at helioryn/emmaus. Review merges on a branch, update Native’s pinned revision deliberately and test both builds and evidence IDs before release. Check the [source credits and distribution limits](Research/DATA.md) before redistributing any database. HALOT, BDAG, proprietary translations and private notes are excluded.
