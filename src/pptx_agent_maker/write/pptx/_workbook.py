"""The data workbooks of a deck's charts: taking the time they were written out of them.

Called by `_deck.save`, on a deck whose workbooks `add_chart` has all just made. A workbook that came inside another
deck is not passed here, so it stays as that deck had it.
"""

from __future__ import annotations

import io
import zipfile

from pptx.parts.embeddedpackage import EmbeddedXlsxPart
from pptx.presentation import Presentation

from ..._common.archive import ZIP_EPOCH, part_bytes
from ..._common.xml_part import load_part_text

CORE_PART = "docProps/core.xml"
#: the elements of a workbook's core properties that say when it was written
TIMES = ("{http://purl.org/dc/terms/}created", "{http://purl.org/dc/terms/}modified")


def drop_workbook_times(deck: Presentation) -> None:
    """Take the times out of every chart workbook of `deck`, so the same numbers give the same bytes."""
    for part in deck.part.package.iter_parts():
        if isinstance(part, EmbeddedXlsxPart):
            part.blob = _without_times(part.blob)


def _without_times(workbook: bytes) -> bytes:
    """The workbook with no time of writing: none in its core properties, and `ZIP_EPOCH` on every entry."""
    packed = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(workbook)) as source, zipfile.ZipFile(packed, "w") as rewritten:
        for info in source.infolist():
            data = source.read(info)
            if info.filename == CORE_PART:
                data = _core_without_times(data)
            info.date_time = ZIP_EPOCH
            rewritten.writestr(info, data)
    return packed.getvalue()


def _core_without_times(core: bytes) -> bytes:
    root = load_part_text(core)
    for node in list(root):
        if node.tag in TIMES:
            root.remove(node)
    return part_bytes(root)
