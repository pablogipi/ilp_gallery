"""Favourites, pinned groups and the category tree on oui. Offscreen; skipped without oui."""

from __future__ import annotations

import json
import os
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
oui = pytest.importorskip("oui")

from PySide6 import QtCore, QtWidgets  # noqa: E402

from ilp_gallery.core import RecordsSource, make_record  # noqa: E402
from ilp_gallery.core.categories import item_paths  # noqa: E402
from ilp_gallery.gui import Gallery, GalleryBrowser, GalleryWindow  # noqa: E402
from ilp_gallery.gui.details import category_places  # noqa: E402
from ilp_gallery.gui.favourites import Favourites  # noqa: E402
from ilp_gallery.gui.icons import STAR, STAR_FILLED  # noqa: E402
from ilp_gallery.gui.navigation import category_keys, collection_keys  # noqa: E402
from ilp_gallery.gui.stores import MemoryStore, SettingsStore, settings_key  # noqa: E402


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
                        category_paths=[PATHS[i % 3]], tags=[PATHS[i % 3][-1]],
                        collections=[["Packs", "Coast"]] if i % 2 == 0 else [])
            for i in range(6)]


@pytest.fixture
def browser(app):
    b = GalleryBrowser(favourites="tests")
    b.gallery.favourites.store = MemoryStore()
    b.gallery.add_source(RecordsSource(records(), name="ms"))
    b.resize(1000, 600)
    b.show()
    spin(app, lambda: len(b.gallery.rows.rows()) == 6)
    spin(app, lambda: b.tree.rows.rows() and len(b.tree.rows.rows()) > 3)
    yield b
    b.gallery._poll_timer.stop()
    b.close()
    b.deleteLater()
    spin(app)


def shown(gallery):
    return [it.id for it in gallery.visible_items()]


# ---------------------------------------------------------------- keys
def test_category_and_collection_keys_use_display_names():
    from ilp_gallery.core import GalleryItem

    it = GalleryItem.from_dict(records()[0])
    assert category_keys(it) == ["Surfaces", "Surfaces › Rock", "Surfaces › Rock › Cliff"]
    assert collection_keys(it) == ["Collections", "Collections › Packs", "Collections › Packs › Coast"]
    assert category_places(it) == ["Surfaces › Rock › Cliff"]
    assert item_paths(it) == [("surface", "rock", "cliff")]


def test_old_tree_imports_still_work():
    from ilp_gallery.ui.tree import COLLECTIONS, display_name, item_paths as old  # noqa: F401
    assert old is item_paths


# ---------------------------------------------------------------- stores
def test_settings_store_round_trips_through_oui(tmp_path):
    store = SettingsStore()
    store.write("favourites.Motion Clips", json.dumps(["ms:a1"]))
    assert json.loads(SettingsStore().read("favourites.Motion Clips")) == ["ms:a1"]
    assert settings_key("favourites.Motion Clips/v2") == "favourites.motion_clips_v2"


# ---------------------------------------------------------------- favourites
def test_favourites_are_kept_per_key_and_follow_each_other(app):
    from ilp_gallery.core import GalleryItem

    store = MemoryStore()
    a = Favourites("clips", store=store)
    b = Favourites("clips", store=store)
    other = Favourites("megascans", store=store)
    import dataclasses

    item = dataclasses.replace(GalleryItem.from_dict(make_record("/x/one.png", id="one")), source="pub")
    seen = []
    b.changed.connect(lambda items: seen.append([i.id for i in items]))
    assert a.set(item) == [item]
    assert a.set(item) == []                         # no change, no signal
    assert item in a and item in b and item not in other
    assert seen == [["one"]]
    assert json.loads(store.read("favourites.clips")) == ["pub:one"]
    assert Favourites("clips", store=store).is_favourite(item)      # read back
    a.toggle([item])
    assert item not in b


def test_favourites_by_name_survive_new_versions(app):
    from ilp_gallery.core import GalleryItem

    fav = Favourites("clips", field="name", store=MemoryStore())
    v1 = GalleryItem.from_dict(make_record("/pub/v001/run.fbx", id="run_v001", name="run", type="image"))
    v2 = GalleryItem.from_dict(make_record("/pub/v002/run.fbx", id="run_v002", name="run", type="image"))
    fav.set(v1)
    assert fav.is_favourite(v2)


def test_favourite_command_toggles_and_shows_state(app, browser):
    g = browser.gallery
    cmd = g.favourite_command()
    a0, a1 = g.rows.row("a0"), g.rows.row("a1")
    assert not cmd.state([a0]).checked and cmd.state([a0]).icon == STAR
    cmd.trigger([a0])
    assert g.is_favourite(a0)
    assert cmd.state([a0]).checked and cmd.state([a0]).icon == STAR_FILLED
    assert not cmd.state([a0, a1]).checked             # not all starred
    cmd.trigger([a0, a1])                              # stars both
    assert g.is_favourite(a1)
    cmd.trigger([a0, a1])                              # all starred: unstars both
    assert not g.is_favourite(a0) and not g.is_favourite(a1)
    assert cmd in g.shortcut_commands()


def test_star_badge_on_favourite_tiles(app, browser):
    g = browser.gallery
    item = g.rows.row("a2")
    assert browser.grid.badges(item) == []
    g.favourites.set(item)
    assert browser.grid.badges(item) == [STAR_FILLED]


def test_details_has_the_favourite_toggle(app, browser):
    assert isinstance(browser.favourite_button, oui.Button)
    assert browser.favourite_button.parent() is not None


# ---------------------------------------------------------------- tree
def test_tree_nodes_and_counts(app, browser):
    nodes = {n["key"]: n for n in browser.tree.rows.rows()}
    assert nodes[""]["count"] == 6 and nodes[""]["label"] == "All"
    assert nodes["Favourites"]["count"] == 0 and nodes["Favourites"]["icon"] == STAR
    assert nodes["Surfaces"]["count"] == 4
    assert nodes["Surfaces › Rock"]["parent"] == "Surfaces"
    assert nodes["Surfaces › Rock › Cliff"]["count"] == 2
    assert nodes["3D Assets › Nature › Tree"]["count"] == 2
    assert nodes["Collections › Packs › Coast"]["count"] == 3
    keys = [n["key"] for n in browser.tree.rows.rows() if n["parent"] is None]
    assert keys[:3] == ["", "Favourites", "Collections"]      # All, pinned, collections, then categories


def test_picking_a_node_is_an_oui_filter(app, browser):
    g = browser.gallery
    browser.tree.pick("Surfaces › Rock › Beach")
    spin(app)
    assert shown(g) == ["a1", "a4"]
    assert g.navigation() == "Surfaces › Rock › Beach"
    clause = browser.filter_state.filter(g.nav_column)
    assert clause is not None and clause.value.values == ("Surfaces › Rock › Beach",)
    browser.tree.pick(None)
    spin(app)
    assert len(shown(g)) == 6 and g.navigation() is None


def test_clear_all_puts_the_tree_back_on_all(app, browser):
    browser.tree.pick("Collections")
    spin(app)
    assert shown(browser.gallery) == ["a0", "a2", "a4"]
    browser.filter_state.clear()                        # the Filters popover's Clear all
    spin(app, lambda: browser.tree.current() == "")
    assert len(shown(browser.gallery)) == 6


def test_favourites_node_follows_starring(app, browser):
    g = browser.gallery
    browser.tree.pick("Favourites")
    spin(app)
    assert shown(g) == []
    g.favourites.set([g.rows.row("a3"), g.rows.row("a5")])
    spin(app, lambda: shown(g) == ["a3", "a5"])
    g.favourites.set(g.rows.row("a3"), False)
    spin(app, lambda: shown(g) == ["a5"])
    spin(app, lambda: {n["key"]: n["count"] for n in browser.tree.rows.rows()}["Favourites"] == 1)


def test_counts_follow_the_search(app, browser):
    browser.gallery.set_query("cliff")
    spin(app, lambda: {n["key"]: n["count"] for n in browser.tree.rows.rows()}[""] == 2)
    counts = {n["key"]: n["count"] for n in browser.tree.rows.rows()}
    assert counts["Surfaces › Rock › Cliff"] == 2 and counts["Surfaces › Rock › Beach"] == 0


def test_tree_keeps_its_node_through_reloads_and_drops_a_gone_one(app, browser):
    g = browser.gallery
    browser.tree.pick("Surfaces › Rock › Cliff")
    spin(app)
    g.set_items(records())                              # same items again
    spin(app, lambda: browser.tree.current() == "Surfaces › Rock › Cliff")
    g.set_items([r for r in records() if r["metadata"]["category_paths"][0][-1] != "cliff"])
    spin(app, lambda: browser.tree.current() == "" and g.navigation() is None)
    assert len(shown(g)) == 4


def test_pinned_group_from_ids_updates(app, browser):
    g = browser.gallery
    g.set_pinned("In drawer", {"a0"}, icon="UI_layers", order=0)
    spin(app, lambda: "In drawer" in {n["key"] for n in browser.tree.rows.rows()})
    assert [n["key"] for n in browser.tree.rows.rows() if n["parent"] is None][:3] == ["", "In drawer", "Favourites"]
    browser.tree.pick("In drawer")
    spin(app)
    assert shown(g) == ["a0"]
    g.set_pinned("In drawer", {"a0", "a1"}, icon="UI_layers", order=0)
    spin(app, lambda: shown(g) == ["a0", "a1"])
    g.remove_pinned("In drawer")
    spin(app, lambda: browser.tree.current() == "")
    assert len(shown(g)) == 6


def test_no_tree_keeps_the_category_filter(app):
    b = GalleryBrowser(tree=False, favourites=None)
    ids = [c.id for c in b.filter_state.columns().all()]
    assert "category" in ids and "category_tree" not in ids and b.tree is None
    assert b.gallery.favourite_command() is None
    b.deleteLater()


def test_window_with_tree(app):
    w = GalleryWindow()
    assert w.browser.tree is not None
    ids = [c.id for c in w.browser.filter_state.columns().all()]
    assert "category" not in ids and "category_tree" in ids
    w.gallery._poll_timer.stop()
    w.deleteLater()
    spin(app)


def test_node_keys_are_worked_out_once_per_item():
    from ilp_gallery.core import make_record
    from ilp_gallery.core.item import GalleryItem
    from ilp_gallery.gui.navigation import node_keys
    it = GalleryItem.from_dict(make_record("/x/a.png", category_paths=[["props", "chairs"]],
                                           collections=[["Packs", "Nordic"]]))
    first = node_keys(it)
    assert node_keys(it) is first
    assert "Collections › Packs › Nordic" in first and any(k.endswith("Chairs") or "hairs" in k for k in first)
    it.metadata["category_paths"] = [["props", "tables"]]   # a new list: worked out again
    assert node_keys(it) is not first and any("ables" in k for k in node_keys(it))
