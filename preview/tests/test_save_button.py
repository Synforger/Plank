"""The save button: what it is for the deck on screen, and that it follows the deck, what is handed over and the window.

pytest runs it. The decision runs in node; the page runs in a headless Chrome (skipped where there is none, or no
node) with a real server, an editor that records its copies beside the decks, and pictures that are not drawn.
"""

from __future__ import annotations

import http.server
import json
import shutil
import subprocess
import threading
from collections.abc import Iterator
from pathlib import Path

import pytest

import pptx_live_preview
from handed_editor import HandedEditor
from pptx_live_preview import state as st
from pptx_live_preview.render import Rasterized
from pptx_live_preview.server import QuietThreadingHTTPServer, make_handler

NODE = shutil.which("node")
SAVE_DECK = Path(pptx_live_preview.__file__).parent / "assets" / "save_deck.js"
DRIVER = Path(__file__).parent / "chrome_frames.mjs"
CHROME = next((path for path in (
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    shutil.which("google-chrome"), shutil.which("chromium")) if path and Path(path).is_file()), None)
TIMEOUT_S = 20
DRIVER_TIMEOUT_S = 90

RUNNER = """
const vm = require('vm');
const fs = require('fs');
const context = vm.createContext({});
vm.runInContext(fs.readFileSync(process.argv[1], 'utf8'), context);
const state = (detail, active, shared) => vm.runInContext('saveState', context)(detail, active, shared);
process.stdout.write(JSON.stringify((function () { %s })()));
"""

OWN = "/"
SHOWN = "/?only=m"
# The button and its note, as a person sees them
BUTTON = ("JSON.stringify({button: !$('saveBtn').hidden, ready: !$('saveBtn').disabled, "
          "note: !$('saveNote').hidden})")
CAN_SAVE = {"button": True, "ready": True, "note": False}
NOT_PLACED = {"button": True, "ready": False, "note": True}


def run_scenario(body: str):
    """Runs `body` (JavaScript that returns a value) beside save_deck.js and returns what it returned."""
    done = subprocess.run([NODE, "-e", RUNNER % body, str(SAVE_DECK)],
                          capture_output=True, text=True, timeout=TIMEOUT_S, check=True)
    return json.loads(done.stdout)


@pytest.mark.skipif(NODE is None, reason="node is needed")
def test_the_button_can_be_pressed_only_for_the_deck_on_screen_that_has_a_copy() -> None:
    seen = run_scenario("""
      return [state({name: 'a', handed: true}, 'a', true), state({name: 'a', handed: false}, 'a', true),
              state({name: 'a'}, 'a', true), state({name: 'a', handed: true}, 'b', true),
              state(null, 'a', true), state(null, null, true)];
    """)
    off = {"isShown": True, "isReady": False, "isMissing": False}
    missing = {"isShown": True, "isReady": False, "isMissing": True}
    assert seen == [{"isShown": True, "isReady": True, "isMissing": False}, missing, missing, off, off, off]


@pytest.mark.skipif(NODE is None, reason="node is needed")
def test_a_window_held_to_one_project_has_neither_button_nor_note() -> None:
    seen = run_scenario("""
      return [state({name: 'a', handed: true}, 'a', false), state({name: 'a', handed: false}, 'a', false)];
    """)
    assert [(one["isShown"], one["isMissing"]) for one in seen] == [(False, False), (False, False)]


def _fake_render(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_to_pdf(pptx, work_dir, profile):
        work_dir.mkdir(parents=True, exist_ok=True)
        pdf = work_dir / "d.pdf"
        pdf.write_bytes(pptx.read_bytes())
        return pdf

    def fake_rasterize(pdf, work_dir, dpi):
        page, thumb = work_dir / "page.jpg", work_dir / "thumb.jpg"
        page.write_bytes(pdf.read_bytes())
        thumb.write_bytes(b"small " + pdf.read_bytes())
        return Rasterized(pages=[page], thumbs=[thumb])

    monkeypatch.setattr(st, "to_pdf", fake_to_pdf)
    monkeypatch.setattr(st, "rasterize", fake_rasterize)
    monkeypatch.setattr(st.notes_mod, "extract", lambda p: [])


class Scene:
    """The preview of two projects, the first of two decks with one copy handed over, and the page of its frames."""

    def __init__(self, folder: Path) -> None:
        self.editor = HandedEditor()
        folder, other = folder / "m", folder / "n"
        folder.mkdir()
        other.mkdir()
        (other / "plan.pptx").write_bytes(b"plan")
        self.talk, self.draft = folder / "talk.pptx", folder / "draft.pptx"
        self.talk.write_bytes(b"talk")
        self.draft.write_bytes(b"draft")
        self.placed = folder.parent.parent / "placed"
        self.editor.hand(self.draft, self.placed / "draft.pptx")
        self.decks = st.Switchboard({"m": st.DeckSet(folder), "n": st.DeckSet(other)}, first="m")
        self.decks.get("m").rescan_and_rerender(force=True)
        self.preview = QuietThreadingHTTPServer(("127.0.0.1", 0), make_handler(self.decks, self.editor))
        threading.Thread(target=self.preview.serve_forever, args=(0.02,), daemon=True).start()
        threading.Thread(target=st.watch, args=(self.decks, 0.1), daemon=True).start()
        self.controls = {
            "hand-talk": lambda: self.editor.hand(self.talk, self.placed / "talk.pptx"),
            "build-talk-again": lambda: self.talk.write_bytes(b"talk, built again"),
        }
        self.holder = self._holder(f"http://localhost:{self.preview.server_address[1]}")
        self.page = f"http://localhost:{self.holder.server_address[1]}"

    def _holder(self, preview: str) -> http.server.ThreadingHTTPServer:
        controls = self.controls
        html = "".join(f'<iframe src="{preview}{address}" style="width:45vw;height:90vh"></iframe>'
                       for address in (OWN, SHOWN))

        class Page(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):  # noqa: N802
                name = self.path.removeprefix("/control/")
                if self.path.startswith("/control/") and name in controls:
                    controls[name]()
                    body = b"done"
                else:
                    body = html.encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        holder = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Page)
        threading.Thread(target=holder.serve_forever, args=(0.02,), daemon=True).start()
        return holder

    def control(self, name: str) -> dict:
        return {"do": "get", "url": f"{self.page}/control/{name}"}

    def run(self, tmp_path: Path, steps: list[dict]) -> dict:
        scenario = tmp_path / "scenario.json"
        scenario.write_text(json.dumps({"page": self.page, "steps": steps}))
        done = subprocess.run([NODE, str(DRIVER), CHROME, str(scenario)], capture_output=True, text=True,
                              timeout=DRIVER_TIMEOUT_S, check=False)
        assert done.returncode == 0, done.stderr[-2000:]
        result = json.loads(done.stdout)
        assert result["failed"] is None, result["failed"]
        return {name: json.loads(value) for name, value in result["kept"].items()}

    def close(self) -> None:
        self.preview.shutdown()
        self.holder.shutdown()
        self.decks.close()


@pytest.fixture
def scene(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Scene]:
    _fake_render(monkeypatch)
    folder = tmp_path / "decks"
    folder.mkdir()
    made = Scene(folder)
    yield made
    made.close()


def _read(frame: str, deck: str) -> dict:
    return {"do": "until", "frame": frame,
            "js": f"typeof S !== 'undefined' && S.active === '{deck}' && !!S.details.{deck}"}


def _choose(frame: str, deck: str) -> list[dict]:
    return [{"do": "until", "frame": frame, "js": "typeof S !== 'undefined' && S.active !== null"},
            {"do": "eval", "frame": frame, "js": f"selectDeck('{deck}')"}, _read(frame, deck)]


def _look(name: str, frame: str = OWN) -> dict:
    return {"do": "state", "frame": frame, "js": BUTTON, "as": name}


@pytest.mark.skipif(NODE is None or CHROME is None, reason="node and Chrome are needed")
# A Chrome is started and the page waited for between the steps: longer than the repository's 12 s of one test
@pytest.mark.timeout(60)
def test_the_button_follows_the_deck_what_is_handed_over_and_the_window(scene: Scene, tmp_path: Path) -> None:
    pressed = ("(() => { let sent = null; HTMLAnchorElement.prototype.click = function () "
               "{ sent = this.getAttribute('href'); }; $('saveBtn').click(); return JSON.stringify(sent); })()")
    seen = scene.run(tmp_path, [
        *_choose(OWN, "talk"),
        _look("not_placed"),
        scene.control("hand-talk"),
        {"do": "until", "frame": OWN, "js": "!$('saveBtn').disabled"},
        _look("placed_while_open"),
        {"do": "state", "frame": OWN, "js": pressed, "as": "pressed"},
        scene.control("build-talk-again"),
        {"do": "until", "frame": OWN, "js": "$('saveBtn').disabled && !$('saveNote').hidden"},
        _look("built_again"),
        *_choose(OWN, "draft"),
        _look("the_other_deck"),
        # Another project, read in the same step as the choice
        {"do": "state", "frame": OWN, "as": "while_changing_project",
         "js": "(() => { const field = $('projectSelect'); field.value = 'n'; field.onchange(); return " + BUTTON
               + "; })()"},
        _read(OWN, "plan"),
        _look("another_project"),
        {"do": "state", "frame": OWN, "as": "back", "js": "(() => { const field = $('projectSelect'); "
         "field.value = 'm'; field.onchange(); return " + BUTTON + "; })()"},
        _read(OWN, "draft"),
        # Read in the same step as the choice, before the deck chosen has been read
        {"do": "eval", "frame": OWN, "js": "delete S.details.talk"},
        {"do": "state", "frame": OWN, "as": "while_choosing",
         "js": "(() => { selectDeck('talk'); return " + BUTTON + "; })()"},
        *_choose(SHOWN, "draft"),
        _look("shown_to_others", SHOWN),
    ])
    assert seen["not_placed"] == NOT_PLACED
    assert seen["placed_while_open"] == CAN_SAVE
    assert seen["pressed"] == "/api/decks/talk/handed?p=m"  # the copy of the window's project, not of another's
    assert seen["built_again"] == NOT_PLACED
    assert seen["the_other_deck"] == CAN_SAVE
    assert seen["while_changing_project"] == {"button": True, "ready": False, "note": False}
    assert seen["another_project"] == NOT_PLACED
    assert seen["while_choosing"] == {"button": True, "ready": False, "note": False}
    assert seen["shown_to_others"] == {"button": False, "ready": True, "note": False}
