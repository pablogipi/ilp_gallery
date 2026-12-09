"""Keep a gallery browser's UI state, so it comes back next time.

    from ilp_gallery.gui.persist import bind_state
    bind_state(browser, "motion_clips_panel")      # Houdini / Maya / Nuke / standalone

The state is ``GalleryBrowser.uiState()``: the search, the filters and the tree's
node, the tile width, the pane sizes, the log, the tree's open branches, and by
default the drawer's entries. It's written each time the user changes something,
read back when bound, and, in a host, whenever a scene is opened (the browser
follows it); File > New puts back the defaults the browser had when it was bound.

Where it's kept, by default (``ilp_gallery.gui.stores.scene_store``):

* Houdini: user data on ``/obj``, saved in the .hip
* Maya: ``fileInfo``, saved in the .ma / .mb
* Nuke: a hidden knob on the Root node, saved in the .nk
* standalone: oui's Settings, per user

A node's own state: ``bind_state(browser, "clips", HoudiniParmStore(node_fn, "gallery_ui_state"))``,
then ``binding.restore()`` whenever the panel shows another node. Any object with
``read(key) -> str``, ``write(key, text)`` and optionally ``watch(callback) ->
unwatch`` is a store; the same stores serve the older ``ilp_gallery.ui.persist``.
"""

from __future__ import annotations

import json
import logging
import weakref

from .stores import Store, scene_store

log = logging.getLogger(__name__)


class StateBinding:
    """Keeps one browser's state in a store under one key; see ``bind_state``."""

    def __init__(self, browser, key: str, store: Store, include_drawer: bool) -> None:
        self.key = key
        self.store = store
        self.include_drawer = include_drawer and browser.drawer is not None
        self._browser = weakref.ref(browser)
        self.defaults = browser.uiState(self.include_drawer)     # what File > New goes back to
        self._last = ""
        self._unwatch = store.watch(self._on_scene) if hasattr(store, "watch") else None
        browser.uiStateChanged.connect(self.save)
        if self.include_drawer:
            browser.drawer.entriesChanged.connect(self.save)
        browser.destroyed.connect(self.close)
        self.restore()

    def restore(self) -> None:
        """Apply the stored state; the defaults when there is none or it's broken."""
        b = self._browser()
        if b is None:
            return
        try:
            text = self.store.read(self.key)
        except Exception:
            log.exception("reading the gallery state failed")
            text = ""
        try:
            b.setUiState(text or self.defaults)
        except ValueError:
            b.setUiState(self.defaults)
        self._last = text

    def save(self, *_args) -> None:
        b = self._browser()
        if b is None:
            return
        text = json.dumps(b.uiState(self.include_drawer), sort_keys=True)
        if text == self._last:
            return
        try:
            self.store.write(self.key, text)
            self._last = text
        except Exception:
            log.exception("saving the gallery state failed")

    def _on_scene(self, event: str) -> None:
        b = self._browser()
        if b is None:
            self.close()
        elif event == "clear":
            b.setUiState(self.defaults)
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


def bind_state(browser, key: str, store: Store | None = None, include_drawer: bool = True) -> StateBinding:
    """Restore ``browser``'s state from ``store`` (the open scene by default) and keep it
    there from now on. Call it once the browser's sources and options are set up:
    the state it has then is the default for scenes without a stored one."""
    binding = StateBinding(browser, key, store if store is not None else scene_store(), include_drawer)
    browser._state_binding = binding                  # lives as long as the browser
    return binding
