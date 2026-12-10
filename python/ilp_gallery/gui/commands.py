"""Exporters and actions as ``oui.Command``s.

One Command shows wherever a view puts it: the row menu, double-click and Enter
(``activate=``), a key, a ``Button`` or a ``CommandBar``. Every function gets the
selected rows, which in a gallery are the ``GalleryItem``s themselves.

* A threaded exporter (``threaded=True``, the default) is a Command with ``work=``:
  it runs in an oui worker, Stop cancels it between items (and kills a running
  export command), and each line it logs reaches ``log`` in the GUI thread.
* An unthreaded exporter (``threaded=False``, for ``hou``, ``maya.cmds`` and
  ``nuke`` scene edits) is a Command with ``run=``, in the GUI thread.
* An action (``add_action``) is a Command with ``run=``.
"""

from __future__ import annotations

from typing import Callable

import oui

from ..core.exporters import Exporter
from ..core.item import GalleryItem

Log = Callable[[str], None]
ItemsCallback = Callable[[list[GalleryItem]], object]
Finished = Callable[[Exporter, int, int], None]


def _accepted(exporter: Exporter, items: list[GalleryItem]) -> bool | oui.Off:
    if not items:
        return oui.Off("Select items")
    if all(exporter.accepts(it) for it in items):
        return True
    if exporter.sources is not None:
        return oui.Off(f"Only for items from {', '.join(exporter.sources)}")
    return oui.Off(f"Needs {exporter.arg!r} on every item")


def exporter_command(
    exporter: Exporter,
    log: Log,
    *,
    finished: Finished | None = None,
    icon: str | None = None,
    shortcut: str | None = None,
) -> oui.Command:
    """A Command running ``exporter`` on the selected items.

    ``log`` gets every line the exporter writes, in the GUI thread. ``finished`` is
    called with ``(exporter, ok, failed, items)`` once it ends, stopped or not.
    """

    def report(result, items=()) -> None:
        ok, failed = result if result else (0, 0)
        if finished is not None:
            try:
                finished(exporter, ok, failed, list(items))
            except TypeError:                     # a (exporter, ok, failed) callback
                finished(exporter, ok, failed)

    enabled = lambda items: _accepted(exporter, items)  # noqa: E731

    if not exporter.threaded:

        def run(items: list[GalleryItem]) -> None:
            report(exporter.run(list(items), log), items)

        return oui.Command(
            exporter.label, run=run, enabled=enabled, icon=icon, shortcut=shortcut
        )

    def work(task: oui.Task, items: list[GalleryItem]) -> tuple[int, int]:
        def progress(done: int, total: int) -> None:
            task.report(done / total if total else None, text=f"{done}/{total}")

        return exporter.run(
            items,
            task.emit,
            cancelled=lambda: task.cancelled,
            on_progress=progress,
            set_cancel_hook=task.on_cancel,
        )

    return oui.Command(
        exporter.label,
        prepare=lambda items: list(items),
        work=work,
        item=lambda items, line: log(str(line)),
        done=lambda items, result: report(result, items),
        stopped=lambda items, result: report(result, items),
        enabled=enabled,
        icon=icon,
        shortcut=shortcut,
    )


def action_command(
    label: str,
    callback: ItemsCallback,
    *,
    icon: str | None = None,
    shortcut: str | None = None,
    needs_rows: bool = True,
    enabled: Callable[[list[GalleryItem]], bool | oui.Off] | None = None,
) -> oui.Command:
    """A Command calling ``callback(items)`` in the GUI thread.

    ``needs_rows=False`` makes it show with nothing selected too (in the menu of a
    view's empty space), for actions such as Refresh. ``enabled(items)`` may turn it
    off, with ``oui.Off("why")``.
    """
    return oui.Command(
        label,
        run=lambda items: callback(list(items)),
        icon=icon,
        shortcut=shortcut,
        needs_rows=needs_rows,
        enabled=enabled,
    )
