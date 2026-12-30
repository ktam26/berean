"""Deterministic, read-only search of the reviewed historical selection."""
import json
from pathlib import Path
import re
import unicodedata

import corpus

DATA = Path(__file__).resolve().parent / "data" / "numa.json"
BOOKS = {book.casefold().replace(" ", ""): book.casefold()
         for book in (*corpus.OT.values(), *corpus.NT)}
BOOKS.update({code.casefold(): book.casefold() for code, book in corpus.OT.items()})
BOOKS.update({
    "psalm": "psalms", "psa": "psalms", "ex": "exodus", "jdg": "judges",
    "mt": "matthew", "matt": "matthew", "mk": "mark", "lk": "luke",
    "jn": "john", "jhn": "john", "rom": "romans", "gal": "galatians",
    "eph": "ephesians", "phil": "philippians", "col": "colossians",
    "phlm": "philemon", "tit": "titus", "heb": "hebrews", "jas": "james",
    "rev": "revelation",
})
for number in ("1", "2", "3"):
    BOOKS[number + "jn"] = number + " john"
    if number != "3":
        for code, book in (("cor", "corinthians"), ("thess", "thessalonians"),
                           ("tim", "timothy"), ("pet", "peter")):
            BOOKS[number + code] = number + " " + book

# Use only distinctive names in mixed queries. John and Matthew may be books.
AUTHORS = {
    "augustine of hippo": ("augustine", "augustin"),
    "charles haddon spurgeon": ("spurgeon", "charles spurgeon", "c h spurgeon",
                                "charles h spurgeon", "ch spurgeon"),
    "john calvin": ("calvin",), "matthew henry": ("henry",),
    "polycarp of smyrna": ("polycarp",), "irenaeus of lyons": ("irenaeus",),
    "clement of rome": ("clement",), "ignatius of antioch": ("ignatius",),
    "justin martyr": ("justin",), "john wesley": ("wesley",),
    "jonathan edwards": ("edwards",), "alexander maclaren": ("maclaren",),
}
ALIASES = {alias: name for name, forms in AUTHORS.items() for alias in (name, *forms)}
NAMES = "|".join(sorted(ALIASES, key=len, reverse=True))
SOURCE = re.compile(
    r"https://(?:(?:numabible\.com|www\.gutenberg\.org|www\.spurgeon\.org)/"
    r"|archive\.spurgeon\.org/treasury/|(?:www\.)?ccel\.org/ccel/)[^/?#\s\\][^\s\\]*")
STOP_WORDS = frozenset("a an and at by for from in of on or the to with".split())


def _normalize(value):
    folded = unicodedata.normalize("NFKD", value.casefold())
    plain = "".join(c for c in folded if not unicodedata.combining(c))
    return " ".join(re.findall(r"[^\W_]+", plain))


def _author(value):
    name = re.sub(r"^(?:st|saint) ", "", _normalize(value))
    return ALIASES.get(name, name)


def _split_author(phrase):
    """Recognize an author at either edge, including possessives and 'by'."""
    prefix = re.match(rf"^(?:(?:st|saint) )?({NAMES})(?: s)?(?: |$)", phrase)
    if prefix:
        return ALIASES[prefix[1]], phrase[prefix.end():]
    suffix = re.search(rf" (?:by )?(?:(?:st|saint) )?({NAMES})$", phrase)
    if suffix:
        return ALIASES[suffix[1]], phrase[:suffix.start()]
    return "", phrase


def _contains(field, phrase):
    return f" {phrase} " in f" {field} "


def _range(value):
    """Parse one explicit verse or an inclusive range within a chapter."""
    if not isinstance(value, str):
        return None
    match = re.fullmatch(
        r"([123]?\s*[a-zA-Z ]+?)\.?\s*([1-9][0-9]{0,2})\s*:\s*([1-9][0-9]{0,2})"
        r"(?:\s*[-–—]\s*([1-9][0-9]{0,2}))?", value.strip())
    if not match:
        return None
    book, chapter, first, last = match.groups()
    book = BOOKS.get(book.casefold().replace(" ", ""))
    start, end = int(first), int(last or first)
    if book and start <= end:
        return book, chapter, start, end


def _overlaps(left, right):
    return left[:2] == right[:2] and left[2] <= right[3] and right[2] <= left[3]


def _eligible(row):
    if not isinstance(row, dict) or row.get("ai_allowed") is not True:
        return False
    if row.get("license") not in ("pd", "cc0"):
        return False
    for key in ("id", "author", "title", "locator", "url"):
        if not isinstance(row.get(key), str) or not row[key].strip():
            return False
    if not SOURCE.fullmatch(row["url"]):
        return False
    text, refs = row.get("text"), row.get("references")
    return (isinstance(text, str) and isinstance(refs, list)
            and (not refs or bool(text.strip())))


def _rank(row, phrase, terms):
    if not phrase:
        return 0, "author"
    title = _normalize(row["title"])
    if title == phrase:
        return 5, "title"
    if _contains(title, phrase):
        return 4, "title"
    text = _normalize(row["text"])
    if _contains(text, phrase):
        return 3, "text"
    # Require all substantive words together in one field. Never combine
    # words from a catalog title with an unrelated passage to support a hit.
    if terms and terms.issubset(title.split()):
        return 2, "title"
    if terms and terms.issubset(text.split()):
        return 1, "text"
    return None


def search(query="", author="", reference="", limit=3, *, records=None, excluded_authors=()):
    """Return at most three hits. All supplied criteria must match."""
    if type(limit) is not int or limit <= 0:
        return []
    if not all(isinstance(v, str) for v in (query, author, reference)):
        return []
    phrase, writer = _normalize(query), _author(author)
    span = _range(reference)
    if (query.strip() and not phrase) or (author.strip() and not writer):
        return []
    if (reference.strip() and not span) or not (phrase or writer or span):
        return []
    if re.search(r"\d\s*:\s*\d", query):
        # A verse request must never fall through to a loose keyword match.
        verse = _range(query)
        if not verse or (span and span != verse):
            return []
        span, phrase = verse, ""
    named, phrase = _split_author(phrase)
    terms = set(phrase.split()) - STOP_WORDS
    if phrase and not terms:
        return []
    if records is None:
        records = json.loads(DATA.read_text(encoding="utf-8"))

    if isinstance(excluded_authors, str):
        excluded_authors = (excluded_authors,)
    excluded = {_author(name) for name in excluded_authors}
    hits = []
    for row in records:
        if not _eligible(row):
            continue
        name = _author(row["author"])
        if named and named != name:
            continue
        if any(_contains(name, blocked) for blocked in excluded):
            continue
        if writer and not _contains(name, writer):
            continue
        refs = [_range(ref) for ref in row["references"]]
        if None in refs or (span and not any(_overlaps(span, ref) for ref in refs)):
            continue
        rank = _rank(row, phrase, terms)
        if rank is None:
            continue
        score, field = rank
        hit = dict(row, match="reference" if span else field)
        hits.append((-score, row["id"], hit))

    hits.sort(key=lambda item: item[:2])
    return [hit for _, _, hit in hits[:min(limit, 3)]]
