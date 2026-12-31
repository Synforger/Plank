"""Edited versions kept elsewhere: a build tells of them, and `review --from` reads and takes in their edits."""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "preview" / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pptx import Presentation  # noqa: E402

from pptx_agent_maker._common.slide import read  # noqa: E402
from pptx_agent_maker.project.files.state_folder import STATE  # noqa: E402
from support.handing import ABuiltProject, reword, run  # noqa: E402


class ABuildTellsOfEditedVersions(ABuiltProject):

    def _told(self) -> list[str]:
        return [line for line in self.build().splitlines() if "--from" in line]

    def test_a_deck_saved_under_another_name_beside_it(self) -> None:
        reword(self.deck, self.root / "example-final.pptx", self.TITLE, "直した題")
        (told,) = self._told()
        self.assertIn("note: example-final.pptx", told)
        self.assertIn("task review -- example --from example-final.pptx", told)

    def test_a_deck_grown_from_a_built_one_under_any_name(self) -> None:
        reword(self.deck, self.root / "会議の版.pptx", self.TITLE, "直した題")
        (told,) = self._told()
        self.assertIn("会議の版.pptx", told)

    def test_a_deck_from_elsewhere_that_is_named_after_it(self) -> None:
        Presentation().save(str(self.root / "example (1).pptx"))
        (told,) = self._told()
        self.assertIn("note: example (1).pptx", told)

    def test_no_file_a_manifest_writes_or_takes_from(self) -> None:
        """A look, the `out` of another manifest and a deck pages are taken from stand beside the deck by design."""
        manifest = (self.root / "example.toml").read_text(encoding="utf-8")
        other = manifest.replace('specimen = "specimen.pptx"', 'specimen = "example-look.pptx"').replace(
            'out = "example.pptx"', 'out = "example-other.pptx"')
        other += '\n[[pages]]\nkind = "import"\ndeck = "example-part.pptx"\npage = 1\n'
        (self.root / "other.toml").write_text(other, encoding="utf-8")
        for name in ("example-look.pptx", "example-other.pptx", "example-part.pptx"):
            reword(self.deck, self.root / name, self.TITLE, "別の中身")
        self.assertEqual(self._told(), [])

    def test_a_handed_copy_that_was_changed(self) -> None:
        copy = self.hand()
        self.assertEqual(self._told(), [], "a copy as it was handed out is nothing to tell")
        reword(copy, copy, self.TITLE, "直した題")
        (told,) = self._told()
        self.assertIn(f"{copy} was changed after it was handed out", told)

    def test_nothing_of_a_deck_from_elsewhere_under_another_name(self) -> None:
        shutil.copy(self.root / "specimen.pptx", self.root / "someone-else.pptx")
        (self.root / "broken.pptx").write_bytes(b"not a deck")
        self.assertEqual(self._told(), [])

    def test_nothing_of_a_copy_as_it_was_handed_out_wherever_it_lands(self) -> None:
        copy = self.hand()
        shutil.copy(copy, self.root / "example-sent.pptx")
        self.assertEqual(self._told(), [])

    def test_a_changed_copy_that_stands_beside_the_deck_is_told_once(self) -> None:
        copy = self.hand(self.root)
        reword(copy, copy, self.TITLE, "直した題")
        (told,) = self._told()
        self.assertIn("was changed after it was handed out", told)

    def test_what_cannot_be_looked_for_does_not_stop_the_build(self) -> None:
        (self.root / STATE / "handed.json").write_text("{", encoding="utf-8")
        self.assertIn("edited versions of example.pptx were not looked for", self.build())


class ReadingAnEditFromElsewhere(ABuiltProject):

    def _apply(self, source: Path) -> tuple[int, str]:
        return run("review", str(self.root), "example", "--from", str(source), "--apply")

    def _manifest(self) -> str:
        return (self.root / "example.toml").read_text(encoding="utf-8")

    def _edited_copy(self, title: str = "直した題") -> Path:
        copy = self.hand()
        reword(copy, copy, self.TITLE, title)
        return copy

    def test_the_edit_is_shown_and_the_folder_of_the_file_is_left_as_it_was(self) -> None:
        copy = self._edited_copy()
        code, said = run("review", str(self.root), "example", "--from", str(copy))
        self.assertEqual(code, 0, said)
        self.assertIn("直した題", said)
        self.assertEqual([p.name for p in self.outside.iterdir()], [copy.name])

    def test_a_taken_edit_goes_into_the_manifest_and_is_not_told_again(self) -> None:
        copy = self._edited_copy()
        deck = self.deck.read_bytes()
        code, said = self._apply(copy)
        self.assertEqual(code, 0, said)
        self.assertIn('title = "直した題"', self._manifest())
        self.assertEqual(self.deck.read_bytes(), deck)
        self.assertEqual([p.name for p in self.outside.iterdir()], [copy.name])
        self.assertNotIn("--from", self.build())
        self.assertIn("直した題", [text for page in read(self.deck) for text in page.texts()])
        code, said = self._apply(copy)
        self.assertEqual(code, 1)
        self.assertIn("already been taken in", said)

    def test_a_deck_saved_under_another_name_is_taken_in(self) -> None:
        final = self.root / "example-final.pptx"
        reword(self.deck, final, self.TITLE, "直した題")
        code, said = self._apply(final)
        self.assertEqual(code, 0, said)
        self.assertIn('title = "直した題"', self._manifest())
        self.assertNotIn("--from", self.build())

    def _mark(self, source: Path, *more: str) -> tuple[int, str]:
        return run("review", str(self.root), "example", "--from", str(source), "--taken", *more)

    def test_an_edit_written_in_by_hand_is_marked_and_told_again_only_when_edited_again(self) -> None:
        copy = self._edited_copy()
        final = self.root / "example-final.pptx"
        reword(self.deck, final, self.TITLE, "別名で直した題")
        manifest, deck = self._manifest(), self.deck.read_bytes()
        for source in (copy, final):
            code, said = self._mark(source)
            self.assertEqual(code, 0, said)
            self.assertIn(f"marked {source.name} as taken in", said)
        self.assertEqual((self._manifest(), self.deck.read_bytes()), (manifest, deck))
        self.assertEqual([p.name for p in self.outside.iterdir()], [copy.name])
        self.assertNotIn("--from", self.build())
        reword(copy, copy, "直した題", "もう一度直した題")
        reword(final, final, "別名で直した題", "もう一度直した題")
        told = self.build()
        self.assertIn(f"{copy} was changed", told)
        self.assertIn("note: example-final.pptx", told)

    def test_marking_needs_a_file_and_does_not_go_with_apply(self) -> None:
        copy = self._edited_copy()
        manifest = self._manifest()
        for code, said in (self._mark(copy, "--apply"), run("review", str(self.root), "example", "--taken")):
            self.assertEqual(code, 1, said)
            self.assertIn("with --from and without --apply", said)
        self.assertEqual(self._manifest(), manifest)
        self.assertIn("was changed", self.build())

    def test_only_an_edit_that_is_still_to_be_taken_in_is_marked(self) -> None:
        copy = self.hand()
        code, said = self._mark(copy)
        self.assertEqual(code, 1, said)
        self.assertIn("nothing to take in", said)
        reword(copy, copy, self.TITLE, "直した題")
        self.assertEqual(self._mark(copy)[0], 0)
        code, said = self._mark(copy)
        self.assertEqual(code, 1, said)
        self.assertIn("already been taken in", said)

    def test_the_deck_itself_is_not_marked(self) -> None:
        """⚠ A mark would not let the next build pass: it stops on the deck while it holds a hand edit."""
        reword(self.deck, self.deck, self.TITLE, "手で直した題")
        code, said = self._mark(self.deck)
        self.assertEqual(code, 1, said)
        self.assertIn("the deck itself", said)

    def test_an_unchanged_copy_has_nothing_to_take_in(self) -> None:
        code, said = self._apply(self.hand())
        self.assertEqual(code, 1)
        self.assertIn("nothing to take in", said)

    def test_after_the_deck_was_built_again_an_old_copy_is_shown_but_not_taken_in(self) -> None:
        """⚠ Taking it in would put the words of before the rebuild back on the pages that were edited."""
        copy = self.hand()
        reword(copy, copy, "目次", "もくじ")
        self.retitle("組み直した題")
        before = self._manifest()
        code, said = self._apply(copy)
        self.assertEqual(code, 1, said)
        self.assertIn("built again", said)
        self.assertIn("--taken", said)
        self.assertEqual(self._manifest(), before)
        code, said = run("review", str(self.root), "example", "--from", str(copy))
        self.assertEqual(code, 0, said)
        self.assertIn("もくじ", said)
        self.assertNotIn("組み直した題", said, "the copy is compared with what was handed out, not with the new build")

    def test_an_old_copy_cannot_take_back_what_a_rebuild_changed_on_the_same_page(self) -> None:
        """⚠ A moved shape takes the page in as it was edited, and that page would carry the earlier title."""
        copy = self.hand()
        deck = Presentation(str(copy))
        next(shape for shape in deck.slides[2].shapes if shape.has_text_frame).left += 91440
        deck.save(str(copy))
        self.retitle("組み直した題")
        before = self._manifest()
        code, said = self._apply(copy)
        self.assertEqual(code, 1, said)
        self.assertEqual(self._manifest(), before)

    def test_a_copy_sent_back_under_its_name_is_compared_with_what_was_handed_out(self) -> None:
        copy = self.hand()
        back = self.tmp / "back" / copy.name
        back.parent.mkdir()
        reword(copy, back, "目次", "もくじ")
        self.retitle("組み直した題")
        code, said = run("review", str(self.root), "example", "--from", str(back))
        self.assertEqual(code, 0, said)
        self.assertNotIn("組み直した題", said)

    def test_a_copy_whose_content_is_no_longer_kept_is_not_taken_in_after_a_rebuild(self) -> None:
        copy = self._edited_copy()
        for _ in range(3):
            self.hand()
        self.retitle("組み直した題")
        code, said = self._apply(copy)
        self.assertEqual(code, 1, said)
        self.assertIn("built again", said)

    def test_a_copy_of_another_deck_is_refused(self) -> None:
        manifest = self.root / "other.toml"
        manifest.write_text(self._manifest().replace('out = "example.pptx"', 'out = "other.pptx"\nassets = "example"'),
                            encoding="utf-8")
        self.assertEqual(run("build", str(self.root), "other", "--skip-checks")[0], 0)
        copy = self._edited_copy()
        code, said = run("review", str(self.root), "other", "--from", str(copy))
        self.assertEqual(code, 1, said)
        self.assertIn("is a copy of example.pptx", said)
