"""Gallery: the API a gallery UI is built from, on oui.

A ``Gallery`` holds the items of every data source in a Qt-free
``GalleryLibrary`` and shows them in an ``oui.Rows``, which every oui view
(``Grid``, ``List``, ``Table``) and the gallery's own views read. The rows are the
``GalleryItem``s themselves, keyed by ``id``, so a Command, a menu or a selection
always hands back real items.

::

    gallery = Gallery()
    gallery.add_source(PublishedAssets())
    gallery.register_exporter(ingest, label="Ingest", arg="json", default=True)
    gallery.add_action("Open folder", open_folder)

    grid = oui.Grid(gallery.rows, title="name", menu=gallery.menu,
                    activate=gallery.activate_command())

Loading: every source's ``load()`` runs in an oui worker through ``Rows.load``, so
the views show the pending page while it runs and its error, with Retry, when every
source failed. Polling: sources with a ``poll_interval`` are polled in an oui
worker; their changes reach the rows as deltas.
"""

from __future__ import annotations

import logging
import threading
import time
import weakref
from typing import Callable, Iterable

import oui
from PySide6 import QtCore, QtGui

from ..core.exporters import CommandExporter, Exporter, format_command
from ..core.item import GalleryItem
from ..core.library import GalleryLibrary
from ..core.source import Changes, DataSource, source_for_path
from ..core.viewer import NOT_FOUND_HINT, Viewer
from ..drag import DragHandler, build_mime, current_host
from .commands import ItemsCallback, action_command, exporter_command
from .search import make_search_rule

log = logging.getLogger(__name__)


class SourcesFailed(RuntimeError):
    """Every source asked to load failed; the views show this with Retry."""


class Gallery(QtCore.QObject):
    """The items of a gallery's sources in an ``oui.Rows``, with its exporters and actions
    as ``oui.Command``s.

    Args:
        library: The library to hold the items; a new in-memory one if None.
        search_fields: The item fields the search box looks in, besides tags and
            categories (see ``ilp_gallery.gui.search``).
        parent: Its Qt parent; tie it to the window that shows it.

    Attributes:
        logMessage: A line for the user's log: export output, load and poll reports.
        sourceLoaded: A source loaded: the source and its item count.
        sourceFailed: A source's load failed: the source and the error text.
        exportFinished: An export ended: the exporter, items done, items failed.
        notice: Something to tell the user over the window for a moment: (text, variant),
            oui's alert variants "ok", "info", "warning", "error". An export's ending
            sends its message (``register_exporter(success=...)``); ``notify`` sends one.
        commandsChanged: An exporter or an action was added or removed.
        pinnedChanged: A pinned group (Favourites, the drawer's) was added, removed
            or its members changed.
    """

    logMessage = QtCore.Signal(str)
    sourceLoaded = QtCore.Signal(object, int)
    sourceFailed = QtCore.Signal(object, str)
    exportFinished = QtCore.Signal(object, int, int)
    notice = QtCore.Signal(str, str)        # (text, "ok" | "info" | "warning" | "error"): a toast
    commandsChanged = QtCore.Signal()
    pinnedChanged = QtCore.Signal()

    POLL_TICK_MS = 1000

    def __init__(
        self,
        library: GalleryLibrary | None = None,
        *,
        shared: str | None = None,
        search_fields: Iterable[str] | None = None,
        parent: QtCore.QObject | None = None,
    ) -> None:
        """
        Args:
            library: The items' library; a new one by default.
            shared: Share one library with every gallery of this name in the session:
                a source is loaded once, by the first gallery to add it, and a reload,
                poll or removal in one gallery shows in all (several host panels on one
                ShotGrid query, say). Drawers, selections and searches stay each
                gallery's own.
            search_fields: The item fields the search box looks in.
            parent: The QObject parent.
        """
        super().__init__(parent)
        self._shared: _Shared | None = None
        if shared:
            if library is not None:
                raise ValueError("give a gallery a library or a shared name, not both")
            self._shared = _Shared.named(shared)
            library = self._shared.library
            self._shared.changed.connect(self._shared_changed)
            self._shared.join(self)
        # oui searches with search_rule: no index to build while loading (lazy for library.search)
        self.library = library if library is not None else GalleryLibrary(lazy_index=True)
        rule = make_search_rule() if search_fields is None else make_search_rule(search_fields)
        self.search_rule = rule
        self.rows = oui.Rows(key="id", search_rule=rule, parent=self)
        self._pinned: dict[str, tuple[Callable[[GalleryItem], bool], str | None, int]] = {}
        self._pinned_ids: dict[str, set[str]] = {}       # the groups given as ids
        self._nav_column = None
        self._favourites = None
        self._favourite_command: oui.Command | None = None
        self._pending: set[str] = set()          # source names waiting for a load
        self._pending_lock = threading.Lock()
        self._load_job: oui.Job | None = None
        self._polling: set[str] = set()
        self._last_poll: dict[str, float] = {}
        self._exporters: list[Exporter] = []
        self._default_exporter: Exporter | None = None
        self._export_commands: dict[int, oui.Command] = {}
        self._actions: list[oui.Command] = []
        self._keyed: list[oui.Command] = []      # actions made with a shortcut
        self._default_action: oui.Command | None = None
        self.drawer_toggle: oui.Command | None = None   # a browser with a drawer sets it
        self._drag_handlers: list[DragHandler] = []
        self._host: str | None = None
        self._media_cache = None
        self._streaming = False             # the load running streams its rows
        self.show_paths = True              # False: no Copy path (users who never need files)
        self.command_template = ""
        self.command_shell = True
        self._template_exporter: CommandExporter | None = None
        self.viewer = Viewer()
        self._view = oui.Command(
            lambda items: f"View ({len(items)})" if len(items) > 1 else "View",
            icon="UI_play",
            run=lambda items: self.view(items),
            enabled=lambda items: any(self.viewer.can_view(it) for it in items)
            or oui.Off("Nothing to view for these items"),
        )
        self._copy_paths = oui.Command(
            lambda items: "Copy paths" if len(items) > 1 else "Copy path",
            icon="UI_copy", shortcut="Ctrl+C", run=lambda items: self.copy_paths(items),
            visible=lambda items: self.show_paths)
        self._copy_command = oui.Command(
            "Copy export command", shortcut="Ctrl+Shift+C",
            visible=lambda items: bool(self.command_template),
            run=lambda items: self.copy_command(items))
        self._rescan = oui.Command(
            "Rescan", icon="UI_history", needs_rows=False,
            tooltip="Scan the libraries on disk again, then reload them",
            visible=lambda items: any(s.can_rebuild() for s in self.sources),
            prepare=lambda items: [s for s in self.sources if s.can_rebuild()],
            work=self._rescan_work,
            item=lambda items, line: self.logMessage.emit(str(line)),
            done=lambda items, rebuilt: [self.reload_source(s) for s in rebuilt or ()],
        )
        self._activate = oui.Command(
            lambda items: self._activate_title(items),
            run=lambda items: self._activate_run(items),
            enabled=lambda items: self._activate_enabled(items),
        )
        self._poll_timer = QtCore.QTimer(self, interval=self.POLL_TICK_MS)
        self._poll_timer.timeout.connect(self._poll_sources)
        self._poll_timer.start()

    # ------------------------------------------------------------ sources
    @property
    def sources(self) -> list[DataSource]:
        return self.library.sources

    def add_source(self, source: DataSource) -> DataSource:
        """Add a data source and load it in a worker. A source of the same name already
        added is kept and returned instead."""
        existing = self.library.source(source.name)
        if existing is not None:
            if self._shared is not None and existing.name in self._shared.loaded:
                self._sync_from_library()          # another gallery loaded it: show it now
            return existing                        # (or it's loading there: shown when done)
        self.library.register_source(source)
        self._request([source])
        return source

    def load(self, path: str, recursive: bool = False) -> DataSource:
        """Add the source for a library JSON, a folder of them or a media folder."""
        return self.add_source(source_for_path(path, recursive=recursive))

    def remove_source(self, source: DataSource | str) -> int:
        """Drop a source and its items. Returns how many items went."""
        name = source if isinstance(source, str) else source.name
        gone = [it.id for it in self.library if it.source == name]
        n = self.library.remove_source(name)
        self._rows_remove(gone)
        if self._shared is not None:
            self._shared.loaded.discard(name)
            self._shared.changed.emit(self)
        return n

    def reload(self) -> oui.Job | None:
        """Load every source again."""
        return self._request(self.sources)

    def reload_source(self, source: DataSource | str) -> oui.Job | None:
        src = self.library.source(source) if isinstance(source, str) else source
        return self._request([src]) if src is not None else None

    def set_items(self, records: Iterable[dict | GalleryItem], source: str = "records") -> None:
        """Show these items only, now, in the GUI thread: for small, ready lists."""
        self.library.clear()
        self.library.add_records(list(records), source=source)
        self.rows.setRows(list(self.library))
        self._shared_done()

    def is_loading(self) -> bool:
        return self._load_job is not None and self._load_job.isRunning()

    def _request(self, sources: Iterable[DataSource]) -> oui.Job | None:
        """Queue ``sources`` and start one load of every queued source. A load still
        running is cancelled: its sources not loaded yet stay queued for this one."""
        with self._pending_lock:
            self._pending.update(s.name for s in sources)
            if not self._pending:
                return None
        outcome: dict[str, list] = {"loaded": [], "failed": []}
        self._load_started = time.monotonic()
        # Nothing shown yet (or still streaming): stream, so the first tiles show as soon
        # as they're read. Otherwise load: a reload keeps what's shown until it's done.
        streaming = self._streaming or not len(self.rows.rows())
        if streaming:
            job = self.rows.stream(lambda task: self._fetch(task, outcome, stream=True))
        else:
            job = self.rows.load(lambda task: self._fetch(task, outcome))
        self._streaming = streaming
        self._load_job = job
        job.finished.connect(lambda: self._loaded(job, outcome))
        return job

    def _fetch(self, task: oui.Task, outcome: dict[str, list], stream: bool = False) -> list[GalleryItem] | None:
        """In the worker: load each queued source into the library, then hand the
        library's items to the rows: all at the end, or with ``stream`` in batches as
        they're made (``task.emit``). ``outcome`` collects, for the GUI thread, what
        loaded and what failed (a Retry runs this again with the same ``outcome``)."""
        with self._pending_lock:
            names = sorted(self._pending)
        loaded: list[tuple[DataSource, int]] = []
        failed: list[tuple[DataSource, str]] = []
        outcome["loaded"], outcome["failed"] = loaded, failed
        emitted: set[str] = set()

        def emit(items: list[GalleryItem]) -> None:
            fresh = [it for it in items if it.id not in emitted]
            emitted.update(it.id for it in fresh)
            if fresh:
                task.emit(fresh)

        if stream:      # the rows start empty: first what other sources already have
            emit([it for it in self.library if it.source not in names])
        for n, name in enumerate(names):
            task.check()
            src = self.library.source(name)
            if src is None:
                with self._pending_lock:
                    self._pending.discard(name)
                continue
            task.report(n / len(names), text=f"Loading {src.label}")
            try:
                if stream:
                    items = self._stream_source(task, src, emit)
                else:
                    items = self.library.prepare(src, src.load())
                task.check()
                count = self.library.apply(src, items, reset=True)
            except oui.Cancelled:
                raise
            except Exception as exc:  # one broken source must not hide the others
                log.exception("Loading %s failed", src.label)
                failed.append((src, f"{type(exc).__name__}: {exc}"))
                continue
            with self._pending_lock:
                self._pending.discard(name)
            self._last_poll[name] = time.monotonic()
            loaded.append((src, count))
        if failed and not loaded and not len(self.library):
            # the error page, with Retry, only when there is nothing at all to show:
            # items an earlier, cancelled load put in the library still show
            raise SourcesFailed("; ".join(f"{s.label}: {e}" for s, e in failed))
        if stream:
            emit(list(self.library))           # anything not handed over yet
            return None
        return list(self.library)

    #: items per streamed batch: a small first one, so the first tiles show at once
    STREAM_FIRST, STREAM_BATCH = 200, 2000
    STREAM_PAUSE = 0.01                 # seconds the worker steps aside after a batch

    def _stream_source(self, task: oui.Task, src: DataSource, emit) -> list[GalleryItem]:
        """Read ``src`` and put its items in the library and the rows a batch at a time;
        returns them all (the caller drops the source's items that are gone)."""
        items: list[GalleryItem] = []
        chunk: list = []
        size = self.STREAM_FIRST

        def hand_over() -> None:
            task.check()
            batch = self.library.prepare(src, chunk)
            self.library.apply(src, batch)
            emit(batch)
            # let the GUI thread take the batch and paint it: Python runs one thread at
            # a time, and drawing tiles calls into Python many times
            time.sleep(self.STREAM_PAUSE * (5 if not items else 1))
            items.extend(batch)

        for rec in src.iter_load():              # library files are parsed record by record
            chunk.append(rec)
            if len(chunk) >= size:
                hand_over()
                chunk, size = [], self.STREAM_BATCH
        if chunk:
            hand_over()
        return items

    def _loaded(self, job: oui.Job, outcome: dict[str, list]) -> None:
        """In the GUI thread, once a load ends: report each source."""
        if self._load_job is job:
            self._load_job = None
            self._streaming = False
        took = time.monotonic() - getattr(self, "_load_started", time.monotonic())
        if self._shared is not None:
            self._shared.loaded.update(src.name for src, _count in outcome["loaded"])
            self._shared_done()
        for src, count in outcome["loaded"]:
            self.logMessage.emit(f"{src.label}: {oui.plural(count, 'item')} loaded ({took:.1f} s)")
            self.sourceLoaded.emit(src, count)
            self._check_outdated(src, count)
        for src, error in outcome["failed"]:
            self.logMessage.emit(f"{src.label}: loading failed: {error}")
            self.sourceFailed.emit(src, error)

    def _check_outdated(self, src: DataSource, count: int) -> None:
        """Say when a source's items were built by an older version of its importer
        (sources opt in with ``outdated(items) -> int`` and ``rebuild_hint``)."""
        check = getattr(src, "outdated", None)
        if not callable(check):
            return
        try:
            k = check([it for it in self.library if it.source == src.name])
        except Exception:
            return
        if k:
            hint = getattr(src, "rebuild_hint", "") or ""
            self.logMessage.emit(
                f"{src.label}: {k:,} of {count:,} items were built by an older version of its "
                "importer, so newer details are missing." + (f" Rebuild it: {hint}" if hint else "")
            )

    # ------------------------------------------------------------ polling
    def _poll_sources(self) -> None:
        now = time.monotonic()
        for src in self.sources:
            interval = getattr(src, "poll_interval", 0) or 0
            if interval <= 0 or src.name in self._polling or src.name in self._pending:
                continue
            if self._shared is not None and self._shared.poller() is not self:
                continue                         # one gallery polls a shared library
            if now - self._last_poll.get(src.name, now) < interval:
                continue
            self._last_poll[src.name] = now
            self._polling.add(src.name)
            oui.run_in_background(
                lambda task, src=src: self._poll_one(src),
                on_done=lambda result, src=src: self._polled(src, result),
                on_error=lambda exc, src=src: self._poll_failed(src, exc),
                owner=self,
            )

    def _poll_one(self, src: DataSource) -> tuple[Changes | None, list[GalleryItem]]:
        """In the worker: ask the source, and prepare what it updated."""
        changes = src.poll()
        if not changes or changes.reset:
            return changes, []
        return changes, self.library.prepare(src, changes.updated)

    def _polled(self, src: DataSource, result) -> None:
        self._polling.discard(src.name)
        changes, items = result
        if not changes:
            return
        if changes.reset:
            self.logMessage.emit(f"{src.label} changed: reloading.")
            self._request([src])
            return
        removed = [i for i in changes.removed if (it := self.library.get(i)) and it.source == src.name]
        self.library.apply(src, items, removed=removed)
        self._rows_put(items)
        self._rows_remove(removed)
        self._shared_done()

    def _poll_failed(self, src: DataSource, exc: BaseException) -> None:
        self._polling.discard(src.name)
        self.logMessage.emit(f"{src.label}: polling failed: {exc}")

    # ------------------------------------------------------------ shared libraries
    def _shared_done(self) -> None:
        """This gallery changed the shared library: the others catch up."""
        if self._shared is not None:
            self._shared.changed.emit(self)

    def _shared_changed(self, origin: "Gallery") -> None:
        if origin is self:
            return
        try:
            self._sync_from_library()
        except RuntimeError:                     # this gallery's Qt side is gone
            pass

    def _sync_from_library(self) -> None:
        """Make the rows the library's items: new ones added, changed ones (a new
        object for the id) updated, gone ones removed. Selection and drawer stay."""
        if self.is_loading():
            return                               # this gallery's own load ends with them
        items = {it.id: it for it in self.library}
        shown = {it.id: it for it in self.rows.rows()}
        gone = [k for k in shown if k not in items]
        changed = [it for k, it in items.items() if k in shown and shown[k] is not it]
        new = [it for k, it in items.items() if k not in shown]
        if gone:
            self.rows.remove(gone)
        if changed:
            self.rows.update(changed)
        if new:
            self.rows.add(new)

    # ------------------------------------------------------------ row deltas
    def _has_row(self, key: str) -> bool:
        try:
            self.rows.row(key)
        except KeyError:
            return False
        return True

    def _rows_put(self, items: list[GalleryItem]) -> None:
        old = [it for it in items if self._has_row(it.id)]
        new = [it for it in items if not self._has_row(it.id)]
        if old:
            self.rows.update(old)
        if new:
            self.rows.add(new)

    def _rows_remove(self, keys: Iterable[str]) -> None:
        keys = [k for k in keys if self._has_row(k)]
        if keys:
            self.rows.remove(keys)

    def refresh_item(self, item: GalleryItem) -> None:
        """Show a change made to ``item`` in place (tags, metadata)."""
        self.library.update(item)
        self._rows_put([item])
        self._shared_done()

    # ------------------------------------------------------------ items
    def selected_items(self) -> list[GalleryItem]:
        return list(self.rows.selected())

    def current_item(self) -> GalleryItem | None:
        return self.rows.current()

    def visible_items(self) -> list[GalleryItem]:
        """The items the search and filters leave shown, in the rows' order."""
        return [it for it in self.rows.rows() if self.rows.isShown(it.id)]

    def select(self, item_ids: str | Iterable[str]) -> None:
        ids = [item_ids] if isinstance(item_ids, str) else list(item_ids)
        self.rows.select(ids)
        if ids:
            self.rows.setCurrent(ids[0])

    def set_query(self, text: str) -> None:
        self.rows.setSearch(text or None)

    def query(self) -> str:
        search = self.rows.search()
        return search if isinstance(search, str) else ""

    # ------------------------------------------------------------ pinned groups
    def set_pinned(
        self,
        label: str,
        members: Iterable[str] | Callable[[GalleryItem], bool],
        *,
        icon: str | None = None,
        order: int = 0,
    ) -> None:
        """A group pinned at the top of the category tree, under All: Favourites, the
        drawer's items. ``members`` is item ids or ``item -> bool``. Calling again with
        the same label updates it; the tree and the filter follow."""
        if (not callable(members) and label in self._pinned_ids and set(members) == self._pinned_ids[label]
                and self._pinned[label][1:] == (icon, order)):
            return                                    # nothing changed: nothing to re-read
        before = self._pinned_ids.pop(label, None) if label in self._pinned else None
        was_pinned = label in self._pinned
        if callable(members):
            test, ids = members, None
        else:
            ids = set(members)
            test = lambda item, ids=ids: item.id in ids  # noqa: E731
            self._pinned_ids[label] = ids
        self._pinned[label] = (test, icon, order)
        if ids is not None and (before is not None or not was_pinned):
            changed = ids ^ (before or set())         # only the rows whose membership moved
            self.refresh_pinned(items=[it for it in self.rows.rows() if it.id in changed])
        else:
            self.refresh_pinned()
        self.pinnedChanged.emit()

    def remove_pinned(self, label: str) -> None:
        if self._pinned.pop(label, None) is None:
            return
        ids = self._pinned_ids.pop(label, None)
        if self.navigation() == label:
            self.navigate(None)
        self.refresh_pinned(items=None if ids is None else [it for it in self.rows.rows() if it.id in ids])
        self.pinnedChanged.emit()

    def pinned_groups(self) -> list[tuple[str, str | None]]:
        """(label, icon) of each pinned group, in order."""
        ordered = sorted(self._pinned.items(), key=lambda kv: kv[1][2])
        return [(label, icon) for label, (_t, icon, _o) in ordered]

    def pinned_keys(self, item: GalleryItem) -> list[str]:
        """The pinned groups ``item`` is in."""
        out = []
        for label, (test, _icon, _order) in self._pinned.items():
            try:
                if test(item):
                    out.append(label)
            except Exception:
                continue
        return out

    def refresh_pinned(self, label: str | None = None, items=None) -> None:
        """Re-read the rows whose membership changed, so the filter and counts follow.
        ``items``: just these (e.g. the favourites that changed); otherwise every row."""
        rows = list(items) if items is not None else list(self.rows.rows())
        present = [it for it in rows if self._has_row(it.id)]
        if present:
            self.rows.update([self.rows.row(it.id) for it in present])

    # ------------------------------------------------------------ favourites
    FAVOURITES = "Favourites"

    def enable_favourites(self, key: str = "default", *, field: str = "id", store=None):
        """Give this gallery favourites: a star on favourite tiles, a Favourites group in
        the tree, and a Favourite toggle in the menu and the details pane. Each gallery
        keeps its own list under ``key``; ``store`` is per user by default."""
        from .favourites import Favourites
        from .icons import STAR, STAR_FILLED

        if self._favourites is not None:
            return self._favourites
        fav = Favourites(key, field=field, store=store, parent=self)
        self._favourites = fav
        fav.changed.connect(self._favourites_changed)
        self.set_pinned(self.FAVOURITES, fav.is_favourite, icon=STAR, order=10)
        self._favourite_command = oui.Command(
            "Favourite",
            icon=lambda items: STAR_FILLED if items and all(fav.is_favourite(it) for it in items) else STAR,
            run=lambda items: fav.toggle(items),
            checked=lambda items: bool(items) and all(fav.is_favourite(it) for it in items),
            shortcut="Ctrl+D",
        )
        self.commandsChanged.emit()
        return fav

    @property
    def favourites(self):
        """The gallery's ``Favourites``, or None until ``enable_favourites``."""
        return self._favourites

    def favourite_command(self) -> oui.Command | None:
        """Star / unstar the selected items (checked when they're all starred)."""
        return self._favourite_command

    def is_favourite(self, item: GalleryItem) -> bool:
        return self._favourites is not None and self._favourites.is_favourite(item)

    def _favourites_changed(self, changed: list) -> None:
        ids = {self._favourites.id_of(it) for it in changed}
        mine = [it for it in self.rows.rows() if self._favourites.id_of(it) in ids]
        self.refresh_pinned(self.FAVOURITES, items=mine)
        self.pinnedChanged.emit()

    # ------------------------------------------------------------ category tree
    @property
    def nav_column(self):
        """The hidden filter column the category tree sets (see ``navigation``)."""
        if self._nav_column is None:
            from .navigation import nav_column

            self._nav_column = nav_column(self)
        return self._nav_column

    def navigate(self, key: str | None) -> None:
        """Show only a tree node's items (its key, e.g. "Surfaces › Rock"); None for all."""
        from oui.filters import MultiFilter

        state = self.rows.filters()
        if state is None or self.nav_column not in state.columns().all():
            return
        if key:
            state.setFilter(self.nav_column, MultiFilter(operator="any", values=(key,)))
        elif state.filter(self.nav_column) is not None:
            state.removeFilter(self.nav_column)

    def navigation(self) -> str | None:
        """The tree node shown, or None for all."""
        state = self.rows.filters()
        if state is None or self.nav_column not in state.columns().all():
            return None
        values = state.values(self.nav_column)
        return values[0] if values else None

    # ------------------------------------------------------------ view and copy
    def set_view_command(self, template: str | None, *, shell: bool = True, field: str | None = None) -> None:
        """How View opens items in an external player: ``"rv {previews}"`` (every chosen
        item in one RV), ``"rez-env rv -- rv {previews}"``; see ``core.viewer``.
        Double-click views when there is no default action. "" or None turns it off."""
        self.viewer = Viewer((template or "").strip(), shell=shell, field=field)
        self.commandsChanged.emit()

    def view_command(self) -> oui.Command:
        """View the selected items (the menu's View, double-click)."""
        return self._view

    def view(self, items: list[GalleryItem] | None = None) -> int:
        """Open ``items`` (default: the selection) with the view command. Returns how
        many players were started; one that fails right away is reported in the log."""
        items = list(items if items is not None else self.selected_items())
        if not self.viewer:
            self.logMessage.emit("No view command set (set_view_command).")
            return 0
        started = 0
        for cmd in self.viewer.commands(items):
            try:
                launch = self.viewer.launch(cmd)
            except (OSError, ValueError) as exc:
                hint = NOT_FOUND_HINT if isinstance(exc, FileNotFoundError) else ""
                self.logMessage.emit(f"ERROR view: {cmd}: {exc}{hint}")
                continue
            self.logMessage.emit(f"View: {cmd}")
            QtCore.QTimer.singleShot(self.LAUNCH_CHECK_MS, lambda launch=launch: self._check_launch(launch))
            started += 1
        return started

    LAUNCH_CHECK_MS = 2500

    def _check_launch(self, launch) -> None:
        failure = launch.failure()
        if failure:
            self.logMessage.emit(f"ERROR view: {failure}")

    def set_show_paths(self, show: bool) -> None:
        """Whether the menus offer file paths (Copy path); off for galleries whose users
        never need the files, such as an asset ingest list."""
        self.show_paths = bool(show)
        self.commandsChanged.emit()

    def copy_paths(self, items: list[GalleryItem] | None = None) -> str:
        """Put the paths of ``items`` (default: the selection) on the clipboard, one a line;
        nothing when ``show_paths`` is off."""
        if not self.show_paths:
            return ""
        items = list(items if items is not None else self.selected_items())
        text = "\n".join(it.path for it in items)
        if text:
            QtGui.QGuiApplication.clipboard().setText(text)
        return text

    def copy_command(self, items: list[GalleryItem] | None = None) -> str:
        """Put the export command of ``items`` on the clipboard (one per line); their
        paths when there is no command template. Returns the text."""
        items = list(items if items is not None else self.selected_items())
        if not items or not (self.command_template or self.show_paths):
            return ""
        if self.command_template:
            text = "\n".join(format_command(self.command_template, it) for it in items)
        else:
            text = "\n".join(it.path for it in items)
        QtGui.QGuiApplication.clipboard().setText(text)
        what = "command" if self.command_template else "path"
        self.logMessage.emit(f"Copied the {what}{'s' if len(items) > 1 else ''} of "
                             f"{oui.plural(len(items), 'item')}")
        return text

    # ------------------------------------------------------------ rescan
    def rescan_command(self) -> oui.Command:
        """Rebuild the sources that can (e.g. Megascans scans disk again), in a worker,
        then reload them. Hidden when no source can."""
        return self._rescan

    def _rescan_work(self, task: oui.Task, sources: list[DataSource]) -> list[DataSource]:
        done = []
        for src in sources:
            task.check()
            task.emit(f"Rescanning {src.label}…")
            src.rebuild(progress=lambda a, b: task.report(a / b if b else None, text=f"{src.label}: {a}/{b}"),
                        log=task.emit)
            done.append(src)
        return done

    # ------------------------------------------------------------ exporters
    def register_exporter(
        self,
        fn: Callable,
        label: str = "Export",
        arg: str = "item",
        default: bool = False,
        batch: bool = False,
        threaded: bool = True,
        sources: Iterable[str] | None = None,
        success: str | Callable | None = None,
    ) -> Exporter:
        """Register an export callback (see ``ilp_gallery.core.exporters``).

        ``arg`` is what ``fn`` receives: "item", a field ("path", "id") or a metadata
        key ("json"). The first exporter, or the one with ``default=True``, is the
        default (``export_command()``). ``success`` is the message shown over the
        window once it ran: a template ("Asset {name} submitted to Monster";
        ``{label} {count} {failed} {name} {names}``) or ``(items, ok, failed) -> str``;
        None: "<label>: <names> done". Failures show in a warning.
        """
        ex = Exporter(fn=fn, label=label, arg=arg, batch=batch, threaded=threaded,
                      sources=tuple(sources) if sources is not None else None, success=success)
        self._exporters.append(ex)
        if default or self._default_exporter is None:
            self._default_exporter = ex
        self.commandsChanged.emit()
        return ex

    def notify(self, text: str, variant: str = "ok") -> None:
        """Tell the user something over the window for a moment (and in the Log)."""
        self.logMessage.emit(text)
        self.notice.emit(text, variant)

    def _export_finished(self, exporter: Exporter, ok: int, failed: int, items=()) -> None:
        self.exportFinished.emit(exporter, ok, failed)
        if ok or failed:
            text = exporter.message(list(items), ok, failed)
            self.notice.emit(text, "ok" if ok and not failed else "warning" if ok else "error")

    def unregister_exporter(self, exporter: Exporter) -> None:
        if exporter in self._exporters:
            self._exporters.remove(exporter)
        self._export_commands.pop(id(exporter), None)
        if self._default_exporter is exporter:
            self._default_exporter = self._exporters[0] if self._exporters else None
        self.commandsChanged.emit()

    def exporters(self, items: list[GalleryItem] | None = None) -> list[Exporter]:
        """The exporters, and the command template's; those accepting every one of
        ``items`` when given."""
        exs = list(self._exporters)
        if self.command_template:
            t = self._template_exporter
            if t is None or t.template != self.command_template or t.shell != self.command_shell:
                self._template_exporter = CommandExporter(self.command_template, shell=self.command_shell)
            exs.append(self._template_exporter)
        if items:
            exs = [e for e in exs if all(e.accepts(it) for it in items)]
        return exs

    def default_exporter(self) -> Exporter | None:
        return self._default_exporter

    def exporter_command(self, exporter: Exporter) -> oui.Command:
        """``exporter`` as a Command (the same Command each time)."""
        cmd = self._export_commands.get(id(exporter))
        if cmd is None:
            cmd = exporter_command(exporter, self.logMessage.emit, finished=self._export_finished)
            self._export_commands[id(exporter)] = cmd
        return cmd

    def export_command(self) -> oui.Command | None:
        """The default exporter's Command, for an Export button: ``oui.Button(command)``."""
        return self.exporter_command(self._default_exporter) if self._default_exporter else None

    # ------------------------------------------------------------ media
    @property
    def media_cache(self):
        """Every view's ``MediaCache``: posters and filmstrips, made once per item."""
        if self._media_cache is None:
            from .thumbs import MediaCache

            self._media_cache = MediaCache(self._thumbnail_provider, parent=self)
        return self._media_cache

    def _thumbnail_provider(self, source_name: str):
        """The source's ``thumbnail(item)`` when it overrides DataSource's, else None."""
        src = self.library.source(source_name)
        if src is None or type(src).thumbnail is DataSource.thumbnail:
            return None
        return src.thumbnail

    # ------------------------------------------------------------ drag
    def register_drag_handler(
        self,
        fn: Callable[[list[GalleryItem]], object],
        replace_default: bool = False,
        sources: Iterable[str] | None = None,
        hosts: Iterable[str] | None = None,
    ) -> DragHandler:
        """Add data to drags out of the gallery (see ``ilp_gallery.drag``).

        ``hosts``: only in these applications ("houdini", "nuke", "maya",
        "standalone"), so one setup can give each DCC its own drop.
        """
        h = DragHandler(fn, replace_default, tuple(sources) if sources is not None else None,
                        tuple(x.lower() for x in hosts) if hosts is not None else None)
        self._drag_handlers.append(h)
        return h

    def unregister_drag_handler(self, handler: DragHandler) -> None:
        if handler in self._drag_handlers:
            self._drag_handlers.remove(handler)

    def host(self) -> str:
        if self._host is None:
            self._host = current_host()
        return self._host

    def drag_mime(self, items: list[GalleryItem]) -> QtCore.QMimeData:
        """What a drag of ``items`` carries: file URLs, the JSON records, and the drag
        handlers' data for this application."""
        return build_mime(list(items), self._drag_handlers, log=self.logMessage.emit, host=self.host())

    # ------------------------------------------------------------ actions
    def add_action(
        self,
        label: str,
        callback: ItemsCallback,
        default: bool = False,
        *,
        icon: str | None = None,
        shortcut: str | None = None,
        needs_rows: bool = True,
        enabled: Callable[[list[GalleryItem]], bool | oui.Off] | None = None,
    ) -> oui.Command:
        """A menu action receiving the selected items. ``default`` also runs it on
        double-click and Enter (``activate_command()``); ``enabled(items)`` may turn it
        off with ``oui.Off("why")``."""
        cmd = action_command(label, callback, icon=icon, shortcut=shortcut, needs_rows=needs_rows,
                             enabled=enabled)
        self._actions.append(cmd)
        if shortcut:
            self._keyed.append(cmd)
        if default:
            self._default_action = cmd
        self.commandsChanged.emit()
        return cmd

    def remove_action(self, command: oui.Command) -> None:
        if command in self._actions:
            self._actions.remove(command)
        if command in self._keyed:
            self._keyed.remove(command)
        if self._default_action is command:
            self._default_action = None
        self.commandsChanged.emit()

    def actions(self) -> list[oui.Command]:
        return list(self._actions)

    def activate_command(self) -> oui.Command | None:
        """What a double-click runs: the default action, else View when a view command is
        set, else, in a gallery with a drawer, putting the items in it or taking them out
        (``drawer_toggle``), else the default exporter. With a drawer a double-click never
        exports: that's the drawer's button, so nothing goes by mistake."""
        if self._default_action is not None:
            return self._default_action
        if self.viewer:
            return self.view_command()
        if self.drawer_toggle is not None:
            return self.drawer_toggle
        return self.export_command()

    def activate(self) -> oui.Command:
        """One Command, the same for the gallery's life, that runs ``activate_command()``
        as it is when the user double-clicks: give it to a view's ``activate=``, which
        can't be changed once the view is built."""
        return self._activate

    def _activate_title(self, items=()) -> str:
        cmd = self.activate_command()
        return cmd.state(list(items)).title if cmd is not None else "Open"

    def _activate_enabled(self, items) -> bool | oui.Off:
        cmd = self.activate_command()
        if cmd is None:
            return oui.Off("Nothing runs on double-click")
        state = cmd.state(list(items))
        return True if state.enabled else oui.Off(state.reason or "Not for these items")

    def _activate_run(self, items) -> None:
        cmd = self.activate_command()
        if cmd is not None:
            cmd.trigger(list(items))

    def shortcut_commands(self) -> list[oui.Command]:
        """Every Command with a key, for a view's ``shortcuts=``."""
        keyed = list(self._keyed)
        if self._favourite_command is not None:
            keyed.append(self._favourite_command)
        return keyed + [self._copy_paths, self._copy_command]

    def menu(self, target: oui.Target | None = None) -> list[oui.Command | oui.Section]:
        """The row menu, for a view's ``menu=``: the actions and Favourite, then the
        exporters."""
        sections: list[oui.Command | oui.Section] = []
        first = list(self._actions)
        if self.viewer:
            first.append(self.view_command())
        if self._favourite_command is not None:
            first.append(self._favourite_command)
        if first:
            sections.append(oui.Section(first))
        sections.append(oui.Section([self._copy_paths, self._copy_command]))
        exs = self.exporters()
        if exs:
            sections.append(oui.Section([self.exporter_command(e) for e in exs], title="Export"))
        return sections


class _Shared(QtCore.QObject):
    """One library shared by the galleries of a name (``Gallery(shared=...)``)."""

    changed = QtCore.Signal(object)          # the gallery that changed it

    _by_name: dict[str, "_Shared"] = {}

    def __init__(self, name: str) -> None:
        super().__init__()
        self.name = name
        self.library = GalleryLibrary(lazy_index=True)
        self.loaded: set[str] = set()        # sources some gallery has loaded
        self._members: list = []             # weak references, in joining order

    @classmethod
    def named(cls, name: str) -> "_Shared":
        shared = cls._by_name.get(name)
        if shared is None:
            shared = cls._by_name[name] = cls(name)
        return shared

    def join(self, gallery: "Gallery") -> None:
        self._members.append(weakref.ref(gallery))

    def poller(self) -> "Gallery | None":
        """The gallery that polls the sources: the oldest one still alive."""
        for ref in list(self._members):
            gallery = ref()
            if gallery is None:
                self._members.remove(ref)
                continue
            try:
                gallery.objectName()             # its C++ side still there
            except RuntimeError:
                self._members.remove(ref)
                continue
            return gallery
        return None
