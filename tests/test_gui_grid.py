"""GalleryGrid, the tile-size wheel, made posters and filmstrips, drag, badges, the
star icons and the oui internals check. Offscreen; skipped without oui."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
oui = pytest.importorskip("oui")

from PySide6 import QtCore, QtGui, QtTest, QtWidgets  # noqa: E402

from ilp_gallery.core import GalleryItem, RecordsSource, make_record  # noqa: E402
from ilp_gallery.drag import MIME_ITEMS, current_host  # noqa: E402
from ilp_gallery.gui import Gallery, GalleryBrowser, GalleryGrid, MediaCache, TileSizeWheel  # noqa: E402
from ilp_gallery.gui import _oui_private as P  # noqa: E402
from ilp_gallery.gui.grid import TILE_MAX, TILE_MIN  # noqa: E402
from ilp_gallery.gui.icons import STAR, STAR_FILLED  # noqa: E402
from ilp_gallery.gui.thumbs import direct_poster, make_media, needs_making, stitch  # noqa: E402

FFMPEG = shutil.which("ffmpeg")


@pytest.fixture(scope="session")
def app():
    return QtWidgets.QApplication.instance() or oui.standalone()


def spin(app, done=None, timeout=8.0):
    end = time.monotonic() + timeout
    while True:
        app.processEvents(QtCore.QEventLoop.ProcessEventsFlag.AllEvents, 20)
        if done is None or done():
            return
        if time.monotonic() > end:
            raise AssertionError("timed out")
        time.sleep(0.005)


@pytest.fixture(scope="session")
def media_dir(tmp_path_factory):
    d = tmp_path_factory.mktemp("media")
    for n, colour in enumerate(("teal", "orange", "purple")):
        img = QtGui.QImage(96, 54, QtGui.QImage.Format.Format_RGB32)
        img.fill(QtGui.QColor(colour))
        img.save(str(d / f"p{n}.png"))
    if FFMPEG:
        subprocess.run([FFMPEG, "-loglevel", "error", "-f", "lavfi", "-i",
                        "testsrc2=size=320x180:rate=24:duration=2", "-pix_fmt", "yuv420p",
                        str(d / "m.mp4")], check=True)
    return d


@pytest.fixture
def gallery(app, media_dir, tmp_path):
    g = Gallery()
    g.media_cache.cache_dir = str(tmp_path / "cache")
    g.set_items([make_record(str(media_dir / f"p{n}.png"), id=f"i{n}", name=f"item {n}")
                 for n in range(3)])
    yield g
    g._poll_timer.stop()
    g.deleteLater()


@pytest.fixture
def grid(app, gallery):
    g = GalleryGrid(gallery)
    g.resize(700, 500)
    g.show()
    spin(app)
    yield g
    g.close()
    g.deleteLater()


# ---------------------------------------------------------------- oui internals
def test_oui_internals_are_where_they_were():
    P.check()                                   # raises, naming what moved, if oui changed them
    assert P.oui_version()


def test_internals_check_names_what_moved(monkeypatch):
    monkeypatch.delattr(oui.Grid, "_set_tile_width")
    with pytest.raises(P.OuiInternalsChanged, match="Grid._set_tile_width"):
        P.check()


# ---------------------------------------------------------------- icons
def test_star_icons_draw_through_oui(app):
    for name in (STAR, STAR_FILLED):
        assert not oui.icon(name).pixmap(16, 16).isNull()


# ---------------------------------------------------------------- grid
def test_grid_is_an_oui_grid_with_our_view(grid):
    assert isinstance(grid, oui.Grid)
    assert isinstance(grid.view(), P.tile_view_base())


def test_tile_width_is_set_clamped_and_reported(app, grid):
    seen = []
    grid.tileWidthChanged.connect(seen.append)
    grid.setTileWidth(250)
    assert grid.tileWidth() == 250
    grid.setTileWidth(10_000)
    assert grid.tileWidth() == TILE_MAX
    grid.setTileWidth(1)
    assert grid.tileWidth() == TILE_MIN
    assert seen == [250, TILE_MAX, TILE_MIN]
    grid.setTileWidth(None)                     # back to the theme's
    assert grid.tileWidth() == oui.theme(grid).px("size.xl") * 5


def test_tile_aspect_makes_square_tiles(app, grid):
    view = grid.view()
    theme = oui.theme(view)
    delegate = view.itemDelegate()
    grid.setTileWidth(200)
    assert delegate.frame(theme).height() == round(200 * 9 / 16)
    grid.setTileAspect(1)
    assert grid.tileAspect() == 1.0
    assert delegate.frame(theme) == QtCore.QSize(200, 200)
    spin(app)
    tile = view.visualRect(view.model().index(0, 0))
    assert tile.height() > 200                       # the picture, its title and padding
    assert delegate.frameIn(tile, theme).size() == QtCore.QSize(200, 200)
    grid.setTileWidth(300)                           # the width still drives it
    assert delegate.frame(theme) == QtCore.QSize(300, 300)
    grid.setTileAspect(None)                         # oui's 16:9 again
    assert delegate.frame(theme).height() == round(300 * 9 / 16)
    with pytest.raises(ValueError):
        grid.setTileAspect(0)
    grid.setTileWidth(None)


def test_ctrl_scroll_resizes_tiles(app, grid):
    before = grid.tileWidth()
    vp = grid.view().viewport()
    pos = QtCore.QPointF(50, 50)
    event = QtGui.QWheelEvent(pos, vp.mapToGlobal(pos), QtCore.QPoint(), QtCore.QPoint(0, 120),
                              QtCore.Qt.MouseButton.NoButton, QtCore.Qt.KeyboardModifier.ControlModifier,
                              QtCore.Qt.ScrollPhase.NoScrollPhase, False)
    QtWidgets.QApplication.sendEvent(vp, event)
    assert grid.tileWidth() == before + 10


def test_row_at_index_and_point(app, grid):
    view = grid.view()
    index = view.model().index(1, 0)
    assert grid.rowAt(index).id == "i1"
    assert grid.rowAt(view.visualRect(index).center()).id == "i1"
    assert grid.rowAt(QtCore.QPoint(-5, -5)) is None


def test_badges_are_painted_for_shown_tiles(app, grid):
    asked = []

    def badges(item):
        asked.append(item.id)
        return [STAR_FILLED] if item.id == "i0" else []

    grid.setBadges(badges)
    grid.view().viewport().repaint()
    assert {"i0", "i1", "i2"} <= set(asked)
    assert grid.badges(grid.gallery.rows.row("i0")) == [STAR_FILLED]
    grid.setBadges(lambda item: 1 / 0)          # a broken badge function draws none
    grid.view().viewport().repaint()


def test_drag_carries_items_and_handlers(app, grid):
    gallery = grid.gallery
    gallery.register_drag_handler(lambda items: {"text/x-clip-names": ",".join(i.name for i in items)})
    gallery.register_drag_handler(lambda items: ["/never"], hosts=["nuke"])     # not this host
    gallery.select(["i0", "i2"])
    grid._no_exec = True
    started = []
    grid.dragStarted.connect(lambda items: started.append([i.id for i in items]))
    drag = grid.startDrag()
    md = drag.mimeData()
    assert started == [["i0", "i2"]]
    assert [u.toLocalFile() for u in md.urls()] == [gallery.rows.row("i0").path, gallery.rows.row("i2").path]
    assert [r["id"] for r in json.loads(bytes(md.data(MIME_ITEMS)))] == ["i0", "i2"]
    assert bytes(md.data("text/x-clip-names")) == b"item 0,item 2"
    assert drag.pixmap() is not None and not drag.pixmap().isNull()


def test_mouse_drag_starts_a_drag(app, grid, monkeypatch):
    calls = []
    monkeypatch.setattr(grid, "startDrag", lambda: calls.append(1))
    view = grid.view()
    vp = view.viewport()
    at = view.visualRect(view.model().index(0, 0)).center()
    QtTest.QTest.mousePress(vp, QtCore.Qt.MouseButton.LeftButton, QtCore.Qt.KeyboardModifier.NoModifier, at)
    move = QtGui.QMouseEvent(QtCore.QEvent.Type.MouseMove, QtCore.QPointF(at + QtCore.QPoint(40, 0)),
                             vp.mapToGlobal(QtCore.QPointF(at + QtCore.QPoint(40, 0))),
                             QtCore.Qt.MouseButton.NoButton, QtCore.Qt.MouseButton.LeftButton,
                             QtCore.Qt.KeyboardModifier.NoModifier)
    QtWidgets.QApplication.sendEvent(vp, move)
    QtTest.QTest.mouseRelease(vp, QtCore.Qt.MouseButton.LeftButton, QtCore.Qt.KeyboardModifier.NoModifier, at)
    assert calls == [1]


def _drag_out(view, row):
    """Press a tile and drag it out. QDrag.exec() runs its own event loop and takes the
    release, so none reaches the view."""
    vp = view.viewport()
    at = view.visualRect(view.model().index(row, 0)).center()
    left, no = QtCore.Qt.MouseButton.LeftButton, QtCore.Qt.KeyboardModifier.NoModifier
    for kind, pos, button in ((QtCore.QEvent.Type.MouseButtonPress, at, left),
                              (QtCore.QEvent.Type.MouseMove, at + QtCore.QPoint(1, 0),     # a real mouse
                               QtCore.Qt.MouseButton.NoButton),                             # moves a little
                              (QtCore.QEvent.Type.MouseMove, at + QtCore.QPoint(40, 0),
                               QtCore.Qt.MouseButton.NoButton)):
        e = QtGui.QMouseEvent(kind, QtCore.QPointF(pos), vp.mapToGlobal(QtCore.QPointF(pos)), button, left, no)
        QtWidgets.QApplication.sendEvent(vp, e)


def test_a_second_drag_drags_only_its_tile(app, grid, monkeypatch):
    """Dragging a tile, then another: the second drag is that tile alone, not the range
    from the first (the view ends the first gesture though its release was lost)."""
    grid.resize(900, 700)
    grid.show()
    QtWidgets.QApplication.processEvents()
    view = grid.view()
    assert view.visualRect(view.model().index(2, 0)).isValid()
    dragged = []
    grid._no_exec = True
    real = grid.startDrag
    monkeypatch.setattr(grid, "startDrag",
                        lambda: (dragged.append(sorted(i.id for i in grid.gallery.selected_items())), real())[1])
    _drag_out(view, 0)
    _drag_out(view, 2)
    _drag_out(view, 1)
    assert dragged == [["i0"], ["i2"], ["i1"]]
    grid.hide()


def test_host_is_standalone_here():
    assert current_host() == "standalone"


def test_old_import_paths_still_work():
    from ilp_gallery.ui.actions import MIME_ITEMS as m, DragHandler, Exporter, build_mime  # noqa: F401
    assert m == MIME_ITEMS


# ---------------------------------------------------------------- wheel
def test_wheel_sets_steps_and_resets(app):
    w = TileSizeWheel(90, 420, 160)
    w.show()
    seen = []
    w.valueChanged.connect(seen.append)
    QtTest.QTest.mousePress(w, QtCore.Qt.MouseButton.LeftButton, pos=QtCore.QPoint(10, 5))
    move = QtGui.QMouseEvent(QtCore.QEvent.Type.MouseMove, QtCore.QPointF(30, 5), w.mapToGlobal(QtCore.QPointF(30, 5)),
                             QtCore.Qt.MouseButton.NoButton, QtCore.Qt.MouseButton.LeftButton,
                             QtCore.Qt.KeyboardModifier.NoModifier)
    QtWidgets.QApplication.sendEvent(w, move)
    QtTest.QTest.mouseRelease(w, QtCore.Qt.MouseButton.LeftButton, pos=QtCore.QPoint(30, 5))
    assert w.value() == 160 + 20 // TileSizeWheel.PIXELS_PER_STEP
    QtTest.QTest.mouseDClick(w, QtCore.Qt.MouseButton.LeftButton, pos=QtCore.QPoint(10, 5))
    assert w.value() == 160
    assert seen and w.sizeHint().height() == oui.theme(w).px("density.control_small")
    w.close()


def test_browser_wheel_and_grid_follow_each_other(app, gallery):
    b = GalleryBrowser(gallery)
    b.resize(900, 600)
    b.show()
    spin(app)
    assert b.wheel.value() == b.tileWidth() and b.wheel.default() == b.tileWidth()
    b.wheel.setValue(300)
    assert b.tileWidth() == 300
    b.grid.stepTileWidth(-2)                     # Ctrl + scroll over the grid
    assert b.wheel.value() == 280
    b.wheel.reset()
    assert b.tileWidth() == oui.theme(b).px("size.xl") * 5
    b.close()
    b.deleteLater()                              # before the gallery fixture deletes its rows
    spin(app)


# ---------------------------------------------------------------- posters and strips
def test_what_needs_making(media_dir):
    png = GalleryItem.from_dict(make_record(str(media_dir / "p0.png"), id="a"))
    exr = GalleryItem.from_dict(make_record("/x/plate.exr", id="b", type="image"))
    mov = GalleryItem.from_dict(make_record("/x/clip.mp4", id="c"))
    thumbed = GalleryItem.from_dict(make_record("/x/plate.exr", id="d", thumbnail=str(media_dir / "p1.png")))
    assert direct_poster(png) == png.path and not needs_making(png)
    assert direct_poster(exr) is None and needs_making(exr)
    assert needs_making(mov)
    assert direct_poster(thumbed) == thumbed.thumbnail and not needs_making(thumbed)


def test_stitch_puts_frames_side_by_side(media_dir, tmp_path):
    frames = [str(media_dir / f"p{n}.png") for n in range(3)]
    count, aspect = stitch(frames, str(tmp_path / "strip.jpg"))
    img = QtGui.QImage(str(tmp_path / "strip.jpg"))
    assert count == 3 and abs(aspect - 96 / 54) < 1e-6
    assert (img.width(), img.height()) == (96 * 3, 54)
    assert not (tmp_path / "strip.jpg.part").exists()


@pytest.mark.skipif(not FFMPEG, reason="needs ffmpeg")
def test_movie_gets_poster_and_filmstrip(app, media_dir, tmp_path):
    item = GalleryItem.from_dict(make_record(str(media_dir / "m.mp4"), id="m"))
    media = make_media(item, str(tmp_path))
    strip = media.pieces[0]
    assert os.path.exists(media.poster) and os.path.exists(strip.path)
    assert strip.frames == 12
    again = make_media(item, str(tmp_path))     # from the cache, the strip not counted as a frame
    assert again.pieces[0].frames == 12 and again.poster == media.poster


def test_source_thumbnail_bytes_are_used(app, tmp_path, media_dir):
    class Remote(RecordsSource):
        def thumbnail(self, item):
            return (media_dir / "p2.png").read_bytes()

    g = Gallery()
    cache = g.media_cache
    cache.cache_dir = str(tmp_path / "cache")
    g.add_source(Remote([make_record("/remote/asset.png", id="r")], name="remote"))
    spin(app, lambda: g.rows.rows())
    item = g.rows.row("r")
    changed = []
    cache.changed.connect(lambda: changed.append(1))
    assert cache.media(item) is None             # being made: the placeholder
    spin(app, lambda: changed)
    media = cache.media(item)
    assert media is not None and os.path.exists(media.poster)
    assert QtGui.QImage(media.poster).width() == 96
    g._poll_timer.stop()


def _near(image_path, name):
    got = QtGui.QImage(image_path).pixelColor(5, 5)
    want = QtGui.QColor(name)
    return all(abs(a - b) <= 6 for a, b in zip(got.getRgb()[:3], want.getRgb()[:3]))   # JPEG


def test_media_cache_gives_images_at_once_and_remakes_changed_items(app, media_dir, tmp_path):
    cache = MediaCache(cache_dir=str(tmp_path))
    png = GalleryItem.from_dict(make_record(str(media_dir / "p0.png"), id="a"))
    assert cache.media(png).poster == png.path and cache.pending() == 0      # oui reads it itself

    # a still with a preview image is made: the preview becomes its poster
    still = GalleryItem.from_dict(make_record(str(media_dir / "p1.png"), id="b",
                                              preview=str(media_dir / "p2.png")))
    assert needs_making(still)
    assert cache.media(still) is None
    spin(app, lambda: cache.pending() == 0)
    first = cache.media(still)
    assert first is not None and _near(first.poster, "purple")

    # the same id with another preview is made again, not served from before
    changed = GalleryItem.from_dict(make_record(str(media_dir / "p1.png"), id="b",
                                                preview=str(media_dir / "p0.png")))
    assert cache.media(changed) is None
    spin(app, lambda: cache.pending() == 0)
    assert _near(cache.media(changed).poster, "teal")


def test_auto_tile_aspect_reads_the_posters(app, tmp_path):
    from ilp_gallery.core import make_record
    from ilp_gallery.gui import Gallery, GalleryGrid
    paths = []
    for i in range(3):
        p = str(tmp_path / f"p{i}.jpg")
        img = QtGui.QImage(400, 300, QtGui.QImage.Format.Format_RGB32)   # 4:3
        img.fill(QtGui.QColor("grey"))
        img.save(p)
        paths.append(p)
    g = Gallery()
    grid = GalleryGrid(g, tile_aspect="auto")
    assert grid.tileAspect() is None                  # nothing to read yet
    g.set_items([make_record(p, id=f"i{i}", thumbnail=p) for i, p in enumerate(paths)])
    app.processEvents()
    assert grid.tileAspect() == round(4 / 3, 3)
    g.set_items([make_record(paths[0], id="x", thumbnail=paths[0])])
    app.processEvents()
    assert grid.tileAspect() == round(4 / 3, 3)       # read once
    g._poll_timer.stop()
    grid.deleteLater()
