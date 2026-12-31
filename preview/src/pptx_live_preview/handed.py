"""The copy of a deck that was placed for handing over: asked of the editor, and whether there is one remembered.

`server` holds one. The editor compares what the files hold, which reads a deck of tens of MB, and the page asks for
a deck's detail at every change; so the answer to "is there one" is kept while the files it can rest on are as they
were. The copy that is sent is always asked for again, so nothing the editor would not name now is ever sent.
"""

from __future__ import annotations

import threading
import traceback
from pathlib import Path

from .beside import beside_stamp, file_stamp
from .editor import Editor
from .state import DeckState


class HandedCopies:
    """The copies placed for handing over of the decks behind one preview."""

    def __init__(self, editor: Editor | None) -> None:
        # A toolkit older than this preview hands in an editor that has no `handed`, and a preview can have none
        self._ask = getattr(editor, "handed", None)
        self._lock = threading.Lock()
        self._turns: dict[Path, threading.Lock] = {}
        self._known: dict[Path, tuple[tuple, Path | None]] = {}

    def is_handed(self, deck: DeckState) -> bool:
        """Whether there is a copy to save, as last answered while the files are as they were then."""
        pptx = deck.pptx
        with self._turn(pptx):  # windows that ask at once read the deck once
            known = self._known.get(pptx)
            if known is not None:
                seen, copy = known
                if seen == (file_stamp(pptx), beside_stamp(pptx.parent), file_stamp(copy)):
                    return copy is not None
            # Looked at before asking: what is written while the editor reads is seen the next time
            before = file_stamp(pptx), beside_stamp(pptx.parent)
            is_answered, copy = self._answer(deck)
            if is_answered:
                self._known[pptx] = ((*before, file_stamp(copy)), copy)
            return copy is not None

    def copy_of(self, deck: DeckState) -> Path | None:
        """The copy to send now, or None when there is none."""
        return self._answer(deck)[1]

    def _answer(self, deck: DeckState) -> tuple[bool, Path | None]:
        """Whether the editor could be asked without a fault, and the copy it names that is there."""
        if self._ask is None or deck.is_album or not deck.pptx.is_file():
            return True, None
        try:
            copy = self._ask(deck.pptx)
        except Exception:  # a fault of the editor is said in the log; it must not take the deck off the page
            traceback.print_exc()
            return False, None
        return True, copy if copy is not None and copy.is_file() else None

    def _turn(self, pptx: Path) -> threading.Lock:
        with self._lock:
            return self._turns.setdefault(pptx, threading.Lock())
