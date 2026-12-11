"""The standalone gallery app on oui: what ``ilp_gallery [library.json ...]`` opens.

An oui Window with the gallery, a Gallery menu (Open library…, Settings…, Reload,
Rescan) and its settings in oui's Settings (package ``ilp_gallery``):

* ``app.export_command``: the export command template (``ILP_GALLERY_EXPORT_CMD``)
* ``app.view_command``: the view command (``ILP_GALLERY_PREVIEW_CMD``; ``rv {previews}``)
* ``app.sources``: the libraries opened with no argument (``ILP_GALLERY_LIBRARY``),
  ``:`` separated

A setting left empty falls back to its environment variable. The window's UI state
(search, tree node, sizes, drawer) comes back next time.
"""

from __future__ import annotations

import os
import shutil
from typing import Iterable

import oui
from PySide6 import QtWidgets

from .browser import GalleryWindow
from .persist import bind_state
from .stores import SettingsStore

PACKAGE = "ilp_gallery"
ENV = {
    "export_command": "ILP_GALLERY_EXPORT_CMD",
    "view_command": "ILP_GALLERY_PREVIEW_CMD",
    "sources": "ILP_GALLERY_LIBRARY",
}


ENV_ALIASES = {"view_command": ("ILP_GALLERY_VIEW_COMMAND",)}    # the old window's name


def default_view_command() -> str:
    """RV: ``rv {previews}`` when it's on PATH, else through rez when that's there (a
    host's environment rarely has RV in it), else ``rv {previews}`` anyway, so View is
    always offered and a missing player says so in the log."""
    if shutil.which("rv"):
        return "rv {previews}"
    if shutil.which("rez-env"):
        return "rez-env rv -- rv {previews}"
    return "rv {previews}"


def setting(name: str) -> str:
    """An app setting: what the user saved, else its environment variable, else the default."""
    saved = oui.Settings(PACKAGE).get(f"app.{name}", "")
    if saved:
        return saved
    for var in (ENV.get(name, ""), *ENV_ALIASES.get(name, ())):
        env = os.environ.get(var, "") if var else ""
        if env:
            return env
    return default_view_command() if name == "view_command" else ""


def set_setting(name: str, value: str) -> None:
    oui.Settings(PACKAGE).set(f"app.{name}", value.strip())


def sources_setting() -> list[str]:
    return [s for s in setting("sources").split(os.pathsep) if s]


class SettingsDialog(oui.Dialog):
    """The app's settings: export command, view command, default libraries."""

    def __init__(self, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__("Gallery settings", PACKAGE, width="lg", parent=parent)
        self.export = QtWidgets.QLineEdit(setting("export_command"))
        self.export.setPlaceholderText("stockpile export --asset {asset_dir}")
        self.view = QtWidgets.QLineEdit(setting("view_command"))
        self.view.setPlaceholderText("rv {previews}")
        self.sources = QtWidgets.QLineEdit(setting("sources"))
        self.sources.setPlaceholderText(f"library JSON files or folders, '{os.pathsep}' separated")
        self.body.addWidget(oui.Field(
            "Export command", self.export, note="Optional",
            description="Runs once per item through the shell; output goes to the log. "
                        "{id} {name} {path} {asset_dir} {json} {type_label} {thumbnail} {preview} "
                        "and any metadata key, e.g. {movie}."))
        self.body.addWidget(oui.Field(
            "View command", self.view, note="Optional",
            description="Opens items in a player: {previews} puts every selected item in one call."))
        self.body.addWidget(oui.Field(
            "Default libraries", self.sources, note="Optional",
            description="Opened when the gallery starts without a library on the command line."))
        self.addButton("Cancel", variant="ghost", role="reject")
        self.addButton("Save", variant="primary", role="accept")

    def save(self) -> None:
        set_setting("export_command", self.export.text())
        set_setting("view_command", self.view.text())
        set_setting("sources", self.sources.text())


class GalleryApp(GalleryWindow):
    """The standalone gallery window, with its Gallery menu and settings."""

    def __init__(self, sources: Iterable[str] = (), *, recursive: bool = False, query: str = "") -> None:
        super().__init__(title="ILP Gallery", package=PACKAGE, browser={"drawer": True})
        g = self.gallery
        self.open_command = oui.Command("Open library…", icon="UI_folder_open", needs_rows=False,
                                        shortcut="Ctrl+O", run=lambda items: self.open_library())
        self.settings_command = oui.Command("Settings…", icon="UI_settings", needs_rows=False,
                                            run=lambda items: self.open_settings())
        self.addMenu("Gallery", commands=[
            oui.Section([self.open_command]),
            oui.Section([self.browser.reload_command, g.rescan_command()]),
            oui.Section([self.settings_command]),
            *([oui.Section([self.quit_command])] if self.quit_command is not None else []),
        ])
        self.apply_settings()
        sources = list(sources) or sources_setting()
        for src in sources:
            g.load(src, recursive=recursive)
        if not sources:
            g.logMessage.emit("No library loaded: open one (Gallery › Open library…) or set one in Settings.")
        bind_state(self.browser, "app", SettingsStore(PACKAGE))
        if query:
            g.set_query(query)

    def _build_file_menu(self) -> None:
        pass                                       # Quit goes at the end of the Gallery menu

    def apply_settings(self) -> None:
        self.gallery.command_template = setting("export_command")
        self.gallery.set_view_command(setting("view_command"))
        self.gallery.commandsChanged.emit()

    def open_settings(self) -> bool:
        dialog = SettingsDialog(self)
        try:
            if dialog.exec() == QtWidgets.QDialog.DialogCode.Accepted:
                dialog.save()
                self.apply_settings()
                return True
            return False
        finally:
            dialog.deleteLater()

    def open_library(self) -> str | None:
        path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Open library", "", "Library JSON (*.json)")
        if path:
            self.gallery.load(path)
            return path
        return None


def run(sources: Iterable[str] = (), *, recursive: bool = False, query: str = "") -> int:
    """Open the app and run until it's closed."""
    app = oui.standalone()
    window = GalleryApp(sources, recursive=recursive, query=query)
    window.show()
    return app.exec()
