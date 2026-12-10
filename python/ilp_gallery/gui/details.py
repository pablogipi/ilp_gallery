"""The details pane: the current item's poster, name and fields, from oui's parts.

``detail_rows(item)`` is what the pane lists, and has no Qt in it: a record's
``display`` rows when its source gave them, otherwise its plain metadata values,
then its texture maps and resolutions. A tool replaces it with
``DetailsPane(rows=...)``, for instance to show the fields its publishing system
gives instead.

An item with more images than its poster (``metadata["images"]``, see
``item_images``) gets arrows under the preview to step through them, and a button
per group ("Renders", "Maps") when they come in several, as in Quixel Bridge.
"""

from __future__ import annotations

import os
from typing import Any, Callable

import oui
from PySide6 import QtCore, QtGui, QtWidgets

from ..core.categories import display_name, item_paths
from ..core.item import GalleryItem

#: metadata keys that are plumbing, not information
HIDDEN_META = {
    "source", "importer_version", "tile_aspect", "type_label", "category", "category_paths", "display",
    "asset_dir", "json", "json_mtime", "maps", "resolutions", "megascans_type", "collections",
    "images", "image_label", "image_group", "preview", "favourite",
}

Rows = list[tuple[str, str]]
Image = tuple["str | None", str, str]        # (path, None for the item's own poster; label; group)


def _plain(value: Any) -> str | None:
    if value is True:
        return "Yes"
    if value is False:
        return "No"
    if not isinstance(value, (str, int, float)):
        return None
    text = str(value).strip()
    return None if text.lower() in ("", "none", "undefined", "null") else text


def resolution_label(res: Any) -> str:
    """"4096x4096" -> "4K"; other values as they are."""
    try:
        w = int(str(res).lower().split("x")[0])
    except ValueError:
        return str(res)
    return f"{w // 1024}K" if w >= 1024 and w % 1024 == 0 else str(w)


def _map_label(name: str) -> str:
    """"albedo" -> "Albedo", "ao" -> "AO"; names with capitals as they are."""
    if not name.islower():
        return name
    return name.upper() if len(name) <= 2 else name.capitalize()


def detail_rows(item: GalleryItem) -> Rows:
    """The (label, value) rows the details pane lists for ``item``: its ``display``
    rows or plain metadata, then its texture ``maps`` and ``resolutions``."""
    display = item.display
    rows: Rows = []
    if isinstance(display, dict):                  # {"Version": "v003", ...} works too
        display = list(display.items())
    if display:
        rows = [(str(k), str(v)) for k, v in display]
    else:
        for key, value in item.metadata.items():
            if key in HIDDEN_META:
                continue
            text = _plain(value)
            if text is not None:
                rows.append((key.replace("_", " ").capitalize(), text))
    maps = [str(m) for m in item.metadata.get("maps") or () if m]
    if maps:
        rows.append(("Maps", ", ".join(_map_label(m) for m in maps)))
    res = [r for r in item.metadata.get("resolutions") or () if r]
    if res:
        rows.append(("Resolutions", " · ".join(resolution_label(r) for r in res)))
    return rows


def item_images(item: GalleryItem | None) -> list[Image]:
    """``item``'s images for the details pane: its own poster first (path None,
    labelled ``metadata["image_label"]``, in group ``metadata["image_group"]``),
    then ``metadata["images"]``: ``{"path", "label", "group"}`` dicts or bare paths."""
    if item is None:
        return []
    m = item.metadata
    own_group = str(m.get("image_group") or "")
    out: list[Image] = [(None, str(m.get("image_label") or ""), own_group)]
    for entry in m.get("images") or ():
        if isinstance(entry, dict) and entry.get("path"):
            out.append((str(entry["path"]), str(entry.get("label") or ""),
                        str(entry.get("group") or own_group)))
        elif isinstance(entry, str) and entry:
            out.append((entry, "", own_group))
    return out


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

    ``previewActivated(item)``: the preview was double-clicked (the browser views it).
    """

    previewActivated = QtCore.Signal(object)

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

        self.setFocusPolicy(QtCore.Qt.FocusPolicy.StrongFocus)
        self.preview = oui.MediaPreview(None, width="md")
        self.preview.setToolTip("Double-click to view; drag it out as from the gallery")
        self._press_at: QtCore.QPoint | None = None
        self._drag_data = None
        self.preview.installEventFilter(self)
        lay.addWidget(self.preview)

        # more images: a button per group, then arrows round the current one's label
        self._images: list[Image] = []
        self._image_group = ""
        self._image_index = 0
        self.images_bar = QtWidgets.QWidget()
        bar = QtWidgets.QHBoxLayout(self.images_bar)
        oui.space(self.images_bar, bar, margins=0, spacing="xs")
        self.image_groups_bar: oui.ButtonGroup | None = None
        self._groups_at = bar
        bar.addStretch(1)
        self.previous_image = oui.Button("", icon="UI_chevron_left", variant="ghost", size="sm",
                                         tooltip="Previous image")
        self.image_label = oui.Label("", variant="secondary")
        self.next_image = oui.Button("", icon="UI_chevron_right", variant="ghost", size="sm",
                                     tooltip="Next image")
        self.previous_image.clicked.connect(lambda: self.showImage(self._image_index - 1))
        self.next_image.clicked.connect(lambda: self.showImage(self._image_index + 1))
        bar.addWidget(self.previous_image)
        bar.addWidget(self.image_label)
        bar.addWidget(self.next_image)
        lay.addWidget(self.images_bar)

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
        """Show ``item``, or the empty page for None. The same item again (its poster
        arrived, say) keeps the image it shows."""
        same = item is not None and self._item is not None and item.id == self._item.id
        keep = (self._image_group, self._image_index) if same else None
        self._item = item
        self._empty.setVisible(item is None)
        self._scroll.setVisible(item is not None)
        self._set_images(item)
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
        if keep is not None and keep != (self._image_group, 0) and keep[0] in self.imageGroups():
            self.setImageGroup(keep[0])
            self.showImage(keep[1])

    # Tab reaches the pane (Enter runs the default exporter on its item); the browser's
    # pane tab and ring show where the focus is.

    def setDragData(self, fn) -> None:
        """``fn(item) -> QMimeData``: the preview drags its item out with that (the
        gallery's drag data, as a tile does); None: no drag."""
        self._drag_data = fn

    def eventFilter(self, watched: QtCore.QObject, event: QtCore.QEvent) -> bool:
        if watched is self.preview and self._item is not None:
            kind = event.type()
            if kind == QtCore.QEvent.Type.MouseButtonDblClick:
                self.previewActivated.emit(self._item)
                return True
            if kind == QtCore.QEvent.Type.MouseButtonPress and event.button() == QtCore.Qt.MouseButton.LeftButton:
                self._press_at = event.position().toPoint()
            elif kind == QtCore.QEvent.Type.MouseButtonRelease:
                self._press_at = None
            elif (kind == QtCore.QEvent.Type.MouseMove and self._press_at is not None
                  and event.buttons() & QtCore.Qt.MouseButton.LeftButton
                  and (event.position().toPoint() - self._press_at).manhattanLength()
                  >= QtWidgets.QApplication.startDragDistance()):
                self._press_at = None
                self._drag_preview()
                return True
        return super().eventFilter(watched, event)

    def _drag_preview(self) -> None:
        fn = getattr(self, "_drag_data", None)
        if fn is None or self._item is None:
            return
        mime = fn(self._item)
        if mime is None:
            return
        drag = QtGui.QDrag(self.preview)
        drag.setMimeData(mime)
        shot = self.preview.grab()
        if not shot.isNull():
            side = max(1, self.preview.width() // 3)      # a third of the preview, under the pointer
            drag.setPixmap(shot.scaled(side, side, QtCore.Qt.AspectRatioMode.KeepAspectRatio,
                                       QtCore.Qt.TransformationMode.SmoothTransformation))
        drag.exec(QtCore.Qt.DropAction.CopyAction)

    # --- more images -----------------------------------------------------------
    def imageGroups(self) -> list[str]:
        """The current item's image groups, in order ("Renders", "Maps")."""
        return list(dict.fromkeys(g for _p, _l, g in self._images))

    def imageGroup(self) -> str:
        return self._image_group

    def setImageGroup(self, group: str) -> None:
        """Show ``group``'s first image."""
        if group not in self.imageGroups():
            return
        self._image_group = group
        if self.image_groups_bar is not None:
            self.image_groups_bar.setChecked(self.imageGroups().index(group))
        self.showImage(0)

    def imageCount(self, group: str | None = None) -> int:
        """Images in ``group`` (default: all), the item's own poster included."""
        return len(self._images) if group is None else sum(1 for im in self._images if im[2] == group)

    def imageIndex(self) -> int:
        return self._image_index

    def showImage(self, index: int) -> None:
        """Show the current group's ``index``-th image, wrapping round."""
        images = [im for im in self._images if im[2] == self._image_group]
        if self._item is None or not images:
            return
        self._image_index = index % len(images)
        path, _label, _group = images[self._image_index]
        self.preview.setMedia(self._media_for(self._item) if path is None else oui.Media(path))
        self._update_image_label()

    def _update_image_label(self) -> None:
        images = [im for im in self._images if im[2] == self._image_group]
        if not images:
            self.image_label.setText("")
            return
        label = images[self._image_index][1]
        count = f"{self._image_index + 1} of {len(images)}"
        self.image_label.setText(f"{label} · {count}" if label else count)
        many = len(images) > 1
        self.previous_image.setEnabled(many)
        self.next_image.setEnabled(many)

    def _set_images(self, item: GalleryItem | None) -> None:
        self._images = item_images(item)
        self._image_index = 0
        groups = self.imageGroups()
        self._image_group = groups[0] if groups else ""
        if self.image_groups_bar is not None:
            self._groups_at.removeWidget(self.image_groups_bar)
            self.image_groups_bar.deleteLater()
            self.image_groups_bar = None
        if len(groups) > 1:
            self.image_groups_bar = oui.ButtonGroup(
                *(oui.Button(g or "Images", size="sm") for g in groups), exclusive=True)
            self.image_groups_bar.setChecked(0)
            self.image_groups_bar.checkedChanged.connect(self._group_picked)
            self._groups_at.insertWidget(0, self.image_groups_bar)
        self.images_bar.setVisible(len(self._images) > 1)
        self._update_image_label()

    def _group_picked(self, index: int) -> None:
        groups = self.imageGroups()
        if 0 <= index < len(groups) and groups[index] != self._image_group:
            self.setImageGroup(groups[index])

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
