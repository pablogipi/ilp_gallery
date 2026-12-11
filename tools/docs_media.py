"""Makes the pictures in ilp_gallery's docs (docs/media/) from the demo library.

    python tools/docs_media.py                 # makes the demo library in a temp folder
    python tools/docs_media.py /tmp/gallery_demo/library.json

Needs ffmpeg for the demo library (examples/make_demo_library.py). Runs offscreen.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
MEDIA = os.path.join(ROOT, "docs", "media")


class _Memory:
    """Favourites kept for the run, not in the user's settings."""
    def __init__(self):
        self.data = {}

    def read(self, key):
        return self.data.get(key, "")

    def write(self, key, text):
        self.data[key] = text


def main(library: str | None) -> None:
    if library is None:
        out = tempfile.mkdtemp(prefix="gallery_demo_")
        subprocess.run([sys.executable, os.path.join(ROOT, "examples", "make_demo_library.py"), out],
                       check=True, stdout=subprocess.DEVNULL)
        library = os.path.join(out, "library.json")

    from ilp_gallery.gui import docshots
    docshots.offscreen()
    import oui
    app = oui.standalone()
    from PySide6 import QtGui
    from ilp_gallery.gui import GalleryWindow, docshots

    def window(**browser):
        w = GalleryWindow(title="Demo Gallery", package="ilp_gallery",
                          browser={"drawer": {"key": "id", "title": "Publish List"}} | browser)
        w.gallery.register_exporter(lambda item: True, label="Publish", default=True,
                                    success="{name} published")
        w.gallery.enable_favourites("docs_media", store=_Memory())
        w.gallery.load(library)
        return w

    w = window()
    g, b = w.gallery, w.browser
    docshots.settle(w, size=(1120, 700), seconds=3,
                    until=lambda: not g.is_loading() and len(g.visible_items()) >= 9)
    items = {i.id: i for i in g.visible_items()}
    b.drawer.addItems([items["fire_loop"], items["fractal_zoom"], items["colour_bars"]])
    b.drawer.setEnabledKeys(["colour_bars"], False)
    g.favourites.set(items["forest_plate"])
    g.select("fractal_zoom")
    docshots.settle(w, seconds=2)

    docshots.callouts(w, docshots.window_parts(w), os.path.join(MEDIA, "gallery-window.png"))
    docshots.crop(w, b.items_pane, os.path.join(MEDIA, "tiles-rings.png"))
    docshots.crop(w, b.drawer_pane, os.path.join(MEDIA, "drawer.png"))
    docshots.crop(w, b.details_pane, os.path.join(MEDIA, "preview.png"))

    b.folding.fold("tree")
    b.folding.fold("details")
    docshots.settle(w, seconds=1)
    docshots.callouts(w, [(b.left_strip, "right"), (b.right_strip, "left")],
                      os.path.join(MEDIA, "folded-panes.png"))
    b.folding.unfold("tree")
    b.folding.unfold("details")

    g.notify("Fractal Zoom published", "ok")
    docshots.settle(w, seconds=0.6)
    docshots.crop(w, b.toasts, os.path.join(MEDIA, "message.png"), pad=10)
    for f in sorted(os.listdir(MEDIA)):
        print("made", os.path.join(MEDIA, f), QtGui.QImage(os.path.join(MEDIA, f)).size().toTuple())
    w.close()


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else None)
