"""Favourites: items a user starred, remembered per gallery.

Each gallery keeps its own list, under ``key`` in a store (per user by default; see
``ilp_gallery.gui.stores``). An item is remembered as ``"<source>:<field value>"``:
``field`` is ``"id"`` by default, ``"name"`` for items whose id changes with each
published version. Favourites of items not loaded now are kept.

Galleries open at once with the same key and store follow each other: starring in
one shows in the other.
"""

from __future__ import annotations

import json
import weakref
from typing import Iterable

from PySide6 import QtCore

from ..core.item import GalleryItem
from .stores import SettingsStore, Store

_OPEN: "weakref.WeakSet[Favourites]" = weakref.WeakSet()


class Favourites(QtCore.QObject):
    """A gallery's favourites.

    Args:
        key: Which list: each gallery its own ("motion_clips", "megascans").
        field: The item field that identifies it across versions.
        store: Where it's kept; oui's Settings for the user by default.

    Attributes:
        changed: The favourites changed; carries the items whose state changed.
    """

    changed = QtCore.Signal(list)

    def __init__(
        self,
        key: str = "default",
        *,
        field: str = "id",
        store: Store | None = None,
        parent: QtCore.QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.key = key
        self.field = field
        self.store = store if store is not None else SettingsStore()
        self._ids: set[str] = self._read()
        _OPEN.add(self)

    # -- identity --------------------------------------------------------
    def id_of(self, item: GalleryItem) -> str:
        try:
            value = item.value(self.field)
        except KeyError:
            value = item.id
        return f"{item.source}:{value}"

    def ids(self) -> set[str]:
        return set(self._ids)

    # -- reading ---------------------------------------------------------
    def __contains__(self, item: GalleryItem) -> bool:
        return self.id_of(item) in self._ids

    def is_favourite(self, item: GalleryItem) -> bool:
        return item in self

    def of(self, items: Iterable[GalleryItem]) -> list[GalleryItem]:
        """The favourites among ``items``."""
        return [it for it in items if it in self]

    # -- changing --------------------------------------------------------
    def set(self, items: GalleryItem | Iterable[GalleryItem], on: bool = True) -> list[GalleryItem]:
        """Star (``on``) or unstar ``items``; saved at once. Returns the items that changed."""
        items = [items] if isinstance(items, GalleryItem) else list(items)
        changed = [it for it in items if (it in self) != on]
        if not changed:
            return []
        keys = {self.id_of(it) for it in changed}
        self._ids = (self._ids | keys) if on else (self._ids - keys)
        self._write()
        self.changed.emit(changed)
        for other in list(_OPEN):          # another open gallery with the same list
            if other is not self and other.key == self.key and type(other.store) is type(self.store):
                other._ids = set(self._ids)
                other.changed.emit(changed)
        return changed

    def toggle(self, items: GalleryItem | Iterable[GalleryItem]) -> list[GalleryItem]:
        """Unstar if all of ``items`` are starred, else star them all."""
        items = [items] if isinstance(items, GalleryItem) else list(items)
        return self.set(items, not all(it in self for it in items))

    # -- store -----------------------------------------------------------
    def _store_key(self) -> str:
        return f"favourites.{self.key}"

    def _read(self) -> set[str]:
        try:
            data = json.loads(self.store.read(self._store_key()) or "[]")
        except (ValueError, TypeError):
            return set()
        return {str(x) for x in data} if isinstance(data, list) else set()

    def _write(self) -> None:
        self.store.write(self._store_key(), json.dumps(sorted(self._ids)))
