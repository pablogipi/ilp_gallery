"""Export callbacks and drag handlers: how tools plug their own code into the gallery.

Exporters
---------
::

    def ingest(json_file, log):              # `log` is optional: add it to get the Export log
        log(f"ingesting {json_file}")
        my_pipeline.ingest_megascans(json_file)

    gallery.register_exporter(ingest, label="Ingest into project", arg="json", default=True)

* ``arg`` picks what the callback receives per item: ``"item"`` (the GalleryItem),
  a field (``"path"``, ``"id"``, ``"name"``, ``"thumbnail"``) or a metadata key
  (``"json"``, ``"asset_dir"``, anything your source put in ``metadata``).
* ``batch=True`` calls it once with the list of values instead of once per item.
* ``threaded=True`` (default) runs it on a worker thread so the UI stays responsive
  and Stop works between items. Use ``threaded=False`` for code that must run on
  the host's main thread (``hou``, ``maya.cmds``, ``nuke`` scene edits).
* ``sources=["megascans"]`` limits it to items from those data sources.
* Return ``False`` or raise to mark the item as failed. ``print`` output is not
  captured; use ``log``.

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

from ..core.exporters import CommandExporter, Exporter  # noqa: F401  (moved to core)
from ..core.item import GalleryItem

MIME_ITEMS = "application/x-ilp-gallery-items"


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
