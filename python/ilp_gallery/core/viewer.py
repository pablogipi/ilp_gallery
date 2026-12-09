"""View: open items in an external player (RV, mrViewer, a browser), detached.

Qt-free. A view command is a template like the export command, with two more
placeholders:

* ``{preview}``: what to play for one item: its ``view_field`` value when set
  (e.g. ``"movie"``), else the item if it's a movie or GIF, else its ``preview``;
* ``{previews}``: all chosen items' at once, quoted: ``"rv {previews}"`` opens one
  RV with every clip.

Where RV comes from rez: ``"rez-env rv -- rv {previews}"``. The player runs
detached; ``Launch.failure()`` reports one that exited with an error right away
(``"rv: not found"`` and the like).
"""

from __future__ import annotations

import os
import shlex
import subprocess
import tempfile
from dataclasses import dataclass, field
from typing import IO

from .exporters import BUILTIN_FIELDS, format_command, template_keys
from .item import GalleryItem

NOT_FOUND_HINT = ' (not found: is it on PATH here? With rez, e.g. "rez-env rv -- rv {previews}")'


@dataclass
class Launch:
    """A started player: its command line, and a way to ask if it failed."""

    command: str
    process: subprocess.Popen
    _err: IO[str] = field(repr=False)

    def failure(self) -> str | None:
        """The error, if the player has already exited with one; None otherwise.
        Closes the captured output either way: ask once, a little after starting."""
        try:
            code = self.process.poll()
            if not code:
                return None
            self._err.seek(0)
            tail = " | ".join(line.strip() for line in self._err.read().splitlines()[-3:] if line.strip())
            return (f"exit code {code}: {self.command}" + (f": {tail}" if tail else "")
                    + (NOT_FOUND_HINT if code == 127 else ""))
        finally:
            self._err.close()


@dataclass
class Viewer:
    """A view command.

    Args:
        template: The command template; "" for no viewing.
        shell: Run it through the shell (one string) or split it.
        field: The item field holding what to play, instead of its movie or preview.
    """

    template: str = ""
    shell: bool = True
    field: str | None = None

    def __bool__(self) -> bool:
        return bool(self.template.strip())

    def media(self, item: GalleryItem) -> str:
        """The file ``{preview}`` is for ``item``; "" when there is none."""
        if self.field:
            try:
                value = item.value(self.field)
            except KeyError:
                return ""
            return os.path.expandvars(os.path.expanduser(str(value))) if value else ""
        return (item.motion or (item.preview, ""))[0] or item.preview or ""

    def can_view(self, item: GalleryItem | None) -> bool:
        """Whether the command has what it needs for ``item``: something to play for
        ``{preview}`` / ``{previews}``, and the metadata keys it names."""
        if not self or item is None:
            return False
        for key in template_keys(self.template):
            if key in ("preview", "previews"):
                if not self.media(item):
                    return False
            elif key not in BUILTIN_FIELDS and not item.metadata.get(key):
                return False
        return True

    def commands(self, items: list[GalleryItem]) -> list[str]:
        """The command lines that view ``items`` (those it can view)."""
        items = [it for it in items if self.can_view(it)]
        if not items:
            return []

        def literal(text: str) -> str:              # a value placed into a template
            return text.replace("{", "{{").replace("}", "}}")

        template = self.template.strip()
        if "{previews}" in template:
            joined = " ".join(shlex.quote(self.media(it)) for it in items)
            return [format_command(template.replace("{previews}", literal(joined)), items[0])]
        return [format_command(template.replace("{preview}", literal(shlex.quote(self.media(it)))), it)
                for it in items]

    def launch(self, command: str) -> Launch:
        """Start ``command`` detached. Raises OSError / ValueError when it can't start."""
        # stderr to a file, not a pipe: nobody reads a pipe, but a quick failure is reported
        err = tempfile.TemporaryFile(mode="w+")
        try:
            if self.shell:
                proc = subprocess.Popen(command, shell=True, stdin=subprocess.DEVNULL,
                                        stdout=subprocess.DEVNULL, stderr=err, start_new_session=True)
            else:
                proc = subprocess.Popen(shlex.split(command), stdin=subprocess.DEVNULL,
                                        stdout=subprocess.DEVNULL, stderr=err, start_new_session=True)
        except Exception:
            err.close()
            raise
        return Launch(command, proc, err)
