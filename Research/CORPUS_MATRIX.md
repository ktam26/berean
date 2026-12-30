# Berean coverage matrix

## What the counts establish

Audit date 2026-12-30. [Upstream Emmaus](https://github.com/helioryn/emmaus) library build 2026-12-24. [Clean installation census](https://github.com/ktam26/berean/actions/runs/52844343094) using [pinned hashes](emmaus-pins.json). The repository carries install code, sample data, language indexes and pins. Full Emmaus databases are installed at build time. “Live” refers to authenticated ChatGPT calls, using a profile with the relevant collection enabled. Row counts come from the clean build of those same assets. A supplied verse may contain combined text or differ in numbering. A positive search probe does not establish exhaustive recall.

| Collection | Upstream Emmaus | Berean repository and build | Live ChatGPT access or limitation |
|---|---|---|---|
| Scripture | 4 core + 38 packs | All 42 pinned, 1,226,542 verse rows, none blank | Passage and search tested separately for every ID below |
| Greek NT | GRK, BYZ, TR, interlinear | Adds MorphGNT SBLGNT, 137,554 tokens, 7,927 verses | Native words, lemma, morphology, concordance and clause readings |
| Hebrew Bible | HEB, interlinear | Adds OSHB WLC, 305,507 tokens, 23,213 verses | Indexed Hebrew evidence, morphology and BDB. Retain edition numbering |
| Septuagint | No separate LXX translation ID | Rahlfs morphology 623,440 tokens over 30,337 verses, plus 25 words of Swete in Judges 6:12–16 | Separate readings including Judges Vaticanus B. Swete is five short samples |
| Interlinear | STEPBible | 406,235 tokens across 27,810 verse coordinates, 63 books | No Ezekiel, Joel or Nahum. MACULA glosses must retain separate credit |
| Syntax | No equivalent Bible translation | MACULA, 956 source files, 31,152 indexed verse records | Indexed clauses and participants. Word positions are edition-specific |
| Lexicons | 14,197 Open Scriptures and 10,007 STEPBible Strong’s rows | Abbott-Smith 5,896 entries and 7,856 senses. BDB 8,834 outlines, 9,299 senses, 9,175 detail articles, 8,618 mapped IDs | Headword, Strong’s and candidate lookup. Mappings are not automatic sense decisions |
| Dictionaries | Easton, Hitchcock, Smith | 3,964 / 2,623 / 4,488 entries respectively | Emmaus dictionary lookup |
| Guides and themes | v3 guides, topics and plans | 90 book guides, 6,100 chapter guides, 5,319 topics, 2,565 morphology codes, 354,713 occurrence rows | Reading plans calculated at runtime. No stored plan-day rows |
| Cross-references | v3 importer has a destination index issue | Uses pinned v2 reference rows, 344,799 edges from 29,364 distinct origins | Inspect both texts. Votes are not quotation evidence. Some ranges lack end chapters |
| Variants | Edition comparisons | Greek text comparison and selected witnesses | No comprehensive manuscript apparatus, manuscript images, date-based stemma or critical edition notes |
| Commentaries | 7 IDs, 84,805 installed records | Exact ranges measured below | All seven in emmaus_study. Modern Tyndale stays separate from historical searches |
| Historical titles and sermons | No full Spurgeon or Calvin pack among the seven | Reviewed selection 68 records after PR #1, 22 excerpts and 46 metadata-only. Numa supplies 46 catalog records and five early Christian extracts | Historical search, with literal checks scoped to the supplied record. No live Numa query, no claim of exhaustive sermon coverage |
| External sources | Outside installed translation packs | Crossway ESV preview and links to external publishers | ESV opened by the reader only. No model retrieval, copying or indexing. Christian Open Library stays disabled without a written group license |

### Translation inventory

Each live passage probe retrieved three cited rows at John 1:1–3, except HEB at Genesis 1:1–3. Each search separately returned at least one row from a query derived from verse 1. Upstream supplies the edition in the indicated asset, Berean installs it through the same pinned manifest. The OT and NT columns count rows, not unique underlying readings. Only 37 editions have rows in all 66 books. The VUL pack is missing 1 Corinthians, 2 Corinthians, 1 Thessalonians, 2 Thessalonians, 1 Timothy, 2 Timothy, 1 Peter, 2 Peter, 1 John, 2 John, 3 John. A separate live 1 Corinthians 1:1 probe reproduced this. Preserve the source’s attribution and restrictions, including TUR’s no-derivatives terms.

| ID | Edition | Upstream asset | Books | OT | NT | Total | License as registered | Live read / search |
|---|---|---|---:|---:|---:|---:|---|---|
| KJV | King James Version | v3 core | 66 | 23145 | 7957 | 31102 | Public Domain | yes / yes |
| BSB | Berean Standard Bible | v3 core | 66 | 23145 | 7941 | 31086 | Public Domain / CC0 | yes / yes |
| WEB | World English Bible | v2 pack | 66 | 23145 | 7953 | 31098 | Public Domain | yes / yes |
| ASV | American Standard Version | v2 pack | 66 | 23145 | 7941 | 31086 | Public Domain | yes / yes |
| YLT | Young's Literal Translation | v2 pack | 66 | 23145 | 7957 | 31102 | Public Domain | yes / yes |
| HEB | Hebrew Bible — Westminster Leningrad Codex | v3 core | 39 | 23213 | 0 | 23213 | Public Domain / CC BY | yes / yes |
| GRK | Greek New Testament | v3 core | 27 | 0 | 7948 | 7948 | CC BY 4.0 | yes / yes |
| TR | Textus Receptus | v2 pack | 27 | 0 | 7957 | 7957 | Public Domain | yes / yes |
| BYZ | Byzantine Textform | v2 pack | 27 | 0 | 7949 | 7949 | Public Domain | yes / yes |
| VUL | Latin Vulgate — Clementine | v2 pack | 55 | 23483 | 6629 | 30112 | Public Domain | yes / yes |
| ARB | Arabic Van Dyck Bible | v2 pack | 66 | 23145 | 7959 | 31104 | Public Domain | yes / yes |
| BBE | Bible in Basic English | v2 pack | 66 | 23145 | 7957 | 31102 | Public domain | yes / yes |
| DBY | Darby Translation | v2 pack | 66 | 23145 | 7954 | 31099 | Public domain | yes / yes |
| DRA | Douay-Rheims 1899 | v2 pack | 66 | 23487 | 7951 | 31438 | Public domain | yes / yes |
| GNV | Geneva Bible 1599 | v2 pack | 66 | 23137 | 7953 | 31090 | Public domain | yes / yes |
| MSB | Majority Standard Bible | v2 pack | 66 | 23145 | 7953 | 31098 | Public domain | yes / yes |
| RV | Revised Version 1885 | v2 pack | 66 | 23145 | 7941 | 31086 | Public domain | yes / yes |
| WBT | Webster Bible | v2 pack | 66 | 23145 | 7957 | 31102 | Public domain | yes / yes |
| WMB | World Messianic Bible | v2 pack | 66 | 23145 | 7953 | 31098 | Public domain | yes / yes |
| CUVS | Chinese Union Version (Simplified) | v2 pack | 66 | 23081 | 7940 | 31021 | Public domain | yes / yes |
| CUVT | Chinese Union Version (Traditional) | v2 pack | 66 | 23081 | 7940 | 31021 | Public domain | yes / yes |
| RVR | Reina Valera 1909 | v2 pack | 66 | 23129 | 7955 | 31084 | Public domain | yes / yes |
| LSG | Louis Segond 1910 | v2 pack | 66 | 23211 | 7959 | 31170 | Public domain | yes / yes |
| LUT | Luther Bible 1912 | v2 pack | 66 | 23145 | 7957 | 31102 | Public domain | yes / yes |
| VFL | World Portuguese Bible | v2 pack | 66 | 23145 | 7953 | 31098 | Public domain | yes / yes |
| RIV | Riveduta 1927 | v2 pack | 66 | 23145 | 7957 | 31102 | Public domain | yes / yes |
| SYN | Russian Synodal Bible | v2 pack | 66 | 23214 | 7955 | 31169 | Public domain | yes / yes |
| HSV | Dutch Bible 1917 | v2 pack | 66 | 23145 | 7957 | 31102 | Public domain | yes / yes |
| KOR | Korean Bible 1910 | v2 pack | 66 | 23071 | 7920 | 30991 | Public domain | yes / yes |
| JPB | Japanese Freedom Bible | v2 pack | 66 | 23145 | 7953 | 31098 | Public domain | yes / yes |
| VIE | Vietnamese Bible 1923 | v2 pack | 66 | 23145 | 7957 | 31102 | Public domain | yes / yes |
| THA | Thai Freedom Bible | v2 pack | 66 | 23145 | 7953 | 31098 | Public domain | yes / yes |
| UKR | Ukrainian Bible (Kulish) | v2 pack | 66 | 23127 | 7955 | 31082 | Public domain | yes / yes |
| RON | Romanian Bible 1924 | v2 pack | 66 | 23145 | 7900 | 31045 | Public domain | yes / yes |
| CEP | Czech Kralická Bible 1613 | v2 pack | 66 | 23214 | 7958 | 31172 | Public domain | yes / yes |
| SRP | Serbian Bible 1868 | v2 pack | 66 | 23153 | 7958 | 31111 | Public domain | yes / yes |
| MYA | Burmese Common Language Bible | v2 pack | 66 | 21936 | 7832 | 29768 | Public domain | yes / yes |
| EPO | Esperanto Bible | v2 pack | 66 | 23028 | 7957 | 30985 | Public domain | yes / yes |
| HAW | Hawaiian Bible 1868 | v2 pack | 66 | 23145 | 7957 | 31102 | Public domain | yes / yes |
| HAT | Haitian Creole Bible 1985 | v2 pack | 66 | 23145 | 7957 | 31102 | Public domain | yes / yes |
| PES | Old Persian Version Bible | v2 pack | 66 | 23137 | 7951 | 31088 | Public domain | yes / yes |
| TUR | Yorumsuz Türkçe Çeviri (YTC) | v2 pack | 66 | 23139 | 7920 | 31059 | CC BY-ND 4.0 | yes / yes |

### Emmaus commentary census

Coverage counts distinct BSB verse coordinates inside any nonblank entry’s recorded range. No claim is made about the original printed edition. A broad entry can overlap a verse without discussing that verse individually.

| ID | Entries | Books | Chapters | Overlap out of 31,086 | Missing or limited |
|---|---:|---:|---:|---:|---|
| geneva | 14695 | 63 | 1161 | 30069 | Judges, Jonah, Philemon |
| jamieson-fausset-brown | 17056 | 65 | 1086 | 26675 | Song of Solomon |
| john-gill | 29707 | 66 | 1188 | 31029 | No missing books |
| lightfoot | 849 | 4 | 87 | 3604 | Gospels only |
| matthew-henry | 4124 | 65 | 1158 | 30054 | Song of Solomon |
| scofield | 3207 | 65 | 942 | 20760 | 3 John |
| tyndale | 15167 | 65 | 1187 | 30274 | Judges |

### Greek comparisons

Normalized word sequences differed at 2,578 of 7,922 shared GRK coordinates, 6,047 of 7,925 BYZ and 6,141 of 7,925 TR against SBLGNT. Tokenization, editions and numbering all contribute. These are diagnostic counts, never a count of manuscript variants. In Judges 6:14 distinguish the Hebrew divine name, the Greek angel reading, and the separate Vaticanus wording. Swete supplies only a short comparison fragment.

## Historical editions and operations

The separate historical database adds [HelloAO](https://bible.helloao.org/api/available_commentaries.json) public-domain commentary entries. Calvin has 7,332 entries across 48 books and 817 exported chapters. Keil and Delitzsch lists 39 books and 909 chapters, with 6,515 nonblank entries in 38 books. Song of Solomon lacks usable text. Keep the export’s verse anchors unless the entry itself starts with an explicit matching range. A note at the start of a paragraph may discuss later verses. After a miss, try the enclosing range and report its actual locator. Never project a note through to the next anchor. [The Treasury of David](https://www.crosswire.org/sword/modules/ModInfo.jsp?modName=TDavid) has 150 whole-psalm entries and includes writers collected by Spurgeon. Verify the byline before attribution. These electronic editions do not certify print completeness. Volume and page numbers are recorded when available, otherwise use the entry locator and URL.

The [Sermon Archive](https://thesermonarchive.org/data/) is a potential source of individual witnesses. A stable, licensed, complete transcription has yet to be established for bulk import. Catalog results remain leads. For sermon evaluation supply an uploaded transcript, an accessible transcript from a church or video archive, or an authorized transcription. Cite speaker and timestamp or line range, state the claim, inspect its passage in context, then label any historical comparison and interpretive judgment separately. Ask for missing text. There is no automated media downloader.

### Release checklist

1. Build in a fresh disposable BEREAN_HOME using the review workflow. Run bash Research/cloud.sh from the root. Use the workflow’s database variables for unittest discovery and audit_release.py --complete from Research. Run the widget, explorer and layout tests including print and narrow screens. Retain the last good release on a failed audit.
2. Compare COVERAGE_JSON and HISTORY_JSON to this matrix. Inspect rights, origin and edition again on any change. Confirm the first and last entries and independent samples against the publisher. An entry count cannot detect altered wording. Each historical work is replaced transactionally. Preserve the old database for rollback and keep authentication and profile storage separate.
3. Check the live inventory, translation preference, a missing verse, a disabled commentator, an exact quotation and a deliberate mismatch. Refresh ChatGPT tools and use a fresh conversation. Confirm that each verse opens its own evidence and publisher previews stay reader-initiated. Check a second reader for isolation.
4. History citations re-read the record with current permissions and compare the record digest and excerpt boundaries. A changed or withdrawn entry must be researched again. This verifies a substring of a stored digital witness. It cannot certify a printed original, the speaker inside a quotation, a paraphrase, or free text generated outside the component.
5. Keep the English request and native evidence coordinates together. For ambiguous splits or chapter boundaries, inspect each side in its own numbering. Check cross-references in their target edition. No universal map is assumed for LXX outside Psalms or every translation pack.

### Why sentence context matters

In [Calvin, Commentary on Psalms, vol. 2, printed p. 175](https://ccel.org/ccel/c/calvin/calcom09/cache/calcom09.pdf#page=184), the first sentence on verse 10 uses “enemies of the people of God”. Later the same paragraph uses “enemies of the Church”. An exact hit for the latter cannot justify substituting it in the opening sentence. Check the entire quoted clause and its location. The shorter curated excerpt only witnesses the opening.
