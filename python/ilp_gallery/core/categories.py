"""Categories: an item's places in the category tree, and their display names.

Qt-free, shared by both UIs. The hierarchy comes from ``metadata["category_paths"]``
(e.g. the Megascans ``assetCategories``: Surfaces > Rock > Cliff); items without it
use their flat ``categories``, one level each. Paths are lower-cased tuples, with
the known top levels' spellings unified (``ALIASES``); ``display_name`` gives a
segment its label.
"""

from __future__ import annotations

Path = tuple[str, ...]
COLLECTIONS = "@collections"          # tree paths (COLLECTIONS, "Environment", "Industrial", ...)

# Known top-level names and order (Megascans); anything else is title-cased, alphabetically after.
TOP_LEVEL = [
    ("3d", "3D Assets"), ("3d asset", "3D Assets"), ("3dplant", "3D Plants"), ("3d plant", "3D Plants"),
    ("plant", "3D Plants"), ("surface", "Surfaces"), ("decal", "Decals"), ("atlas", "Atlases"),
    ("imperfection", "Imperfections"), ("displacement", "Displacements"), ("brush", "Brushes"),
]
_TOP_NAMES = dict(TOP_LEVEL)
_TOP_ORDER = {k: i for i, (k, _) in enumerate(TOP_LEVEL)}


def display_name(segment: str, depth: int) -> str:
    if depth == 0 and segment.lower() in _TOP_NAMES:
        return _TOP_NAMES[segment.lower()]
    return segment[:1].upper() + segment[1:] if segment.islower() else segment


# Different spellings of the same top level (folder name vs assetCategories key)
ALIASES = {"3d asset": "3d", "3d assets": "3d", "3d plant": "3dplant", "3d plants": "3dplant",
           "plant": "3dplant", "plants": "3dplant", "surfaces": "surface", "decals": "decal",
           "atlases": "atlas", "imperfections": "imperfection", "displacements": "displacement",
           "brushes": "brush"}


def _canon(path) -> Path:
    segs = [str(s).strip().lower() for s in path if str(s).strip()]
    if segs:
        segs[0] = ALIASES.get(segs[0], segs[0])
    return tuple(segs)


def item_paths(item) -> list[Path]:
    m = item.metadata
    paths = m.get("category_paths")
    if paths:
        out = [_canon(p) for p in paths if p]
    elif m.get("source") == "megascans":
        # Library scanned by an older importer: only the folder is reliable.
        out = [_canon([m.get("megascans_type") or (item.categories or ["other"])[0]])]
    else:
        out = [(c.lower(),) for c in item.categories]
    return list(dict.fromkeys(p for p in out if p))
