# Original-language data

Run these commands from Research with Python 3.11 or later. The importer uses only the standard library. The first command builds the same offline index that the local server creates on first use.

```sh
python3 corpus.py "${BEREAN_HOME:-$HOME/.berean}/library.db"
python3 -m unittest -v test_corpus
```

| ID | Offline coverage | Words | Optional network import |
| --- | --- | ---: | --- |
| morphgnt | Luke 2 and Philippians 2 | 1,280 | 27 NT books · 137,554 words · 8,936,874 bytes |
| oshb | Judges 6 | 679 | 39 Hebrew Bible books · 305,507 words · 28,527,621 bytes |
| lxx | Judges 6 | 1,064 | 59 OpenScriptorium files · 623,440 words · 218,425,730 bytes |
| swete | Selected phrases from Judges 6:12–16 | 25 | None |

To expand the index, quit the local server, run the following command, then restart the server. Supply just one or two names after `--full` to install a subset. The LXX download contains extensive analysis and can be large.

```sh
python3 corpus.py "${BEREAN_HOME:-$HOME/.berean}/library.db" --full morphgnt oshb lxx
```

The sizes above are the raw source bytes before indexing. The local pilot database with all three imports, the Swete excerpts and both lexical indexes occupies about 317 MiB. Keep room for both copies during updates. Add `--cache /path/to/private/cache` to reuse verified raw inputs. Never commit the cache or database. To run the full integration test without contacting GitHub, set `BEREAN_TEST_CACHE` to that absolute path.

The installer checks byte sizes, SHA-256 digests, per-book totals, word positions and every Greek NT grammar code. It writes all requested packs to a staging copy, checks the reopened database and publishes by atomic rename. A failed update leaves the old database in place. Existing full packs survive an offline refresh. The `packs` table records the source revision, date, attribution, coverage, cumulative SHA-256 of the ordered file digest strings, input bytes and logical token payload bytes. Shared database pages and indexes add storage overhead. The full Greek NT has 7,927 indexed verses, 5,461 exact lemma strings and 602 distinct tags. The `morphology` table contains automatic expansions of those tags.

### Revisions verified for the local pilot

- [MorphGNT aaed91e](https://github.com/morphgnt/sblgnt/tree/aaed91e57c8e4a8dc9a2383e129ca5e75fe6393d)
- [Open Scriptures db6c5c9](https://github.com/openscriptures/morphhb/tree/db6c5c9b46b8f39346f10915ddb1a70dcd429901)
- [OpenScriptorium c91f6b1](https://github.com/OpenScriptorium/lxx-morph/tree/c91f6b1e8fb3ba37df701e6ae31f675ace71a2b2)
- [G. Abbott-Smith, A Manual Greek Lexicon of the New Testament (1922)](https://github.com/translatable-exegetical-tools/Abbott-Smith/tree/8c00cb244761aa23659421a8cbbbf7a3b27b7d59). Public-domain text and TEI transcription by Translatable Exegetical Tools contributors. Install using `python3 lexicon.py --install` before building to include the full lexical index. Otherwise Berean uses the bundled lexical sample.
- [Open Scriptures BDB outline](https://github.com/openscriptures/HebrewLexicon/tree/21c9add13bc727d3a951361778e97e3ff7afd1ce). Open Scriptures Hebrew Bible Project. Text public domain, annotations [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The incomplete outline is reformatted and indexed by augmented identifier. Run `python3 bdb_lexicon.py --install` before the corpus build for the full available outline.
- Local Swete excerpt revision `judges-6-excerpts-v1`. File hashes and verified counts are recorded under `data/*.lock.json`.

A full pack covers the files in its manifest. It makes no claim about absent verses, the completeness of individual witnesses or agreement across editions. For example, the Joshua file is a partial witness alongside Joshua (Vaticanus B). Judges, Tobit, Daniel, Susanna and Bel and the Dragon also have separate witness labels. Never align by token number alone. Review the status of the underlying Greek OT transcription in the intended distribution jurisdiction before public redistribution.

## Editions, changes and attribution

- [The Greek New Testament: SBL Edition](https://sblgnt.com/), edited by Michael W. Holmes, © 2010 [Society of Biblical Literature](https://www.sbl-site.org/) and [Logos Bible Software](https://www.logos.com/), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). See the [publisher's license](https://github.com/Faithlife/SBLGNT#license). Parsing and lemmatization by J. K. Tauber, ed. (2017), [MorphGNT: SBLGNT Edition](https://github.com/morphgnt/sblgnt), v6.12, [DOI](https://doi.org/10.5281/zenodo.376200). The morphology excerpts and adapted parsing data retain [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/). The index uses column 5 without punctuation, column 7 for the lemma, and both part of speech and parsing code. The sample files retain the seven original columns.
- [Open Scriptures Hebrew Bible Project](https://github.com/openscriptures/morphhb). Westminster Leningrad Codex text in the public domain. Lemmas and morphology under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The bundled chapter is extracted from [Judg.xml](https://github.com/openscriptures/morphhb/blob/master/wlc/Judg.xml). We retain cantillation and augmented Strong’s identifiers, remove segmentation slashes from the displayed word and index the written reading. Qere alternatives in nested notes are excluded from the word count.
- [LXX morphology data by Seth Kushniryk](https://github.com/OpenScriptorium/lxx-morph), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), based on Eliran Wong’s digital transcription of Rahlfs (1935). The Judges sample keeps the reference, surface, lemma, part of speech, parsing and confidence. Automated analyses may be uncertain. Lettered verse subdivisions share an integer verse in the index. Follow the source reference for the original division. Hebrew and Greek versification can differ.
- H. B. Swete, [Septuagint, Judges 6](https://biblehub.com/sepd/judges/6.htm). Public-domain Greek phrases and local study annotations from the existing Judges 6 study. Positions start at 1 within each **excerpt**. Swete and Rahlfs have separate records. At 6:14 compare ἐπέστρεψεν in the Swete excerpt with ἐπέβλεψεν in the Rahlfs transcription.

Short English hints are editorial and selective. Blank glosses indicate no hint was supplied. The database contains no licensed commercial lexicon entries. Positions begin at 1 within each source and verse. Matching position numbers across editions do not establish word alignment.
