"""docshots: the docs' pictures of a gallery window."""

from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6 import QtGui, QtWidgets  # noqa: E402

from ilp_gallery.core import make_record  # noqa: E402
from ilp_gallery.gui import GalleryWindow, docshots  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


@pytest.fixture
def window(app, tmp_path):
    img = tmp_path / "a.png"
    im = QtGui.QImage(64, 64, QtGui.QImage.Format.Format_RGB32)
    im.fill(QtGui.QColor("teal"))
    im.save(str(img))
    w = GalleryWindow(title="Shots", browser={"drawer": {"key": "id", "title": "List"}})
    w.gallery.register_exporter(lambda item: True, label="Run")
    w.gallery.set_items([make_record(str(img), id=f"i{i}", name=f"Item {i}") for i in range(4)])
    docshots.settle(w, size=(900, 600), seconds=0.3)
    yield w
    w.gallery._poll_timer.stop()
    w.close()
    w.deleteLater()


def test_window_parts_in_the_guides_order(window):
    b = window.browser
    widgets = [w for w, _where in docshots.window_parts(window)]
    assert widgets[0] is b.tree_pane and widgets[3] is b.items_pane
    assert b.drawer_pane in widgets and b.details_pane in widgets
    assert widgets[-1] is window.export_button
    b.folding.fold("tree")
    docshots.settle(window, seconds=0.1)
    assert b.tree_pane not in [w for w, _ in docshots.window_parts(window)]


def test_callouts_and_crop_save_pictures(window, tmp_path):
    shot = docshots.callouts(window, docshots.window_parts(window), str(tmp_path / "m" / "w.png"))
    assert shot.size() == window.grab().size() and (tmp_path / "m" / "w.png").is_file()
    part = docshots.crop(window, window.browser.drawer_pane, str(tmp_path / "d.png"), pad=4)
    pane = window.browser.drawer_pane.size()
    assert part.width() <= pane.width() + 8 and part.height() <= pane.height() + 8


def test_a_replaced_run_button_is_out_of_the_way(window):
    """The drawer's old run button, out of its layout, doesn't sit over the drawer until Qt
    deletes it (it covered the list in pictures and for a moment on screen)."""
    d = window.browser.drawer
    old = d.run_button
    window.gallery.register_exporter(lambda item: True, label="Other", default=True)
    assert old is not d.run_button and old.isHidden()
