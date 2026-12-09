"""The oui gallery in a host: floating over Houdini, Maya or Nuke, or docked in a panel.

Every host module is imported lazily, so this imports anywhere::

    from ilp_gallery.gui import dcc
    dcc.show("/jobs/lib/clips")                 # floating, over the host's main window
    dcc.show(docked=True)                       # docked: Houdini's parameters pane,
                                                # Maya's right side, Nuke's Properties

Docking goes through ``oui.dcc.<host>.dock``, which makes the panel again from an
importable function with no arguments, so a tool docks its own gallery with its
own function::

    # my_tool/ui.py
    def clips_panel():
        window = dcc.window("Motion clips", embedded=True, sources=["/jobs/lib/clips"])
        window.gallery.register_exporter(...)
        return window

    dcc.dock(clips_panel, name="my_tool_clips", title="Motion clips")

``gallery_panel`` is that function for the plain gallery of ``$ILP_GALLERY_LIBRARY``.

A Houdini Python Panel returns ``PaneHolder(make)`` rather than the window itself:
Houdini goes over a pane's widgets while it sets the pane up, and an oui search box
lost its clear button to it. The holder builds the window just after::

    def onCreateInterface():
        return dcc.PaneHolder(my_tool.clips_panel)
In a host, the window follows the host's text size (``match_host_font``), and its
UI state is kept in the open scene (``bind_state``).
"""

from __future__ import annotations

import importlib
from typing import Callable, Iterable

import oui
from PySide6 import QtCore, QtWidgets

from ..drag import current_host as host
from ..hosts import default_sources, install_host_defaults
from .browser import GalleryWindow
from .persist import bind_state

_windows: dict[str, GalleryWindow] = {}    # floating windows, kept alive and raised again


class PaneHolder(QtWidgets.QWidget):
    """What a host's Python Panel returns: an empty widget the panel is built into
    on the next pass of the event loop, once the host has set the pane up (Houdini
    changes a new pane's widgets: an oui search box lost its clear button to it).

    ``content`` is the panel once built (None before); ``ready`` says when.
    """

    ready = QtCore.Signal(object)

    def __init__(self, make: Callable[[], QtWidgets.QWidget], parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self.content: QtWidgets.QWidget | None = None
        self._make = make
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        QtCore.QTimer.singleShot(0, self._build)

    def build(self) -> QtWidgets.QWidget:
        """Build the panel now (once): for code that can't wait for the event loop."""
        if self.content is None:
            self.content = self._make()
            self.layout().addWidget(self.content)
            self.ready.emit(self.content)
        return self.content

    def _build(self) -> None:
        try:
            self.build()
        except RuntimeError:                       # the pane closed before it was built
            pass


def host_module(name: str | None = None):
    """``oui.dcc.houdini`` / ``maya`` / ``nuke`` for the host this runs in, or None."""
    name = name or host()
    if name not in ("houdini", "maya", "nuke"):
        return None
    return importlib.import_module(f"oui.dcc.{name}")


def window(
    title: str = "ILP Gallery",
    *,
    sources: Iterable[str] | str | None = None,
    embedded: bool = False,
    host_defaults: bool = True,
    state_key: str | None = None,
    parent: QtWidgets.QWidget | None = None,
    **browser,
) -> GalleryWindow:
    """A gallery window: ``sources`` loaded (``$ILP_GALLERY_LIBRARY`` by default), the
    host's example exporters and drag data, and its UI state kept under
    ``state_key`` (in the open scene in a host; per user standalone).

    ``browser``: ``GalleryBrowser`` arguments (``drawer=``, ``title=``, ...).
    """
    in_host = host() != "standalone"
    win = GalleryWindow(title=title, embedded=embedded, match_host_font=in_host,
                        browser=browser or None, parent=parent)
    if isinstance(sources, str):
        sources = [sources]
    for src in (sources if sources is not None else default_sources()):
        win.gallery.load(src)
    if host_defaults:
        install_host_defaults(win.gallery)
    if state_key:
        bind_state(win.browser, state_key)
    return win


def gallery_panel() -> GalleryWindow:
    """The plain gallery, embedded: what ``show(docked=True)`` docks."""
    return window("ILP Gallery", embedded=True, state_key="ilp_gallery_panel")


def dock(make: Callable[[], QtWidgets.QWidget], *, name: str, title: str, where: str | None = None, **kw):
    """Dock ``make()`` in the host's panel (``oui.dcc.<host>.dock``): Houdini's
    parameters pane, Maya's right side, Nuke's Properties by default; ``where`` names
    another. ``make`` must be a module-level function. Returns the window made."""
    mod = host_module()
    if mod is None:
        raise RuntimeError("Docking needs Houdini, Maya or Nuke; standalone, use show().")
    if where is not None:
        kw["where"] = where
    return mod.dock(make, name=name, title=title, **kw)


def show(
    sources: Iterable[str] | str | None = None,
    *,
    title: str = "ILP Gallery",
    name: str = "ilp_gallery",
    docked: bool = False,
    **browser,
) -> GalleryWindow:
    """Open the gallery (or raise the one already open under ``name``): floating over
    the host's main window, or ``docked`` in its panel (``gallery_panel``)."""
    if docked:
        if sources is not None or browser:
            raise ValueError("A docked gallery is made by a function: write one and call dock() with it.")
        return dock(gallery_panel, name=name, title=title)
    win = _windows.get(name)
    if win is not None:
        try:
            win.show()
            win.raise_()
            win.activateWindow()
            return win
        except RuntimeError:                       # its C++ side was deleted
            _windows.pop(name, None)
    win = window(title, sources=sources, parent=oui.host_window(), state_key=name, **browser)
    win.show()
    _windows[name] = win
    return win
