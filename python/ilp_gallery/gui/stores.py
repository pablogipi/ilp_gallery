"""Where a gallery keeps what it remembers: favourites, UI state.

A store is anything with ``read(key) -> str`` and ``write(key, text)``: the text is
JSON the gallery writes and reads back. The same protocol as the older
``ilp_gallery.ui.persist`` stores, so a Houdini node or scene store written for
one works for the other.

* ``SettingsStore`` (default): per user, in oui's ``Settings`` file
  (``~/.config/oui/settings.conf``), under the package ``ilp_gallery``. Writes run
  in oui's worker, so a file lock never holds the GUI.
* ``MemoryStore``: in memory, for tests or a host that saves ``data`` itself.
"""

from __future__ import annotations

import re
from typing import Protocol

import oui


class Store(Protocol):
    def read(self, key: str) -> str: ...

    def write(self, key: str, text: str) -> None: ...


def settings_key(key: str) -> str:
    """``key`` as an oui Settings key: lower case letters, digits, ``_ . -``."""
    clean = re.sub(r"[^a-z0-9_.-]+", "_", key.lower()).strip("._-")
    return clean or "default"


class SettingsStore:
    """Per user, in oui's Settings under ``package``."""

    def __init__(self, package: str = "ilp_gallery") -> None:
        self.package = package
        self._settings = oui.Settings(package)

    def read(self, key: str) -> str:
        value = self._settings.get(settings_key(key), "")
        return value if isinstance(value, str) else ""

    def write(self, key: str, text: str) -> None:
        self._settings.set(settings_key(key), text)


class MemoryStore:
    """In memory: ``data`` is ``{key: text}``."""

    def __init__(self) -> None:
        self.data: dict[str, str] = {}

    def read(self, key: str) -> str:
        return self.data.get(key, "")

    def write(self, key: str, text: str) -> None:
        self.data[key] = text
