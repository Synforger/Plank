"""The edited versions a build would not see: a handed copy that was changed, a deck saved under another name.

`deck build` が終わりに呼び、返った行を出す。組むのは止めない (= 知らせるだけ)。言うのは次の 2 つで、
`review --from` で取り込んだ中身は言わない。

- 渡した写しのうち、置いた後に中身が変わった物
- 資料と同じ folder の pptx のうち、道具が焼いた記録に無く、名前が資料の名前で始まるか、道具の目次の部品を持つ物
"""

from __future__ import annotations

import re
import shlex
import zipfile
from pathlib import Path

from lxml import etree

from .._common.xml_part import load_part_text
from ..project.files.manifest import Manifest, material_decks
from ..project.files.workspace import Workspace
from ..write.sections import OUTLINE_NS
from . import handed
from .ledger import built, digest, name_key

_CUSTOM_ITEM = re.compile(r"customXml/item\d+\.xml")


def notes(workspace: Workspace, manifest: Manifest) -> list[str]:
    """One `note:` line for each edited version beside the deck `manifest` builds, or handed out of its folder."""
    deck = workspace.out(manifest.out)
    try:
        return _notes(workspace, deck)
    except (OSError, ValueError) as reason:  # a record or a folder that cannot be read does not stop the build
        return [f"note: edited versions of {deck.name} were not looked for ({reason})"]


def _notes(workspace: Workspace, deck: Path) -> list[str]:
    folder = deck.parent
    copies, taken = handed.copies(folder), handed.taken(folder)
    ledger = built(folder)
    #: 渡したままの中身と、取り込んだ中身 (= どちらも言うことが無い)
    settled = {one.sha256 for one in copies} | taken
    manifests = _readable(workspace)
    found = []

    for one in copies:
        if one.copy.is_file() and digest(one.copy) not in settled:
            found.append(f"note: {one.copy} was changed after it was handed out (a copy of {one.deck}) — "
                         f"{_how(Path(one.deck).stem, str(one.copy))}")

    not_edits = {one.copy.resolve() for one in copies}
    not_edits |= {workspace.out(each.out).resolve() for each in manifests}
    not_edits |= {workspace.specimen(each.specimen).resolve() for each in manifests}
    not_edits |= {(workspace.root / "specimen.pptx").resolve()} | material_decks(workspace)
    stems = [Path(each.out).stem for each in manifests]

    for file in sorted(folder.iterdir()):
        # `~$` は PowerPoint が開いている間の印
        if file.suffix.lower() != ".pptx" or file.name.startswith(("~$", ".")) or not file.is_file():
            continue
        if name_key(file.name) in ledger or file.resolve() in not_edits:
            continue
        if not (_starts(file, deck.stem) or _has_outline(file)):
            continue
        if digest(file) in settled:
            continue
        # 名前の頭が一番長く合う資料の版として言う (= `w1-final` は w1、`w1-b-final` は w1-b)
        of = max((stem for stem in stems if _starts(file, stem)), key=len, default="<deck>")
        found.append(f"note: {file.name} was not built by the toolkit here — if it is an edited version, "
                     f"{_how(of, file.name)}")
    return found


def _how(stem: str, file: str) -> str:
    """The command that shows and takes in an edited version."""
    deck = stem if stem == "<deck>" else shlex.quote(stem)
    return f"see it with `task review -- {deck} --from {shlex.quote(file)}`, and add --apply to take it in"


def _starts(file: Path, stem: str) -> bool:
    return name_key(file.stem).casefold().startswith(name_key(stem).casefold())


def _has_outline(file: Path) -> bool:
    """Whether the deck carries the outline part the toolkit writes (= it grew from a deck the toolkit built)."""
    try:
        with zipfile.ZipFile(file) as archive:
            return any(load_part_text(archive.read(name)).tag == f"{{{OUTLINE_NS}}}outline"
                       for name in archive.namelist() if _CUSTOM_ITEM.fullmatch(name))
    except (OSError, zipfile.BadZipFile, etree.XMLSyntaxError):
        return False


def _readable(workspace: Workspace) -> list[Manifest]:
    found = []
    for path in workspace.manifests():
        try:
            found.append(Manifest.load(path))
        except (ValueError, OSError):  # 読めないマニフェストは build が言う
            continue
    return found
