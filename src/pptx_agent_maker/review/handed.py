"""Which copies of a deck were handed out, and which edited files have been taken back.

`hand` が渡した写しを控え、`review --from` と `build` の後の知らせ (= `unnoticed.py`) とプレビューの口が読む。
置き場は資料の隣の状態の folder で、`handed.json` が写し 1 件ずつと取り込んだ file の digest を持ち、
`handed/<写しの名前>` が渡した中身を持つ。

⚠ **写しの行は消さない。**中身の控えは資料ごとに新しい方から `KEPT` 本だけだが、行が在れば、古い写しが
直されたことに気づける (= digest で比べる)。
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from ..project.files.state_folder import state_folder
from .ledger import digest, held, name_key, write_whole

RECORD = "handed.json"
RECORD_LOCK = "handed.lock"
SHELF = "handed"
#: 1 つの資料につき、渡した中身の控えを残す本数 (= 新しい方から)
KEPT = 3


@dataclass(frozen=True)
class HandedCopy:
    """One copy handed out."""

    #: The file name of the deck it was made from, as `name_key` spells it
    deck: str
    #: Where the copy was put
    copy: Path
    #: The digest of the copy as it was put there, and of the deck it was made from
    sha256: str
    deck_sha256: str
    at: str


@contextmanager
def holding(folder: Path) -> Iterator[None]:
    """Let one writer at a time change the record of `folder` (= `add` is called inside this)."""
    with held(state_folder(folder) / RECORD_LOCK):
        yield


def copies(folder: Path) -> list[HandedCopy]:
    """Every copy handed out of the decks in `folder`, oldest first. Raises `ValueError` when the record is broken."""
    return [HandedCopy(**{**row, "copy": Path(row["copy"])}) for row in _load(folder)["copies"]]


def taken(folder: Path) -> set[str]:
    """The digests of the files that have been taken into a manifest of `folder`."""
    return set(_load(folder)["taken"])


def add(deck: Path, to: Path, content: bytes, deck_sha256: str, content_sha256: str) -> None:
    """Record that `content` was put at `to` as a copy of `deck`, and keep that content. Call inside `holding`."""
    folder = Path(deck).parent
    shelf = state_folder(folder) / SHELF
    shelf.mkdir(parents=True, exist_ok=True)
    (shelf / to.name).write_bytes(content)

    data = _load(folder)
    data["copies"].append({"deck": name_key(Path(deck).name), "copy": str(to), "sha256": content_sha256,
                           "deck_sha256": deck_sha256, "at": datetime.now().astimezone().isoformat(timespec="seconds")})
    _save(folder, data)
    of_this_deck = [Path(row["copy"]).name for row in data["copies"] if row["deck"] == name_key(Path(deck).name)]
    for name in of_this_deck[:-KEPT]:
        (shelf / name).unlink(missing_ok=True)


def mark_taken(folder: Path, sha256: str) -> None:
    """Record that the file with this digest has been taken in, so it is not spoken of again."""
    with holding(folder):
        data = _load(folder)
        if sha256 not in data["taken"]:
            data["taken"].append(sha256)
            _save(folder, data)


def copy_of(folder: Path, file: Path) -> HandedCopy | None:
    """The record of the copy `file` is: the one put at this path, or else the one handed out under its name.

    A copy that was sent on and came back edited stands somewhere else under the name it was given.
    """
    file = Path(file).resolve()
    found = copies(folder)
    for one in reversed(found):
        if one.copy.resolve() == file:
            return one
    return next((one for one in reversed(found) if name_key(one.copy.name) == name_key(file.name)), None)


def content_of(folder: Path, copy: HandedCopy) -> Path | None:
    """The kept content of a copy, or None when it is no longer kept."""
    kept = state_folder(folder) / SHELF / copy.copy.name
    return kept if kept.is_file() else None


def newest_of(deck: Path) -> Path | None:
    """The newest copy handed out of `deck` as it stands now that is still where it was put, unchanged."""
    deck = Path(deck)
    found = copies(deck.parent)
    if not found or not deck.is_file():
        return None
    now, name = digest(deck), name_key(deck.name)
    for one in reversed(found):
        if one.deck == name and one.deck_sha256 == now and one.copy.is_file() and digest(one.copy) == one.sha256:
            return one.copy
    return None


def _load(folder: Path) -> dict:
    record = state_folder(folder) / RECORD
    if not record.is_file():
        return {"copies": [], "taken": []}
    try:
        data = json.loads(record.read_text(encoding="utf-8"))
        return {"copies": list(data["copies"]), "taken": list(data["taken"])}
    except (ValueError, KeyError, TypeError) as reason:
        raise ValueError(f"{record} cannot be read as the record of handed copies ({reason})") from reason


def _save(folder: Path, data: dict) -> None:
    write_whole(state_folder(folder) / RECORD, json.dumps(data, indent=2, ensure_ascii=False))
