# ILP Gallery

A PySide6 gallery for images, GIFs and movies that runs on its own or inside Houdini, Maya and Nuke, built from different data sources through an API. Its UI is built on [oui](https://github.com/ilpvfx/oui), the studio's Qt look (`ilp_gallery.gui`); the older widget (`ilp_gallery.ui`) stays until every tool has moved.

```
┌──────────────── ilp_gallery.core (no Qt) ───────────────┐
│ GalleryItem   one JSON record                           │
│ GalleryLibrary   the middle layer: loads/saves JSON,    │
│               holds items, notifies listeners           │
│ SearchIndex   FTS5 or pure Python, derived from library │
└──────────────────────────────────────────────────────────┘
┌──────── ilp_gallery.media ────────┐ ┌──── ilp_gallery.ui ────┐
│ ffmpeg   probe / extract frames   │ │ GalleryWidget (embed)  │
│ ThumbnailCache  threads + disk +  │ │ GalleryView + Delegate │
│                 memory LRU        │ │ PlayerWidget, Search   │
└───────────────────────────────────┘ └────────────────────────┘
ilp_gallery.dcc   hosts: show(), show_maya(), Nuke panel, Houdini panel
┌──── ilp_gallery.gui (on oui) ─────────────────────────────┐
│ Gallery (the API)  GalleryBrowser / GalleryWindow         │
│ GalleryGrid  Drawer  CategoryTree  DetailsPane  dcc  app  │
└────────────────────────────────────────────────────────────┘
```

## Quick start

```bash
pip install -e ".[standalone,test]"         # or, with rez: rez-env ilp_gallery (puts python/ on PYTHONPATH)
python examples/make_demo_library.py /tmp/gallery_demo
ilp_gallery /tmp/gallery_demo/library.json          # the oui app; --classic: the older window
```

Other commands:

```bash
ilp_gallery scan /jobs/lib/clips -o clips.json        # JSON from a folder tree (folders -> categories)
ilp_gallery search clips.json "tag:walk -loop"        # headless search, prints paths
ilp_gallery thumbs clips.json --threads 8             # pre-generate thumbnails (e.g. on the farm)
```

Requirements: Python 3.11+, PySide6 6.5+, oui 1.4+ (for `ilp_gallery.gui`), and `ffmpeg`/`ffprobe` on `PATH` for movies (or set `ILP_GALLERY_FFMPEG` / `ILP_GALLERY_FFPROBE`).

## JSON records

Only `path` is required. A file holds either a list of records or `{"items": [...]}`. A folder source loads every `*.json` in it, so one JSON per published asset works too. Relative paths resolve against the JSON file's folder.

```json
{
  "id": "crowd_walk_001",
  "name": "Crowd walk cycle 01",
  "path": "/jobs/lib/clips/crowd_walk_001.mov",
  "type": "movie",
  "categories": ["crowd", "locomotion"],
  "tags": ["walk", "male", "loop"],
  "description": "Neutral walk, loopable",
  "thumbnail": null,
  "metadata": {"fps": 24, "frames": 48, "source": "mocap"}
}
```

Defaults when fields are missing:

- `id` defaults to the path.
- `name` defaults to the file name without its extension.
- `type` (`image` | `gif` | `movie`) is guessed from the extension.

Also handled:

- A `thumbnail` path, if given, overrides the poster frame.
- Keys the gallery doesn't know are kept when the JSON is saved again.
- If two records share an `id`, the one loaded last wins.

## Megascans library

```bash
ilp_gallery megascans -o /ice/resources/ASSET_LIB/megascans/gallery/megascans.json.gz   # .gz = compressed
ilp_gallery /ice/resources/ASSET_LIB/megascans/gallery/megascans.json.gz
```

The importer walks `Downloaded/{3d,3dplant,atlas,surface}/<asset>/<id>.json` (change the location with `--root` or `ILP_MEGASCANS_ROOT`) and builds one record per asset:

- **Categories:** the top folder first, then the JSON `categories`.
- **Tags:** the JSON `tags`, plus the useful words from `semanticTags` (`contains`, `descriptive`, `environment`, …) and `assetCategories`.
- **Tile image:** the smallest JPEG in `previews.images` that is actually on disk. If none is, it tries any local `*preview*`/`*thumb*` image, then the smallest albedo JPEG.
- **Player image:** the plain `Popup` preview JPEG, the largest one up to 1920 px wide.
- **`metadata`:** `asset_dir`, maps, resolutions, physical size, biome/region, and the `meta` values (tileable, scanArea, …). These can be searched with `meta:`, e.g. `meta:tileable`.
- **Square tiles:** set automatically.

Re-running only re-reads assets whose JSON changed. Pass `--full` to rescan everything. The scan runs on 16 threads by default (`--threads`) because the share is on the network.

## The gallery on oui (`ilp_gallery.gui`)

`ilp_gallery.gui` is the gallery built from [oui](https://github.com/ilpvfx/oui), the studio's Qt look: every part is oui's, so the gallery looks and behaves like any other oui tool, in Dark, Gray and Light, standalone or in a host. It needs `oui-1.4+<2`. The data side (records, data sources, the library, exporters, drag handlers, the drawer's entries, the host stores) is shared, Qt-free, with the older `ilp_gallery.ui`.

```python
import oui
from ilp_gallery.gui import GalleryWindow, bind_state

app = oui.standalone()
window = GalleryWindow(title="Megascans", browser={"drawer": True})
g = window.gallery                                  # the API: a Gallery
g.add_source(MegascansSource(cache="/ice/.../megascans.json.gz"))
g.register_exporter(ingest, label="Ingest", arg="json", default=True, sources=["megascans"])
g.register_drag_handler(lambda items: [i.path for i in items])
g.add_action("Open folder", open_folder)
g.set_view_command("rez-env rv -- rv {previews}")
bind_state(window.browser, "megascans")             # search, tree node, sizes, drawer come back
window.show()
app.exec()
```

### Gallery: the API

`Gallery` holds the items of every source in a `GalleryLibrary` and shows them in an `oui.Rows`; the rows are the `GalleryItem`s themselves, so menus, selections and Commands hand back items.

| | |
|---|---|
| `add_source(src)`, `load(path)`, `reload()`, `reload_source(src)`, `remove_source(name)`, `set_items(records)` | sources load in oui workers (`Rows.load`): views show oui's pending page, and its error with Retry when every source fails; one broken source is logged (`sourceFailed`) and the others show. Polled changes reach the rows as deltas. |
| `register_exporter(fn, label, arg, batch, threaded, sources, default)` | as before; each exporter is an `oui.Command` (progress, log lines, Stop; `threaded=False` runs in the GUI thread). `export_command()` is the default one's. `command_template` adds the shell-template exporter. |
| `add_action(label, callback, default=, icon=, shortcut=, needs_rows=, enabled=)` | a menu Command receiving the selected items. |
| `activate()` | the double-click / Enter Command: the default action, else View, else the default exporter. |
| `set_view_command("rv {previews}")`, `view(items)` | open items in an external player, detached; a player that fails right away is logged. |
| `copy_paths(items)`, `copy_command(items)` | Ctrl+C, Ctrl+Shift+C. |
| `rescan_command()` | rebuild the sources that can (`DataSource.rebuild`), then reload. |
| `register_drag_handler(fn, replace_default, sources, hosts)`, `drag_mime(items)` | what a drag out of the grid carries. |
| `enable_favourites(key, field=)` | a star on favourite tiles, a Favourites group, a Favourite toggle (Ctrl+D); kept per user. |
| `set_pinned(label, ids or item -> bool, icon=, order=)` | a group at the top of the category tree (Favourites, the drawer's Assigned). |
| `set_query(text)`, `navigate(node)`, `select(ids)`, `selected_items()`, `current_item()`, `visible_items()` | |
| signals `logMessage`, `sourceLoaded`, `sourceFailed`, `exportFinished`, `commandsChanged`, `pinnedChanged` | |

**Search** is oui's search box: every typed word must appear in the item's name, id, type label, category, description, tags or category paths, in any order and case. There is no query syntax in this UI (`tag:`, `cat:` still work in `GalleryLibrary.search` and `ilp_gallery search`).

### GalleryBrowser and GalleryWindow

`GalleryBrowser(gallery, filters=, media=, badges=, tile_width=, title=, tree=, favourites=, drawer=, details=)` is the body; `GalleryWindow` puts it in an `oui.Window` with the item count and the default exporter's button in the footer; `show_gallery()` opens one.

- **Toolbar:** oui's search and Filters (Type, Source, Tags; `gallery_filters(extra=[...])` adds a tool's own), Reload, Rescan, grid/list toggle (Ctrl+L), and the tile-size wheel. `addToolbarLabel(text)`, `addToolbarWidget(w)`, `addToolbarCommand(cmd)` add a tool's own.
- **Category tree:** All, pinned groups, Collections, categories, with counts for the search text. Picking a node is an ordinary oui filter: it shows in the Filters count, and Clear all goes back to All.
- **GalleryGrid:** oui's Grid plus a tile width (90–420 px, Ctrl+scroll, the wheel), badges over the tile's corner, drag out, and made posters and filmstrips for movies, GIFs, EXRs and source thumbnails (hover scrubs). `title=` a field or `item -> str` names tiles, list rows and the drawer (e.g. a short form of a long published name); the full name stays in the tooltip.
- **Drawer** (`drawer=True` or `{"key": "name", "title": "Clips"}`): an oui Table of chosen items, kept by name across versions, with a check per entry (enabled), outdated and missing states, Update all, Add to drawer (Ctrl+Shift+A), drops, Move up/down (Alt+arrows), `addAction`, `setCurrentKey`, a Run button for the default exporter, an Assigned group in the tree. `entriesChanged` only for edits in its UI, so a host syncs both ways without loops.
- **Details pane:** poster and scrub (oui MediaPreview), name, type, category path, the record's `display` rows, description, tags, Favourite.
- **UI state:** `uiState(include_drawer=)` / `setUiState(state)` / `uiStateChanged`; `bind_state(browser, key, store=None)` keeps it: in the open scene in Houdini, Maya and Nuke (following File > Open and New), per user in oui's Settings standalone; `HoudiniParmStore(node_fn, "gallery_ui_state")` for a node's own state, with `binding.restore()` when the panel shows another node.

### Hosts and the app

```python
from ilp_gallery.gui import dcc
dcc.show("/jobs/lib/clips")              # floating over the host's main window
dcc.show(docked=True)                    # Houdini's parameters pane, Maya's right side, Nuke's Properties

def clips_panel():                       # a tool's own docked gallery: a module-level function
    window = dcc.window("Motion clips", embedded=True, sources=["/jobs/lib/clips"], state_key="clips")
    window.gallery.register_exporter(...)
    return window

dcc.dock(clips_panel, name="my_tool_clips", title="Motion clips")
```

`ilp_gallery [library.json ...]` opens the standalone app on oui (Gallery menu: Open library, Reload, Rescan, Settings for the export command, view command and default libraries); `ilp_gallery --classic` opens the older window. `python -m ilp_gallery.gui PATH` opens a plain `GalleryWindow`.

### What oui doesn't do yet

The grid's tiles are a fixed 16:9 (no per-source tile aspect), there is no movie playback in the details pane (oui's MediaPreview scrubs the filmstrip), and oui tables have no drag reorder (the drawer has Move up/down). The few oui internals `GalleryGrid` needs are all in `gui/_oui_private.py`, checked at startup against the oui version.

## Search

> The oui gallery's search box matches plain words; the query language below is `GalleryLibrary.search`, `ilp_gallery search` and the older window's.

Words match by prefix and the search runs as you type (FTS5 with bm25 ranking; the name counts most, then tags, then categories, then everything else). If the host's `sqlite3` has no FTS5, as in Nuke's bundled Python, a pure-Python index with the same query language and ranking is used instead. `ILP_GALLERY_SEARCH=fts5|python` forces one.

Themes: by default the gallery matches the host (Houdini, Nuke, Maya) or uses `"fusion-dark"` standalone. `theme="sgi"` / `"sgi-dark"` / `"sgi-slate"` give a modern IRIX look, and `"fusion"` / `"fusion-dark"` / `"fusion-slate"` the same palettes in Qt's Fusion style; see `docs/reference/api.md`, section 8. Accents are ignored, so `cafe` finds `Café`.

| Query | Meaning |
|---|---|
| `walk` | any field starting with "walk" |
| `walk male` | both (AND) |
| `walk OR run`, `walk \| run` | either |
| `"walk cycle"` | exact phrase |
| `-loop` | exclude |
| `tag:hero` `cat:crowd` `name:` `desc:` `path:` `meta:` | restrict to one field |
| `type:movie` / `is:gif` | media type |
| `tag:"hero shot"` | field + phrase |

The search field suggests completions for the word under the cursor (`her` offers `hero`, `tag:hero` and so on). Clicking a category or tag in the sidebar adds it to the query, or removes it if it's already there. On a 20k-item test library, indexing took about 0.3 s and each query about 8 ms.

## The older browser window

`ilp_gallery --classic megascans.json` opens the older window (`ilp_gallery.ui.GalleryBrowser`):

- **Category tree:** built from `assetCategories` (Surfaces › Rock › Cliff), with counts that follow the search. Search and tree combine: pick *Surfaces › Rock*, then type `moss`.
- **Grid:** name and type under each tile.
- **Details panel:** preview, **Export**, **Copy command**, **Open folder**, clickable category breadcrumbs and tags, the Megascans meta table (Scan Area, Tileable, Texel Density…), available maps and resolutions, and the asset location.
- **Toolbar:** Export selected, Rescan library (rebuilds `megascans.json` incrementally, then reloads) and Settings.
- **Export log dock:** status, Stop export, Clear log.
- **View menu:** toggle Categories / Details / Export log (Ctrl+1/2/3), tile sizes, Reload (F5).

**Export** runs a command template once per asset, through the shell, streaming its output into the log. Set it in Settings or with `ILP_GALLERY_EXPORT_CMD`:

```
stockpile export --asset {asset_dir}
```

Placeholders: `{id} {name} {asset_dir} {json} {path} {type_label} {thumbnail}` (values are shell-quoted). **Copy command** puts the same command(s) on the clipboard.

Settings are stored per user with QSettings (`~/.config/ILPvfx/ILPGallery.conf`): export command, default library (loaded when no file is given on the command line) and Megascans root.

## Docs

The package's docs are in `docs/`, read with ilp_docs: `ilp-docs ilp_gallery`, or Help > Documentation (F1) in any gallery window. Artists' guide: [docs/user-guide/gallery-window.md](docs/user-guide/gallery-window.md). A tool built on the gallery gives its own page with `GalleryWindow(package="my_tool", docs_page="user-guide/my-tool")` and links to the shared guide with `ilp-docs:ilp_gallery/user-guide/gallery-window`.

The guide's pictures (`docs/media/`) are made by `python tools/docs_media.py` from the demo library; a tool makes its own from its real data with `ilp_gallery.gui.docshots` (numbered callouts on the window's parts, crops of one pane).

## API (data sources, export callbacks, drag handlers)

See **[docs/reference/api.md](docs/reference/api.md)**. In short:

```python
from ilp_gallery import dcc
from ilp_gallery.sources.megascans import MegascansSource

b = dcc.show([])                                            # browser window (or dcc.make_browser)
b.add_source(MegascansSource(cache="/ice/.../megascans.json.gz"))
b.add_source(MyShotGridPublishes(sg, project_id=123))       # any DataSource subclass
b.register_exporter(ingest, label="Ingest", arg="json", default=True, sources=["megascans"])
b.register_drag_handler(lambda items: [i.path for i in items])
```

Examples: `examples/shotgrid_source.py`, `examples/megascans_ingest.py`.

## Embedding

```python
from ilp_gallery import GalleryWidget

w = GalleryWidget(show_sidebar=True, show_preview=False)
w.load("/jobs/lib/clips")                          # file or folder, call again to add more
w.set_items(records_from_shotgrid)                  # or feed records directly
w.add_action("Import clip", my_import_fn)           # context menu, receives list[GalleryItem]
w.add_action("Apply", apply_fn, default=True)       # default=True: also runs on double-click
w.itemActivated.connect(lambda item: ...)
w.selectionChanged.connect(lambda items: ...)
w.set_query("cat:crowd -tag:loop")
```

- The library (`w.library`) is plain Python. Changing it updates the view on its own: `library.update(item)`, `library.remove(ids)`, `library.save(path)`.
- Tiles can be dragged out: other apps receive file URLs (so they drop into Nuke, Houdini or a file browser) and the full JSON under `application/x-ilp-gallery-items`.
- Keys: `Ctrl+F` search, `Ctrl+C` copy paths, `Ctrl+wheel` tile size. In the player: `Space` play/pause, `←`/`→` step a frame, `Home` jump to the start.

## DCC hosts

The oui gallery: `ilp_gallery.gui.dcc` (see above). The older widget:

Set `ILP_GALLERY_LIBRARY` (one or more sources, `:`-separated) so panels open with content.

```python
# Houdini: shelf tool / Python shell (full browser window)
from ilp_gallery import dcc; dcc.show("/path/to/megascans.json")
#   pane tabs: build them in your tool's own .pypanel with GalleryWidget (see docs/reference/api.md)

# Maya: dockable workspace control
from ilp_gallery import dcc; dcc.show_maya("/jobs/lib/clips")

# Nuke: menu.py
from ilp_gallery import dcc; dcc.register_nuke_panel()
```

Each host gets one example context action (Nuke: Read node, Maya: image plane on the selected camera, Houdini: File node in a COP network). Swap them for your own through `actions=[...]` or `add_action`. For Maya 2024, Nuke 15 and other hosts that still ship PySide2, a small import shim is needed. Everything else is plain Qt.

## Why no QtMultimedia

QtMultimedia backends are missing or unreliable inside some DCCs. Movie frames are therefore piped out of an `ffmpeg` subprocess (raw RGB, decoded on a background thread into a bounded buffer), so playback behaves the same in every host. Thumbnails are cached on disk under `~/.cache/ilp_gallery/thumbs`, keyed by path + mtime + size. Point `ILP_GALLERY_CACHE` at a shared location to share them between artists.

## Tests

```bash
pytest                       # core (no Qt) + offscreen UI tests (need ffmpeg)
```

## Known limits / next steps

- Sidebar counts cover the whole library, not the current results.
- EXR/DPX are decoded by ffmpeg with no colour management. OCIO display transforms would be the next step for plates.
- Image sequences (`%04d`) aren't an item type yet.
- Movies play without audio, on purpose, since these are reference clips.
- The search index is rebuilt in memory on each load. For very large libraries, pass `GalleryLibrary(index_path=...)` and add incremental sync.
