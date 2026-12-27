"""Read-only study queries against Emmaus schema 1. No downloads or user data."""
from contextlib import closing, contextmanager
from hashlib import sha256
from itertools import groupby
import json
import os
from pathlib import Path
import re
import sqlite3
import unicodedata
from urllib.parse import quote, unquote

SOURCE = "emmaus"
REPO = "https://github.com/helioryn/emmaus"
RELEASE = REPO + "/releases/tag/packs-v3"
PACKS = REPO + "/releases/tag/packs-v2"
PLANS_URL = REPO + "/blob/d896711fb071372fb7e11ed584e83a4127e093f0/Sources/Emmaus/Plans.swift"
STEP = "STEP Bible, STEPBible.org, CC BY 4.0"
STRONG = "Strong's Hebrew and Greek dictionaries, © 2009–2010 Open Scriptures, CC BY-SA"
CREDITS = (STEP + ". " + STRONG + ". OpenBible.info cross-references, CC BY 4.0. "
           "Easton and Smith via NEUU, Hitchcock and Nave via BibleData. "
           "Tyndale Open Study Notes © 2022 Tyndale House Publishers, CC BY-SA 4.0.")
WORKS = {
    "geneva": "Geneva Bible Notes (1560, 1599)",
    "matthew-henry": "Matthew Henry, Exposition of the Old and New Testaments (1706–1710)",
    "jamieson-fausset-brown": "Jamieson–Fausset–Brown, A Commentary on the Old and New Testaments (1871)",
    "scofield": "C. I. Scofield, Scofield Reference Notes (1917)",
    "tyndale": "Tyndale Open Study Notes (2022)",
    "john-gill": "John Gill, An Exposition of the Old and New Testaments (1746–1763)",
    "lightfoot": "John Lightfoot, A Commentary on the New Testament from the Talmud and Hebraica (1859)",
}
# Emmaus PlanLibrary (Helioryn, PolyForm Noncommercial 1.0.0). The release
# leaves plan_days empty. Its reader distributes canonical chapters at runtime.
PLANS = {
    "bible-year": ("The Bible in a Year", 365, 1, 66),
    "nt-90": ("New Testament in 90 Days", 90, 40, 66),
    "gospels-60": ("The Gospels in 60 Days", 60, 40, 43),
    "psalms-proverbs-31": ("Psalms & Proverbs in 31 Days", 31, 19, 20),
    "paul-30": ("Paul in 30 Days", 30, 45, 57),
    "wisdom-30": ("Wisdom Literature in 30 Days", 30, 18, 22),
}
# Only identifiers in this mapping are interpolated into SQL. Verification
# resolves a row directly, independent of the original filter and page.
TABLES = {
    "interlinear": ("interlinear", "book chapter verse seq"),
    "strongs": ("strongs", "id"),
    "morphology": ("morph", "codes"),
    "occurrences": ("occurrences", "strongs book chapter verse form"),
    "passage": ("verses", "translation book chapter verse"),
    "search": ("verses", "translation book chapter verse"),
    "cross_refs": ("cross_refs", "rowid"),
    "dictionary": ("dictionary", "id"),
    "topics": ("topics", "id"),
    "commentary": ("commentaries", "id"),
    "translations": ("translations", "code"),
    "plans": ("plan_days", "plan day"),
}
KINDS = tuple(TABLES)
GUIDES = ("chapter_guide", "book_guide")
TABLES.update(chapter_guide=("chapter_guides","book chapter section position"),
              book_guide=("book_guides","book section position"))
SECTIONS={"what_happens":"What happens","outline":"Outline","question":"Study question",
          "christ":"Christ in this book","timeline":"Timeline"}
MAX_OFFSET = 1_000_000


def _home():
    return Path(os.getenv("BEREAN_HOME", Path.home() / ".berean"))


def _path():
    return Path(os.getenv("EMMAUS_DB_SOURCE") or _home() / "bible.db")


@contextmanager
def _open(path):
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=2)) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA query_only=ON")
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA temp_store=MEMORY")
        yield db


@contextmanager
def _core():
    if not _path().is_file():
        raise ValueError("The Emmaus library is not installed.")
    try:
        with _open(_path()) as db:
            meta = dict(db.execute("SELECT key,value FROM meta"))
            tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            required = {"books", *(t for t, _ in (TABLES[k] for k in KINDS))}
            if meta.get("schema") != "1" or "translation" in meta or not tables >= required:
                raise ValueError("Unsupported Emmaus core database.")
            yield db, meta.get("built", "schema 1")
    except sqlite3.Error as exc:
        raise ValueError("Could not read the installed Emmaus database.") from exc


def status():
    s = dict(id=SOURCE, title="Emmaus study library", edition="Emmaus · schema 1",
             url=RELEASE, license="Varies by work", attribution=CREDITS, scope="Not installed", available=False)
    try:
        with _core() as (db, revision):
            codes = [r["code"] for r in _translations(db)]
            if codes:
                uncovered = [r[0] for r in db.execute(
                    "SELECT name FROM books b WHERE NOT EXISTS "
                    "(SELECT 1 FROM interlinear i WHERE i.book=b.id) ORDER BY id")]
                coverage = "Interlinear coverage varies by chapter and verse."
                if uncovered:
                    coverage += " No interlinear for " + ", ".join(uncovered) + "."
                guides=db.execute("SELECT count(*) FROM sqlite_master WHERE type='table' AND name IN ('book_guides','chapter_guides','guide_sources')").fetchone()[0]==3
                works=[r[0] for r in db.execute("SELECT DISTINCT work FROM commentaries ORDER BY work")]
                s.update(available=True, revision=revision, translations=codes,
                         library_version=3 if guides else 2, guides=guides, commentators=works,
                         edition=f"Emmaus · {revision}", scope="Study resources and " + ", ".join(codes)
                         + ". " + coverage, warnings=[coverage])
    except (ValueError, OSError) as exc:
        s["scope"] = str(exc)
    return s


def _pack(code):
    return Path(os.getenv("EMMAUS_PACKS_DIR") or _home() / "packs") / (code + ".db")


def _has_verses(db, code):
    return db.execute("SELECT book,chapter,verse,text FROM verses WHERE translation=? LIMIT 1", (code,)).fetchone()


def _translations(db, code=""):
    # The catalog also includes downloadable editions with no local verse rows.
    sql = "SELECT * FROM translations" + (" WHERE code=?" if code else "") + " ORDER BY sort,code"
    for row in db.execute(sql, (code,) if code else ()):
        c = row["code"]
        if not re.fullmatch("[A-Z0-9]{2,8}", c):
            continue
        if _has_verses(db, c):
            yield dict(row, pack=False)
            continue
        path = _pack(c)
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 128 * 1024**2:
            continue
        try:
            with _open(path) as pack:
                meta = dict(pack.execute("SELECT key,value FROM meta"))
                if meta.get("schema") == "1" and meta.get("translation") == c and _has_verses(pack, c):
                    yield dict(row, pack=True)
        except sqlite3.Error:
            continue  # An invalid optional pack cannot disable the core.


def _edition(db, code):
    edition = next(_translations(db, code or "BSB"), None)
    if not edition:
        raise ValueError("Translation unavailable. Use translations to list installed codes.")
    return edition


@contextmanager
def _verses(db, edition, kind):
    if kind=='cross_refs' and db.execute("SELECT 1 FROM sqlite_master WHERE name='chapter_guides'").fetchone():
        path=_path().with_name('refs-v2.sqlite')
        if not path.is_file():
            raise ValueError("Install the checked Emmaus reference index before using cross-references.")
        with _open(path) as refs:
            yield refs
    elif edition and edition["pack"]:
        with _open(_pack(edition["code"])) as pack:
            yield pack
    else:
        yield db


def _book(books, name):
    name = name.strip().casefold()
    name = {"psalm": "psalms", "song of songs": "song of solomon"}.get(name, name)
    for i, row in books.items():
        if name in (row[k].casefold() for k in ("name", "short", "osis")):
            return i
    raise ValueError("Enter an English book name or OSIS abbreviation.")


def _morph_codes(code):
    if code and code[0] in "HA" and "/" in code:
        # Hebrew/Aramaic compounds carry the language prefix only once.
        return [code[0] + part for part in code[1:].split("/")]
    return [code]


def _grammar(db, code):
    if not code:
        return ""
    parts = _morph_codes(code)
    descriptions = []
    for part in parts:
        row = db.execute("SELECT expansion FROM morph WHERE codes=?", (part,)).fetchone()
        descriptions.append(row[0] if row else part)
    return " / ".join(descriptions) if descriptions != parts else ""


def _plans(books, plan, start, end):
    if plan and plan not in PLANS:
        raise ValueError("Unknown plan. Choose " + ", ".join(PLANS))
    for key, (name, days, first, last) in PLANS.items():
        if plan and plan != key:
            continue
        chapters = [(books[b]["name"], ch) for b in range(first, last + 1)
                    for ch in range(1, books[b]["chapters"] + 1)]
        size, extra = divmod(len(chapters), days)
        for day in range(start or 1, min(end or days, days) + 1):
            pos = (day - 1) * size + min(day - 1, extra)
            chunk = chapters[pos:pos + size + (day <= extra)]
            parts = []
            for book, group in groupby(chunk, key=lambda p: p[0]):
                numbers = [c for _, c in group]
                parts.append(f"{book} {numbers[0]}" + (f"–{numbers[-1]}" if len(numbers) > 1 else ""))
            yield dict(plan=key, day=day, reading=" · ".join(parts), name=name)


def _record(db, books, revision, kind, r, edition=None):
    def ref(book, chapter, verse, last=None):
        tail = f"–{last}" if last and last != verse else ""
        return f"{books[book]['name']} {chapter}:{verse}{tail}"

    d = dict(kind=kind, source=SOURCE, revision=revision, url=RELEASE)
    if kind in ("passage", "search", "interlinear", "occurrences"):
        location = ref(r["book"], r["chapter"], r["verse"])
        d.update(book=books[r["book"]]["name"], chapter=r["chapter"], verse=r["verse"])
    if kind in ("passage", "search", "translations"):
        tr = r if kind == "translations" else edition
        code = tr["code"]
        d.update(translation=code, language=tr["lang_code"], language_name=tr["language"], direction=tr["direction"],
                 edition=tr["name"], license=tr["license"], attribution=tr["attribution"],
                 url=PACKS if tr["pack"] else RELEASE)
        if kind == "translations":
            d.update(title=tr["name"], locator=f"{code} · {tr['year']}", body=tr["attribution"])
        else:
            d.update(title=tr["name"], locator=f"{code} · {location}", body=r["text"])
    elif kind == "interlinear":
        sid = r["strongs"]
        strong = db.execute("SELECT lemma FROM strongs WHERE id=?", (sid,)).fetchone()
        label = "STEPBible " + ("TAGNT" if r["lang"] == "grc" else "TAHOT")
        position = r["seq"] + 1
        d.update(title=label, edition=label, locator=f"{label} · {location} · word {position}",
                 position=position, body=r["text"], surface=r["text"], lemma=strong[0] if strong else "",
                 language=r["lang"], gloss=r["gloss"], gloss_origin=label, translit=r["translit"],
                 strongs=sid, morph=r["morph"], grammar=_grammar(db, r["morph"]),
                 attribution=STEP, lemma_origin="Emmaus Strong's " + (sid or "") if strong else "")
    elif kind == "morphology":
        label = "STEPBible " + ("TEGMC" if r["lang"] == "grc" else "TEHMC")
        d.update(title=r["codes"], locator=f"{label} · {r['codes']}", body=r["expansion"],
                 morph=r["codes"], language=r["lang"], attribution=STEP)
    elif kind == "strongs":
        label = "STEPBible" if r["source"] == "STEPBible" else "Open Scriptures"
        body = [r["definition"] or r["gloss"] or ""]
        if r["extended"] and r["extended"] != r["definition"]:
            body.append("STEPBible\n" + r["extended"])
        d.update(title=f"{r['lemma']} · {r['translit']}", locator=f"{label} · Strong’s {r['id']}",
                 body="\n\n".join(body).strip(), strongs=r["id"], lemma=r["lemma"], gloss=r["gloss"],
                 derivation=r["derivation"], pronunciation=r["pronounce"], kjv_usage=r["kjv_usage"],
                 translit=r["translit"], morph=r["morph"], language=r["lang"],
                 attribution=STEP if label == "STEPBible" else STRONG + ". " + STEP)
    elif kind == "occurrences":
        d.update(title=r["form"], body=r["form"], locator=f"KJV · {location} · {r['strongs']}",
                 strongs=r["strongs"], morph=r["morph"], grammar=_grammar(db, r["morph"]),
                 attribution="Emmaus KJV Strong’s index")
    elif kind == "cross_refs":
        if 'original_id' in r.keys():
            d.update(revision="Emmaus packs-v2",url=PACKS)
        left = ref(r["from_book"], r["from_chapter"], r["from_verse"])
        # Emmaus preserves the final verse number, but drops the final chapter.
        # Cite only the starting verse when the endpoint is ambiguous.
        right = ref(r["to_book"], r["to_chapter"], r["to_verse_start"])
        if r["to_verse_start"] != r["to_verse_end"]:
            d.update(range_note="Target begins here. Emmaus does not store the ending chapter.",
                     end_verse=r["to_verse_end"])
            right += " ff."
        d.update(title=right, locator=f"OpenBible.info · {left} → {right}", body=f"{r['votes']} votes",
                 votes=r["votes"], target=right, attribution="OpenBible.info, CC BY 4.0")
    elif kind in ("dictionary", "topics"):
        title, label, body = ((r["headword"], r["source"], r["body"]) if kind == "dictionary"
                              else (r["subject"], "Nave’s Topical Bible", r["entry"]))
        credit = ("Bible Dictionary Dataset, © 2026 NEUU, CC BY 4.0"
                  if label in ("Easton", "Smith") else
                  "BibleData, © 2021–2026 Brady Stephenson, CC BY 4.0")
        d.update(title=title, locator=f"{label} · {title} · entry {r['id']}", body=body, attribution=credit)
    elif kind in GUIDES:
        src=db.execute("SELECT * FROM guide_sources WHERE id=?", (r["source"],)).fetchone()
        if not src:
            raise ValueError("Missing guide credit")
        title=SECTIONS.get(r["section"],r["section"])
        b=books[r["book"]]["name"]
        chapter=r["chapter"] if kind=="chapter_guide" else 0
        place=b+(f" {chapter}" if chapter else "")
        d.update(title=title,book=b,chapter=chapter,section=r["section"],position=r["position"],
                 guide_source=r["source"],edition=src["edition"],license=src["licence"],
                 locator=f"{place} · {title} · {src['author']} · §{r['position']}",
                 body=" — ".join(filter(None,[r["detail"],r["body"]])),attribution=src["attribution"])
    elif kind == "commentary":
        label = WORKS.get(r["work"], r["work"])
        location = ref(r["book"], r["chapter"], r["verse_start"], r["verse_end"])
        credit = label + ", public domain." if r["work"] in WORKS else label
        if r["work"] == "tyndale":
            credit = ("Tyndale Open Study Notes, Copyright © 2022 by Tyndale House Publishers, licensed under "
                      "CC BY-SA 4.0 (https://creativecommons.org/licenses/by-sa/4.0/). Source: "
                      "https://tyndaleopenresources.com/. Format converted to JSON by the Free Use Bible API without wording changes.")
        d.update(title=label, locator=f"{label} · {location} · entry {r['id']}", body=r["body"],
                 work=r["work"], attribution=credit)
    elif kind == "plans":
        d.update(title=r["name"], locator=f"{r['name']} · day {r['day']}", body=r["reading"],
                 plan=r["plan"], day=r["day"], url=PLANS_URL, attribution="Emmaus, Helioryn · calculated from chapter counts")
    key = ":".join(quote(str(r[k]), safe="") for k in TABLES[kind][1].split())
    digest = sha256(json.dumps(d, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:24]
    d["citation"] = f"{SOURCE}:{kind}:{key}:{digest}"
    return d


def _fold(s):
    return "".join(c for c in unicodedata.normalize("NFD", s.casefold())
                   if not unicodedata.combining(c))


def _rows(db, kind, term, book_id, chapter, start, end, code, limit, offset, works=None):
    table, keys = TABLES[kind]
    order = ",".join(keys.split())
    fields = "rowid,*" if kind == "cross_refs" else "*"
    clauses, params, order_params = [], [], []

    def add(condition, *values):
        clauses.append(condition)
        params.extend(values)

    if kind in ("passage", "search"):
        add("translation=?", code)
        if kind == "search":
            # Only the KJV and BSB have an FTS index in the core release.
            indexed = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='search'").fetchone()
            if indexed and db.execute("SELECT 1 FROM search WHERE translation=? LIMIT 1", (code,)).fetchone():
                words = re.findall(r"\w+", term)
                if not words:
                    raise ValueError("Enter a search phrase.")
                phrase = '"' + " ".join(words) + '"'
                add("""(book,chapter,verse) IN
                    (SELECT book,chapter,verse FROM search WHERE text MATCH ? AND translation=?)""", phrase, code)
            else:
                # Keep original verse text untouched, including pointing and punctuation.
                db.create_function("fold_text", 1, _fold, deterministic=True)
                add("instr(fold_text(text),?)>0", _fold(term))
    if kind in ("interlinear", "passage", "search", "cross_refs", "commentary", "occurrences"):
        prefix = "from_" if kind == "cross_refs" else ""
        if book_id:
            add(prefix + "book=?", book_id)
        if chapter:
            add(prefix + "chapter=?", chapter)
        if start:
            if kind == "commentary":
                add("verse_start<=? AND verse_end>=?", end, start)
            else:
                add(prefix + "verse BETWEEN ? AND ?", start, end)
    if kind in GUIDES:
        add("book=?",book_id)
        if kind=="chapter_guide":
            add("chapter=?",chapter)
        if term: add("section=?",term)
        if works is not None:
            excluded=[w for w in ("matthew-henry","scofield") if w not in works]
            if excluded:
                add("source NOT IN ("+",".join("?" for _ in excluded)+")", *excluded)
        order="CASE section WHEN 'what_happens' THEN 1 WHEN 'outline' THEN 2 ELSE 3 END,section,position"
    elif kind == "cross_refs":
        order = "from_verse,votes DESC,to_book,to_chapter,to_verse_start,to_verse_end,rowid"
    elif kind == "commentary":
        if works is not None:
            if not works: add("0")
            else: add("work IN ("+",".join("?" for _ in works)+")",*works)
        if term:
            add("work=?", term.lower().replace(" ", "-"))
        order = "verse_start,verse_end,work,id"
    elif kind == "morphology":
        parts = list(dict.fromkeys(_morph_codes(term)))
        if "/" in term:
            add("codes IN (" + ",".join("?" for _ in parts) + ")", *parts)
            order = "CASE codes " + " ".join(f"WHEN ? THEN {i}" for i in range(len(parts))) + " END"
            order_params.extend(parts)
        else:
            add("substr(codes,1,length(?))=?", term, term)
    elif kind in ("strongs", "occurrences"):
        match = re.fullmatch(r"([HG])0*([1-9][0-9]{0,4})([A-Z]?)", term.upper())
        if not match:
            raise ValueError("Enter a Strong’s number such as H430 or G25.")
        add("id=?" if kind == "strongs" else "strongs=?", "".join(match.groups()))
    elif kind in ("dictionary", "topics"):
        column = "headword" if kind == "dictionary" else "subject"
        add(f"instr(lower({column}),lower(?))>0", term)
        order = f"({column}=? COLLATE NOCASE) DESC,{column} COLLATE NOCASE,id"
        order_params.append(term)
    where = " AND ".join(clauses)
    total = db.execute(f"SELECT count(*) FROM {table} WHERE {where}", params).fetchone()[0]
    missing = None
    if kind in ("interlinear", "passage"):
        present = db.execute(f"SELECT DISTINCT verse FROM {table} WHERE {where}", params)
        missing = sorted(set(range(start, end + 1)) - {r[0] for r in present})
    sql = f"SELECT {fields} FROM {table} WHERE {where} ORDER BY {order} LIMIT ? OFFSET ?"
    return db.execute(sql, (*params, *order_params, limit, offset)), total, missing


def _books(db):
    return {r["id"]: r for r in db.execute("SELECT * FROM books ORDER BY id")}


def query(kind, query="", book="", chapter=0, start=0, end=0, translation="", offset=0, limit=20, works=None):
    """Return at most 80 rows, with the next offset in result rows, never words or bytes."""
    if kind not in TABLES:
        raise ValueError("Unknown kind. Choose " + ", ".join(TABLES))
    if not all(type(n) is int for n in (chapter, start, end, offset, limit)) or not (
            0 <= offset <= MAX_OFFSET and 1 <= limit <= 80 and 0 <= chapter <= 150):
        raise ValueError("Invalid page or chapter. Use a limit from 1 to 80.")
    if kind in GUIDES and (not book.strip() or (kind=="chapter_guide" and not chapter)):
        raise ValueError("Select a book and a chapter for a chapter guide.")
    term, book, code = query.strip(), book.strip(), translation.strip().upper()
    if len(query) > 160 or len(book) > 60 or "\0" in term or (code and not re.fullmatch("[A-Z0-9]{2,8}", code)):
        raise ValueError("Invalid search term, book or translation code.")
    if kind in ("search", "dictionary", "topics", "strongs", "occurrences", "morphology") and not term:
        raise ValueError("Enter a search term.")
    if kind == "search" and not any(c.isalnum() for c in term):
        raise ValueError("Enter a search phrase.")
    end = end or start
    if not (start == end == 0 or 1 <= start <= end <= (365 if kind == "plans" else 176)):
        raise ValueError("Invalid verse or day range.")
    if kind in ("interlinear", "passage", "cross_refs", "commentary") and not (book and chapter and start):
        raise ValueError("Enter a book, chapter and first verse.")
    if kind != "plans" and ((start and not chapter) or (chapter and not book)):
        raise ValueError("Give a book for a chapter and a chapter for a verse.")

    with _core() as (db, revision):
        books = _books(db)
        book_id = _book(books, book) if book else None
        # books.chapters follows the English canon. HEB, for instance, contains Joel 4.
        edition = _edition(db, code) if kind in ("passage", "search") else None
        rows, missing = [], None
        if kind == "translations":
            rows = list(_translations(db, code))
        elif kind == "plans":
            rows = list(_plans(books, term, start, end))
        if kind in ("translations", "plans"):
            total, rows = len(rows), rows[offset:offset+limit]
        else:
            with _verses(db, edition, kind) as store:
                page, total, missing = _rows(store, kind, term, book_id, chapter, start, end,
                                             edition["code"] if edition else "", limit, offset, works)
                rows = list(page)
        cards, size = [], 0
        for row in rows:
            card = _record(db, books, revision, kind, row, edition)
            size += len(json.dumps(card, ensure_ascii=False).encode())
            # Keep long commentary and topical entries intact. Page sooner.
            if cards and size > 64 * 1024:
                break
            cards.append(card)
    message = ""
    if not cards:
        message = "No matches on this page in the installed Emmaus data."
    elif kind == "occurrences":
        message = "KJV verse/form rows. Repeated identical forms within a verse count once."
    result = dict(kind=kind, entries=[], tokens=[], matches=total, message=message)
    if kind == "interlinear" and cards and cards[0]["language"] == "grc":
        result["warnings"] = ["STEPBible TAGNT combines readings. Word positions apply only to this interlinear."]
    if missing is not None:
        result["missing_verses"] = missing
        if missing:
            source = edition["code"] if edition else "STEPBible interlinear"
            label = f"{books[book_id]['name']} {chapter}"
            result.setdefault("warnings", []).append(
                f"No {source} rows for {label}, verse(s) " + ", ".join(map(str, missing)) + ". Check edition numbering.")
    if kind == "morphology" and "/" in term:
        result["message"] = "Individual morphology codes from the compound tag, in order of first appearance."
    if kind == "cross_refs" and any("range_note" in card for card in cards):
        result["warnings"] = ["For ranges, ‘ff.’ marks the start. The ending chapter is unavailable."]
    result["tokens" if kind == "interlinear" else "entries"] = cards
    if offset + len(cards) < total:
        result["next_offset"] = offset + len(cards)
    return result


def verify(citation):
    """Check both the locator and the live record, including attribution and joins."""
    if not isinstance(citation, str) or len(citation) > 1200:
        return None
    parts = citation.split(":")
    if len(parts) < 4 or parts[0] != SOURCE or parts[1] not in TABLES or not re.fullmatch("[0-9a-f]{24}", parts[-1]):
        return None
    kind = parts[1]
    table, keys = TABLES[kind]
    values = [unquote(p) for p in parts[2:-1]]
    if len(values) != len(keys.split()):
        return None
    try:
        with _core() as (db, revision):
            books = _books(db)
            edition = None
            if kind == "plans":
                day = int(values[1])
                if not 1 <= day <= 365:
                    return None
                row = next(_plans(books, values[0], day, day), None)
            elif kind == "translations":
                row = _edition(db, values[0])
            else:
                if kind in ("passage", "search"):
                    edition = _edition(db, values[0])
                fields = "rowid,*" if kind == "cross_refs" else "*"
                where = " AND ".join(k + "=?" for k in keys.split())
                with _verses(db, edition, kind) as store:
                    row = store.execute(f"SELECT {fields} FROM {table} WHERE {where}", values).fetchone()
            if row:
                card = _record(db, books, revision, kind, row, edition)
                if citation == card["citation"]:
                    return card
    except (ValueError, OSError):
        return None
    return None
