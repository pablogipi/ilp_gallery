# The gallery window

Every gallery tool works the same way, whatever it shows: the Megascans library, motion clips
or a show's assets. This page is how. A tool's own page says what its items are and what its
actions do.

## The window

![A gallery window with its parts numbered](../media/gallery-window.png)

1. **Categories**: the category tree. **All** shows everything. The groups at the top
   (the drawer's own group, Favourites) come before the categories, and the number beside each
   is how many items it holds for the search typed.
2. **Search**: see [Find an item](#find-an-item).
3. **Filters**.
4. **The gallery**: the items as tiles, under the tool's name.
5. **Tile size**: see [Tiles](#tiles).
6. **The drawer** (in tools that have one): the items collected for its action, with a tick for
   each one it will use.
7. **Preview**: the item picked, with its details.
8. **Log**: every message the window has shown; click it to open it.
9. **The tool's main action**, on the items picked.

Each pane has its title on a small tab. The arrow on the tab folds the pane away to its edge,
where its tab stands on its side; click that tab to open the pane again. A double-click on an
open tab folds it too. Hold a drag over a folded drawer's tab and it opens, so you can drop
into it.

![Categories (1) and Preview (2) folded to the window's edges](../media/folded-panes.png)

The window keeps how you left it: the search, the category, the tile size, which panes are
folded and the drawer. Inside Houdini that's saved with the scene; on its own, for you.

## Find an item

- **Search**: type in the box at the top (Ctrl+F gets there). Every word must be in the name,
  tags, category or type.
- **Category**: pick one in the tree.
- **Filters**: Type, Source and Tags, with how many items each has. Its count says how many
  filters are on; **Clear all** turns them off, the category included.

## Tiles

- **Size**: turn the wheel at the top right, or Ctrl + mouse wheel over the tiles.
  Double-click the wheel for the standard size.
- **List**: the list button (Ctrl+L) shows the items as rows with a subtitle, and back.
- A **star** in a tile's corner marks a favourite; Ctrl+D or **Favourite** in the preview
  makes one, and the tree's Favourites group lists them.
- A **ring** round a tile says it's in the drawer: **blue** when it will be used, **amber**
  when its tick is off.

![Tiles: two in the drawer (blue rings), one in it unticked (amber), a favourite (star)](../media/tiles-rings.png)

Hover over a movie's tile to scrub through it.

## The drawer

Collect items in the drawer, then run the tool's action on them all at once (its button, such
as **Ingest Asset (3)** or **Apply (2)**, runs it on the ticked ones).

- **Add**: drag tiles onto it, press Enter or Space in the gallery, double-click a tile (in
  tools without a viewer), or choose **Add to drawer**
  (Ctrl+Shift+A) on a tile's right-click menu.
- **Take out**: Enter, Space or a double-click again on items that are in it, Delete or Backspace in the
  drawer, or **Remove**. **Clear** empties it.
- **Untick** an entry to keep it in the drawer without using it.
- **Reorder** with Alt+Up and Alt+Down.
- An entry in the warning colour has a newer version in the library: **Update all** moves
  them to it.

Click an entry to see it in the gallery and the preview.

![The drawer: two entries ticked, one not; its button runs the action on the two](../media/drawer.png)

## Preview

The picked item, large, with its details. Some items have more pictures: buttons such as **Renders** and
**Maps** under it switch between groups, and the dropdown beside them picks a picture in the
group (it's there when the group has more than one).
Double-click the preview to open the item in the viewer (RV); drag it out as you would a tile.

![The preview](../media/preview.png)

## Use an item

- **Double-click** a tile: opens it in the viewer (RV), when the tool has one; in a tool with a
  drawer and no viewer, puts it in the drawer or takes it out, like Enter. A double-click never
  runs the drawer's action: that's its button, so nothing goes by mistake.
- **Right-click**: everything you can do with the items picked, the tool's actions first.
- **The button at the bottom right**: the tool's main action on the items picked.
- **Drag** tiles (or the preview) into Houdini, Maya or Nuke: what they make there is up to
  the tool.

When an action is done, a message says so over the top of the window for a few seconds: green
when it went well, amber when some items failed, red when none did. Hover over it to keep it,
click it to close it. The Log keeps them all, with the details of anything that failed.

![The message once an action went well](../media/message.png)

## Keys

| Key | Where | Does |
|---|---|---|
| Tab / Shift+Tab | anywhere in the panes | Next / previous pane that's open: gallery, drawer, preview, categories |
| Enter or Space | gallery | Puts the items picked in the drawer, or takes them out if they're in already |
| Enter | drawer | Runs the drawer's action on its ticked entries |
| Enter | preview | Runs the tool's action on the item shown |
| Enter, Right | categories | Goes to the gallery (Right where the category has nothing under it) |
| Delete, Backspace | drawer | Takes the entries picked out of the drawer |
| Arrows | any list | Move; the first press picks the first item |
| Ctrl+F | anywhere | The search box |
| Ctrl+L | anywhere | Tiles or list |
| Ctrl+D | gallery | Favourite |
| Ctrl+Shift+A | gallery | Add to drawer |
| Ctrl+C | gallery | Copy the items' paths (in tools that show paths) |
| F1 | anywhere | This tool's docs |
| Ctrl+Q | on its own | Quit |

The pane with the keys has its tab outlined in blue, with a ring round it for a moment as it
takes them.
