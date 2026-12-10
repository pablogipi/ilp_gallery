"""The oui gallery in hosts (ilp_gallery.gui.dcc), the shared host examples, and the
standalone app. Offscreen; skipped without oui."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
oui = pytest.importorskip("oui")

from PySide6 import QtCore, QtWidgets  # noqa: E402

from ilp_gallery import hosts  # noqa: E402
from ilp_gallery.core import make_record  # noqa: E402
from ilp_gallery.gui import dcc  # noqa: E402
from ilp_gallery.gui import app as gui_app  # noqa: E402


@pytest.fixture(scope="session")
def app():
    return QtWidgets.QApplication.instance() or oui.standalone()


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("OUI_SETTINGS_PATH", str(tmp_path / "settings.conf"))
    for var in ("ILP_GALLERY_LIBRARY", "ILP_GALLERY_EXPORT_CMD", "ILP_GALLERY_PREVIEW_CMD"):
        monkeypatch.delenv(var, raising=False)
    yield
    for win in list(dcc._windows.values()):
        win.gallery._poll_timer.stop()
        win.close()
        win.deleteLater()
    dcc._windows.clear()


def spin(app, done=None, timeout=5.0):
    end = time.monotonic() + timeout
    while True:
        app.processEvents(QtCore.QEventLoop.ProcessEventsFlag.AllEvents, 20)
        if done is None or done():
            return
        if time.monotonic() > end:
            raise AssertionError("timed out")
        time.sleep(0.005)


@pytest.fixture
def library(tmp_path):
    path = tmp_path / "lib.json"
    path.write_text(json.dumps({"items": [make_record(f"/lib/{n}.png", id=n, name=n) for n in ("a", "b", "c")]}))
    return str(path)


# ---------------------------------------------------------------- shared host examples
def test_old_dcc_names_still_work():
    from ilp_gallery import dcc as old

    assert old.install_host_defaults is hosts.install_host_defaults
    assert old.default_sources is hosts.default_sources


def test_default_sources_from_the_environment(monkeypatch):
    monkeypatch.setenv("ILP_GALLERY_LIBRARY", os.pathsep.join(["/a.json", "", "/b"]))
    assert hosts.default_sources() == ["/a.json", "/b"]


@pytest.mark.parametrize("host,label", [("nuke", "Create Read nodes"), ("houdini", "Create File COPs"),
                                        ("maya", "Image plane on camera"), ("standalone", None)])
def test_host_defaults_per_host(app, monkeypatch, host, label):
    from ilp_gallery.gui import Gallery

    monkeypatch.setattr(hosts, "host", lambda: host)
    g = Gallery()
    hosts.install_host_defaults(g)
    labels = [e.label for e in g.exporters()]
    assert labels == ([label] if label else [])
    if label:
        assert not g.exporters()[0].threaded                 # scene edits run in the GUI thread
    g.set_items([make_record("/lib/plate.exr", id="p", type="image")])
    md = g.drag_mime([g.rows.row("p")])                       # media_paths: the item's best file
    assert [u.toLocalFile() for u in md.urls()] == ["/lib/plate.exr"]
    assert len(g._drag_handlers) == 1
    g._poll_timer.stop()


# ---------------------------------------------------------------- gui.dcc
def test_show_standalone_makes_one_window_per_name(app, library):
    win = dcc.show(library, title="Clips")
    spin(app, lambda: len(win.gallery.rows.rows()) == 3)
    assert isinstance(win, oui.Window) and win.isVisible()
    assert dcc.show(library, title="Clips") is win           # raised, not made again
    other = dcc.show(library, name="second")
    assert other is not win


def test_window_loads_env_sources_and_keeps_state(app, library, monkeypatch):
    monkeypatch.setenv("ILP_GALLERY_LIBRARY", library)
    win = dcc.window(state_key="tests_dcc")
    spin(app, lambda: len(win.gallery.rows.rows()) == 3)
    win.gallery.set_query("b")
    spin(app, lambda: '"search": "b"' in (win.browser._state_binding.store.read("tests_dcc") or ""))
    again = dcc.window(state_key="tests_dcc")
    spin(app, lambda: again.gallery.query() == "b")
    for w in (win, again):
        w.gallery._poll_timer.stop()
        w.deleteLater()


def test_docking_needs_a_host(app):
    with pytest.raises(RuntimeError, match="Houdini, Maya or Nuke"):
        dcc.show(docked=True)
    with pytest.raises(ValueError):
        dcc.show("/x.json", docked=True)                     # docked galleries come from a function


def test_dock_goes_through_oui_dcc(app, monkeypatch):
    calls = []

    class FakeHost:
        @staticmethod
        def dock(make, **kw):
            calls.append((make, kw))
            return make()

    monkeypatch.setattr(dcc, "host_module", lambda name=None: FakeHost)
    win = dcc.show(docked=True, title="Gallery")
    assert calls and calls[0][0] is dcc.gallery_panel
    assert calls[0][1] == {"name": "ilp_gallery", "title": "Gallery"}
    assert isinstance(win, oui.Window)
    dcc.dock(dcc.gallery_panel, name="x", title="X", where="Properties.1")
    assert calls[-1][1]["where"] == "Properties.1"
    win.gallery._poll_timer.stop()
    win.deleteLater()


def test_gallery_panel_is_importable_for_hosts():
    """Houdini and Nuke make a docked panel again from its import path."""
    from oui.dcc import _dock

    assert _dock.resolve(_dock.path(dcc.gallery_panel)) is dcc.gallery_panel


# ---------------------------------------------------------------- app
def test_settings_fall_back_to_the_environment(monkeypatch):
    monkeypatch.setenv("ILP_GALLERY_EXPORT_CMD", "ingest {path}")
    assert gui_app.setting("export_command") == "ingest {path}"
    gui_app.set_setting("export_command", "  stockpile {asset_dir} ")
    assert gui_app.setting("export_command") == "stockpile {asset_dir}"


def test_app_opens_libraries_and_has_its_menu(app, library):
    w = gui_app.GalleryApp([library], query="b")
    spin(app, lambda: len(w.gallery.rows.rows()) == 3)
    assert "Gallery" in [a.text() for a in w.menuBar().actions()]
    assert w.browser.drawer is not None
    assert w.gallery.query() == "b"
    w.gallery._poll_timer.stop()
    w.deleteLater()


def test_app_uses_saved_settings_and_default_libraries(app, library):
    gui_app.set_setting("export_command", "echo {name}")
    gui_app.set_setting("view_command", "rv {previews}")
    gui_app.set_setting("sources", library)
    w = gui_app.GalleryApp()
    spin(app, lambda: len(w.gallery.rows.rows()) == 3)
    assert w.gallery.command_template == "echo {name}"
    assert w.gallery.viewer.template == "rv {previews}"
    menus = [a.text().replace("&", "") for a in w.menuBar().actions()]
    assert "File" not in menus                       # Quit is the Gallery menu's last item
    gallery_menu = next(a.menu() for a in w.menuBar().actions() if a.text().replace("&", "") == "Gallery")
    gallery_menu.aboutToShow.emit()
    texts = [a.text().replace("&", "") for a in gallery_menu.actions()]
    assert any(t.startswith("Quit") for t in texts), texts
    w.gallery._poll_timer.stop()
    w.deleteLater()


def test_settings_dialog_saves(app):
    d = gui_app.SettingsDialog()
    d.export.setText("publish {json}")
    d.sources.setText("/lib/a.json")
    d.save()
    assert gui_app.setting("export_command") == "publish {json}"
    assert gui_app.sources_setting() == ["/lib/a.json"]
    d.deleteLater()


def test_cli_opens_the_oui_app_unless_classic(monkeypatch):
    from ilp_gallery import app as cli

    ran = []
    monkeypatch.setattr(gui_app, "run", lambda sources, **kw: ran.append(("oui", list(sources), kw)) or 0)
    monkeypatch.setattr(cli, "_cmd_gui_classic", lambda args: ran.append(("classic", args.sources)) or 0)
    assert cli.main(["/lib/a.json", "-q", "rock"]) == 0
    assert cli.main(["--classic", "/lib/a.json"]) == 0
    assert ran[0] == ("oui", ["/lib/a.json"], {"recursive": False, "query": "rock"})
    assert ran[1] == ("classic", ["/lib/a.json"])


def test_ctrl_q_quits_standalone_only(app):
    from ilp_gallery.gui import GalleryWindow
    w = GalleryWindow(title="Quit")
    assert w.quit_command is not None and w.quit_command.shortcut == "Ctrl+Q"
    titles = [a.text().replace("&", "") for a in w.menuBar().actions()]
    assert titles[0] == "File"
    w.show()
    w.quit_command.trigger([])
    assert not w.isVisible()
    w.gallery._poll_timer.stop()
    w.deleteLater()
    for embedded, quit in ((True, None), (False, False)):
        other = GalleryWindow(title="No quit", embedded=embedded, quit=quit)
        assert other.quit_command is None
        other.gallery._poll_timer.stop()
        other.deleteLater()


def test_docs_page_goes_to_help(app):
    """F1 / Help > Documentation opens the page the tool names in its package's docs."""
    from ilp_gallery.gui import GalleryWindow
    w = GalleryWindow(title="Docs", package="my_tool", docs_page="user-guide/my-tool", docs_anchor="keys")
    assert (w.help_menu.docs_page, w.help_menu.docs_anchor) == ("user-guide/my-tool", "keys")
    w.gallery._poll_timer.stop()
    w.deleteLater()


def test_own_docs_resolve():
    """ilp_gallery's docs: a front page with a section, the guide, and no dead links."""
    import re
    from pathlib import Path
    docs = Path(__file__).resolve().parent.parent / "docs"
    readme = (docs / "README.md").read_text()
    assert readme.startswith("---\nsection: Pipeline\n---")
    for page in docs.rglob("*.md"):
        for href in re.findall(r"\]\(([^)\s#]+)(?:#[^)]*)?\)", page.read_text()):
            if not re.match(r"^[a-z][a-z0-9+.-]*:", href):
                assert (page.parent / href).is_file(), f"{page.relative_to(docs)}: {href}"


def test_docs_hold_the_resolve(app, monkeypatch, tmp_path):
    """F1 opens the tool's page in a docs window with every resolved package that has docs,
    so its links to ilp_gallery's pages open."""
    pytest.importorskip("ilp_docs")
    import ilp_docs
    from ilp_gallery.gui import GalleryWindow
    tool = tmp_path / "my_tool"
    (tool / "docs").mkdir(parents=True)
    (tool / "docs" / "README.md").write_text("# My tool\n\nIt does things.\n")
    monkeypatch.setenv("REZ_MY_TOOL_ROOT", str(tool))
    monkeypatch.setenv("REZ_ILP_GALLERY_ROOT", str(Path(__file__).resolve().parent.parent))
    shown = {}
    monkeypatch.setattr(ilp_docs, "show", lambda package, **kw: shown.update(package=package, **kw))
    w = GalleryWindow(title="Docs", package="my_tool", docs_page="", docs_anchor="")
    w.help_menu.docs.trigger()
    assert shown["package"][0] == "my_tool" and "ilp_gallery" in shown["package"]
    w.gallery._poll_timer.stop()
    w.deleteLater()
