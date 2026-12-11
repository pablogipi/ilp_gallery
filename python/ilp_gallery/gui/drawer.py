"""The drawer: a list of chosen items beside the gallery, on oui.

For batch work (the Megascans ingest list) or a host node's own list (a motion
clips SOP's clips). Entries are kept by one record field, ``key`` (``"name"`` by
default), so a newly published version stays the same entry; see
``ilp_gallery.core.drawer`` for entries and their states.

It is an oui ``Table`` with a check box per entry (enabled or not), built from
oui's parts:

* an entry whose library item has another path is **outdated**: oui's warning
  tone and glyph, and Update all at the top;
* an entry not in the library is **missing**: faint, kept;
* the host's current entry (``setCurrentKey``) is bold.

Items come in by Add to drawer in the gallery's menu, or by dragging tiles onto
it. Remove (Delete), Move up / down (Alt+Up / Alt+Down), Enable / Disable, Update
to latest, Show in gallery and the tool's own actions are oui Commands in its
row menu.

``entriesChanged`` is emitted only for edits made in its UI, never for
``setEntries``, so a host syncs both ways without loops::

    drawer.entriesChanged.connect(lambda entries: write_to_node(entries))
    drawer.setEntries(read_from_node())          # silent
"""

from __future__ import annotations

import json
import os
from dataclasses import replace
from typing import TYPE_CHECKING, Callable, Iterable

import oui
from PySide6 import QtCore, QtGui, QtWidgets

from ..core.drawer import (
    STATE_MISSING, STATE_OUTDATED, DrawerEntry, as_entry, build_key_index, entry_state, library_path,
)
from ..core.item import GalleryItem
from ..drag import MIME_ITEMS

if TYPE_CHECKING:
    from .gallery import Gallery

EntriesCallback = Callable[[list[DrawerEntry]], object]


class Drawer(QtWidgets.QWidget):
    """A gallery's drawer.

    Args:
        gallery: The Gallery its entries come from and are checked against.
        key: The record field that identifies an entry ("name", or "id").
        path_key: The field kept as an entry's path ("path", or "json").
        title: Its heading ("Clips", "Ingest list").
        label: An entry's shown name, from its item; the item's name by default.
            The full key stays in the tooltip.
        pinned: The label of its group in the category tree; None for none.

    Attributes:
        entriesChanged: Entries after an edit in the drawer's UI.
        currentChanged: The library item of the entry clicked, or None.
        showRequested: Show this item in the gallery.
    """

    headingChanged = QtCore.Signal(str)     # "Clips: 3", for a pane tab showing it

    entriesChanged = QtCore.Signal(list)
    currentChanged = QtCore.Signal(object)
    showRequested = QtCore.Signal(object)

    def __init__(
        self,
        gallery: "Gallery",
        *,
        key: str = "name",
        path_key: str = "path",
        title: str = "Drawer",
        label: Callable[[GalleryItem], str] | None = None,
        pinned: str | None = "Assigned",
        parent: QtWidgets.QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.gallery = gallery
        self.key = key
        self.path_key = path_key
        self.title = title
        self.pinned = pinned
        self.entry_factory: Callable[[GalleryItem], DrawerEntry | None] | None = None
        self.viewer: EntriesCallback | None = None
        self._label = label or (lambda item: item.name)
        self._entries: list[DrawerEntry] = []
        self._current_key: str | None = None
        self._index: dict[str, GalleryItem] = {}
        self._icons: dict[str, QtGui.QIcon] = {}
        self._actions: list[oui.Command] = []
        self._run_command: oui.Command | None = None
        self._syncing = False
        self._dropping = False

        self.rows = oui.Rows(key="key", checkable=lambda row: True, parent=self)
        self._make_commands()
        self.table = oui.Table(
            self.rows,
            [oui.Column("label", "Name", icon=self._icon, style=self._style,
                        variant=self._variant, tooltip=self._tooltip)],
            checkable=True,
            sortable=False,
            empty=oui.Empty("Nothing here yet", icon="UI_plus",
                            text="Drag items here, or use Add to drawer."),
            menu=self._menu,
            activate=self.show_command,
            shortcuts=[self.remove_command, self.up_command, self.down_command],
        )

        self.heading = oui.Label(title, variant="strong")
        self.status = oui.Label("", variant="secondary")
        self.update_button = oui.Button(self.update_all_command, variant="ghost", size="sm")
        head = QtWidgets.QHBoxLayout()
        oui.space(self, head, margins=0, spacing="sm")
        head.addWidget(self.heading)
        head.addWidget(self.status, 1)
        head.addWidget(self.update_button)

        self.buttons = QtWidgets.QHBoxLayout()
        oui.space(self, self.buttons, margins=0, spacing="sm")
        self.buttons.addWidget(oui.Button(self.remove_command, size="sm", rows=self.rows))
        self.buttons.addWidget(oui.Button(self.clear_command, size="sm", rows=self.rows))
        self.buttons.addStretch(1)
        self.run_button: oui.Button | None = None

        lay = QtWidgets.QVBoxLayout(self)
        oui.space(self, lay, margins=0, spacing="sm")
        lay.addLayout(head)
        lay.addWidget(self.table, 1)
        lay.addLayout(self.buttons)
        self.setAcceptDrops(True)
        self._ring = _DropRing(self)

        self.rows.checkedChanged.connect(self._checks_changed)
        self.rows.currentChanged.connect(self._current_changed)
        gallery.rows.rowsChanged.connect(self.refresh)
        gallery.media_cache.changed.connect(self.rows.refresh)
        self.refresh()

    # ================================================================ entries
    def entries(self) -> list[DrawerEntry]:
        return list(self._entries)

    def keys(self) -> list[str]:
        return [e.key for e in self._entries]

    def setEntries(self, entries: Iterable, emit: bool = False) -> None:
        """Replace the entries: DrawerEntry, dicts, ``(key, path, enabled)`` tuples or
        bare keys. Silent unless ``emit``. A repeated key keeps the first."""
        seen: set[str] = set()
        out = []
        for e in map(as_entry, entries):
            if e.key and e.key not in seen:
                seen.add(e.key)
                out.append(e)
        self._set(out, emit=emit)

    def item(self, key: str) -> GalleryItem | None:
        """The library item an entry stands for, or None when it is missing."""
        return self._index.get(key)

    def items(self, enabled_only: bool = False) -> list[GalleryItem]:
        """The library items of the entries (missing ones left out), in drawer order."""
        out = []
        for e in self._entries:
            if enabled_only and not e.enabled:
                continue
            it = self._index.get(e.key)
            if it is not None:
                out.append(it)
        return out

    def state(self, entry: DrawerEntry | str) -> str:
        entry = self._entry(entry) if isinstance(entry, str) else entry
        return entry_state(entry, self._index.get(entry.key), self.path_key)

    def states(self) -> dict[str, str]:
        return {e.key: self.state(e) for e in self._entries}

    def contains(self, item: GalleryItem) -> bool:
        key = self._key_of(item)
        return key is not None and key in set(self.keys())

    def enabledFor(self, item: GalleryItem) -> bool:
        """``item`` is in the drawer and enabled."""
        key = self._key_of(item)
        return any(e.key == key and e.enabled for e in self._entries)

    def makeEntry(self, item: GalleryItem) -> DrawerEntry | None:
        """The entry for ``item`` (``entry_factory`` if set); None when it can't be added."""
        if self.entry_factory is not None:
            e = self.entry_factory(item)
            return as_entry(e) if e is not None else None
        key = self._key_of(item)
        if key is None:
            return None
        return DrawerEntry(key, library_path(item, self.path_key), True)

    # ================================================================ edits
    def addItems(self, items: Iterable[GalleryItem]) -> int:
        """Add items at the end, enabled, with their current path. Returns how many."""
        known = set(self.keys())
        added, keyless, skipped = [], [], 0
        for it in items:
            e = self.makeEntry(it)
            if e is None:
                keyless.append(it.name)
            elif e.key in known:
                skipped += 1
            else:
                known.add(e.key)
                added.append(e)
        if keyless:
            self._log(f"Not added (no {self.key!r} value): {', '.join(keyless)}")
        if skipped:
            self._log(f"{skipped} already in the {self.title.lower()}")
        if added:
            self._set(self._entries + added, emit=True)
        return len(added)

    def removeKeys(self, keys: Iterable[str]) -> None:
        drop = set(keys)
        if drop & set(self.keys()):
            self._set([e for e in self._entries if e.key not in drop], emit=True)

    def clear(self) -> None:
        if self._entries:
            self._set([], emit=True)

    def setEnabledKeys(self, keys: Iterable[str], enabled: bool) -> None:
        keys = set(keys)
        out = [replace(e, enabled=enabled) if e.key in keys and e.enabled != enabled else e
               for e in self._entries]
        if out != self._entries:
            self._set(out, emit=True)

    def move(self, keys: Iterable[str], step: int) -> None:
        """Move entries up (negative ``step``) or down, keeping their order."""
        keys = set(keys)
        order = list(self._entries)
        idx = [i for i, e in enumerate(order) if e.key in keys]
        if not idx:
            return
        if step < 0 and idx[0] == 0 or step > 0 and idx[-1] == len(order) - 1:
            return
        for i in (idx if step < 0 else reversed(idx)):
            j = i + (1 if step > 0 else -1)
            order[i], order[j] = order[j], order[i]
        self._set(order, emit=True)
        self.rows.select(list(keys))

    def updateToLatest(self, keys: Iterable[str] | None = None) -> int:
        """Point outdated entries (all, or ``keys``) at the library's current path."""
        keys = set(keys) if keys is not None else None
        out, n = [], 0
        for e in self._entries:
            item = self._index.get(e.key)
            if (keys is None or e.key in keys) and entry_state(e, item, self.path_key) == STATE_OUTDATED:
                e = replace(e, path=library_path(item, self.path_key))
                n += 1
            out.append(e)
        if n:
            self._set(out, emit=True)
            self._log(f"Updated {n} entr{'y' if n == 1 else 'ies'} to the latest version")
        return n

    # ================================================================ host
    def setCurrentKey(self, key: str | None) -> None:
        """Mark the host's current entry (bold); None clears it. Not an edit."""
        if key != self._current_key:
            self._current_key = key
            self.rows.refresh()

    def currentKey(self) -> str | None:
        return self._current_key

    def addAction(self, label: str, callback: EntriesCallback, single: bool = False,
                  icon: str | None = None) -> oui.Command:
        """A Command at the top of the rows' menu: ``callback(entries)`` with the
        selected entries in drawer order. ``single``: only for one entry."""
        def enabled(rows):
            if single and len(rows) != 1:
                return oui.Off("Select one entry")
            return bool(rows)

        cmd = oui.Command(label, run=lambda rows: callback(self._entries_of(rows)),
                          enabled=enabled, icon=icon)
        self._actions.append(cmd)
        return cmd

    def setRunCommand(self, command: oui.Command | None) -> None:
        """The primary button at the drawer's foot, e.g. the default exporter run on the
        enabled entries; None for no button."""
        if self.run_button is not None:
            self.buttons.removeWidget(self.run_button)
            self.run_button.hide()                 # out of the layout it'd sit over the drawer till deleted
            self.run_button.deleteLater()
            self.run_button = None
        self._run_command = command
        if command is not None:
            self.run_button = oui.Button(command, variant="primary", size="sm")
            self.buttons.addWidget(self.run_button)

    # ================================================================ commands
    def _make_commands(self) -> None:
        self.remove_command = oui.Command("Remove", icon="UI_trash", shortcut="Delete",
                                          run=lambda rows: self.removeKeys(r["key"] for r in rows))
        self.clear_command = oui.Command("Clear", needs_rows=False, run=lambda rows: self.clear(),
                                         enabled=lambda rows: bool(self._entries) or oui.Off("Nothing to clear"))
        self.toggle_command = oui.Command(
            lambda rows: "Disable" if rows and all(r["entry"].enabled for r in rows) else "Enable",
            run=lambda rows: self.setEnabledKeys([r["key"] for r in rows],
                                                 not all(r["entry"].enabled for r in rows)))
        self.update_command = oui.Command(
            "Update to latest",
            visible=lambda rows: any(r["state"] == STATE_OUTDATED for r in rows),
            run=lambda rows: self.updateToLatest(r["key"] for r in rows))
        self.update_all_command = oui.Command(
            "Update all", needs_rows=False, tooltip="Point every outdated entry at the library's current version",
            visible=lambda rows: STATE_OUTDATED in self.states().values(),
            run=lambda rows: self.updateToLatest(None))
        self.up_command = oui.Command("Move up", icon="UI_chevron_up", shortcut="Alt+Up",
                                      run=lambda rows: self.move([r["key"] for r in rows], -1))
        self.down_command = oui.Command("Move down", icon="UI_chevron_down", shortcut="Alt+Down",
                                        run=lambda rows: self.move([r["key"] for r in rows], 1))
        self.show_command = oui.Command(
            "Show in gallery", icon="UI_search",
            enabled=lambda rows: (len(rows) == 1 and rows[0]["item"] is not None)
            or oui.Off("Not in the library"),
            run=lambda rows: self._activate(rows))

    def _menu(self, target=None) -> list:
        first = list(self._actions)
        if self.viewer is not None:
            first.append(oui.Command(lambda rows: f"View ({len(rows)})" if len(rows) > 1 else "View",
                                     run=lambda rows: self.viewer(self._entries_of(rows))))
        sections = [oui.Section(first)] if first else []
        sections.append(oui.Section([self.show_command, self.toggle_command, self.update_command]))
        sections.append(oui.Section([self.up_command, self.down_command]))
        sections.append(oui.Section([self.remove_command]))
        return sections

    def _activate(self, rows) -> None:
        """Double-click: View when a viewer is set, else show the item in the gallery."""
        if self.viewer is not None:
            self.viewer(self._entries_of(rows))
        elif rows and rows[0]["item"] is not None:
            self.showRequested.emit(rows[0]["item"])

    # ================================================================ looks
    def _icon(self, row: dict):
        item = row["item"]
        if item is None:
            return None
        media = self.gallery.media_cache.media(item)
        if media is None or not media.poster:
            return None
        icon = self._icons.get(media.poster)
        if icon is None and os.path.exists(media.poster):
            icon = self._icons[media.poster] = QtGui.QIcon(media.poster)
        return icon

    def _style(self, row: dict):
        if row["key"] == self._current_key:
            return "strong"
        return "faint" if row["state"] == STATE_MISSING else None

    def _variant(self, row: dict):
        return "warning" if row["state"] == STATE_OUTDATED else None

    def _tooltip(self, row: dict) -> str:
        e: DrawerEntry = row["entry"]
        lines = [e.key]
        if row["state"] == STATE_OUTDATED:
            lines.append("A newer version is in the library: Update to latest")
        elif row["state"] == STATE_MISSING:
            lines.append(f"Not in the library ({self.key} {e.key!r})")
        if not e.enabled:
            lines.append("Disabled")
        if e.key == self._current_key:
            lines.append("Current")
        return "\n".join(lines)

    # ================================================================ internals
    def _key_of(self, item: GalleryItem) -> str | None:
        try:
            k = item.value(self.key)
        except KeyError:
            return None
        return None if k in (None, "") else str(k)

    def _entry(self, key: str) -> DrawerEntry:
        return next(e for e in self._entries if e.key == key)

    def _entries_of(self, rows) -> list[DrawerEntry]:
        keys = {r["key"] for r in rows}
        return [e for e in self._entries if e.key in keys]

    def _log(self, text: str) -> None:
        self.gallery.logMessage.emit(text)

    def _set(self, entries: list[DrawerEntry], *, emit: bool) -> None:
        self._entries = list(entries)
        self._show()
        if emit:
            self.entriesChanged.emit(self.entries())

    def refresh(self) -> None:
        """Check every entry against the library again (after it loaded or changed)."""
        self._index, _dupes = build_key_index(self.gallery.rows.rows(), self.key)
        self._show()

    def _show(self) -> None:
        """Put the entries in the table, with their states, checks and the counts."""
        rows = []
        outdated = missing = enabled = 0
        for e in self._entries:
            item = self._index.get(e.key)
            state = entry_state(e, item, self.path_key)
            outdated += state == STATE_OUTDATED
            missing += state == STATE_MISSING
            enabled += e.enabled
            rows.append({"key": e.key, "label": self._label(item) if item is not None else e.key,
                         "entry": e, "item": item, "state": state})
        self._syncing = True
        try:
            self.rows.setRows(rows)
            on = [e.key for e in self._entries if e.enabled]
            off = [e.key for e in self._entries if not e.enabled]
            if on:
                self.rows.setChecked(on, True)
            if off:
                self.rows.setChecked(off, False)
        finally:
            self._syncing = False
        n = len(self._entries)
        self.heading.setText(f"{self.title}: {n}" + (f"  ({enabled} enabled)" if enabled != n else ""))
        self.headingChanged.emit(self.heading.text())
        status = [f"{outdated} outdated"] * bool(outdated) + [f"{missing} missing"] * bool(missing)
        self.status.setText("  ·  ".join(status))
        self.update_button.setVisible(outdated > 0)
        if self.pinned:
            members = {it.id for k, it in self._index.items() if k in set(self.keys())}
            self.gallery.set_pinned(self.pinned, members, icon="UI_circle_check", order=0)
        self.gallery.rows.refresh()           # the tiles' in-drawer badges
        for cmd in (self._run_command, self.update_all_command, self.clear_command):
            if cmd is not None:
                cmd.refresh()                     # titles and states that read the entries

    def _checks_changed(self, *args) -> None:
        if self._syncing:
            return
        keys = {r["key"] if isinstance(r, dict) else r for r in self.rows.checked()}
        out = [replace(e, enabled=e.key in keys) if (e.key in keys) != e.enabled else e for e in self._entries]
        if out != self._entries:
            self._set(out, emit=True)

    def _current_changed(self, *args) -> None:
        row = self.rows.current()
        self.currentChanged.emit(row["item"] if row else None)

    # ================================================================ drops
    def _records(self, md: QtCore.QMimeData) -> list[dict]:
        try:
            data = json.loads(bytes(md.data(MIME_ITEMS)).decode() or "[]")
        except (ValueError, UnicodeDecodeError):
            return []
        return [r for r in data if isinstance(r, dict)]

    def _show_ring(self, on: bool) -> None:
        self._dropping = on
        self._ring.setGeometry(self.rect())
        self._ring.setVisible(on)
        if on:
            self._ring.raise_()

    def dragEnterEvent(self, e: QtGui.QDragEnterEvent) -> None:
        if e.mimeData().hasFormat(MIME_ITEMS):
            self._show_ring(True)
            e.acceptProposedAction()
        else:
            e.ignore()

    def dragMoveEvent(self, e: QtGui.QDragMoveEvent) -> None:
        if e.mimeData().hasFormat(MIME_ITEMS):
            e.acceptProposedAction()

    def dragLeaveEvent(self, e: QtGui.QDragLeaveEvent) -> None:
        self._show_ring(False)

    def dropEvent(self, e: QtGui.QDropEvent) -> None:
        self._show_ring(False)
        items = []
        for r in self._records(e.mimeData()):
            item = None
            if r.get("id"):
                try:
                    item = self.gallery.rows.row(str(r["id"]))
                except KeyError:
                    item = None
            if item is None:
                try:
                    item = GalleryItem.from_dict(r)
                except Exception:         # not a usable record
                    continue
            items.append(item)
        if items:
            self.addItems(items)
            e.acceptProposedAction()


class _DropRing(QtWidgets.QWidget):
    """Over the drawer while items are dragged onto it: a ring in oui's focus colour."""

    def __init__(self, parent: QtWidgets.QWidget) -> None:
        super().__init__(parent)
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.hide()

    def paintEvent(self, e: QtGui.QPaintEvent) -> None:
        theme = oui.theme(self)
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        p.setPen(QtGui.QPen(oui.color("border.focus", theme=theme), 2))
        r = theme.px("radius.card")
        p.drawRoundedRect(QtCore.QRectF(self.rect()).adjusted(1, 1, -1, -1), r, r)
        p.end()
