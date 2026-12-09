"""The tile-size wheel, drawn the oui way.

A thumbwheel you drag sideways, or scroll, to set a value: here the grid's tile
width. It keeps the idea of IRIX's thumbwheel (ribs rolling under your finger) in
oui's flat look: a control-height well in ``surface.field`` with a
``border.default`` outline and ``radius.control`` corners, ribs in
``text.secondary`` that fade toward the ends as a cylinder turns away,
``border.strong`` on hover, ``border.focus`` with focus. Everything comes from the
window's theme, so it follows Dark, Gray and Light like oui's parts.

Double-click puts it back to its default (``setDefault``).
"""

from __future__ import annotations

import math

import oui
from PySide6 import QtCore, QtGui, QtWidgets


class TileSizeWheel(QtWidgets.QAbstractSlider):
    """A horizontal thumbwheel over ``minimum()``..``maximum()``.

    Args:
        minimum, maximum: Its range.
        value: Where it starts; also its default when ``default`` is None.
        default: What double-click goes back to.
    """

    RIB = math.radians(9)          # angle between ribs
    STEP = math.radians(3)         # rotation per value step
    PIXELS_PER_STEP = 2            # drag distance per value step

    def __init__(
        self,
        minimum: int = 90,
        maximum: int = 420,
        value: int = 170,
        *,
        default: int | None = None,
        parent: QtWidgets.QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._drag: tuple[QtCore.QPointF, int] | None = None
        self._spin = 0                   # rotation in steps: keeps rolling at the ends
        self.setOrientation(QtCore.Qt.Orientation.Horizontal)
        self.setRange(minimum, maximum)
        self.setSingleStep(10)
        self.setPageStep(40)
        self.setValue(value)
        self._default = value if default is None else default
        self.setFocusPolicy(QtCore.Qt.FocusPolicy.StrongFocus)
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_Hover)
        self.setCursor(QtCore.Qt.CursorShape.SizeHorCursor)
        self.setSizePolicy(QtWidgets.QSizePolicy.Policy.Fixed, QtWidgets.QSizePolicy.Policy.Fixed)
        self.setToolTip("Tile size: drag or scroll; double-click to reset")
        self.setAccessibleName("Tile size")

    # -- default ---------------------------------------------------------
    def default(self) -> int:
        return self._default

    def setDefault(self, value: int) -> None:
        self._default = value

    def reset(self) -> None:
        self.setValue(self._default)

    # -- size ------------------------------------------------------------
    def sizeHint(self) -> QtCore.QSize:
        theme = oui.theme(self)
        h = theme.px("density.control_small")
        return QtCore.QSize(h * 5, h)

    def minimumSizeHint(self) -> QtCore.QSize:
        return self.sizeHint()

    def event(self, e: QtCore.QEvent) -> bool:
        if e.type() in (QtCore.QEvent.Type.StyleChange, QtCore.QEvent.Type.PaletteChange,
                        QtCore.QEvent.Type.FontChange):
            self.updateGeometry()        # a theme or scale change: its height follows
            self.update()
        return super().event(e)

    # -- interaction -----------------------------------------------------
    def mousePressEvent(self, e: QtGui.QMouseEvent) -> None:
        if e.button() == QtCore.Qt.MouseButton.LeftButton:
            self._drag = (e.position(), self._spin)
            self.setSliderDown(True)
            e.accept()

    def mouseMoveEvent(self, e: QtGui.QMouseEvent) -> None:
        if self._drag is None:
            return
        p0, spin0 = self._drag
        steps = round((e.position().x() - p0.x()) / self.PIXELS_PER_STEP)
        self._roll(spin0 + steps - self._spin)

    def mouseReleaseEvent(self, e: QtGui.QMouseEvent) -> None:
        self._drag = None
        self.setSliderDown(False)

    def mouseDoubleClickEvent(self, e: QtGui.QMouseEvent) -> None:
        self.reset()

    def wheelEvent(self, e: QtGui.QWheelEvent) -> None:
        delta = e.angleDelta().y() or e.angleDelta().x()
        if delta:
            self._roll(self.singleStep() if delta > 0 else -self.singleStep())
        e.accept()

    def keyPressEvent(self, e: QtGui.QKeyEvent) -> None:
        if e.key() in (QtCore.Qt.Key.Key_Home, QtCore.Qt.Key.Key_0):
            self.reset()
            return
        super().keyPressEvent(e)

    def _roll(self, steps: int) -> None:
        if not steps:
            return
        self._spin += steps
        self.setValue(self.value() + steps)
        self.update()

    def sliderChange(self, change: QtWidgets.QAbstractSlider.SliderChange) -> None:
        if change == QtWidgets.QAbstractSlider.SliderChange.SliderValueChange and self._drag is None:
            self._spin = self.value()    # set from code or keys: the ribs show where it is
        super().sliderChange(change)
        self.update()

    # -- drawing ---------------------------------------------------------
    def paintEvent(self, _event: QtGui.QPaintEvent) -> None:
        theme = oui.theme(self)
        color = lambda token: oui.color(token, theme=theme)  # noqa: E731
        enabled = self.isEnabled()
        hovered = self.underMouse() or self._drag is not None
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        rect = QtCore.QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        radius = theme.px("radius.control")

        if self.hasFocus():
            edge = color("border.focus")
        elif hovered and enabled:
            edge = color("border.strong")
        else:
            edge = color("border.default")
        p.setPen(QtGui.QPen(edge, 1))
        p.setBrush(color("surface.field"))
        p.drawRoundedRect(rect, radius, radius)

        pad = theme.px("space.xs")
        inner = rect.adjusted(pad + radius / 2, pad, -pad - radius / 2, -pad)
        r = inner.width() / 2
        mid = inner.center().x()
        rib = color("text.secondary" if enabled else "text.disabled")
        lit = color("text.primary")
        ang = -math.pi / 2 + (self._spin * self.STEP) % self.RIB
        p.setBrush(QtCore.Qt.BrushStyle.NoBrush)
        while ang < math.pi / 2:
            x = mid + r * math.sin(ang)
            facing = math.cos(ang)                # 1 facing us, 0 turned away
            c = QtGui.QColor(lit if (facing > 0.92 and hovered and enabled) else rib)
            c.setAlphaF(c.alphaF() * (0.15 + 0.85 * facing ** 1.5))
            shrink = (1 - facing) * inner.height() * 0.18
            p.setPen(QtGui.QPen(c, 1.0 + 0.5 * facing))
            p.drawLine(QtCore.QPointF(x, inner.top() + shrink), QtCore.QPointF(x, inner.bottom() - shrink))
            ang += self.RIB
        p.end()
