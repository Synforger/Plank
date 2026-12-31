"""`tally`: what the two records of a project count to, and what is said where there is no record.

数えるのは、組んで検査した回の記録と、人の直しを取り込んだ記録。記録の無い所は 0 にせず無いと言い、manifest の
名前は頼まれた時だけ出す。
"""

from __future__ import annotations

#: its decks are a page or two with no agenda page (= `tests/conftest.py`)
AGENDA_RULE_LIFTED = True

import io
import json
import sys
import tempfile
import unicodedata
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from pptx import Presentation

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from pptx_agent_maker.__main__ import main  # noqa: E402
from pptx_agent_maker.project import create  # noqa: E402
from pptx_agent_maker.project.commands.scaffold import TEMPLATE  # noqa: E402
from pptx_agent_maker.project.commands.tally import NOT_COUNTED, count, render  # noqa: E402
from pptx_agent_maker.project.files.state_folder import STATE  # noqa: E402

LEFT = '''specimen = "specimen.pptx"
out = "w1.pptx"

[[pages]]
kind = "copy"
page = 1
'''


def _built(at: int, manifest: str, **hits: int) -> dict:
    return {"at": f"2026-01-01T00:00:{at:02d}+00:00", "manifest": manifest, "pages": 3, "hits": hits}


def _taken(at: int, manifest: str, how: str) -> dict:
    return {"at": f"2026-01-01T00:00:{at:02d}+00:00", "manifest": manifest, "after": f"_edits/{at}.pptx", "how": how}


class Counting(unittest.TestCase):

    def test_a_deck_holds_its_first_and_last_build_and_is_numbered_in_the_order_it_appeared(self) -> None:
        built = [_built(5, "b.toml", long_card=1), _built(6, "a.toml", loose_picture=4),
                 _built(7, "a.toml", loose_picture=9), _built(8, "a.toml", loose_picture=1)]
        result = count(built, [_taken(1, "c.toml", "kept")], names=True)
        self.assertEqual([(d["deck"], d["manifest"]) for d in result["decks"]],
                         [(1, "c.toml"), (2, "b.toml"), (3, "a.toml")])
        a = result["decks"][2]
        self.assertEqual((a["builds"], a["first"], a["last"]), (3, {"loose_picture": 4}, {"loose_picture": 1}))

    def test_a_check_counts_what_went_and_what_came_deck_by_deck(self) -> None:
        built = [_built(1, "a.toml", loose_picture=4), _built(2, "a.toml"),
                 _built(3, "b.toml"), _built(4, "b.toml", loose_picture=3)]
        self.assertEqual(count(built, [])["checks"], {"loose_picture": {"first": 4, "last": 3, "fewer": 4, "more": 3}})

    def test_the_pages_of_the_edits_taken_in_are_counted_by_what_became_of_them(self) -> None:
        hows = ["kept", "kept", "words", "pictures", "edited", "added", "removed"]
        taken = [_taken(1, "a.toml", how) for how in hows] + [_taken(2, "a.toml", "kept")]
        deck = count([], taken)["decks"][0]
        self.assertEqual(deck["takes"], 2)
        self.assertEqual(deck["pages"], {"kept": 3, "changed": 3, "added": 1, "removed": 1})

    def test_one_manifest_written_in_two_unicode_forms_is_one_deck(self) -> None:
        name = "ポンプ.toml"
        result = count([_built(1, unicodedata.normalize("NFD", name))], [_taken(2, name, "kept")])
        self.assertEqual(len(result["decks"]), 1)

    def test_what_has_no_record_is_said_to_have_none_and_is_not_0(self) -> None:
        without_builds = count([], [_taken(1, "a.toml", "kept")])
        self.assertIsNone(without_builds["decks"][0]["builds"])
        self.assertIsNone(without_builds["checks"])
        self.assertIn("builds             not recorded", render(without_builds))
        self.assertIn("checks: no build recorded", render(without_builds))
        without_takes = count([_built(1, "a.toml")], [])
        self.assertIsNone(without_takes["decks"][0]["takes"])
        self.assertIsNone(without_takes["decks"][0]["pages"])
        self.assertIn("hand edits taken   none recorded", render(without_takes))

    def test_the_output_ends_by_saying_what_cannot_be_counted(self) -> None:
        self.assertEqual(render(count([], [])).splitlines()[-1], NOT_COUNTED)
        self.assertEqual(render(count([_built(1, "a.toml")], [])).splitlines()[-1], NOT_COUNTED)


class TheCommand(unittest.TestCase):

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = create(Path(self.tmp.name) / "project")
        (self.root / "w1.toml").write_text(LEFT, encoding="utf-8")

    def _run(self, *argv: str) -> tuple[int, str]:
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(list(argv))
        return code, out.getvalue()

    def _tally(self, *flags: str) -> str:
        code, said = self._run("tally", str(self.root), *flags)
        self.assertEqual(code, 0, said)
        return said

    def test_a_project_with_no_record_is_told_so(self) -> None:
        said = self._tally()
        self.assertIn("no record yet", said)
        self.assertNotIn("deck 1", said)
        result = json.loads(self._tally("--json"))
        self.assertEqual((result["decks"], result["checks"]), ([], None))

    def test_builds_and_an_edit_taken_in_are_counted_from_the_records_they_leave(self) -> None:
        self._run("build", str(self.root), "w1")
        deck = Presentation(str(self.root / "w1.pptx"))
        run = next(run for shape in deck.slides[0].shapes if shape.has_text_frame
                   for paragraph in shape.text_frame.paragraphs for run in paragraph.runs if run.text == "案件名")
        run.text = "見本"
        deck.save(str(self.root / "w1.pptx"))
        self.assertEqual(self._run("review", str(self.root), "w1.pptx", "--apply")[0], 0)
        self._run("build", str(self.root), "w1")
        result = json.loads(self._tally("--json"))
        self.assertEqual(result["decks"], [{
            "deck": 1, "builds": 2, "first": {"unreplaced": 2}, "last": {"unreplaced": 1},
            "takes": 1, "pages": {"kept": 0, "changed": 1, "added": 0, "removed": 0}}])
        self.assertEqual(result["not_counted"], NOT_COUNTED)

    def test_a_manifest_is_named_only_when_asked(self) -> None:
        self._run("build", str(self.root), "w1")
        for flags in ((), ("--json",)):
            self.assertNotIn("w1", self._tally(*flags))
        self.assertIn("deck 1  (w1.toml)", self._tally("--names"))

    def test_a_line_that_cannot_be_read_is_told_and_the_rest_is_counted(self) -> None:
        self._run("build", str(self.root), "w1")
        with (self.root / STATE / "builds.jsonl").open("a", encoding="utf-8") as record:
            record.write('{"at": "2026-\n{"at": "2026-01-01T00:00:00+00:00"}\n')
        said = self._tally()
        self.assertIn("builds             1", said)
        self.assertIn("2 line(s) of the record could not be read", said)

    def test_the_tasks_of_a_project_reach_the_command(self) -> None:
        self.assertIn("'{{.MAKER}} tally . {{.CLI_ARGS}}'", (TEMPLATE / "Taskfile.yml").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
