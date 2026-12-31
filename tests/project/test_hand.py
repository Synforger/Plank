"""`hand`: the copy of a deck that goes to someone else, and what is recorded about it."""

from __future__ import annotations

import hashlib
import json
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "preview" / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pptx import Presentation  # noqa: E402

from pptx_agent_maker.project.commands.preview_editor import PreviewEditor  # noqa: E402
from pptx_agent_maker.project.files.state_folder import STATE  # noqa: E402
from support.handing import ABuiltProject, reword, run  # noqa: E402


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class HandingADeckOut(ABuiltProject):

    def _records(self) -> list[dict]:
        record = self.root / STATE / "handed.json"
        return json.loads(record.read_text(encoding="utf-8"))["copies"] if record.is_file() else []

    def test_the_copy_is_named_by_the_day_and_replaces_nothing(self) -> None:
        today = f"{datetime.now():%Y%m%d}"
        (self.outside / f"example-{today}.pptx").write_bytes(b"someone else's")
        first, second = self.hand(), self.hand()
        self.assertEqual([first.name, second.name], [f"example-{today}-2.pptx", f"example-{today}-3.pptx"])
        self.assertEqual((self.outside / f"example-{today}.pptx").read_bytes(), b"someone else's")

    def test_a_name_handed_into_one_folder_is_not_used_again_for_another(self) -> None:
        """⚠ The kept content is filed under the copy's name, so two copies of one name would share it."""
        other = self.tmp / "other"
        other.mkdir()
        self.assertNotEqual(self.hand().name, self.hand(other).name)

    def test_the_copy_names_the_project_s_author(self) -> None:
        settings = self.root / "workspace.toml"
        settings.write_text(settings.read_text(encoding="utf-8") + '\n[properties]\nauthor = "A Writer"\n',
                            encoding="utf-8")
        self.build()
        self.assertEqual(Presentation(str(self.hand())).core_properties.author, "A Writer")

    def test_the_record_holds_the_content_that_was_put(self) -> None:
        copy = self.hand()
        (record,) = self._records()
        self.assertEqual((record["deck"], record["copy"]), ("example.pptx", str(copy)))
        self.assertEqual((record["sha256"], record["deck_sha256"]), (sha256(copy), sha256(self.deck)))
        self.assertEqual((self.root / STATE / "handed" / copy.name).read_bytes(), copy.read_bytes())

    def test_the_content_of_the_newest_three_copies_of_a_deck_is_kept(self) -> None:
        names = [self.hand().name for _ in range(4)]
        self.assertEqual(sorted(p.name for p in (self.root / STATE / "handed").iterdir()), sorted(names[1:]))
        self.assertEqual(len(self._records()), 4, "the rows stay, so an old copy that is edited is still noticed")

    def test_a_deck_edited_by_hand_is_not_handed_out(self) -> None:
        reword(self.deck, self.deck, self.TITLE, "手で直した題")
        code, said = run("hand", str(self.root), "example", "--to", str(self.outside))
        self.assertEqual(code, 1, said)
        self.assertIn("task review -- example --apply", said)
        self.assertEqual((list(self.outside.iterdir()), self._records()), ([], []))

    def _place_with(self, body: str) -> Path:
        """Give this machine a command that places copies; return the file its arguments are written to."""
        said = self.tmp / "arguments.json"
        command = self.tmp / "put"
        command.write_text(f"#!{sys.executable}\nimport json, shutil, sys\n"
                           f"json.dump(sys.argv[1:], open({str(said)!r}, 'w'))\n{body}\n", encoding="utf-8")
        command.chmod(0o755)
        (self.settings / "hand.toml").write_text(f'place = "{command}"\n', encoding="utf-8")
        return said

    def test_the_machine_s_command_places_the_copy(self) -> None:
        arguments = self._place_with("shutil.copy(sys.argv[1], sys.argv[2])")
        folder = self.tmp / "a folder; with spaces"
        folder.mkdir()
        copy = self.hand(folder)
        file, to = json.loads(arguments.read_text())
        self.assertEqual((Path(file).name, to), (copy.name, str(folder)))
        self.assertEqual(self._records()[0]["sha256"], sha256(copy), "the content was changed after it was placed")

    def test_a_command_that_fails_shows_why_and_nothing_is_recorded(self) -> None:
        self._place_with("sys.exit('the shelf is full')")
        code, said = run("hand", str(self.root), "example", "--to", str(self.outside))
        self.assertEqual(code, 1, said)
        self.assertIn("the shelf is full", said)
        self.assertEqual(self._records(), [])

    def test_the_preview_is_given_the_newest_copy_of_the_deck_as_it_stands(self) -> None:
        editor = PreviewEditor(lambda *_: {})
        self.assertIsNone(editor.handed(self.deck))
        self.hand()
        newest = self.hand()
        self.assertEqual(editor.handed(self.deck), newest)

    def test_the_preview_is_given_no_copy_that_is_gone_or_changed(self) -> None:
        editor = PreviewEditor(lambda *_: {})
        copy = self.hand()
        reword(copy, copy, self.TITLE, "直した題")
        self.assertIsNone(editor.handed(self.deck))
        copy.unlink()
        self.assertIsNone(editor.handed(self.deck))

    def test_the_preview_is_given_no_copy_of_an_earlier_build(self) -> None:
        self.hand()
        self.retitle("組み直した題")
        self.assertIsNone(PreviewEditor(lambda *_: {}).handed(self.deck))
