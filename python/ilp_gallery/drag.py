"""Drag handlers: what a drag out of the gallery carries.

Shared by both UIs (``ilp_gallery.gui`` on oui and the older ``ilp_gallery.ui``);
Qt core only. Exporters, which used to live here too, are in
``ilp_gallery.core.exporters``.

Drag handlers
-------------
::

    def nuke_read_paths(items):
        return [texture_files(it, ["albedo"])["albedo"] for it in items]

    gallery.register_drag_handler(nuke_read_paths)

A handler gets the dragged items and returns any of:

* a list of file paths: sent as file URLs + plain text (what DCCs accept for drops)
* a ``str``: plain text
* a ``dict`` ``{mime_type: str | bytes}``
* a ``QMimeData``
* ``None``: nothing to add

Results of all handlers are merged on top of the default (file URLs of
``item.path`` + the JSON records); ``replace_default=True`` drops the default
file URLs and text. The JSON records are always kept: the drawer reads them.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Callable, Iterable

from PySide6.QtCore import QMimeData, QUrl

from .core.item import GalleryItem

MIME_ITEMS = "application/x-ilp-gallery-items"


def current_host() -> str:
    """The application the gallery runs in: "houdini", "maya", "nuke" or "standalone"."""
    import sys

    for module, name in (("hou", "houdini"), ("maya.cmds", "maya"), ("nuke", "nuke")):
        if module in sys.modules:
            return name
    for module, name in (("hou", "houdini"), ("maya.cmds", "maya"), ("nuke", "nuke")):
        try:
            __import__(module)
            return name
        except ImportError:
            continue
    return "standalone"


@dataclass
class DragHandler:
    fn: Callable[[list[GalleryItem]], Any]
    replace_default: bool = False
    sources: tuple[str, ...] | None = None
    hosts: tuple[str, ...] | None = None     # "houdini", "nuke", "maya", "standalone"; None = any

    def applies(self, host: str | None) -> bool:
        return self.hosts is None or host is None or host in self.hosts


def default_mime(items: list[GalleryItem]) -> QMimeData:
    md = QMimeData()
    md.setUrls([QUrl.fromLocalFile(it.path) for it in items])
    md.setText("\n".join(it.path for it in items))
    md.setData(MIME_ITEMS, json.dumps([it.to_dict() for it in items]).encode())
    return md


def _merge(md: QMimeData, result: Any) -> None:
    if result is None:
        return
    if isinstance(result, QMimeData):
        for fmt in result.formats():
            md.setData(fmt, result.data(fmt))
        if result.hasUrls():
            md.setUrls(result.urls())
        return
    if isinstance(result, str):
        md.setText(result)
        return
    if isinstance(result, dict):
        for mime, value in result.items():
            if mime == "text/plain":
                md.setText(str(value))
            elif mime == "text/uri-list" and isinstance(value, (list, tuple)):
                md.setUrls([QUrl.fromLocalFile(str(v)) for v in value])
            else:
                md.setData(mime, value if isinstance(value, bytes) else str(value).encode())
        return
    if isinstance(result, (list, tuple)):
        paths = [str(p) for p in result if p]
        md.setUrls([QUrl.fromLocalFile(p) for p in paths])
        md.setText("\n".join(paths))
        return
    raise TypeError(f"Drag handler returned unsupported {type(result).__name__}")


def build_mime(items: list[GalleryItem], handlers: Iterable[DragHandler], log=None,
               host: str | None = None) -> QMimeData:
    """Drag data for ``items``: the default data plus what the handlers for ``host``
    add (handlers registered for other hosts are skipped)."""
    handlers = [h for h in handlers if h.applies(host)]
    replace = any(h.replace_default for h in handlers)
    md = QMimeData() if replace else default_mime(items)
    for h in handlers:
        chosen = [it for it in items if h.sources is None or it.source in h.sources]
        if not chosen:
            continue
        try:
            _merge(md, h.fn(chosen))
        except Exception as exc:  # a broken handler must not kill the drag
            if log:
                log(f"Drag handler {getattr(h.fn, '__name__', h.fn)} failed: {exc}")
    if not md.hasFormat(MIME_ITEMS):  # always kept: the drawer (and other galleries) read it
        md.setData(MIME_ITEMS, json.dumps([it.to_dict() for it in items]).encode())
    return md
