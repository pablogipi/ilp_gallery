"""GalleryWindow pages: several galleries in one window, a switch at the top, the footer
following the page shown. Offscreen; skipped where oui isn't available."""

from __future__ import annotations

import os
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
oui = pytest.importorskip("oui")

from PySide6 import QtCore, QtWidgets  # noqa: E402

from ilp_gallery.core import RecordsSource, make_record  # noqa: E402
from ilp_gallery.gui import GalleryWindow  # noqa: E402


@pytest.fixture(scope="session")
def app():
    return QtWidgets.QApplication.instance() or oui.standalone()


def spin(app, done=None, timeout=5.0):
    end = time.monotonic() + timeout
    while True:
        app.processEvents(QtCore.QEventLoop.ProcessEventsFlag.AllEvents, 20)
        if done is None or done():
            return
        if time.monotonic() > end:
            raise AssertionError("timed out")
        time.sleep(0.005)


def records(prefix, n):
    return [make_record(f"/x/{prefix}{i}.jpg", id=f"{prefix}{i}", name=f"{prefix} {i}") for i in range(n)]


def test_one_page_has_no_switch(app):
    win = GalleryWindow(title="One", quit=False)
    assert win.pages() == ["main"] and win.currentPage() == "main"
    assert win.page_switch is None and win.windowTitle() == "One"
    assert not win.browser.items_pane.tab.isVisibleTo(win)    # no tab over the tiles
    assert win.currentBrowser() is win.browser and win.currentGallery() is win.gallery


def test_pages_switch_and_footer_follows(app):
    win = GalleryWindow(title="Megascans", page_key="global", page_title="Global Library", quit=False)
    win.gallery.add_source(RecordsSource(records("g", 3), name="g"))
    show = win.addPage("show", "Show Assets")
    show.gallery.add_source(RecordsSource(records("s", 2), name="s"))
    ran = []
    win.gallery.register_exporter(lambda items: ran.append(items), label="Ingest", default=True)
    win.show()
    spin(app, lambda: len(win.gallery.rows.rows()) == 3 and len(show.gallery.rows.rows()) == 2)
    spin(app)

    assert win.pages() == ["global", "show"]
    assert win.gallery is win.page("global").gallery and win.browser is win.page("global")
    # two pages: a PageSwitch, first in each page's toolbar, before the search
    from ilp_gallery.gui import PageSwitch
    assert isinstance(win.page_switch, PageSwitch)
    for key in win.pages():
        page = win.page(key)
        assert page.top.itemAt(0).widget() is win._switches[key]
    assert win.page_switch.labels() == ["GLOBAL LIBRARY", "SHOW ASSETS"]
    assert win.windowTitle() == "Megascans - Global Library"
    tip = win.page_switch.toolTip()
    assert tip.startswith("Global Library") and "Ctrl+Tab for Show Assets" in tip
    assert win.count.text() == "3 items"
    assert win.export_button is not None                     # Ingest is the global page's

    seen = []
    win.pageChanged.connect(seen.append)
    win.page_switch.flip()                                   # a click on the switch
    spin(app)
    assert win.currentPage() == "show" and seen == ["show"]
    assert win.windowTitle() == "Megascans - Show Assets"
    assert win.page_switch is win._switches["show"] and win.page_switch.index() == 1
    assert all(sw.index() == 1 for sw in win._switches.values())      # every page's in step
    assert win.page_switch.toolTip().startswith("Show Assets")
    win.setPageWindowTitle("show", "Megascans - Show Assets (dev_cg)")
    assert win.windowTitle() == "Megascans - Show Assets (dev_cg)"
    assert win.currentGallery() is show.gallery
    assert win.count.text() == "2 items"
    assert win.export_button is None                         # the show page has no exporter
    assert not [b for b in win._footer.findChildren(QtWidgets.QAbstractButton)
                if b.isVisible() and b.text() == "Ingest"]   # the old one is gone at once

    win.setCurrentPage("global")
    spin(app)
    assert win.page_switch.index() == 0 and win.count.text() == "3 items"
    assert win.export_button is not None
    # the hidden page's changes don't touch the footer
    show.gallery.set_query("s 1")
    spin(app)
    assert win.count.text() == "3 items"
    win.close()


def test_page_shortcuts_and_file_menu(app):
    from PySide6.QtTest import QTest

    win = GalleryWindow(title="T", quit=True)
    assert win._page_commands == [] and win._cycle_commands == []    # one page: nothing to switch
    win._file_menu.aboutToShow.emit()                        # oui fills a menu as it opens
    assert [a.text().split("\t")[0] for a in win._file_menu.actions() if a.text()] == ["Quit"]
    win.addPage("b", "B")
    win.addPage("c", "C")
    assert [c.shortcut for c in win._page_commands] == ["Ctrl+1", "Ctrl+2", "Ctrl+3"]
    assert [c.shortcut for c in win._cycle_commands] == ["Ctrl+Tab", "Ctrl+Shift+Tab"]
    win._page_commands[2].run([])                            # Ctrl+3
    assert win.currentPage() == "c"
    # File: the galleries, next/previous, then Quit; one File menu however many pages
    win._file_menu.aboutToShow.emit()
    names = [a.text().split("\t")[0] for a in win._file_menu.actions() if not a.isSeparator()]
    assert [n for n in names if n] == ["T", "B", "C", "Next Gallery", "Previous Gallery", "Quit"]
    bar = [a.text().replace("&", "") for a in win.menuBar().actions()]
    assert bar.count("File") == 1 and bar.index("File") == 0
    # real keys, from the tiles: Ctrl+Tab goes round, Ctrl+Shift+Tab back
    win.show()
    win.activateWindow()
    spin(app)
    for want in ("main", "b", "c"):
        win.currentBrowser().grid.setFocus()
        spin(app)
        QTest.keyClick(QtWidgets.QApplication.focusWidget() or win, QtCore.Qt.Key.Key_Tab,
                       QtCore.Qt.KeyboardModifier.ControlModifier)
        spin(app)
        assert win.currentPage() == want
    win.currentBrowser().grid.setFocus()
    spin(app)
    QTest.keyClick(QtWidgets.QApplication.focusWidget() or win, QtCore.Qt.Key.Key_Backtab,
                   QtCore.Qt.KeyboardModifier.ControlModifier | QtCore.Qt.KeyboardModifier.ShiftModifier)
    spin(app)
    assert win.currentPage() == "b"                          # back from C
    with pytest.raises(ValueError):
        win.addPage("b", "Again")
    with pytest.raises(KeyError):
        win.page("nope")
    win.close()


def test_three_pages_get_buttons_and_labels_can_be_given(app):
    win = GalleryWindow(title="T", quit=False, page_label="MEGASCANS")
    win.addPage("b", "Show Assets", label="SHOW", color="task.lighting")
    from ilp_gallery.gui import PageSwitch
    assert win.page_switch.labels() == ["MEGASCANS", "SHOW"]
    assert win.page_switch._colors == ["action.primary", "task.lighting"]
    win.addPage("c", "C")
    assert isinstance(win.page_switch, oui.ButtonGroup)       # three: a row of buttons
    tips = [b.toolTip() for b in win.page_switch.findChildren(oui.Button)]
    assert tips[2].startswith("C (Ctrl+3)")


def test_page_switch_on_its_own(app):
    from PySide6.QtTest import QTest
    from ilp_gallery.gui import PageSwitch

    sw = PageSwitch(["MEGASCANS", "SHOW"], tooltips=["on Megascans", "on the show"])
    got = []
    sw.indexChanged.connect(got.append)
    sw.show()
    spin(app)
    assert sw.index() == 0 and sw.toolTip() == "on Megascans"
    QTest.mouseClick(sw, QtCore.Qt.MouseButton.LeftButton)
    assert sw.index() == 1 and got == [1] and sw.toolTip() == "on the show"
    sw.setFocus()
    QTest.keyClick(sw, QtCore.Qt.Key.Key_Space)
    assert sw.index() == 0 and got == [1, 0]
    sw.setIndex(1)                                            # from code: no signal
    assert got == [1, 0]
    spin(app, lambda: sw._pos == 0.0, timeout=2)              # slides all the way
    assert sw.sizeHint().height() == oui.theme(sw).px("density.control_small")
    with pytest.raises(ValueError):
        PageSwitch(["A", "B", "C"])
    sw.close()
