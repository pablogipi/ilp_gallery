import json
import time

import pytest

from ilp_gallery.core import GalleryItem, GalleryLibrary, build_match
from ilp_gallery.core.index import QueryError

RECORDS = [
    {"id": "a", "name": "Crowd walk cycle 01", "path": "/lib/crowd_walk_001.mov",
     "categories": ["crowd", "locomotion"], "tags": ["walk", "male", "loop"],
     "description": "Neutral walk from mocap", "metadata": {"fps": 24}},
    {"id": "b", "name": "Crowd run", "path": "/lib/crowd_run_001.mov",
     "categories": ["crowd", "locomotion"], "tags": ["run", "female"]},
    {"id": "c", "name": "Hero explosion", "path": "/lib/fx/explosion.gif",
     "categories": ["fx"], "tags": ["hero shot", "fire"]},
    {"id": "d", "name": "Forest plate", "path": "/lib/plates/forest.exr",
     "categories": ["plates", "environment"], "tags": ["forest", "day"],
     "description": "Walkable forest path"},
    {"id": "e", "name": "Café sign", "path": "/lib/ref/cafe_sign.jpg",
     "categories": ["reference"], "tags": ["signage"]},
]


@pytest.fixture(params=["fts5", "python"], autouse=True)
def backend(request, monkeypatch):
    """Run every test in this module against both search backends."""
    monkeypatch.setenv("ILP_GALLERY_SEARCH", request.param)
    return request.param


@pytest.fixture
def lib(backend):
    lib = GalleryLibrary()
    assert lib.index.backend == backend
    lib.add_records(RECORDS)
    return lib


def test_item_defaults():
    it = GalleryItem.from_dict({"path": "/x/y/shot_010_v003.mov", "tags": "a, b, a", "foo": 1})
    assert it.id == "/x/y/shot_010_v003.mov"
    assert it.name == "shot_010_v003"
    assert it.type == "movie"
    assert it.tags == ["a", "b"]
    assert it.to_dict()["foo"] == 1  # unknown keys round-trip


def test_item_requires_path():
    with pytest.raises(ValueError):
        GalleryItem.from_dict({"name": "no path"})


@pytest.mark.parametrize("query, expected", [
    ("walk", {"a", "d"}),           # name/tag + description ("Walkable")
    ("wal", {"a", "d"}),            # prefix
    ("crowd", {"a", "b"}),
    ("crowd walk", {"a"}),          # AND
    ("walk OR run", {"a", "b", "d"}),
    ("walk | explosion", {"a", "c", "d"}),
    ("tag:walk", {"a"}),            # field restricted: not d
    ("cat:crowd -tag:loop", {"b"}),
    ("-crowd", {"c", "d", "e"}),    # negation only
    ("type:gif", {"c"}),
    ("is:movie female", {"b"}),
    ('tag:"hero shot"', {"c"}),
    ('"hero sh', {"c"}),            # unterminated quote while typing
    ("cafe", {"e"}),                # diacritics folded
    ("crowd_walk", {"a"}),          # underscores behave like the index
    ("meta:24", {"a"}),
    ("path:plates", {"d"}),
    ("fps:24", {"a"}),              # unknown field -> plain text, matches metadata "fps 24"
])
def test_search(lib, query, expected):
    assert set(lib.search(query)) == expected


def test_ranking_prefers_name(lib):
    # "walk" is in a's name and tags, only in d's description
    assert lib.search("walk")[0] == "a"


def test_empty_query_returns_all_in_order(lib):
    assert lib.search("") == ["a", "b", "c", "d", "e"]


def test_bad_queries_do_not_raise(lib):
    for q in ['"', "-", "tag:", "OR", "((", "*", "NOT"]:
        lib.search(q)  # no exception


def test_build_match_empty():
    with pytest.raises(QueryError):
        build_match("  ")


def test_update_and_remove(lib):
    it = lib.get("e")
    it.tags.append("neon")
    lib.update(it)
    assert lib.search("neon") == ["e"]
    lib.remove(["e"])
    assert lib.search("neon") == []
    assert "e" not in lib and len(lib) == 4


def test_listener(lib):
    calls = []
    lib.add_listener(lambda: calls.append(1))
    lib.add_records([{"path": "/lib/new.png"}])
    assert calls


def test_facets(lib):
    assert lib.categories()["crowd"] == 2
    assert lib.tags()["hero shot"] == 1


def test_load_save_roundtrip(tmp_path, lib):
    p = tmp_path / "lib.json"
    lib.save(str(p))
    lib2 = GalleryLibrary()
    assert lib2.load(str(p)) == 5
    assert [i.to_dict() for i in lib2] == [i.to_dict() for i in lib]


def test_load_folder_and_relative_paths(tmp_path):
    (tmp_path / "one.json").write_text(json.dumps([{"path": "media/a.png", "tags": ["x"]}]))
    (tmp_path / "two.json").write_text(json.dumps({"items": [{"path": "/abs/b.mov"}]}))
    (tmp_path / "broken.json").write_text("{not json")
    lib = GalleryLibrary()
    assert lib.load(str(tmp_path)) == 2
    assert lib.get(str(tmp_path / "media" / "a.png")) is not None


def test_same_id_later_source_wins(lib):
    lib.add_records([{"id": "a", "path": "/lib/other.mov", "name": "Replaced"}])
    assert len(lib) == 5
    assert lib.get("a").name == "Replaced"
    assert lib.search("replaced") == ["a"]
    assert lib.search("neutral") == []


def test_search_speed():
    lib = GalleryLibrary()
    recs = [{"id": str(i), "path": f"/lib/asset_{i:05d}.mov", "name": f"Asset {i}",
             "categories": [f"cat{i % 20}"], "tags": [f"tag{i % 97}", "common"],
             "description": "lorem ipsum dolor " * 3} for i in range(20000)]
    t = time.perf_counter()
    lib.add_records(recs)
    build = time.perf_counter() - t
    t = time.perf_counter()
    for q in ("tag:tag5", "cat:cat3 common", "asset 12", "-common", "lorem"):
        lib.search(q)
    per_query = (time.perf_counter() - t) / 5
    print(f"\n20k items [{lib.index.backend}]: index {build * 1000:.0f} ms, {per_query * 1000:.1f} ms/query")
    assert build < 5 and per_query < 0.25


def test_falls_back_without_fts5(monkeypatch):
    """Nuke's sqlite3 has no FTS5: the library must still build and search."""
    from ilp_gallery.core import index
    monkeypatch.delenv("ILP_GALLERY_SEARCH", raising=False)
    monkeypatch.setattr(index, "_fts5_ok", False)
    lib = GalleryLibrary()
    assert lib.index.backend == "python"
    lib.add_records(RECORDS)
    assert set(lib.search("cat:crowd -tag:loop")) == {"b"}


def test_backends_rank_alike():
    """Both backends return the same ids in the same order for typical queries."""
    import os
    results = {}
    for name in ("fts5", "python"):
        os.environ["ILP_GALLERY_SEARCH"] = name
        try:
            lib = GalleryLibrary()
        finally:
            del os.environ["ILP_GALLERY_SEARCH"]
        lib.add_records(RECORDS)
        results[name] = [lib.search(q) for q in ("walk", "crowd", "-crowd", "hero", "lib")]
    for f, p in zip(results["fts5"], results["python"]):
        assert set(f) == set(p)
        assert f[0] == p[0]


def test_lazy_index_is_built_on_the_first_search():
    from ilp_gallery.core import GalleryLibrary, make_record
    lib = GalleryLibrary(lazy_index=True)
    lib.add_records([make_record("/a/walk.mov", tags=["hero"]), make_record("/a/run.mov")])
    assert lib._index is None                       # loading built nothing
    assert lib.search("tag:hero") == ["/a/walk.mov"]
    lib.add_records([make_record("/a/hero_jump.mov")])   # kept up to date once built
    assert set(lib.search("hero")) == {"/a/walk.mov", "/a/hero_jump.mov"}
    lib.remove(["/a/walk.mov"])
    assert lib.search("tag:hero") == []


def test_library_files_are_read_record_by_record(tmp_path):
    import gzip as _gzip
    from ilp_gallery.core.source import JsonFileSource, iter_records_from_json, records_from_json
    body = {"source": "x", "root": "/r", "items": [{"path": "a.png", "id": "a"}, {"path": "/abs/b.png"}],
            "after": 1}
    p = tmp_path / "lib.json.gz"
    p.write_bytes(_gzip.compress(json.dumps(body, indent=1).encode()))
    header = {}
    it = iter_records_from_json(str(p), header)
    first = next(it)
    assert first["path"] == str(tmp_path / "a.png")            # relative to the file
    assert header == {"source": "x", "root": "/r"}               # what came before the items
    assert [r["path"] for r in it] == ["/abs/b.png"]
    assert header["after"] == 1
    recs, head = records_from_json(str(p))
    assert len(recs) == 2 and head == {"source": "x", "root": "/r", "after": 1}
    # a top-level list, one record, a broken file (keeps what came before)
    (tmp_path / "list.json").write_text(json.dumps([{"path": "/l.png"}]))
    assert [r["path"] for r in iter_records_from_json(str(tmp_path / "list.json"))] == ["/l.png"]
    (tmp_path / "one.json").write_text(json.dumps({"path": "/one.png", "name": "one"}))
    one_head = {}
    assert [r["name"] for r in iter_records_from_json(str(tmp_path / "one.json"), one_head)] == ["one"]
    assert one_head == {}
    (tmp_path / "bad.json").write_text('{"items": [{"path": "/ok.png"}, {"path": ')
    assert [r["path"] for r in iter_records_from_json(str(tmp_path / "bad.json"))] == ["/ok.png"]
    src = JsonFileSource(str(p))
    assert [r.get("id") for r in src.iter_load()] == ["a", None] and src.header["root"] == "/r"
