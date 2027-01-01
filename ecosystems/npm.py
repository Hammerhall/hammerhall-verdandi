"""Verdandi, the npm language: package-lock.json → list of packages.

It does not run npm, does not go to the network and opens no files: bytes in, records out. What is in a record is described in
__init__.py; what all languages share is in comparison.py. Here is only what npm alone knows. The format of the file:
https://docs.npmjs.com/cli/v11/configuring-npm/package-lock-json
"""
from __future__ import annotations

import json
import posixpath
import re
from collections import deque
from urllib.parse import unquote, urlsplit

TITLE = "npm"
FILES = ("**/package-lock.json", "**/npm-shrinkwrap.json")
# npm packages too, but in formats of their own: for now the bot only says it did not read them.
NOT_YET = ("**/pnpm-lock.yaml", "**/yarn.lock")
INSIDE = "node_modules/"
FORMATS = (2, 3)  # 1 is npm 5 and 6: it has no packages section
READS = "`lockfileVersion` 2, 3 (npm 7+)"
USUAL = "registry"
AREAS = ("product", "dev")
WHOLE = False
BESIDE = {}  # direct dependencies, and who asks for whom, are in the file itself
WORDS = {}  # the common ones will do: npm is what "packages from a registry" means
# Real files stay below this: big projects have thousands of packages, places up to 110 characters, searches up to a million.
MAX_PACKAGES, MAX_PLACE = 200_000, 1000
MAX_SEARCH = 30_000_000  # length of a place × how many packages are asked for from there, over all places

NAME = re.compile(r"(@[A-Za-z0-9._~\-]{1,214}/)?[A-Za-z0-9._~\-]{1,214}")
VERSION = re.compile(r"[0-9]{1,16}(\.[0-9]{1,16}){0,3}(-[0-9A-Za-z.\-]{1,100})?(\+[0-9A-Za-z.\-]{1,100})?")
SUM = re.compile(r"(md5|sha1|sha256|sha384|sha512)-[A-Za-z0-9+/]{16,100}={0,2}")
COMMIT = re.compile(r"[0-9a-f]{40}([0-9a-f]{24})?")
# Python and Node disagree about addresses with a backslash, a space or non-Latin letters: https://evil\\@registry.npmjs.org/… is
# the npm registry to Python, while npm goes to evil. npm itself never writes such addresses.
CLEAR = re.compile(r"[!-\[\]-~]+")
SCRIPTS = ("preinstall", "install", "postinstall")


# ---------------------------------------------------------------- versions

def order(version):
    """The semver order: 1.0.0-rc.2 < 1.0.0-rc.10 < 1.0.0. Whatever follows "+" does not change it."""
    numbers, _, early = version.partition("+")[0].partition("-")
    words = [(0, int(word), "") if word.isdigit() else (1, 0, word) for word in early.split(".")] if early else []
    return [int(n) for n in numbers.split(".") if n], not early, words


def line(version):
    """The line within which compatibility is promised: 1.2.3 → [1], 0.3.1 → [0, 3]. ^ in package.json counts the same way."""
    numbers = order(version)[0]
    first = next((i for i, n in enumerate(numbers) if n), len(numbers))
    return numbers[:first + 1]


def breaking(old, new):
    return line(old) != line(new)


def lower(old, new):
    return order(new) < order(old)


def exact(version):
    return bool(version)


def family(name):
    """Packages of one @scope with the same jump read as one event."""
    return name.partition("/")[0] + "/" if name.startswith("@") else ""


def twin(name):
    return ""  # @types/node and node are different packages, not one from two owners


# ---------------------------------------------------------------- reading the file

def source(name, version, entry):
    """→ (kind, address, commit). The login with its password and everything after "?" are left out of the address."""
    where = entry.get("resolved")
    if not yes(where):
        return ("bundle" if yes(entry.get("inBundle")) else "unknown"), "", ""
    if not isinstance(where, str):
        return "url", "?", ""  # npm understands an address given as a list, too
    if where.startswith("file:"):
        return "file", where[5:], ""
    git = where.startswith("git")
    if not CLEAR.fullmatch(where):
        return "git" if git else "url", "?", ""
    try:
        url = urlsplit(where)
        host = (url.hostname or "") + (f":{url.port}" if url.port else "")
    except ValueError:
        return "git" if git else "url", "?", ""
    path = unquote(url.path)
    if not host and not git:
        return "url", where, ""  # a package name, a folder, https:///…: none of that belongs in the resolved field
    if git:
        return "git", host + path.removesuffix(".git"), url.fragment if COMMIT.fullmatch(url.fragment) else ""
    host = ("" if url.scheme == "https" else f"{url.scheme}://") + host
    if not VERSION.fullmatch(version):
        return "url", host + path, ""
    # In the address of a registry archive only the same version follows the package name. Otherwise something else would arrive
    # under this name. What stands before the name belongs to the registry: npm.jsr.io/~/11 is one just like registry.npmjs.org.
    number, short = version.partition("+")[0], name.rpartition("/")[2]
    if path.endswith(f"{number}.tgz"):
        for folder in ("-/", "download/", "", f"-/{number}/"):
            for file in (f"{short}-", f"{name}-", ""):
                if path.endswith(end := f"/{name}/{folder}{file}{number}.tgz"):
                    return "registry", host + path.removesuffix(end), ""
    if path.startswith(start := f"/download/{name}/{number}/") and COMMIT.fullmatch(path.removeprefix(start)):
        return "registry", host, ""  # this is how addresses look in GitHub Packages
    # Not a registry: the version in the address becomes an asterisk, so that the same place is not news with every new version.
    return "url", "?" if "*" in path else host + path.replace(number, "*"), ""


def sums(entry, commit):
    """Checksums of the contents; for a package from Git it is the commit."""
    text = entry.get("integrity")
    found = [part.partition("?")[0] for part in text.split()] if isinstance(text, str) else []
    return sorted({part for part in found if SUM.fullmatch(part)} | ({f"git-{commit}"} if commit else set()))


def needs(entry, own):
    """Whom a package asks for. devDependencies are installed for the project's own packages only."""
    for part in ("dependencies", "optionalDependencies", "peerDependencies", *(("devDependencies",) if own else ())):
        if isinstance(entry.get(part), dict):
            yield from entry[part]


def find(packages, place, name):
    """The place where Node will find a package: node_modules of this folder, then of the one above, and so on up to the root."""
    while True:
        spot = f"{place}/{INSIDE}{name}" if place else INSIDE + name
        if spot in packages:
            return spot
        if not place:
            return None
        place = place.rpartition("/")[0]


def text(entry, key):
    return entry[key] if isinstance(entry.get(key), str) else ""


def yes(value):
    """Is this a yes for npm: it is written in JavaScript, where everything is a yes except empty, zero and false."""
    return value not in (None, False, "", 0)


def runs(entry):
    """Will npm run code at install. It also runs scripts written right into the file, though it never puts them there."""
    scripts = entry.get("scripts")
    return yes(entry.get("hasInstallScript")) or (
        isinstance(scripts, dict) and any(yes(scripts.get(name)) for name in SCRIPTS))


def spot_of(place):
    """The place as npm will understand it: x/../node_modules/a is node_modules/a."""
    return "" if (clean := posixpath.normpath(place)) == "." else clean


def read(data, path="", beside=None):
    """Bytes of the file → records and direct dependencies, or a word saying why not."""
    try:
        lock = json.loads(data.decode("utf-8-sig"))
    except (ValueError, RecursionError):
        return "unreadable"
    if not isinstance(lock, dict):
        return "unreadable"
    if lock.get("lockfileVersion") not in FORMATS or not isinstance(lock.get("packages"), dict):
        return "format"
    packages = {spot_of(place): entry for place, entry in lock["packages"].items() if isinstance(entry, dict)}
    search = sum((len(place) + 1) * sum(1 for _ in needs(entry, True)) for place, entry in packages.items())
    if len(packages) > MAX_PACKAGES or max(map(len, packages), default=0) > MAX_PLACE or search > MAX_SEARCH:
        return "too-big"
    copies, direct = {}, []
    for place, entry in packages.items():
        inside, folder = place.rpartition(INSIDE)[2], None
        if INSIDE not in place:
            continue  # the root and the project's own packages: the project builds them itself
        if yes(entry.get("link")):
            folder = text(entry, "resolved")
            entry = packages.get(spot_of(folder), {})
        name, version = text(entry, "name") or inside, text(entry, "version")
        kind, address, commit = ("folder", folder, "") if folder is not None else source(name, version, entry)
        copies[place] = {
            "name": name, "version": version, "area": "dev" if entry.get("dev") is True else "product",
            "kind": kind, "address": address, "sums": [] if folder is not None else sums(entry, commit),
            "script": folder is None and runs(entry), "alias": inside if inside != name else ""}
    own = [place for place in packages if INSIDE not in place]
    for place in own:
        for asked in sorted(set(needs(packages[place], True))):
            spot = find(packages, place, asked)
            if spot and copies[spot]["kind"] != "folder":
                direct.append({"from": place or ".", "as": asked, "name": copies[spot]["name"],
                               "version": copies[spot]["version"], "spot": spot})
    return {"copies": copies, "direct": direct, "own": len(own), "tree": True, "loose": {}, "nested": [], "packages": packages}


def brought(tree, first):
    """place → name of the direct dependency that brought the package. Starts with first, the ones the pull request changed."""
    came = {}
    for chosen in (True, False):
        queue = deque((d["spot"], d["name"]) for d in tree["direct"] if (d["name"] in first) is chosen)
        while queue:
            place, root = queue.popleft()
            if place in came or tree["copies"][place]["kind"] == "folder":
                continue
            came[place] = root
            queue.extend((spot, root) for asked in needs(tree["packages"][place], False)
                         if (spot := find(tree["packages"], place, asked)) and spot not in came)
    return came
