"""Handing an existing project what a newer toolkit carries.

`init` は、その時のツールが持つ task の口と手順書を案件へ**写す**。写した物は案件に残るので、
ツールを更新しても**既存の案件には新しい task も新しい手順書も届かない** ― 案件で起動した
エージェントは、ツールにある口を知らないまま古い手順で組む。

ここはツールが持つ file だけを最新に置き換える。案件の file (= manifest、設定、テンプレート、
素材、焼いたデッキ、recipe、`Taskfile.project.yml`) には触らない (`Taskfile.project.yml` は無ければ
雛形を置くだけ)。置き換える前の版は `.deck/replaced/<時刻>/` に控える。
古い名前の状態の folder (= `state_folder.py` の `PREVIOUS_STATE`) だけを持つ案件は、ここが 1 回の改名で `.deck/` へ移す
(= ほかの命令は移さず、古い folder をそのまま読み書きする)。両方在る時は何も書かずに言って止まる。

⚠ **手で直した file は、黙って置き換えない。**前に書いた時の指紋 (= `owned_record`) と今の file が
違えば、新しい版で消える行を見せて止まる。記録の無い案件は、今の file が道具の配った版 (= `owned_history`)
のどれかと同じなら、手は入っていない。`force` で控えを取って置き換える。

呼ぶのは `refresh` の命令と、manifest から組む `build` (= 組む前に `refresh_for_build`。`force` は使わず、
置き換えられない時も build は止めずに言う。この道具の知らない版の file が在る時も替えない。古い名前の状態の
folder は移さない)。
"""

from __future__ import annotations

import filecmp
import shutil
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from ..files.state_folder import PREVIOUS_STATE, STATE, both_exist, move_previous, state_folder
from .lost_lines import lost_lines
from .owned_history import known_versions
from .owned_record import fingerprint, load, owned_files, save
from .scaffold import TEMPLATE

#: 案件の持ち物。無ければ雛形を置き、在れば触らない
PROJECT_TASKFILE = "Taskfile.project.yml"

#: 手順書の folder。ここの file が替わった時は、読み直すように言う
SKILL_FOLDER = ".claude/skills/deck/"


@dataclass(frozen=True)
class Refreshed:
    """What a `refresh` did: what it replaced, what it added, where the old ones went, what it stopped on."""

    changed: list[str]
    added: list[str]
    kept: Path | None
    #: 手が入っていて置き換えなかった file と、新しい版で消える行 (= 空でない時は何も書いていない)
    held: dict[str, list[str]]
    #: 古い名前の状態の folder を `.deck/` へ移した時 True
    moved_state: bool = False


def stale(root: Path | str) -> list[str]:
    """The toolkit's own files the project holds in another version, or lacks (= what `refresh` would put down).

    ⚠ **版の文字では比べない。**ツールの中身が変わっても版の文字は同じことがあり、案件の手順書が古いまま
    「up to date」と言った。比べるのは中身。
    """
    root = Path(root)
    changed = _differing(root)
    if not (root / PROJECT_TASKFILE).is_file():
        changed.append(PROJECT_TASKFILE)
    if state_folder(root).name == PREVIOUS_STATE:
        changed.append(PREVIOUS_STATE)
    return changed


def refresh(root: Path | str, *, force: bool = False) -> Refreshed:
    """Replace the toolkit's own files in a project, unless a person edited one and `force` is not given."""
    root = Path(root)
    if both_exist(root):
        raise RuntimeError(f"refresh stopped, and wrote nothing: this project holds both {PREVIOUS_STATE}/ and "
                           f"{STATE}/ — keep the one with the pages and the record you want in {STATE}/, "
                           f"and remove the other, then run `task refresh` again")
    changed = _differing(root)
    held = {} if force else _held(root, changed)
    if held:
        return Refreshed([], [], None, held)

    moved_state = move_previous(root)
    kept = root / STATE / "replaced" / datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    for relative in changed:
        target = root / relative
        if target.is_file():
            (kept / relative).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(target, kept / relative)
    # ⚠ 案件の足し場を先に置く (= 新しい Taskfile.yml はこれを読み込むので、無いまま置くと task が動かない)
    added = _place_project_taskfile(root)
    for relative in changed:
        target = root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(TEMPLATE / relative, target)
    save(root, TEMPLATE)
    return Refreshed(changed, added, kept if kept.exists() else None, {}, moved_state)


def refresh_for_build(root: Path | str, *, trial: bool = False) -> list[str]:
    """Bring the toolkit's own files up to date before a build, and return the lines that say what happened.

    What cannot be replaced is told and left, and the build goes on; a project that is up to date gets no line.
    A file this toolkit never handed out, though nobody edited it, may come from a newer toolkit: nothing is replaced.
    A `trial` build, and a build of a project that holds only the previous state folder, only say what differs.
    """
    root = Path(root)
    try:
        differ = stale(root)
        if not differ:
            return []
        # ⚠ 古い名前の folder を移すのは `refresh` の命令だけ (= build は古い folder をそのまま読み書きする)
        if trial or PREVIOUS_STATE in differ:
            return [f"note: {len(differ)} of the toolkit's files in this project differ from this toolkit's "
                    f"(the deck skill, the Taskfile) — `task refresh` takes them, keeping the ones it replaces"]
        # ⚠ 手が入ったかを先に見る (= 手で直した file も表に無い)。手の入った file と、状態の folder が両方在る時は、
        # `refresh` が理由を言う
        files = _differing(root)
        if not both_exist(root) and not _held(root, files) and (unknown := _unknown(root, files)):
            return [f"note: nothing of the toolkit's files in this project was replaced: this toolkit does not know "
                    f"the version of {', '.join(unknown)} (a newer toolkit may have written it) — `task refresh` "
                    f"replaces the toolkit's files here with this toolkit's versions"]
        result = refresh(root)
    except RuntimeError as error:
        return [f"note: {error}"]
    except (OSError, ValueError) as error:
        return [f"note: the toolkit's files in this project could not be brought up to date ({error}); the build "
                f"goes on, and anything already replaced is kept under {STATE}/replaced/"]
    if result.held:
        return [f"note: the toolkit's files in this project were left as they are, because these were edited here: "
                f"{', '.join(result.held)} — `task refresh` shows what a newer version would drop"]

    updated = result.added + result.changed
    line = f"note: updated {len(updated)} of the toolkit's files in this project to this toolkit's versions"
    if result.kept is not None:
        line += f"; the old ones are kept at {result.kept.relative_to(root).as_posix()}/"
    skill = [path.removeprefix(SKILL_FOLDER) for path in updated if path.startswith(SKILL_FOLDER)]
    if skill:
        line += (f" — the deck skill changed ({', '.join(skill)}): read this version in {SKILL_FOLDER} again "
                 f"before you go on")
    return [line]


def _differing(root: Path) -> list[str]:
    """The owned files the project lacks or holds with other content."""
    return [relative for relative in owned_files(TEMPLATE)
            if not (root / relative).is_file()
            or not filecmp.cmp(TEMPLATE / relative, root / relative, shallow=False)]


def _unknown(root: Path, differing: list[str]) -> list[str]:
    """The files the project holds in a version this toolkit never handed out (= not in `owned_history`).

    ⚠ 新しい版が file を過去の中身へ戻した時は、古い道具もその中身を知っているので、置き換える。
    """
    return [relative for relative in differing
            if (root / relative).is_file() and fingerprint(root / relative) not in known_versions(relative)]


def _held(root: Path, differing: list[str]) -> dict[str, list[str]]:
    """The files a person edited, with the lines a newer version would drop from each.

    - 指紋が在り、今の file と同じ → 書いたまま (= 置き換えてよい)
    - 指紋が在り、今の file と違う → 手が入っている
    - 指紋が無い (= 記録より前の案件) → 道具が配った版のどれとも違えば、手が入っている
    """
    record = load(root)
    held: dict[str, list[str]] = {}
    for relative in differing:
        target = root / relative
        if not target.is_file():
            continue
        lost = lost_lines(target.read_text(encoding="utf-8", errors="replace"),
                          (TEMPLATE / relative).read_text(encoding="utf-8", errors="replace"))
        current = fingerprint(target)
        edited = current != record[relative] if relative in record else current not in known_versions(relative)
        if edited:
            held[relative] = lost
    return held


def _place_project_taskfile(root: Path) -> list[str]:
    """Put the project's own Taskfile down when it has none; leave one that is there alone."""
    target = root / PROJECT_TASKFILE
    if target.is_file():
        return []
    shutil.copy2(TEMPLATE / PROJECT_TASKFILE, target)
    return [PROJECT_TASKFILE]
