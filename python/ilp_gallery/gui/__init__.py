"""The gallery UI on oui (https://github.com/ilpvfx/oui).

``Gallery`` is the API a gallery UI is built from: data sources loaded into an
``oui.Rows``, exporters and actions as ``oui.Command``s, oui's search across the
items' fields. ``GalleryBrowser`` and ``GalleryWindow`` show one, made of oui's
parts. Requires oui 1.4 or later (and before 2).

Try it: ``python -m ilp_gallery.gui /path/to/library.json``.
"""

from . import icons as _icons

_icons.register()

from .browser import GalleryBrowser, GalleryWindow, show_gallery
from .commands import action_command, exporter_command
from .details import DetailsPane, detail_rows, item_images, item_media, poster_path
from .drawer import Drawer
from .filters import gallery_filters
from .gallery import Gallery, SourcesFailed
from .grid import GalleryGrid
from .thumbs import MediaCache
from .wheel import TileSizeWheel
from .pageswitch import PageSwitch
from .persist import StateBinding, bind_state
from .search import SEARCHED_FIELDS, make_search_rule, search_text

__all__ = [
    "Gallery", "SourcesFailed", "GalleryGrid", "MediaCache", "TileSizeWheel", "PageSwitch", "GalleryBrowser", "GalleryWindow", "show_gallery",
    "Drawer", "DetailsPane", "detail_rows", "item_images", "item_media", "poster_path", "gallery_filters",
    "action_command", "exporter_command", "make_search_rule", "search_text", "SEARCHED_FIELDS",
    "bind_state", "StateBinding",
]
