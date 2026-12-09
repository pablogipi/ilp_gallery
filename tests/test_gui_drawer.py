"""The drawer on oui: entries, states, edits, node-sync semantics, drops, the Assigned
group, badges and the Run button. Offscreen; skipped without oui."""

from __future__ import annotations

import json
import os
import threading
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
oui = pytest.importorskip("oui")

from PySide6 import QtCore, QtGui, QtWidgets  # noqa: E402

from ilp_gallery.core import RecordsSource, make_record  # noqa: E402
from ilp_gallery.core.drawer import STATE_MISSING, STATE_OK, STATE_OUTDATED, DrawerEntry  # noqa: E402
from ilp_gallery.drag import MIME_ITEMS  # noqa: E402
from ilp_gallery.gui import Drawer, GalleryBrowser  # noqa: E402


@pytest.fixture(scope="session")
def app():
    return QtWidgets.QApplication.instance() or oui.standalone()


@pytest.fixture(autouse=True)
def settings_file(tmp_path, monkeypatch):
    monkeypatch.setenv("OUI_SETTINGS_PATH", str(tmp_path / "settings.conf"))


def spin(app, done=None, timeout=5.0):
    end = time.monotonic() + timeout
    while True:
        app.processEvents(QtCore.QEventLoop.ProcessEventsFlag.AllEvents, 20)
        if done is None or done():
            return
        if time.monotonic() > end:
            raise AssertionError("timed out")
        time.sleep(0.005)


NAMES = ["run_000", "walk_001", "punch_002", "idle_003"]


def records(version="v001"):
    return [make_record(f"/pub/{version}/{n}.fbx", id=f"{n}_{version}", name=n, type="image",
                        category_paths=[["locomotion", n.split("_")[0]]]) for n in NAMES]


@pytest.fixture
def browser(app):
    b = GalleryBrowser(drawer={"title": "Clips"}, favourites=None)
    b._records = records()
    b.gallery.add_source(RecordsSource(lambda: b._records, name="clips"))
    b.resize(1000, 600)
    b.show()
    spin(app, lambda: len(b.gallery.rows.rows()) == 4)
    spin(app, lambda: b.drawer._index)
    yield b
    b.gallery._poll_timer.stop()
    b.close()
    b.deleteLater()
    spin(app)


def item(b, name):
    return next(it for it in b.gallery.rows.rows() if it.name == name)


# ---------------------------------------------------------------- entries
def test_set_entries_is_silent_and_add_items_is_an_edit(app, browser):
    d = browser.drawer
    edits = []
    d.entriesChanged.connect(lambda e: edits.append([x.key for x in e]))
    d.setEntries(["run_000", ("walk_001", "/pub/v001/walk_001.fbx", False), "run_000"])
    assert d.keys() == ["run_000", "walk_001"] and edits == []
    assert [e.enabled for e in d.entries()] == [True, False]
    assert d.addItems([item(browser, "punch_002"), item(browser, "run_000")]) == 1   # run_000 already in
    assert edits == [["run_000", "walk_001", "punch_002"]]
    assert d.heading.text() == "Clips: 3  (2 enabled)"


def test_states_and_update_to_latest(app, browser):
    d = browser.drawer
    d.setEntries([DrawerEntry("run_000", "/pub/v001/run_000.fbx"),
                  DrawerEntry("walk_001", "/pub/v000/walk_001.fbx"),
                  DrawerEntry("jump_009", "/pub/v001/jump_009.fbx")])
    assert d.states() == {"run_000": STATE_OK, "walk_001": STATE_OUTDATED, "jump_009": STATE_MISSING}
    assert d.status.text() == "1 outdated  ·  1 missing"
    assert d.update_button.isVisibleTo(d)
    assert d.items() == [item(browser, "run_000"), item(browser, "walk_001")]     # the missing one left out
    edits = []
    d.entriesChanged.connect(edits.append)
    assert d.updateToLatest() == 1
    assert d.states()["walk_001"] == STATE_OK and len(edits) == 1
    assert not d.update_button.isVisibleTo(d)


def test_a_new_published_version_makes_entries_outdated(app, browser):
    d = browser.drawer
    d.addItems([item(browser, "run_000")])
    browser._records = records("v002")
    browser.gallery.reload()
    spin(app, lambda: d.states().get("run_000") == STATE_OUTDATED)
    assert d.item("run_000").path == "/pub/v002/run_000.fbx"


def test_checks_enable_and_disable(app, browser):
    d = browser.drawer
    d.setEntries(["run_000", "walk_001"])
    edits = []
    d.entriesChanged.connect(lambda e: edits.append([x.enabled for x in e]))
    d.rows.setChecked(["walk_001"], False)                 # the user unticks walk_001
    spin(app)
    assert edits == [[True, False]]
    assert [it.name for it in d.items(enabled_only=True)] == ["run_000"]
    d.setEnabledKeys(["walk_001"], True)
    assert edits[-1] == [True, True]


def test_remove_clear_and_move(app, browser):
    d = browser.drawer
    d.setEntries(NAMES)
    d.move(["punch_002"], -1)
    assert d.keys() == ["run_000", "punch_002", "walk_001", "idle_003"]
    d.move(["run_000"], -1)                               # already first: no change
    assert d.keys()[0] == "run_000"
    d.move(["run_000", "punch_002"], 1)
    assert d.keys() == ["walk_001", "run_000", "punch_002", "idle_003"]
    d.removeKeys(["walk_001", "nope"])
    assert d.keys() == ["run_000", "punch_002", "idle_003"]
    d.remove_command.trigger([d.rows.row("idle_003")])
    assert d.keys() == ["run_000", "punch_002"]
    d.clear()
    assert d.keys() == []
    assert not d.clear_command.state([]).enabled


def test_current_key_is_not_an_edit(app, browser):
    d = browser.drawer
    d.setEntries(["run_000", "walk_001"])
    edits = []
    d.entriesChanged.connect(edits.append)
    d.setCurrentKey("walk_001")
    assert d.currentKey() == "walk_001" and edits == []
    assert d._style(d.rows.row("walk_001")) == "strong"
    assert d._style({"key": "x", "state": STATE_MISSING}) == "faint"
    assert d._variant({"state": STATE_OUTDATED}) == "warning"


def test_actions_viewer_and_show_in_gallery(app, browser):
    d = browser.drawer
    d.setEntries(NAMES)
    got = []
    one = d.addAction("Set as current", lambda entries: got.append([e.key for e in entries]), single=True)
    rows = [d.rows.row("run_000"), d.rows.row("walk_001")]
    assert not one.state(rows).enabled and one.state(rows[:1]).enabled
    one.trigger(rows[:1])
    assert got == [["run_000"]]
    # double-click with no viewer: show it in the gallery, clearing what hides it
    browser.gallery.set_query("punch")
    spin(app)
    d.show_command.trigger([d.rows.row("walk_001")])
    spin(app)
    assert browser.gallery.query() == "" and browser.gallery.current_item().name == "walk_001"
    seen = []
    d.viewer = lambda entries: seen.append([e.key for e in entries])
    d.show_command.trigger([d.rows.row("idle_003")])
    assert seen == [["idle_003"]]


def test_a_click_on_an_entry_selects_its_item(app, browser):
    d = browser.drawer
    d.setEntries(NAMES)
    spin(app)
    d.rows.setCurrent("punch_002")                  # what a click does
    spin(app)
    assert browser.gallery.current_item().name == "punch_002"
    assert browser.details.item().name == "punch_002"
    d.setEntries(NAMES + ["gone_999"])              # an entry not in the library: nothing to show
    d.rows.setCurrent("gone_999")
    spin(app)
    assert browser.gallery.current_item().name == "punch_002"


# ---------------------------------------------------------------- the gallery side
def test_add_to_drawer_command(app, browser):
    cmd = browser._add_to_drawer
    run = item(browser, "run_000")
    assert cmd.state([run]).enabled
    cmd.trigger([run])
    assert browser.drawer.keys() == ["run_000"]
    off = cmd.state([run])
    assert not off.enabled and "clips" in off.reason


def test_assigned_group_and_badges(app, browser):
    d = browser.drawer
    d.setEntries([("run_000", "", True), ("walk_001", "", False)])
    spin(app, lambda: "Assigned" in {n["key"] for n in browser.tree.rows.rows()})
    browser.tree.pick("Assigned")
    spin(app)
    assert sorted(it.name for it in browser.gallery.visible_items()) == ["run_000", "walk_001"]
    assert browser.grid.badges(item(browser, "run_000")) == ["UI_circle_check"]
    assert browser.grid.badges(item(browser, "walk_001")) == ["UI_circle"]
    assert browser.grid.badges(item(browser, "idle_003")) == []
    d.removeKeys(["walk_001"])
    spin(app, lambda: [it.name for it in browser.gallery.visible_items()] == ["run_000"])


def test_run_button_exports_enabled_entries(app, browser):
    got, threads = [], []

    def apply(item):
        threads.append(threading.current_thread())
        got.append(item.name)

    browser.gallery.register_exporter(apply, label="Apply", threaded=False)
    d = browser.drawer
    d.setEntries([("run_000", "", True), ("walk_001", "", False), ("idle_003", "", True), ("gone_9", "", True)])
    spin(app, lambda: d.run_button.text() == "Apply (2)")      # oui redraws a refreshed Command next pass
    d._run_command.trigger([])
    spin(app, lambda: got)
    assert got == ["run_000", "idle_003"]
    d.clear()
    spin(app, lambda: d.run_button.text() == "Apply (0)")
    assert not d._run_command.state([]).enabled


# ---------------------------------------------------------------- drops
def _drop(app, target, md):
    pos = QtCore.QPointF(target.width() / 2, target.height() / 2)
    enter = QtGui.QDragEnterEvent(pos.toPoint(), QtCore.Qt.DropAction.CopyAction, md,
                                  QtCore.Qt.MouseButton.LeftButton, QtCore.Qt.KeyboardModifier.NoModifier)
    QtWidgets.QApplication.sendEvent(target, enter)
    accepted = enter.isAccepted()
    if accepted:
        assert target._ring.isVisibleTo(target)
        drop = QtGui.QDropEvent(pos, QtCore.Qt.DropAction.CopyAction, md,
                                QtCore.Qt.MouseButton.LeftButton, QtCore.Qt.KeyboardModifier.NoModifier)
        QtWidgets.QApplication.sendEvent(target, drop)
        assert not target._ring.isVisibleTo(target)
    return accepted


def test_dropping_tiles_adds_them(app, browser):
    g = browser.gallery
    md = g.drag_mime([item(browser, "punch_002"), item(browser, "idle_003")])
    edits = []
    browser.drawer.entriesChanged.connect(edits.append)
    assert _drop(app, browser.drawer, md)
    assert browser.drawer.keys() == ["punch_002", "idle_003"] and len(edits) == 1


def test_dropping_records_from_another_gallery(app, browser):
    md = QtCore.QMimeData()
    md.setData(MIME_ITEMS, json.dumps([make_record("/other/lib/kick_042.fbx", id="x", name="kick_042",
                                                   type="image")]).encode())
    assert _drop(app, browser.drawer, md)
    assert browser.drawer.keys() == ["kick_042"]
    assert browser.drawer.states()["kick_042"] == STATE_MISSING      # not in this library


def test_other_drags_are_refused(app, browser):
    md = QtCore.QMimeData()
    md.setText("hello")
    assert not _drop(app, browser.drawer, md)
    assert browser.drawer.keys() == []


def test_drawer_alone_with_an_id_key(app):
    from ilp_gallery.gui import Gallery

    g = Gallery()
    g.set_items(records())
    d = Drawer(g, key="id", pinned=None, title="Batch")
    d.addItems(list(g.rows.rows())[:2])
    assert d.keys() == ["run_000_v001", "walk_001_v001"]
    assert "Batch" in d.heading.text() and "Assigned" not in [label for label, _ in g.pinned_groups()]
    g._poll_timer.stop()
