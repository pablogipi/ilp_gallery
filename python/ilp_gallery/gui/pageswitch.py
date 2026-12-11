"""The page switch: a two-way switch between a window's two galleries, drawn the oui way.

A pill with a raised knob, as a hardware ON/OFF switch: the shown gallery's short
name (MEGASCANS, SHOW) sits in the free half with a small lamp, and the knob covers
the other half. The track takes the shown gallery's colour (``action.primary`` for
the first, ``severity.ok`` for the second by default; any oui colour token), and
fades to the other's as the knob slides, so which library is open is plain at a
glance. Click, Space or Enter flips it.

Everything is painted from the window's oui theme (``surface.*``, ``border.*``,
``text.*``, ``action.on_primary``, ``density.control_small``, the small type), so it
follows Dark, Gray and Light like oui's parts.
"""

from __future__ import annotations

from typing import Sequence

import oui
from PySide6 import QtCore, QtGui, QtWidgets

#: the pages' colours when the window gives none
DEFAULT_COLORS = ("action.primary", "severity.ok")
SLIDE_MS = 170


def _mix(a: QtGui.QColor, b: QtGui.QColor, k: float) -> QtGui.QColor:
    return QtGui.QColor(round(a.red() + (b.red() - a.red()) * k),
                        round(a.green() + (b.green() - a.green()) * k),
                        round(a.blue() + (b.blue() - a.blue()) * k))


class PageSwitch(QtWidgets.QWidget):
    """A two-way switch: ``labels`` (short, shown as written: "MEGASCANS", "SHOW"),
    ``colors`` (oui colour tokens), ``tooltips`` (one per position).

    Signals:
        indexChanged(int): flipped by the artist (not by ``setIndex``).
    """

    indexChanged = QtCore.Signal(int)

    def __init__(self, labels: Sequence[str], colors: Sequence[str] = DEFAULT_COLORS,
                 tooltips: Sequence[str] = ("", ""), parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        if len(labels) != 2:
            raise ValueError("A PageSwitch has two positions.")
        self._labels = list(labels)
        self._colors = list(colors)
        self._tooltips = list(tooltips)
        self._index = 0
        self._pos = 1.0                      # the knob: 1 right (first page shown), 0 left
        self._hover = False
        self._anim = QtCore.QVariantAnimation(self)
        self._anim.setDuration(SLIDE_MS)
        self._anim.setEasingCurve(QtCore.QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(self._slide)
        self.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(QtCore.Qt.FocusPolicy.TabFocus)
        self.setSizePolicy(QtWidgets.QSizePolicy.Policy.Fixed, QtWidgets.QSizePolicy.Policy.Fixed)
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_Hover)
        self._update_tooltip()

    # -- state ---------------------------------------------------------------
    def index(self) -> int:
        return self._index

    def labels(self) -> list[str]:
        return list(self._labels)

    def setIndex(self, index: int, animate: bool = True) -> None:
        """Show ``index`` (0 or 1) without signalling; slides when ``animate`` and shown."""
        index = 1 if index else 0
        if index == self._index:
            return
        self._index = index
        target = 1.0 - index
        self._anim.stop()
        if animate and self.isVisible():
            self._anim.setStartValue(self._pos)
            self._anim.setEndValue(target)
            self._anim.start()
        else:
            self._pos = target
            self.update()
        self._update_tooltip()
        self.setAccessibleName(self._labels[index])

    def flip(self) -> None:
        """What a click does: the other position, signalled."""
        self.setIndex(1 - self._index)
        self.indexChanged.emit(self._index)

    def setTooltips(self, tooltips: Sequence[str]) -> None:
        self._tooltips = list(tooltips)
        self._update_tooltip()

    def _update_tooltip(self) -> None:
        tip = self._tooltips[self._index] if self._index < len(self._tooltips) else ""
        self.setToolTip(tip)

    def _slide(self, value) -> None:
        self._pos = float(value)
        self.update()

    # -- input ---------------------------------------------------------------
    def mouseReleaseEvent(self, e: QtGui.QMouseEvent) -> None:
        if e.button() == QtCore.Qt.MouseButton.LeftButton and self.rect().contains(e.position().toPoint()):
            self.flip()
            return
        super().mouseReleaseEvent(e)

    def keyPressEvent(self, e: QtGui.QKeyEvent) -> None:
        if e.key() in (QtCore.Qt.Key.Key_Space, QtCore.Qt.Key.Key_Return, QtCore.Qt.Key.Key_Enter) \
                and e.modifiers() in (QtCore.Qt.KeyboardModifier.NoModifier, QtCore.Qt.KeyboardModifier.KeypadModifier):
            self.flip()
            return
        super().keyPressEvent(e)

    def event(self, e: QtCore.QEvent) -> bool:
        kind = e.type()
        if kind in (QtCore.QEvent.Type.HoverEnter, QtCore.QEvent.Type.HoverLeave):
            self._hover = kind == QtCore.QEvent.Type.HoverEnter
            self.update()
        elif kind in (QtCore.QEvent.Type.StyleChange, QtCore.QEvent.Type.PaletteChange,
                      QtCore.QEvent.Type.FontChange):
            self.updateGeometry()                # a theme or scale change
            self.update()
        return super().event(e)

    # -- size ----------------------------------------------------------------
    def _font(self) -> QtGui.QFont:
        font = oui.font(text="small", weight=600, theme=self)
        font.setLetterSpacing(QtGui.QFont.SpacingType.AbsoluteSpacing, 0.8)   # a label on hardware
        return font

    def _lamp(self) -> float:
        return oui.theme(self).px("space.xs") + 1           # the lamp's size

    def sizeHint(self) -> QtCore.QSize:
        theme = oui.theme(self)
        fm = QtGui.QFontMetrics(self._font())
        pad = theme.px("space.sm")
        half = max(fm.horizontalAdvance(s) for s in self._labels) + self._lamp() + theme.px("space.xs") + 2 * pad
        return QtCore.QSize(round(2 * half), theme.px("density.control_small"))

    def minimumSizeHint(self) -> QtCore.QSize:
        return self.sizeHint()

    # -- painting ------------------------------------------------------------
    def paintEvent(self, e: QtGui.QPaintEvent) -> None:
        theme = oui.theme(self)
        color = lambda token, alpha=1.0: oui.color(token, alpha=alpha, theme=theme)   # noqa: E731
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        r = QtCore.QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        radius = r.height() / 2
        light = color("surface.window").lightness() > 128

        # the track: the shown gallery's colour, faded to the other's as the knob slides
        tint = _mix(color(self._colors[0]), color(self._colors[1]), 1.0 - self._pos)
        base = color("surface.chrome")
        track = QtGui.QLinearGradient(r.topLeft(), r.bottomLeft())
        track.setColorAt(0, _mix(base, tint, 0.55 if light else 0.45))
        track.setColorAt(1, _mix(base, tint, 0.75 if light else 0.70))
        edge = tint.darker(115 if light else 130)
        if self._hover:
            edge = tint.lighter(115)
        p.setPen(QtGui.QPen(edge, 1))
        p.setBrush(track)
        p.drawRoundedRect(r, radius, radius)

        # the shown gallery's name and lamp, in the free half
        half = (r.width() - 4) / 2
        free = QtCore.QRectF(r.left() + 2 + (1 - self._pos) * half, r.top(), half, r.height())
        name = self._labels[self._index]
        font = self._font()
        p.setFont(font)
        fm = QtGui.QFontMetricsF(font)
        lamp = self._lamp()
        gap = oui.theme(self).px("space.xs")
        text_w = fm.horizontalAdvance(name)
        x = free.center().x() - (lamp + gap + text_w) / 2
        ink = color("action.on_primary")
        centre = QtCore.QPointF(x + lamp / 2, r.center().y())
        glow = QtGui.QRadialGradient(centre, lamp * 1.3)
        glow.setColorAt(0, QtGui.QColor(ink.red(), ink.green(), ink.blue(), 110))
        glow.setColorAt(1, QtGui.QColor(ink.red(), ink.green(), ink.blue(), 0))
        p.setPen(QtCore.Qt.PenStyle.NoPen)
        p.setBrush(glow)
        p.drawEllipse(centre, lamp * 1.3, lamp * 1.3)
        p.setBrush(ink)
        p.drawEllipse(centre, lamp / 2, lamp / 2)
        p.setPen(ink)
        p.drawText(QtCore.QRectF(x + lamp + gap, r.top(), text_w + 2, r.height()),
                   QtCore.Qt.AlignmentFlag.AlignVCenter | QtCore.Qt.AlignmentFlag.AlignLeft, name)

        # the knob: a raised lozenge over the other half, with a grip
        knob = QtCore.QRectF(r.left() + 2 + self._pos * half, r.top() + 2, half, r.height() - 4)
        kr = knob.height() / 2
        p.setPen(QtCore.Qt.PenStyle.NoPen)
        p.setBrush(color("surface.chrome", 0.7))
        p.drawRoundedRect(knob.translated(0, 1.2), kr, kr)              # its shadow
        body = QtGui.QLinearGradient(knob.topLeft(), knob.bottomLeft())
        body.setColorAt(0, color("text.disabled", 0.55))
        body.setColorAt(0.12, color("border.strong"))
        body.setColorAt(1, color("surface.hover"))
        p.setPen(QtGui.QPen(color("text.disabled", 0.7), 1))
        p.setBrush(body)
        p.drawRoundedRect(knob, kr, kr)
        p.setPen(QtGui.QPen(color("text.primary", 0.10), 1))            # its top light
        p.drawLine(QtCore.QPointF(knob.left() + kr, knob.top() + 1.2),
                   QtCore.QPointF(knob.right() - kr, knob.top() + 1.2))
        p.setPen(QtGui.QPen(color("border.strong" if light else "text.disabled", 0.8), 1))
        cx, cy = knob.center().x(), knob.center().y()
        for dx in (-3, 0, 3):
            p.drawLine(QtCore.QPointF(cx + dx, cy - 3), QtCore.QPointF(cx + dx, cy + 3))

        if self.hasFocus():
            p.setPen(QtGui.QPen(color("border.focus"), 1.5))
            p.setBrush(QtCore.Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(r.adjusted(-0.25, -0.25, 0.25, 0.25), radius, radius)
        p.end()
