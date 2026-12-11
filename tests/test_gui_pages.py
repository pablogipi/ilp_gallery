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
    assert win.page_switch is not None
    # the switch is first in each page's toolbar, before the search
    for key in win.pages():
        page = win.page(key)
        assert page.top.itemAt(0).widget() is win._switches[key]
    assert win.windowTitle() == "Megascans - Global Library"
    tips = [b.toolTip() for b in win.page_switch.findChildren(oui.Button)]
    assert tips[0].startswith("Global Library (Ctrl+1)") and "Ctrl+Tab" in tips[0]
    assert tips[1].startswith("Show Assets (Ctrl+2)")
    assert win.count.text() == "3 items"
    assert win.export_button is not None                     # Ingest is the global page's

    seen = []
    win.pageChanged.connect(seen.append)
    win.page_switch.setChecked(1)                            # click "Show Assets"
    spin(app)
    assert win.currentPage() == "show" and seen == ["show"]
    assert win.windowTitle() == "Megascans - Show Assets"
    assert win.page_switch is win._switches["show"] and win.page_switch.checked() == 1
    win.setPageWindowTitle("show", "Megascans - Show Assets (dev_cg)")
    assert win.windowTitle() == "Megascans - Show Assets (dev_cg)"
    assert win.currentGallery() is show.gallery
    assert win.count.text() == "2 items"
    assert win.export_button is None                         # the show page has no exporter
    assert not [b for b in win._footer.findChildren(QtWidgets.QAbstractButton)
                if b.isVisible() and b.text() == "Ingest"]   # the old one is gone at once

    win.setCurrentPage("global")
    spin(app)
    assert win.page_switch.checked() == 0 and win.count.text() == "3 items"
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
