"""Saving and restoring the oui browser's UI state, and the shared host stores.
Offscreen; skipped without oui."""

from __future__ import annotations

import json
import os
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
oui = pytest.importorskip("oui")

from PySide6 import QtCore, QtWidgets  # noqa: E402

from ilp_gallery.core import RecordsSource, make_record  # noqa: E402
from ilp_gallery.gui import GalleryBrowser, bind_state  # noqa: E402
from ilp_gallery.gui.stores import MemoryStore, SettingsStore, scene_store  # noqa: E402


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


PATHS = [["surface", "rock", "cliff"], ["surface", "rock", "beach"], ["3d", "nature", "tree"]]


def records():
    return [make_record(f"/lib/a{i}.png", id=f"a{i}", name=f"{PATHS[i % 3][-1]}_{i}",
                        category_paths=[PATHS[i % 3]], tags=[PATHS[i % 3][-1], "moss" if i % 2 else "dry"])
            for i in range(6)]


def make(app, *, load=True, **kw):
    b = GalleryBrowser(drawer=True, favourites=None, **kw)
    if load:
        b.gallery.add_source(RecordsSource(records(), name="ms"))
        spin(app, lambda: len(b.gallery.rows.rows()) == 6)
    b.resize(1100, 650)
    b.show()
    spin(app)
    return b


def close(app, *browsers):
    for b in browsers:
        b.gallery._poll_timer.stop()
        b.close()
        b.deleteLater()
    spin(app)


def visible(b):
    return sorted(it.id for it in b.gallery.visible_items())


# ---------------------------------------------------------------- uiState
def test_ui_state_round_trips_into_another_browser(app):
    a = make(app)
    a.tree.pick("Surfaces › Rock")
    a.gallery.set_query("moss")
    a.grid.setTileWidth(260)
    a.log_pane.setCollapsed(False)
    a.tree.expand(["Surfaces", "Surfaces › Rock"])
    a.drawer.setEntries(["cliff_0", ("beach_1", "", False)])
    spin(app)
    state = json.loads(json.dumps(a.uiState(include_drawer=True)))      # through JSON, as stored
    assert state["search"] == "moss" and state["tile_width"] == 260 and state["log"] is True
    assert "Surfaces › Rock" in state["expanded"]
    assert state["drawer"] == [["cliff_0", "", True], ["beach_1", "", False]]

    b = make(app)
    b.setUiState(state)
    spin(app, lambda: b.tree.current() == "Surfaces › Rock")      # once the tree has built its nodes
    assert b.gallery.navigation() == "Surfaces › Rock"
    assert b.gallery.query() == "moss"
    assert visible(b) == visible(a) == ["a1", "a3"]          # Rock and "moss"
    assert b.grid.tileWidth() == 260 and b.wheel.value() == 260
    assert not b.log_pane.isCollapsed()
    assert set(b.tree.expanded()) >= {"Surfaces", "Surfaces › Rock"}
    b.gallery.set_items(records())                   # a rebuild keeps them open
    spin(app, lambda: set(b.tree.expanded()) >= {"Surfaces", "Surfaces › Rock"})
    assert b.drawer.keys() == ["cliff_0", "beach_1"]
    close(app, a, b)


def test_restoring_is_quiet_and_user_changes_are_reported(app):
    b = make(app)
    changes = []
    b.uiStateChanged.connect(lambda: changes.append(1))
    b.setUiState({"search": "rock", "tile_width": 300})
    end = time.monotonic() + 0.4                      # longer than the change signal's delay
    while time.monotonic() < end:
        spin(app)
    assert changes == []
    b.gallery.set_query("tree")
    spin(app, lambda: changes)
    assert len(changes) == 1
    close(app, b)


def test_bad_state_is_refused(app):
    b = make(app)
    with pytest.raises(ValueError):
        b.setUiState("[1, 2]")
    b.setUiState("")                                  # nothing stored: nothing changes
    b.setUiState({"tile_width": "big", "search": 3})  # wrong types are skipped
    close(app, b)


def test_a_node_restored_before_loading_is_picked_once_loaded(app):
    b = make(app, load=False)
    b.setUiState({"filters": {"version": 1, "filters": [
        {"column": "category_tree", "type": "multi_option", "operator": "any", "values": ["Surfaces › Rock › Beach"]}]}})
    end = time.monotonic() + 0.3                                     # past the tree's rebuild timer
    spin(app, lambda: time.monotonic() > end)
    assert b.gallery.navigation() == "Surfaces › Rock › Beach"      # held while nothing is loaded
    b.gallery.add_source(RecordsSource(records(), name="ms"))
    spin(app, lambda: b.tree.current() == "Surfaces › Rock › Beach")
    assert visible(b) == ["a1", "a4"]
    close(app, b)


# ---------------------------------------------------------------- bind_state
def test_bind_state_restores_saves_and_follows_scenes(app):
    store = MemoryStore()
    store.write("clips", json.dumps({"search": "beach", "tile_width": 220, "drawer": [["tree_2", "", True]]}))
    b = make(app)
    binding = bind_state(b, "clips", store)
    spin(app)
    assert b.gallery.query() == "beach" and b.grid.tileWidth() == 220 and b.drawer.keys() == ["tree_2"]
    assert binding.defaults["search"] == ""                         # what it had before restoring

    b.gallery.set_query("cliff")                                     # a user change is saved
    spin(app, lambda: json.loads(store.read("clips") or "{}").get("search") == "cliff")
    b.drawer.addItems([b.gallery.rows.row("a0")])                    # so is a drawer edit
    assert json.loads(store.read("clips"))["drawer"][-1][0] == "cliff_0"

    store.emit("clear")                                              # File > New
    spin(app)
    assert b.gallery.query() == "" and b.drawer.keys() == [] and b.grid.tileWidth() == binding.defaults["tile_width"]

    store.write("clips", json.dumps({"search": "tree"}))             # another scene opened
    store.emit("load")
    spin(app)
    assert b.gallery.query() == "tree"
    close(app, b)


def test_broken_stored_state_gives_the_defaults(app):
    store = MemoryStore()
    store.write("clips", "{not json")
    b = make(app)
    b.gallery.set_query("before")
    spin(app)
    bind_state(b, "clips", store)                    # the broken text is ignored
    spin(app)
    assert b.gallery.query() == "before"
    close(app, b)


def test_a_node_store_follows_the_node_shown(app):
    """Like HoudiniParmStore with a callable: each node has its own state, and
    restore() is called when the panel shows another node."""
    nodes = {"/obj/clips1": json.dumps({"search": "cliff"}), "/obj/clips2": json.dumps({"search": "tree"})}
    shown = ["/obj/clips1"]

    class NodeStore:
        def read(self, key):
            return nodes.get(shown[0], "")

        def write(self, key, text):
            nodes[shown[0]] = text

    b = make(app)
    binding = bind_state(b, "gallery_ui_state", NodeStore(), include_drawer=False)
    spin(app)
    assert b.gallery.query() == "cliff"
    shown[0] = "/obj/clips2"
    binding.restore()
    spin(app)
    assert b.gallery.query() == "tree"
    b.gallery.set_query("beach")
    spin(app, lambda: json.loads(nodes["/obj/clips2"]).get("search") == "beach")
    assert json.loads(nodes["/obj/clips1"])["search"] == "cliff"
    assert "drawer" not in json.loads(nodes["/obj/clips2"])
    close(app, b)


# ---------------------------------------------------------------- stores
def test_scene_store_standalone_is_oui_settings():
    assert isinstance(scene_store(), SettingsStore)


def test_host_stores_are_shared_with_the_old_ui():
    from ilp_gallery import stores
    from ilp_gallery.ui import persist

    assert persist.HoudiniParmStore is stores.HoudiniParmStore
    assert persist.MemoryStore is stores.MemoryStore
    assert stores.host_store() is None
