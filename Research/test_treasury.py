import io
import sqlite3
import unittest
import zipfile
import zlib

import treasury


def fixture(text=b"<p>Be <i>still</i></p>"):
    output = io.BytesIO()
    index = bytearray(24200 * 12)
    # Independent fixed KJV offsets: Ps 1:1 and Ps 46:10.
    treasury.TRIPLE.pack_into(index, (14440 + 45 + 675 + 9) * 12, 0, 0, len(text))
    i = 14440
    for length in treasury.LENGTHS:
        treasury.TRIPLE.pack_into(index, i * 12, 0, len(text), 5)
        i += length + 1
    treasury.TRIPLE.pack_into(index, 14441 * 12, 0, len(text), 5)
    raw = text + b"Other"
    data = zlib.compress(raw)
    with zipfile.ZipFile(output, "w") as archive:
        archive.writestr("mods.d/tdavid.conf", "[TDavid]\nModDrv=zCom4\nCompressType=ZIP\n"
                         "Encoding=UTF-8\nDistributionLicense=Public Domain\nVersion=2.1")
        archive.writestr("ot.bzv", index)
        archive.writestr("ot.bzs", treasury.TRIPLE.pack(0, len(data), len(raw)))
        archive.writestr("ot.bzz", data)
    return zipfile.ZipFile(output)


class TreasuryTest(unittest.TestCase):
    def test_alignment_and_rollback(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        with fixture() as archive:
            treasury.install(db, archive)
        with fixture(b"wrong") as archive, self.assertRaises(ValueError):
            treasury.install(db, archive)
        self.assertEqual(db.execute("SELECT start,end,body FROM readings WHERE chapter=1").fetchall(),
                         [(1, 2, "Other")])
        self.assertEqual(db.execute("SELECT body FROM readings WHERE chapter=46 AND start=10").fetchone(),
                         ("Be still",))
