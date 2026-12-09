"""The gallery browser on oui: toolbar, grid, details and log, then the window around it.

``GalleryBrowser`` is the body, a plain widget a tool puts anywhere::

    toolbar  Search · Filters · Reload            tile-size wheel
    grid     the gallery's items          │ details of the current item
    Log      (folded)

``GalleryWindow`` is an ``oui.Window`` around it, with the default exporter's button
and the item count in its footer; ``embedded=True`` for a host's panel.
``show_gallery`` makes and shows one.

The grid is ``GalleryGrid``, oui's Grid with a tile size, badges, drag and made
posters and filmstrips; search and filters are ``oui.ViewToolbar``'s over the
gallery's ``Rows``; the menu, double-click and the Export button are the gallery's
``oui.Command``s; the wheel is drawn from oui's tokens.
"""

from __future__ import annotations

from typing import Callable

import oui
from oui.filters import Columns
from PySide6 import QtCore, QtWidgets

from ..core.item import GalleryItem
from .details import DetailsPane
from .drawer import Drawer
from .filters import SOURCE, TAGS, TYPE, gallery_filters
from .gallery import Gallery
from .grid import TILE_MAX, TILE_MIN, Badges, GalleryGrid
from .navigation import CategoryTree
from .wheel import TileSizeWheel

SEARCH_PLACEHOLDER = "Search name, tags, category"


class GalleryBrowser(QtWidgets.QWidget):
    """A gallery's items in a GalleryGrid, with search, filters, tile size, details
    and a log.

    Args:
        gallery: The Gallery shown; a new, empty one if None.
        filters: The Filters popup's columns: ``gallery_filters()`` by default, None
            for no Filters button (the tree still filters).
        media: An item's ``oui.Media`` for its tile and its preview; the gallery's
            ``MediaCache`` by default.
        badges: An item's badge icon names (``GalleryGrid``), after the star.
        tile_width: The tiles' starting width; None for the theme's.
        tree: Whether to show the category tree (then Filters has no Category of
            its own: the tree is the category filter).
        favourites: The gallery's favourites list key (``Gallery.enable_favourites``);
            True for "default", None or False for none.
        drawer: Show a drawer (``Drawer``) above the details pane: True, or the
            Drawer's arguments as a dict (``{"key": "name", "title": "Clips"}``).
        details: Whether to show the details pane.
        remember: Name under which the split keeps its sizes in this process.
    """

    UI_STATE_VERSION = 1
    uiStateChanged = QtCore.Signal()       # the user changed something uiState() holds

    def __init__(
        self,
        gallery: Gallery | None = None,
        *,
        filters: Columns | None | bool = True,
        media: Callable[[GalleryItem], oui.Media | None] | None = None,
        badges: Badges | None = None,
        tile_width: int | None = None,
        tree: bool = True,
        favourites: str | bool | None = True,
        drawer: bool | dict = False,
        details: bool = True,
        remember: str = "ilp_gallery.browser",
        parent: QtWidgets.QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.gallery = gallery if gallery is not None else Gallery(parent=self)
        rows = self.gallery.rows

        if favourites:
            self.gallery.enable_favourites("default" if favourites is True else str(favourites))
        show_filters = bool(filters)                  # the Filters button: not for filters=None
        if filters is True:
            filters = gallery_filters(standard=(TYPE, SOURCE, TAGS)) if tree else gallery_filters()
        if tree:
            filters = Columns((*(filters.all() if filters else ()), self.gallery.nav_column))
        self.filter_state = oui.FilterState(filters, parent=self) if filters else None
        if self.filter_state is not None:
            rows.setFilters(self.filter_state)

        media = media if media is not None else self.gallery.media_cache.media
        self.grid = GalleryGrid(
            self.gallery,
            media=media,
            badges=self._badges_with_star(badges),
            tile_width=tile_width,
            empty=oui.Empty("No items", icon="UI_grid", text="Nothing loaded yet."),
        )
        theme_width = self.grid.tileWidth() if tile_width is None else None
        self.reload_command = oui.Command(
            "Reload", icon="UI_refresh", run=lambda items: self.gallery.reload(),
            needs_rows=False, tooltip="Load every source again.",
        )
        self.toolbar = oui.ViewToolbar(
            self.grid,
            search_placeholder=SEARCH_PLACEHOLDER,
            filters=show_filters,
            commands=[self.reload_command],
        )
        self.wheel = TileSizeWheel(TILE_MIN, TILE_MAX, self.grid.tileWidth())
        if theme_width is not None:
            self.wheel.setDefault(theme_width)
        self.wheel.valueChanged.connect(self.grid.setTileWidth)
        self.grid.tileWidthChanged.connect(self._tile_width_changed)

        self.details = DetailsPane(media=media)
        fav = self.gallery.favourite_command()
        self.favourite_button = None
        if fav is not None:
            self.favourite_button = oui.Button(fav, variant="ghost", size="sm", rows=rows)
            self.details.addHeaderWidget(self.favourite_button)
        self.tree = CategoryTree(self.gallery) if tree else None
        self.drawer: Drawer | None = None
        if drawer:
            self.drawer = Drawer(self.gallery, **(drawer if isinstance(drawer, dict) else {}))
            self._add_to_drawer = self.gallery.add_action(
                "Add to drawer", self.drawer.addItems, icon="UI_plus", shortcut="Ctrl+Shift+A",
                enabled=lambda items: any(not self.drawer.contains(it) for it in items)
                or oui.Off(f"Already in the {self.drawer.title.lower()}"))
            self.drawer.showRequested.connect(self.show_item)
            self.gallery.commandsChanged.connect(self._drawer_run)
            self._drawer_run()
        self.split = oui.Split(remember=remember)
        if self.tree is not None:
            self.split.add(self.tree, name="categories", collapsible=True)
        self.split.add(self.grid, name="items", stretch=1)
        if self.drawer is not None:
            self.side = oui.Split(orientation="vertical", remember=f"{remember}.side")
            self.side.add(self.drawer, name="drawer", stretch=1)
            if details:
                self.side.add(self.details, name="details", stretch=1, collapsible=True)
            else:
                self.details.hide()
            self.split.add(self.side, name="side", collapsible=True)
        elif details:
            self.split.add(self.details, name="details", collapsible=True)
        else:
            self.details.hide()

        self.log = oui.Log()
        self.log_pane = oui.Collapsible("Log", self.log)
        self.log_pane.setCollapsed(True)

        lay = QtWidgets.QVBoxLayout(self)
        oui.space(self, lay, margins="md", spacing="sm")
        top = QtWidgets.QHBoxLayout()
        oui.space(self, top, margins=0, spacing="sm")
        top.addWidget(self.toolbar, 1)
        top.addWidget(self.wheel, 0, QtCore.Qt.AlignmentFlag.AlignTop)
        lay.addLayout(top)
        lay.addWidget(self.split, 1)
        lay.addWidget(self.log_pane)

        rows.currentChanged.connect(self._show_current)
        self.gallery.logMessage.connect(self.log.append)
        self.gallery.media_cache.changed.connect(self._show_current)
        self.gallery.pinnedChanged.connect(self.grid.view().viewport().update)

        self._state_quiet = False
        self._state_signal = QtCore.QTimer(self, singleShot=True, interval=150)
        self._state_signal.timeout.connect(self.uiStateChanged)
        changes = [rows.searchChanged, rows.filtersChanged, self.grid.tileWidthChanged,
                   self.split.splitterMoved, self.log_pane.toggled]
        if self.drawer is not None:
            changes.append(self.side.splitterMoved)
        if self.tree is not None:
            changes.append(self.tree.rows.expandedChanged)
        for signal in changes:
            signal.connect(self._state_changed)

    def _badges_with_star(self, badges: Badges | None) -> Badges:
        from .icons import STAR_FILLED

        def all_badges(item: GalleryItem) -> list[str]:
            out = [STAR_FILLED] if self.gallery.is_favourite(item) else []
            drawer = getattr(self, "drawer", None)
            if drawer is not None and drawer.contains(item):
                out.append("UI_circle_check" if drawer.enabledFor(item) else "UI_circle")
            return out + (list(badges(item)) if badges else [])

        return all_badges

    def show_item(self, item: GalleryItem) -> None:
        """Select ``item`` in the grid, clearing the search and tree node if they hide it."""
        if not self.gallery.rows.isShown(item.id):
            self.gallery.set_query("")
            self.gallery.navigate(None)
            if not self.gallery.rows.isShown(item.id) and self.filter_state is not None:
                self.filter_state.clear()
        self.gallery.select(item.id)

    def _drawer_run(self) -> None:
        """The drawer's foot button: the default exporter on its enabled entries."""
        ex = self.gallery.default_exporter()
        if ex is None:
            self.drawer.setRunCommand(None)
            return
        export = self.gallery.exporter_command(ex)
        drawer = self.drawer

        def enabled(_rows):
            items = drawer.items(enabled_only=True)
            if not items:
                return oui.Off("No enabled entries")
            return export.state(items).enabled or oui.Off(export.state(items).reason or "")

        self.drawer.setRunCommand(oui.Command(
            lambda _rows: f"{ex.label} ({len(drawer.items(enabled_only=True))})",
            run=lambda _rows: export.trigger(drawer.items(enabled_only=True)),
            needs_rows=False, enabled=enabled))

    def _show_current(self, *args) -> None:
        self.details.setItem(self.gallery.current_item())

    def _tile_width_changed(self, width: int) -> None:
        if self.wheel.value() != width:              # Ctrl + scroll over the grid
            self.wheel.blockSignals(True)
            self.wheel.setValue(width)
            self.wheel.blockSignals(False)
            self.wheel.update()

    # --- UI state --------------------------------------------------------
    def uiState(self, include_drawer: bool = False) -> dict:
        """What the user set up, as plain JSON-able data: the search, the filters (the
        tree's node is one), the tile width, the pane sizes, the log folded or not,
        the tree's open branches; ``include_drawer`` adds the drawer's entries (for a
        host with nowhere else to keep them). ``setUiState`` gives it back."""
        state: dict = {
            "version": self.UI_STATE_VERSION,
            "search": self.gallery.query(),
            "tile_width": self.grid.tileWidth(),
            "split": self.split.state(),
            "log": not self.log_pane.isCollapsed(),
        }
        if self.filter_state is not None:
            state["filters"] = self.filter_state.state()
        if self.tree is not None:
            state["expanded"] = sorted(k for k in self.tree.expanded() if k)
        if self.drawer is not None:
            state["side"] = self.side.state()
            if include_drawer:
                state["drawer"] = [[e.key, e.path, e.enabled] for e in self.drawer.entries()]
        return state

    def setUiState(self, state: dict | str) -> None:
        """Give back ``uiState()`` output (a dict or its JSON). Missing keys are left as
        they are; a tree node that isn't loaded yet is picked once it appears. Doesn't
        emit ``uiStateChanged``."""
        import json

        if isinstance(state, str):
            state = json.loads(state) if state.strip() else {}
        if not isinstance(state, dict):
            raise ValueError("UI state must be a dict or a JSON object")
        self._state_quiet = True
        try:
            if isinstance(state.get("split"), dict):
                self.split.setState(state["split"])
            if self.drawer is not None and isinstance(state.get("side"), dict):
                self.side.setState(state["side"])
            if isinstance(state.get("tile_width"), int):
                self.grid.setTileWidth(state["tile_width"])
            if isinstance(state.get("log"), bool):
                self.log_pane.setCollapsed(not state["log"])
            if self.filter_state is not None and isinstance(state.get("filters"), dict):
                try:
                    self.filter_state.setState(state["filters"])
                except Exception:                 # a filter of another version: keep ours
                    pass
            if isinstance(state.get("search"), str):
                self.gallery.set_query(state["search"])
            if self.tree is not None and isinstance(state.get("expanded"), list):
                self.tree.expand([str(k) for k in state["expanded"]])
            if self.drawer is not None and isinstance(state.get("drawer"), list):
                self.drawer.setEntries(state["drawer"])
        finally:
            QtCore.QTimer.singleShot(0, self._state_loud)

    def _state_loud(self) -> None:
        self._state_signal.stop()                  # the restore's own echoes aren't changes
        self._state_quiet = False

    def _state_changed(self, *args) -> None:
        if not self._state_quiet:
            self._state_signal.start()

    # --- tile size -------------------------------------------------------
    def tileWidth(self) -> int:
        return self.grid.tileWidth()

    def setTileWidth(self, width: int | None) -> None:
        self.grid.setTileWidth(width)

    # --- conveniences a tool reaches for --------------------------------
    def selected_items(self) -> list[GalleryItem]:
        return self.gallery.selected_items()

    def current_item(self) -> GalleryItem | None:
        return self.gallery.current_item()


class GalleryWindow(oui.Window):
    """An oui Window around a ``GalleryBrowser``: the default exporter's button and the
    item count in its footer.

    Args:
        gallery: The Gallery shown; a new, empty one if None.
        title: The window's title.
        package: The rez package whose Help and settings the window uses.
        embedded: True inside a host's panel (``oui.dcc.<host>.dock``).
        browser: Keyword arguments for the ``GalleryBrowser``.
    """

    def __init__(
        self,
        gallery: Gallery | None = None,
        *,
        title: str = "Gallery",
        package: str = "ilp_gallery",
        embedded: bool = False,
        match_host_font: bool = False,
        browser: dict | None = None,
        parent: QtWidgets.QWidget | None = None,
    ) -> None:
        super().__init__(title, package, embedded=embedded,
                         match_host_font=match_host_font, parent=parent)
        if gallery is None:
            gallery = Gallery(parent=self)
        self.gallery = gallery
        self.browser = GalleryBrowser(gallery, **(browser or {}))
        self.setCentralWidget(self.browser)

        self._footer = oui.Footer()
        self.count = oui.Label("", variant="secondary")
        self._footer.row.addWidget(self.count)
        self._footer.row.addStretch(1)
        self.export_button: oui.Button | None = None
        self.setFooter(self._footer)

        rows = gallery.rows
        for signal in (rows.rowsChanged, rows.searchChanged, rows.filtersChanged):
            signal.connect(self._update_count)
        gallery.commandsChanged.connect(self._update_export)
        self._update_count()
        self._update_export()

    def _update_count(self, *args) -> None:
        rows = self.gallery.rows
        total = len(rows.rows())
        shown = rows.shownCount()
        if shown == total:
            self.count.setText(oui.plural(total, "item", none="No items"))
        else:
            self.count.setText(f"{shown:,} of {oui.plural(total, 'item')}")

    def _update_export(self) -> None:
        """The footer's button is the default exporter's Command."""
        command = self.gallery.export_command()
        if self.export_button is not None and getattr(self.export_button, "_ilp_command", None) is command:
            return
        if self.export_button is not None:
            self._footer.row.removeWidget(self.export_button)
            self.export_button.deleteLater()
            self.export_button = None
        if command is not None:
            button = oui.Button(command, variant="primary", rows=self.gallery.rows)
            button._ilp_command = command
            self._footer.row.addWidget(button)
            self.export_button = button


def show_gallery(
    gallery: Gallery | None = None,
    *,
    title: str = "Gallery",
    package: str = "ilp_gallery",
    parent: QtWidgets.QWidget | None = None,
    **browser,
) -> GalleryWindow:
    """Make and show a ``GalleryWindow``. In a host, its main window is the parent."""
    window = GalleryWindow(
        gallery, title=title, package=package, browser=browser or None,
        parent=parent if parent is not None else oui.host_window(),
    )
    window.show()
    return window
