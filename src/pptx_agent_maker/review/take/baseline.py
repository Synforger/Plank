"""What an edited file kept somewhere else is compared with (= `review --from`).

渡した写しなら、渡した中身の控え。それ以外は、その資料を最後に焼いた版。`review --from` の表示と取り込みが呼ぶ。
"""

from __future__ import annotations

from pathlib import Path

from .. import handed
from ..ledger import last_machine_build, name_key


def baseline(deck: Path, source: Path) -> tuple[Path | None, handed.HandedCopy | None]:
    """The version of `deck` that `source` was edited from, and the record of the handed copy `source` is.

    The version is None when nothing is kept to compare with. Raises `ValueError` when `source` is a copy of
    another deck.
    """
    copy = handed.copy_of(deck.parent, source)
    if copy is None:
        return last_machine_build(deck), None
    if copy.deck != name_key(deck.name):
        raise ValueError(f"{source.name} is a copy of {copy.deck}, not of {deck.name} — "
                         f"name that deck: task review -- {Path(copy.deck).stem} --from <the file>")
    return handed.content_of(deck.parent, copy) or last_machine_build(deck), copy
