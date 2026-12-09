"""The gallery's filters: what oui's Filters popup offers over the loaded items.

Each is an ``oui.filters`` column over ``GalleryItem``: Type, Category and Source
pick one value each, Tags any of the item's tags. The popup lists the values the
loaded items have, with their counts.

A tool adds its own with ``extra``: columns built with ``ColumnBuilder(GalleryItem)``,
for example a metadata field::

    from oui.filters import ColumnBuilder
    actor = ColumnBuilder(GalleryItem).option(
        "actor", accessor=lambda it: it.metadata.get("actor"), label="Actor").build()
    browser = GalleryBrowser(gallery, filters=gallery_filters(extra=[actor]))
"""

from __future__ import annotations

from typing import Iterable

from oui.filters import ColumnBuilder, Columns, ColumnSpec

from ..core.item import GalleryItem

_build = ColumnBuilder(GalleryItem)

TYPE = _build.option("type", accessor=lambda it: it.type_label, label="Type").build()
CATEGORY = _build.option("category", accessor=lambda it: it.category or None, label="Category").build()
SOURCE = _build.option("source", accessor=lambda it: it.source or None, label="Source").build()
TAGS = _build.multi_option("tags", accessor=lambda it: tuple(it.tags), label="Tags").build()

STANDARD = (TYPE, CATEGORY, SOURCE, TAGS)


def gallery_filters(
    extra: Iterable[ColumnSpec] = (), *, standard: Iterable[ColumnSpec] = STANDARD
) -> Columns:
    """The columns for a gallery's Filters: ``standard`` (Type, Category, Source,
    Tags), then ``extra``."""
    return Columns((*standard, *extra))
