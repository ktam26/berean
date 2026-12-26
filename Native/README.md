# Berean for Mac

The **reader** is a standalone SwiftUI study desk for macOS 14 or later. It uses the database code and Parchment theme from [Emmaus](https://github.com/helioryn/emmaus/tree/d896711fb071372fb7e11ed584e83a4127e093f0) by Helioryn. The **emmaus** option applies the same search panel to a disposable copy of the full upstream app. The reader has its own interface. It does not include the upstream translations, devotional material or notebook.

## Install and study

Extract the ZIP and move Berean.app into Applications. The architecture in the filename must match the Mac. The arm64 build requires Apple silicon. Each build uses an ad hoc signature for integrity. It lacks Developer ID signing and notarization, so macOS may prevent opening a downloaded copy. Verify the origin and checksum before using any build.

The reader opens Philippians 2:6 with ἁρπαγμὸν selected. Choose another word in the text or use **⌘[** and **⌘]**. Inspect the lemma, original tag, automatic Greek NT decoding, editorial hints and any exact Abbott-Smith headword matches. **Find occurrences** searches the same edition. **⌘F** opens the search panel with a verse filter. Select **All books** to broaden a search and press Return. Morphology matches a literal prefix. Search results and counts depend on installed coverage.

Use **Copy ID** to check an exact token with the local reader or the MCP verify_citation tool. Each side needs the same enabled source and revision. Source links require a connection. The text, citations, search and dictionary work offline. **Sources** controls enabled editions and opens the bundled credits. Settings in org.berean.localstudy.reader are independent of MCP profiles.

To compare Judges 6:14, choose Judges, chapter 6, verse 14. The Hebrew Bible, Rahlfs transcription and selected Swete phrases are labeled separately. The Swete word positions count from the start of each excerpt. The reading text consists of indexed words. Greek punctuation, variant apparatus and some source segmentation are absent. English hints are selective. See the included Research.md and LEXICON.md for attribution and coverage.

In the larger Emmaus edition, choose a verse and open **Original languages** with **⇧⌘L**. This edition includes the concordance and record copying. The standalone reader adds word selection, source settings, local ID checking and the lexicon panel. The Emmaus edition uses org.berean.localstudy and stores personal data under ~/Library/Application Support/Berean.

## Reproduce a build

Run on macOS with a current Swift toolchain, Python 3.11 or later and Git. From the repository root, use the following commands to import the Greek NT, Hebrew Bible, 59 Greek OT files, Abbott-Smith and the incomplete OSHB Brown–Driver–Briggs outline alongside the Swete excerpts.

```sh
python3 Research/lexicon.py --install
python3 Research/bdb_lexicon.py --install
bash Native/build.sh --reader --full morphgnt oshb lxx
```

For a smaller demonstration, omit the import step and run only `bash Native/build.sh --reader`. To build the larger Emmaus edition, omit `--reader`. This additionally downloads the SHA-256-checked Emmaus v1.1.3 bible.db. Both editions use the architecture of the build machine. GitHub Actions supports manual builds with seven-day artifact retention. It does not publish releases.

Set EMMAUS_CHECKOUT to a local Git checkout at the pinned revision for offline use. The reader also accepts EMMAUS_FILES pointing to an extracted upstream source directory with checksum-verified files. For the larger build, set EMMAUS_DB_SOURCE to a local matching bible.db. Set BEREAN_DB_SOURCE to an existing validated research database instead of passing importer arguments. EMMAUS_SDK may specify a compatible local SDK. The script works on a temporary copy of the index and adds an indexed table of MCP IDs. It runs query tests, signs the app, archives it in dist and verifies the extracted signature. The reader also runs its packaged executable with `--check-library`.

Emmaus © 2026 Helioryn. Upstream code remains under PolyForm Noncommercial 1.0.0. The original NOTICE, LICENSE and DATA-LICENSES.md are included. The Emmaus name and icon belong to Helioryn. Berean uses a separate monogram and identifiers.
