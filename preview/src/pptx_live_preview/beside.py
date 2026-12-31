"""A deck's file and the records beside it, told by their size and time of writing, without reading any of them.

`state` looks each round of the watch, so that open pages hear of a record written beside a deck, and `handed` looks
before it asks the editor again. Whatever built a deck keeps its records in hidden folders next to it; only what
stands directly inside those folders is looked at.
"""

from __future__ import annotations

import os
from pathlib import Path

# Holds no records, and git rewrites its index on a mere `git status`: every open page would read everything again
GIT_NAME = ".git"


def file_stamp(path: Path | None) -> tuple[int, int] | None:
    """The size and the time of writing of `path`, or None when there is nothing to look at."""
    if path is None:
        return None
    try:
        found = path.stat()
    except OSError:
        return None
    return found.st_size, found.st_mtime_ns


def beside_stamp(folder: Path) -> tuple[tuple[str, str, int, int], ...]:
    """What the hidden folders in `folder` hold: each entry's folder, name, size and time of writing."""
    entries = []
    for hidden in _listed(folder):
        if hidden.name == GIT_NAME or not (hidden.name.startswith(".") and hidden.is_dir()):
            continue
        for entry in _listed(hidden.path):
            try:
                found = entry.stat()
            except OSError:  # gone between the listing and this look
                continue
            entries.append((hidden.name, entry.name, found.st_size, found.st_mtime_ns))
    return tuple(sorted(entries))


def _listed(folder: Path | str) -> list[os.DirEntry]:
    try:
        with os.scandir(folder) as listing:
            return list(listing)
    except OSError:
        return []
