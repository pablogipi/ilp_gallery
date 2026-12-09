"""The oui gallery layer: sources into oui.Rows, polling deltas, search, exporters and
actions as oui Commands. Runs offscreen; skipped where oui isn't available."""

from __future__ import annotations

import os
import sys
import threading
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
oui = pytest.importorskip("oui")

from PySide6 import QtCore, QtWidgets  # noqa: E402

from ilp_gallery.core import Changes, DataSource, GalleryItem, RecordsSource, make_record  # noqa: E402
from ilp_gallery.gui import Gallery, search_text  # noqa: E402


@pytest.fixture(scope="session")
def app():
    return QtWidgets.QApplication.instance() or oui.standalone()


def wait(app, done, timeout=5.0):
    """Run the event loop until ``done()`` is true."""
    end = time.monotonic() + timeout
    while not done():
        if time.monotonic() > end:
            raise AssertionError("timed out")
        app.processEvents(QtCore.QEventLoop.ProcessEventsFlag.AllEvents, 20)
        time.sleep(0.005)


def recs(*names, **kw):
    return [make_record(f"/lib/{n}.png", id=n, name=n, **kw) for n in names]


class Polled(DataSource):
    name = "polled"
    poll_interval = 0.05

    def __init__(self, records):
        super().__init__()
        self.records = list(records)
        self.pending = None
        self.loads = 0
        self.threads = set()

    def load(self):
        self.loads += 1
        self.threads.add(threading.current_thread())
        return list(self.records)

    def poll(self):
        p, self.pending = self.pending, None
        return p


class Broken(DataSource):
    name = "broken"

    def __init__(self):
        super().__init__()
        self.fixed = False

    def load(self):
        if not self.fixed:
            raise OSError("share offline")
        return recs("late")


@pytest.fixture
def gallery(app):
    g = Gallery()
    g._poll_timer.setInterval(20)
    yield g
    g._poll_timer.stop()
    g.deleteLater()


def keys(gallery):
    return [it.id for it in gallery.rows.rows()]


# ---------------------------------------------------------------- loading
def test_source_loads_into_rows_off_the_gui_thread(app, gallery):
    src = Polled(recs("a", "b", "c"))
    loaded = []
    gallery.sourceLoaded.connect(lambda s, n: loaded.append((s.name, n)))
    gallery.add_source(src)
    wait(app, lambda: loaded)
    assert keys(gallery) == ["a", "b", "c"]
    assert all(isinstance(it, GalleryItem) for it in gallery.rows.rows())
    assert loaded == [("polled", 3)]
    assert threading.main_thread() not in src.threads


def test_same_source_name_is_kept(app, gallery):
    first = gallery.add_source(RecordsSource(recs("a"), name="pub"))
    again = gallery.add_source(RecordsSource(recs("b"), name="pub"))
    assert again is first


def test_one_broken_source_does_not_hide_the_others(app, gallery):
    failed, logs = [], []
    gallery.sourceFailed.connect(lambda s, e: failed.append((s.name, e)))
    gallery.logMessage.connect(logs.append)
    gallery.add_source(RecordsSource(recs("a", "b"), name="good"))
    gallery.add_source(Broken())
    wait(app, lambda: failed and not gallery.is_loading())
    assert keys(gallery) == ["a", "b"]
    assert failed[0][0] == "broken" and "share offline" in failed[0][1]
    assert any("loading failed" in line for line in logs)


def test_items_loaded_before_a_failure_still_show(app, gallery):
    """A load that only had a broken source left (an earlier load took the good one
    before it was cancelled) shows the library's items, not the error page."""
    gallery.library.register_source(RecordsSource(recs("a"), name="good"))
    gallery.library.apply(gallery.library.source("good"), gallery.library.prepare(
        gallery.library.source("good"), recs("a")), reset=True)
    failed = []
    gallery.sourceFailed.connect(lambda s, e: failed.append(s.name))
    gallery.add_source(Broken())
    wait(app, lambda: failed and not gallery.is_loading())
    assert keys(gallery) == ["a"]
    assert gallery.rows.state != "error"


def test_all_sources_failing_is_an_error_with_retry(app, gallery):
    src = Broken()
    gallery.add_source(src)
    wait(app, lambda: not gallery.is_loading())
    assert gallery.rows.state == "error"      # the views show it with Retry
    src.fixed = True                       # what Retry would do: load again
    gallery.reload_source(src)
    wait(app, lambda: keys(gallery) == ["late"])


def test_reload_replaces_a_sources_items(app, gallery):
    src = Polled(recs("a", "b"))
    gallery.add_source(src)
    wait(app, lambda: keys(gallery) == ["a", "b"])
    src.records = recs("b", "c")
    gallery.reload()
    wait(app, lambda: keys(gallery) == ["b", "c"])


def test_set_items_is_immediate(app, gallery):
    gallery.set_items(recs("x", "y"))
    assert keys(gallery) == ["x", "y"]


def test_remove_source_drops_its_rows(app, gallery):
    gallery.add_source(RecordsSource(recs("a"), name="one"))
    gallery.add_source(RecordsSource(recs("b"), name="two"))
    wait(app, lambda: sorted(keys(gallery)) == ["a", "b"])
    gallery.remove_source("one")
    assert keys(gallery) == ["b"]


# ---------------------------------------------------------------- polling
def test_poll_updates_adds_and_removes_rows(app, gallery):
    src = Polled(recs("a", "b"))
    gallery.add_source(src)
    wait(app, lambda: keys(gallery) == ["a", "b"])
    changed = make_record("/lib/a.png", id="a", name="a v2")
    src.pending = Changes(updated=[changed] + recs("c"), removed=["b"])
    wait(app, lambda: sorted(keys(gallery)) == ["a", "c"])
    assert gallery.rows.row("a").name == "a v2"
    assert src.loads == 1


def test_poll_reset_reloads_the_source(app, gallery):
    src = Polled(recs("a"))
    gallery.add_source(src)
    wait(app, lambda: keys(gallery) == ["a"])
    src.records = recs("z")
    src.pending = Changes(reset=True)
    wait(app, lambda: keys(gallery) == ["z"])
    assert src.loads == 2


def test_poll_keeps_the_selection(app, gallery):
    src = Polled(recs("a", "b"))
    gallery.add_source(src)
    wait(app, lambda: keys(gallery) == ["a", "b"])
    gallery.select("a")
    src.pending = Changes(updated=[make_record("/lib/a.png", id="a", name="a v2")])
    wait(app, lambda: gallery.rows.row("a").name == "a v2")
    assert [it.id for it in gallery.selected_items()] == ["a"]
    assert gallery.current_item().id == "a"


# ---------------------------------------------------------------- search
def test_search_matches_every_word_across_fields(app, gallery):
    gallery.set_items([
        make_record("/lib/1.png", id="1", name="Mossy rock", category="rock",
                    category_paths=[["rock", "cliff"]], tags=["moss"], type_label="Surface"),
        make_record("/lib/2.png", id="2", name="Dry rock", category="rock", tags=["desert"]),
        make_record("/lib/3.png", id="3", name="Oak", category="tree", description="old oak, mossy bark"),
    ])

    def shown(text):
        gallery.set_query(text)
        return [it.id for it in gallery.visible_items()]

    assert shown("rock") == ["1", "2"]
    assert shown("ROCK cliff") == ["1"]          # name + category path, any case
    assert shown("desert") == ["2"]              # tags
    assert shown("surface") == ["1"]             # type label
    assert shown("mossy") == ["1", "3"]          # name and description
    assert shown("rock tree") == []
    assert shown("") == ["1", "2", "3"]
    assert gallery.query() == ""


def test_search_text_has_no_syntax(app):
    it = GalleryItem.from_dict(make_record("/a.png", name="tag:rock"))
    assert "tag:rock" in search_text(it)


# ---------------------------------------------------------------- exporters
def test_threaded_exporter_runs_in_a_worker_and_logs(app, gallery):
    gallery.set_items(recs("a", "b"))
    seen, threads, logs, finished = [], [], [], []

    def ingest(path, log):
        threads.append(threading.current_thread())
        log(f"ingest {path}")
        seen.append(path)

    ex = gallery.register_exporter(ingest, label="Ingest", arg="path")
    gallery.logMessage.connect(logs.append)
    gallery.exportFinished.connect(lambda e, ok, bad: finished.append((e, ok, bad)))
    cmd = gallery.export_command()
    assert cmd is gallery.exporter_command(ex)      # one Command per exporter
    cmd.trigger(gallery.rows.rows())
    wait(app, lambda: finished)
    assert seen == ["/lib/a.png", "/lib/b.png"]
    assert threading.main_thread() not in threads
    assert "ingest /lib/a.png" in logs
    assert any("Ingest: 2 ok, 0 failed." in line for line in logs)
    assert finished == [(ex, 2, 0)]


def test_unthreaded_exporter_runs_in_the_gui_thread(app, gallery):
    gallery.set_items(recs("a"))
    threads = []
    gallery.register_exporter(lambda item: threads.append(threading.current_thread()),
                              label="Scene", threaded=False)
    gallery.export_command().trigger(gallery.rows.rows())
    wait(app, lambda: threads)
    assert threads == [threading.main_thread()]


def test_failing_items_are_counted(app, gallery):
    gallery.set_items(recs("a", "b", "c"))
    finished = []
    gallery.exportFinished.connect(lambda e, ok, bad: finished.append((ok, bad)))

    def flaky(item):
        if item.id == "b":
            raise ValueError("bad asset")
        return item.id != "c" and None      # "c" returns False: failed

    gallery.register_exporter(flaky)
    gallery.export_command().trigger(gallery.rows.rows())
    wait(app, lambda: finished)
    assert finished == [(1, 2)]


def test_exporter_is_disabled_for_items_it_cannot_take(app, gallery):
    gallery.set_items([make_record("/lib/a.png", id="a", json="/lib/a.json"),
                       make_record("/lib/b.png", id="b")])
    gallery.register_exporter(lambda j: None, label="Ingest", arg="json")
    cmd = gallery.export_command()
    a, b = gallery.rows.row("a"), gallery.rows.row("b")
    assert cmd.state([a]).enabled
    off = cmd.state([a, b])
    assert not off.enabled and "json" in off.reason
    assert not cmd.state([]).enabled


def test_stop_cancels_between_items(app, gallery):
    gallery.set_items(recs(*"abcdef"))
    started, finished = [], []
    gallery.exportFinished.connect(lambda e, ok, bad: finished.append(ok))

    def slow(item):
        started.append(item.id)
        time.sleep(0.15)

    gallery.register_exporter(slow)
    cmd = gallery.export_command()
    cmd.trigger(gallery.rows.rows())
    wait(app, lambda: started)
    cmd.cancel()
    wait(app, lambda: not cmd.is_busy())
    assert len(started) < 6


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX shell")
def test_command_template_is_an_exporter(app, gallery):
    gallery.set_items(recs("rock one"))
    gallery.command_template = "echo exporting {name}"
    logs, finished = [], []
    gallery.logMessage.connect(logs.append)
    gallery.exportFinished.connect(lambda e, ok, bad: finished.append((ok, bad)))
    template = gallery.exporters()[-1]
    assert template is gallery.exporters()[-1]      # kept while the template is the same
    gallery.exporter_command(template).trigger(gallery.rows.rows())
    wait(app, lambda: finished)
    assert finished == [(1, 0)]
    assert any("exporting rock one" in line for line in logs)


def test_exporters_limited_to_sources(app, gallery):
    gallery.add_source(RecordsSource(recs("a"), name="megascans"))
    gallery.add_source(RecordsSource(recs("b"), name="other"))
    wait(app, lambda: sorted(keys(gallery)) == ["a", "b"])
    ex = gallery.register_exporter(lambda it: None, sources=["megascans"])
    assert gallery.exporters([gallery.rows.row("a")]) == [ex]
    assert gallery.exporters([gallery.rows.row("b")]) == []
    off = gallery.exporter_command(ex).state([gallery.rows.row("b")])
    assert not off.enabled and "megascans" in off.reason


# ---------------------------------------------------------------- actions and menus
def test_actions_menu_and_activate(app, gallery):
    gallery.set_items(recs("a", "b"))
    opened, refreshed = [], []
    open_cmd = gallery.add_action("Open", lambda items: opened.extend(i.id for i in items), default=True)
    refresh = gallery.add_action("Refresh", lambda items: refreshed.append(len(items)),
                                 needs_rows=False, shortcut="F5")
    ex = gallery.register_exporter(lambda it: None, label="Ingest")

    assert gallery.activate_command() is open_cmd
    assert gallery.shortcut_commands() == [refresh, gallery._copy_paths, gallery._copy_command]
    sections = gallery.menu()
    assert [type(s).__name__ for s in sections] == ["Section", "Section", "Section"]   # actions, copy, export

    open_cmd.trigger([gallery.rows.row("b")])
    assert opened == ["b"]

    gallery.remove_action(open_cmd)
    assert gallery.activate_command() is gallery.exporter_command(ex)   # falls back to the exporter
    gallery.unregister_exporter(ex)
    assert gallery.activate_command() is None


def test_a_grid_shows_the_gallery(app, gallery):
    """The rows work as any oui view's: a Grid over them, its menu the gallery's."""
    gallery.set_items(recs("a", "b", "c"))
    gallery.add_action("Open", lambda items: None, default=True)
    grid = oui.Grid(gallery.rows, title="name", menu=gallery.menu,
                    activate=gallery.activate_command())
    grid.resize(600, 400)
    grid.show()
    app.processEvents()
    gallery.set_query("b")
    assert [it.id for it in gallery.visible_items()] == ["b"]
    grid.close()


def test_first_load_streams_batches_and_reload_keeps_rows(app, tmp_path):
    import json as _json
    from ilp_gallery.gui import Gallery
    p = tmp_path / "big.json"
    p.write_text(_json.dumps({"items": [{"path": f"/m/{i}.png", "id": f"i{i}"} for i in range(500)]}))
    g = Gallery()
    g.STREAM_FIRST, g.STREAM_BATCH = 50, 100
    sizes = []
    g.rows.rowsChanged.connect(lambda *a: sizes.append(len(g.rows.rows())))
    g.load(str(p))
    end = time.monotonic() + 10
    while len(g.rows.rows()) < 500 or g.is_loading():
        app.processEvents()
        assert time.monotonic() < end
    assert any(0 < n < 500 for n in sizes)                 # some tiles before the rest
    assert len(g.library) == 500
    assert not g._streaming
    sizes.clear()
    g.reload()                                             # a reload swaps in the whole set
    end = time.monotonic() + 10
    while g.is_loading():
        app.processEvents()
        assert time.monotonic() < end
    app.processEvents()
    assert all(n == 500 for n in sizes) and len(g.rows.rows()) == 500
    g._poll_timer.stop()
    g.deleteLater()


def test_shared_galleries_load_a_source_once(app, tmp_path):
    import json as _json
    from ilp_gallery.core.source import DataSource
    from ilp_gallery.gui import Gallery

    class Counting(DataSource):
        calls = 0
        records = [{"path": "/c/a.fbx", "id": "a"}, {"path": "/c/b.fbx", "id": "b"}]

        def load(self):
            Counting.calls += 1
            return list(self.records)

    def wait(*galleries, n):
        end = time.monotonic() + 10
        while any(len(g.rows.rows()) != n or g.is_loading() for g in galleries):
            app.processEvents()
            assert time.monotonic() < end

    one = Gallery(shared="test_clips")
    one.add_source(Counting(name="clips"))
    two = Gallery(shared="test_clips")              # added while the first one loads
    two.add_source(Counting(name="clips"))
    wait(one, two, n=2)
    three = Gallery(shared="test_clips")            # added once it's loaded: shown at once
    three.add_source(Counting(name="clips"))
    assert len(three.rows.rows()) == 2
    assert Counting.calls == 1
    assert one.library is two.library is three.library

    Counting.records = Counting.records + [{"path": "/c/c.fbx", "id": "c"}]
    two.reload()                                    # a reload in one shows in all
    wait(one, two, three, n=3)
    assert Counting.calls == 2
    assert one.rows.row("c") is two.rows.row("c")
    assert three._shared.poller() is one
    one.deleteLater()
    app.processEvents()
    app.processEvents()
    assert three._shared.poller() in (two, one)
    own = Gallery()                                 # not shared: a library of its own
    assert own.library is not one.library
    for g in (one, two, three, own):
        try:
            g._poll_timer.stop()
        except RuntimeError:
            pass
