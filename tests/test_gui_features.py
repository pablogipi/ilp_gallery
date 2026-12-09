"""View, copy, rescan, display names, list mode and toolbar extras of the oui gallery.
Offscreen; skipped without oui."""

from __future__ import annotations

import os
import sys
import threading
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
oui = pytest.importorskip("oui")

from PySide6 import QtCore, QtGui, QtWidgets  # noqa: E402

from ilp_gallery.core import DataSource, GalleryItem, make_record  # noqa: E402
from ilp_gallery.core.viewer import Viewer  # noqa: E402
from ilp_gallery.gui import Gallery, GalleryBrowser  # noqa: E402

POSIX = pytest.mark.skipif(sys.platform == "win32", reason="POSIX shell")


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


def clip(name, **kw):
    return make_record(f"/pub/{name}.mov", id=name, name=name, **kw)


def it(record):
    return GalleryItem.from_dict(record)


# ---------------------------------------------------------------- core.viewer
def test_viewer_media_and_commands():
    mov = it(clip("run_001"))
    still = it(make_record("/pub/model.png", id="m", preview="/pub/model_turn.mp4"))
    bare = it(make_record("/pub/plain.png", id="p"))
    v = Viewer("rv {previews}")
    assert v.media(mov) == "/pub/run_001.mov" and v.media(still) == "/pub/model_turn.mp4"
    assert v.can_view(mov) and not v.can_view(bare)
    assert v.commands([mov, bare, still]) == ["rv /pub/run_001.mov /pub/model_turn.mp4"]
    one = Viewer("rv {preview} -name {name}")
    assert one.commands([mov]) == ["rv /pub/run_001.mov -name run_001"]
    by_field = Viewer("rv {preview}", field="movie")
    with_movie = it(make_record("/pub/a.png", id="a", movie="/pub/a_v2.mov"))
    assert by_field.media(with_movie) == "/pub/a_v2.mov" and not by_field.can_view(mov)
    assert not Viewer("") and not Viewer("").can_view(mov)


@POSIX
def test_viewer_launch_reports_a_quick_failure():
    ok = Viewer("true {preview}").launch("true")
    ok.process.wait(5)
    assert ok.failure() is None
    bad = Viewer("x").launch("sh -c 'echo boom >&2; exit 3'")
    bad.process.wait(5)
    failure = bad.failure()
    assert "exit code 3" in failure and "boom" in failure
    gone = Viewer("x").launch("definitely_not_a_player_xyz")
    gone.process.wait(5)
    assert "not found" in gone.failure()
    with pytest.raises(FileNotFoundError):
        Viewer("x", shell=False).launch("definitely_not_a_player_xyz")


# ---------------------------------------------------------------- gallery commands
@pytest.fixture
def gallery(app):
    g = Gallery()
    g.set_items([clip("run_001", category_paths=[["loco", "run"]]), clip("walk_002"),
                 make_record("/pub/plain.png", id="plain", name="plain")])
    yield g
    g._poll_timer.stop()
    g.deleteLater()


@POSIX
def test_view_runs_the_command_and_double_click_views(app, gallery, tmp_path):
    out = tmp_path / "viewed.txt"
    gallery.set_view_command(f"echo {{previews}} > {out}")
    logs = []
    gallery.logMessage.connect(logs.append)
    rows = [gallery.rows.row("run_001"), gallery.rows.row("walk_002")]
    view = gallery.view_command()
    assert view.state(rows).enabled and view.state(rows).title == "View (2)"
    assert not view.state([gallery.rows.row("plain")]).enabled
    assert gallery.activate_command() is view                # no default action: double-click views
    view.trigger(rows)
    end = time.monotonic() + 5
    while not out.exists() or not out.read_text().strip():
        assert time.monotonic() < end
        time.sleep(0.02)
    assert out.read_text().split() == ["/pub/run_001.mov", "/pub/walk_002.mov"]
    assert any(line.startswith("View: echo") for line in logs)
    gallery.add_action("Open", lambda items: None, default=True)
    assert gallery.activate_command() is not view            # a default action comes first


def test_view_without_a_command_says_so(app, gallery):
    logs = []
    gallery.logMessage.connect(logs.append)
    assert gallery.view([gallery.rows.row("run_001")]) == 0
    assert "No view command" in logs[-1]
    assert gallery.activate_command() is None


def test_copy_paths_and_export_command(app, gallery):
    rows = [gallery.rows.row("run_001"), gallery.rows.row("walk_002")]
    assert gallery.copy_paths(rows) == "/pub/run_001.mov\n/pub/walk_002.mov"
    assert QtGui.QGuiApplication.clipboard().text() == "/pub/run_001.mov\n/pub/walk_002.mov"
    copy_cmd = gallery._copy_command
    assert not copy_cmd.state(rows).visible                  # no command template yet
    gallery.command_template = "ingest --name {name}"
    assert copy_cmd.state(rows).visible
    assert gallery.copy_command(rows) == "ingest --name run_001\ningest --name walk_002"
    assert gallery._copy_paths in gallery.shortcut_commands()


def test_rescan_rebuilds_in_a_worker_then_reloads(app):
    class Scanned(DataSource):
        name = "scanned"

        def __init__(self):
            super().__init__()
            self.scans = 0
            self.threads = []

        def load(self):
            return [clip(f"c{n}") for n in range(self.scans)]

        def rebuild(self, progress=None, log=None):
            self.threads.append(threading.current_thread())
            self.scans += 2
            if log:
                log("found 2 new clips")
            if progress:
                progress(1, 1)

    g = Gallery()
    rescan = g.rescan_command()
    assert not rescan.state([]).visible                      # nothing can rebuild
    src = g.add_source(Scanned())
    spin(app, lambda: not g.is_loading())
    assert rescan.state([]).visible and len(g.rows.rows()) == 0
    logs = []
    g.logMessage.connect(logs.append)
    rescan.trigger([])
    spin(app, lambda: len(g.rows.rows()) == 2)
    assert threading.main_thread() not in src.threads
    assert "found 2 new clips" in logs
    g._poll_timer.stop()


# ---------------------------------------------------------------- browser
@pytest.fixture
def browser(app):
    short = lambda item: item.name.replace("_", " ")  # noqa: E731
    b = GalleryBrowser(title=short, drawer=True, favourites=None)
    b.gallery.set_items([clip("run_001"), clip("walk_002")])
    b.resize(1000, 600)
    b.show()
    spin(app)
    yield b
    b.gallery._poll_timer.stop()
    b.close()
    b.deleteLater()
    spin(app)


def test_display_names_in_grid_list_and_drawer(app, browser):
    item = browser.gallery.rows.row("run_001")
    assert browser.title_of(item) == "run 001"
    browser.drawer.addItems([item])
    assert browser.drawer.rows.row("run_001")["label"] == "run 001"
    plain = GalleryBrowser(favourites=None, tree=False)
    assert plain.title_of(item) == "run_001"                 # an item field by default
    plain.deleteLater()


def test_list_mode_toggles_and_is_remembered(app, browser):
    assert browser.viewMode() == "grid"
    assert browser.view_toggle.state([]).title == "Show as list"
    browser.gallery.select("walk_002")
    browser.view_toggle.trigger([])
    assert browser.viewMode() == "list" and browser.views.currentWidget() is browser.list
    assert not browser.wheel.isEnabled()
    assert browser.gallery.current_item().id == "walk_002"   # same Rows: selection stays
    assert browser.uiState()["view"] == "list"
    browser.setUiState({"view": "grid"})
    assert browser.viewMode() == "grid" and browser.wheel.isEnabled()
    with pytest.raises(ValueError):
        browser.setViewMode("cards")


def test_toolbar_extras(app, browser):
    label = browser.addToolbarLabel("/obj/motion_clips1")
    assert isinstance(label, oui.Label) and label.text() == "/obj/motion_clips1"
    assert label.minimumWidth() > 0
    extra = oui.Command("Sync", icon="UI_refresh", needs_rows=False, run=lambda items: None)
    browser.addToolbarCommand(extra)
    assert browser.toolbar.commands()[-1] is extra
    w = QtWidgets.QCheckBox("Live")
    browser.addToolbarWidget(w)
    assert w.parent() is not None


def test_drawer_views_when_there_is_a_view_command(app, browser):
    assert browser.drawer.viewer is None
    browser.gallery.set_view_command("rv {previews}")
    assert browser.drawer.viewer is not None
    seen = []
    browser.gallery.view = lambda items: seen.append([i.id for i in items]) or 1
    browser.drawer.setEntries(["run_001", "gone_9"])
    browser.drawer.show_command.trigger([browser.drawer.rows.row("run_001")])
    assert seen == [["run_001"]]
    browser.gallery.set_view_command(None)
    assert browser.drawer.viewer is None


def test_rescan_and_view_toggle_are_in_the_toolbar(app, browser):
    cmds = browser.toolbar.commands()
    assert browser.reload_command in cmds and browser.gallery.rescan_command() in cmds
    assert browser.view_toggle in cmds
