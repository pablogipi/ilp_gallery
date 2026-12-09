"""ilp_gallery's own icons, drawn by ``oui.icon`` like oui's.

They live in ``gui/icons/<CATEGORY>/<name>.svg`` in oui's style (24 px, outline,
``currentColor``), under the ``GALLERY`` category so they never shadow an icon oui
adds later. ``register()`` puts the folder on ``OUI_ICON_PATH``; importing
``ilp_gallery.gui`` calls it.

* ``GALLERY_star``: favourite, outline (menus, the details pane's toggle)
* ``GALLERY_star_filled``: favourite, filled (a favourite tile's badge)

Each is a candidate for oui's own ``UI_`` set.
"""

from __future__ import annotations

import os
from pathlib import Path

ICONS = Path(__file__).with_name("icons")
STAR = "GALLERY_star"
STAR_FILLED = "GALLERY_star_filled"


def register() -> None:
    """Add ilp_gallery's icon folder to ``OUI_ICON_PATH``, once."""
    folder = str(ICONS)
    paths = [p for p in os.environ.get("OUI_ICON_PATH", "").split(os.pathsep) if p]
    if folder not in paths:
        os.environ["OUI_ICON_PATH"] = os.pathsep.join([*paths, folder])
