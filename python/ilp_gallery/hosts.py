"""Host examples, shared by both UIs: what a gallery does in Houdini, Maya and Nuke.

Qt-free; each function imports its host lazily, so this module imports anywhere.

* ``default_sources()``: the libraries to show when none is given,
  ``$ILP_GALLERY_LIBRARY`` (a JSON file or folder; ``:`` separates several).
* ``install_host_defaults(gallery)``: example exporters and drag data for the host
  this runs in (Create Read nodes, Create File COPs, Image plane on camera; drops
  carry each item's best file). Works with either UI's gallery.
"""

from __future__ import annotations

import os

from .drag import current_host as host


def default_sources() -> list[str]:
    raw = os.environ.get("ILP_GALLERY_LIBRARY", "")
    return [s for s in raw.split(os.pathsep) if s]


# -- host specific examples ---------------------------------------------------
# These are starting points: each studio wires its own exporters / drag handlers
# with GalleryWidget.register_exporter() and register_drag_handler().

def media_paths(items) -> list[str]:
    """What most hosts want on a drop: the best file per item.

    Megascans assets give their albedo texture (EXR if downloaded, else JPEG);
    everything else gives ``item.path``.
    """
    out = []
    for it in items:
        path = it.path
        if it.metadata.get("source") == "megascans":
            try:
                from .sources.megascans import texture_files
                path = texture_files(it, ["albedo"]).get("albedo", path)
            except (OSError, KeyError, ValueError):
                pass
        out.append(path)
    return out


def nuke_create_reads(items) -> None:
    """Exporter (GUI thread): one Read node per item."""
    import nuke
    for path in media_paths(items):
        n = nuke.createNode("Read", inpanel=False)
        n["file"].fromUserText(path)


def houdini_create_file_cops(items) -> None:
    """Exporter (GUI thread): a File COP per item in the current COP / Copernicus network."""
    import hou
    net = hou.ui.paneTabOfType(hou.paneTabType.NetworkEditor)
    if net is None:
        raise RuntimeError("No network editor open")
    parent = net.pwd()
    if parent.childTypeCategory().name() not in ("Cop2", "Cop"):
        raise RuntimeError("Open a COP / Copernicus network to create File nodes")
    for it, path in zip(items, media_paths(items)):
        node = parent.createNode("file", hou.text.variableName(it.name) if hasattr(hou, "text") else None)
        parm = node.parm("filename") or node.parm("file") or node.parm("filename1")
        if parm is not None:
            parm.set(path)
        node.moveToGoodPosition()


def maya_image_planes(items) -> None:
    """Exporter (GUI thread): image plane on the selected camera (or persp)."""
    from maya import cmds
    cam = (cmds.ls(selection=True, type="transform") or ["persp"])[0]
    for path in media_paths(items):
        cmds.imagePlane(camera=cam, fileName=path)


def install_host_defaults(gallery) -> None:
    """Register example exporters + drag data for the host we're running in.

    Drags always carry file URLs + text (Nuke and Houdini accept file drops; text
    drops fill path parameters). Megascans drags carry the albedo texture.
    """
    gallery.register_drag_handler(media_paths)
    h = host()
    if h == "nuke":
        gallery.register_exporter(nuke_create_reads, label="Create Read nodes", batch=True, threaded=False)
    elif h == "houdini":
        gallery.register_exporter(houdini_create_file_cops, label="Create File COPs", batch=True,
                                  threaded=False)
    elif h == "maya":
        gallery.register_exporter(maya_image_planes, label="Image plane on camera", batch=True,
                                  threaded=False)
