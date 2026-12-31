"""The record of every checked build (= `.deck/builds.jsonl`): what one line holds, and when none is added.

残すのは数と検査の名前だけで、頁の文は残さない。試しの build と検査を飛ばした build は数えない。書けない時は
組むのを失敗にせず 1 行言う。
"""

from __future__ import annotations

#: its decks are a page or two with no agenda page (= `tests/conftest.py`)
AGENDA_RULE_LIFTED = True

import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from pptx_agent_maker.__main__ import main  # noqa: E402
from pptx_agent_maker.project import create  # noqa: E402
from pptx_agent_maker.project.files.state_folder import STATE  # noqa: E402

#: 雛形の語を残した表紙 (= 検査 `unreplaced` が 2 つ当たる)
LEFT = '''specimen = "specimen.pptx"
out = "w1.pptx"

[[pages]]
kind = "copy"
page = 1
'''
#: 同じ表紙の語を差し替えた物 (= どの検査も当たらない)
CLEAN = LEFT + 'replace = [["案件名", "見本"], ["第 N 回 進捗報告", "第 1 回"]]\n'


class TheRecordOfCheckedBuilds(unittest.TestCase):

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = create(Path(self.tmp.name) / "project")
        self.record = self.root / STATE / "builds.jsonl"

    def _build(self, manifest: str, *flags: str) -> tuple[int, str]:
        (self.root / "w1.toml").write_text(manifest, encoding="utf-8")
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(["build", str(self.root), "w1", *flags])
        return code, out.getvalue() + err.getvalue()

    def _rows(self) -> list[dict]:
        return [json.loads(line) for line in self.record.read_text(encoding="utf-8").splitlines()]

    def test_each_checked_build_adds_a_line_of_the_checks_that_hit_and_none_that_did_not(self) -> None:
        self.assertEqual(self._build(LEFT)[0], 1)  # 検査で落ちた回も数える (= 最初の版の当たりはここに在る)
        self.assertEqual(self._build(CLEAN)[0], 0)
        first, second = self._rows()
        self.assertEqual(set(first), {"at", "manifest", "pages", "hits"})
        self.assertEqual((first["manifest"], first["pages"], first["hits"]), ("w1.toml", 1, {"unreplaced": 2}))
        self.assertEqual(second["hits"], {})
        self.assertIsNotNone(datetime.fromisoformat(first["at"]).tzinfo)
        self.assertNotIn("案件名", self.record.read_text(encoding="utf-8"))

    def test_a_trial_build_and_an_unchecked_build_are_not_counted(self) -> None:
        self._build(CLEAN, "--out", str(Path(self.tmp.name) / "try.pptx"))
        self._build(CLEAN, "--skip-checks")
        self.assertFalse(self.record.exists())

    def test_a_record_that_cannot_be_written_is_told_and_does_not_fail_the_build(self) -> None:
        self.record.mkdir(parents=True)  # 同じ名前の folder が在ると、行は足せない
        code, said = self._build(CLEAN)
        self.assertEqual(code, 0, said)
        told = [line for line in said.splitlines() if "builds.jsonl" in line]
        self.assertEqual(len(told), 1, said)
        self.assertIn("`tally` will not count it", told[0])


if __name__ == "__main__":
    unittest.main()
