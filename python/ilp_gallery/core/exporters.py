"""Exporters: callbacks that run on gallery items, and the shell-command exporter.

Qt-free, so exporters can be built and tested without a UI; the gallery UI turns
each one into an ``oui.Command`` (see ``ilp_gallery.gui.commands``).

::

    def ingest(json_file, log):              # `log` is optional: add it to get the Export log
        log(f"ingesting {json_file}")
        my_pipeline.ingest_megascans(json_file)

    gallery.register_exporter(ingest, label="Ingest into project", arg="json", default=True)

* ``arg`` picks what the callback receives per item: ``"item"`` (the GalleryItem),
  a field (``"path"``, ``"id"``, ``"name"``, ``"thumbnail"``) or a metadata key
  (``"json"``, ``"asset_dir"``, anything your source put in ``metadata``).
* ``batch=True`` calls it once with the list of values instead of once per item.
* ``threaded=True`` (default) runs it on a worker thread so the UI stays responsive
  and Stop works between items. Use ``threaded=False`` for code that must run on
  the host's main thread (``hou``, ``maya.cmds``, ``nuke`` scene edits).
* ``sources=["megascans"]`` limits it to items from those data sources.
* Return ``False`` or raise to mark the item as failed. ``print`` output is not
  captured; use ``log``.

Command templates (``CommandExporter``, the Settings "Export command")::

    stockpile export --asset {asset_dir}
    python /tools/ms_export.py --id {id} --json {json}

Placeholders: {id} {name} {path} {asset_dir} {json} {type} {type_label}
{thumbnail} {preview}, plus every plain metadata value. Values are shell-quoted.
"""

from __future__ import annotations

import inspect
import os
import shlex
import signal
import string
import subprocess
import traceback
from dataclasses import dataclass
from typing import Callable

from .item import GalleryItem


class _Fields(dict):
    def __missing__(self, key):
        return "{" + key + "}"  # unknown placeholders are left as-is


BUILTIN_FIELDS = ("id", "name", "path", "type", "asset_dir", "json", "type_label", "thumbnail", "preview")


def item_fields(item: GalleryItem) -> dict[str, str]:
    """Values for command placeholders: the built-in fields, plus every metadata key
    with a plain value (``{movie}``, ``{sg_id}``...). Built-in names take priority."""
    m = item.metadata
    fields = {
        "id": item.id, "name": item.name, "path": item.path, "type": item.type,
        "asset_dir": m.get("asset_dir") or os.path.dirname(item.path),
        "json": m.get("json") or "", "type_label": m.get("type_label") or item.type,
        "thumbnail": item.thumbnail or "",
        "preview": (item.motion or (item.preview, ""))[0] or item.preview,
    }
    for key, value in m.items():
        if key not in fields and isinstance(value, (str, int, float)) and not isinstance(value, bool):
            fields[key] = value
    return fields


def template_keys(template: str) -> set[str]:
    """Placeholder names used in a command template ("rv {movie}" -> {"movie"})."""
    try:
        return {name for _, name, _, _ in string.Formatter().parse(template) if name}
    except ValueError:                      # unbalanced braces: treat as no placeholders
        return set()


def format_command(template: str, item: GalleryItem) -> str:
    """``template`` with the item's values filled in, each shell-quoted, so the result
    is a valid shell command line."""
    fields = _Fields({k: shlex.quote(str(v)) for k, v in item_fields(item).items()})
    return template.format_map(fields)


def start_command(cmd: str, shell: bool = True, **popen_kw) -> subprocess.Popen:
    """Start a formatted command line in its own process group.

    ``shell=True`` runs it through ``/bin/sh -c`` as one string: PATH lookups,
    environment variables, ``&&`` and pipes work, and wrapper scripts without a
    ``#!`` line run. Never a *list* with a shell: ``sh`` would run only the first word
    and hand the rest to the shell itself, so the program starts with no arguments.
    ``shell=False`` splits the line and runs the program directly."""
    if shell:
        return subprocess.Popen(cmd, shell=True, start_new_session=True, **popen_kw)
    return subprocess.Popen(shlex.split(cmd), start_new_session=True, **popen_kw)


def kill_command(proc: subprocess.Popen) -> None:
    """Kill a command started with :func:`start_command`, and what it started (with a
    shell, ``proc`` is the shell, not the program)."""
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except (OSError, AttributeError):
        proc.kill()


def _accepts_kw(fn: Callable, name: str) -> bool:
    try:
        sig = inspect.signature(fn)
    except (TypeError, ValueError):
        return False
    return name in sig.parameters or any(p.kind is p.VAR_KEYWORD for p in sig.parameters.values())


@dataclass
class Exporter:
    fn: Callable
    label: str = "Export"
    arg: str = "item"
    batch: bool = False
    threaded: bool = True
    sources: tuple[str, ...] | None = None
    success: "str | Callable[[list[GalleryItem], int, int], str] | None" = None

    def message(self, items: list[GalleryItem], ok: int, failed: int) -> str:
        """What to tell the user once it ran on ``items`` (``ok`` done, ``failed`` not).

        ``success`` is a template with ``{label}``, ``{count}`` (how many went well),
        ``{failed}``, ``{name}`` (the first item's name) and ``{names}`` (the first few),
        or a function ``(items, ok, failed) -> str``; None says "<label>: <names> done".
        Failures always say how many failed, after it."""
        items = [it for it in items if self.accepts(it)]
        names = ", ".join(it.name for it in items[:3]) + ("…" if len(items) > 3 else "")
        fields = {"label": self.label, "count": ok, "failed": failed,
                  "name": items[0].name if items else "", "names": names}
        if ok:
            if callable(self.success):
                text = self.success(items, ok, failed)
            else:
                try:
                    text = (self.success or "{label}: {names} done").format(**fields)
                except (KeyError, IndexError, ValueError):
                    text = str(self.success)
        else:
            text = f"{self.label} failed"
        if failed:
            text += f" ({failed} failed: see the Log)" if ok else f" for {failed}: see the Log"
        return text

    def accepts(self, item: GalleryItem) -> bool:
        if self.sources is not None and item.source not in self.sources:
            return False
        try:
            item.value(self.arg)
        except KeyError:
            return False
        return True

    def run(self, items: list[GalleryItem], log: Callable[[str], None],
            cancelled: Callable[[], bool] = lambda: False, on_progress=None,
            set_cancel_hook=None) -> tuple[int, int]:
        """Run on ``items``. Returns (ok, failed). Never raises."""
        items = [it for it in items if self.accepts(it)]
        kw = {"log": log} if _accepts_kw(self.fn, "log") else {}
        ok = failed = 0
        batches = [items] if self.batch else [[it] for it in items]
        for n, batch in enumerate(batches, 1):
            if cancelled():
                log("Export stopped.")
                break
            values = [it.value(self.arg) for it in batch]
            if not self.batch:
                log(f"[{n}/{len(batches)}] {batch[0].name} ({batch[0].id})")
            try:
                result = self.fn(values if self.batch else values[0], **kw)
            except Exception as exc:  # report and carry on with the next item
                err = "".join(traceback.format_exception(exc))
                log(err)
                log(f"   ERROR {type(exc).__name__}: {exc}")
                result = False
            if result is False:
                failed += len(batch)
            else:
                ok += len(batch)
            if on_progress:
                on_progress(n, len(batches))
        log(f"{self.label}: {ok} ok, {failed} failed.")
        return ok, failed


class CommandExporter(Exporter):
    """Runs a shell-free command template per item (the Settings "Export command")."""

    def __init__(self, template: str, label: str = "Run export command", shell: bool = True) -> None:
        super().__init__(fn=self._run_one, label=label, arg="item", threaded=True)
        self.template = template
        self.shell = shell
        self._proc: subprocess.Popen | None = None

    def _run_one(self, item: GalleryItem, log) -> bool:
        cmd = format_command(self.template, item)
        log(f"$ {cmd}")
        try:
            self._proc = start_command(cmd, self.shell, stdout=subprocess.PIPE,
                                       stderr=subprocess.STDOUT, text=True, bufsize=1)
        except OSError as exc:
            log(f"   failed to start: {exc}")
            return False
        if self._cancelled:
            kill_command(self._proc)
        for line in self._proc.stdout:
            log("   " + line.rstrip())
        rc = self._proc.wait()
        self._proc = None
        if rc and not self._cancelled:
            log(f"   exit code {rc}")
            return False
        return True

    _cancelled = False

    def run(self, items, log, cancelled=lambda: False, on_progress=None, set_cancel_hook=None):
        self._cancelled = False

        def kill():
            self._cancelled = True
            if self._proc:
                kill_command(self._proc)
        if set_cancel_hook:
            set_cancel_hook(kill)
        return super().run(items, log, cancelled, on_progress)
