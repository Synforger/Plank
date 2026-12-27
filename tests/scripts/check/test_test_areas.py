"""The areas that decide which tests a change runs (= `.tooling/repo/test-areas.txt` and `test-select.txt`).

どの区分にも入らない試験は、選ばれる事も、約束の表に載っているかを見られる事も無い。ここは、試験の file が
どれも 1 つの区分に入る事と、src の区分を 1 つ触ると、その区分の試験だけが選ばれる事を見る。
"""

from __future__ import annotations

import collections
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / ".tooling" / "runners"))

import select_rules  # noqa: E402
import select_tests  # noqa: E402

#: src の区分のうち、同じ名前の試験の folder を持つ物
OWN_FOLDER = ("checks", "compare", "deck", "layout", "project", "review")


class TheAreasOfTheTests(unittest.TestCase):

    def setUp(self) -> None:
        self.areas, findings = select_tests.read_areas(REPO)
        self.assertEqual([], findings)
        self.declaration, findings = select_tests.read_declaration(REPO)
        self.assertEqual([], findings)

    def test_every_test_file_is_in_one_area(self) -> None:
        held = collections.Counter(path for area in self.areas for path in area.files)
        there = {path.relative_to(REPO).as_posix() for tests in ("tests", "preview/tests")
                 for path in (REPO / tests).rglob("test_*.py")}
        self.assertEqual([], sorted(there - set(held)), "in no area, so never selected: add its folder to test-areas.txt")
        self.assertEqual([], sorted(path for path, count in held.items() if count > 1))

    def test_a_change_of_one_package_runs_the_tests_of_that_package(self) -> None:
        for package in OWN_FOLDER:
            with self.subTest(package):
                chosen = select_rules.choose((f"src/pptx_agent_maker/{package}/a_file.py",), tuple(self.areas),
                                             self.declaration)
                self.assertEqual((f"tests/{package}/contracts.txt",), chosen.area_names)


if __name__ == "__main__":
    unittest.main()
