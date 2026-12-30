# Berean research release

## Baseline and gaps

PR #1 (39c6c83) supplies two source-checked extracts and fixes curated routing. Its check examines only visible snippets, can skip authors after the first three and cannot verify a record after the source changes. English offsets affect only one research path. A synthetic test checks the math without comparing the words. The baseline production server returns the text of Luke 4:1–13 in BSB via Emmaus, but the study renderer receives only the citations supplied by the model. The previous default Psalm 46:10 returned the line about ending wars. All 42 installed translations returned three cited verse rows in live probes of John 1 (Genesis 1 for HEB). That is a reachability check, not a completeness claim.

## Design and critique

A separate reader would make pagination easy, but split Scripture from the discussion. A model-written passage is simpler yet loses edition fidelity. Instead send one English reference alongside a study, hydrate the selected edition server-side under the same reader snapshot and show original evidence on demand. Keep publisher previews independent. Never substitute a different translation when rows are missing. Carry native citations through conversion. Decline ambiguous mappings.

A single hosted library would minimize local maintenance but online availability, rights, edition choice and replaying evidence would become dependencies. Use installed Emmaus first, reviewed extracts and permitted local edition files for gaps. Query the complete relevant record before shortening. Retain source-specific limits. The assistant can propose alternate phrases, never change the author or passage or verify its own interpretation. Keep automatic sermon ingestion out of scope. For sermon analysis require supplied text, accessible transcripts or authorized transcription with timestamps. Titles and descriptions are leads only.

## Acceptance

Test Psalm 46 against Hebrew and Greek words and both authors, Psalm 23 against Calvin, a remembered sermon title against a documented heading, Luke 4 against all thirteen translation rows, Judges 6 against distinct witnesses, and unrelated books against held-out evidence. Verify links, negative cases, source exclusions, change detection, mobile and desktop. A clean build, real data and the deployed ChatGPT app are separate release checks.
