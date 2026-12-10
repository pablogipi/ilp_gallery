"""Every place ilp_gallery uses oui's private code, and nowhere else.

``GalleryGrid`` builds on ``oui.Grid``, whose public API has no hooks yet for what a
gallery needs (drag, badges, a tile size). Until it does, the grid reaches into
oui's internals, only through the functions here. oui can change any of them in
any release, so:

* ``check()`` probes that each one is still there and names what moved, with the
  oui version, rather than failing deep in a paint;
* each function says which public hook would replace it. When oui adds the hook,
  the function goes; when all have gone, this module goes.

Written against oui 1.4.1.
"""

from __future__ import annotations

import os
from typing import Any

import oui
from PySide6 import QtCore, QtWidgets

TESTED = "1.4.1"


class OuiInternalsChanged(RuntimeError):
    """oui changed an internal ilp_gallery's grid relies on; ilp_gallery needs updating."""


def oui_version() -> str:
    """The oui in use: rez's, else pip's, else "unknown"."""
    v = os.environ.get("REZ_OUI_VERSION")
    if v:
        return v
    try:
        from importlib.metadata import version

        return version("oui")
    except Exception:
        return "unknown"


def _tile_view_base() -> type:
    from oui.ui.widgets._rowtree import GuardedListView

    return GuardedListView


def check() -> None:
    """Raise ``OuiInternalsChanged`` naming every internal that isn't where it was."""
    missing: list[str] = []
    try:
        base = _tile_view_base()
    except ImportError:
        base = None
        missing.append("oui.ui.widgets._rowtree.GuardedListView")
    if not callable(getattr(oui.Grid, "_make_view", None)):
        missing.append("Grid._make_view")
    if not callable(getattr(oui.Grid, "_set_tile_width", None)):
        missing.append("Grid._set_tile_width")
    try:
        from oui.ui.widgets._rowpaint import TileDelegate

        for name in ("frameIn", "frame"):
            if not callable(getattr(TileDelegate, name, None)):
                missing.append(f"TileDelegate.{name}")
    except ImportError:
        missing.append("oui.ui.widgets._rowpaint.TileDelegate")
    try:
        from oui.ui._rows.adapter import Adapter

        if not callable(getattr(Adapter, "keyOf", None)):
            missing.append("Adapter.keyOf")
    except ImportError:
        missing.append("oui.ui._rows.adapter.Adapter")
    if base is not None:
        try:
            import inspect

            params = inspect.signature(base.__init__).parameters
            if "tiles" not in params:
                missing.append("GuardedListView(tiles=)")
        except (TypeError, ValueError):
            pass
    if missing:
        raise OuiInternalsChanged(
            f"ilp_gallery's grid was written for oui {TESTED}; oui {oui_version()} has changed "
            f"{', '.join(missing)}. Update ilp_gallery/gui/_oui_private.py."
        )


# --------------------------------------------------------------------- the view
# Public hook to ask for: Grid(drag=...), or a view factory. Replaces both.

def tile_view_base() -> type[QtWidgets.QListView]:
    """The class oui's Grid view is; ``GalleryGrid``'s view subclasses it."""
    return _tile_view_base()


def make_view(owner: oui.Grid, view_class: type, **kw: Any) -> QtWidgets.QListView:
    """Build ``view_class`` as ``owner``'s view would be built (inside ``Grid._make_view``)."""
    return view_class(owner._store, owner, tiles=owner._tiles, **kw)


def view_of(grid: oui.Grid) -> QtWidgets.QListView:
    """``grid``'s Qt view. Public hook to ask for: ``Grid.view()``."""
    return grid._view


# --------------------------------------------------------------------- rows
def key_at(index: QtCore.QModelIndex) -> Any:
    """The key of the row ``index`` shows, or None. Public hook: ``Grid.rowAt()``."""
    if not index.isValid():
        return None
    return index.model().keyOf(index)


# --------------------------------------------------------------------- tiles
def frame_in(view: QtWidgets.QListView, tile: QtCore.QRect, theme: Any) -> QtCore.QRect:
    """Where the picture is in the tile ``tile``: where a badge goes.
    Public hook: ``Grid(badges=...)``."""
    return view.itemDelegate().frameIn(tile, theme)


def set_tile_width(grid: oui.Grid, width: int | None) -> None:
    """The tiles' picture width in px, None for the theme's.
    Public hook: ``Grid.setTileWidth()`` or oui/0879's size slider."""
    grid._set_tile_width(width)


def set_tile_aspect(grid: oui.Grid, aspect: float | None) -> None:
    """The tiles' picture width over its height (1 for square), None for oui's 16:9.
    The picture still covers the frame; a square frame shows a square poster whole.
    Public hook: ``Grid(aspect=)``."""
    view = view_of(grid)
    delegate = view.itemDelegate()
    if aspect is None:
        delegate.__dict__.pop("frame", None)
    else:
        own = type(delegate).frame

        def frame(theme: Any, _delegate=delegate, _aspect=float(aspect)) -> QtCore.QSize:
            wide = own(_delegate, theme).width()
            return QtCore.QSize(wide, max(1, round(wide / _aspect)))

        delegate.frame = frame          # frameIn, sizeHint and paint all ask frame()
    view.doItemsLayout()
    view.viewport().update()


def tile_width(grid: oui.Grid) -> int:
    """The tiles' picture width in px now."""
    view = view_of(grid)
    return view.itemDelegate().frame(oui.theme(view)).width()


def toggle_look(button: QtWidgets.QPushButton) -> None:
    """Show a checkable Button's checked state: oui draws it only for its own toggles
    (the grouping button's), through this property. Public hook: a ``Button`` that
    draws ``checked`` for a toggle Command."""
    button.setProperty("ouiGroupToggle", True)
    button.style().unpolish(button)
    button.style().polish(button)


def follow_search(field) -> None:
    """Show or hide an oui SearchField's clear button for its text: oui does it on
    typing, not when the search is set from code (a restored state, set_query), so a
    restored search had no clear button. Public fix: ``SearchField._read_search``
    calling ``_follow``."""
    follow = getattr(field, "_follow", None)
    if follow is not None:
        try:
            follow()
        except RuntimeError:                       # its clear button's Qt side is gone
            pass


def docs_with_resolve(menu) -> None:
    """Help > Documentation (F1) opens the tool's page in a docs window that holds every
    package in the resolve with docs, not the tool's package alone: its links to another
    package's pages (``ilp-docs:ilp_gallery/...``) then open, and the other packages are
    in the window's package list. oui opens ``ilp_docs.show(package)``, whose window has
    that one package, so such a link does nothing. Public fix: ``HelpMenu.openDocs``
    showing ``[package, *the resolve's others]``."""
    docs = getattr(menu, "docs", None)
    if docs is None or not hasattr(menu, "openDocs"):
        return
    try:
        from oui.ui.shells import help as oui_help
        from ilp_docs.core import source
    except ImportError:                            # no ilp_docs: oui's item stays off
        return

    def open_docs() -> None:
        theme, _ = oui_help._owner(menu.parentWidget())
        others = [name for name in source.resolved() if name != menu.package]
        try:
            import ilp_docs
            ilp_docs.show([menu.package, *others], page=menu.docs_page,
                          anchor=menu.docs_anchor, parent=menu._over(),
                          dark=theme.mode != "light")
        except LookupError:                        # oui's own path: its warning, item off
            menu.openDocs()

    docs.triggered.disconnect(menu.openDocs)
    docs.triggered.connect(open_docs)
    menu.open_docs_with_resolve = open_docs        # kept, and callable from tests
