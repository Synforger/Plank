"""`hand`: make the copy of a deck that goes to someone else, put it in a folder, and record it.

`__main__` が呼ぶ (= 読み書き)。写しは一時 folder で作り切ってから置く: 属性を書き直す → 置く → 控える。
**置いた後は中身を変えない** (= 置く側の道具が、置いた時の中身の指紋を控える)。

置き方は機械の設定で替えられる。設定の folder の `hand.toml` に `place = "<命令の path>"` が在れば、
`<命令> <写しの file> <folder>` を shell を通さずに呼ぶ。無ければ、そのまま写す。
呼ぶ前に、プレビューの部品が import できる所に在ること (= 設定の folder はプレビューの部品が引く)。
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
import tomllib
from datetime import datetime
from pathlib import Path

from pptx_live_preview.platform_root import config_folder

from ...review import handed
from ...review.ledger import digest, name_key, touched_by_hand
from ...write.properties import write_properties
from ..files.workspace import Workspace

SETTINGS = "hand.toml"


class HandError(RuntimeError):
    """The deck was not handed out; nothing was recorded."""


def hand(workspace: Workspace, deck: Path, to: Path) -> Path:
    """Put a copy of a built deck in the folder `to`, and return where it is.

    The copy is named `<deck>-<YYYYMMDD>.pptx` (`-2`, `-3` … when that name is taken) and never replaces a file.
    """
    if not deck.is_file():
        raise HandError(f"no deck at {deck}: build it first (task build -- <manifest>)")
    if touched_by_hand(deck):
        raise HandError(f"{deck.name} is not as the toolkit last built it — take the edit in first "
                        f"(task review -- {deck.stem} --apply), then hand it out")
    to = to.expanduser().resolve()
    place = _place_command()
    if place is None and not to.is_dir():
        raise HandError(f"no folder at {to}")

    with handed.holding(deck.parent):
        name = _free_name(deck, to)
        with tempfile.TemporaryDirectory(prefix="hand-") as scratch:
            copy = Path(scratch) / name
            copy.write_bytes(deck.read_bytes())
            deck_sha256 = digest(copy)
            write_properties(copy, author=workspace.author)
            content, content_sha256 = copy.read_bytes(), digest(copy)
            _put(copy, to, place)
        handed.add(deck, to / name, content, deck_sha256, content_sha256)
    return to / name


def _free_name(deck: Path, to: Path) -> str:
    """The first name for a copy made today that no file in `to` and no earlier copy of this folder has."""
    used = {name_key(one.copy.name) for one in handed.copies(deck.parent)}
    stem = f"{deck.stem}-{datetime.now():%Y%m%d}"
    name, number = f"{stem}.pptx", 1
    while name_key(name) in used or (to / name).exists():
        number += 1
        name = f"{stem}-{number}.pptx"
    return name


def _place_command() -> str | None:
    """The command this machine places copies with, or None to copy them as they are."""
    settings = config_folder() / SETTINGS
    if not settings.is_file():
        return None
    try:
        place = tomllib.loads(settings.read_text(encoding="utf-8")).get("place")
    except ValueError as reason:
        raise HandError(f"{settings} cannot be read: {reason}") from reason
    if place is None:
        return None
    if not isinstance(place, str) or not place.strip():
        raise HandError(f'{settings}: `place` is the path of a command, as in place = "~/bin/put"')
    return str(Path(place.strip()).expanduser())


def _put(copy: Path, to: Path, place: str | None) -> None:
    """Put the finished copy into `to`, with the machine's command when it has one."""
    if place is None:
        target = to / copy.name
        try:
            with open(target, "xb") as out:  # a file that appeared meanwhile is not replaced
                try:
                    out.write(copy.read_bytes())
                except BaseException:
                    target.unlink(missing_ok=True)
                    raise
        except OSError as reason:
            raise HandError(f"the copy could not be put in {to}: {reason}") from reason
        return
    try:
        done = subprocess.run([place, str(copy), str(to)], stderr=subprocess.PIPE, text=True, errors="replace")
    except OSError as reason:
        raise HandError(f"{place} could not be run: {reason}") from reason
    if done.returncode != 0:
        raise HandError(f"{place} ended with {done.returncode}, so nothing was recorded:\n{done.stderr.rstrip()}")
    sys.stderr.write(done.stderr)
