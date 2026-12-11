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

from typing import Callable, Iterable

import oui
from oui.filters import Columns
from PySide6 import QtCore, QtGui, QtWidgets

from ..core.item import GalleryItem
from .details import DetailsPane
from .drawer import Drawer
from .filters import SOURCE, TAGS, TYPE, gallery_filters
from .gallery import Gallery
from .grid import TILE_MAX, TILE_MIN, Badges, GalleryGrid
from .navigation import CategoryTree
from .pageswitch import DEFAULT_COLORS, PageSwitch
from .wheel import TileSizeWheel
from .keys import PaneKeys
from .panes import EdgeStrip, PaneFolding, TabbedPane
from .toast import ToastStack
from . import _oui_private as P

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
        tile_aspect: The tiles' picture width over height: 1 for square thumbnails;
            "auto" for the posters' own shape; None for oui's 16:9.
        title: The name under a tile, in list rows and the drawer: an item field, or a
            function of the item (e.g. a short form of a long published name); the
            full name stays in the tooltip.
        tree: Whether to show the category tree (then Filters has no Category of
            its own: the tree is the category filter).
        favourites: The gallery's favourites list key (``Gallery.enable_favourites``);
            True for "default", None or False for none.
        drawer: Show a drawer (``Drawer``) above the details pane: True, or the
            Drawer's arguments as a dict (``{"key": "name", "title": "Clips"}``).
        details: Whether to show the details pane.
        list_extras: More of a list row's subtitle, after the type: a function
            ``(item, name_is_shared) -> [str, ...]``; ``name_is_shared`` says another
            item shows the same name (its ``title``), for galleries full of them
            (``ilp_gallery.sources.megascans.list_extras``: the size, and the ID then).
        unique_titles: Add ``list_extras`` to the titles (tiles, list, drawer) that
            several items share, so each one can be told apart: two "run · fwd · 001"
            clips become "run · fwd · 001 · bob" and "· amy".
        folded: Panes that start folded to their edge: "tree", "details", "drawer"
            (a compact panel shows just the tiles and the drawer). Each pane's title
            tab has an arrow that folds it; a folded pane's tab stands on its edge and
            opens it again. Restored UI state wins.
        items_title: The tiles pane's tab ("Motion Clips", say); None for none.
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
        tile_aspect: float | str | None = None,
        title: str | Callable[[GalleryItem], str] = "name",
        tree: bool = True,
        favourites: str | bool | None = True,
        drawer: bool | dict = False,
        details: bool = True,
        list_extras: Callable[[GalleryItem, bool], list[str]] | None = None,
        unique_titles: bool = False,
        folded: Iterable[str] = (),
        items_title: str | None = None,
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
        self._base_title = title if callable(title) else (lambda item, f=title: str(item.value(f)))
        self._media = media
        self._list_extras = list_extras
        self._unique_titles = bool(unique_titles and list_extras)
        self._name_counts: dict[str, int] | None = None     # for list_extras' name_is_shared
        self.grid = GalleryGrid(
            self.gallery,
            title=self._title_column(),
            media=media,
            badges=self._badges_with_star(badges),
            outline=self._drawer_outline,
            tile_width=tile_width,
            tile_aspect=tile_aspect,
            empty=oui.Empty("No items", icon="UI_grid", text="Nothing loaded yet."),
        )
        self.list = oui.List(
            rows,
            title=self._title_column(),
            subtitle=oui.Column("type_label", "Type", value=self._subtitle),
            icon=self._list_icon,
            empty=oui.Empty("No items", icon="UI_list", text="Nothing loaded yet."),
            menu=self.gallery.menu,
            activate=self.gallery.activate(),
            shortcuts=self.gallery.shortcut_commands(),
        )
        self._icons: dict[str, QtGui.QIcon] = {}
        self.views = QtWidgets.QStackedWidget()
        self.views.addWidget(self.grid)
        self.views.addWidget(self.list)
        self.view_toggle = oui.Command(
            lambda items: "Show as list" if self.viewMode() == "grid" else "Show as tiles",
            icon=lambda items: "UI_list" if self.viewMode() == "grid" else "UI_grid",
            needs_rows=False, shortcut="Ctrl+L",
            run=lambda items: self.setViewMode("list" if self.viewMode() == "grid" else "grid"))
        theme_width = self.grid.tileWidth() if tile_width is None else None
        self.reload_command = oui.Command(
            "Reload", icon="UI_refresh", run=lambda items: self.gallery.reload(),
            needs_rows=False, tooltip="Load every source again.",
        )
        self.toolbar = oui.ViewToolbar(
            self.grid,
            search_placeholder=SEARCH_PLACEHOLDER,
            filters=show_filters,
            commands=[self.reload_command, self.gallery.rescan_command(), self.view_toggle],
        )
        self.wheel = TileSizeWheel(TILE_MIN, TILE_MAX, self.grid.tileWidth())
        if theme_width is not None:
            self.wheel.setDefault(theme_width)
        self.wheel.valueChanged.connect(self.grid.setTileWidth)
        self.grid.tileWidthChanged.connect(self._tile_width_changed)

        self.details = DetailsPane(media=media)
        self.details.previewActivated.connect(lambda item: self.gallery.view([item]))   # RV
        self.details.setDragData(lambda item: self.gallery.drag_mime([item]))        # drag it out
        fav = self.gallery.favourite_command()
        self.favourite_button = None
        if fav is not None:
            self.favourite_button = oui.Button(fav, variant="ghost", size="sm", rows=rows)
            self.details.addHeaderWidget(self.favourite_button)
        self.tree = CategoryTree(self.gallery) if tree else None
        self.drawer: Drawer | None = None
        self.drawer_toggle: oui.Command | None = None
        if drawer:
            self.drawer = Drawer(self.gallery, **({"label": self.title_of} | (drawer if isinstance(drawer, dict) else {})))
            self._add_to_drawer = self.gallery.add_action(
                "Add to drawer", self.drawer.addItems, icon="UI_plus", shortcut="Ctrl+Shift+A",
                enabled=lambda items: any(not self.drawer.contains(it) for it in items)
                or oui.Off(f"Already in the {self.drawer.title.lower()}"))
            where = self.drawer.title.lower()
            self.drawer_toggle = oui.Command(
                lambda items: (f"Take out of the {where}" if items and all(map(self.drawer.contains, items))
                               else f"Add to the {where}"),
                run=lambda items: self.toggle_in_drawer(list(items)))
            self.gallery.drawer_toggle = self.drawer_toggle      # double-click: in or out of it
            self.drawer.showRequested.connect(self.show_item)
            self.drawer.currentChanged.connect(self._drawer_current)
            self.gallery.commandsChanged.connect(self._drawer_run)
            self.gallery.commandsChanged.connect(self._drawer_viewer)
            self._drawer_run()
            self._drawer_viewer()
        # Each pane under its title tab; the arrow folds it to a strip on its edge.
        self.left_strip, self.right_strip = EdgeStrip("left"), EdgeStrip("right")
        self.folding = PaneFolding(self.left_strip, self.right_strip, self)
        self.folding.changed.connect(lambda *a: self._state_changed())
        self.split = oui.Split(remember=remember)
        if self.tree is not None:
            self.tree_pane = TabbedPane(self.tree, "Categories", "left")
            self.split.add(self.tree_pane, name="categories", collapsible=True)
        # the tiles never fold, so their tab is only shown when named; the pane stays for
        # the focus ring
        self.items_pane = TabbedPane(self.views, items_title or "", foldable=False)
        self.items_pane.tab.setVisible(bool(items_title))
        self.split.add(self.items_pane, name="items", stretch=1)
        self.details_pane = TabbedPane(self.details, "Preview", "right")
        if self.drawer is not None:
            self.drawer_pane = TabbedPane(self.drawer, self.drawer.title, "right")
            self.drawer.heading.hide()                       # its count is on the tab
            self.drawer.headingChanged.connect(lambda text: self.folding.setTitle("drawer", text))
            self.side = oui.Split(orientation="vertical", remember=f"{remember}.side")
            self.side.add(self.drawer_pane, name="drawer", stretch=1)
            if details:
                self.side.add(self.details_pane, name="details", stretch=1, collapsible=True)
            else:
                self.details_pane.hide()
            self.split.add(self.side, name="side", collapsible=True)
        elif details:
            self.split.add(self.details_pane, name="details", collapsible=True)
        else:
            self.details_pane.hide()
        if self.tree is not None:
            self.folding.add("tree", self.tree_pane, "left")
        if self.drawer is not None:
            self.folding.add("drawer", self.drawer_pane, "right", after=self._side_shown)
        if details:
            self.folding.add("details", self.details_pane, "right",
                             after=self._side_shown if self.drawer is not None else None)
        if self.drawer is not None:
            self.folding.setTitle("drawer", self.drawer.heading.text() or self.drawer.title)

        self.log = oui.Log()
        self.log_pane = oui.Collapsible("Log", self.log)
        self.log_pane.setCollapsed(True)

        lay = QtWidgets.QVBoxLayout(self)
        oui.space(self, lay, margins="md", spacing="sm")
        top = QtWidgets.QHBoxLayout()
        oui.space(self, top, margins=0, spacing="sm")
        top.addWidget(self.toolbar, 1)
        self._toolbar_extras = QtWidgets.QHBoxLayout()   # addToolbarWidget / addToolbarLabel
        oui.space(self, self._toolbar_extras, margins=0, spacing="sm")
        top.addLayout(self._toolbar_extras)
        top.setAlignment(self._toolbar_extras, QtCore.Qt.AlignmentFlag.AlignTop)   # with the search row
        top.addWidget(self.wheel, 0, QtCore.Qt.AlignmentFlag.AlignTop)
        self.top = top
        self._row1: QtWidgets.QHBoxLayout | None = None     # addToolbarWidget(row=1)
        lay.addLayout(top)
        middle = QtWidgets.QHBoxLayout()
        oui.space(self, middle, margins=0, spacing="xs")
        middle.addWidget(self.left_strip)
        middle.addWidget(self.split, 1)
        middle.addWidget(self.right_strip)
        lay.addLayout(middle, 1)
        self._middle = middle                            # the panes, between the edge strips
        lay.addWidget(self.log_pane)

        rows.currentChanged.connect(self._show_current)
        rows.rowsChanged.connect(self._names_changed)
        self.gallery.logMessage.connect(self.log.append)
        # a search set from code (restored state, set_query) shows the clear button too
        self._search_field = self.toolbar.findChild(oui.SearchField)
        rows.searchChanged.connect(self._follow_search)
        self.keys = PaneKeys(self)          # Tab round the open panes; Enter in each (gui/keys.py)
        QtWidgets.QApplication.instance().focusChanged.connect(self._focus_moved)
        # what an action did, over the top of the panes for a moment (gui/toast.py)
        self.toasts = ToastStack(self, anchor=self.split)
        self.gallery.notice.connect(self.toasts.show_message)
        self.gallery.media_cache.changed.connect(self._show_current)
        self.gallery.media_cache.changed.connect(rows.refresh)          # list rows' icons
        self.gallery.commandsChanged.connect(
            lambda: self.list.setShortcuts(self.gallery.shortcut_commands()))
        self.gallery.pinnedChanged.connect(self.grid.view().viewport().update)

        unknown = set(folded) - {"tree", "details", "drawer"}
        if unknown:
            raise ValueError(f"panes that fold are 'tree', 'details' and 'drawer', not {sorted(unknown)}")
        self._start_folded = list(folded)

        self._state_quiet = False
        self._state_signal = QtCore.QTimer(self, singleShot=True, interval=150)
        self._state_signal.timeout.connect(self.uiStateChanged)
        for name in self._start_folded:
            self.folding.fold(name)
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

    #: the ring round a tile in the drawer: enabled, disabled (green is kept for later)
    IN_DRAWER, IN_DRAWER_OFF = "severity.info", "severity.warning"

    def _drawer_outline(self, item: GalleryItem) -> str | None:
        """Tiles in the drawer get a ring: blue when enabled, amber when not."""
        drawer = getattr(self, "drawer", None)
        if drawer is None or not drawer.contains(item):
            return None
        return self.IN_DRAWER if drawer.enabledFor(item) else self.IN_DRAWER_OFF

    def _drawer_current(self, item: GalleryItem | None) -> None:
        """A click on a drawer entry selects its item in the gallery (and its details)."""
        if item is not None:
            self.show_item(item)

    def show_item(self, item: GalleryItem) -> None:
        """Select ``item`` in the grid, clearing the search and tree node if they hide it."""
        if not self.gallery.rows.isShown(item.id):
            self.gallery.set_query("")
            self.gallery.navigate(None)
            if not self.gallery.rows.isShown(item.id) and self.filter_state is not None:
                self.filter_state.clear()
        self.gallery.select(item.id)

    def _drawer_viewer(self) -> None:
        """The drawer views its entries when the gallery has a view command."""
        if self.drawer is None:
            return
        drawer, gallery = self.drawer, self.gallery
        drawer.viewer = (lambda entries: gallery.view([it for it in (drawer.item(e.key) for e in entries) if it])
                         ) if gallery.viewer else None

    # --- view mode ---------------------------------------------------------
    def viewMode(self) -> str:
        """ "grid" (tiles) or "list" (rows)."""
        return "list" if self.views.currentWidget() is self.list else "grid"

    def setViewMode(self, mode: str) -> None:
        """Show the items as tiles ("grid") or rows ("list"); selection, the current item,
        search and filters stay (both views show the same Rows)."""
        if mode not in ("grid", "list"):
            raise ValueError(f"view mode must be 'grid' or 'list', not {mode!r}")
        if mode != self.viewMode():
            self.views.setCurrentWidget(self.list if mode == "list" else self.grid)
            self.wheel.setEnabled(mode == "grid")
            self.view_toggle.refresh()
            self._state_changed()

    # --- toolbar ------------------------------------------------------------
    def addToolbarWidget(self, widget: QtWidgets.QWidget, row: int = 0) -> QtWidgets.QWidget:
        """Put a tool's own widget in the top bar, before the tile-size wheel; ``row=1``
        puts it in a second row under it (a host node's own controls, say). Returns it."""
        if row:
            self._row1_insert(widget)
        else:
            self._toolbar_extras.addWidget(widget)
        return widget

    def addToolbarLeading(self, widget: QtWidgets.QWidget) -> QtWidgets.QWidget:
        """Put a widget first in the top bar, before the search (a window's page switch).
        Returns it."""
        self.top.insertWidget(0, widget, 0, QtCore.Qt.AlignmentFlag.AlignTop)
        return widget

    def removeToolbarLeading(self, widget: QtWidgets.QWidget) -> None:
        self.top.removeWidget(widget)
        widget.hide()

    def _second_row(self) -> QtWidgets.QHBoxLayout:
        if self._row1 is None:
            self._row1 = QtWidgets.QHBoxLayout()
            oui.space(self, self._row1, margins=0, spacing="sm")
            self._row1.addStretch(1)
            lay = self.layout()
            lay.insertLayout(lay.indexOf(self._middle), self._row1)
        return self._row1

    def _row1_insert(self, widget: QtWidgets.QWidget) -> None:
        row = self._second_row()
        row.insertWidget(row.count() - 1, widget)          # before the stretch

    def addToolbarLabel(self, text: str = "", variant: str = "secondary") -> oui.Label:
        """A label in the top bar (e.g. the host node's path); returns it to update."""
        label = oui.Label(text, variant=variant, elide=True)
        label.setToolTip(text)
        label.ensurePolished()                     # oui's font, before measuring
        width = label.fontMetrics().horizontalAdvance(text or "M" * 8) + oui.theme(self).px("space.sm")
        label.setMinimumWidth(min(width, 240))     # elides past that, never squeezed away
        label.setFixedHeight(oui.theme(self).px("density.control_small"))   # centred on the search row
        self.addToolbarWidget(label)
        return label

    def addToolbarCommand(self, command: oui.Command | oui.Section, row: int = 0) -> None:
        """A tool's own Command at the toolbar's end, after Reload (an icon alone when it
        has one); ``row=1``: a button in the second row (a ``checked=`` Command is a
        toggle there)."""
        if row:
            commands = command.commands if isinstance(command, oui.Section) else [command]
            for cmd in commands:
                button = oui.Button(cmd, variant="ghost", size="sm")
                if cmd.checked is not None:
                    P.toggle_look(button)               # on: raised, like oui's own toggles
                self._row1_insert(button)
            return
        self.toolbar.setCommands([*self.toolbar.commands(), command])

    # --- names ---------------------------------------------------------------
    def toggle_in_drawer(self, items: list[GalleryItem]) -> None:
        """``items`` into the drawer, or out of it when they're all in already (Enter, Space
        and a double-click in the gallery); says which in the Log."""
        if self.drawer is None or not items:
            return
        names = (", ".join(self.title_of(it) for it in items[:5]) + ("…" if len(items) > 5 else ""))
        where = self.drawer.title.lower()
        missing = [it for it in items if not self.drawer.contains(it)]
        if missing:
            self.drawer.addItems(missing)
            names = (", ".join(self.title_of(it) for it in missing[:5]) + ("…" if len(missing) > 5 else ""))
            self.gallery.logMessage.emit(f"Added to the {where}: {names}")
        else:
            self.drawer.removeKeys(k for k in (self.drawer._key_of(it) for it in items) if k)
            self.gallery.logMessage.emit(f"Taken out of the {where}: {names}")

    def title_of(self, item: GalleryItem) -> str:
        """What ``item`` is called on its tile, its list row and in the drawer: the
        ``title``, with ``list_extras`` after it when ``unique_titles`` and another
        item shows the same title."""
        base = self._base_title(item)
        if not self._unique_titles:
            return base
        extras = self._extras(item, base)
        return " · ".join([base, *extras]) if extras else base

    def _extras(self, item: GalleryItem, base: str) -> list[str]:
        if self._name_counts is None:
            counts: dict[str, int] = {}
            for it in self.gallery.library:
                shown = self._base_title(it)
                counts[shown] = counts.get(shown, 0) + 1
            self._name_counts = counts
        shared = self._name_counts.get(base, 0) > 1
        return [str(x) for x in self._list_extras(item, shared) if x]

    def _title_column(self) -> oui.Column:
        return oui.Column("name", "Name", value=self.title_of, tooltip=lambda item: item.name)

    def _subtitle(self, item: GalleryItem) -> str:
        if self._list_extras is None or self._unique_titles:   # unique titles have them already
            return item.type_label
        extras = self._extras(item, self._base_title(item))
        return " · ".join([item.type_label, *extras]) if item.type_label else " · ".join(extras)

    def _names_changed(self, *args) -> None:
        self._name_counts = None

    def _list_icon(self, item: GalleryItem):
        media = self._media(item)
        if media is None or not media.poster:
            return None
        icon = self._icons.get(media.poster)
        if icon is None:
            icon = self._icons[media.poster] = QtGui.QIcon(media.poster)
        return icon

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

    def _follow_search(self, *args) -> None:
        if self._search_field is not None:
            P.follow_search(self._search_field)

    def tabbedPanes(self) -> list[TabbedPane]:
        """The panes under a title tab (the tiles', when they have one, the drawer, the
        preview, the categories)."""
        names = ("items_pane", "drawer_pane", "details_pane", "tree_pane")
        return [p for p in (getattr(self, n, None) for n in names) if isinstance(p, TabbedPane)]

    def _focus_moved(self, _old: QtWidgets.QWidget | None, new: QtWidgets.QWidget | None) -> None:
        """Show where the keyboard focus is: the pane holding it gets its tab outlined
        and a ring for a moment (oui draws focus on single widgets, not on panes)."""
        try:
            panes = self.tabbedPanes()
        except RuntimeError:                       # this browser's Qt side is gone
            return
        for pane in panes:
            try:
                pane.setFocused(new is not None and (new is pane or pane.isAncestorOf(new)))
            except RuntimeError:
                pass

    # --- folded panes ----------------------------------------------------
    def _side_shown(self) -> None:
        """The drawer and details column shows while either is open."""
        open_ = [n for n in ("drawer", "details") if n in self.folding.names() and not self.folding.isFolded(n)]
        self.side.setVisible(bool(open_))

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
            "view": self.viewMode(),
            "split": self.split.state(),
            "log": not self.log_pane.isCollapsed(),
            "folded": self.folding.folded(),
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
            if isinstance(state.get("folded"), list):
                for name in self.folding.names():
                    self.folding.setFolded(name, name in state["folded"])
            if self.drawer is not None and isinstance(state.get("side"), dict):
                self.side.setState(state["side"])
            if state.get("view") in ("grid", "list"):
                self.setViewMode(state["view"])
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

    A window can hold more galleries, as pages (``addPage``): a switch at the top picks
    the one shown (Ctrl+1, Ctrl+2, ...), and the footer follows it. Each page is a full
    gallery with its own sources, search, panes, drawer and state. ``gallery`` and
    ``browser`` stay the first page's::

        window = GalleryWindow(title="Megascans", page_title="Global Library")
        show = window.addPage("show", "Show Assets", browser={"drawer": False})
        show.gallery.add_source(ShowAssetsSource())
        window.setCurrentPage("show")

    Args:
        gallery: The Gallery shown; a new, empty one if None.
        title: The window's title.
        package: The rez package whose Help and settings the window uses.
        embedded: True inside a host's panel (``oui.dcc.<host>.dock``).
        docs_page: The page Help > Documentation (F1) opens in the package's docs, without
            ``.md``; empty opens its front page. ilp_gallery's own is
            ``user-guide/gallery-window``.
        docs_anchor: The heading on that page to scroll to.
        quit: A Quit command (Ctrl+Q, in a File menu) that closes the window: None for
            standalone only (never in a host, where Ctrl+Q is the host's).
        browser: Keyword arguments for the ``GalleryBrowser``.
        page_key: The first page's key, for ``addPage`` windows.
        page_title: The first page's name (default ``title``).
        page_label, page_color: The first page's label and colour on a two-page switch.
    """

    #: the page shown changed: its key
    pageChanged = QtCore.Signal(str)

    def __init__(
        self,
        gallery: Gallery | None = None,
        *,
        title: str = "Gallery",
        package: str = "ilp_gallery",
        embedded: bool = False,
        match_host_font: bool = False,
        docs_page: str = "",
        docs_anchor: str = "",
        quit: bool | None = None,
        browser: dict | None = None,
        page_key: str = "main",
        page_title: str = "",
        page_label: str | None = None,
        page_color: str | None = None,
        parent: QtWidgets.QWidget | None = None,
    ) -> None:
        super().__init__(title, package, embedded=embedded, docs_page=docs_page,
                         docs_anchor=docs_anchor, match_host_font=match_host_font, parent=parent)
        P.docs_with_resolve(self.help_menu)
        if quit is None:
            from ..drag import current_host
            quit = not embedded and current_host() == "standalone"
        self.quit_command: oui.Command | None = None
        if quit:
            self.quit_command = oui.Command("Quit", icon="UI_x", shortcut="Ctrl+Q", needs_rows=False,
                                            run=lambda items: self.close())
        self._title = title
        self._pages: list[tuple[str, str, GalleryBrowser]] = []    # (key, title, browser)
        self._window_titles: dict[str, str] = {}
        self._labels: dict[str, str] = {}                       # on the page switch
        self._colors: dict[str, str] = {}
        self._switches: dict[str, oui.ButtonGroup] = {}           # each page's own, in its toolbar
        self._page_commands: list[oui.Command] = []
        self._cycle_commands: list[oui.Command] = []
        self._file_menu: QtWidgets.QMenu | None = None
        self._stack = QtWidgets.QStackedWidget()
        self.setCentralWidget(self._stack)

        self._footer = oui.Footer()
        self.count = oui.Label("", variant="secondary")
        self._footer.row.addWidget(self.count)
        self._footer.row.addStretch(1)
        self.export_button: oui.Button | None = None
        self.setFooter(self._footer)

        self.browser = self.addPage(page_key, page_title or title, gallery, browser,
                                    label=page_label, color=page_color)
        self.gallery = self.browser.gallery

    # -- pages ---------------------------------------------------------------------
    def addPage(self, key: str, title: str, gallery: Gallery | None = None,
                browser: dict | None = None, window_title: str | None = None,
                label: str | None = None, color: str | None = None) -> GalleryBrowser:
        """Add a gallery to the window, shown when its page is picked. Returns its
        ``GalleryBrowser`` (its ``gallery`` is the API: sources, exporters, actions).

        ``window_title``: the window's title while it shows (default "<title> - <page>").
        ``label`` and ``color``: its name and oui colour token on the page switch
        (``PageSwitch``, with two pages: default the title in capitals, and
        ``action.primary`` / ``severity.ok``)."""
        if any(k == key for k, _t, _b in self._pages):
            raise ValueError(f"A page called {key!r} is already in the window.")
        self._labels[key] = label or title.upper()
        if color:
            self._colors[key] = color
        if gallery is None:
            gallery = Gallery(parent=self)
        page = GalleryBrowser(gallery, **(browser or {}))
        self._pages.append((key, title, page))
        if window_title:
            self._window_titles[key] = window_title
        self._stack.addWidget(page)
        rows = gallery.rows
        for signal in (rows.rowsChanged, rows.searchChanged, rows.filtersChanged):
            signal.connect(self._update_count)          # it reads the page shown, whichever changed
        gallery.commandsChanged.connect(self._update_export)
        self._build_switches()
        if len(self._pages) == 1:
            self._update_count()
            self._update_export()
        return page

    def pages(self) -> list[str]:
        """The pages' keys, in order."""
        return [k for k, _t, _b in self._pages]

    def page(self, key: str) -> GalleryBrowser:
        for k, _t, b in self._pages:
            if k == key:
                return b
        raise KeyError(key)

    def currentPage(self) -> str:
        i = self._stack.currentIndex()
        return self._pages[i][0] if 0 <= i < len(self._pages) else ""

    def currentBrowser(self) -> GalleryBrowser:
        return self._stack.currentWidget()

    def currentGallery(self) -> Gallery:
        return self._stack.currentWidget().gallery

    @property
    def page_switch(self):
        """The page switch in the toolbar of the page shown: a ``PageSwitch`` with two
        pages, an oui ``ButtonGroup`` with more, None with one."""
        return self._switches.get(self.currentPage())

    def _switch_index(self, switch) -> int:
        return switch.index() if isinstance(switch, PageSwitch) else switch.checked()

    def setCurrentPage(self, key: str | int) -> None:
        """Show the page ``key`` (or its index)."""
        i = key if isinstance(key, int) else self.pages().index(key)
        if not 0 <= i < len(self._pages) or i == self._stack.currentIndex():
            return
        self._stack.setCurrentIndex(i)
        for switch in self._switches.values():
            if isinstance(switch, PageSwitch):
                switch.setIndex(i, animate=switch is self._switches.get(self._pages[i][0]))
            elif switch.checked() != i:
                switch.setChecked(i)
        self._update_count()
        self._update_export()
        self._update_title()
        self._pages[i][2].setFocus()
        self.pageChanged.emit(self._pages[i][0])

    def nextPage(self, step: int = 1) -> None:
        """Show the next page (``step=-1``: the one before), round the end."""
        if len(self._pages) > 1:
            self.setCurrentPage((self._stack.currentIndex() + step) % len(self._pages))

    def setPageWindowTitle(self, key: str, text: str | None) -> None:
        """The window's title while page ``key`` shows (None: "<title> - <page>")."""
        if text:
            self._window_titles[key] = text
        else:
            self._window_titles.pop(key, None)
        self._update_title()

    def _update_title(self) -> None:
        if len(self._pages) < 2:
            self.setWindowTitle(self._title)
            return
        key = self.currentPage()
        page_title = dict((k, t) for k, t, _b in self._pages).get(key, "")
        self.setWindowTitle(self._window_titles.get(key) or f"{self._title} - {page_title}")

    def _page_tooltip(self, n: int, title: str) -> str:
        key = f"Ctrl+{n}" if n <= 9 else ""
        return (f"{title} ({key})" if key else title) + "\nCtrl+Tab: next gallery, Ctrl+Shift+Tab: back"

    def _switch_tooltips(self) -> list[str]:
        """A two-page switch's tooltip in each position: where you are, where a click goes."""
        (_k0, t0, _b0), (_k1, t1, _b1) = self._pages
        return [f"{t0}\nClick or Ctrl+Tab for {t1} (Ctrl+1, Ctrl+2)",
                f"{t1}\nClick or Ctrl+Tab for {t0} (Ctrl+1, Ctrl+2)"]

    def _build_switches(self) -> None:
        """The page switch, first in each page's toolbar (each page has its own; they
        show the same page): a ``PageSwitch`` with two pages, a row of exclusive oui
        buttons with more."""
        for key, switch in self._switches.items():
            self.page(key).removeToolbarLeading(switch)
            switch.deleteLater()
        self._switches = {}
        current = max(0, self._stack.currentIndex())
        if len(self._pages) == 2:
            labels = [self._labels[k] for k, _t, _b in self._pages]
            colors = [self._colors.get(k, d) for (k, _t, _b), d in zip(self._pages, DEFAULT_COLORS)]
            for key, _title, page in self._pages:
                switch = PageSwitch(labels, colors, self._switch_tooltips())
                switch.setIndex(current, animate=False)
                switch.indexChanged.connect(self.setCurrentPage)
                page.addToolbarLeading(switch)
                self._switches[key] = switch
        elif len(self._pages) > 2:
            for key, _title, page in self._pages:
                buttons = []
                for n, (_k, t, _b) in enumerate(self._pages, 1):
                    button = oui.Button(t, size="sm")
                    button.setToolTip(self._page_tooltip(n, t))
                    buttons.append(button)
                group = oui.ButtonGroup(*buttons, exclusive=True)
                group.setChecked(current)
                group.checkedChanged.connect(lambda i: self.setCurrentPage(i) if i >= 0 else None)
                page.addToolbarLeading(group)
                self._switches[key] = group
        self._update_shortcuts()
        self._update_title()

    def _update_shortcuts(self) -> None:
        """Ctrl+Tab / Ctrl+Shift+Tab and Ctrl+1, Ctrl+2... pick the pages (with two
        pages or more), in the File menu too; and Quit."""
        pages = len(self._pages) > 1
        self._page_commands = [
            oui.Command(t, shortcut=f"Ctrl+{n}", needs_rows=False,
                        tooltip=f"Show the {t} gallery.",
                        checked=lambda _items, k=k: self.currentPage() == k,
                        run=lambda _items, k=k: self.setCurrentPage(k))
            for n, (k, t, _b) in enumerate(self._pages[:9], 1)
        ] if pages else []
        self._cycle_commands = [
            oui.Command("Next Gallery", shortcut="Ctrl+Tab", needs_rows=False,
                        run=lambda _items: self.nextPage(1)),
            oui.Command("Previous Gallery", shortcut="Ctrl+Shift+Tab", needs_rows=False,
                        run=lambda _items: self.nextPage(-1)),
        ] if pages else []
        quit_ = [self.quit_command] if self.quit_command else []
        self.setShortcuts(quit_ + self._page_commands + self._cycle_commands)
        self._build_file_menu()

    def _build_file_menu(self) -> None:
        """File: the galleries (with two pages or more), then Quit (standalone)."""
        if self._file_menu is not None:
            self.menuBar().removeAction(self._file_menu.menuAction())
            self._file_menu.deleteLater()
            self._file_menu = None
        commands: list = []
        if self._page_commands:
            commands.append(oui.Section([*self._page_commands, *self._cycle_commands]))
        if self.quit_command:
            commands.append(oui.Section([self.quit_command]))
        if commands:
            self._file_menu = self.addMenu("&File", commands=commands)

    def _update_count(self, *args) -> None:
        if not self._pages:
            return
        rows = self.currentGallery().rows
        total = len(rows.rows())
        shown = rows.shownCount()
        if shown == total:
            self.count.setText(oui.plural(total, "item", none="No items"))
        else:
            self.count.setText(f"{shown:,} of {oui.plural(total, 'item')}")

    def _update_export(self) -> None:
        """The footer's button is the default exporter's Command."""
        if not self._pages:
            return
        gallery = self.currentGallery()
        command = gallery.export_command()
        if self.export_button is not None and getattr(self.export_button, "_ilp_command", None) is command:
            return
        if self.export_button is not None:
            self._footer.row.removeWidget(self.export_button)
            self.export_button.hide()                   # gone now, not at the next deferred delete
            self.export_button.deleteLater()
            self.export_button = None
        if command is not None:
            button = oui.Button(command, variant="primary", rows=gallery.rows)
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

