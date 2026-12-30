"""Read-only historical lookup. Only exact substrings of a source become excerpts."""
from hashlib import sha256
import json
from pathlib import Path
import re
import sqlite3

import editions
import emmaus
import numa
import preferences
import treasury

WORKS = {**editions.EDITIONS, "treasury": "Charles Haddon Spurgeon · The Treasury of David"}

WINDOW = 700
LIMIT = 8
EXACT = "Exact match in excerpt"
BOOKS = {name.casefold(): name for name in editions.BOOKS.values()}
# Tyndale is modern study material. It remains available in emmaus_study.
HISTORICAL = {key: label for key, label in emmaus.WORKS.items() if key != "tyndale"}


def curated_record(row):
    """Return source metadata and the complete reviewed excerpt, if licensed."""
    if not numa._eligible(row):
        raise ValueError("Unreviewed record")
    item = {k: row[k] for k in ("author", "title", "locator", "url", "license", "rights_url")}
    item.update(origin="curated", record_id=row["id"], edition=row.get("resource_id", row["locator"]),
                context=row["provenance"])
    if row["text"]:
        kind = "commentary" if row.get("genre") == "commentary" else row["reference_kind"]
        item.update(excerpt=row["text"], references=row["references"], reference_kind=kind)
    else:
        item.update(catalog_only=True, catalog_url=row["catalog_url"], license_scope="metadata only")
    return item


def edition_key(row):
    # SQLite IDs can change on reinstall. Bind the key to a work, location and text instead.
    digest = sha256(row['body'].encode()).hexdigest()[:24]
    return f"{row['work']}|{row['book']}|{row['chapter']}|{row['start']}|{row['end']}|{digest}"


def edition_record(row):
    work = row["work"]
    name, _, title = WORKS[work].partition(" · ")
    context = ("Whole-psalm context only. Spurgeon compiled this volume. It includes other writers’ notes. Check the byline before "
               "attributing any wording to him." if work == "treasury" else
               "Installed commentary. The reference is the edition’s verse anchor.")
    if work == "treasury":
        name += " (compiler)"
    elif work == "john-calvin":
        title = "Commentaries on the Bible"
    return dict(origin="edition", record_id=edition_key(row), work=work, author=name,
                title=title, edition=row["edition"], locator=row["locator"], url=row["url"],
                license="pd", rights_url=treasury.URL if work == "treasury" else editions.PD, excerpt=row["body"],
                reference_kind="commentary", references=[row["locator"]],
                context=context)


def _emmaus_title(work):
    if work == "geneva":
        return "Geneva Bible", HISTORICAL[work]
    name, _, title = HISTORICAL[work].partition(", ")
    return name, title or name


def emmaus_record(card):
    name, title = _emmaus_title(card["work"])
    locator = card["locator"].split(" · ", 1)[1]
    return dict(origin="emmaus", record_id=card["citation"], work=card["work"], author=name,
                title=title, edition="Emmaus · " + card["revision"], locator=locator,
                url=card["url"], license="pd", attribution=card["attribution"],
                excerpt=card["body"], reference_kind="commentary", references=[locator.split(" · ")[0]],
                context="Installed Emmaus commentary. The reference covers the complete entry.")


def permitted(profile, record):
    """Apply the same reading restrictions to search and subsequent verification."""
    if profile["collections"].get("commentary") == "excluded":
        return False
    if record["origin"] == "emmaus":
        return (record["work"] in HISTORICAL and
                preferences.permitted(profile, "commentary", True, record["work"]))
    name = numa._author(record["author"])
    return not any(level == "excluded" and (work == record.get("work")
                   or numa._contains(name, numa._author(work)))
                   for work, level in profile.get("commentators", {}).items())


def _keywords(phrase):
    """Find a phrase, or all its substantive keywords together in one entry."""
    words = phrase.split()
    terms = set(words) - numa.STOP_WORDS
    pattern = re.compile(r"(?<![^\W_])" + r"[\W_]+".join(map(re.escape, words))
                         + r"(?![^\W_])", re.I)

    def locate(body):
        hit = pattern.search(body)
        if hit:
            return hit.span()
        if len(words) == 1 or not terms:
            return None
        found = {}
        for word in re.finditer(r"[^\W_]+", body):
            token = word[0].casefold()
            if token in terms:
                found[token] = word.start()
                if len(found) == len(terms):
                    return min(found.values()), word.end()
        return None

    return locate


def _window(record, match, quote):
    text = record["excerpt"]
    position, end = match or (0, 0)
    length = min(end - position, WINDOW)
    if quote:
        at = text.find(quote)
        if at >= 0:
            position, length = at, len(quote)
        record["quote_check"] = EXACT if at >= 0 else "Not found in excerpt"
        record["quote_scope"] = "reviewed excerpt" if record["origin"] == "curated" else "complete installed entry"
    start = max(0, min(len(text) - WINDOW, position - (WINDOW - length) // 2))
    end = min(len(text), start + WINDOW)
    # Trim incomplete boundary words only outside the requested text. Store the
    # actual offset so a verifier need not repeat the keyword or window search.
    if start and not text[start-1].isspace():
        space = text.find(" ", start, position)
        if space >= 0:
            start = space + 1
    if end < len(text) and not text[end].isspace():
        space = text.rfind(" ", position + length, end)
        if space >= 0:
            end = space
    record.update(excerpt_start=start, excerpt=text[start:end], truncated=start > 0 or end < len(text))
    return record


def _curated(profile, author, reference, phrase, commentary, quote, states):
    rows = json.loads(numa.DATA.read_text(encoding="utf-8"))
    if not isinstance(rows, list):
        raise ValueError("Invalid selection")
    rows = [r for r in rows if numa._eligible(r) and
            (not commentary or r.get("genre") == "commentary" and r["text"]) and
            (not author or numa._contains(numa._author(r["author"]), author))]
    if not rows:
        states["curated"] = "absent"
        return []
    rows = [r for r in rows if permitted(profile, dict(origin="curated", author=r["author"]))]
    if not rows:
        states["curated"] = "excluded"
        return []
    states["curated"] = "searched" if any(r["text"] for r in rows) else "catalog_only"
    # A literal hit must not fall below the catalog's top-three result cap.
    hits = []
    if quote:
        hits = numa.search(phrase, author, reference, records=[r for r in rows if quote in r["text"]])
    if not hits and (not quote or reference or phrase):
        hits = numa.search(phrase, author, reference, records=rows)
    results = []
    locate = _keywords(phrase) if phrase else None
    for row in hits:
        item = dict(curated_record(row), match=row["match"])
        if row["text"]:
            _window(item, locate(row["text"]) if locate else None, quote)
        results.append(item)
    return results


def _installed(home, snapshot, origin, author, span, phrase, quote, states):
    """Stream the selected works without a pre-match page or opening cutoff."""
    profile = snapshot["profile"]
    is_core = origin == "emmaus"
    names = ({w: _emmaus_title(w)[0] for w in HISTORICAL} if is_core else
             {w: label.split(" · ")[0] for w, label in WORKS.items()})
    works = [w for w, name in names.items() if not author or numa._contains(numa._author(name), author)]
    states[origin] = "absent"
    if not works:
        return []
    if is_core:
        core = next((s for s in snapshot["sources"] if s["id"] == "emmaus"), None)
        if not core:
            if emmaus._path().is_file():
                states[origin] = "failure"
            return []
        works = [w for w in works if w in core.get("commentators", ())]
        if not works:
            return []
    works = [w for w in works if permitted(profile, dict(origin=origin, author=names[w], work=w))]
    if not works:
        states[origin] = "excluded"
        return []
    path = Path(home) / "history.db"
    if not is_core and not path.is_file():
        return []

    with (emmaus._core() if is_core else emmaus._open(path)) as store:
        if is_core:
            db, revision = store
            books = emmaus._books(db)
            table, first, last = "commentaries", "verse_start", "verse_end"
        else:
            db = store
            table, first, last = "readings", "start", "end"
            works = [w for w in works if db.execute("SELECT 1 FROM readings WHERE work=? LIMIT 1", (w,)).fetchone()]
            if not works:
                return []
        states[origin] = "searched"
        where = ["work IN (" + ",".join("?" for _ in works) + ")"]
        args = list(works)
        if span:
            book, chapter, start, end = span
            where.append(f"book=? AND chapter=? AND {first}<=? AND {last}>=?")
            args.extend([emmaus._book(books, book) if is_core else BOOKS[book], int(chapter), end, start])
        if not span and not phrase:
            where.append("instr(body,?)>0")
            args.append(quote)
        locate = _keywords(phrase) if phrase else None
        if phrase and not span:
            # Reduce transfers on an author-wide lookup. Wildcards cannot
            # occur in a normalized word. Do not filter on optional stop words.
            terms = set(phrase.split()) - numa.STOP_WORDS
            word = max(terms or phrase.split(), key=len)
            if word.isascii():
                where.append("body LIKE ?")
                args.append("%" + word + "%")
        sql = f"SELECT * FROM {table} WHERE " + " AND ".join(where) + " ORDER BY id"
        results, counts = [], {}
        for row in db.execute(sql, args):
            body = row["body"]
            if not body or not body.strip():
                continue
            # Keep separate budgets for each work and for literal positives.
            key = row["work"], bool(quote and quote in body)
            if counts.get(key, 0) >= LIMIT:
                continue
            hit = locate(body) if locate else None
            if phrase and not hit:
                continue
            counts[key] = counts.get(key, 0) + 1
            item = (emmaus_record(emmaus._record(db, books, revision, "commentary", row))
                    if is_core else edition_record(row))
            item["match"] = "reference" if span else "text"
            if span and row["work"] == "treasury":
                item["match"] = "whole psalm"
                if not hit:
                    marker = re.search(rf"\b(?:ver(?:se)?\.?|v\.)\s*{span[2]}\b", body, re.I)
                    if marker:
                        hit = marker.span()
            results.append(_window(item, hit, quote))
            if not quote and len(results) == len(works) * LIMIT:
                break
        return results


def _rank(results, profile):
    # Prefer literal matches, then the reviewed extract for the same author and
    # verse. Preserve other anchors and give each author a turn before repeats.
    def priority(row):
        name = numa._author(row["author"]).removesuffix(" compiler").replace(" ", "-")
        prefs = profile.get("commentators", {})
        level = prefs.get(row.get("work"), prefs.get(name, "primary"))
        return row.get("quote_check") != EXACT, preferences.LEVELS.index(level)

    results.sort(key=priority)
    anchors, authors, selected, others = {}, set(), [], []
    for item in results:
        name = item["author"]
        key = name, tuple(numa._range(ref) for ref in item["references"])
        # Distinct notes within one edition can share the same anchor.
        if anchors.setdefault(key, item["origin"]) != item["origin"]:
            continue
        (others if name in authors else selected).append(item)
        authors.add(name)
    return sorted(selected + others, key=lambda r: r.get("quote_check") != EXACT)[:LIMIT]


def lookup(home, snapshot, query="", author="", reference="", alternatives=None,
           commentary=False, exact_quote=""):
    query, author, reference = query.strip(), author.strip(), reference.strip()
    if not any((query, author, reference)):
        raise ValueError("Supply a title, author or verse.")
    if len(query) > 240 or len(author) > 100 or len(reference) > 80:
        raise ValueError("Use short keywords, one author and one verse or same-chapter range.")
    if exact_quote and (not exact_quote.strip() or len(exact_quote) > 500):
        raise ValueError("Provide 1–500 characters of literal wording.")
    if alternatives and (not query or len(alternatives) > 2 or ":" in query or
                         any(not q.strip() or len(q) > 120 or ":" in q for q in alternatives)):
        raise ValueError("Use up to two short alternatives for keywords only. Pass verses separately.")
    if re.search(r"\d\s*:\s*\d", query):
        if not numa._range(query) or reference and numa._range(query) != numa._range(reference):
            raise ValueError("Specify a single passage separately from keywords.")
        reference, query = query, ""
    span = numa._range(reference)
    if reference and (not span or int(span[1]) > 150 or span[3] > 176):
        raise ValueError("Use a verse or same-chapter range.")
    named, keywords = numa._split_author(numa._normalize(query))
    writer = numa._author(author)
    if author and not writer or query and not (named or keywords):
        raise ValueError("Use an author name and searchable keywords.")
    if named and writer and not numa._contains(named, writer):
        raise ValueError("Use one author for all search phrases.")
    writer = named or writer
    if commentary and not span and not (writer and (keywords or exact_quote)):
        raise ValueError("Commentary needs a passage or an author with keywords or a quotation.")

    response = dict(kind="history", query=query, author=author, reference=reference,
                    scope="Reviewed extracts and installed historical commentaries. Limited coverage." if commentary
                    else "Selected titles, sermons and excerpts. Coverage is limited.")
    profile = snapshot["profile"]
    if profile["collections"].get("commentary") == "excluded":
        return dict(response, status="excluded", results=[], coverage=dict(status="excluded", sources={}),
                    message="Commentary is disabled in study preferences.")
    states = {}
    for phrase in [query, *(alternatives or [])]:
        embedded, words = numa._split_author(numa._normalize(phrase))
        if embedded and embedded != writer:
            raise ValueError("Keep the author fixed across alternatives.")
        if not embedded:
            # Keep accents when comparing keywords to original installed text.
            # The reviewed catalog folds accents internally.
            words = " ".join(re.findall(r"[^\W_]+", phrase.casefold()))
        if phrase and not words and not embedded:
            raise ValueError("Use searchable words.")
        results = []
        for origin in (("curated", "emmaus", "edition") if commentary else ("curated",)):
            try:
                if origin == "curated":
                    results.extend(_curated(profile, writer, reference, words, commentary, exact_quote, states))
                else:
                    results.extend(_installed(home, snapshot, origin, writer, span, words, exact_quote, states))
            except (sqlite3.Error, OSError, ValueError, KeyError, TypeError, IndexError):
                states[origin] = "failure"
        if results:
            if phrase != query:
                response["matched_query"] = phrase
            break
    results = _rank(results, profile) if commentary else results
    values = set(states.values())
    if "failure" in values:
        coverage = "partial" if values.intersection({"searched", "catalog_only"}) else "failure"
        message = "Some sources could not be checked. An unavailable source cannot rule out a match."
    elif results and not all(r.get("catalog_only") for r in results):
        coverage = "found"
        message = ("Cite author, work, locator and URL. Quote only the supplied excerpt. "
                   "Editorial parallels and commentaries do not establish an author's citation.")
    elif results or "catalog_only" in values and "searched" not in values:
        coverage = "catalog_only"
        message = "Only catalog metadata is available. A title cannot establish wording, preaching date or views."
    elif "searched" in values:
        coverage = "no_match"
        message = "No match in the searched selection. This does not establish absence in the original work."
    elif "excluded" in values:
        coverage = "excluded"
        message = "Matching commentary is disabled in study preferences."
    else:
        coverage = "absent"
        message = "No applicable source is installed or included in this selection."
    status = "found" if results else "excluded" if coverage == "excluded" else "no_match"
    if not results and coverage in ("failure", "partial"):
        status = "unavailable"
    return dict(response, status=status, results=results, message=message,
                coverage=dict(status=coverage, sources=states))
