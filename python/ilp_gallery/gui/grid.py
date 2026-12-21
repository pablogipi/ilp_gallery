"""GalleryGrid: oui's Grid, with what a gallery needs on top.

oui's ``Grid`` draws the tiles: the poster, the title, the placeholder, hover and
selection, and the filmstrip scrub under the mouse. ``GalleryGrid`` keeps all of
that and adds:

* **Tile size**: ``setTileWidth()``, driven by the ``TileSizeWheel`` or Ctrl + scroll
  over the grid; ``tileWidthChanged`` reports it.
* **Outline**: a ring round a tile's picture in an oui colour, from ``outline(item)``
* **Badges**: small icons over a tile's top-right corner, from ``badges(item)``
  (e.g. ``GALLERY_star_filled`` for a favourite).
* **Drag**: dragging selected tiles out carries ``Gallery.drag_mime(items)``: file
  URLs, the JSON records and what the gallery's drag handlers add, so a drop into
  Houdini, Maya, Nuke or another gallery's drawer works.
* **Posters and strips made for movies**, through the gallery's ``MediaCache``.

oui's Grid has no public hooks for these yet; the few internals they need are all
in ``_oui_private``.
"""

from __future__ import annotations

import os
from typing import Any, Callable, Iterable

import oui
from PySide6 import QtCore, QtGui, QtWidgets

from ..core.item import GalleryItem
from . import _oui_private as P
from .gallery import Gallery

Badges = Callable[[GalleryItem], Iterable[str]]

TILE_MIN, TILE_MAX = 90, 420


def _view_class() -> type:
    """oui's tile view, plus drag, badges and Ctrl + scroll. Built once, on first use:
    its base is oui's private view class."""
    global _VIEW
    if _VIEW is not None:
        return _VIEW
    base = P.tile_view_base()

    class _TileView(base):
        def __init__(self, *args: Any, grid: "GalleryGrid", **kw: Any) -> None:
            super().__init__(*args, **kw)
            self._grid = grid
            self._press: QtCore.QPoint | None = None

        # drag ---------------------------------------------------------
        def mousePressEvent(self, e: QtGui.QMouseEvent) -> None:
            self._press = e.position().toPoint() if e.button() == QtCore.Qt.MouseButton.LeftButton else None
            self._finish_gesture()                 # a drag's lost release: start afresh
            super().mousePressEvent(e)

        def mouseMoveEvent(self, e: QtGui.QMouseEvent) -> None:
            if (
                self._press is not None
                and e.buttons() & QtCore.Qt.MouseButton.LeftButton
                and (e.position().toPoint() - self._press).manhattanLength()
                >= QtWidgets.QApplication.startDragDistance()
                and self.indexAt(self._press).isValid()
            ):
                self._press = None
                self._grid.startDrag()
                self._finish_gesture()
                return
            super().mouseMoveEvent(e)

        def _finish_gesture(self) -> None:
            """End the view's press gesture. QDrag.exec() runs its own event loop and takes
            the mouse release, so the view never saw it: left as is, its next press carried
            on the old gesture (a range from the dragged tile, or the old tile again)."""
            if self.state() != QtWidgets.QAbstractItemView.State.NoState:
                self.setState(QtWidgets.QAbstractItemView.State.NoState)
            grabber = QtWidgets.QWidget.mouseGrabber()
            if grabber is not None and (grabber is self or grabber is self.viewport()):
                grabber.releaseMouse()

        def mouseReleaseEvent(self, e: QtGui.QMouseEvent) -> None:
            self._press = None
            super().mouseReleaseEvent(e)

        # Ctrl + scroll: tile size --------------------------------------
        def wheelEvent(self, e: QtGui.QWheelEvent) -> None:
            if e.modifiers() & QtCore.Qt.KeyboardModifier.ControlModifier:
                delta = e.angleDelta().y()
                if delta:
                    self._grid.stepTileWidth(1 if delta > 0 else -1)
                e.accept()
                return
            super().wheelEvent(e)

        # badges --------------------------------------------------------
        def paintEvent(self, e: QtGui.QPaintEvent) -> None:
            super().paintEvent(e)
            self._grid._paint_badges(self, e.rect())

    _VIEW = _TileView
    return _VIEW


_VIEW: type | None = None


class GalleryGrid(oui.Grid):
    """A gallery's items as oui tiles, with a tile size, badges and drag.

    Args:
        gallery: The Gallery shown: its rows, menu, double-click, shortcuts, media
            and drag handlers.
        title: The field under each tile.
        outline: An oui colour token to ring an item's picture with, or None
            (``GalleryBrowser``: blue in the drawer, amber in it but disabled).
        badges: An item's badge icon names, drawn right to left from its tile's
            top-right corner.
        tile_width: The tiles' picture width to start with; None for the theme's.
        tile_aspect: The pictures' width over height, the same for every tile: 1 for
            square thumbnails (Megascans' spheres); "auto" for the posters' own shape
            (read from the first few once they're in); None for oui's 16:9. Pictures
            cover their frame, so a poster of another shape is cropped.
        media: An item's ``oui.Media``; the gallery's ``MediaCache`` by default.
        **kw: Any other ``oui.Grid`` argument (``status=``, ``empty=``, ...).
    """

    tileWidthChanged = QtCore.Signal(int)
    dragStarted = QtCore.Signal(list)

    def __init__(
        self,
        gallery: Gallery,
        *,
        title: str = "name",
        badges: Badges | None = None,
        outline: Callable[[GalleryItem], str | None] | None = None,
        tile_width: int | None = None,
        tile_aspect: float | str | None = None,
        media: Callable[[GalleryItem], oui.Media | None] | None = None,
        **kw: Any,
    ) -> None:
        P.check()
        self.gallery = gallery
        self._badges: Badges = badges or (lambda item: ())
        self._outline = outline or (lambda item: None)
        kw.setdefault("menu", gallery.menu)
        kw.setdefault("activate", gallery.activate())
        kw.setdefault("shortcuts", gallery.shortcut_commands())
        super().__init__(gallery.rows, title=title,
                         media=media if media is not None else gallery.media_cache.media, **kw)
        self._view_ = P.view_of(self)
        self._view_.setDragEnabled(False)          # our own drag: the data comes from the gallery
        gallery.media_cache.changed.connect(self._view_.viewport().update)
        gallery.commandsChanged.connect(lambda: self.setShortcuts(gallery.shortcut_commands()))
        self._tile_aspect: float | None = None
        self._auto_aspect = tile_aspect == "auto"
        if self._auto_aspect:                       # from the first posters, once they're in
            gallery.rows.rowsChanged.connect(self._guess_aspect)
            self._guess_aspect()
        elif tile_aspect is not None:
            self.setTileAspect(tile_aspect)
        if tile_width is not None:
            self.setTileWidth(tile_width)

    def _make_view(self):  # oui calls it while building the Grid
        return P.make_view(self, _view_class(), grid=self)

    def view(self) -> QtWidgets.QListView:
        """The Qt view under the grid (for event filters, scrolling)."""
        return self._view_

    # -- tile size -------------------------------------------------------
    def tileWidth(self) -> int:
        return P.tile_width(self)

    def setTileWidth(self, width: int | None) -> None:
        """The tiles' picture width in px (kept within TILE_MIN..TILE_MAX), None for the theme's."""
        if width is not None:
            width = max(TILE_MIN, min(TILE_MAX, int(width)))
        before = self.tileWidth()
        P.set_tile_width(self, width)
        now = self.tileWidth()
        if now != before:
            self.tileWidthChanged.emit(now)

    def tileAspect(self) -> float | None:
        """The pictures' width over height; None for oui's 16:9."""
        return self._tile_aspect

    def setTileAspect(self, aspect: float | None) -> None:
        if aspect is not None and not aspect > 0:
            raise ValueError(f"a tile aspect is a positive number, not {aspect!r}")
        self._tile_aspect = None if aspect is None else float(aspect)
        P.set_tile_aspect(self, self._tile_aspect)

    #: posters read for tile_aspect="auto"
    AUTO_SAMPLES = 8

    def _guess_aspect(self, *args) -> None:
        """tile_aspect="auto": the posters' own shape, from the headers of the first few
        (their middle one): the first time there are posters to read."""
        if not self._auto_aspect:
            return
        from .details import poster_path
        aspects: list[float] = []
        for item in self.gallery.rows.rows():
            path = poster_path(item)
            if not path or not os.path.isfile(path):
                continue
            size = QtGui.QImageReader(path).size()
            if size.isValid() and size.height() > 0:
                aspects.append(size.width() / size.height())
            if len(aspects) >= self.AUTO_SAMPLES:
                break
        if not aspects:
            return                                  # no posters yet: try with the next rows
        self._auto_aspect = False
        try:
            self.gallery.rows.rowsChanged.disconnect(self._guess_aspect)
        except (RuntimeError, TypeError):
            pass
        self.setTileAspect(round(sorted(aspects)[len(aspects) // 2], 3))

    def stepTileWidth(self, steps: int) -> None:
        """Bigger (positive) or smaller tiles, a tenth of a step each."""
        self.setTileWidth(self.tileWidth() + steps * 10)

    # -- rows ------------------------------------------------------------
    def rowAt(self, where: QtCore.QPoint | QtCore.QModelIndex) -> GalleryItem | None:
        """The item at a viewport position, or shown by an index."""
        index = self._view_.indexAt(where) if isinstance(where, QtCore.QPoint) else where
        key = P.key_at(index)
        if key is None:
            return None
        try:
            return self.gallery.rows.row(key)
        except KeyError:
            return None

    # -- badges ----------------------------------------------------------
    def setBadges(self, badges: Badges | None) -> None:
        self._badges = badges or (lambda item: ())
        self._view_.viewport().update()

    def setOutline(self, outline: Callable[[GalleryItem], str | None] | None) -> None:
        """``outline(item)``: an oui colour token to ring the tile's picture with
        ("severity.info"), or None; for a state seen at a glance (in the drawer)."""
        self._outline = outline or (lambda item: None)
        self._view_.viewport().update()

    def outline(self, item: GalleryItem) -> str | None:
        try:
            return self._outline(item) or None
        except Exception:
            return None

    def badges(self, item: GalleryItem) -> list[str]:
        try:
            return [b for b in self._badges(item) if b]
        except Exception:
            return []

    def _paint_badges(self, view: QtWidgets.QListView, area: QtCore.QRect) -> None:
        model = view.model()
        if model is None:
            return
        theme = oui.theme(view)
        side = theme.px("size.md")
        pad = theme.px("space.xs")
        chip = oui.color("surface.raised", theme=theme)
        chip.setAlphaF(0.85)
        painter: QtGui.QPainter | None = None
        for r in range(model.rowCount()):
            index = model.index(r, 0)
            tile = view.visualRect(index)
            if not tile.isValid() or not tile.intersects(area):
                continue
            item = self.rowAt(index)
            names = self.badges(item) if item is not None else []
            ring = self.outline(item) if item is not None else None
            if not names and not ring:
                continue
            if painter is None:
                painter = QtGui.QPainter(view.viewport())
                painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
                painter.setPen(QtCore.Qt.PenStyle.NoPen)
            frame = P.frame_in(view, tile, theme)
            if ring:                                       # a ring round the picture
                try:
                    pen = QtGui.QPen(oui.color(ring, theme=theme), 2)
                except Exception:
                    pen = None
                if pen is not None:
                    painter.setPen(pen)
                    painter.setBrush(QtCore.Qt.BrushStyle.NoBrush)
                    radius = theme.px("radius.control")
                    painter.drawRoundedRect(QtCore.QRectF(frame).adjusted(1, 1, -1, -1), radius, radius)
                    painter.setPen(QtCore.Qt.PenStyle.NoPen)
            x = frame.right() - pad - side
            for name in names:
                box = QtCore.QRect(x - 2, frame.top() + pad - 2, side + 4, side + 4)
                painter.setBrush(chip)
                painter.drawRoundedRect(box, theme.px("radius.badge"), theme.px("radius.badge"))
                try:
                    oui.icon(name, theme=theme).paint(painter, box.adjusted(2, 2, -2, -2))
                except Exception:
                    pass
                x -= side + pad + 4
        if painter is not None:
            painter.end()

    # -- drag ------------------------------------------------------------
    def startDrag(self) -> QtGui.QDrag | None:
        """Drag the selected items out. Returns the QDrag (already run)."""
        items = self.gallery.selected_items()
        if not items:
            return None
        self.dragStarted.emit(items)
        drag = QtGui.QDrag(self)
        drag.setMimeData(self.gallery.drag_mime(items))
        pixmap = self._drag_pixmap(items)
        if pixmap is not None:
            drag.setPixmap(pixmap)
            drag.setHotSpot(QtCore.QPoint(pixmap.width() // 2, pixmap.height() // 2))
        if not getattr(self, "_no_exec", False):
            drag.exec(QtCore.Qt.DropAction.CopyAction)
        return drag

    def _drag_pixmap(self, items: list[GalleryItem]) -> QtGui.QPixmap | None:
        """The first dragged tile as the view draws it, a little see-through."""
        rows = {it.id for it in items}                 # the gallery's rows are keyed by id
        model = self._view_.model()
        for r in range(model.rowCount()):
            index = model.index(r, 0)
            if P.key_at(index) in rows:
                rect = self._view_.visualRect(index)
                if not rect.isValid() or rect.isEmpty():
                    continue
                shot = self._view_.viewport().grab(rect)
                faded = QtGui.QPixmap(shot.size())
                faded.setDevicePixelRatio(shot.devicePixelRatio())
                faded.fill(QtCore.Qt.GlobalColor.transparent)
                p = QtGui.QPainter(faded)
                p.setOpacity(0.8)
                p.drawPixmap(0, 0, shot)
                p.end()
                return faded
        return None
