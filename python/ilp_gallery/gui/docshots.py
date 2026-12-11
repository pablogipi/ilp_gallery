"""Pictures of a gallery window for its docs: whole-window shots with numbered callouts, and
crops of one part.

A tool's docs show its own window with its own data, so the pictures are made where that data
is, by a script the tool keeps beside its docs (ilp_gallery's is ``tools/docs_media.py``)::

    from ilp_gallery.gui import docshots

    window = make_window(...)
    docshots.settle(window, size=(1400, 820))           # shown, laid out, thumbnails in
    docshots.callouts(window, docshots.window_parts(window), "docs/media/window.png")
    docshots.crop(window, window.browser.drawer_pane, "docs/media/drawer.png")

The pictures go in the package's ``docs/media/``; a page shows one with
``![The window](../media/window.png)``. ``offscreen()``, called first, draws them without a
display, at the size given.
"""

from __future__ import annotations

import os
import time
from collections.abc import Iterable, Sequence

import oui
from PySide6 import QtCore, QtGui, QtWidgets

SCREEN = (2400, 1600)                  # the offscreen screen: big enough for any window shot

Part = tuple[QtWidgets.QWidget, str]   # a widget, and where on it its number goes
WHERE = ("center", "top", "top-left", "top-right", "left", "right", "bottom")


def offscreen(dpr: float = 1) -> None:
    """Draws without a display, on a screen of SCREEN size (Qt's offscreen one is 800 x 800,
    and a window can't be bigger than its screen). Call before the QApplication is made;
    a QT_QPA_PLATFORM other than plain ``offscreen`` wins."""
    if os.environ.get("QT_QPA_PLATFORM", "offscreen") != "offscreen":
        return
    import json
    import tempfile
    config = os.path.join(tempfile.mkdtemp(prefix="docshots_"), "screen.json")
    with open(config, "w") as fh:
        json.dump({"screens": [{"name": "docs", "x": 0, "y": 0, "width": SCREEN[0],
                                "height": SCREEN[1], "logicalDpi": 96, "dpr": dpr}]}, fh)
    os.environ["QT_QPA_PLATFORM"] = f"offscreen:configfile={config}"


def settle(window: QtWidgets.QWidget, size: tuple[int, int] | None = None, seconds: float = 1.5,
           until=None) -> None:  # fmt: skip
    """Shows `window` at `size` and runs the event loop for `seconds` (thumbnails load, panes
    fold), or until `until()` is true, at most twice that."""
    app = QtWidgets.QApplication.instance()
    window.show()
    app.processEvents()
    if size:                                       # after show: a window restores its saved size
        window.resize(*size)
    end = time.monotonic() + seconds * (2 if until else 1)
    while time.monotonic() < end:
        app.processEvents(QtCore.QEventLoop.ProcessEventsFlag.AllEvents, 20)
        if until is not None and until():
            break
        time.sleep(0.01)
    for _ in range(5):
        app.processEvents()
        # outside exec() deleteLater waits for ever: widgets put out of the way would show
        app.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)


def window_parts(window) -> list[Part]:
    """A GalleryWindow's parts, in the order its guide numbers them: categories, search,
    filters, tiles, tile size, drawer, preview, log, the main action. Parts the window hasn't
    got (no drawer, a folded pane) are left out, so number them in the page as shown."""
    b = window.browser
    filters = next((w for w in b.toolbar.findChildren(QtWidgets.QAbstractButton)
                    if "Filters" in w.text()), None)
    parts: list[tuple[QtWidgets.QWidget | None, str]] = [
        (getattr(b, "tree_pane", None), "center"),
        (b._search_field, "center"),
        (filters, "top"),
        (b.items_pane, "center"),
        (b.wheel, "bottom"),
        (getattr(b, "drawer_pane", None), "top-right"),
        (b.details_pane, "center"),
        (b.log_pane, "right"),
        (getattr(window, "export_button", None), "left"),
    ]
    return [(w, where) for w, where in parts if w is not None and w.isVisible()]


def _badge_at(rect: QtCore.QRect, where: str, r: int) -> QtCore.QPoint:
    c = rect.center()
    return {
        "center": c,
        "top": QtCore.QPoint(c.x(), rect.top() - r + 2),
        "bottom": QtCore.QPoint(c.x(), rect.bottom() + r - 2),
        "top-left": QtCore.QPoint(rect.left() + r + 6, rect.top() + r + 6),
        "top-right": QtCore.QPoint(rect.right() - r - 6, rect.top() + r + 6),
        "left": QtCore.QPoint(rect.left() - r - 4, c.y()),
        "right": QtCore.QPoint(rect.right() + r + 4, c.y()),
    }[where]


def callouts(window: QtWidgets.QWidget, parts: Iterable[Part], path: str,
             numbers: Sequence[str] | None = None, outline: bool = True) -> QtGui.QPixmap:  # fmt: skip
    """Saves `window`'s picture to `path` with a numbered badge on each of `parts` (1, 2, … or
    `numbers`), each part outlined; returns the picture."""
    parts = list(parts)
    shot = window.grab()
    ratio = shot.devicePixelRatio()
    accent = QtGui.QColor(oui.color("severity.info"))
    p = QtGui.QPainter(shot)
    p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
    font = QtGui.QFont(window.font())
    font.setBold(True)
    font.setPixelSize(15)
    p.setFont(font)
    r = 14                                         # big enough to read at a page's width
    rects = []
    for widget, _where in parts:
        top_left = widget.mapTo(window, QtCore.QPoint(0, 0))
        rects.append(QtCore.QRect(top_left, widget.size()))
    if outline:
        pen = QtGui.QPen(accent, 1.5, QtCore.Qt.PenStyle.DashLine)
        p.setPen(pen)
        p.setBrush(QtCore.Qt.BrushStyle.NoBrush)
        for rect in rects:
            p.drawRoundedRect(QtCore.QRectF(rect).adjusted(1, 1, -1, -1), 4, 4)
    for i, ((_w, where), rect) in enumerate(zip(parts, rects)):
        label = numbers[i] if numbers else str(i + 1)
        at = _badge_at(rect, where, r)
        at.setX(max(r + 1, min(int(shot.width() / ratio) - r - 1, at.x())))
        at.setY(max(r + 1, min(int(shot.height() / ratio) - r - 1, at.y())))
        p.setPen(QtGui.QPen(QtGui.QColor(0, 0, 0, 140), 2))
        p.setBrush(accent)
        p.drawEllipse(at, r, r)
        p.setPen(QtGui.QColor("white"))
        p.drawText(QtCore.QRect(at.x() - r, at.y() - r, 2 * r, 2 * r),
                   QtCore.Qt.AlignmentFlag.AlignCenter, label)
    p.end()
    _save(shot, path)
    return shot


def crop(window: QtWidgets.QWidget, widgets: QtWidgets.QWidget | Iterable[QtWidgets.QWidget],
         path: str, pad: int = 6) -> QtGui.QPixmap:  # fmt: skip
    """Saves the part of `window`'s picture that `widgets` cover, with `pad` px round it."""
    if isinstance(widgets, QtWidgets.QWidget):
        widgets = [widgets]
    area = QtCore.QRect()
    for w in widgets:
        area = area.united(QtCore.QRect(w.mapTo(window, QtCore.QPoint(0, 0)), w.size()))
    area = area.adjusted(-pad, -pad, pad, pad).intersected(window.rect())
    shot = window.grab(area)
    _save(shot, path)
    return shot


def _save(shot: QtGui.QPixmap, path: str) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    if not shot.save(path):
        raise OSError(f"couldn't save {path}")
