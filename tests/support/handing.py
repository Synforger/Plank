"""One built project for the tests of handing a deck out and taking an edited version back.

The project is `init`'s own, with its example built once; each test works in a copy of it, with this machine's
settings pointed at an empty folder of its own.
"""

from __future__ import annotations

import io
import os
import shutil
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from pptx import Presentation

from pptx_agent_maker.__main__ import main
from pptx_agent_maker.project import create


def run(*argv: str) -> tuple[int, str]:
    """A command of the toolkit: its exit code and all it printed."""
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = main(list(argv))
    return code, out.getvalue() + err.getvalue()


def reword(source: Path, target: Path, old: str, new: str) -> None:
    """Save `source` as `target` with one run of text changed, as a person in PowerPoint would."""
    deck = Presentation(str(source))
    for slide in deck.slides:
        for shape in slide.shapes:
            if shape.has_text_frame:
                for paragraph in shape.text_frame.paragraphs:
                    for text_run in paragraph.runs:
                        if text_run.text == old:
                            text_run.text = new
                            deck.save(str(target))
                            return
    raise AssertionError(f"{old!r} is not on the deck")


class ABuiltProject(unittest.TestCase):
    """`self.root` holds `example.toml` and the deck it builds; `self.outside` is a folder to hand copies into."""

    #: a title of the example's own pages
    TITLE = "型を選べば、頁の割り方は決まっている"

    @classmethod
    def setUpClass(cls) -> None:
        cls.built = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.built.cleanup)
        cls.template = create(Path(cls.built.name) / "project")
        code, said = run("build", str(cls.template), "example", "--skip-checks")
        assert code == 0, said

    def setUp(self) -> None:
        held = tempfile.TemporaryDirectory()
        self.addCleanup(held.cleanup)
        self.tmp = Path(held.name).resolve()
        self.root = self.tmp / "project"
        shutil.copytree(self.template, self.root)
        self.deck = self.root / "example.pptx"
        self.outside = self.tmp / "outside"
        self.outside.mkdir()
        self.settings = self.tmp / "platform" / "config" / "pptx-agent-maker"
        self.settings.mkdir(parents=True)
        machine = mock.patch.dict(os.environ, {"AGENT_PLATFORM_ROOT": str(self.tmp / "platform")})
        machine.start()
        self.addCleanup(machine.stop)

    def build(self) -> str:
        code, said = run("build", str(self.root), "example", "--skip-checks")
        self.assertEqual(code, 0, said)
        return said

    def hand(self, to: Path | None = None) -> Path:
        """Hand the example deck out and return the copy."""
        code, said = run("hand", str(self.root), "example", "--to", str(to or self.outside))
        self.assertEqual(code, 0, said)
        return Path(said.strip().splitlines()[-1].removeprefix("handed out "))

    def retitle(self, title: str) -> None:
        """Change the title in the manifest, as the next round of work on the deck does, and build it."""
        manifest = self.root / "example.toml"
        manifest.write_text(manifest.read_text(encoding="utf-8").replace(self.TITLE, title), encoding="utf-8")
        self.build()
