"""The drawer's entries: chosen items, by a key that survives new versions.

Qt-free, shared by both UIs. See ``ilp_gallery.gui.drawer`` (oui) and
``ilp_gallery.ui.drawer`` (older widget) for the drawer itself.

Each entry is identified by one record field, ``key`` (default ``"name"``), not by
its path: a newly published version gets a new path but keeps its name. An entry
also stores the path it was added with and an enabled flag. Against the library
an entry is:

* ``ok``        the key is in the library and the stored path matches
* ``outdated``  the key is in the library with a different path (newer version)
* ``missing``   the key is not in the library (kept, shown greyed out)
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Iterable

from .item import GalleryItem

STATE_OK, STATE_OUTDATED, STATE_MISSING = "ok", "outdated", "missing"



@dataclass(frozen=True)
class DrawerEntry:
    key: str            # identity: the value of the drawer's key field (e.g. the clip name)
    path: str = ""      # the path stored with the entry; may lag behind the library
    enabled: bool = True


def as_entry(value) -> DrawerEntry:
    """DrawerEntry from an entry, a dict, a (key, path[, enabled]) tuple or a bare key."""
    if isinstance(value, DrawerEntry):
        return value
    if isinstance(value, dict):
        return DrawerEntry(str(value["key"]), str(value.get("path", "")), bool(value.get("enabled", True)))
    if isinstance(value, (tuple, list)):
        return DrawerEntry(str(value[0]), str(value[1]) if len(value) > 1 else "",
                           bool(value[2]) if len(value) > 2 else True)
    return DrawerEntry(str(value))


def _norm(path: str) -> str:
    return os.path.normpath(os.path.expandvars(path)) if path else ""


def library_path(item: GalleryItem, path_key: str = "path") -> str:
    """The value an entry's path is compared with ("" if the item lacks the field)."""
    try:
        value = item.value(path_key)
    except KeyError:
        return ""
    return "" if value is None else str(value)


def entry_state(entry: DrawerEntry, item: GalleryItem | None, path_key: str = "path") -> str:
    if item is None:
        return STATE_MISSING
    return STATE_OK if _norm(entry.path) == _norm(library_path(item, path_key)) else STATE_OUTDATED


def build_key_index(items: Iterable[GalleryItem], key: str) -> tuple[dict[str, GalleryItem], list[str]]:
    """{key value: item} for ``items``, plus the key values used by more than one item
    (the last one wins, matching how the library treats duplicate ids)."""
    index: dict[str, GalleryItem] = {}
    dupes: set[str] = set()
    for it in items:
        try:
            k = it.value(key)
        except KeyError:
            continue
        if k in (None, ""):
            continue
        k = str(k)
        if k in index:
            dupes.add(k)
        index[k] = it
    return index, sorted(dupes)
