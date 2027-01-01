"""Verdandi, the uv language: uv.lock → a list of packages. The packages are those of pip, so names, versions and addresses come
from python.py; only the file itself is here. It has a name of its own because Dependabot gives it one.

The format: https://docs.astral.sh/uv/concepts/projects/layout/#the-lockfile
"""
from __future__ import annotations

from . import python
from .python import (
    AREAS,
    COMMIT,
    MAX_BYTES,
    NAME,
    USUAL,
    VERSION,
    WHOLE,
    WORDS,
    breaking,
    brought,
    canon,
    exact,
    family,
    lower,
    order,
    plain,
    rows,
    server,
    table,
    text,
    twin,
)

__all__ = ["AREAS", "NAME", "USUAL", "VERSION", "WHOLE", "WORDS", "breaking", "brought", "exact", "family", "lower", "order",
           "twin"]
TITLE = "Python (uv)"
FILES = ("**/uv.lock",)
NOT_YET = ()
BESIDE = {}  # the project and its groups are in uv.lock itself
READS = "`uv.lock` version 1"


def place_of(name, version, source, files):
    """Where a package comes from → (kind, address, checksums besides those of files). uv always writes exactly one place."""
    if len(source.keys() - {"subdirectory"}) != 1:
        return "url", "?", []
    if where := text(source, "git"):  # https://github.com/someone/name?rev=main#commit
        found = server(where)
        commit = found[2] if found else ""
        return "git", python.git_of(where.partition("?")[0].partition("#")[0]), (
            [f"git-{commit}"] if COMMIT.fullmatch(commit) else [])
    if where := text(source, "registry"):
        if "://" not in where:
            return "file", where, []
        urls = [file["path"] if "path" in file else file.get("url") for file in files]
        return *python.shipped(name, version, python.index_of(where), urls), []
    if where := text(source, "url"):
        return "url", python.archive_of(where, version), []
    for key, kind in (("path", "file"), ("directory", "folder")):
        if where := text(source, key):
            return kind, where, []
    return "url", "?", []


def asks_of(raw):
    """[{ name = "a", version = "1.0", extra = ["x"] }] → [(name, version or nothing, extras)]."""
    return [(plain(one.get("name")), canon(text(one, "version")),
             [plain(extra) for extra in one.get("extra") or () if isinstance(extra, str)]) for one in rows(raw)]


def parse(lock):
    if lock.get("version") != 1:
        return "format"
    tree, manifest, own = python.Tree(), table(lock, "manifest"), 0
    members = {plain(name) for name in manifest.get("members") or ()}

    def folder(entry):
        """A folder with the project's own code. What is also downloaded is no longer its own, whatever it is called."""
        source = table(entry, "source")
        return text(source, "virtual") or text(source, "editable") if len(source) == 1 else ""
    # The project is what sits in the root or is named in members; it asks for other folders itself, perhaps for development only.
    rooted = bool(members) or any(folder(entry) == "." for entry in rows(lock.get("package")))
    for entry in rows(lock.get("package")):
        name, version, source = plain(entry.get("name")), canon(text(entry, "version")), table(entry, "source")
        asks = {"": asks_of(entry.get("dependencies"))}
        asks |= {plain(extra): asks_of(some) for extra, some in table(entry, "optional-dependencies").items()}
        where = folder(entry)
        if where == "." or (where and not rooted) or (name in members and (where or source.keys() == {"directory"})):
            own += 1
            tree.add(name, version, "own", "", asks=asks)
            place = where or text(source, "directory") or "."
            tree.roots += [(place, *one, False) for some in asks.values() for one in some]
            tree.roots += [(place, *one, True) for some in table(entry, "dev-dependencies").values() for one in asks_of(some)]
            continue
        if where:
            tree.add(name, version, "folder", where, asks=asks)
            continue
        wheels, sdist = rows(entry.get("wheels")), table(entry, "sdist")
        files = [*wheels, *([sdist] if sdist else [])]
        kind, address, sums = place_of(name, version, source, files)
        for file in files:
            found = server(file.get("url"))
            title = text(file, "filename") or text(file, "path") or (found[1] if found else "")
            sums += python.marked(title.rpartition("/")[2], file.get("hash"))
        tree.add(name, version, kind, address, sums=sums, asks=asks, script=not wheels and kind != "folder" and (
            bool(sdist) or kind == "git"))
    # For a script, or for groups without a package of their own, manifest speaks
    tree.roots += [(".", *one, False) for one in asks_of(manifest.get("requirements"))]
    tree.roots += [(".", *one, True) for some in table(manifest, "dependency-groups").values() for one in asks_of(some)]
    tree.own = max(1, own)
    tree.spread()
    return tree.done()


def read(data, path="", beside=None):
    if len(data) > MAX_BYTES:
        return "too-big"
    if python.tomllib is None:
        return "old-python"
    try:
        return parse(python.tomllib.loads(data.decode("utf-8-sig")))
    except (ValueError, TypeError, AttributeError, RecursionError):
        return "unreadable"
