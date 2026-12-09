"""The gallery UI on oui (https://github.com/ilpvfx/oui).

``Gallery`` is the API a gallery UI is built from: data sources loaded into an
``oui.Rows``, exporters and actions as ``oui.Command``s, oui's search across the
items' fields. Requires oui 1.4 or later (and before 2).
"""

from .commands import action_command, exporter_command
from .gallery import Gallery, SourcesFailed
from .search import SEARCHED_FIELDS, make_search_rule, search_text

__all__ = [
    "Gallery", "SourcesFailed", "action_command", "exporter_command",
    "make_search_rule", "search_text", "SEARCHED_FIELDS",
]
