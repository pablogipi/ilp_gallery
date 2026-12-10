"""Tab round the open panes, and Enter in each (gui/keys.py). Offscreen."""

from __future__ import annotations

import os
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
oui = pytest.importorskip("oui")

from PySide6 import QtCore, QtGui, QtTest, QtWidgets  # noqa: E402

from ilp_gallery.core import make_record  # noqa: E402
from ilp_gallery.gui import GalleryBrowser  # noqa: E402
from ilp_gallery.gui.keys import item_view  # noqa: E402


@pytest.fixture(scope="session")
def app():
    return QtWidgets.QApplication.instance() or oui.standalone()


def spin(app, n=10):
    for _ in range(n):
        app.processEvents()
        time.sleep(0.005)


@pytest.fixture
def browser(app, tmp_path):
    p = str(tmp_path / "a.png")
    QtGui.QImage(8, 8, QtGui.QImage.Format.Format_RGB32).save(p)
    b = GalleryBrowser(drawer={"key": "name", "title": "Clips"}, remember="test.keys")
    applied = []
    b.gallery.register_exporter(lambda path: applied.append(path), label="Apply", default=True,
                                threaded=False)
    b.gallery.set_items([make_record(p, id=f"i{i}", name=f"clip{i}", thumbnail=p,
                                     category_paths=[["locomotion"]]) for i in range(3)])
    b.resize(1100, 700)
    b.show()
    b.activateWindow()
    spin(app, 30)
    b.applied = applied
    yield b
    b.gallery._poll_timer.stop()
    b.close()
    b.deleteLater()
    spin(app)


def focused(b):
    w = QtWidgets.QApplication.focusWidget()
    return b.keys._watched.get(w, w)


def press(widget, key, mods=QtCore.Qt.KeyboardModifier.NoModifier):
    QtTest.QTest.keyClick(widget, key, mods)


def test_tab_goes_round_the_open_panes(app, browser):
    b = browser
    item_view(b.grid).setFocus()
    spin(app)
    seen = [focused(b)]
    for _ in range(4):
        press(QtWidgets.QApplication.focusWidget(), QtCore.Qt.Key.Key_Tab)
        spin(app)
        seen.append(focused(b))
    assert seen == ["gallery", "drawer", "details", "tree", "gallery"]
    press(QtWidgets.QApplication.focusWidget(), QtCore.Qt.Key.Key_Backtab, QtCore.Qt.KeyboardModifier.ShiftModifier)
    spin(app)
    assert focused(b) == "tree"
    b.folding.fold("drawer")                            # folded panes are skipped
    b.folding.fold("tree")
    item_view(b.grid).setFocus()
    spin(app)
    press(QtWidgets.QApplication.focusWidget(), QtCore.Qt.Key.Key_Tab)
    spin(app)
    assert focused(b) == "details"
    press(QtWidgets.QApplication.focusWidget(), QtCore.Qt.Key.Key_Tab)
    spin(app)
    assert focused(b) == "gallery"
    b._search_field.setFocus()                          # the search box: Tab to the gallery
    spin(app)
    press(b._search_field, QtCore.Qt.Key.Key_Tab)
    spin(app)
    assert focused(b) == "gallery"


def test_enter_in_each_pane(app, browser):
    b = browser
    g = b.gallery
    g.select(["i0", "i1"]) if hasattr(g, "select") else g.rows.setSelected(["i0", "i1"])
    view = item_view(b.grid)
    view.setFocus()
    spin(app)
    press(view, QtCore.Qt.Key.Key_Return)                # gallery: into the drawer
    spin(app)
    assert [e.key for e in b.drawer.entries()] == ["clip0", "clip1"]
    dview = item_view(b.drawer.table)
    dview.setFocus()
    spin(app)
    press(dview, QtCore.Qt.Key.Key_Return)               # drawer: its Apply on the enabled ones
    spin(app, 20)
    assert len(b.applied) == 2
    b.details.setItem(g.library.get("i2"))
    b.details.setFocus()
    spin(app)
    press(b.details, QtCore.Qt.Key.Key_Enter)            # preview: Apply on its item
    spin(app, 20)
    assert len(b.applied) == 3
    tview = item_view(b.tree.table)
    tview.setFocus()
    spin(app)
    press(tview, QtCore.Qt.Key.Key_Return)               # categories: to the gallery
    spin(app)
    assert focused(b) == "gallery"


def test_the_pane_with_the_focus_shows_it(app, browser):
    b = browser
    item_view(b.grid).setFocus()
    spin(app)
    assert b.items_pane.isFocused() and b.items_pane.tab.isActive()
    assert b.items_pane._ring.isVisible()                     # the ring, for a moment
    press(QtWidgets.QApplication.focusWidget(), QtCore.Qt.Key.Key_Tab)
    spin(app)
    assert b.drawer_pane.isFocused() and not b.items_pane.isFocused()
    assert not b.items_pane._ring.isVisible() and b.drawer_pane._ring.isVisible()
    ring = b.drawer_pane._ring
    ring._hold.setInterval(10)
    ring._fade.setDuration(50)
    ring.flash()
    end = time.monotonic() + 2
    while ring.isVisible() and time.monotonic() < end:
        spin(app, 2)
    assert not ring.isVisible() and b.drawer_pane.tab.isActive()   # the ring fades; the tab stays


def test_arrows_start_on_the_first_row_and_right_leaves_a_leaf(app, browser):
    b = browser
    b.gallery.set_query("clip2")                          # one item shown
    spin(app, 30)
    view = item_view(b.grid)
    view.setCurrentIndex(QtCore.QModelIndex())
    b.gallery.rows.setSelected([]) if hasattr(b.gallery.rows, "setSelected") else None
    view.setFocus()
    spin(app)
    press(view, QtCore.Qt.Key.Key_Right)
    spin(app)
    assert view.currentIndex().isValid()
    assert [it.id for it in b.gallery.selected_items()] == ["i2"]
    tview = item_view(b.tree.table)
    tview.setFocus()
    spin(app)
    leaf = next(tview.model().index(r, 0) for r in range(tview.model().rowCount())
                if not tview.model().hasChildren(tview.model().index(r, 0)))
    tview.setCurrentIndex(leaf)
    press(tview, QtCore.Qt.Key.Key_Right)
    spin(app)
    assert focused(b) == "gallery"


def test_an_arrow_selects_the_only_item(app, browser):
    b = browser
    b.gallery.set_query("clip1")
    spin(app, 30)
    view = item_view(b.grid)
    view.setFocus()
    spin(app)
    view.setCurrentIndex(view.model().index(0, 0))
    view.selectionModel().clearSelection()
    spin(app)
    assert not b.gallery.selected_items()
    press(view, QtCore.Qt.Key.Key_Down)
    spin(app)
    assert [it.id for it in b.gallery.selected_items()] == ["i1"]


def test_space_and_enter_toggle_and_delete_keeps_the_drawer_focus(app, browser):
    b = browser
    g = b.gallery
    g.select(["i0"])
    view = item_view(b.grid)
    view.setFocus()
    spin(app)
    press(view, QtCore.Qt.Key.Key_Space)
    spin(app)
    assert b.drawer.keys() == ["clip0"]
    press(view, QtCore.Qt.Key.Key_Return)                 # all in already: out again
    spin(app)
    assert b.drawer.keys() == []
    g.select(["i0", "i1", "i2"])
    press(view, QtCore.Qt.Key.Key_Space)
    spin(app)
    assert b.drawer.keys() == ["clip0", "clip1", "clip2"]
    dview = item_view(b.drawer.table)
    dview.setFocus()
    spin(app)
    dview.setCurrentIndex(dview.model().index(1, 0))
    dview.selectionModel().select(dview.model().index(1, 0),
                                  QtCore.QItemSelectionModel.SelectionFlag.ClearAndSelect
                                  | QtCore.QItemSelectionModel.SelectionFlag.Rows)
    spin(app)
    press(dview, QtCore.Qt.Key.Key_Delete)
    spin(app, 20)
    assert b.drawer.keys() == ["clip0", "clip2"]
    assert focused(b) == "drawer"
    assert [r["key"] for r in b.drawer.rows.selected()] == ["clip2"]   # the one after it
    press(QtWidgets.QApplication.focusWidget(), QtCore.Qt.Key.Key_Backspace)
    spin(app, 20)
    assert b.drawer.keys() == ["clip0"] and focused(b) == "drawer"


def test_the_preview_drags_its_item_out(app, browser, monkeypatch):
    b = browser
    item = b.gallery.library.get("i1")
    b.details.setItem(item)
    spin(app)
    started = []
    monkeypatch.setattr(QtGui.QDrag, "exec", lambda self, *a: started.append(self.mimeData()) or 0)
    prev = b.details.preview
    QtTest.QTest.mousePress(prev, QtCore.Qt.MouseButton.LeftButton, pos=QtCore.QPoint(10, 10))
    move = QtGui.QMouseEvent(QtCore.QEvent.Type.MouseMove, QtCore.QPointF(60, 60), QtCore.QPointF(60, 60),
                             QtCore.Qt.MouseButton.NoButton, QtCore.Qt.MouseButton.LeftButton,
                             QtCore.Qt.KeyboardModifier.NoModifier)
    QtWidgets.QApplication.sendEvent(prev, move)
    assert len(started) == 1 and started[0].hasUrls()


def test_tiles_in_the_drawer_are_ringed(app, browser):
    b = browser
    g = b.gallery
    i0, i1, i2 = (g.library.get(f"i{n}") for n in range(3))
    assert b.grid.outline(i0) is None
    b.drawer.addItems([i0, i1])
    b.drawer.setEnabledKeys(["clip1"], False)
    spin(app)
    assert b.grid.outline(i0) == "severity.info"          # blue: in the drawer
    assert b.grid.outline(i1) == "severity.warning"       # amber: in it, disabled
    assert b.grid.outline(i2) is None
    b.grid.grab()                                         # paints without error
