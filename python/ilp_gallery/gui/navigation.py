"""The category tree: All, pinned groups, Collections and categories, as an oui tree.

Picking a node filters the gallery through an ordinary oui filter: a hidden
``Category`` column of the gallery's FilterState. So it shows in the toolbar's
Filters count and popover like any filter ("Category · include any of Rock ›
Cliff"), and Clear all there puts the tree back on All.

Nodes, top to bottom:

* **All**: no filter.
* **Pinned groups**, from ``Gallery.set_pinned``: Favourites, the drawer's items.
* **Collections**, each collection's own hierarchy (``metadata["collections"]``).
* **Categories**, from ``category_paths`` or ``categories`` (``core.categories``).

Each node's count is how many items it holds that match the search text.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Iterable

import oui
from oui.filters import ColumnBuilder, MultiColumn
from PySide6 import QtCore, QtWidgets

from ..core.categories import _TOP_ORDER, display_name, item_paths
from ..core.item import GalleryItem

if TYPE_CHECKING:
    from .gallery import Gallery

SEP = " › "
ALL = ""
COLLECTIONS_LABEL = "Collections"


# ------------------------------------------------------------------ keys
def category_keys(item: GalleryItem) -> list[str]:
    """``item``'s category nodes, every level: "Surfaces", "Surfaces › Rock", ..."""
    keys: list[str] = []
    for path in item_paths(item):
        names = [display_name(seg, d) for d, seg in enumerate(path)]
        keys += [SEP.join(names[:d]) for d in range(1, len(names) + 1)]
    return keys


def collection_keys(item: GalleryItem) -> list[str]:
    """``item``'s collection nodes: "Collections", "Collections › Packs", ..."""
    keys: list[str] = []
    for coll in item.collections:
        path = [COLLECTIONS_LABEL, *coll]
        keys += [SEP.join(path[:d]) for d in range(1, len(path) + 1)]
    return keys


def node_keys(item: GalleryItem) -> tuple[str, ...]:
    """``item``'s collection and category nodes, worked out once per item: every
    filter pass and tree count asks for them (tens of thousands of items)."""
    m = item.metadata
    stamp = (id(m.get("category_paths")), id(m.get("collections")), tuple(item.categories))
    cached = item.__dict__.get("_ilp_node_keys")
    if cached is not None and cached[0] == stamp:
        return cached[1]
    keys = tuple(dict.fromkeys(collection_keys(item) + category_keys(item)))
    item.__dict__["_ilp_node_keys"] = (stamp, keys)
    return keys


def nav_column(gallery: "Gallery") -> MultiColumn:
    """The hidden filter column the tree sets: an item's every node key."""

    def keys(item: GalleryItem) -> tuple[str, ...]:
        pinned = gallery.pinned_keys(item)
        nodes = node_keys(item)
        return tuple(dict.fromkeys(pinned + list(nodes))) if pinned else nodes

    return ColumnBuilder(GalleryItem).multi_option(
        "category_tree", accessor=keys, label="Category", hidden=True
    ).build()


# ------------------------------------------------------------------ tree
class CategoryTree(QtWidgets.QWidget):
    """The gallery's category tree, in an oui Table.

    Args:
        gallery: The Gallery it filters; its Rows must have a FilterState holding
            ``gallery.nav_column`` (``GalleryBrowser`` does that).
        all_label: The top node's label.
    """

    nodePicked = QtCore.Signal(str)        # "" for All

    def __init__(self, gallery: "Gallery", *, all_label: str = "All", parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self.gallery = gallery
        self.all_label = all_label
        self.rows = oui.Rows(key="key", parent_key="parent", parent=self)
        self.table = oui.Table(
            self.rows,
            [
                oui.Column("label", "Category", icon=self._icon, style=self._style,
                           tooltip=lambda node: node["key"] or self.all_label),
                oui.Column("count", "", align="right", value=lambda node: f"{node['count']:,}"),
            ],
            sortable=False,
        )
        lay = QtWidgets.QVBoxLayout(self)
        oui.space(self, lay, margins=0, spacing=0)
        lay.addWidget(self.table)

        self._syncing = False
        self._pending_expanded: set[str] = set()
        self._rebuild = QtCore.QTimer(self, singleShot=True, interval=80)
        self._rebuild.timeout.connect(self.refresh)
        self._recount = QtCore.QTimer(self, singleShot=True, interval=120)
        self._recount.timeout.connect(self.recount)
        g = gallery.rows
        g.rowsChanged.connect(self._rows_changed)
        g.searchChanged.connect(self._recount.start)
        g.filtersChanged.connect(self._filters_changed)
        gallery.pinnedChanged.connect(self._rebuild.start)
        gallery.sourceLoaded.connect(self._rebuild.start)      # a node held while loading
        gallery.sourceFailed.connect(self._rebuild.start)
        self.rows.currentChanged.connect(self._picked)
        self.refresh()

    def _rows_changed(self, *args) -> None:
        """Rebuild soon; while items stream in, every half second at most (each
        rebuild goes over every item)."""
        if self.gallery.is_loading():
            if not self._rebuild.isActive():
                self._rebuild.start(500)
        else:
            self._rebuild.start(80)

    # -- looks -----------------------------------------------------------
    def _icon(self, node: dict) -> str | None:
        return node.get("icon")

    def _style(self, node: dict) -> Any:
        return "strong" if node.get("kind") == "all" else None

    # -- building --------------------------------------------------------
    def nodes(self) -> list[dict]:
        """The tree's nodes, in order, with their counts for the current search."""
        items = list(self.gallery.rows.rows())
        counts = self._counts(items)
        nodes = [{"key": ALL, "parent": None, "label": self.all_label, "kind": "all",
                  "icon": "UI_grid", "count": counts.get(ALL, 0)}]
        for label, icon in self.gallery.pinned_groups():
            nodes.append({"key": label, "parent": None, "label": label, "kind": "pinned",
                          "icon": icon, "count": counts.get(label, 0)})

        colls: set[str] = set()
        cats: dict[str, tuple] = {}
        seen: set[tuple] = set()                   # items share paths: each worked out once
        for it in items:
            colls.update(k for k in node_keys(it) if k == COLLECTIONS_LABEL
                         or k.startswith(COLLECTIONS_LABEL + SEP))
            for path in item_paths(it):
                if tuple(path) in seen:
                    continue
                seen.add(tuple(path))
                names = [display_name(seg, d) for d, seg in enumerate(path)]
                for d in range(1, len(names) + 1):
                    key = SEP.join(names[:d])
                    order = _TOP_ORDER.get(path[0], 999) if d == 1 else 0
                    cats.setdefault(key, (d, order, [n.lower() for n in names[:d]]))

        for key in sorted(colls, key=lambda k: (k.count(SEP), k.lower())):
            parent = None if SEP not in key else key.rsplit(SEP, 1)[0]
            nodes.append({"key": key, "parent": parent, "label": key.rsplit(SEP, 1)[-1],
                          "kind": "collections" if parent is None else "collection",
                          "icon": "UI_layers" if parent is None else None, "count": counts.get(key, 0)})
        for key, (_d, order, lower) in sorted(cats.items(), key=lambda kv: (kv[1][1], kv[1][2])):
            parent = None if SEP not in key else key.rsplit(SEP, 1)[0]
            nodes.append({"key": key, "parent": parent, "label": key.rsplit(SEP, 1)[-1],
                          "kind": "category", "icon": "UI_folder" if parent is None else None,
                          "count": counts.get(key, 0)})
        return nodes

    def _counts(self, items: Iterable[GalleryItem]) -> dict[str, int]:
        text = self.gallery.query()
        rule = self.gallery.search_rule
        column = self.gallery.nav_column
        counts: dict[str, int] = {}
        total = 0
        for it in items:
            if text and not rule(it, text):
                continue
            total += 1
            for key in column.accessor(it):
                counts[key] = counts.get(key, 0) + 1
        counts[ALL] = total
        return counts

    def refresh(self) -> None:
        """Rebuild the nodes, keeping the picked node and what was expanded.

        The picked node is the gallery's: a node restored before its items loaded
        stays picked (showing nothing) while the gallery loads or has nothing yet, and
        is shown once it appears; once items are loaded, a node that isn't there goes
        back to All."""
        picked = self.gallery.navigation() or ALL
        expanded = set(self.expanded()) | self._pending_expanded
        self._syncing = True
        try:
            self.rows.setRows(self.nodes())
            keep = [k for k in expanded if self._has(k)]
            self._pending_expanded = {k for k in expanded if not self._has(k)}
            if keep:
                self.rows.setExpanded(keep, True)
            self._select(picked if self._has(picked) else ALL)
        finally:
            self._syncing = False
        if picked and not self._has(picked) and not self.gallery.is_loading() and len(self.gallery.library):
            self.gallery.navigate(None)         # its node is gone: back to All (none yet: held)

    def expanded(self) -> list[str]:
        """The keys of the open branches (oui's ``Rows.expanded()`` gives the rows)."""
        return [r["key"] if isinstance(r, dict) else r for r in self.rows.expanded()]

    def expand(self, keys: Iterable[str]) -> None:
        """Open these branches, now or as soon as they appear."""
        keys = set(keys)
        now = [k for k in keys if self._has(k)]
        self._pending_expanded |= keys - set(now)
        if now:
            self.rows.setExpanded(now, True)

    def recount(self) -> None:
        """New counts for the current search, the nodes kept."""
        counts = self._counts(self.gallery.rows.rows())
        changed = [dict(n, count=counts.get(n["key"], 0)) for n in self.rows.rows()
                   if n["count"] != counts.get(n["key"], 0)]
        if changed:
            self.rows.update(changed)

    # -- picking ---------------------------------------------------------
    def current(self) -> str:
        node = self.rows.current()
        return node["key"] if node else ALL

    def pick(self, key: str | None) -> None:
        """Pick a node (None or "" for All): the gallery shows its items."""
        key = key or ALL
        if not self._has(key) and self._rebuild.isActive():
            self._rebuild.stop()               # items just changed: build the nodes now
            self.refresh()
        if not self._has(key):
            key = ALL
        self._select(key)
        self.gallery.navigate(key or None)

    def _has(self, key: str) -> bool:
        try:
            self.rows.row(key)
        except KeyError:
            return False
        return True

    def _select(self, key: str) -> None:
        self.rows.select([key])
        self.rows.setCurrent(key)
        parents = []
        parent = key.rsplit(SEP, 1)[0] if SEP in key else None
        while parent and self._has(parent):
            parents.append(parent)
            parent = parent.rsplit(SEP, 1)[0] if SEP in parent else None
        if parents:
            self.rows.setExpanded(parents, True)

    def _picked(self, *args) -> None:
        if self._syncing:
            return
        key = self.current()
        self.gallery.navigate(key or None)
        self.nodePicked.emit(key)

    def _filters_changed(self, *args) -> None:
        """Clear all, or the clause removed in the Filters popover: back to All."""
        key = self.gallery.navigation() or ALL
        if key != self.current():
            self._syncing = True
            try:
                self._select(key if self._has(key) else ALL)
            finally:
                self._syncing = False
        self._recount.start()
