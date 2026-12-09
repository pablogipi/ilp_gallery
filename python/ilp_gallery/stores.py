"""Where a gallery keeps its state in a host's scene: Houdini, Maya, Nuke.

Qt-free, shared by both UIs. A store is anything with ``read(key) -> str``,
``write(key, text)`` and optionally ``watch(callback) -> unwatch``, where
``callback("load" | "clear")`` is called after a scene is opened / cleared.

* ``HoudiniStore``: user data on ``/obj``, saved in the .hip
* ``HoudiniParmStore``: a string parameter of a node (a node's own gallery state)
* ``MayaStore``: ``fileInfo``, saved in the .ma / .mb
* ``NukeStore``: a hidden text knob on the Root node, saved in the .nk
* ``MemoryStore``: in memory, for tests or a host that saves ``data`` itself

``host_store()`` is the one for the host this runs in, or None outside a DCC.
"""

from __future__ import annotations

import base64
from typing import Callable

PREFIX = "ilp_gallery_"


def _key(key: str) -> str:
    return PREFIX + "".join(c if c.isalnum() else "_" for c in key)


def _encode(text: str) -> str:          # Maya / Nuke escape quotes and newlines their own way
    return base64.b64encode(text.encode("utf-8")).decode("ascii")


def _decode(text: str) -> str:
    try:
        return base64.b64decode(text.encode("ascii"), validate=True).decode("utf-8")
    except Exception:
        return text                     # plain JSON (written by hand)


class HoudiniStore:
    def _node(self):
        import hou
        return hou.node("/obj") or hou.node("/")

    def read(self, key: str) -> str:
        return self._node().userData(_key(key)) or ""

    def write(self, key: str, text: str) -> None:
        self._node().setUserData(_key(key), text)

    def watch(self, callback: Callable[[str], None]) -> Callable[[], None]:
        import hou
        events = {hou.hipFileEventType.AfterLoad: "load", hou.hipFileEventType.AfterClear: "clear"}

        def on_event(event_type):
            if event_type in events:
                callback(events[event_type])
        hou.hipFile.addEventCallback(on_event)
        return lambda: hou.hipFile.removeEventCallback(on_event)


class MayaStore:
    def read(self, key: str) -> str:
        import maya.cmds as cmds
        found = cmds.fileInfo(_key(key), query=True)
        return _decode(found[0]) if found else ""

    def write(self, key: str, text: str) -> None:
        import maya.cmds as cmds
        cmds.fileInfo(_key(key), _encode(text))

    def watch(self, callback: Callable[[str], None]) -> Callable[[], None]:
        import maya.cmds as cmds
        jobs = [cmds.scriptJob(event=["SceneOpened", lambda: callback("load")]),
                cmds.scriptJob(event=["NewSceneOpened", lambda: callback("clear")])]

        def unwatch():
            for job in jobs:
                if cmds.scriptJob(exists=job):
                    cmds.scriptJob(kill=job, force=True)
        return unwatch


class NukeStore:
    def _knob(self, key: str, create: bool):
        import nuke
        root = nuke.root()
        knob = root.knob(_key(key))
        if knob is None and create:
            knob = nuke.String_Knob(_key(key), _key(key))
            knob.setFlag(nuke.INVISIBLE)
            root.addKnob(knob)
        return knob

    def read(self, key: str) -> str:
        knob = self._knob(key, create=False)
        return _decode(knob.value()) if knob is not None and knob.value() else ""

    def write(self, key: str, text: str) -> None:
        self._knob(key, create=True).setValue(_encode(text))

    def watch(self, callback: Callable[[str], None]) -> Callable[[], None]:
        import nuke

        def on_load():
            callback("load")

        def on_close():
            callback("clear")
        nuke.addOnScriptLoad(on_load, nodeClass="Root")
        nuke.addOnScriptClose(on_close, nodeClass="Root")

        def unwatch():
            nuke.removeOnScriptLoad(on_load, nodeClass="Root")
            nuke.removeOnScriptClose(on_close, nodeClass="Root")
        return unwatch


class HoudiniParmStore:
    """A string parameter of a node the host picks (e.g. the node a Parameters-pane
    panel shows). ``node`` is a hou.Node or a callable returning one (or None); the
    write isn't an undo step. With a callable, call ``binding.restore()`` whenever
    the node changes."""

    def __init__(self, node, parm: str = "gallery_ui_state") -> None:
        self._node = node if callable(node) else (lambda: node)
        self.parm = parm

    def _parm(self):
        node = self._node()
        return node.parm(self.parm) if node is not None else None

    def read(self, key: str) -> str:
        p = self._parm()
        return p.evalAsString() if p is not None else ""

    def write(self, key: str, text: str) -> None:
        import hou
        p = self._parm()
        if p is not None:
            with hou.undos.disabler():          # UI state isn't an undoable edit
                p.set(text)


class MemoryStore:
    """In memory: tests, or a host that persists ``data`` itself."""

    def __init__(self) -> None:
        self.data: dict[str, str] = {}
        self._callbacks: list[Callable[[str], None]] = []

    def read(self, key: str) -> str:
        return self.data.get(key, "")

    def write(self, key: str, text: str) -> None:
        self.data[key] = text

    def watch(self, callback):
        self._callbacks.append(callback)
        return lambda: self._callbacks.remove(callback)

    def emit(self, event: str) -> None:            # simulate a scene load / clear
        for cb in list(self._callbacks):
            cb(event)


def host_store():
    """The scene store for the host this runs in; None standalone."""
    from .drag import current_host

    return {"houdini": HoudiniStore, "maya": MayaStore, "nuke": NukeStore}.get(current_host(), lambda: None)()
