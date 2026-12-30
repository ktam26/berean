"""Translate conventional English Psalms to Hebrew verse numbers before LXX lookup.

Other books pass through unchanged. Equal numbers do not imply textual alignment.
"""
# Superscription offsets checked against SIL's English versification, v2.0:
# https://github.com/sillsdev/libpalaso/blob/master/SIL.Scripture/Resources/eng.vrs.txt
# Psalm 13 is not one-to-one: English 5 and 6 share the final Hebrew verse.
_SINGLE_HEADING = frozenset({
    3, 4, 5, 6, 7, 8, 9, 12, 13, 18, 19, 20, 21, 22, 30, 31, 34, 36, 38,
    39, 40, 41, 42, 44, 45, 46, 47, 48, 49, 53, 55, 56, 57, 58, 59, 61,
    62, 63, 64, 65, 67, 68, 69, 70, 75, 76, 77, 80, 81, 83, 84, 85, 88,
    89, 92, 102, 108, 140, 142,
})


def psalm(book):
    return book.strip().casefold() in ('psalm', 'psalms')


def heading(book, chapter):
    if not psalm(book):
        return 0
    if chapter in (51, 52, 54, 60):
        return 2
    return int(chapter in _SINGLE_HEADING)


# English verse counts, same SIL table (blob 2e994259e1df38a8c6410bd4c3a24df2f4cb8654).
_LENGTHS = (
    6, 12, 8, 8, 12, 10, 17, 9, 20, 18, 7, 8, 6, 7, 5,
    11, 15, 50, 14, 9, 13, 31, 6, 10, 22, 12, 14, 9, 11, 12,
    24, 11, 22, 22, 28, 12, 40, 22, 13, 17, 13, 11, 5, 26, 17,
    11, 9, 14, 20, 23, 19, 9, 6, 7, 23, 13, 11, 11, 17, 12,
    8, 12, 11, 10, 13, 20, 7, 35, 36, 5, 24, 20, 28, 23, 10,
    12, 20, 72, 13, 19, 16, 8, 18, 12, 13, 17, 7, 18, 52, 17,
    16, 15, 5, 23, 11, 13, 12, 9, 9, 5, 8, 28, 22, 35, 45,
    48, 43, 13, 31, 7, 10, 10, 9, 8, 18, 19, 2, 29, 176, 7,
    8, 9, 4, 8, 5, 6, 5, 6, 8, 8, 3, 18, 3, 3, 21,
    26, 9, 8, 24, 13, 10, 7, 12, 15, 21, 10, 20, 14, 9, 6,
)


def native(book, chapter, english_verse):
    """Return the Hebrew coordinate, refusing ambiguous or invalid Psalm verses."""
    if not psalm(book):
        return english_verse
    if not 1 <= chapter <= 150:
        raise ValueError('English Psalms have chapters 1–150.')
    last = _LENGTHS[chapter - 1]
    if not 1 <= english_verse <= last:
        raise ValueError(f'English Psalm {chapter} has verses 1–{last}.')
    if chapter == 13 and english_verse >= 5:
        raise ValueError('English Psalm 13:5–6 share Hebrew 13:6. Request Hebrew 13:6 together.')
    return english_verse + heading(book, chapter)


def english(book, chapter, native_verse):
    """Return a unique English coordinate, or None for a heading, split or gap."""
    if not psalm(book):
        return native_verse
    if not 1 <= chapter <= 150 or (chapter == 13 and native_verse >= 6):
        return None
    value = native_verse - heading(book, chapter)
    return value if 1 <= value <= _LENGTHS[chapter - 1] else None


def english_range(book, chapter, start, end):
    """Trim Hebrew headings and include both English parts of a merged MT verse."""
    if psalm(book):
        start = max(start, heading(book, chapter) + 1)
        if start > end:
            return None, None
        if chapter == 13 and end == 6:
            return (5 if start == 6 else english(book, chapter, start)), 6
    return english(book, chapter, start), english(book, chapter, end)


# English chapter, first, last → MT chapter, first. Equal-length ranges
# from SIL eng.vrs.txt (same revision as Psalm counts above).
_RANGES = (
    ("GEN", 31, 55, 55, 32, 1),
    ("GEN", 32, 1, 32, 32, 2),
    ("EXO", 8, 1, 4, 7, 26),
    ("EXO", 8, 5, 32, 8, 1),
    ("EXO", 22, 1, 1, 21, 37),
    ("EXO", 22, 2, 31, 22, 1),
    ("LEV", 6, 1, 7, 5, 20),
    ("LEV", 6, 8, 30, 6, 1),
    ("NUM", 16, 36, 50, 17, 1),
    ("NUM", 17, 1, 13, 17, 16),
    ("NUM", 29, 40, 40, 30, 1),
    ("NUM", 30, 1, 16, 30, 2),
    ("DEU", 12, 32, 32, 13, 1),
    ("DEU", 13, 1, 18, 13, 2),
    ("DEU", 22, 30, 30, 23, 1),
    ("DEU", 23, 1, 25, 23, 2),
    ("DEU", 29, 1, 1, 28, 69),
    ("DEU", 29, 2, 29, 29, 1),
    ("1SA", 20, 42, 42, 21, 1),
    ("1SA", 21, 1, 15, 21, 2),
    ("1SA", 23, 29, 29, 24, 1),
    ("1SA", 24, 1, 22, 24, 2),
    ("2SA", 18, 33, 33, 19, 1),
    ("2SA", 19, 1, 43, 19, 2),
    ("1KI", 4, 21, 34, 5, 1),
    ("1KI", 5, 1, 18, 5, 15),
    ("1KI", 22, 43, 53, 22, 44),
    ("2KI", 11, 21, 21, 12, 1),
    ("2KI", 12, 1, 21, 12, 2),
    ("1CH", 6, 1, 15, 5, 27),
    ("1CH", 6, 16, 81, 6, 1),
    ("1CH", 12, 4, 40, 12, 5),
    ("2CH", 2, 1, 1, 1, 18),
    ("2CH", 2, 2, 18, 2, 1),
    ("2CH", 14, 1, 1, 13, 23),
    ("2CH", 14, 2, 15, 14, 1),
    ("NEH", 4, 1, 6, 3, 33),
    ("NEH", 4, 7, 23, 4, 1),
    ("NEH", 7, 69, 73, 7, 68),
    ("NEH", 9, 38, 38, 10, 1),
    ("NEH", 10, 1, 39, 10, 2),
    ("JOB", 41, 1, 8, 40, 25),
    ("JOB", 41, 9, 34, 41, 1),
    ("ECC", 5, 1, 1, 4, 17),
    ("ECC", 5, 2, 20, 5, 1),
    ("SNG", 6, 13, 13, 7, 1),
    ("SNG", 7, 1, 13, 7, 2),
    ("ISA", 9, 1, 1, 8, 23),
    ("ISA", 9, 2, 21, 9, 1),
    ("ISA", 64, 2, 12, 64, 1),
    ("JER", 9, 1, 1, 8, 23),
    ("JER", 9, 2, 26, 9, 1),
    ("EZK", 20, 45, 46, 21, 1),
    ("EZK", 20, 47, 47, 21, 3),
    ("EZK", 20, 48, 49, 21, 4),
    ("EZK", 21, 1, 32, 21, 6),
    ("DAN", 4, 1, 3, 3, 31),
    ("DAN", 4, 4, 37, 4, 1),
    ("DAN", 5, 31, 31, 6, 1),
    ("DAN", 6, 1, 28, 6, 2),
    ("HOS", 1, 10, 11, 2, 1),
    ("HOS", 2, 1, 23, 2, 3),
    ("HOS", 11, 12, 12, 12, 1),
    ("HOS", 12, 1, 14, 12, 2),
    ("HOS", 13, 16, 16, 14, 1),
    ("HOS", 14, 1, 9, 14, 2),
    ("JOL", 2, 28, 32, 3, 1),
    ("JOL", 3, 1, 21, 4, 1),
    ("JON", 1, 17, 17, 2, 1),
    ("JON", 2, 1, 10, 2, 2),
    ("MIC", 5, 1, 1, 4, 14),
    ("MIC", 5, 2, 15, 5, 1),
    ("NAM", 1, 15, 15, 2, 1),
    ("NAM", 2, 1, 13, 2, 2),
    ("ZEC", 1, 18, 21, 2, 1),
    ("ZEC", 2, 1, 13, 2, 5),
    ("MAL", 4, 1, 6, 3, 19),
)


def _coordinates():
    import corpus
    codes = 'GEN EXO LEV NUM DEU JOS JDG RUT 1SA 2SA 1KI 2KI 1CH 2CH EZR NEH EST JOB PSA PRO ECC SNG ISA JER LAM EZK DAN HOS JOL AMO OBA JON MIC NAM HAB ZEP HAG ZEC MAL'.split()
    books = dict(zip(codes, corpus.OT.values(), strict=True))
    return {(books[code].casefold(), ch, v): (target, base + v - first)
            for code, ch, first, last, target, base in _RANGES
            for v in range(first, last+1)}


_TO_MT = _coordinates()
_FROM_MT = {(name, ch, v): (chapter, verse) for (name, chapter, verse), (ch, v) in _TO_MT.items()}


def mt(book, chapter, verse):
    if psalm(book):
        return chapter, native(book, chapter, verse)
    key = (book.strip().casefold(), chapter, verse)
    if key in _FROM_MT and key not in _TO_MT:
        raise ValueError("No unique English coordinate here. Check the native numbering.")
    return _TO_MT.get(key, (chapter, verse))


def eng(book, chapter, verse):
    if psalm(book):
        return chapter, english(book, chapter, verse)
    key = (book.strip().casefold(), chapter, verse)
    if key in _TO_MT and key not in _FROM_MT:
        return chapter, None
    return _FROM_MT.get(key, (chapter, verse))


def span(book, chapter, start, end, *, to_native=False):
    if psalm(book) and not to_native:
        return chapter, *english_range(book, chapter, start, end)
    if end < start or not 1 <= start <= end <= 176:
        raise ValueError("Check the requested verse range.")
    convert = mt if to_native else eng
    ch, first = convert(book, chapter, start)
    if first is None or any(convert(book, chapter, v) != (ch, first + v - start)
                            for v in range(start+1, end+1)):
        if to_native:
            raise ValueError("This range crosses a numbering boundary. Request the parts separately.")
        return chapter, None, None
    return ch, first, first + end - start
