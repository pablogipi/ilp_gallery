"""Posters and filmstrips for oui's Grid and MediaPreview.

oui draws an item's ``oui.Media``: a poster, and a ``Filmstrip`` (one image of the
frames side by side) that the tile under the mouse scrubs. oui reads and scales the
files itself, off the GUI thread, and keeps them. So all ilp_gallery does is make
the files:

* An image oui can read is its own poster (or its ``thumbnail``): nothing to make.
* A movie, a GIF, an item with a ``preview`` movie, an image Qt can't read (EXR,
  DPX) or one whose source gives its ``thumbnail()`` as bytes is made by
  ``ilp_gallery.media.thumbs.generate`` into the disk cache (``ILP_GALLERY_CACHE``),
  and its scrub frames stitched into one ``strip.jpg``.

Making runs in oui's background workers, a few at a time, newest first, and only for
items a view asked for: a tile painted, the details pane shown. Until an item's
files are made, its tile shows oui's placeholder.
"""

from __future__ import annotations

import logging
import os
from typing import Callable

import oui
from PySide6 import QtCore, QtGui

from ..core.item import MEDIA_IMAGE, GalleryItem
from ..media.thumbs import DEFAULT_CACHE, SCRUB_FRAMES, THUMB_WIDTH, generate

log = logging.getLogger(__name__)

STRIP = "strip.jpg"


def _readable_by_qt() -> set[str]:
    return {bytes(f).decode().lower() for f in QtGui.QImageReader.supportedImageFormats()}


def direct_poster(item: GalleryItem) -> str | None:
    """A file oui can draw as ``item``'s poster as it is, or None."""
    if item.thumbnail:
        return os.path.expandvars(os.path.expanduser(item.thumbnail))
    if item.type == MEDIA_IMAGE and not item.preview:
        ext = os.path.splitext(item.path)[1][1:].lower()
        if ext in _readable_by_qt():
            return item.path
    return None


def needs_making(item: GalleryItem) -> bool:
    """Whether ``item``'s poster or strip has to be made: it moves, or oui can't read it."""
    if item.is_animated or item.motion is not None:
        return True
    return direct_poster(item) is None


def stitch(frames: list[str], dst: str) -> tuple[int, float] | None:
    """Put ``frames`` side by side into ``dst``. Returns (frames, aspect of one), or None.
    Safe in a worker thread (QImage, QPainter on an image)."""
    images = [QtGui.QImage(f) for f in frames]
    images = [i for i in images if not i.isNull()]
    if not images:
        return None
    w, h = images[0].width(), images[0].height()
    strip = QtGui.QImage(w * len(images), h, QtGui.QImage.Format.Format_RGB32)
    strip.fill(QtGui.QColor(0, 0, 0))
    painter = QtGui.QPainter(strip)
    for n, img in enumerate(images):
        painter.drawImage(QtCore.QRect(n * w, 0, w, h), img)
    painter.end()
    tmp = dst + ".part"
    if not strip.save(tmp, "JPG", 85):
        return None
    os.replace(tmp, dst)          # never a half-written strip on disk
    return len(images), w / h


def make_media(
    item: GalleryItem,
    cache_dir: str = DEFAULT_CACHE,
    provider: Callable[[GalleryItem], bytes | str | None] | None = None,
    width: int = THUMB_WIDTH,
    frames: int = SCRUB_FRAMES,
) -> oui.Media | None:
    """Make (or find, from an earlier run) ``item``'s poster and strip; its Media, or None.
    Runs in a worker."""
    files = generate(item, cache_dir, width=width, frames=frames, provider=provider)
    files = [f for f in files if os.path.basename(f) != STRIP]   # a cached folder lists our strip too
    if not files:
        return None
    poster = files[0]
    scrub = [f for f in files if not os.path.basename(f).startswith("f000")]
    if len(scrub) < 2:
        return oui.Media(poster)
    strip = os.path.join(os.path.dirname(scrub[0]), STRIP)
    if os.path.exists(strip):
        first = QtGui.QImageReader(scrub[0]).size()
        aspect = first.width() / first.height() if first.isValid() and first.height() else 16 / 9
        return oui.Media(poster, pieces=(oui.Filmstrip(strip, frames=len(scrub), aspect=aspect),))
    made = stitch(scrub, strip)
    if made is None:
        return oui.Media(poster)
    count, aspect = made
    return oui.Media(poster, pieces=(oui.Filmstrip(strip, frames=count, aspect=aspect),))


class MediaCache(QtCore.QObject):
    """Each item's ``oui.Media``: given at once when oui can draw the item's files as
    they are, made in the background otherwise.

    Args:
        providers: ``source name -> thumbnail(item)`` for items whose source gives
            their thumbnail (a ``DataSource.thumbnail`` override).
        cache_dir: Where made files go: ``ILP_GALLERY_CACHE``, else
            ``~/.cache/ilp_gallery/thumbs``.
        workers: How many items are made at once.

    Attributes:
        changed: New media is ready: a view shows it on its next paint.
    """

    changed = QtCore.Signal()

    def __init__(
        self,
        providers: Callable[[str], Callable | None] | None = None,
        *,
        cache_dir: str = DEFAULT_CACHE,
        workers: int = 3,
        parent: QtCore.QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.cache_dir = cache_dir
        self.workers = max(1, workers)
        self._providers = providers or (lambda source: None)
        self._made: dict[str, tuple[tuple, oui.Media | None]] = {}
        self._queue: dict[str, tuple[tuple, GalleryItem]] = {}     # newest last
        self._running: dict[str, tuple] = {}
        self._notify = QtCore.QTimer(self, singleShot=True, interval=60)
        self._notify.timeout.connect(self.changed)

    @staticmethod
    def _signature(item: GalleryItem) -> tuple:
        return (item.path, item.type, item.thumbnail, item.preview, item.source)

    def media(self, item: GalleryItem | None) -> oui.Media | None:
        """``item``'s Media now: its files as they are, or what was made for it; None
        (the placeholder) while it's being made. Asking starts the making."""
        if item is None:
            return None
        provider = self._providers(item.source) if not item.thumbnail else None
        if provider is None and not needs_making(item):
            path = direct_poster(item)
            return oui.Media(path) if path else None
        sig = self._signature(item)
        made = self._made.get(item.id)
        if made is not None and made[0] == sig:
            return made[1]
        if self._running.get(item.id) != sig:
            self._queue.pop(item.id, None)
            self._queue[item.id] = (sig, item)
            self._pump()
        return None

    def pending(self) -> int:
        return len(self._queue) + len(self._running)

    def forget(self, item_id: str | None = None) -> None:
        """Make ``item_id``'s media again next time it is asked for (every item's with None)."""
        if item_id is None:
            self._made.clear()
            self._queue.clear()
        else:
            self._made.pop(item_id, None)
            self._queue.pop(item_id, None)

    def _pump(self) -> None:
        while self._queue and len(self._running) < self.workers:
            item_id = next(reversed(self._queue))           # the newest asked: what's on screen now
            sig, item = self._queue.pop(item_id)
            self._running[item_id] = sig
            provider = self._providers(item.source) if not item.thumbnail else None
            oui.run_in_background(
                lambda task, item=item, provider=provider: make_media(item, self.cache_dir, provider),
                on_done=lambda media, i=item_id, s=sig: self._done(i, s, media),
                on_error=lambda exc, i=item_id, s=sig: self._failed(i, s, exc),
                owner=self,
            )

    def _done(self, item_id: str, sig: tuple, media: oui.Media | None) -> None:
        if self._running.get(item_id) == sig:
            del self._running[item_id]
        self._made[item_id] = (sig, media)
        if media is not None:
            self._notify.start()
        self._pump()

    def _failed(self, item_id: str, sig: tuple, exc: BaseException) -> None:
        log.warning("Making the thumbnail of %s failed: %s", item_id, exc)
        self._done(item_id, sig, None)
