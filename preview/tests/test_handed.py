"""Saving the copy of a deck that was placed for handing over, asked of a real server over HTTP.

pytest runs it. The editor is one that records its copies beside the decks, as a builder does.
"""

from __future__ import annotations

import http.client
import json
import os
import threading
import tracemalloc
import urllib.parse
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from handed_editor import HandedEditor
from pptx_live_preview import state as st
from pptx_live_preview.server import QuietThreadingHTTPServer, make_handler

WAIT_S = 5.0
SERVER_POLL_S = 0.02
HANDED = "/api/decks/talk/handed"

Ask = Callable[..., tuple[int, bytes, dict[str, str]]]


@pytest.fixture
def decks(tmp_path: Path) -> st.DeckSet:
    folder = tmp_path / "decks"
    folder.mkdir()
    for file_name in ("talk.pptx", "photos.album"):
        (folder / file_name).write_bytes(b"the deck as built")
    found = st.DeckSet(folder)
    for path in found._discover():
        found.decks[path.stem] = st.DeckState(path)
    return found


@pytest.fixture
def talk(decks: st.DeckSet) -> Path:
    return decks.decks["talk"].pptx


@pytest.fixture
def placed(tmp_path: Path) -> Path:
    """Where copies are handed over to."""
    return tmp_path / "placed"


@pytest.fixture
def editor() -> HandedEditor:
    return HandedEditor()


@pytest.fixture
def serve() -> Iterator[Callable[..., Ask]]:
    servers: list[QuietThreadingHTTPServer] = []

    def start(decks: st.DeckSet, editor: object | None) -> Ask:
        server = QuietThreadingHTTPServer(("127.0.0.1", 0), make_handler(decks, editor))
        servers.append(server)
        threading.Thread(target=server.serve_forever, args=(SERVER_POLL_S,), daemon=True).start()
        port = server.server_address[1]

        def send(path: str, *headers: tuple[str, str]) -> tuple[int, bytes, dict[str, str]]:
            connection = http.client.HTTPConnection("127.0.0.1", port, timeout=WAIT_S)
            connection.request("GET", path, headers=dict(headers))
            answer = connection.getresponse()
            found = answer.status, answer.read(), dict(answer.getheaders())
            connection.close()
            return found

        send.port = port
        return send

    yield start
    for server in servers:
        server.shutdown()
        server.server_close()


@pytest.fixture
def ask(serve: Callable[..., Ask], decks: st.DeckSet, editor: HandedEditor) -> Ask:
    return serve(decks, editor)


def is_handed(ask: Ask, name: str = "talk") -> bool:
    return json.loads(ask(f"/api/decks/{name}")[1])["handed"]


def later(path: Path) -> None:
    """Give `path` a later time of writing, so a change of the same size is told apart on any clock."""
    stamp = path.stat().st_mtime_ns + 1_000_000_000
    os.utime(path, ns=(stamp, stamp))


def test_the_page_carries_the_button_and_its_script(ask: Ask) -> None:
    page = ask("/")[1]
    assert b'id="saveBtn"' in page and b'id="saveNote"' in page
    assert b"function saveDeck" in page
    assert ask("/save_deck.js")[0] == 200


def test_the_copy_is_sent_as_it_is_under_its_own_name(
        ask: Ask, editor: HandedEditor, talk: Path, placed: Path) -> None:
    content = bytes(range(256)) * 5000
    editor.hand(talk, placed / "talk-20260101.pptx", content)
    status, body, headers = ask(HANDED)
    assert status == 200
    assert body == content
    assert headers["Content-Length"] == str(len(content))
    assert headers["Content-Disposition"] == (
        "attachment; filename=\"talk-20260101.pptx\"; filename*=UTF-8''talk-20260101.pptx")
    assert headers["Content-Type"] == "application/vnd.openxmlformats-officedocument.presentationml.presentation"
    assert headers["Cache-Control"] == "no-store"
    assert headers["X-Content-Type-Options"] == "nosniff"


def test_a_name_in_japanese_is_given_whole(ask: Ask, editor: HandedEditor, talk: Path, placed: Path) -> None:
    editor.hand(talk, placed / '四半期の"報告"-2.pptx')
    status, _body, headers = ask(HANDED)
    assert status == 200
    plain, whole = headers["Content-Disposition"].removeprefix("attachment; ").split("; ")
    assert plain == 'filename="________-2.pptx"'
    assert urllib.parse.unquote(whole.removeprefix("filename*=UTF-8''")) == '四半期の"報告"-2.pptx'


def test_a_large_copy_is_not_held_in_memory(ask: Ask, editor: HandedEditor, talk: Path, placed: Path) -> None:
    size = 32 * 1024 * 1024
    copy = editor.hand(talk, placed / "big.pptx", b"")
    with copy.open("wb") as file:
        file.truncate(size)
    connection = http.client.HTTPConnection("127.0.0.1", ask.port, timeout=WAIT_S)
    tracemalloc.start()
    try:
        connection.request("GET", HANDED)
        answer = connection.getresponse()
        read = 0
        while piece := answer.read(64 * 1024):
            read += len(piece)
        _now, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
        connection.close()
    assert read == size
    assert peak < size // 4


def test_without_a_copy_there_is_nothing_to_save(ask: Ask) -> None:
    assert is_handed(ask) is False
    assert ask(HANDED)[0] == 404


def test_a_preview_without_an_editor_has_no_copy(serve: Callable[..., Ask], decks: st.DeckSet) -> None:
    ask = serve(decks, None)
    assert is_handed(ask) is False
    assert ask(HANDED)[0] == 404


def test_an_editor_that_knows_of_no_copies_has_none(serve: Callable[..., Ask], decks: st.DeckSet) -> None:
    ask = serve(decks, object())  # a toolkit older than this preview
    assert is_handed(ask) is False
    assert ask(HANDED)[0] == 404


@pytest.mark.parametrize("name", ["nope", "talk.pptx", "..%2Fplaced%2Ftalk", "photos"])
def test_only_the_copy_of_a_listed_deck_is_sent(
        ask: Ask, editor: HandedEditor, talk: Path, placed: Path, name: str) -> None:
    editor.hand(talk, placed / "talk.pptx")
    assert ask(f"/api/decks/{name}/handed")[0] == 404
    assert editor.asked == []


@pytest.mark.parametrize("header", [("Origin", "http://elsewhere.example"), ("Host", "elsewhere.example")])
def test_another_page_cannot_save_a_copy(
        ask: Ask, editor: HandedEditor, talk: Path, placed: Path, header: tuple[str, str]) -> None:
    editor.hand(talk, placed / "talk.pptx")
    assert ask(HANDED, header)[0] == 403
    assert editor.asked == []


def test_the_detail_does_not_name_the_copy(ask: Ask, editor: HandedEditor, talk: Path, placed: Path) -> None:
    editor.hand(talk, placed / "for-the-client.pptx")
    body = ask("/api/decks/talk")[1]
    assert json.loads(body)["handed"] is True
    assert b"for-the-client" not in body and b"placed" not in body


def test_the_files_are_read_once_while_they_stay_as_they_are(
        ask: Ask, editor: HandedEditor, talk: Path, placed: Path) -> None:
    editor.hand(talk, placed / "talk.pptx")
    assert [is_handed(ask) for _ in range(3)] == [True, True, True]
    assert editor.asked == [talk]


def test_a_copy_handed_over_after_the_deck_was_read_is_found(
        ask: Ask, editor: HandedEditor, talk: Path, placed: Path) -> None:
    assert is_handed(ask) is False
    editor.hand(talk, placed / "talk.pptx")
    assert is_handed(ask) is True


def test_a_deck_built_again_has_no_copy(ask: Ask, editor: HandedEditor, talk: Path, placed: Path) -> None:
    editor.hand(talk, placed / "talk.pptx")
    assert is_handed(ask) is True
    talk.write_bytes(b"the deck built again")
    assert is_handed(ask) is False
    assert ask(HANDED)[0] == 404


def test_a_copy_taken_away_is_no_longer_there(ask: Ask, editor: HandedEditor, talk: Path, placed: Path) -> None:
    copy = editor.hand(talk, placed / "talk.pptx")
    assert is_handed(ask) is True
    copy.unlink()
    assert is_handed(ask) is False
    assert ask(HANDED)[0] == 404


def test_the_copy_sent_is_the_one_the_editor_names_now(
        serve: Callable[..., Ask], decks: st.DeckSet, talk: Path, placed: Path) -> None:
    """What the page was told is remembered, and what is sent is not: the editor is asked again."""
    class Withdrawing(HandedEditor):
        is_withdrawn = False

        def handed(self, pptx: Path) -> Path | None:
            return None if self.is_withdrawn else super().handed(pptx)

    editor = Withdrawing()
    editor.hand(talk, placed / "talk.pptx")
    ask = serve(decks, editor)
    assert is_handed(ask) is True
    editor.is_withdrawn = True  # no file changed, so the remembered answer still says there is one
    assert is_handed(ask) is True
    assert ask(HANDED)[0] == 404


def test_a_fault_of_the_editor_leaves_the_deck_on_the_page_and_is_not_remembered(
        serve: Callable[..., Ask], decks: st.DeckSet, talk: Path, placed: Path) -> None:
    class Failing(HandedEditor):
        is_failing = True

        def handed(self, pptx: Path) -> Path | None:
            if self.is_failing:
                raise RuntimeError("the record cannot be read")
            return super().handed(pptx)

    editor = Failing()
    editor.hand(talk, placed / "talk.pptx")
    ask = serve(decks, editor)
    assert is_handed(ask) is False
    assert ask(HANDED)[0] == 404
    editor.is_failing = False
    assert is_handed(ask) is True


def test_open_pages_are_told_when_a_record_is_written_beside_the_decks(
        decks: st.DeckSet, editor: HandedEditor, talk: Path, placed: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(decks, "_rerender_one", lambda *args: None)
    decks.rescan_and_rerender()
    first = decks.version
    decks.rescan_and_rerender()
    assert decks.version == first
    editor.hand(talk, placed / "talk.pptx")
    decks.rescan_and_rerender()
    assert decks.version == first + 1
    record = talk.parent / ".deck" / "handed.json"
    later(record)
    decks.rescan_and_rerender()
    assert decks.version == first + 2


@pytest.mark.parametrize("written", [".git/index", ".git"])  # a repository, and a worktree's file of that name
def test_git_beside_the_decks_is_no_record(
        decks: st.DeckSet, editor: HandedEditor, talk: Path, placed: Path, monkeypatch: pytest.MonkeyPatch,
        written: str) -> None:
    monkeypatch.setattr(decks, "_rerender_one", lambda *args: None)
    path = talk.parent / written
    path.parent.mkdir(exist_ok=True)
    path.write_bytes(b"as it was")
    decks.rescan_and_rerender()
    first = decks.version
    path.write_bytes(b"written again by git")
    decks.rescan_and_rerender()
    assert decks.version == first
    editor.hand(talk, placed / "talk.pptx")  # a record is still told
    decks.rescan_and_rerender()
    assert decks.version == first + 1
