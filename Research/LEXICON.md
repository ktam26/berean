# Lexical evidence

The local research database includes independently cited Greek and Hebrew lookup records.
Each link points to a fixed source revision. For large files, GitHub may require downloading
the XML and going to the indicated line. The printed page is the starting page of the
sense or entry. The complete text of each returned record remains available offline.

## Greek

G. Abbott-Smith, *A Manual Greek Lexicon of the New Testament*, first edition,
New York, Scribner’s, 1922. [Translatable Exegetical Tools](https://github.com/translatable-exegetical-tools/Abbott-Smith/tree/8c00cb244761aa23659421a8cbbbf7a3b27b7d59)
identifies both the text and TEI transcription as public domain. Contributors include
Daniel C. Owens, Dardo Sordi, Chuck Bearden, Jonathan Robie, Patrick Durusau,
Stephen Hughes, David Statezni, Bram vandenHeuvel, Drew Curley, Chapel Presson and Todd L. Price.

The starter includes 77 entries with 114 records from selected pilot vocabulary.
The full import includes all 5,896 dictionary body entries in 7,856 records.
Each nonempty top-level sense is one record, including nested labels. Entries without
senses retain their cross-reference or entry text. Whitespace and markup are simplified.
The inflection appendix and occurrence counts are excluded. Lookup uses exact NFC headwords,
retaining accents and case. Homonym numbers remain in the entry ID. The full import matches
4,888 of 5,461 MorphGNT lemma spellings, including cross-references.

For ἁρπαγμός, see [p. 60, senses 1 and 2](https://github.com/translatable-exegetical-tools/Abbott-Smith/blob/8c00cb244761aa23659421a8cbbbf7a3b27b7d59/abbott-smith.tei.xml#L8724-L8725).
Both readings refer to Philippians 2:6. This 1922 discussion does not settle the translation.

## Hebrew and Aramaic

Brown, Driver and Briggs, [Open Scriptures Hebrew Lexicon](https://github.com/openscriptures/HebrewLexicon/tree/21c9add13bc727d3a951361778e97e3ff7afd1ce).
Credit the **Open Scriptures Hebrew Bible Project**. The dictionary text is public domain.
The digital files and derived records use [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
Berean joins AugIndex.xml to LexicalIndex.xml to BrownDriverBriggs.xml, flattens the markup
and retains sense labels. This edition is an incomplete outline. It includes historical
interpretations and usage counts from the source. Its counts are independent of Berean’s corpus.

The starter includes 13 OSHB identifiers. The full mapped index has 9,299 identifiers
for 8,834 distinct entries. One record contains the entire outline for an identifier.
For compound lemmas the final OSHB segment is searched, retaining augmented letters.
Unmapped identifiers and unmatched Greek lemmas return no evidence.

## Installation

From the Research directory, run the following commands before building the corpus database.

```sh
python3 lexicon.py --install
python3 bdb_lexicon.py --install
python3 lexicon.py ἁρπαγμός
python3 bdb_lexicon.py 3068
```

The pinned Greek XML is 5,698,817 bytes and the three OSHB XML files total 4,907,820 bytes.
The local build used 6,516,736 and 6,651,904 bytes respectively for the separate SQLite indexes.
Retrieved 2026-12-26. The importers pin all revision IDs, byte sizes and SHA-256 checksums.
Use `--xml FILE` for a local Greek import or `--folder DIR` for a local OSHB import alongside
`--install`. Each installer validates the staged database before replacement. Running either
command without arguments shows installed coverage. The corpus builder copies installed
records into its own lexicon table. Rebuild the corpus after changing packs.
