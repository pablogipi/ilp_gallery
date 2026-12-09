"""Search: oui's plain search box, matched across an item's fields.

oui's search box hands every row and the typed text to the Rows' ``search_rule``.
The gallery's rule finds items whose fields hold every typed word, in any order and
any case: "rock cliff" finds an item named "Rock" in the "cliff" category. There is
no query syntax (no ``tag:``, ``cat:``, ``meta:``).
"""

from __future__ import annotations

from typing import Callable, Iterable

from ..core.item import GalleryItem

#: the item fields the search looks in, in addition to its tags and categories
SEARCHED_FIELDS = ("name", "id", "type_label", "category", "description")


def search_text(item: GalleryItem, fields: Iterable[str] = SEARCHED_FIELDS) -> str:
    """What the search looks in for ``item``: the fields, the tags, the categories and
    the category paths, lower-cased, one string."""
    parts = []
    for name in fields:
        try:
            value = getattr(item, name) if hasattr(item, name) else item.value(name)
        except KeyError:
            continue
        if value:
            parts.append(str(value))
    parts += item.tags
    parts += item.categories
    parts += [seg for path in item.category_paths for seg in path]
    return " ".join(parts).lower()


def make_search_rule(
    fields: Iterable[str] = SEARCHED_FIELDS,
) -> Callable[[GalleryItem, str], bool]:
    """A ``search_rule`` for ``oui.Rows``: True when every word typed is in the item's
    ``fields``, tags or categories. ``fields`` may name metadata keys too."""
    fields = tuple(fields)

    def rule(item: GalleryItem, text: str) -> bool:
        words = text.lower().split()
        if not words:
            return True
        haystack = search_text(item, fields)
        return all(word in haystack for word in words)

    return rule


matches = make_search_rule()
