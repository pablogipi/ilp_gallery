"""The details pane: the current item's poster, name and fields, from oui's parts.

``detail_rows(item)`` is what the pane lists, and has no Qt in it: a record's
``display`` rows when its source gave them, otherwise its plain metadata values. A
tool replaces it with ``DetailsPane(rows=...)``, for instance to show the fields
its publishing system gives instead.
"""

from __future__ import annotations

import os
from typing import Any, Callable

import oui
from PySide6 import QtCore, QtWidgets

from ..core.categories import display_name, item_paths
from ..core.item import GalleryItem

#: metadata keys that are plumbing, not information
HIDDEN_META = {
    "source", "importer_version", "tile_aspect", "type_label", "category", "category_paths", "display",
    "asset_dir", "json", "json_mtime", "maps", "resolutions", "megascans_type", "collections",
    "images", "image_label", "image_group", "preview", "favourite",
}

Rows = list[tuple[str, str]]


def _plain(value: Any) -> str | None:
    if value is True:
        return "Yes"
    if value is False:
        return "No"
    if not isinstance(value, (str, int, float)):
        return None
    text = str(value).strip()
    return None if text.lower() in ("", "none", "undefined", "null") else text


def detail_rows(item: GalleryItem) -> Rows:
    """The (label, value) rows the details pane lists for ``item``."""
    display = item.display
    if display:
        return [(str(k), str(v)) for k, v in display]
    rows: Rows = []
    for key, value in item.metadata.items():
        if key in HIDDEN_META:
            continue
        text = _plain(value)
        if text is not None:
            rows.append((key.replace("_", " ").capitalize(), text))
    return rows


def category_places(item: GalleryItem) -> list[str]:
    """Where ``item`` sits in the category tree, one line per path: "Surfaces › Rock › Cliff"."""
    return [" › ".join(display_name(seg, d) for d, seg in enumerate(path)) for path in item_paths(item)]


def poster_path(item: GalleryItem | None) -> str | None:
    """The image a grid tile and the details pane show for ``item``: its thumbnail,
    else the item itself when it is an image."""
    if item is None:
        return None
    if item.thumbnail:
        return os.path.expandvars(os.path.expanduser(item.thumbnail))
    if item.type == "image":
        return item.path
    return None


def item_media(item: GalleryItem | None) -> oui.Media | None:
    """``item``'s poster as an ``oui.Media``, for a Grid's ``media=`` and the details pane."""
    path = poster_path(item)
    return oui.Media(path) if path else None


class DetailsPane(QtWidgets.QWidget):
    """The current item's poster, name, type, categories, fields, description and tags.

    Args:
        rows: What the field list shows for an item: ``(label, value)`` pairs.
            ``detail_rows`` by default.
        media: The item's ``oui.Media``. ``item_media`` by default.
    """

    def __init__(
        self,
        *,
        rows: Callable[[GalleryItem], Rows] = detail_rows,
        media: Callable[[GalleryItem], oui.Media | None] = item_media,
        parent: QtWidgets.QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._rows_for = rows
        self._media_for = media
        self._item: GalleryItem | None = None

        outer = QtWidgets.QVBoxLayout(self)
        oui.space(self, outer, margins=0, spacing=0)
        self._empty = oui.Empty("No item selected", icon="UI_grid",
                                text="Select an item to see its details.")
        outer.addWidget(self._empty)

        self._scroll = QtWidgets.QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        self._scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(body)
        oui.space(body, lay, margins="md", spacing="md")

        self.preview = oui.MediaPreview(None, width="md")
        lay.addWidget(self.preview)

        head = QtWidgets.QVBoxLayout()
        oui.space(body, head, margins=0, spacing="xs")
        self.name = oui.Label("", variant="title", elide=True)   # full name in its tooltip
        self.kind = oui.Label("", variant="secondary")
        self.kind_row = QtWidgets.QHBoxLayout()                  # the type, then addHeaderWidget()s
        oui.space(body, self.kind_row, margins=0, spacing="xs")
        self.kind_row.addWidget(self.kind, 1)
        self.place = oui.Label("", variant="secondary")
        self.place.setWordWrap(True)
        head.addWidget(self.name)
        head.addLayout(self.kind_row)
        head.addWidget(self.place)
        lay.addLayout(head)

        self._fields = QtWidgets.QWidget()
        self._grid = QtWidgets.QGridLayout(self._fields)
        oui.space(self._fields, self._grid, margins=0, horizontal="md", vertical="xs")
        self._grid.setColumnStretch(1, 1)
        lay.addWidget(self._fields)

        self.description = oui.Label("")
        self.description.setWordWrap(True)
        lay.addWidget(self.description)

        self._tags = QtWidgets.QWidget()
        self._tag_flow = oui.FlowLayout(spacing="xs", parent=self._tags)
        lay.addWidget(self._tags)
        lay.addStretch(1)

        self._scroll.setWidget(body)
        outer.addWidget(self._scroll)
        self.setItem(None)

    def addHeaderWidget(self, widget: QtWidgets.QWidget) -> None:
        """Put ``widget`` on the line under the item's name, at its end (e.g. the
        Favourite toggle)."""
        self.kind_row.addWidget(widget, 0, QtCore.Qt.AlignmentFlag.AlignVCenter)

    def item(self) -> GalleryItem | None:
        return self._item

    def setItem(self, item: GalleryItem | None) -> None:
        """Show ``item``, or the empty page for None."""
        self._item = item
        self._empty.setVisible(item is None)
        self._scroll.setVisible(item is not None)
        if item is None:
            self.preview.setMedia(None)
            return
        self.preview.setMedia(self._media_for(item))
        self.name.setText(item.name)
        self.name.setToolTip(item.name)
        self.kind.setText(item.type_label)
        place = "\n".join(category_places(item))
        self.place.setText(place)
        self.place.setVisible(bool(place))
        self._fill_fields(self._rows_for(item))
        self.description.setText(item.description)
        self.description.setVisible(bool(item.description))
        self._fill_tags(item.tags)

    def _fill_fields(self, rows: Rows) -> None:
        while self._grid.count():
            w = self._grid.takeAt(0).widget()
            if w is not None:
                w.deleteLater()
        for r, (key, value) in enumerate(rows):
            k = oui.Label(key, variant="secondary")
            v = oui.Label(value)
            v.setWordWrap(True)
            v.setMinimumWidth(1)        # a long unbroken value wraps where it can, never widens the pane
            v.setTextInteractionFlags(QtCore.Qt.TextInteractionFlag.TextSelectableByMouse)
            self._grid.addWidget(k, r, 0, QtCore.Qt.AlignmentFlag.AlignTop)
            self._grid.addWidget(v, r, 1)
        self._fields.setVisible(bool(rows))

    def _fill_tags(self, tags: list[str]) -> None:
        while self._tag_flow.count():
            w = self._tag_flow.takeAt(0).widget()
            if w is not None:
                w.deleteLater()
        for t in tags:
            self._tag_flow.addWidget(oui.Badge(t, variant="secondary"))
        self._tags.setVisible(bool(tags))
