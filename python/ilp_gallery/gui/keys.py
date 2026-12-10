"""Keyboard moves between a browser's panes, and what Enter does in each.

Tab goes round the panes that are open, in this order: the gallery (tiles or list),
the drawer, the preview (details) and the categories; Shift+Tab goes back. A folded
or hidden pane is skipped. From the search box, Tab goes to the gallery.

Enter:

* gallery: Enter or Space adds the selected items to the drawer, or takes them out
  when they're all in it already: a toggle (no drawer: oui's own Enter, the default
  action or View)
* drawer: runs its button's command (Apply, Ingest…) on its enabled entries
* preview: runs the default exporter on the item it shows
* categories: goes to the gallery, showing the category picked

Delete or Backspace in the drawer takes out the selected entries and keeps the focus
there, on the entry that came after them.

Arrows: a list that takes the focus with nothing current starts on its first row (a
gallery of one item could not be reached by the arrows), and Right on a category with
nothing under it goes on to the gallery.

Double-click keeps oui's meaning everywhere (View, or the default action).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Callable

from PySide6 import QtCore, QtWidgets

if TYPE_CHECKING:
    from .browser import GalleryBrowser

_ENTER = (QtCore.Qt.Key.Key_Return, QtCore.Qt.Key.Key_Enter)
_PLAIN = (QtCore.Qt.KeyboardModifier.NoModifier, QtCore.Qt.KeyboardModifier.KeypadModifier)


def item_view(widget: QtWidgets.QWidget | None) -> QtWidgets.QAbstractItemView | None:
    """The Qt item view inside an oui Table / List / Grid (or the widget itself)."""
    if widget is None or isinstance(widget, QtWidgets.QAbstractItemView):
        return widget
    return widget.findChild(QtWidgets.QAbstractItemView)


_DELETE = (QtCore.Qt.Key.Key_Delete, QtCore.Qt.Key.Key_Backspace)
_ARROWS = (QtCore.Qt.Key.Key_Up, QtCore.Qt.Key.Key_Down, QtCore.Qt.Key.Key_Left, QtCore.Qt.Key.Key_Right)


def start_on_first(view: QtWidgets.QAbstractItemView) -> bool:
    """Make ``view``'s first row current (and selected) when it has none, or select the
    current row when nothing is selected; True if it did. Arrow keys move from the
    current row, so with none (or one row) they went nowhere."""
    model = view.model()
    if model is None or model.rowCount() == 0:
        return False
    current = view.currentIndex()
    if not current.isValid():
        view.setCurrentIndex(model.index(0, 0))
        return True
    selection = view.selectionModel()
    if selection is not None and not selection.isSelected(current) and not selection.hasSelection():
        # current but not selected (one item: the arrows have nowhere to go): select it
        selection.select(current, QtCore.QItemSelectionModel.SelectionFlag.ClearAndSelect
                         | QtCore.QItemSelectionModel.SelectionFlag.Rows)
        return True
    return False


class PaneKeys(QtCore.QObject):
    """Tab between a GalleryBrowser's panes and Enter in each (see the module)."""

    ORDER = ("gallery", "drawer", "details", "tree")

    def __init__(self, browser: "GalleryBrowser") -> None:
        super().__init__(browser)
        self.browser = browser
        self._watched: dict[QtWidgets.QWidget, str] = {}
        b = browser
        # each pane's item view, and the part around it, which takes the keys while the
        # view is hidden behind its "nothing here" page (an empty drawer)
        for part, name in ((b.grid, "gallery"), (b.list, "gallery"),
                           (b.drawer.table if b.drawer is not None else None, "drawer"),
                           (b.tree.table if b.tree is not None else None, "tree")):
            if part is not None:
                part.setFocusPolicy(QtCore.Qt.FocusPolicy.StrongFocus)
                self._watch(part, name)
                self._watch(item_view(part), name)
        self._watch(b.details, "details")
        if b._search_field is not None:
            self._watch(b._search_field, "search")

    def _watch(self, widget: QtWidgets.QWidget | None, name: str) -> None:
        if widget is not None:
            widget.installEventFilter(self)
            self._watched[widget] = name

    # -- the panes ----------------------------------------------------------
    def target(self, name: str) -> QtWidgets.QWidget | None:
        """The widget that takes the keys for pane ``name`` while it's open, else None."""
        b = self.browser
        folding = b.folding
        if name in ("drawer", "details", "tree") and name in folding.names() and folding.isFolded(name):
            return None
        part = {
            "gallery": lambda: b.views.currentWidget(),
            "drawer": lambda: b.drawer.table if b.drawer is not None else None,
            "details": lambda: b.details,
            "tree": lambda: b.tree.table if b.tree is not None else None,
        }[name]()
        if part is None or not part.isVisibleTo(b) or not part.isEnabled():
            return None
        view = item_view(part)
        return view if view is not None and view.isVisibleTo(b) else part

    def focus(self, name: str) -> bool:
        widget = self.target(name)
        if widget is None:
            return False
        widget.setFocus(QtCore.Qt.FocusReason.TabFocusReason)
        if isinstance(widget, QtWidgets.QAbstractItemView):
            start_on_first(widget)
        return True

    def step(self, current: str, forward: bool = True) -> bool:
        """Focus the next open pane after ``current`` (before, going back)."""
        order = list(self.ORDER) if forward else list(reversed(self.ORDER))
        start = order.index(current) if current in order else -1
        for i in range(1, len(order) + 1):
            if self.focus(order[(start + i) % len(order)]):
                return True
        return False

    # -- keys ---------------------------------------------------------------
    def eventFilter(self, watched: QtCore.QObject, event: QtCore.QEvent) -> bool:
        name = self._watched.get(watched)
        if name is None:
            return False
        kind = event.type()
        if kind not in (QtCore.QEvent.Type.KeyPress, QtCore.QEvent.Type.ShortcutOverride):
            return False
        key, mods = event.key(), event.modifiers()
        if kind == QtCore.QEvent.Type.KeyPress and key in _ARROWS and isinstance(watched, QtWidgets.QAbstractItemView):
            if start_on_first(watched):
                return True                     # the first arrow lands on the first row
            if (name == "tree" and key == QtCore.Qt.Key.Key_Right
                    and not watched.model().hasChildren(watched.currentIndex())):
                return self.focus("gallery")    # nothing to open here: on to the gallery
            return False
        tab = key == QtCore.Qt.Key.Key_Tab and mods == QtCore.Qt.KeyboardModifier.NoModifier
        backtab = key == QtCore.Qt.Key.Key_Backtab
        enter = key in _ENTER and mods in _PLAIN
        if name == "gallery" and key == QtCore.Qt.Key.Key_Space and mods in _PLAIN:
            enter = True                         # Space toggles in the drawer as Enter does
        if name == "drawer" and key in _DELETE and mods in _PLAIN and self.browser.drawer is not None:
            if kind == QtCore.QEvent.Type.ShortcutOverride:
                event.accept()                   # here, not the drawer's own Delete shortcut
                return True
            return self._remove_selected(watched)
        if not (tab or backtab or enter):
            return False
        action = self._action(name, tab, backtab, enter)
        if action is None:
            return False
        if kind == QtCore.QEvent.Type.ShortcutOverride:
            event.accept()                      # the key comes here, not to a shortcut
            return True
        action()
        return True

    def _action(self, name: str, tab: bool, backtab: bool, enter: bool) -> Callable[[], None] | None:
        b = self.browser
        if name == "search":
            if tab and self.target("gallery") is not None:
                return lambda: self.focus("gallery")
            return None
        if tab or backtab:
            return lambda: self.step(name, forward=tab)
        if name == "gallery" and b.drawer is not None:
            return self._toggle_selected
        if name == "drawer":
            cmd = b.drawer._run_command
            if cmd is not None and cmd.state([]).enabled:
                return lambda: cmd.trigger([], near=b.drawer)
            return None
        if name == "details":
            item = b.details.item()
            cmd = b.gallery.export_command()
            if item is not None and cmd is not None and cmd.state([item]).enabled:
                return lambda: cmd.trigger([item], near=b.details)
            return None
        if name == "tree":
            return lambda: self.focus("gallery")
        return None

    def _toggle_selected(self) -> None:
        """Enter / Space in the gallery: the selection into the drawer, or out of it when
        it's all in already."""
        b = self.browser
        selected = b.gallery.selected_items()
        if not selected:
            return
        names = lambda items: (", ".join(b.title_of(it) for it in items[:5])  # noqa: E731
                               + ("…" if len(items) > 5 else ""))
        missing = [it for it in selected if not b.drawer.contains(it)]
        where = b.drawer.title.lower()
        if missing:
            b.drawer.addItems(missing)
            b.gallery.logMessage.emit(f"Added to the {where}: {names(missing)}")
        else:
            b.drawer.removeKeys(k for k in (b.drawer._key_of(it) for it in selected) if k)
            b.gallery.logMessage.emit(f"Taken out of the {where}: {names(selected)}")

    def _remove_selected(self, view: QtWidgets.QWidget) -> bool:
        """Delete / Backspace in the drawer: out with the selected entries; the focus stays,
        on the entry after them (or the last)."""
        drawer = self.browser.drawer
        keys = drawer.keys()
        chosen = [r["key"] for r in drawer.rows.selected() if r["key"] in keys]
        if not chosen:
            return False
        first = min(keys.index(k) for k in chosen)
        drawer.removeKeys(chosen)
        left = drawer.keys()
        view = item_view(drawer.table)
        if left and view is not None:
            row = min(first, len(left) - 1)
            QtCore.QTimer.singleShot(0, lambda: self._land(view, row))
        else:
            drawer.table.setFocus(QtCore.Qt.FocusReason.OtherFocusReason)
        return True

    def _land(self, view: QtWidgets.QAbstractItemView, row: int) -> None:
        """Make ``row`` of ``view`` current and selected, and focus it."""
        model = view.model()
        if model is None or row >= model.rowCount():
            return
        index = model.index(row, 0)
        view.setFocus(QtCore.Qt.FocusReason.OtherFocusReason)
        view.setCurrentIndex(index)
        view.selectionModel().select(index, QtCore.QItemSelectionModel.SelectionFlag.ClearAndSelect
                                     | QtCore.QItemSelectionModel.SelectionFlag.Rows)
