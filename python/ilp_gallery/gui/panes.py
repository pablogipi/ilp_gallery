"""Pane tabs: each pane's title on a small tab with an arrow that folds it to its edge.

As the old window's Maya-style side panels, drawn from oui's tokens. Open, a pane has
its title on a tab above it, with an arrow pointing to the edge it folds to (a
double-click on the tab folds it too). Folded, the pane leaves the layout and its tab
stands on its side in a strip at that edge, the title running down; clicking it opens
the pane again at its size. A drag held over a folded tab opens it, so a drop can land
in the pane (the drawer).

    folding = PaneFolding(left_strip, right_strip)
    folding.add("tree", tree_widget, "Categories", edge="left")
    folding.fold("tree")

oui has no tab or folding part (its Split folds a pane by dragging its handle), so the
tabs are painted here from oui's colour, font and size tokens, like the tile wheel.
"""

from __future__ import annotations

from typing import Callable

import oui
from PySide6 import QtCore, QtGui, QtWidgets

SPRING_MS = 600            # a drag held this long over a folded tab opens its pane


def _theme_color(widget: QtWidgets.QWidget, token: str) -> QtGui.QColor:
    return oui.color(token, theme=widget)


class PaneTab(QtWidgets.QWidget):
    """A pane's title on a tab, with an arrow; ``vertical`` for a folded pane's tab.

    ``clicked``: the arrow (open tab) or anywhere (folded tab) was clicked.
    """

    clicked = QtCore.Signal()

    def __init__(self, title: str, edge: str, *, vertical: bool = False,
                 foldable: bool = True, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self._title = title
        self._edge = edge                   # "left" or "right": where the pane folds to
        self._vertical = vertical
        self._foldable = foldable
        self._hover = False
        self._active = False                # its pane has the keyboard focus
        self._spring = QtCore.QTimer(self, singleShot=True, interval=SPRING_MS)
        self._spring.timeout.connect(self.clicked.emit)
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_Hover)
        self.setAcceptDrops(vertical)
        self.setCursor(QtCore.Qt.CursorShape.PointingHandCursor if vertical else QtCore.Qt.CursorShape.ArrowCursor)
        self._update_tip()
        if vertical:
            self.setSizePolicy(QtWidgets.QSizePolicy.Policy.Fixed, QtWidgets.QSizePolicy.Policy.Fixed)
        else:
            self.setSizePolicy(QtWidgets.QSizePolicy.Policy.Maximum, QtWidgets.QSizePolicy.Policy.Fixed)

    # -- what it shows ------------------------------------------------------
    def title(self) -> str:
        return self._title

    def setActive(self, active: bool) -> None:
        """Its pane has the keyboard focus: the tab is outlined in oui's focus colour."""
        if active != self._active:
            self._active = active
            self.update()

    def isActive(self) -> bool:
        return self._active

    def setTitle(self, title: str) -> None:
        if title != self._title:
            self._title = title
            self._update_tip()
            self.updateGeometry()
            self.update()

    def _update_tip(self) -> None:
        if self._vertical:
            self.setToolTip(f"Show {self._title}")
        elif self._foldable:
            self.setToolTip(f"{self._title}: the arrow (or a double-click) folds it to the {self._edge}")
        else:
            self.setToolTip(self._title)

    def _metrics(self) -> tuple[QtGui.QFont, int, int, int]:
        theme = oui.theme(self)
        font = oui.font(text="small", weight=600, theme=theme)
        return font, theme.px("space.sm"), theme.px("space.xs"), QtGui.QFontMetrics(font).height()

    def _arrow_size(self, line: int) -> int:
        return max(6, line // 2)

    def sizeHint(self) -> QtCore.QSize:
        font, pad, gap, line = self._metrics()
        text = QtGui.QFontMetrics(font).horizontalAdvance(self._title) + 2   # the outline's half pixels
        arrow = (self._arrow_size(line) + gap) if (self._foldable or self._vertical) else 0
        along, across = pad * 2 + text + arrow, line + gap * 2
        return QtCore.QSize(across, along) if self._vertical else QtCore.QSize(along, across)

    def minimumSizeHint(self) -> QtCore.QSize:
        return self.sizeHint()

    # -- events -------------------------------------------------------------
    _RESIZE_ON = (QtCore.QEvent.Type.StyleChange, QtCore.QEvent.Type.FontChange,
                  QtCore.QEvent.Type.PaletteChange, QtCore.QEvent.Type.Show,
                  QtCore.QEvent.Type.ParentChange)

    def event(self, event: QtCore.QEvent) -> bool:
        if event.type() in (QtCore.QEvent.Type.HoverEnter, QtCore.QEvent.Type.HoverLeave):
            self._hover = event.type() == QtCore.QEvent.Type.HoverEnter
            self.update()
        elif event.type() in self._RESIZE_ON:
            self.updateGeometry()               # its window's theme (and font) may be new
        return super().event(event)

    def _arrow_rect(self) -> QtCore.QRectF:
        font, pad, gap, line = self._metrics()
        size = self._arrow_size(line)
        r = QtCore.QRectF(self.rect())
        if self._vertical:
            return QtCore.QRectF(r.center().x() - size / 2, r.bottom() - pad - size, size, size)
        return QtCore.QRectF(r.right() - pad - size, r.center().y() - size / 2, size, size)

    def mouseReleaseEvent(self, event: QtGui.QMouseEvent) -> None:
        if event.button() == QtCore.Qt.MouseButton.LeftButton:
            if self._vertical:
                self.clicked.emit()
            elif self._foldable and self._arrow_rect().adjusted(-6, -6, 6, 6).contains(event.position()):
                self.clicked.emit()
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event: QtGui.QMouseEvent) -> None:
        if self._foldable and not self._vertical:
            self.clicked.emit()
        super().mouseDoubleClickEvent(event)

    def dragEnterEvent(self, event: QtGui.QDragEnterEvent) -> None:
        event.acceptProposedAction()
        self._spring.start()

    def dragMoveEvent(self, event: QtGui.QDragMoveEvent) -> None:
        event.acceptProposedAction()

    def dragLeaveEvent(self, event: QtGui.QDragLeaveEvent) -> None:
        self._spring.stop()

    def dropEvent(self, event: QtGui.QDropEvent) -> None:
        self._spring.stop()
        event.ignore()

    # -- drawing ------------------------------------------------------------
    def paintEvent(self, _event: QtGui.QPaintEvent) -> None:
        theme = oui.theme(self)
        color = lambda token: oui.color(token, theme=theme)  # noqa: E731
        font, pad, gap, line = self._metrics()
        radius = theme.px("radius.control")
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        r = QtCore.QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)

        # the tab: rounded on its free sides, open where it joins its pane (below it,
        # or towards the layout when it stands folded on an edge)
        path = QtGui.QPainterPath()
        path.addRoundedRect(r, radius, radius)
        if self._vertical:
            flat = r.adjusted(r.width() / 2, 0, 0, 0) if self._edge == "left" else r.adjusted(0, 0, -r.width() / 2, 0)
        else:
            flat = r.adjusted(0, r.height() / 2, 0, 0)
        square = QtGui.QPainterPath()
        square.addRect(flat)
        path = path.united(square)
        p.setPen(QtGui.QPen(color("border.focus" if self._active else "border.default"), 1))
        p.setBrush(color("surface.hover" if (self._hover and self._vertical) else "surface.raised"))
        p.drawPath(path)

        # the title
        p.setFont(font)
        p.setPen(color("text.primary" if (self._hover or self._active) else "text.secondary"))
        if self._vertical:
            p.save()
            p.translate(r.center().x(), r.top() + pad)
            p.rotate(90)                                   # reads top to bottom
            p.drawText(QtCore.QRectF(0, -line / 2, r.height(), line),
                       QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignVCenter, self._title)
            p.restore()
        else:
            text_rect = r.adjusted(pad, 0, -pad, 0)
            if self._foldable:
                text_rect.setRight(self._arrow_rect().left() - gap)
            p.drawText(text_rect, QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignVCenter,
                       QtGui.QFontMetrics(font).elidedText(self._title, QtCore.Qt.TextElideMode.ElideRight,
                                                           int(text_rect.width())))

        # the arrow: towards the edge it folds to (open), back into the layout (folded)
        if self._foldable or self._vertical:
            a = self._arrow_rect()
            points_left = (self._edge == "left") != self._vertical
            if points_left:
                tri = [a.topRight(), a.bottomRight(), QtCore.QPointF(a.left(), a.center().y())]
            else:
                tri = [a.topLeft(), a.bottomLeft(), QtCore.QPointF(a.right(), a.center().y())]
            p.setPen(QtCore.Qt.PenStyle.NoPen)
            p.setBrush(color("text.primary" if self._hover else "text.secondary"))
            p.drawPolygon(QtGui.QPolygonF(tri))
        p.end()


class EdgeStrip(QtWidgets.QWidget):
    """The strip along a side of the panes where folded panes' tabs stand, top to
    bottom; hidden while none is folded to that side."""

    def __init__(self, edge: str, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self.edge = edge
        self._layout = QtWidgets.QVBoxLayout(self)
        oui.space(self, self._layout, margins=0, spacing="xs")
        self._layout.addStretch(1)
        self.setSizePolicy(QtWidgets.QSizePolicy.Policy.Fixed, QtWidgets.QSizePolicy.Policy.Preferred)
        self.hide()

    def addTab(self, tab: PaneTab) -> None:
        self._layout.insertWidget(self._layout.count() - 1, tab, 0,
                                  QtCore.Qt.AlignmentFlag.AlignLeft if self.edge == "left"
                                  else QtCore.Qt.AlignmentFlag.AlignRight)
        self.refresh()

    def refresh(self) -> None:
        shown = any(not self._layout.itemAt(i).widget().isHidden()
                    for i in range(self._layout.count()) if self._layout.itemAt(i).widget())
        self.setVisible(shown)


FOCUS_HINT_MS = 2000        # how long a pane that takes the focus shows its ring
FOCUS_FADE_MS = 1000        # then how long the ring takes to fade


class _FocusRing(QtWidgets.QWidget):
    """oui's focus ring round a pane, over it, letting the mouse through; it fades."""

    def __init__(self, parent: QtWidgets.QWidget) -> None:
        super().__init__(parent)
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_NoSystemBackground)
        self._opacity = 0.0
        self._fade = QtCore.QVariantAnimation(self, startValue=1.0, endValue=0.0, duration=FOCUS_FADE_MS)
        self._fade.valueChanged.connect(self._set_opacity)
        self._hold = QtCore.QTimer(self, singleShot=True, interval=FOCUS_HINT_MS)
        self._hold.timeout.connect(self._fade.start)
        self.hide()

    def _set_opacity(self, value: float) -> None:
        self._opacity = float(value)
        self.setVisible(self._opacity > 0.01)
        self.update()

    def flash(self) -> None:
        """Show it now, then fade it after a while."""
        self._fade.stop()
        self._set_opacity(1.0)
        self.raise_()
        self._hold.start()

    def clear(self) -> None:
        self._hold.stop()
        self._fade.stop()
        self._set_opacity(0.0)

    def paintEvent(self, _event: QtGui.QPaintEvent) -> None:
        theme = oui.theme(self)
        c = oui.color("border.focus", theme=theme)
        c.setAlphaF(c.alphaF() * self._opacity)
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        p.setPen(QtGui.QPen(c, 2))
        radius = theme.px("radius.control")
        p.drawRoundedRect(QtCore.QRectF(self.rect()).adjusted(1, 1, -1, -1), radius, radius)
        p.end()


class TabbedPane(QtWidgets.QWidget):
    """A pane under its title tab: ``content`` with a PaneTab on top.

    ``setFocused(True)`` (the browser calls it as the keyboard focus moves): its tab
    is outlined while the pane has the focus, and a ring round the pane shows for a
    couple of seconds, so it's plain where the keys go.
    """

    def __init__(self, content: QtWidgets.QWidget, title: str, edge: str = "left", *,
                 foldable: bool = True, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self.content = content
        self.tab = PaneTab(title, edge, foldable=foldable)
        lay = QtWidgets.QVBoxLayout(self)
        oui.space(self, lay, margins=0, spacing=0)
        lay.addWidget(self.tab, 0, QtCore.Qt.AlignmentFlag.AlignLeft)
        lay.addWidget(content, 1)
        self.setSizePolicy(content.sizePolicy())
        self._ring = _FocusRing(self)
        self._focused = False

    def setFocused(self, focused: bool) -> None:
        if focused == self._focused:
            return
        self._focused = focused
        self.tab.setActive(focused)
        if focused:
            self._place_ring()
            self._ring.flash()
        else:
            self._ring.clear()

    def isFocused(self) -> bool:
        return self._focused

    def _place_ring(self) -> None:
        self._ring.setGeometry(self.content.geometry())   # round the pane, under its tab

    def resizeEvent(self, event: QtGui.QResizeEvent) -> None:
        super().resizeEvent(event)
        self._place_ring()


class PaneFolding(QtCore.QObject):
    """Folds named panes to their edge strip and back.

    ``changed(name, folded)`` after each fold or unfold.
    """

    changed = QtCore.Signal(str, bool)

    def __init__(self, left: EdgeStrip, right: EdgeStrip, parent: QtCore.QObject | None = None) -> None:
        super().__init__(parent)
        self._strips = {"left": left, "right": right}
        self._panes: dict[str, TabbedPane] = {}
        self._tabs: dict[str, PaneTab] = {}
        self._after: dict[str, Callable[[], None]] = {}

    def add(self, name: str, pane: TabbedPane, edge: str, after: Callable[[], None] | None = None) -> None:
        """``pane``, already in its split, folds to ``edge``. ``after`` runs after each
        fold and unfold (e.g. to hide a column left empty)."""
        self._panes[name] = pane
        folded_tab = PaneTab(pane.tab.title(), edge, vertical=True)
        folded_tab.hide()
        folded_tab.clicked.connect(lambda n=name: self.unfold(n))
        pane.tab.clicked.connect(lambda n=name: self.fold(n))
        self._strips[edge].addTab(folded_tab)
        self._tabs[name] = folded_tab
        if after is not None:
            self._after[name] = after

    def names(self) -> list[str]:
        return list(self._panes)

    def setTitle(self, name: str, title: str) -> None:
        if name in self._panes:
            self._panes[name].tab.setTitle(title)
            self._tabs[name].setTitle(title)

    def isFolded(self, name: str) -> bool:
        return name in self._panes and self._panes[name].isHidden()

    def folded(self) -> list[str]:
        return [n for n in self._panes if self.isFolded(n)]

    def setFolded(self, name: str, folded: bool) -> None:
        pane = self._panes.get(name)
        if pane is None or self.isFolded(name) == folded:
            return
        pane.setVisible(not folded)
        tab = self._tabs[name]
        tab.setVisible(folded)
        self._strips[tab._edge].refresh()
        if name in self._after:
            self._after[name]()
        self.changed.emit(name, folded)

    def fold(self, name: str) -> None:
        self.setFolded(name, True)

    def unfold(self, name: str) -> None:
        self.setFolded(name, False)
