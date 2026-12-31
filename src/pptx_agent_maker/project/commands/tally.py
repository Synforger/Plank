"""Counting how a project's decks came out: what the checks hit at first and at last, and what a person changed by hand.

`deck tally` が呼ぶ。読むのは組んで検査した回の記録 (= `review/builds.py`) と、人の直しを取り込んだ記録
(= `review/history.py`)。資料は manifest 1 つを 1 本と数え、記録に出た順に `deck 1`・`deck 2` と呼ぶ。
出力は案件の外へ貼るので、既定では数と検査の名前だけを出し、manifest の名前も出さない (= `names` で出す)。
記録の無い所は 0 にせず、無いと言う。
"""

from __future__ import annotations

import json
import unicodedata
from collections import Counter
from datetime import datetime

from ...project.files.state_folder import state_folder
from ...review.builds import builds_path, read_record
from ...review.history import HISTORY

#: 頁の行の `how` のうち、直しではない物 (= ほかの `how` は全部「直された頁」。`review/take/apply.py` の `_row`)
_NOT_CHANGED = ("kept", "added", "removed")
PAGE_KINDS = ("kept", "changed", "added", "removed")
NOT_COUNTED = "Not counted: corrections that were asked for in conversation."
NO_RECORD = ("no record yet: a deck is counted from its next `deck build`, and a hand edit "
             "from its next `deck review --apply`")


def tally(workspace, *, as_json: bool = False, names: bool = False) -> str:
    """What `deck tally` prints for the project: the counts of each deck, then of each check."""
    built, unread_built = read_record(builds_path(workspace.root))
    taken, unread_taken = read_record(state_folder(workspace.root) / HISTORY)
    result = count(built, taken, names=names)
    result["unread_lines"] += unread_built + unread_taken
    if as_json:
        return json.dumps({**result, "not_counted": NOT_COUNTED}, ensure_ascii=False, indent=2)
    return render(result)


def count(built: list[dict], taken: list[dict], *, names: bool = False) -> dict:
    """The counts of the two records (= the rows of the checked builds, and of the hand edits taken in).

    None は「記録が無い」で、0 とは違う (= 組んだ記録の無い資料の `builds`、取り込みの無い資料の `takes`)。
    """
    builds, takes = _by_manifest(built, ("hits",)), _by_manifest(taken, ("how",))
    first_seen: dict[str, datetime] = {}
    for rows_of in (builds[0], takes[0]):
        for manifest, rows in rows_of.items():
            seen = min(datetime.fromisoformat(row["at"]) for row in rows)
            first_seen[manifest] = min(seen, first_seen.get(manifest, seen))

    decks = []
    for number, manifest in enumerate(sorted(first_seen, key=first_seen.get), start=1):
        deck: dict = {"deck": number}
        if names:
            deck["manifest"] = manifest
        rows = builds[0].get(manifest)
        deck["builds"] = len(rows) if rows else None
        deck["first"] = rows[0]["hits"] if rows else None
        deck["last"] = rows[-1]["hits"] if rows else None
        rows = takes[0].get(manifest)
        deck["takes"] = len({(row["at"], row.get("after")) for row in rows}) if rows else None
        deck["pages"] = _pages(rows) if rows else None
        decks.append(deck)
    return {"decks": decks, "checks": _checks(decks), "unread_lines": builds[1] + takes[1]}


def render(result: dict) -> str:
    """The counts as the lines a person reads, ending in what cannot be counted."""
    lines = []
    if not result["decks"]:
        lines.append(NO_RECORD)
    for deck in result["decks"]:
        lines.append(f"deck {deck['deck']}" + (f"  ({deck['manifest']})" if "manifest" in deck else ""))
        if deck["builds"] is None:
            lines.append("  builds             not recorded")
        else:
            lines.append(f"  builds             {deck['builds']}")
            lines.append(f"  first build hits   {_hits(deck['first'])}")
            lines.append(f"  last build hits    {_hits(deck['last'])}")
        if deck["takes"] is None:
            lines.append("  hand edits taken   none recorded")
        else:
            lines.append(f"  hand edits taken   {deck['takes']}")
            pages = deck["pages"]
            lines.append(f"  pages in them      {pages['kept']} passed unchanged, {pages['changed']} changed, "
                         f"{pages['added']} added, {pages['removed']} removed")
    if result["decks"]:
        lines.append("")
        lines.extend(_check_table(result["checks"]))
    if result["unread_lines"]:
        lines.append(f"{result['unread_lines']} line(s) of the record could not be read and are not counted")
    lines.append(NOT_COUNTED)
    return "\n".join(lines)


def _by_manifest(rows: list[dict], needs: tuple[str, ...]) -> tuple[dict[str, list[dict]], int]:
    """The rows under the manifest each names, and how many rows lack what a count needs.

    名前は NFC に揃える (= 打った名前と folder が並べる名前で、濁点の持ち方が違うことがある)。
    """
    found: dict[str, list[dict]] = {}
    lacking = 0
    for row in rows:
        if not all(key in row for key in ("at", "manifest", *needs)):
            lacking += 1
            continue
        found.setdefault(unicodedata.normalize("NFC", row["manifest"]), []).append(row)
    return found, lacking


def _pages(rows: list[dict]) -> dict[str, int]:
    """The pages of the edits taken in, by what became of each (= one page counts once in each take)."""
    kinds = Counter(row["how"] if row["how"] in _NOT_CHANGED else "changed" for row in rows)
    return {kind: kinds[kind] for kind in PAGE_KINDS}


def _checks(decks: list[dict]) -> dict[str, dict[str, int]] | None:
    """For each check, its hits in the first and in the last build of every deck; None with no build recorded.

    `fewer` と `more` は資料ごとの増減を足す (= 全体の差し引きにすると、ある資料で減った分と、別の資料で
    増えた分が打ち消し合う)。
    """
    built = [deck for deck in decks if deck["builds"] is not None]
    if not built:
        return None
    table = {}
    for name in sorted({name for deck in built for name in (*deck["first"], *deck["last"])}):
        pairs = [(deck["first"].get(name, 0), deck["last"].get(name, 0)) for deck in built]
        table[name] = {"first": sum(first for first, _ in pairs),
                       "last": sum(last for _, last in pairs),
                       "fewer": sum(max(first - last, 0) for first, last in pairs),
                       "more": sum(max(last - first, 0) for first, last in pairs)}
    return table


def _check_table(checks: dict | None) -> list[str]:
    if checks is None:
        return ["checks: no build recorded"]
    if not checks:
        return ["checks: none hit in a first or a last build"]
    width = max(len(name) for name in ("check", *checks))
    lines = ["checks, over every deck with a recorded build (fewer / more: how the decks moved, one by one)",
             f"  {'check':<{width}}  first  last  fewer  more"]
    lines.extend(f"  {name:<{width}}  {row['first']:>5}  {row['last']:>4}  {row['fewer']:>5}  {row['more']:>4}"
                 for name, row in checks.items())
    return lines


def _hits(hits: dict[str, int]) -> str:
    return ", ".join(f"{name} {number}" for name, number in sorted(hits.items())) or "none"
