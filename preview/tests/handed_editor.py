"""An editor that knows of copies handed over, for the tests of saving one.

It keeps its records as a builder does, in a hidden folder beside the decks, and names a copy only while the deck holds
what it held when the copy was made.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path


class HandedEditor:
    def __init__(self) -> None:
        #: The decks it was asked about, one entry a question
        self.asked: list[Path] = []

    def hand(self, pptx: Path, copy: Path, content: bytes | None = None) -> Path:
        """Place a copy of `pptx` at `copy` and record it, as a hand-over does."""
        copy.parent.mkdir(parents=True, exist_ok=True)
        copy.write_bytes(pptx.read_bytes() if content is None else content)
        record = pptx.parent / ".deck" / "handed.json"
        record.parent.mkdir(exist_ok=True)
        known = json.loads(record.read_text()) if record.is_file() else {}
        known[pptx.name] = {"copy": str(copy), "of": _digest(pptx)}
        record.write_text(json.dumps(known))
        return copy

    def editable(self, pptx: Path) -> bool:
        """Asked by the page of any editor; no deck of these tests can be reordered."""
        return False

    def handed(self, pptx: Path) -> Path | None:
        self.asked.append(pptx)
        record = pptx.parent / ".deck" / "handed.json"
        entry = json.loads(record.read_text()).get(pptx.name) if record.is_file() else None
        if entry is None or entry["of"] != _digest(pptx):
            return None
        return Path(entry["copy"])


def _digest(pptx: Path) -> str:
    return hashlib.sha256(pptx.read_bytes()).hexdigest()
