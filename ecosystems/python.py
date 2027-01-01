"""Verdandi, the Python language: poetry.lock, Pipfile.lock, pylock.toml and requirements.txt → a list of packages.

It does not run pip, does not go to the network, opens no files: bytes in, records out. What is in a record is said next door,
in __init__.py; what is common to all languages is in comparison.py. Dependabot calls all of this pip, and uv.lock has a name of
its own, uv: that one is in uv.py, but the parsing they share is here.

Package names are in one form (PEP 503), versions are ordered by PEP 440. The formats:
https://packaging.python.org/en/latest/specifications/pylock-toml/
https://pip.pypa.io/en/stable/reference/requirements-file-format/
"""
from __future__ import annotations

import functools
import hashlib
import json
import re
import shlex
from collections import defaultdict, deque
from urllib.parse import unquote, urlsplit

try:
    import tomllib
except ImportError:  # Python 3.10 and older, as on ubuntu-22.04: all the other files can still be read
    tomllib = None

TITLE = "Python"
FILES = ("**/poetry.lock", "**/Pipfile.lock", "**/pylock.toml", "**/pylock.*.toml", "**/*requirements*.txt",
         "**/requirements/**/*.txt", "**/*constraints*.txt")
NOT_YET = ("**/pdm.lock",)
BESIDE = {"poetry.lock": "pyproject.toml", "Pipfile.lock": "Pipfile"}  # direct dependencies are named there
READS = "`poetry.lock` 1.x, 2.x; `Pipfile.lock` 6; `pylock.toml` 1.0"
USUAL = "registry"
WHOLE = False
AREAS = ("product", "dev", "any")  # any: the file does not say where the package ends up
WORDS = {
    "started": ("- ⚙️ **No ready-made wheel any more**, installing it runs its build code: {what}",
                "- ⚙️ **Готового колеса больше нет**, при установке исполнится код сборки: {what}"),
    "scripts": ("- ⚙️ New package without a ready-made wheel, installing it runs its build code: {what}",
                "- ⚙️ Новый пакет без готового колеса, при установке исполнится код сборки: {what}"),
}
MAX_BYTES = 16 * 1024 * 1024  # the biggest real ones are about four

NAME = re.compile(r"[A-Za-z0-9]([A-Za-z0-9._\-]{0,212}[A-Za-z0-9])?")
VERSION = re.compile(
    r"v?(?:(?P<epoch>[0-9]{1,16})!)?(?P<release>[0-9]{1,16}(?:\.[0-9]{1,16}){0,7})"
    r"(?:[-_.]?(?P<early>alpha|a|beta|b|preview|pre|c|rc)[-_.]?(?P<early_n>[0-9]{0,16}))?"
    r"(?:-(?P<again>[0-9]{1,16})|[-_.]?(?P<post>post|rev|r)[-_.]?(?P<post_n>[0-9]{0,16}))?"
    r"(?:[-_.]?(?P<dev>dev)[-_.]?(?P<dev_n>[0-9]{0,16}))?"
    r"(?:\+(?P<local>[a-z0-9]{1,40}(?:[-_.][a-z0-9]{1,40}){0,5}))?", re.I | re.A)
EARLY = {"alpha": "a", "beta": "b", "c": "rc", "pre": "rc", "preview": "rc"}
COMMIT = re.compile(r"[0-9a-f]{40}([0-9a-f]{24})?")
SUM = re.compile(r"(md5|sha1|sha224|sha256|sha384|sha512|blake2b|blake2s)[:=]([0-9a-fA-F]{32,128})")
# Python and uv read an address with a backslash or a space differently: https://evil\\@files.pythonhosted.org/… is PyPI for
# Python, but uv goes to evil. Package managers never write such addresses themselves.
CLEAR = re.compile(r"[!-\[\]-~]+")
SCP = re.compile(r"[\w.\-]+@([\w.\-]+):(?!/)([\w./\-~]+)", re.A)  # git@github.com:someone/thing.git
ARCHIVES = (".whl", ".zip", ".tar.gz", ".tgz", ".tar.bz2", ".tbz", ".tar.xz", ".txz", ".tar")
PYPI, FILES_OF_PYPI = "pypi.org/simple", "files.pythonhosted.org"


# ---------------------------------------------------------------- names and versions

def plain(name):
    """PEP 503: Foo.Bar_baz and foo-bar-baz are one package."""
    return re.sub(r"[-_.]+", "-", name).lower() if isinstance(name, str) else ""


@functools.lru_cache(100_000)
def canon(version):
    """One spelling for one version: v1.0-RC.1 → 1.0rc1. If it does not follow PEP 440, as it is."""
    if not isinstance(version, str) or len(version) > 100 or not (found := VERSION.fullmatch(version)):
        return version if isinstance(version, str) else ""
    part = found.groupdict()
    text = f"{int(part['epoch'])}!" if part["epoch"] and int(part["epoch"]) else ""
    text += ".".join(str(int(number)) for number in part["release"].split("."))
    if early := part["early"]:
        text += EARLY.get(early.lower(), early.lower()) + str(int(part["early_n"] or 0))
    if part["post"] or part["again"]:
        text += f".post{int(part['again'] or part['post_n'] or 0)}"
    if part["dev"]:
        text += f".dev{int(part['dev_n'] or 0)}"
    return text + (f"+{re.sub('[-_]', '.', part['local'].lower())}" if part["local"] else "")


@functools.lru_cache(100_000)
def order(version):
    """The order of PEP 440: 1.0.dev1 < 1.0a1 < 1.0rc1 < 1.0 < 1.0+cpu < 1.0.post1 < 1!0.1. What is not a version comes first."""
    if not (found := VERSION.fullmatch(canon(version))):
        return (-1, [], (0,), 0, (0, 0), [])
    part = found.groupdict()
    release = [int(number) for number in part["release"].split(".")]
    while release and not release[-1]:
        release.pop()
    early = (1, part["early"], int(part["early_n"])) if part["early"] else (0,) if part["dev"] and not part["post"] else (2,)
    local = [(1, int(word), "") if word.isdigit() else (0, 0, word) for word in (part["local"] or "").split(".") if word]
    return (int(part["epoch"] or 0), release, early, int(part["post_n"]) + 1 if part["post"] else 0,
            (0, int(part["dev_n"])) if part["dev"] else (1, 0), local)


def lower(old, new):
    return order(new) < order(old)


def exact(version):
    return bool(version)


def line(version):
    """The line inside which things usually do not break: 2.31.0 → [2], 0.3.1 → [0, 3]. Nobody promises it, it is only a habit."""
    epoch, numbers, *_ = order(version)
    first = next((i for i, n in enumerate(numbers) if n), len(numbers))
    return epoch, numbers[:first + 1]


def breaking(old, new):
    (was, left), (now, right) = line(old), line(new)
    years = all(len(found) == 1 and found[0] >= 1900 for found in (left, right))  # 2026.1 → 2027.1 is just a new year
    return was != now or (left != right and not years)


def family(name):
    return ""


def twin(name):
    return ""


# ---------------------------------------------------------------- where it comes from

def server(url):
    """Address → (server, path, what follows #), or None if different programs would understand it differently."""
    if not isinstance(url, str) or not CLEAR.fullmatch(url):
        return None
    if found := SCP.fullmatch(url.removeprefix("git+")):
        return found[1].lower(), "/" + found[2], ""
    try:
        parts = urlsplit(url)
        host = (parts.hostname or "") + (f":{parts.port}" if parts.port else "")
    except ValueError:
        return None
    return (("" if parts.scheme.endswith("https") else f"{parts.scheme}://") + host, unquote(parts.path),
            parts.fragment) if parts.hostname else None


def index_of(url):
    """The address of a registry in one form: without https, login, password and the last slash."""
    found = server(url)
    return found[0] + found[1].rstrip("/") if found else "?"


def git_of(url):
    found = server(url)
    return found[0].rpartition("://")[2] + found[1].partition("@")[0].removesuffix(".git") if found else "?"


def archive_of(url, version):
    """Where the archive is; an asterisk stands for the version, so that the same place is not news with every release."""
    found = server(url)
    if not found or "*" in found[1]:
        return "?"
    return found[0] + (found[1].replace(version, "*") if version else found[1])


def hashes(raw):
    """Checksums: "sha256:…", a list of such strings or a table {sha256 = "…"} → [(algorithm, checksum)]."""
    if isinstance(raw, dict):
        raw = [f"{kind}:{one}" for kind, one in raw.items()]
    found = [SUM.fullmatch(one) for one in (raw if isinstance(raw, list) else [raw]) if isinstance(one, str)]
    return [(one[1], one[2].lower()) for one in found if one]


def marked(file, raw):
    """A version has dozens of files, each to be checked against its own earlier self: a short mark of the file goes before the
    checksum. No file name: the mark of the checksum itself, which still shows whether it is the same one or a new one."""
    return [f"{hashlib.sha256((file or one).encode()).hexdigest()[:8]}:{kind}-{one}" for kind, one in hashes(raw)]


def fits(name, version, file):
    """Is it the right package, judging by the file name. A stranger could come under a name that is known."""
    if file.endswith(".whl"):
        parts = file.split("-")
        return len(parts) >= 5 and plain(parts[0]) == name and order(parts[1].replace("_", ".")) == order(version)
    stem = next((file.removesuffix(end) for end in ARCHIVES if file.endswith(end)), file)
    title, _, number = stem.rpartition("-")
    if VERSION.fullmatch(number):
        return plain(title) == name and order(number) == order(version)
    return bool(re.match(re.escape(name) + r"-v?[0-9]", plain(stem)))  # a dash inside the version: 1.0-beta


def shipped(name, version, index, files):
    """A package from a registry whose files have addresses in the list → (kind, address). One registry is named, but the
    files come from their own addresses: another server is no longer the registry. A foreign index is named even then."""
    scheme, mark, rest = index.rpartition("://")
    homes, strange = {scheme + mark + rest.partition("/")[0], FILES_OF_PYPI if index == PYPI else ""}, set()
    for url in files:
        if url is None:
            continue  # no address: then it is downloaded from the registry itself
        found = server(url)
        if not found:
            return "url", "?"
        if found[0] not in homes:
            strange.add(found[0])
        elif not fits(name, version, file := found[1].rpartition("/")[2]):
            strange.add(f"{found[0]}/{file}")
    return ("url", "+".join([*([] if index == PYPI else [index]), *sorted(strange)])) if strange else ("registry", index)


# ---------------------------------------------------------------- the tree

class Tree:
    """What is collected from any file. asks: place → {extra: [(name, version or nothing, extras)]}; roots: what the project
    itself asks for."""

    def __init__(self):
        self.copies, self.names, self.asks, self.roots = {}, defaultdict(list), {}, []
        self.own, self.loose, self.nested = 1, {}, []

    def add(self, name, version, kind, address, *, sums=(), script=False, area="any", asks=None):
        spot = str(len(self.asks))
        self.names[name].append((spot, version))
        self.asks[spot] = asks or {}
        if kind != "own":
            self.copies[spot] = {"name": name, "version": version, "area": area, "kind": kind, "address": address,
                                 "sums": sorted(set(sums)), "script": script, "alias": ""}
        return spot

    def find(self, name, version):
        """One version for one Python, another for the next: then the list names the version; if it does not, all of them fit."""
        return [spot for spot, found in self.names.get(name, ()) if not version or found == version]

    def walk(self, starts, came, seen):
        """Everything that starts bring along: place → whose name brought it. Packages of an extra, only if it was asked for."""
        queue = deque(starts)
        while queue:
            spot, extras, root = queue.popleft()
            came.setdefault(spot, root)
            for extra in ("", *extras):
                if (spot, extra) not in seen:
                    seen.add((spot, extra))
                    queue.extend((found, more, root) for name, version, more in self.asks[spot].get(extra, ())
                                 for found in self.find(name, version))
        return came

    def starts(self, dev=None, names=None, others=False):
        return [(spot, extras, name) for _, name, version, extras, is_dev in self.roots if dev in (None, is_dev)
                and (names is None or (name in names) is not others) for spot in self.find(name, version)]

    def spread(self):
        """In the product is everything that can be reached from ordinary dependencies; the rest is development only."""
        product = self.walk(self.starts(dev=False), {}, set())
        for spot, copy in self.copies.items():
            copy["area"] = "product" if spot in product else "dev"

    def done(self, tree=True):
        direct = [{"from": place, "as": name, "name": name, "version": self.copies[spot]["version"], "spot": spot}
                  for place, name, version, *_ in self.roots for spot in self.find(name, version)
                  if spot in self.copies and self.copies[spot]["kind"] != "folder"]
        return {"copies": self.copies, "direct": direct, "own": self.own, "tree": tree, "loose": self.loose,
                "nested": sorted(set(self.nested)), "whole": self}


def brought(tree, first):
    """place → name of the direct dependency that brought the package. It starts with first: those the pull request changed."""
    if "whole" not in tree:
        return {}
    came, seen = {}, set()
    for others in (False, True):
        tree["whole"].walk(tree["whole"].starts(names=first, others=others), came, seen)
    return came


# ---------------------------------------------------------------- pyproject.toml and Pipfile: what the project itself wants

ASKED = re.compile(r"\s*([A-Za-z0-9](?:[A-Za-z0-9._\-]*[A-Za-z0-9])?)\s*(?:\[([^\]]*)\])?\s*(.*)", re.S)


def asked(text):
    """uvicorn[standard]>=0.30; python_version > "3.9" → (name, extras, the rest)."""
    found = ASKED.fullmatch(text) if isinstance(text, str) else None
    return (plain(found[1]), [plain(extra.strip()) for extra in (found[2] or "").split(",") if extra.strip()],
            found[3]) if found else ("", [], "")


def table(raw, *path):
    for key in path:
        raw = raw.get(key) if isinstance(raw, dict) else None
    return raw if isinstance(raw, dict) else {}


def rows(raw):
    return [row for row in raw if isinstance(row, dict)] if isinstance(raw, list) else []


def text(raw, key):
    return raw[key] if isinstance(raw.get(key), str) else ""


def toml(data):
    if tomllib is None:
        return None
    try:
        return tomllib.loads(data.decode("utf-8-sig"))
    except (ValueError, RecursionError):
        return None


def wanted(project):
    """pyproject.toml → [(name, extras, is it for development)]."""
    found, poetry = [], table(project, "tool", "poetry")
    about = table(project, "project")
    listed = {False: [about.get("dependencies"), *table(about, "optional-dependencies").values()],
              True: list(table(project, "dependency-groups").values())}
    for dev, lists in listed.items():
        found += [(*asked(one)[:2], dev) for some in lists if isinstance(some, list) for one in some if isinstance(one, str)]
    tables = [(table(poetry, "dependencies"), False), (table(poetry, "dev-dependencies"), True),
              *((table(group, "dependencies"), True) for group in table(poetry, "group").values())]
    for some, dev in tables:
        for name, spec in some.items():
            extras = [plain(extra) for one in (spec if isinstance(spec, list) else [spec]) if isinstance(one, dict)
                      for extra in (one.get("extras") if isinstance(one.get("extras"), list) else [])]
            found.append((plain(name), extras, dev))
    return [one for one in found if one[0] not in ("", "python")]


# ---------------------------------------------------------------- poetry.lock

def read_poetry(lock, beside):
    meta = table(lock, "metadata")
    if text(meta, "lock-version").partition(".")[0] not in ("1", "2"):
        return "format"
    tree, grouped, named = Tree(), True, set()
    for entry in rows(lock.get("package")):
        name, version, source = plain(entry.get("name")), canon(entry.get("version")), table(entry, "source")
        files = rows(entry.get("files")) or rows(table(meta, "files").get(entry.get("name")))
        sums = [one for file in files for one in marked(text(file, "file"), file.get("hash"))]
        kind, where = text(source, "type"), text(source, "url")
        wheel = any(text(file, "file").endswith(".whl") for file in files)
        script = bool(files) and not wheel
        if kind == "git":
            commit = text(source, "resolved_reference")
            sums, script = [f"git-{commit}"] if COMMIT.fullmatch(commit) else [], True
            place = ("git", git_of(where))
        elif kind == "url":
            place, script = ("url", archive_of(where, version)), not wheel and not where.endswith(".whl")
        elif kind in ("file", "directory"):
            place = ("file" if kind == "file" else "folder", where)
        elif kind in ("", "legacy", "pypi"):
            place = ("registry", index_of(where) if where else PYPI)
        else:
            place = ("url", index_of(where))
        asks = defaultdict(list)
        for other, spec in table(entry, "dependencies").items():
            specs = [one for one in (spec if isinstance(spec, list) else [spec]) if isinstance(one, dict)]
            extras = sorted({plain(extra) for one in specs for extra in one.get("extras") or () if isinstance(extra, str)})
            if not (specs and all(one.get("optional") for one in specs)):
                asks[""].append((plain(other), "", extras))
        for extra, some in table(entry, "extras").items():
            asks[plain(extra)] += [(*asked(one)[:1], "", asked(one)[1]) for one in some if isinstance(some, list)]
        groups = entry.get("groups")
        area = "product" if (isinstance(groups, list) and "main" in groups) or entry.get("category") == "main" else "dev"
        grouped &= isinstance(groups, list) or "category" in entry
        tree.add(name, version, *place, sums=sums, script=script, area=area, asks=asks)
        named |= {other for some in asks.values() for other, *_ in some}
    project = toml(beside) if beside else None
    roots = wanted(project) if project else [(name, [], False) for name in tree.names if name not in named]
    tree.roots = [(".", name, "", extras, dev) for name, extras, dev in roots]
    if not grouped:
        tree.spread()
    return tree.done()


# ---------------------------------------------------------------- Pipfile.lock

def read_pipenv(lock, beside):
    meta = table(lock, "_meta")
    if meta.get("pipfile-spec") != 6:
        return "format"
    sources = rows(meta.get("sources"))
    known = {text(source, "name"): index_of(source.get("url")) for source in reversed(sources)}
    usual = index_of(sources[0].get("url")) if sources else PYPI
    tree, project = Tree(), toml(beside) if beside else None
    for part, some in lock.items():
        for raw, entry in (some.items() if part != "_meta" and isinstance(some, dict) else ()):
            name, version, sums = plain(raw), "", [one for one in entry.get("hashes") or [] if isinstance(one, str)]
            if text(entry, "version").startswith("=="):
                version = canon(entry["version"].lstrip("= "))
            if vcs := next((one for one in ("git", "svn", "hg", "bzr") if one in entry), ""):
                place, commit = ("git", git_of(entry[vcs])), text(entry, "ref")
                tree.add(name, version, *place, sums=[f"git-{commit}"] if COMMIT.fullmatch(commit) else [], script=True,
                         area="product" if part == "default" else "dev")
                if not COMMIT.fullmatch(commit):
                    tree.loose[name] = commit
                continue
            if where := text(entry, "file") or text(entry, "path"):
                place = ("file" if "file" in entry else "folder", where)
                if "://" in where:
                    place = ("url", archive_of(where, version))
            else:
                place = ("registry", known.get(entry.get("index"), "?") if "index" in entry else usual)
                if not version:
                    tree.loose[name] = text(entry, "version")
            tree.add(name, version, *place, sums=[one for raw_sum in sums for one in marked("", raw_sum)],
                     area="product" if part == "default" else "dev")
    direct = {plain(name) for part, some in (project or {}).items() if part not in ("source", "requires", "scripts", "pipenv")
              and isinstance(some, dict) for name in some}
    tree.roots = [(".", name, "", [], False) for name in tree.names if name in direct or project is None]
    return tree.done(tree=project is not None)


# ---------------------------------------------------------------- pylock.toml

def read_pylock(lock):
    if text(lock, "lock-version").partition(".")[0] != "1":
        return "format"
    tree = Tree()
    for entry in rows(lock.get("packages")):
        name, version = plain(entry.get("name")), canon(entry.get("version", ""))
        vcs, folder, archive, sdist = (table(entry, key) for key in ("vcs", "directory", "archive", "sdist"))
        files = [*rows(entry.get("wheels")), *([sdist] if sdist else [])]
        sums, script = [], not rows(entry.get("wheels"))
        if vcs:
            commit = text(vcs, "commit-id")
            place = ("git", git_of(vcs["url"]) if "url" in vcs else text(vcs, "path"))
            sums = [f"git-{commit}"] if COMMIT.fullmatch(commit) else []
        elif folder:
            place, script = ("folder", text(folder, "path")), False
        elif archive:
            where = text(archive, "path") or text(archive, "url")
            place = ("file", where) if "path" in archive else ("url", archive_of(where, version))
            sums, script = marked("", archive.get("hashes")), not where.partition("#")[0].endswith(".whl")
        elif local := [text(file, "path") for file in files if "path" in file]:  # path comes before url
            place = ("file", local[0].rpartition("/")[0] or ".")
        else:
            urls = [file.get("url") for file in files]
            hosts = {found[0] for url in urls if (found := server(url))}
            if "index" in entry or any(urls):
                index = index_of(entry["index"]) if "index" in entry else PYPI if hosts <= {FILES_OF_PYPI} else min(hosts)
                place = shipped(name, version, index, urls)
            else:
                place = ("unknown", "")
        for file in files:
            address = server(file.get("url"))
            title = text(file, "name") or (text(file, "path") or (address[1] if address else "")).rpartition("/")[2]
            sums += marked(title, file.get("hashes"))
        tree.roots.append((".", name, version, [], False))
        tree.add(name, version, *place, sums=sums, script=script)
    return tree.done(tree=False)


# ---------------------------------------------------------------- requirements.txt

# What pip understands inside the file, and whether it takes a value. A long name may be cut short: --extra-index is the same.
SHORT = {"-i": "--index-url", "-c": "--constraint", "-r": "--requirement", "-e": "--editable", "-f": "--find-links",
         "-C": "--config-settings"}
LONG = {"--index-url": 1, "--pypi-url": 1, "--extra-index-url": 1, "--no-index": 0, "--constraint": 1, "--requirement": 1,
        "--editable": 1, "--find-links": 1, "--no-binary": 1, "--only-binary": 1, "--prefer-binary": 0, "--require-hashes": 0,
        "--no-require-hashes": 0, "--pre": 0, "--all-releases": 1, "--only-final": 1, "--trusted-host": 1, "--use-feature": 1,
        "--hash": 1, "--config-settings": 1, "--global-option": 1, "--install-option": 1}
CODING = re.compile(rb"coding[:=]\s*([-\w.]+)")
CLAUSE = re.compile(r"\s*(===|==|~=|!=|<=|>=|<|>)\s*([^\s,;()]+)\s*")


def split_note(line):
    """A comment starts with # that has a space or the start of the line before it."""
    at = line.find("#")
    while at > 0 and not line[at - 1].isspace():
        at = line.find("#", at + 1)
    return (line, "") if at < 0 else (line[:at], line[at + 1:])


def joined(content):
    """The lines as pip joins them: first the backslash at the end, then the comments."""
    held = []
    for raw in content.splitlines():
        alone = raw.lstrip().startswith("#")
        if raw.endswith("\\") and not alone:
            if split_note(raw)[1]:
                raise ValueError("note")  # "a==1 # \\": pip glues the next line to the comment, uv reads it by itself
            held.append(raw.strip("\\"))
            continue
        code, note = split_note("".join([*held, " " if alone else "", raw]))
        held = []
        yield code.strip(), note
    yield split_note("".join(held))[0].strip(), ""


def options(words):
    """The options of a line → [(long name, value)]. An unknown option is an error, as in pip."""
    found, words = [], deque(words)
    while words:
        word = words.popleft()
        name, given, value = word.partition("=")
        if not word.startswith("--"):
            name, value = SHORT.get(word[:2], ""), word[2:]
            given = bool(value)
        fitting = [name] if name in LONG else [known for known in LONG if len(name) > 2 and known.startswith(name)]
        if len(fitting) != 1 or (given and not LONG[fitting[0]]):
            raise ValueError(word)
        if LONG[fitting[0]] and not given:
            if not words:
                raise ValueError(word)
            value = words.popleft()
        found.append((fitting[0], value))
    return found


def from_address(tree, name, where, extras):
    """A package by its address: from Git, as an archive or as a folder."""
    where = where.partition(";")[0].strip()
    base, _, tail = where.partition("#")
    egg = next((part.partition("=")[2] for part in tail.split("&") if part.startswith("egg=")), "")
    base, _, after = base.partition(" ")
    file = unquote(base.rstrip("/").rpartition("/")[2])
    archive = file.lower().endswith(ARCHIVES)
    if not name:
        name = asked(egg)[0] or plain(file.partition("-")[0] if archive else file.partition("@")[0].removesuffix(".git")) or "?"
    if re.match(r"(git|hg|svn|bzr)\+", base):
        found = server(base)
        commit = found[1].partition("@")[2] if found else ""
        pinned = COMMIT.fullmatch(commit)
        tree.add(name, "", "git", git_of(base), sums=[f"git-{commit}"] if pinned else [], script=True)
        if not pinned:
            tree.loose[name] = f"{base} {extras}"
    elif "://" in base and not base.startswith("file:"):
        version = canon(file.split("-")[1]) if file.endswith(".whl") and file.count("-") >= 4 else ""
        tree.add(name, version, "url", archive_of(base, version), sums=marked(file, tail.split("&")),
                 script=not file.endswith(".whl"))
    elif archive:
        tree.add(name, "", "file", base)
    elif base.startswith("file:") or not (after or set("$@:") & set(where)):
        return "", ""  # a folder: the project's own code
    else:  # ${X}/name: pip and uv put an environment variable here, and it can bring anything
        tree.add(name, "", "url", "?")
        tree.loose[name] = f"{base} {extras}"
    return name, tree.copies[str(len(tree.asks) - 1)]["version"]


def read_requirements(data):
    for start in data.split(b"\n", 2)[:2]:  # a file may name its own encoding, and then pip reads it unlike us
        if start.startswith(b"#") and (found := CODING.search(start)) and found[1].lower() not in (b"utf-8", b"utf8", b"ascii"):
            return "unreadable"
    tree, lines = Tree(), []
    index, extra, links, brings, last, listing = PYPI, set(), set(), defaultdict(list), "", False
    try:
        for code, note in joined(data.decode("utf-8-sig")):
            if code:
                words = code.split(" ")
                first = next((i for i, word in enumerate(words) if word.startswith("-")), len(words))
                given = options(shlex.split(" ".join(words[first:])))
                last = " ".join(words[:first]).strip()
                if not last:
                    last = next((value for name, value in given if name == "--editable"), "")
                    for name, value in given:
                        if name in ("--index-url", "--pypi-url"):
                            index = index_of(value)
                        elif name == "--no-index":
                            index = ""
                        elif name in ("--extra-index-url", "--find-links"):
                            (extra if name[2] == "e" else links).add(index_of(value) if "://" in value else value)
                        elif name in ("--requirement", "--constraint"):
                            tree.nested.append(index_of(value) if "://" in value else value)
                if last:
                    lines.append((last, [value for name, value in given if name == "--hash"]))
            # pip-compile and uv write who brought the package: "# via flask", or a column of names
            listing = bool(re.match(r"\s*via\b", note)) or (listing and not code and note.startswith("   "))
            if last and listing:
                brings[len(lines)] += [one.strip() for one in re.sub(r"^\s*via\b", "", note).split(",") if one.strip()]
    except ValueError:
        return "unreadable"
    place, parents = "+".join(filter(None, [index, *sorted(extra - {index}), *sorted(links)])), {}
    for number, (code, sums) in enumerate(lines, 1):
        name, extras, rest = asked(code)
        rest = rest.strip()
        spec = rest.partition(";")[0].strip().removeprefix("(").removesuffix(")")
        clauses = [CLAUSE.fullmatch(one) for one in spec.split(",")] if spec else []
        clear = name and all(clauses)
        if rest.startswith("@") and name:
            name, version = from_address(tree, name, rest[1:].strip(), extras)
        elif "://" in code.partition(";")[0] or code.startswith((".", "/", "git+")) or code.lower().endswith(ARCHIVES) or (
                not clear and "/" in code):  # the last one is a folder without a dot in front
            name, version = from_address(tree, "", code, extras)
        elif not clear:
            return "unreadable"
        else:
            version = next((canon(one[2]) for one in clauses if one[1] in ("==", "===") and "*" not in one[2]), "")
            if not version:
                tree.loose[name] = f"{tree.loose.get(name, '')} {extras} {rest}"
            tree.add(name, version, "registry", place, sums=[one for raw in sums for one in marked("", raw)])
        if name:
            parents[(name, version)] = brings.get(number, [])
    told = any(parents.values())
    for (name, version), some in parents.items():
        who = [plain(one.partition("[")[0]) for one in some if NAME.fullmatch(one.partition("[")[0])]
        who = [one for one in who if one in tree.names]
        if not told or not who or len(who) < len(some):  # asked for by the project: -r requirements.in, name (pyproject.toml)
            tree.roots.append((".", name, version, [], False))
        for spot in (spot for one in who for spot in tree.find(one, "")):
            tree.asks[spot].setdefault("", []).append((name, version, []))
    return tree.done(tree=told)


# ---------------------------------------------------------------- the way in

def read(data, path="", beside=None):
    """Bytes of the file → records and direct dependencies, or a word saying why not."""
    if len(data) > MAX_BYTES:
        return "too-big"
    file = path.rpartition("/")[2]
    try:
        if file.endswith(".txt"):
            return read_requirements(data)
        if file == "Pipfile.lock":
            return read_pipenv(json.loads(data.decode("utf-8-sig")), beside)
        if tomllib is None:
            return "old-python"
        lock = tomllib.loads(data.decode("utf-8-sig"))
        return read_poetry(lock, beside) if file == "poetry.lock" else read_pylock(lock)
    except (ValueError, TypeError, AttributeError, RecursionError):  # another format or a spoilt field: no guessing
        return "unreadable"
