---
section: Pipeline
---

# ILP Gallery

ILP Gallery builds gallery tools: a grid of thumbnails over any set of files or assets, with a
category tree, a preview, a drawer to collect items in and the actions a tool gives them. A tool
gives it its data and what to do with the items. The gallery looks and works like every other
oui tool, standalone and inside Houdini, Maya and Nuke. The Megascans gallery and the Motion
Clips gallery are built with it.

```python
import oui
from ilp_gallery.gui import GalleryWindow

app = oui.standalone()
window = GalleryWindow(title="Turntables", package="my_tool", browser={"drawer": True})
window.gallery.load("/show/library/turntables.json")
window.gallery.register_exporter(publish, label="Publish", default=True,
                                 success="{name} published")
window.show()
app.exec()
```

## Start here

| If you want to… | Read |
|---|---|
| Use a gallery: panes, the drawer, keys | [The gallery window](user-guide/gallery-window.md) |
| Build a gallery tool | [The API](reference/api.md) |

The calls themselves are in the **Python API** under For developers: `ilp_gallery.gui` is the
window and its parts, `ilp_gallery.core` the data side, with no Qt.

## Getting help

Ask in the pipeline team's channel, with the tool, what you did and what the window showed. The
window's Log (at its foot) has what the gallery did; copy it in.
