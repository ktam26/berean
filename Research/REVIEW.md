# Berean review candidate

This branch stages a noncommercial research update. It does not deploy Render, change an account or invite a pastor. The full Mac edition preserves the upstream reader, notebook, pronunciation, pack catalog, commentary, reading plans and other study desk tools. Use the full edition for those workflows. The compact reader and the ChatGPT panel have different scopes.

## How to reproduce the review

Use Python 3.12 and Node 22. From the repository root, choose fresh writable directories for BEREAN_HOME and BEREAN_TEST_CACHE. Run the following in an isolated environment with network access for the pinned downloads. The full build uses substantial temporary space. The hosted review workflow uses the same steps.

```sh
export BEREAN_HOME="$(mktemp -d)"
export BEREAN_TEST_CACHE="$(mktemp -d)"
bash Research/cloud.sh
cd Research
export EMMAUS_DB_SOURCE="$BEREAN_HOME/bible.db"
export BEREAN_TEST_DB="$BEREAN_HOME/library.db"
export BEREAN_TEST_SYNTAX="$BEREAN_HOME/syntax.db"
python3 -m unittest discover
python3 audit_release.py --complete
python3 review.py "$BEREAN_HOME" "$BEREAN_HOME/review.html"
npm install --ignore-scripts --prefix "$BEREAN_TEST_CACHE/js" jsdom@27.2.0
NODE_PATH="$BEREAN_TEST_CACHE/js/node_modules" node test_widget.cjs
```

The compact local setup may use install_emmaus.py with the home directory and no packs. Add --packs TR BYZ for the two other Greek editions. The standalone review page contains selected public study examples and checks against the build snapshot. It does not load private data or make live MCP calls. The production server requires separate OAuth configuration.

## Coverage and boundaries

| Area | Implemented | What to check when reading |
|---|---|---|
| Passage accuracy | Automatic panel pagination, retry, coverage warnings, Psalm numbering, alternate readings, citation checking | Chapter and verse mapping is a navigation aid. Hebrew and Greek lines can differ in length, headings and order. Other books retain their own numbering. |
| Emmaus | Read-only access to all 12 study collections, including 42 translation codes after pack installation | The imported interlinear has gaps, including Ezekiel, Joel and Nahum. A translation can exist without a corresponding word record. The KJV occurrence index counts verse and form combinations. |
| Grammatical research | Concordance by book, morphology, form, positional relationship and decoded grammar. MACULA phrase roles, clause paths, semantic frames and available Hebrew domain codes and Greek equivalents. Greek edition comparison. | Role labels can apply to groups. Greek equivalents are annotations. Editions are separate. There is no commercial apparatus, BDAG, HALOT or exhaustive Greek semantic-domain dictionary. |
| Context | Repetition, verbal forms, nearby verses, voted cross-references and shared lemmas | Citation checks validate records. A suggested echo, clause interpretation or theological synthesis remains a judgment. Ask ChatGPT for competing readings. |

An explicit raw lemma search retains prefix distinctions. Normal Hebrew number queries include prefix forms. Counts represent tokens, including separately indexed words of multiword lemmas. Context summaries bound returned examples and disclose totals. Selecting an excluded source must never cause data from it to be returned. Use a separate profile for each tester. Only the app's settings tool writes preferences.

## Acceptance walkthrough

1. Request Luke 4:1–13. Confirm 203 SBLGNT words across pages and 224 separately glossed TAGNT records. Inspect Luke 4:4 and 4:8 in individual editions. Do not transfer glosses by word number.
2. Ask for Psalm 23:1. Confirm that the Greek reference reads Psalm 22:1 and the Hebrew reference stays at 23:1. Repeat Psalm 116:9–11 across the split.
3. Open Judges 6:14. Inspect OSHB, Rahlfs, the separate Vaticanus B reading and the Swete excerpt. Compare the speaker and the subject indicated by MACULA. Open a word, its citation, and the raw link separately.
4. Search H853 and compare the result with a literal 853 search. The pinned OSHB has 10,978 normalized hits and 8,730 exact hits. Filter a Greek noun by case and a following verb in Philippians 2:6.
5. Request John 7:52–53 and verify the gap notice. Check Joel 1:1, where the MACULA glosses remain available independently. Verify a record, alter its citation, and disable its source. Only the original enabled record should pass.
6. Compare Luke 4:4 and Greek Deuteronomy 8:3. Ask for contextual differences and evidence beyond repeated words. Check cross-references in the cited editions before drawing conclusions.
7. On the actual ChatGPT phone host, test both themes, automatic page completion, reconnect after idle time, interrupted calls and switching studies. Check a second account for isolation. On another Mac, test Gatekeeper, a cold launch, offline reading, note persistence and on-demand translation installation.

Keep the pastor invitation on hold pending the last device checks and confirmation that the intended study tasks work in the pilot. Mac builds are ad hoc signed and unnotarized. The full research tools run in the MCP service. The Mac application retains the Emmaus desk with an enhanced local concordance. Its downloadable translation packs are optional.

## Attribution

Preserve [upstream notices](../DATA-LICENSES.md), LICENSE and NOTICE. Existing research sources are described in [DATA.md](DATA.md) and [LEXICON.md](LEXICON.md). Emmaus release files are downloaded from the official packs-v2 assets with pinned SHA-256 values. Preserve per-work terms. STEPBible.org, Tyndale House Cambridge, CC BY 4.0. Strong’s Hebrew and Greek dictionaries, Copyright 2009–2010 Open Scriptures, CC BY-SA.

MACULA Greek Linguistic Datasets, available at https://github.com/Clear-Bible/macula-greek/ and MACULA Hebrew Linguistic Datasets, available at https://github.com/Clear-Bible/macula-hebrew/ © 2022–2024 Biblica, Inc., [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Berean extracts clause paths and selected word attributes, including inherited group roles. The Greek MARBLE domain fields are omitted. English Cherith glosses by Andi Wu, © 2022–2023 Cherith Analytics, CC BY 4.0. Westminster Hebrew Syntax without Morphology © 1991–2018 Groves Center, CC BY 4.0. See the pinned upstream [Greek](https://github.com/Clear-Bible/macula-greek/blob/8423afe47b9e8f24b7772e808af45c7159a6fe7e/LICENSE.md) and [Hebrew](https://github.com/Clear-Bible/macula-hebrew/blob/47db250bd55d0d8577f2a94fba114ef16c35b23c/LICENSE.md) acknowledgments.
