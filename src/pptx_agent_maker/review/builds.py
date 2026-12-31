"""The record of every checked build of a manifest, one line per build (= `deck build` writes it, `tally` reads it).

検査の当たりは画面に出て消えるので、資料が何回目でどの形になったかは後から分からない。ここは、案件の
manifest から組んで検査まで通した回ごとに 1 行、時刻・manifest の名前・頁の数・検査の名前ごとの当たりの数を、
道具の置き場 (= `.deck/`) の `builds.jsonl` に足す。当たらなかった検査は書かない。頁の文・題・絵の名前も書かない。
"""

from __future__ import annotations

import json
from collections import Counter
from datetime import datetime
from pathlib import Path

from ..project.files.state_folder import state_folder

#: 組んで検査した回の記録 (= 1 行 1 回の JSON。足すだけで、前の行は書き換えない)
BUILDS = "builds.jsonl"


def builds_path(root: Path) -> Path:
    """Where the record of the checked builds of the project at `root` is kept."""
    return state_folder(root) / BUILDS


def record_build(workspace, manifest, findings) -> str | None:
    """Add the line of one checked build; None when it was written, else the sentence that says it was not.

    記録は組むことの添え物なので、書けなくても `build` を失敗にしない (= 呼んだ側が返った 1 行を出す)。
    """
    path = builds_path(workspace.root)
    try:
        row = {"at": datetime.now().astimezone().isoformat(timespec="seconds"),
               "manifest": manifest.source.name,
               "pages": len(manifest.entries),
               "hits": dict(Counter(finding.check for finding in findings))}
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as out:
            out.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    except OSError as error:
        return (f"note: this build was not added to {path.parent.name}/{path.name} "
                f"({error.strerror or error}), so `tally` will not count it")
    return None


def read_record(path: Path) -> tuple[list[dict], int]:
    """The rows of a one-line-per-row record, and how many of its lines could not be read; none when there is no file."""
    if not path.is_file():
        return [], 0
    rows, unread = [], 0
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except ValueError:
            row = None
        if isinstance(row, dict):
            rows.append(row)
        else:
            unread += 1
    return rows, unread
