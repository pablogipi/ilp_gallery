"""Toasts: a short message over the top of a window for a few seconds, an oui Alert.

What an action did ("Asset Green Vine successfully submitted to Monster"), in the
colour of how it went: oui's ``ok`` (green), ``info``, ``warning`` or ``error``.
They stack at the top centre, newest first, and fade out (a click closes one at
once); the Log keeps them all. ``Gallery.notice`` feeds a browser's.
"""

from __future__ import annotations

import oui
from PySide6 import QtCore, QtGui, QtWidgets

SHOW_MS = {"ok": 4000, "info": 4000, "warning": 8000, "error": 10000}
FADE_MS = 600
MAX_SHOWN = 3


class Toast(QtWidgets.QWidget):
    """One message: an oui Alert that fades out after a while, or when clicked."""

    closed = QtCore.Signal(object)

    def __init__(self, text: str, variant: str = "ok", parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self.variant = variant if variant in SHOW_MS else "info"
        self.alert = oui.Alert(text, variant=self.variant)
        self.alert.setToolTip("Click to close")
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.alert)
        self._effect = QtWidgets.QGraphicsOpacityEffect(self)
        self._effect.setOpacity(1.0)
        self.setGraphicsEffect(self._effect)
        self._fade = QtCore.QPropertyAnimation(self._effect, b"opacity", self, duration=FADE_MS,
                                               startValue=1.0, endValue=0.0)
        self._fade.finished.connect(self._done)
        self._hold = QtCore.QTimer(self, singleShot=True, interval=SHOW_MS[self.variant])
        self._hold.timeout.connect(self._fade.start)
        self._hold.start()

    def text(self) -> str:
        return self.alert.text() if hasattr(self.alert, "text") else ""

    def paintEvent(self, event) -> None:
        """A solid card under the alert's tint, so the toast reads over the tiles."""
        theme = oui.theme(self)
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        p.setPen(QtCore.Qt.PenStyle.NoPen)
        p.setBrush(oui.color("surface.raised", theme=theme))
        radius = theme.px("radius.card")
        p.drawRoundedRect(QtCore.QRectF(self.rect()), radius, radius)
        p.end()

    def mousePressEvent(self, event) -> None:
        self._hold.stop()
        self._fade.stop()
        self._done()

    def enterEvent(self, event) -> None:          # held while the pointer is on it
        self._hold.stop()
        self._fade.stop()
        self._effect.setOpacity(1.0)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hold.start(SHOW_MS[self.variant] // 2)
        super().leaveEvent(event)

    def _done(self) -> None:
        self.hide()
        self.closed.emit(self)
        self.deleteLater()


class ToastStack(QtWidgets.QWidget):
    """Where a window's toasts stand: over ``host``, centred, at the top of ``anchor``
    (a part of ``host``: the panes under its toolbar, say); the host's top without."""

    def __init__(self, host: QtWidgets.QWidget, anchor: QtWidgets.QWidget | None = None) -> None:
        super().__init__(host)
        self._host = host
        self._anchor = anchor
        self._layout = QtWidgets.QVBoxLayout(self)
        oui.space(self, self._layout, margins=0, spacing="xs")
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_NoSystemBackground)
        host.installEventFilter(self)
        self.hide()

    def show_message(self, text: str, variant: str = "ok") -> Toast:
        toast = Toast(text, variant, self)
        toast.closed.connect(self._closed)
        self._layout.insertWidget(0, toast)
        toast.show()                              # a child added to a shown stack starts hidden
        while self.toasts()[MAX_SHOWN:]:
            self.toasts()[-1]._done()
        self.show()
        self.raise_()
        self._place()
        return toast

    def toasts(self) -> list[Toast]:
        out = []
        for i in range(self._layout.count()):
            w = self._layout.itemAt(i).widget()
            if isinstance(w, Toast) and not w.isHidden():
                out.append(w)
        return out

    def _closed(self, toast: Toast) -> None:
        self._layout.removeWidget(toast)
        if not self.toasts():
            self.hide()
        else:
            self._place()

    def _place(self) -> None:
        host = self._host.rect()
        width = min(max(320, host.width() // 2), host.width() - 32)
        self.setFixedWidth(max(160, width))
        self.adjustSize()
        top = 0
        if self._anchor is not None and self._anchor.isVisible():
            top = self._anchor.mapTo(self._host, QtCore.QPoint(0, 0)).y()
        self.move(host.center().x() - self.width() // 2, top + oui.theme(self).px("space.md"))

    def eventFilter(self, watched: QtCore.QObject, event: QtCore.QEvent) -> bool:
        if watched is self._host and event.type() == QtCore.QEvent.Type.Resize and self.isVisible():
            self._place()
        return False
