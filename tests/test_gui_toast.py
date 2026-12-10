"""What an action did, as a toast over the window (gui/toast.py) and its message."""

from __future__ import annotations

import os
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
oui = pytest.importorskip("oui")

from PySide6 import QtWidgets  # noqa: E402

from ilp_gallery.core import make_record  # noqa: E402
from ilp_gallery.core.exporters import Exporter  # noqa: E402
from ilp_gallery.core.item import GalleryItem  # noqa: E402
from ilp_gallery.gui import GalleryBrowser  # noqa: E402


@pytest.fixture(scope="session")
def app():
    return QtWidgets.QApplication.instance() or oui.standalone()


def spin(app, n=10):
    for _ in range(n):
        app.processEvents()
        time.sleep(0.005)


def items(*names):
    return [GalleryItem.from_dict(make_record(f"/a/{n}.png", id=n, name=n)) for n in names]


def test_exporter_messages():
    ex = Exporter(fn=lambda item: None, label="Ingest Asset",
                  success="Asset {name} successfully submitted to Monster")
    assert ex.message(items("Green Vine"), 1, 0) == "Asset Green Vine successfully submitted to Monster"
    assert ex.message(items("a", "b"), 1, 1) == ("Asset a successfully submitted to Monster"
                                                  " (1 failed: see the Log)")
    assert ex.message(items("a"), 0, 1) == "Ingest Asset failed for 1: see the Log"
    plain = Exporter(fn=lambda item: None, label="Apply")
    assert plain.message(items("a", "b", "c", "d"), 4, 0) == "Apply: a, b, c… done"
    fn = Exporter(fn=lambda item: None, label="Apply",
                  success=lambda its, ok, failed: f"{ok} clip(s) applied")
    assert fn.message(items("a", "b"), 2, 0) == "2 clip(s) applied"


def test_an_export_shows_a_toast(app):
    b = GalleryBrowser()
    g = b.gallery
    g.register_exporter(lambda path: None, label="Ingest Asset", arg="path", default=True, threaded=False,
                        success="Asset {name} successfully submitted to Monster")
    g.set_items([make_record("/a/vine.png", id="v", name="Green Vine")])
    b.resize(900, 600)
    b.show()
    spin(app)
    g.export_command().trigger([g.library.get("v")])
    spin(app, 20)
    shown = b.toasts.toasts()
    assert [t.alert.text() for t in shown] == ["Asset Green Vine successfully submitted to Monster"]
    assert shown[0].variant == "ok" and b.toasts.isVisible()
    assert b.toasts.y() >= b.split.mapTo(b, b.split.rect().topLeft()).y()   # over the panes
    g.notify("Second", "info")
    for i in range(5):
        g.notify(f"n{i}", "warning")
    spin(app)
    assert len(b.toasts.toasts()) == 3                                     # the newest few
    for t in b.toasts.toasts():
        t.mousePressEvent(None)                                            # a click closes one
    spin(app, 20)
    assert not b.toasts.toasts() and not b.toasts.isVisible()
    g._poll_timer.stop()
    b.close()
    b.deleteLater()
