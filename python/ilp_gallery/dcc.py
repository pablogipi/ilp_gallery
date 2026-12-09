"""Host integration: Houdini, Maya, Nuke and standalone.

Every function imports its host module lazily, so this file is safe to
import anywhere.

    # Houdini (Python Shell / shelf tool)
    from ilp_gallery import dcc; dcc.show("/jobs/lib/clips")

    # Maya (dockable workspace control)
    from ilp_gallery import dcc; dcc.show_maya("/jobs/lib/clips")

    # Nuke (menu.py): register a dockable panel
    from ilp_gallery import dcc; dcc.register_nuke_panel()

Default library when no source is passed: ``$ILP_GALLERY_LIBRARY``
(a JSON file or folder; use ``:`` to separate several).
"""

from __future__ import annotations

from typing import Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QMainWindow, QVBoxLayout, QWidget

from .ui.browser import GalleryBrowser
from .ui.widget import GalleryWidget

_windows: dict[str, QWidget] = {}  # keep references so windows aren't garbage collected


def host() -> str:
    try:
        import hou  # noqa: F401
        return "houdini"
    except ImportError:
        pass
    try:
        import maya.cmds  # noqa: F401
        return "maya"
    except ImportError:
        pass
    try:
        import nuke  # noqa: F401
        return "nuke"
    except ImportError:
        pass
    return "standalone"


def main_window() -> QWidget | None:
    h = host()
    if h == "houdini":
        import hou
        return hou.qt.mainWindow()
    if h == "maya":
        from maya import OpenMayaUI
        from shiboken6 import wrapInstance
        ptr = OpenMayaUI.MQtUtil.mainWindow()
        return wrapInstance(int(ptr), QWidget) if ptr else None
    app = QApplication.instance()
    if app:
        for w in app.topLevelWidgets():
            if isinstance(w, QMainWindow) and w.isVisible():
                return w
    return None


def make_browser(sources: list[str] | None = None, parent: QWidget | None = None,
                 actions: list[tuple[str, Callable]] | None = None, host_defaults: bool = True,
                 **kwargs) -> GalleryBrowser:
    """Full browser (tree, grid, details, export log). Embeddable: it's a QWidget.

    ``host_defaults`` registers the example exporters / drag handlers for the
    current host (see :func:`install_host_defaults`); pass False to set your own.
    """
    b = GalleryBrowser(parent=parent, **kwargs)
    for s in sources if sources is not None else default_sources():
        b.load(s, background=True)
    for label, cb in actions or []:
        b.gallery.add_action(label, cb)
    if host_defaults:
        install_host_defaults(b.gallery)
    return b


def make_widget(sources: list[str] | None = None, parent: QWidget | None = None,
                actions: list[tuple[str, Callable]] | None = None, host_defaults: bool = True,
                **kwargs) -> GalleryWidget:
    """Just the gallery component, for tools that bring their own window."""
    w = GalleryWidget(parent=parent, **kwargs)
    for s in sources if sources is not None else default_sources():
        w.load(s, background=True)
    for label, cb in actions or []:
        w.add_action(label, cb)
    if host_defaults:
        install_host_defaults(w)
    return w


def show(sources: list[str] | str | None = None, name: str = "ILP Gallery",
         actions: list[tuple[str, Callable]] | None = None, **kwargs) -> GalleryBrowser:
    """Open (or raise) the gallery window, parented to the host main window."""
    if isinstance(sources, str):
        sources = [sources]
    win = _windows.get(name)
    if win is not None:
        try:
            win.show()
            win.raise_()
            win.activateWindow()
            return win
        except RuntimeError:  # C++ object deleted
            _windows.pop(name, None)
    win = make_browser(sources, parent=main_window(), actions=actions, **kwargs)
    win.setWindowFlags(win.windowFlags() | Qt.Window)
    win.setWindowTitle(name)
    win.show()
    _windows[name] = win
    return win


from .hosts import (  # noqa: E402,F401  (moved to ilp_gallery.hosts, shared with the oui UI)
    default_sources, houdini_create_file_cops, install_host_defaults, maya_image_planes, media_paths,
    nuke_create_reads,
)


def host_actions() -> list[tuple[str, Callable]]:
    """Deprecated: kept for older scripts. Use install_host_defaults()."""
    return []


def show_maya(sources: list[str] | str | None = None, name: str = "ILPGallery", **kwargs):
    """Dockable Maya workspace control."""
    from maya.app.general.mayaMixin import MayaQWidgetDockableMixin
    from maya import cmds

    if isinstance(sources, str):
        sources = [sources]

    class _Dock(MayaQWidgetDockableMixin, QWidget):
        def __init__(self, parent=None):
            super().__init__(parent=parent)
            self.setObjectName(name)
            self.setWindowTitle("ILP Gallery")
            lay = QVBoxLayout(self)
            lay.setContentsMargins(0, 0, 0, 0)
            self.browser = make_browser(sources, parent=self, **kwargs)
            self.gallery = self.browser.gallery
            lay.addWidget(self.browser)

    ctrl = name + "WorkspaceControl"
    if cmds.workspaceControl(ctrl, exists=True):
        cmds.deleteUI(ctrl)
    dock = _Dock()
    dock.show(dockable=True, area="right", floating=True, width=1400, height=850)
    _windows[name] = dock
    return dock.browser


class NukeGalleryPanel(QWidget):
    """Argument-less widget for nukescripts.panels.registerWidgetAsPanel."""

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.browser = make_browser(parent=self)
        self.gallery = self.browser.gallery
        lay.addWidget(self.browser)


def register_nuke_panel() -> None:
    import nukescripts
    nukescripts.panels.registerWidgetAsPanel(
        "ilp_gallery.dcc.NukeGalleryPanel", "ILP Gallery", "com.ilpvfx.ILPGallery"
    )
