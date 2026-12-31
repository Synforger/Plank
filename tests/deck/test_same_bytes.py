"""A deck built twice from the same manifest is the same file, byte for byte.

A copy handed to someone else is tied to its deck by the deck's fingerprint (= the sha256 of the file), so a rebuild
that changes nothing must not change the file. Two things carried the time of the build: the date of every entry of the
zip, and the workbook behind each chart made by `add_chart`. The builds here run under two different clocks instead of
waiting, so both are seen.

`task test:unit` runs it.
"""

from __future__ import annotations

import hashlib
import io
import sys
import time
import unittest
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "src"))
sys.path.insert(0, str(REPO / "tests"))

from pptx import Presentation  # noqa: E402
from pptx.chart.data import CategoryChartData  # noqa: E402
from pptx.enum.chart import XL_CHART_TYPE  # noqa: E402
from pptx.util import Inches  # noqa: E402

from deck.test_built_names import TABLE_PAGE  # noqa: E402
from deck.test_sections import MANIFEST, _BuiltDeck  # noqa: E402

#: a column chart grouped with its note, and a pie: both ways a page holds a chart
CHART_PAGES = """
[[pages]]
kind = "declare"
type = "chart"
title = "Columns"

[pages.chart]
kind = "column"
categories = ["Q1", "Q2"]
series = [{ name = "Share", values = [12.5, 21.25] }]
callouts = [{ at = "Q2", text = "up" }]

[[pages]]
kind = "declare"
type = "chart"
title = "Slices"

[pages.chart]
kind = "pie"
categories = ["a", "b"]
series = [{ name = "Share", values = [62.5, 37.5] }]
"""

#: a page with a chart that the toolkit did not make, taken from another deck
BROUGHT_PAGE = """
[[pages]]
kind = "import"
deck = "other.pptx"
page = 1
"""

SAMPLE = MANIFEST + TABLE_PAGE + CHART_PAGES


class _At(datetime):
    """`datetime` whose `now` is a day of the year `year` (= the clock the workbook writer stamps from)."""

    year_now = 2001

    @classmethod
    def now(cls, tz=None):
        return datetime(cls.year_now, 1, 2, 3, 4, 6, tzinfo=tz or timezone.utc)


def workbooks(deck: Path) -> list[bytes]:
    """The workbooks embedded in the deck at `deck`, in the order of their part names."""
    with zipfile.ZipFile(deck) as archive:
        return [archive.read(name) for name in sorted(archive.namelist()) if name.endswith(".xlsx")]


class TheSameManifestGivesTheSameBytes(_BuiltDeck):
    """Two builds of one manifest, years apart by the clock."""

    def build_in(self, year: int, manifest: str) -> Path:
        """Build `manifest` with every clock the build reads set in `year`."""
        moment = time.struct_time((year, 1, 2, 3, 4, 6, 0, 2, 0))
        with mock.patch("time.localtime", return_value=moment), mock.patch.object(_At, "year_now", year), \
                mock.patch("xlsxwriter.core.datetime", _At):
            return self.build(manifest)

    def test_a_rebuild_at_a_later_time_gives_the_same_file(self) -> None:
        first = hashlib.sha256(self.build_in(2001, SAMPLE).read_bytes()).hexdigest()
        second = hashlib.sha256(self.build_in(2002, SAMPLE).read_bytes()).hexdigest()
        self.assertEqual(first, second)

    def test_the_workbook_of_a_chart_opens_with_its_numbers_and_no_time(self) -> None:
        deck = self.build(SAMPLE)
        Presentation(str(deck))
        found = workbooks(deck)
        self.assertEqual(2, len(found))
        for workbook, numbers in zip(found, ((b"12.5", b"21.25"), (b"62.5", b"37.5"))):
            with zipfile.ZipFile(io.BytesIO(workbook)) as archive:
                core = archive.read("docProps/core.xml")
                sheet = archive.read("xl/worksheets/sheet1.xml")
            self.assertNotIn(b"dcterms:created", core)
            self.assertNotIn(b"dcterms:modified", core)
            for number in numbers:
                self.assertIn(b"<v>" + number + b"</v>", sheet)

    def test_a_workbook_a_page_brings_with_it_is_left_as_it_was(self) -> None:
        other = Presentation()
        data = CategoryChartData()
        data.categories = ["a"]
        data.add_series("Share", [1])
        other.slides.add_slide(other.slide_layouts[6]).shapes.add_chart(
            XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(1), Inches(1), Inches(4), Inches(3), data)
        other.save(str(self.root / "other.pptx"))

        deck = self.build(MANIFEST + BROUGHT_PAGE)

        self.assertEqual(workbooks(self.root / "other.pptx"), workbooks(deck))


if __name__ == "__main__":
    unittest.main()
