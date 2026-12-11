"""The oui gallery browser and window: grid, toolbar search and filters, details, log,
footer count and Export button. Offscreen; skipped where oui isn't available."""

from __future__ import annotations

import os
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
oui = pytest.importorskip("oui")

from oui.filters import MultiFilter, OptionFilter  # noqa: E402
from PySide6 import QtCore, QtGui, QtWidgets  # noqa: E402

from ilp_gallery.core import RecordsSource, make_record  # noqa: E402
from ilp_gallery.gui import (  # noqa: E402
    DetailsPane, GalleryBrowser, GalleryWindow, detail_rows, gallery_filters, item_media, poster_path,
)
from ilp_gallery.gui.filters import CATEGORY, TAGS, TYPE  # noqa: E402
from ilp_gallery.core.item import GalleryItem  # noqa: E402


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


@pytest.fixture(scope="session")
def poster(tmp_path_factory):
    path = str(tmp_path_factory.mktemp("posters") / "p.png")
    img = QtGui.QImage(64, 36, QtGui.QImage.Format.Format_RGB32)
    img.fill(QtGui.QColor("teal"))
    img.save(path)
    return path


@pytest.fixture
def records(poster):
    return [
        make_record(poster, id="a", name="run_a", category="locomotion", tags=["run", "mocap"],
                    type_label="Clip", display=[["Action", "run"], ["Actor", "genman"]],
                    description="A run."),
        make_record(poster, id="b", name="walk_b", category="locomotion", tags=["walk"], type_label="Clip"),
        make_record(poster, id="c", name="punch_c", category="combat", tags=["punch", "mocap"],
                    type_label="Clip", studio="north"),
    ]


@pytest.fixture
def window(app, records):
    w = GalleryWindow(title="Test")
    w.gallery.set_items(records)
    w.resize(1000, 700)
    w.show()
    spin(app)
    yield w
    w.gallery._poll_timer.stop()
    w.close()
    w.deleteLater()
    spin(app)


# ---------------------------------------------------------------- pure helpers
def test_detail_rows_prefer_display_then_plain_metadata(records):
    a = GalleryItem.from_dict(records[0])
    c = GalleryItem.from_dict(records[2])
    assert detail_rows(a) == [("Action", "run"), ("Actor", "genman")]
    rows = dict(detail_rows(c))
    assert rows["Studio"] == "north"
    assert "Category" not in rows and "Type label" not in rows       # plumbing stays hidden


def test_poster_is_thumbnail_else_the_image(poster):
    img = GalleryItem.from_dict(make_record(poster, id="i"))
    mov = GalleryItem.from_dict(make_record("/m/clip.mov", id="m"))
    thumbed = GalleryItem.from_dict(make_record("/m/clip.mov", id="t", thumbnail=poster))
    assert poster_path(img) == poster
    assert poster_path(mov) is None and item_media(mov) is None
    assert poster_path(thumbed) == poster
    assert isinstance(item_media(img), oui.Media)


# ---------------------------------------------------------------- window
def test_window_is_made_of_oui_parts(window):
    b = window.browser
    assert isinstance(window, oui.Window)
    assert isinstance(b.grid, oui.Grid)
    assert isinstance(b.toolbar, oui.ViewToolbar)
    assert isinstance(b.split, oui.Split)
    assert isinstance(b.log, oui.Log)
    assert window.count.text() == "3 items"


def test_toolbar_search_and_count(app, window):
    window.gallery.set_query("mocap")
    spin(app)
    assert [it.id for it in window.gallery.visible_items()] == ["a", "c"]
    assert window.count.text() == "2 of 3 items"


def test_filters_category_and_tags(app, window):
    state = window.browser.filter_state
    window.browser.tree.pick("Locomotion")          # with the tree, it is the category filter
    spin(app)
    assert [it.id for it in window.gallery.visible_items()] == ["a", "b"]
    state.setFilter(TAGS, MultiFilter(operator="none", values=("mocap",)))
    spin(app)
    assert [it.id for it in window.gallery.visible_items()] == ["b"]
    assert window.count.text() == "1 of 3 items"


def test_filters_can_be_left_out_or_extended(app, records):
    from oui.filters import ColumnBuilder

    plain = GalleryBrowser(filters=None, tree=False)
    assert plain.filter_state is None
    treed = GalleryBrowser(filters=None)             # the tree still filters, no Filters button
    assert [c.id for c in treed.filter_state.columns().all()] == ["category_tree"]
    assert not [b for b in treed.toolbar.findChildren(QtWidgets.QAbstractButton) if "Filter" in (b.text() or "")]
    with_category = GalleryBrowser(tree=False)
    with_category.gallery.set_items(records)
    with_category.filter_state.setFilter(CATEGORY, OptionFilter(operator="any", values=("combat",)))
    spin(app)
    assert [it.id for it in with_category.gallery.visible_items()] == ["c"]
    studio = ColumnBuilder(GalleryItem).option(
        "studio", accessor=lambda it: it.metadata.get("studio"), label="Studio").build()
    extra = GalleryBrowser(filters=gallery_filters(extra=[studio]), tree=False)
    extra.gallery.set_items(records)
    extra.filter_state.setFilter(studio, OptionFilter(operator="any", values=("north",)))
    spin(app)
    assert [it.id for it in extra.gallery.visible_items()] == ["c"]
    assert [c.id for c in gallery_filters().all()] == [TYPE.id, "category", "source", "tags"]


def test_details_follow_the_current_item(app, window):
    details = window.browser.details
    assert details.item() is None
    window.gallery.select("a")
    spin(app, lambda: details.item() is not None)
    assert details.item().id == "a"
    assert details.name.text() == "run_a"
    assert details.kind.text() == "Clip"
    assert details.description.text() == "A run."
    labels = [w.text() for w in details._fields.findChildren(oui.Label)]
    assert labels[:4] == ["Action", "run", "Actor", "genman"]
    badges = [w.text() for w in details._tags.findChildren(oui.Badge)]
    assert badges == ["run", "mocap"]
    window.gallery.select("b")
    spin(app, lambda: details.item().id == "b")
    assert not details.description.isVisibleTo(details)


def test_export_button_follows_the_default_exporter(app, window):
    assert window.export_button is None
    window.gallery.register_exporter(lambda it: None, label="Ingest")
    assert window.export_button is not None and window.export_button.text() == "Ingest"
    other = window.gallery.register_exporter(lambda it: None, label="Publish", default=True)
    assert window.export_button.text() == "Publish"
    window.gallery.unregister_exporter(other)
    assert window.export_button.text() == "Ingest"


def test_double_click_runs_the_default_action_added_later(app, window):
    opened = []
    activate = window.gallery.activate()
    assert not activate.state([window.gallery.rows.row("a")]).enabled   # nothing to run yet
    window.gallery.add_action("Open", lambda items: opened.extend(i.id for i in items), default=True)
    assert activate.state([window.gallery.rows.row("a")]).title == "Open"
    activate.trigger([window.gallery.rows.row("a")])
    assert opened == ["a"]


def test_log_shows_gallery_messages(app, window):
    window.gallery.logMessage.emit("hello from a source")
    spin(app)
    assert "hello from a source" in window.browser.log.text()


def test_reload_command_loads_sources_again(app):
    w = GalleryWindow()
    held = [make_record("/x/a.png", id="a")]
    w.gallery.add_source(RecordsSource(lambda: list(held), name="pub"))
    spin(app, lambda: len(w.gallery.rows.rows()) == 1)
    held.append(make_record("/x/b.png", id="b"))
    w.browser.reload_command.trigger([])
    spin(app, lambda: len(w.gallery.rows.rows()) == 2)
    assert w.count.text() == "2 items"
    w.gallery._poll_timer.stop()
    w.deleteLater()


def test_details_pane_alone(app, records):
    pane = DetailsPane(rows=lambda it: [("Name", it.name)])
    pane.setItem(GalleryItem.from_dict(records[1]))
    assert [w.text() for w in pane._fields.findChildren(oui.Label)] == ["Name", "walk_b"]
    pane.setItem(None)
    assert pane._empty.isVisibleTo(pane)


def test_panes_can_start_folded(app):
    from ilp_gallery.gui import GalleryBrowser
    b = GalleryBrowser(drawer={"key": "name", "title": "Clips"}, folded=("tree", "details"),
                       items_title="Motion Clips", remember="test.folded")
    b.resize(1000, 600)
    b.show()
    app.processEvents()
    f = b.folding
    assert f.folded() == ["tree", "details"]
    assert not b.tree_pane.isVisible() and not b.details_pane.isVisible()
    assert b.left_strip.isVisible() and b.right_strip.isVisible()     # their tabs on the edges
    assert b.items_pane.tab.title() == "Motion Clips"
    assert b.drawer_pane.tab.title() == "Clips: 0"
    b.drawer_pane.tab.clicked.emit()                 # the arrow: the drawer folds too
    assert f.isFolded("drawer") and not b.side.isVisible()   # nothing left open on that side
    f._tabs["details"].clicked.emit()                # its folded tab opens it again
    assert b.details_pane.isVisible() and b.side.isVisible()
    state = b.uiState()
    assert sorted(state["folded"]) == ["drawer", "tree"]
    other = GalleryBrowser(drawer={"key": "name"}, remember="test.folded2")
    other.setUiState(state)
    assert sorted(other.folding.folded()) == ["drawer", "tree"]
    other.setUiState({"folded": []})
    assert other.folding.folded() == []
    with pytest.raises(ValueError):
        GalleryBrowser(folded=("log",))
    for w in (b, other):
        w.gallery._poll_timer.stop()
        w.close()
        w.deleteLater()
    app.processEvents()

def test_a_second_toolbar_row(app):
    from ilp_gallery.gui import GalleryBrowser
    b = GalleryBrowser()
    state = {"on": False}
    toggle = oui.Command("In-Place", needs_rows=False, checked=lambda rows: state["on"],
                         run=lambda rows: state.update(on=not state["on"]))
    label = b.addToolbarWidget(oui.Label("Current Clip"), row=1)
    b.addToolbarCommand(toggle, row=1)
    assert b._row1 is not None and b._row1.indexOf(label) == 0
    button = b._row1.itemAt(1).widget()
    assert isinstance(button, oui.Button) and button.isCheckable()
    button.click()
    for _ in range(5):
        app.processEvents()
    assert state["on"] and button.isChecked()
    lay = b.layout()
    assert lay.indexOf(b._middle) == lay.indexOf(b._row1) + 1   # under the top bar, over the panes
    b.gallery._poll_timer.stop()
    b.deleteLater()


def test_unique_titles_tell_lookalikes_apart(app):
    from ilp_gallery.core import make_record
    from ilp_gallery.gui import GalleryBrowser, detail_rows
    b = GalleryBrowser(title=lambda it: it.metadata.get("action", it.name),
                       list_extras=lambda it, shared: [it.metadata["actor"]] if shared else [],
                       unique_titles=True, drawer={"key": "name"})
    g = b.gallery
    g.set_items([make_record(f"/c/{n}.fbx", id=n, action=a, actor=who, display={"Actor": who})
                  for n, a, who in (("r1", "run", "bob"), ("r2", "run", "amy"), ("w1", "walk", "bob"))])
    app.processEvents()
    assert b.title_of(g.library.get("r1")) == "run · bob"
    assert b.title_of(g.library.get("w1")) == "walk"
    assert b._subtitle(g.library.get("r1")) == g.library.get("r1").type_label   # the extras are in the title
    b.drawer.addItems([g.library.get("r2")])
    assert b.drawer._label(g.library.get("r2")) == "run · amy"
    assert detail_rows(g.library.get("r1"))[0] == ("Actor", "bob")     # display given as a dict
    g._poll_timer.stop()
    b.deleteLater()


def test_a_search_set_from_code_shows_the_clear_button(app):
    from ilp_gallery.gui import GalleryBrowser
    b = GalleryBrowser()
    b.setUiState({"search": "run"})               # as a restored state does
    b.show()
    for _ in range(10):
        app.processEvents()
    field = b.toolbar.findChild(oui.SearchField)
    assert field.text() == "run" and field._clear.isVisible()
    b.gallery.set_query("")
    for _ in range(10):
        app.processEvents()
    assert not field._clear.isVisible()
    b.gallery._poll_timer.stop()
    b.close()
    b.deleteLater()


def test_pane_holder_builds_its_panel_just_after(app):
    from ilp_gallery.gui.dcc import PaneHolder
    made = []
    holder = PaneHolder(lambda: made.append(1) or QtWidgets.QLabel("panel"))
    assert holder.content is None and not made          # nothing built yet
    got = []
    holder.ready.connect(got.append)
    for _ in range(5):
        app.processEvents()
    assert isinstance(holder.content, QtWidgets.QLabel) and got == [holder.content]
    assert holder.build() is holder.content and made == [1]   # once
    holder.deleteLater()


def test_view_from_the_menu_double_click_and_the_details_preview(app, tmp_path, monkeypatch):
    from PySide6 import QtTest
    from ilp_gallery.core import make_record
    from ilp_gallery.gui import GalleryBrowser
    import ilp_gallery.gui.app as gapp
    monkeypatch.setenv("ILP_GALLERY_VIEW_COMMAND", "myplayer {previews}")   # the old window's name
    monkeypatch.delenv("ILP_GALLERY_PREVIEW_CMD", raising=False)
    monkeypatch.setattr(gapp.oui.Settings, "get", lambda self, key, default="": default)
    assert gapp.setting("view_command") == "myplayer {previews}"
    monkeypatch.delenv("ILP_GALLERY_VIEW_COMMAND")
    assert gapp.setting("view_command")                     # always something: RV, through rez if needed

    b = GalleryBrowser()
    g = b.gallery
    g.register_exporter(lambda path: None, label="Apply", default=True)
    g.set_view_command("myplayer {previews}", field="movie")
    p = str(tmp_path / "a.png")
    QtGui.QImage(8, 8, QtGui.QImage.Format.Format_RGB32).save(p)
    g.set_items([make_record(p, id="a", thumbnail=p, movie="/m/a.mov")])
    app.processEvents()
    item = g.library.get("a")
    assert g.activate_command() is g.view_command()         # double-click views, not Apply
    titles = [c.state([item]).title for c in _commands(g.menu([item]))]
    assert "View" in titles and "Apply" in titles
    viewed = []
    monkeypatch.setattr(g, "view", lambda items=None: viewed.append([i.id for i in items]) or 1)
    b.details.setItem(item)
    b.resize(900, 600)
    b.show()
    app.processEvents()
    QtTest.QTest.mouseDClick(b.details.preview, QtCore.Qt.MouseButton.LeftButton)
    assert viewed == [["a"]]
    g._poll_timer.stop()
    b.close()
    b.deleteLater()


def _commands(menu):
    out = []
    for entry in menu:
        out += _commands(entry.commands) if isinstance(entry, oui.Section) else [entry]
    return out


def test_double_click_with_a_drawer_toggles_it_not_exports(app, tmp_path):
    """A gallery with a drawer and no viewer: a double-click puts the items in the drawer or
    takes them out, as Enter and Space do; it never runs the exporter (Ingest by mistake)."""
    from ilp_gallery.core import make_record
    from ilp_gallery.gui import GalleryBrowser
    b = GalleryBrowser(drawer={"key": "id", "title": "Ingest List"})
    g = b.gallery
    ran = []
    g.register_exporter(lambda item: ran.append(item.id), label="Ingest", default=True, threaded=False)
    p = str(tmp_path / "a.png")
    QtGui.QImage(8, 8, QtGui.QImage.Format.Format_RGB32).save(p)
    g.set_items([make_record(p, id=i, name=i.upper(), thumbnail=p) for i in ("a", "b")])
    app.processEvents()
    a, bb = g.library.get("a"), g.library.get("b")
    assert g.activate_command() is b.drawer_toggle
    assert g.activate().state([a]).title == "Add to the ingest list"
    g.activate().trigger([a])
    assert b.drawer.keys() == ["a"] and not ran
    assert g.activate().state([a]).title == "Take out of the ingest list"
    g.activate().trigger([a, bb])                           # not all in: in they go
    assert b.drawer.keys() == ["a", "b"]
    g.activate().trigger([a, bb])                           # all in: out
    assert b.drawer.keys() == [] and not ran
    g._poll_timer.stop()
