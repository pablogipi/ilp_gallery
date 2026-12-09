"""Keep a gallery's UI state in the open scene, so it comes back with the file.

    from ilp_gallery.ui.persist import bind_state
    bind_state(gallery, "motion_clips_panel")      # Houdini / Maya / Nuke / standalone

The state is :meth:`GalleryWidget.ui_state` (search, category, collapsed panes,
sizes) plus, by default, the drawer's entries. It's written to the scene each
time the user changes something, and read back when the gallery is built and
whenever a scene is opened (the gallery follows it); File > New resets it to the
defaults the gallery had when it was bound.

Where it's kept (one entry per key):

* Houdini: user data on ``/obj``, saved in the .hip
* Maya: ``fileInfo``, saved in the .ma / .mb
* Nuke: a hidden text knob on the Root node, saved in the .nk
* standalone: QSettings (per user, not per scene)

A node's parameter: ``HoudiniParmStore(node_or_callable, "gallery_ui_state")``.
A host with another place (a database, a file) passes its own store:
any object with ``read(key) -> str``, ``write(key, text)`` and optionally
``watch(callback) -> unwatch``, where ``callback("load" | "clear")`` is called
after a scene is opened / cleared.
"""

from __future__ import annotations

import json
import logging
import weakref

log = logging.getLogger(__name__)

from ..stores import (  # noqa: E402,F401  (moved to ilp_gallery.stores, shared by both UIs)
    PREFIX, HoudiniParmStore, HoudiniStore, MayaStore, MemoryStore, NukeStore, _decode, _encode, _key,
)


class SettingsStore:
    """Per user, not per scene: for standalone galleries."""

    def __init__(self, org: str = "ILP", app: str = "ILPGallery") -> None:
        from PySide6.QtCore import QSettings
        self._settings = QSettings(org, app)

    def read(self, key: str) -> str:
        return str(self._settings.value(f"ui_state/{key}", "") or "")

    def write(self, key: str, text: str) -> None:
        self._settings.setValue(f"ui_state/{key}", text)


def scene_store():
    """The store for the host this runs in (see the module docstring)."""
    from ..dcc import host
    return {"houdini": HoudiniStore, "maya": MayaStore, "nuke": NukeStore}.get(host(), SettingsStore)()


class StateBinding:
    """Keeps one gallery's state in a store under one key; see :func:`bind_state`."""

    def __init__(self, gallery, key: str, store, include_drawer: bool) -> None:
        self.key = key
        self.store = store
        self.include_drawer = include_drawer
        self._gallery = weakref.ref(gallery)
        self.defaults = gallery.ui_state(include_drawer)      # what File > New goes back to
        self._last = ""
        self._unwatch = store.watch(self._on_scene) if hasattr(store, "watch") else None
        gallery.uiStateChanged.connect(self.save)
        if include_drawer:
            gallery.drawerChanged.connect(self.save)
        gallery.destroyed.connect(self.close)
        self.restore()

    def restore(self) -> None:
        """Apply the stored state (the defaults when there is none or it's broken)."""
        g = self._gallery()
        if g is None:
            return
        try:
            text = self.store.read(self.key)
        except Exception:
            log.exception("reading the gallery state failed")
            text = ""
        try:
            g.set_ui_state(text or self.defaults)
        except ValueError:
            g.set_ui_state(self.defaults)
        self._last = text

    def save(self, *_args) -> None:
        g = self._gallery()
        if g is None:
            return
        text = json.dumps(g.ui_state(self.include_drawer), sort_keys=True)
        if text == self._last:
            return
        try:
            self.store.write(self.key, text)
            self._last = text
        except Exception:
            log.exception("saving the gallery state failed")

    def _on_scene(self, event: str) -> None:
        g = self._gallery()
        if g is None:
            self.close()
        elif event == "clear":
            g.set_ui_state(self.defaults)
            self._last = ""
        else:
            self.restore()

    def close(self, *_args) -> None:
        if self._unwatch is not None:
            try:
                self._unwatch()
            except Exception:
                pass
            self._unwatch = None


def bind_state(gallery, key: str, store=None, include_drawer: bool = True) -> StateBinding:
    """Restore ``gallery``'s state from ``store`` (default: the open scene, see
    :func:`scene_store`) and keep it there from now on. Call it once the gallery's
    sources and options are set up: the state it has then is the default for
    scenes without a stored one."""
    binding = StateBinding(gallery, key, store or scene_store(), include_drawer)
    gallery._state_binding = binding                    # lives as long as the gallery
    return binding
