"""What the Megascans gallery needs from the oui gallery: the details pane's image
groups (Renders / Maps) and texture rows, list row extras for same-named assets, and
galleries without file paths. Offscreen; skipped where oui isn't available."""

from __future__ import annotations

import os
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
oui = pytest.importorskip("oui")

from PySide6 import QtCore, QtGui, QtWidgets  # noqa: E402

from ilp_gallery.core import make_record  # noqa: E402
from ilp_gallery.core.item import GalleryItem  # noqa: E402
from ilp_gallery.gui import DetailsPane, GalleryBrowser, detail_rows, item_images  # noqa: E402
from ilp_gallery.sources.megascans import list_extras  # noqa: E402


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
def images(tmp_path_factory):
    d = tmp_path_factory.mktemp("ms")
    out = {}
    for name, colour in (("render", "teal"), ("clay", "grey"), ("tiled", "olive"),
                         ("albedo", "brown"), ("normal", "blue")):
        path = str(d / f"{name}.png")
        img = QtGui.QImage(32, 32, QtGui.QImage.Format.Format_RGB32)
        img.fill(QtGui.QColor(colour))
        img.save(path)
        out[name] = path
    return out


def asset(images, id="rock01", name="Rock", physical_size="2x2 m"):
    return make_record(
        images["render"], id=id, name=name, type_label="3D Asset",
        thumbnail=images["render"], source="megascans", physical_size=physical_size,
        maps=["albedo", "normal", "ao"], resolutions=["2048x2048", "4096x4096"],
        image_label="Render", image_group="Renders",
        images=[{"path": images["clay"], "label": "Clay", "group": "Renders"},
                {"path": images["tiled"], "label": "Tiled", "group": "Renders"},
                {"path": images["albedo"], "label": "Albedo", "group": "Maps"},
                {"path": images["normal"], "label": "Normal", "group": "Maps"}])


def test_item_images_own_poster_first(images):
    it = GalleryItem.from_dict(asset(images))
    got = item_images(it)
    assert got[0] == (None, "Render", "Renders")
    assert [g for _p, _l, g in got] == ["Renders"] * 3 + ["Maps"] * 2
    plain = GalleryItem.from_dict(make_record(images["render"], id="x", images=[images["clay"]]))
    assert item_images(plain) == [(None, "", ""), (images["clay"], "", "")]
    assert item_images(None) == []


def test_detail_rows_add_maps_and_resolutions(images):
    rows = detail_rows(GalleryItem.from_dict(asset(images)))
    assert ("Maps", "Albedo, Normal, AO") in rows
    assert ("Resolutions", "2K · 4K") in rows
    assert not any(k in ("Images", "Image group") for k, _v in rows)


def test_details_pane_steps_through_groups(app, images):
    pane = DetailsPane()
    pane.resize(320, 600)
    pane.show()
    pane.setItem(GalleryItem.from_dict(asset(images)))
    spin(app)
    assert pane.images_bar.isVisibleTo(pane)
    assert pane.imageGroups() == ["Renders", "Maps"]
    assert pane.imageGroup() == "Renders" and pane.imageCount("Renders") == 3
    assert pane.image_groups_bar is not None and pane.image_groups_bar.checked() == 0

    def menu():                                          # the dropdown: its images, the ticked one
        acts = pane.image_menu.actions()
        return [a.text() for a in acts], [a.text() for a in acts if a.isChecked()]

    assert pane.image_button.isVisibleTo(pane) and pane.image_button.text() == "Render"
    assert menu() == (["Render", "Clay", "Tiled"], ["Render"])
    pane.image_menu.actions()[1].trigger()               # Clay, from the dropdown
    assert pane.imageIndex() == 1 and pane.image_button.text() == "Clay"
    assert menu()[1] == ["Clay"]
    pane.showImage(-1)                                   # wraps round
    assert pane.image_button.text() == "Tiled"

    pane.image_groups_bar.setChecked(1)                  # the Maps button
    spin(app)
    assert pane.imageGroup() == "Maps"
    assert pane.image_button.text() == "Albedo" and menu() == (["Albedo", "Normal"], ["Albedo"])

    pane.setItem(GalleryItem.from_dict(asset(images)))   # the same item again: stays on Maps
    assert pane.imageGroup() == "Maps"

    lone = make_record(images["render"], id="lone", thumbnail=images["render"],
                       image_label="Render", image_group="Renders",
                       images=[{"path": images["albedo"], "label": "Albedo", "group": "Maps"}])
    pane.setItem(GalleryItem.from_dict(lone))            # one image in each group: no dropdown
    assert pane.images_bar.isVisibleTo(pane) and not pane.image_button.isVisibleTo(pane)

    one = make_record(images["render"], id="plain", thumbnail=images["render"])
    pane.setItem(GalleryItem.from_dict(one))
    assert not pane.images_bar.isVisibleTo(pane)
    assert pane.image_groups_bar is None
    pane.close()
    pane.deleteLater()


def test_list_extras_and_no_paths(app, images):
    browser = GalleryBrowser(list_extras=list_extras)
    g = browser.gallery
    g.set_items([asset(images, id="r1"), asset(images, id="r2"),
                 asset(images, id="m1", name="Moss", physical_size=None)])
    spin(app)
    r1, m1 = g.library.get("r1"), g.library.get("m1")
    assert browser._subtitle(r1) == "3D Asset · 2 × 2 m · r1"          # "Rock" twice: the ID too
    assert browser._subtitle(m1) == "3D Asset"
    g.set_items([asset(images, id="r1")])
    spin(app)
    assert browser._subtitle(g.library.get("r1")) == "3D Asset · 2 × 2 m"

    copy = g.shortcut_commands()[-2]
    assert g.copy_paths([r1]) == images["render"]
    g.set_show_paths(False)
    assert g.copy_paths([r1]) == ""
    assert copy.visible is not None
    g._poll_timer.stop()
    browser.deleteLater()
    spin(app)
