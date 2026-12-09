"""``python -m ilp_gallery.gui PATH [PATH ...]``: show libraries in the oui gallery.

Each PATH is a library JSON, a folder of them, or a folder of images and movies.
"""

from __future__ import annotations

import argparse
import sys


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m ilp_gallery.gui", description=__doc__)
    parser.add_argument("paths", nargs="*", help="library JSON, folder of them, or media folder")
    parser.add_argument("-r", "--recursive", action="store_true", help="scan media folders recursively")
    parser.add_argument("--title", default="Gallery")
    args = parser.parse_args(argv)

    import oui

    from .browser import GalleryWindow

    app = oui.standalone()
    window = GalleryWindow(title=args.title)
    for path in args.paths:
        window.gallery.load(path, recursive=args.recursive)
    window.resize(1200, 760)
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
