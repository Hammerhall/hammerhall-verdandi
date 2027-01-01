#!/usr/bin/env python3
"""Verdandi: which libraries really changed version in this pull request.

Two halves, each with its own job in the workflow:

  collect  runs Maven on the code of the pull request and writes the lists to JSON. No permissions, no token.
  comment  never sees the code of the project. Reads the JSON, checks every field and writes a single comment.

Maven, GitHub and the frame of the comment are here. The other languages are in comparison.py and the ecosystems folder: their
lists already sit in files, so nobody else's code runs there. With ecosystems: maven the bot does not even look at them.

The JSON from the first half is untrusted: the pull request could have put anything into it. So the second half builds the whole
text of the comment by itself and takes from the file only what looks like library coordinates.
Only the standard library of Python, nothing to install. Everything the bot says is in the WORDS table at the end of the file,
in two languages.
"""
from __future__ import annotations

import argparse
import functools
import http.client
import json
import os
import posixpath
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from collections import defaultdict
from pathlib import Path
from typing import NamedTuple

PLUGIN = "org.apache.maven.plugins:maven-dependency-plugin:3.9.0:tree"
MARKER = "<!-- verdandi -->"
MODES = ("collect", "comment", "single")  # the mode setting; any other word is reported by the first step in action.yml
FORMAT = 4
MAX_JSON = 20 * 1024 * 1024
MAX_NUMBER = 10**9  # nobody has more lines or packages than this
MAX_BODY = 60_000  # GitHub allows 65,536 characters
SHOW = 12  # lines in one section before "and N more"
SPOILER = 250  # characters a spoiler with a full list takes, not counting its rows
REST = 25  # families in the line "The rest"
MANY = 20  # projects or paths in one line
MAX_AUTO, AUTO_SECONDS = 5, 300  # projects outside the named builds and seconds for all of them: the job has a limit of its own

# ---------------------------------------------------------------- first half: the lists


def git(repo, *args):
    # File names are not always UTF-8: surrogateescape carries them to the disk unchanged.
    done = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, encoding="utf-8", errors="surrogateescape",
                          check=False)
    if done.returncode:
        raise SystemExit(f"git {args[0]}: {done.stderr.strip()}")
    return done.stdout


def run_maven(mvn, folder, pom, out_name, log, timeout, pauses=(60, 180)):
    """One tree. A 429 from the repository is not the project's fault: wait and retry, but no more than twice."""
    command = [mvn, "-B", "-ntp", "-T1", "-f", str(folder / pom), PLUGIN,
               "-DoutputType=json", f"-DoutputFile={out_name}"]
    for pause in (*pauses, None):
        start = log.tell()
        try:
            code = subprocess.run(command, cwd=folder, stdout=log, stderr=subprocess.STDOUT,
                                  timeout=timeout, check=False).returncode
        except subprocess.TimeoutExpired:
            return "timeout"
        except FileNotFoundError:
            return "no-maven"
        if code == 0:
            return "ok"
        log.flush()
        with open(log.name, encoding="utf-8", errors="replace") as text:
            text.seek(start)
            busy = re.search(r"\b429\b|Too Many Requests", text.read())
        if not busy or pause is None:
            return "maven-failed"
        time.sleep(pause)
    return "maven-failed"


def read_modules(folder, out_name):
    """The tree of every module → a flat list. via is the direct dependency that brought the library."""
    modules = {}
    for file in sorted(folder.rglob(out_name)):
        tree = json.loads(file.read_text(encoding="utf-8"))
        deps, queue = [], [(child, None) for child in tree.get("children", [])]
        while queue:
            node, via = queue.pop()
            name = f"{node['groupId']}:{node['artifactId']}"
            deps.append([node["groupId"], node["artifactId"], node["type"], node["classifier"], node["version"],
                         node["scope"], node["optional"] == "true", via or ""])
            queue += [(child, via or name) for child in node.get("children", [])]
        path = file.parent.relative_to(folder).as_posix()
        modules[path] = {"id": f"{tree['groupId']}:{tree['artifactId']}", "deps": sorted(deps)}
    return modules


def pom_list(text):
    """The pom setting: one path or several, separated by commas or line breaks."""
    poms = []
    for item in filter(None, (part.strip() for part in re.split(r"[\n,]", text))):
        path = posixpath.normpath(item)
        if path.startswith(("/", "../")) or path == "..":
            raise SystemExit(say("bad-pom", pom=item))
        if path not in poms:
            poms.append(path)
    if not poms:
        raise SystemExit(say("no-pom"))
    return poms


def folder_of(pom):
    return posixpath.dirname(pom) or "."


def changed_poms(repo, base, head, poms):
    """→ (which pom.xml files changed, [lines added, lines removed])."""
    changed, lines = [], [0, 0]
    rows = git(repo, "diff", "--no-renames", "--numstat", "-z", base, head, "--", ":(glob)**/pom.xml",
               *(f":(literal){pom}" for pom in poms)).split("\0")
    for row in filter(None, rows):
        plus, minus, path = row.split("\t", 2)
        changed.append(path)
        if plus.isdigit():  # for a binary file (.gitattributes may call it that) Git prints "-" instead of a number
            lines = [lines[0] + int(plus), lines[1] + int(minus)]
    return changed, lines


def seen_poms(projects):
    """pom.xml of every module that belongs to the checked builds."""
    seen = {project["pom"] for project in projects}
    for project in projects:
        folders = {folder for side in project["sides"].values() for folder in side["modules"]} - {folder_of(project["pom"])}
        seen |= {posixpath.normpath(f"{folder}/pom.xml") for folder in folders}
    return seen


def broken(project):
    """[(side, status)] of the sides where the list could not be built."""
    return [(side, found["status"]) for side, found in project["sides"].items() if found["status"] in FAILED]


def outside(changed, projects):
    """Changed pom.xml files that belong to none of the checked builds."""
    seen = seen_poms(projects)
    # There is no telling what belongs to a failed build: say nothing about its folder, the build itself will be reported.
    fallen = [folder_of(project["pom"]) for project in projects if broken(project)]
    return [pom for pom in changed if pom not in seen
            and not any(folder == "." or pom.startswith(folder + "/") for folder in fallen)]


def build(args, work, out, pom, number, auto=False, seconds=None):
    """The lists of one project before and after the edit."""
    sides = {}
    until = time.monotonic() + seconds if auto else None
    for side in ("before", "after"):
        folder, modules = work / side, {}
        # The file name is random: the pull request cannot plant a ready-made list under it.
        out_name = f"deps-{secrets.token_hex(12)}.json"
        if not (folder / pom).is_file():
            status = "absent"
        else:
            timeout = min(args.timeout, max(1, until - time.monotonic())) if auto else args.timeout
            log_path = out / f"maven-{number}-{side}.log"
            with open(log_path, "w+", encoding="utf-8") as log:
                status = run_maven(args.mvn, folder, pom, out_name, log, timeout, *([()] if auto else []))
            if status == "ok":
                modules = read_modules(folder, out_name)
                status = "ok" if modules else "empty"
            if status != "ok":
                print(say("log-failed", side=side, status=status, log=log_path.name))
                tail = log_path.read_text(encoding="utf-8", errors="replace").splitlines()[-25:]
                print("\n".join("  " + line.replace("::", ": :") for line in tail))
        sides[side] = {"status": status, "modules": modules}
        print(say("log-side", pom=pom.replace("::", ": :"), side=side, status=status, count=len(modules)), flush=True)
    return {"pom": pom, "auto": auto, "sides": sides}


def reading():
    """Languages where nothing has to run. Loaded only on demand: for Maven alone this file is enough."""
    folder = str(Path(__file__).resolve().parent)
    if folder not in sys.path:
        sys.path.insert(0, folder)  # python3 -I does not add this folder by itself
    import comparison
    return comparison


def chosen(args):
    """The ecosystems setting → the languages named in it; empty means: decide by the files of the pull request."""
    named = set(filter(None, re.split(r"[\s,]+", args.ecosystems))) - {"auto"}
    if unknown := named - {"maven"} and named - {"maven", *reading().KINDS}:
        raise SystemExit(say("bad-ecosystem", names=", ".join(sorted(unknown))))
    if args.read_only and "maven" in named:
        raise SystemExit(say("maven-needs-two"))
    return named


def maven_wanted(named, repo, base, head, poms, touched, lists):
    """Whether to run Maven. Yes, as always, unless the pull request touched only the lists of other languages."""
    if named or touched:
        return not named or "maven" in named
    if lists["projects"] or lists["unread"]:
        return False
    return poms != ["pom.xml"] or any(git(repo, "ls-tree", side, "--", "pom.xml") for side in (base, head))


def collect(args):
    repo, out, poms, named = Path(args.repo).resolve(), Path(args.out).resolve(), pom_list(args.pom), chosen(args)
    out.mkdir(parents=True, exist_ok=True)
    head = git(repo, "rev-parse", "HEAD").strip()
    base = git(repo, "rev-parse", "--verify", f"{args.base}^{{commit}}").strip()
    changed, lines = changed_poms(repo, base, head, poms)
    lists = {"projects": [], "unread": []}
    if named != {"maven"}:
        lists = reading().collect(repo, base, head, named - {"maven"} or set(reading().KINDS))
    projects, not_run = [], []
    settings = git(repo, "diff", "--name-only", "-z", base, head, "--", ":(glob)**/.mvn/**").split("\0")
    touched = [*changed, *filter(None, settings)]
    if args.read_only:
        not_run = touched if not named else []  # the languages were named, so nobody asked about Maven
    elif maven_wanted(named, repo, base, head, poms, touched, lists):
        projects = maven_lists(args, repo, base, head, out, poms, changed)
    if not_run:
        print(say("log-not-run", count=len(not_run)))
    if not projects:
        changed, lines = [], [0, 0]
    result = {"format": FORMAT, "base": base, "head": head, "changed_poms": changed, "lines": lines,
              "projects": projects, "unchecked": outside(changed, projects), "not_run": not_run, "lists": lists}
    (out / "lists.json").write_text(json.dumps(result), encoding="utf-8")
    return 0


def maven_lists(args, repo, base, head, out, poms, changed):
    """The lists of all Maven builds: the named ones and those the edit touched outside them."""
    work, projects = Path(tempfile.mkdtemp(prefix="verdandi-")), []
    try:
        for side, revision in (("before", base), ("after", head)):
            git(repo, "worktree", "add", "--quiet", "--detach", str(work / side), revision)
        for pom in poms:
            if pom in seen_poms(projects):
                print(say("log-twice", pom=pom))
            else:
                projects.append(build(args, work, out, pom, len(projects) + 1))
        # The edit touched a pom.xml outside the named builds: check it separately. The ones closest to the root go first, because
        # the deeper ones may be part of them.
        until, auto = time.monotonic() + AUTO_SECONDS, 0
        for pom in sorted(outside(changed, projects), key=lambda path: (path.count("/"), path)):
            left = until - time.monotonic()
            if auto < MAX_AUTO and left > 0 and outside([pom], projects):
                projects.append(build(args, work, out, pom, len(projects) + 1, True, left))
                auto += 1
    finally:
        for side in ("before", "after"):
            subprocess.run(["git", "-C", str(repo), "worktree", "remove", "--force", str(work / side)],
                           capture_output=True, check=False)
        shutil.rmtree(work, ignore_errors=True)
    return projects


# ---------------------------------------------------------------- checking the untrusted JSON

WORD = re.compile(r"[A-Za-z0-9_.\-]{1,200}")
VERSION = re.compile(r"[A-Za-z0-9_.\-+]{1,120}")
PATH = re.compile(r"[A-Za-z0-9_./\-]{1,200}")
SHA = re.compile(r"[0-9a-f]{40}")
SCOPES = {"compile", "runtime", "provided", "system", "test", ""}
FAILED = {"maven-failed", "timeout", "no-maven", "empty"}
STATUSES = {"ok", "absent", *FAILED}  # absent: there is no such pom.xml on this side


class BadData(ValueError):
    """The file with the lists is not what collect writes."""


def need(value, pattern, what):
    if not isinstance(value, str) or not pattern.fullmatch(value):
        raise BadData(say("bad-value", what=what))
    return value


def shown_path(path):
    """A path with spaces or non-Latin letters is not an attack, but it never goes into the comment as it is."""
    return path if isinstance(path, str) and PATH.fullmatch(path) else say("odd-path")


def load_side(source):
    if source["status"] not in STATUSES:
        raise BadData(say("bad-value", what="status"))
    modules = {}
    for number, (folder, module) in enumerate(sorted(source["modules"].items())):
        name = folder if PATH.fullmatch(folder) else f"module-{number}"
        group, artifact = need(module["id"], re.compile(r"[^:]+:[^:]+"), "module").split(":")
        deps = []
        for dep in module["deps"]:
            g, a, kind, classifier, version, scope, optional, via = dep
            if scope not in SCOPES:
                raise BadData(say("bad-value", what="scope"))
            for part in via.split(":") if via != "" else ():
                need(part, WORD, "via")
            if classifier != "":
                need(classifier, WORD, "classifier")
            deps.append(((need(g, WORD, "groupId"), need(a, WORD, "artifactId"), need(kind, WORD, "type"), classifier),
                         need(version, VERSION, "version"), scope, bool(optional), via))
        modules[name] = {"id": (need(group, WORD, "module"), need(artifact, WORD, "module")), "deps": deps}
    return {"status": source["status"], "modules": modules}


def load(path):
    if os.path.getsize(path) > MAX_JSON:
        raise BadData(say("bad-size"))
    try:
        with open(path, encoding="utf-8") as file:
            raw = json.load(file)
        if raw["format"] != FORMAT:
            raise BadData(say("bad-format"))
        projects = [{"pom": shown_path(p["pom"]), "auto": bool(p["auto"]),
                     "sides": {side: load_side(p["sides"][side]) for side in ("before", "after")}}
                    for p in raw["projects"]]
        lists = raw.get("lists")
        if not projects and lists is None:
            raise BadData(say("bad-empty"))
        return {"base": need(raw["base"], SHA, "base"), "head": need(raw["head"], SHA, "head"),
                "changed": len(raw["changed_poms"]), "lines": [min(max(0, int(raw["lines"][i])), MAX_NUMBER) for i in (0, 1)],
                "projects": projects, "unchecked": [shown_path(p) for p in raw["unchecked"]],
                "not_run": [shown_path(p) for p in raw.get("not_run", [])],
                "lists": reading().load(lists) if lists and (lists["projects"] or lists["unread"]) else None}
    except BadData:
        raise
    except (KeyError, TypeError, ValueError, AttributeError, IndexError, OverflowError, RecursionError) as error:
        raise BadData(say("bad-shape", error=type(error).__name__)) from error


# ---------------------------------------------------------------- comparing versions

QUALIFIERS = {"alpha": -5, "a": -5, "beta": -4, "b": -4, "milestone": -3, "m": -3, "rc": -2, "cr": -2,
              "snapshot": -1, "": 0, "final": 0, "ga": 0, "release": 0, "sp": 1}


def version_key(version):
    """The order of versions as in Maven, as far as the bot needs it: numbers as numbers, words by the known list."""
    key = []
    for part in re.findall(r"\d+|[a-z]+", version.lower()):
        if part.isdigit():
            key.append((2, int(part), ""))
            continue
        drop_zeros(key)  # 2.0-rc1 and 2-rc1 are the same version
        key.append((1, QUALIFIERS[part], "") if part in QUALIFIERS else (1, 2, part))
    return drop_zeros(key)


def drop_zeros(key):
    while key and key[-1][:2] in ((2, 0), (1, 0)):
        key.pop()
    return key


def in_order(found):
    """From the oldest to the newest. 1 and 1.0 are equal: their spelling decides, or they would trade places from run to run."""
    return sorted(found, key=lambda version: (version_key(version), version))


def compare_versions(left, right):
    a, b = version_key(left), version_key(right)
    empty = (1, 0, "")  # 1.0 is newer than 1.0-rc1 but older than 1.0.1 and 1.0-sp1
    for i in range(max(len(a), len(b))):
        x, y = a[i] if i < len(a) else empty, b[i] if i < len(b) else empty
        if x != y:
            return -1 if x < y else 1
    return 0


def step(before, after):
    if compare_versions(before, after) > 0:
        return "down"
    first = [int(m.group()) if (m := re.match(r"\d+", v)) else -1 for v in (before, after)]
    # Date versions (20261213) get a new first number every year, and that is not a jump.
    return "major" if first[0] != first[1] and max(first) < 1900 else "up"


# ---------------------------------------------------------------- families

# A family is a set of libraries released together, under one number, and listed in one BOM. A row of the table: the name, how
# many leading numbers of the version must match, the "group:name" of a member. Neighbours in the group with numbers of their own
# (netty-tcnative, micrometer-tracing) do not belong to the family. The table is checked against real BOMs: tests/bom.json.
FAMILIES = [(title, depth, re.compile(member)) for title, depth, member in (
    ("Jackson 2", 2, r"com\.fasterxml\.jackson(\.\w+)*:.+"),
    ("Jackson 3", 2, r"tools\.jackson(\.\w+)*:.+"),
    ("Spring Framework", 2, r"org\.springframework:spring-.+"),
    ("Spring Boot", 2, r"org\.springframework\.boot:.+"),
    ("Spring Security", 2, r"org\.springframework\.security:spring-security-(?!oauth2-authorization-server|rsa|jwt).+"),
    ("JUnit", 2, r"org\.junit\.(jupiter|platform|vintage):.+"),
    ("Netty", 3, r"io\.netty:(?!netty-tcnative).+"),  # the second number of Netty, Tomcat and Jetty stands still for years
    ("Tomcat", 3, r"org\.apache\.tomcat(\.embed)?:tomcat-.+"),
    ("Jetty", 3, r"org\.eclipse\.jetty(\.(websocket|http2|http3|fcgi|compression|ee\d*)(\.\w+)*)?:(?!jetty-reactive).+"),
    ("Log4j", 2, r"org\.apache\.logging\.log4j:(?!log4j-(flume-ng|api-kotlin|api-scala)).+"),
    ("SLF4J", 2, r"org\.slf4j:.+"),
    ("Logback", 2, r"ch\.qos\.logback:.+"),
    ("Hibernate ORM", 2, r"org\.hibernate\.orm:.+"),
    ("Micrometer", 2, r"io\.micrometer:micrometer-(?!tracing).+"),
    ("gRPC", 2, r"io\.grpc:(?!grpc-kotlin).+"),
    ("Protobuf", 2, r"com\.google\.protobuf:protobuf-.+"),
    ("Kotlin", 2, r"org\.jetbrains\.kotlin:(?!kotlin-stdlib-(common|jdk7|jdk8)$).+"),  # these three are empty shells
    ("Groovy", 2, r"org\.apache\.groovy:.+"),
    ("AWS SDK", 2, r"software\.amazon\.awssdk:.+"),
    ("Testcontainers", 2, r"org\.testcontainers:.+"),
)]


def family(group, artifact):
    """→ (name of the family, how many numbers of the version to compare) or None."""
    return next(((title, depth) for title, depth, rule in FAMILIES if rule.fullmatch(f"{group}:{artifact}")), None)


def release_line(title, depth, version):
    """The release line: 2.21.4 and 2.21 are on the same one, 2.21 and 2.18 are not."""
    found = re.match(r"\d+(\.\d+)*", version)
    numbers = ([int(n) for n in found.group().split(".")] if found else [])[:depth]
    numbers += [0] * (depth - len(numbers))
    if title == "JUnit" and numbers[0] == 1:
        numbers[0] = 5  # before JUnit 6 the same line was called Jupiter 5.12 and Platform 1.12
    return tuple(numbers)


def mixed_families(modules):
    """family → ({line: (versions, libraries)}, modules), if different lines met in one module.

    Checked module by module: each has its own classpath, so different lines in different modules do not clash.
    """
    mixed = {}
    for place, module in sorted(modules.items()):
        members = defaultdict(set)
        for (group, artifact, _, _), version, *_ in module["deps"]:
            if known := family(group, artifact):
                members[known].add((artifact, version, release_line(*known, version)))
        for (title, _), found in members.items():
            lines = {line for artifact, _, line in found if artifact != "jackson-annotations"}
            # Jackson 2 and 3 share the annotations, and 3 pulls them forward: newer than the rest is normal, older is not.
            kept = {m for m in found if m[0] != "jackson-annotations" or not lines or m[2] <= max(lines)}
            if len({line for _, _, line in kept}) < 2:
                continue
            by_line, places = mixed.setdefault(title, ({}, []))
            places.append(place)
            for artifact, version, line in kept:
                known_versions, artifacts = by_line.setdefault(line, (set(), set()))
                known_versions.add(version)
                artifacts.add(artifact)
    return mixed


# ---------------------------------------------------------------- comparing the lists

PRODUCT, BUILD, TESTS = "product", "build", "tests"


def area(uses):
    """Where the library ends up, looking at all modules at once."""
    if any(scope in ("compile", "runtime", "") and not optional for _, scope, optional, _ in uses.values()):
        return PRODUCT
    return BUILD if any(scope != "test" for _, scope, _, _ in uses.values()) else TESTS


def by_library(modules, own):
    """library → {module: (version, scope, optional, via)}; the project's own modules do not count."""
    found = defaultdict(dict)
    for name, module in modules.items():
        for key, version, scope, optional, via in module["deps"]:
            if key[:2] not in own:
                found[key][name] = (version, scope, optional, "" if tuple(via.split(":")) in own else via)
    return found


def versions(uses):
    return in_order({use[0] for use in uses.values()})


def compare(project):
    before_modules, after_modules = (project["sides"][side]["modules"] for side in ("before", "after"))
    own = {m["id"] for m in (*before_modules.values(), *after_modules.values())}
    before, after = by_library(before_modules, own), by_library(after_modules, own)
    result = {"before": len(before), "after": len(after), "changed": [], "added": [], "removed": [],
              "to_product": [], "split_new": [], "split_old": [], "mixed_new": [], "mixed_old": [],
              "modules_added": sorted(after_modules.keys() - before_modules.keys()),
              "modules_removed": sorted(before_modules.keys() - after_modules.keys())}
    for key in sorted(before.keys() | after.keys()):
        old, new = before.get(key), after.get(key)
        if old is None:
            result["added"].append((key, versions(new), area(new), any_via(new)))
        elif new is None:
            result["removed"].append((key, versions(old), area(old), any_via(old)))
        else:
            if area(old) == TESTS and area(new) == PRODUCT:
                result["to_product"].append((key, versions(new), any_via(new)))
            common = old.keys() & new.keys()
            moved = not common and versions(old) != versions(new)
            if moved or any(old[m][0] != new[m][0] for m in common):
                result["changed"].append((key, versions(old), versions(new), area(new), any_via(new),
                                          worst_step(old, new)))
        if new and len(versions(new)) > 1:
            where = defaultdict(list)
            for module, use in new.items():
                where[use[0]].append(module)
            was_split = old is not None and len(versions(old)) >= len(versions(new))
            result["split_old" if was_split else "split_new"].append((key, dict(sorted(where.items()))))
    mixed_before = mixed_families(before_modules)
    for title, (lines, where) in sorted(mixed_families(after_modules).items()):
        same = title in mixed_before and mixed_before[title][0] == lines
        where = where if len(after_modules) > 1 else []  # a single module needs no name
        result["mixed_old" if same else "mixed_new"].append((title, lines, where, title in mixed_before))
    return result


def any_via(uses):
    vias = sorted({use[3] for use in uses.values()})
    return "" if "" in vias else vias[0]  # declared directly somewhere, so "via" is not needed


def worst_step(old, new):
    """Module by module; if none are in common, by the highest versions. A downgrade matters most."""
    pairs = [(old[m][0], new[m][0]) for m in old.keys() & new.keys() if old[m][0] != new[m][0]]
    pairs = pairs or [(versions(old)[-1], versions(new)[-1])]
    kinds = {step(*pair) for pair in pairs}
    return next(kind for kind in ("down", "major", "up") if kind in kinds)


# ---------------------------------------------------------------- text

def name(key):
    group, artifact, kind, classifier = key
    extra = "".join(f":{part}" for part in (kind if kind != "jar" else "", classifier) if part)
    return f"`{group}:{artifact}{extra}`"


# In plain text GitHub makes links out of www.…, GH-26 and commit SHAs, and italics out of _this_. A version can look like that.
TRICKY = re.compile(r"www\.|(?<![0-9a-z])(GH-[0-9]|[0-9a-f]{7,}(?![0-9a-z])|_)|_(?![0-9a-z])", re.I)


def shown(version):
    """An ordinary version is written as it is; one that looks like a link goes into code quotes, where GitHub makes no links."""
    return f"`{version}`" if TRICKY.search(version) else version


def joined(versions):
    return ", ".join(map(shown, versions))


def marked(names, limit):
    """`app`, `db` and 3 more"""
    return ", ".join(f"`{n}`" for n in names[:limit]) + (say("more", count=len(names) - limit) if len(names) > limit else "")


def places(where):
    """1.4.0 in `app`; 1.6.0 in `db`"""
    return "; ".join(say("at", version=shown(version), modules=marked(modules, 4)) for version, modules in where.items())


def mixture(lines, where):
    """2.21.4 — `databind`; 2.18.6 — `core`, `jsr310` (in `app`)"""
    parts = [f"{joined(in_order(found)[::-1])} — {marked(sorted(artifacts), 5)}"
             for _, (found, artifacts) in sorted(lines.items(), reverse=True)]
    return "; ".join(parts) + (say("in-modules", modules=marked(where, 4)) if where else "")


def some(texts, limit=REST):
    return " · ".join(texts[:limit] + ([say("more-below", count=len(texts) - limit)] if len(texts) > limit else []))


def limited(rows, limit=SHOW):
    return rows if len(rows) <= limit + 1 else [*rows[:limit], "- " + say("more-below", count=len(rows) - limit)]


def families(changed):
    """One line per family: 15 Spring modules with the same jump read as one event."""
    groups = defaultdict(list)
    for key, old, new, where, _, kind in changed:
        groups[(where, key[0], joined(old), joined(new), kind)].append(key)
    rows = []
    for (where, group, old, new, kind), keys in groups.items():
        title = name(keys[0]) if len(keys) == 1 else f"`{group}` ({count('libraries', len(keys))})"
        rows.append((where, kind, len(keys), f"{title} {old} → {new}"))
    order = {PRODUCT: 0, BUILD: 1, TESTS: 2}
    return sorted(rows, key=lambda row: (order[row[0]], -row[2], row[3]))


def fallen(down):
    """Downgrades: the same step in libraries of one group is one line. "via" is added only if it is the same for all of them."""
    groups = defaultdict(list)
    for row in down:
        groups[(row[3], row[0][0], joined(row[1]), joined(row[2]))].append(row)
    return [families(rows)[0][3] + note(where) + through(rows[0][4] if len({row[4] for row in rows}) == 1 else "")
            for (where, *_), rows in groups.items()]


def namesakes(diff):
    """Names that libraries of different groups share in this list: these are never shortened."""
    groups = defaultdict(set)
    for row in (*diff["changed"], *diff["added"], *diff["removed"]):
        groups[row[0][1]].add(row[0][0])
    return {artifact for artifact, found in groups.items() if len(found) > 1}


def arrivals(rows, word, twins=frozenset()):
    """Added and removed, grouped by who brought them: one line, `poi` and 8 with it, instead of nine lines."""
    groups = defaultdict(list)
    for key, found, where, via in rows:
        groups[via or ":".join(key[:2])].append((key, found, where, via))
    out = []
    for root, items in sorted(groups.items(), key=lambda pair: (-len(pair[1]), pair[0])):
        own = [f"{name(k)} {joined(v)}{note(w)}" for k, v, w, via in items if not via]
        rest = [f"{name(k) if k[1] in twins else f'`{k[1]}`'} {joined(v)}{note(w)}" for k, v, w, via in items if via]
        line = say(word) + (f": {', '.join(own)}" if own else say("by", root=root))
        if rest:
            line += (say("with-it", count=len(rest)) if own else "") + ", ".join(rest[:6])
            line += say("more", count=len(rest) - 6) if len(rest) > 6 else ""
        out.append(line)
    return limited(out)


def through(via):
    return say("through", via=via) if via else ""


def note(where):
    return "" if where == PRODUCT else f" ({say(where)})"


def compared(data, commit):
    """What was compared with what. A pull request is checked as a merge, a commit its author does not have: name theirs too."""
    base, head = data["base"][:8], data["head"]
    if SHA.fullmatch(commit) and commit != head:
        return say("merge", base=base, commit=commit[:8])
    return say("two-commits", base=base, head=head[:8])


def headline(project, diff, down, size):
    """The first lines of a project: how much of what has changed."""
    before, after = (project["sides"][side]["status"] for side in ("before", "after"))
    if before == after == "absent":
        return [say("no-such-pom")]
    second = [say("edit", size=size)] if size else []
    if before == "absent":
        first = say("new-project", count=diff["after"])
    elif after == "absent":
        first = say("gone-project", count=diff["before"])
    elif not different(diff):
        return [say("same", before=diff["before"], after=diff["after"], size=f" ({size})" if size else "")]
    else:
        first = say("changed", changed=len(diff["changed"]), before=diff["before"], added=len(diff["added"]),
                    removed=len(diff["removed"]), down=len(down))
        parts = [(where, sum(c[3] == where for c in diff["changed"])) for where in (PRODUCT, BUILD, TESTS)]
        if split := ", ".join(f"{say(where)} — {n}" for where, n in parts if n):
            second.append(say("changed-where", parts=split))
    return [first, *(["", " ".join(second)] if second else [])]


def different(diff):
    return any(diff[what] for what in ("changed", "added", "removed", "to_product", "split_new", "mixed_new"))


def section(project, size=""):
    """One project → (is there anything to say, lines of text, rows of the full list)."""
    if failed := broken(project):
        return True, [say(f"failed-{side}", why=say(status)) for side, status in failed], []
    absent = [side for side, found in project["sides"].items() if found["status"] == "absent"]
    diff = compare(project)
    changed = diff["changed"]
    down = [c for c in changed if c[5] == "down"]
    major = [c for c in changed if c[5] == "major"]
    out = headline(project, diff, down, size)
    rows = [say("down", what=text) for text in fallen(down)]
    rows += [say("split", what=f"{name(k)} — {places(where)}") for k, where in diff["split_new"]]
    rows += [say("still-mixed" if was else "mixed", title=title, what=mixture(lines, where))
             for title, lines, where, was in diff["mixed_new"]]
    rows += [say("to-product", what=f"{name(k)} {joined(v)}{through(via)}") for k, v, via in diff["to_product"]]
    for place in (PRODUCT, BUILD, TESTS):
        if jumps := [text for w, _, _, text in families(major) if w == place]:
            rows.append(say("jump", area=say(place), what=some(jumps)))
    if not absent:  # in a new project everything is "added": no point in listing it one by one
        twins = namesakes(diff)
        rows += arrivals(diff["added"], "added", twins) + arrivals(diff["removed"], "removed", twins)
    if rows:
        out += ["", say("look"), *rows]
    if rest := [text for w, _, _, text in families([c for c in changed if c[5] == "up"]) if w == PRODUCT]:
        out += ["", say("rest", what=some(rest))]
    marks = [f"+`{m}`" for m in diff["modules_added"]] + [f"−`{m}`" for m in diff["modules_removed"]]
    if marks and not absent:
        out += ["", say("modules", what=row(marks))]
    if old := diff["mixed_old"]:
        out += spoiler(say("mixed-old", titles=", ".join(title for title, *_ in old)),
                       [f"- **{title}**: {mixture(lines, where)}" for title, lines, where, _ in old])
    if old := diff["split_old"]:
        out += spoiler(say("split-old", count=len(old)), [f"- {name(k)} — {places(where)}" for k, where in old[:30]])
    table = [f"| {name(k)} | {joined(o)} | {joined(n)} | {say(w)} |" for k, o, n, w, _, _ in changed]
    table += [f"| {name(k)} | — | {joined(v)} | {say(w)} |" for k, v, w, _ in diff["added"]]
    table += [f"| {name(k)} | {joined(v)} | — | {say(w)} |" for k, v, w, _ in diff["removed"]]
    return different(diff) or bool(absent), out, table


def spoiler(title, rows):
    return ["", f"<details><summary>{title}</summary>\n", *rows, "</details>"]


def full_list(table, room, columns):
    """The full list under a spoiler, as many rows as fit."""
    if not table:
        return ""
    rows = [columns, "|---|---|---|---|"]
    room -= SPOILER
    for number, row in enumerate(table):
        room -= len(row) + 1
        if room < 0:
            rows.append("\n" + say("lost-rows", count=len(table) - number))
            break
        rows.append(row)
    return "\n".join(spoiler(say("full-list"), rows)) + "\n"


def not_checked(data):
    """What the bot has not seen it says itself: silence would read as "nothing changed". → (line, is it worth a comment)."""
    texts = [say("outside-broken", pom=p["pom"], why=say(broken(p)[0][1])) for p in data["projects"] if p["auto"] and broken(p)]
    texts += [say("outside", pom=pom) for pom in data["unchecked"]]
    quiet = [say("not-run", what=marked(data["not_run"], 4))] if data["not_run"] else []
    more, urgent = reading().missed(data["lists"]) if data["lists"] else ([], False)
    loud = bool(texts) or urgent
    every = [*texts, *more, *quiet]  # quiet comes along with the rest: it never starts a comment on its own
    return say("not-checked", what=row(every, "; ")) if every else "", loud


def row(texts, between=", "):
    return between.join(texts[:MANY]) + (say("more", count=len(texts) - MANY) if len(texts) > MANY else "")


class View(NamedTuple):
    """One project in any language: the frame of the comment needs to know nothing else."""
    title: str
    text: object  # (the edit in words) → is there anything to say, lines of text, rows of the full list
    total: object  # () → how many libraries there are after the edit
    columns: str  # header of the full list


def views(data):
    maven = [View(f"`{p['pom']}`" + (say("extra-project") if p["auto"] else ""), functools.partial(section, p),
                  lambda p=p: compare(p)["after"], say("columns"))
             for p in data["projects"] if not (p["auto"] and broken(p))]
    return maven + (reading().views(data["lists"]) if data["lists"] else [])


def edit_size(data):
    """The edit in words: how many files, how many lines in them."""
    sizes = []
    if data["changed"]:
        sizes = [say("size", files=count("pom-files", data["changed"]), plus=data["lines"][0], minus=data["lines"][1])]
    elif data["projects"]:
        sizes = [say("no-size")]
    return "; ".join(filter(None, [*sizes, reading().size(data["lists"]) if data["lists"] else ""]))


def render(data, run_url="", commit=""):
    """→ (is there anything to say, text of the comment). commit is the author's latest commit in the pull request."""
    link = f" · [{say('run')}]({run_url})" if run_url else ""
    foot = f"\n<sub>{say('foot', what=compared(data, commit))}{link}</sub>\n"
    size, found, (missed, news) = edit_size(data), views(data), not_checked(data)
    parts, quiet = [], []  # a part is (text, rows of the full list, header)
    if len(found) == 1:
        loud, lines, table = found[0].text(size)
        news = news or loud
        parts.append(("\n".join([MARKER, say("title"), *lines]) + "\n", table, found[0].columns))
    else:
        for view in found:
            loud, lines, table = view.text()
            news = news or loud
            if loud or len(lines) > 1:
                parts.append((f"\n#### {view.title}\n" + "\n".join(lines) + "\n", table, view.columns))
            else:
                quiet.append(f"{view.title} — {view.total()}")
        about = say("projects", shown=len(found), quiet=len(quiet), size=size) if found else "" if missed else say("nothing")
        parts.insert(0, ("\n".join(filter(None, [MARKER, say("title"), about])) + "\n", [], ""))
    calm = say("quiet-projects", what=row(quiet)) if quiet else ""
    end = "".join(f"\n{text}\n" for text in (calm, missed) if text)
    room, body = MAX_BODY - len(end) - len(foot), ""
    for number, (text, *_) in enumerate(parts):  # text comes first, the full lists get the room that is left
        if number and len(text) + SPOILER > room:
            end = f"\n{say('lost-projects', count=len(parts) - number)}\n" + end
            parts = parts[:number]
            break
        room -= len(text) + SPOILER
    for text, table, columns in parts:
        below = full_list(table, room + SPOILER, columns)
        room -= max(0, len(below) - SPOILER)
        body += text + below
    return news, plain(body + end) + foot


# What GitHub turns into a link or a mention. The list is on its page "Autolinked references and URLs".
LINKS = re.compile(r"@|www\.|://|\]\(|#[0-9]|(?<![0-9a-z])(GH-[0-9]|(?=[0-9]*[a-f])[0-9a-f]{7,40}(?![0-9a-z]))", re.I)


def plain(body):
    """The second lock, after the field checks: no links, no @mentions. GitHub does not look for them inside backquotes, but in a
    line with <summary> backquotes do not work."""
    open_text = "\n".join(line if "<summary>" in line else re.sub(r"`[^`]*`", "", line) for line in body.split("\n"))
    if found := LINKS.search(open_text):
        raise BadData(say("bad-value", what=f"«{found[0]}»"))
    return body


# ---------------------------------------------------------------- second half: the comment


class GitHub:
    def __init__(self, token, repository, api="https://api.github.com"):
        self.token, self.repository, self.api = token, repository, api.rstrip("/")

    def call(self, method, path, body=None):
        request = urllib.request.Request(
            f"{self.api}/repos/{self.repository}{path}", method=method,
            data=json.dumps(body).encode() if body is not None else None,
            headers={"Authorization": f"Bearer {self.token}", "Accept": "application/vnd.github+json",
                     "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "verdandi"})
        with urllib.request.urlopen(request, timeout=30) as answer:
            return json.load(answer)

    def own_comment(self, number, login):
        """The bot's own earlier comment. Anyone can write the mark, so the author is checked too."""
        for page in range(1, 31):
            batch = self.call("GET", f"/issues/{number}/comments?per_page=100&page={page}")
            for item in batch:
                if (item.get("user") or {}).get("login") == login and (item.get("body") or "").startswith(MARKER):
                    return item
            if len(batch) < 100:
                return None
        return None


def publish(api, number, body, news, when, login):
    """One comment per pull request: update it if it exists, create it if not, stay silent if there is nothing to say."""
    mine = api.own_comment(number, login)
    if mine:
        if mine["body"].strip() == body.strip():
            return "log-same"
        api.call("PATCH", f"/issues/comments/{int(mine['id'])}", {"body": body})
        return "log-updated"
    if not news and when != "always":
        return "log-silent"
    api.call("POST", f"/issues/{number}/comments", {"body": body})
    return "log-created"


def comment(args, env=os.environ, api_class=GitHub):
    run_url = ""
    if env.get("GITHUB_RUN_ID"):
        run_url = f"{env['GITHUB_SERVER_URL']}/{env['GITHUB_REPOSITORY']}/actions/runs/{env['GITHUB_RUN_ID']}"
    # The pull request number and the author's commit come from the event, not from the file: otherwise one pull request could
    # write into another.
    pull = None
    if env.get("GITHUB_EVENT_PATH"):
        with open(env["GITHUB_EVENT_PATH"], encoding="utf-8") as file:
            pull = json.load(file).get("pull_request")
    try:
        news, body = render(load(args.data), run_url, str(pull["head"].get("sha") or "") if pull else "")
    except (BadData, OSError) as error:
        print(say("bad-file", why=error))
        return 1
    if env.get("GITHUB_STEP_SUMMARY"):
        with open(env["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as summary:
            summary.write(body)
    else:
        print(body)
    if not env.get("GITHUB_EVENT_PATH"):
        return 0
    if not pull:
        print(say("log-not-pull"))
        return 0
    if ((pull["head"].get("repo") or {}).get("full_name")) != env["GITHUB_REPOSITORY"]:
        print(say("log-fork"))
        return 0
    if not env.get("GITHUB_TOKEN"):
        print(say("log-no-token"))
        return 0
    api = api_class(env["GITHUB_TOKEN"], env["GITHUB_REPOSITORY"], env.get("GITHUB_API_URL", "https://api.github.com"))
    try:
        print(say(publish(api, int(pull["number"]), body, news, args.when, args.login)))
    except urllib.error.HTTPError as error:
        # The bot never turns somebody's pull request red: the result is already in the summary.
        print(say("log-refused", code=error.code) + (say("log-rights") if error.code in (403, 404) else ""))
    except (OSError, http.client.HTTPException, ValueError) as error:  # no connection, a broken one, an error page for JSON
        print(say("log-offline", error=type(getattr(error, "reason", error)).__name__))
    return 0


# ---------------------------------------------------------------- words

LANGUAGES = ("en", "ru")
# Everything the bot says to people: key → English, Russian. A tuple holds plural forms: for 1 and 2; in Russian for 1, 2 and 5.
WORDS = {
    # the comment
    "title": ("### What actually changed", "### Что приехало"),
    "size": ("{files}, +{plus} −{minus}", "{files}, +{plus} −{minus}"),
    "pom-files": (("{} `pom.xml` file", "{} `pom.xml` files"),
                  ("{} файл `pom.xml`", "{} файла `pom.xml`", "{} файлов `pom.xml`")),
    "no-size": ("no `pom.xml` touched", "`pom.xml` не менялся"),
    "edit": ("Edit: {size}.", "Правка: {size}."),
    "changed": ("**New version: {changed} of {before} · added {added} · removed {removed} · downgraded {down}**",
                "**Сменили версию: {changed} из {before} · добавлено {added} · убрано {removed} · понижено {down}**"),
    "changed-where": ("Of the new versions: {parts}.", "Из сменивших версию: {parts}."),
    "same": ("Same libraries: {before} before the edit and {after} after, versions match{size}.",
             "Библиотеки те же: {before} до правки и {after} после, версии совпали{size}."),
    "new-project": ("**New project, libraries: {count}**", "**Новый проект: библиотек {count}**"),
    "gone-project": ("**Project removed, libraries it had: {count}**", "**Проект убран: библиотек было {count}**"),
    "no-such-pom": ("⚠️ No such file before the edit or after it: check the `pom` setting.",
                    "⚠️ Такого файла нет ни до правки, ни после: проверьте настройку `pom`."),
    "failed-before": ("⚠️ Could not list the libraries **before** the edit: {why}. There is no comparison, and that does not "
                      "mean nothing changed. The log is in the run.",
                      "⚠️ Не смог построить список библиотек **до** правки: {why}. Сравнения нет — это не значит, что "
                      "изменений нет. Журнал — в прогоне."),
    "failed-after": ("⚠️ Could not list the libraries **after** the edit: {why}. There is no comparison, and that does not "
                     "mean nothing changed. The log is in the run.",
                     "⚠️ Не смог построить список библиотек **после** правки: {why}. Сравнения нет — это не значит, что "
                     "изменений нет. Журнал — в прогоне."),
    "maven-failed": ("Maven failed", "Maven завершился с ошибкой"),
    "timeout": ("Maven ran out of time", "Maven не уложился в отведённое время"),
    "no-maven": ("there is no Maven on the runner", "на раннере нет Maven"),
    "empty": ("Maven returned no lists", "Maven не отдал ни одного списка"),
    "product": ("in the product", "в продукт"),
    "build": ("build only", "только сборка"),
    "tests": ("tests only", "только тесты"),
    "look": ("**Worth a look**", "**Посмотреть глазами**"),
    "down": ("- ⬇️ Version went **down**: {what}", "- ⬇️ Версия **понизилась**: {what}"),
    "split": ("- 🔀 Modules use **different versions**: {what}", "- 🔀 В модулях **разные версии**: {what}"),
    "at": ("{version} in {modules}", "{version} в {modules}"),
    "mixed": ("- 🧩 **{title}** family is out of step: {what}", "- 🧩 Семья **{title}** вразнобой: {what}"),
    "still-mixed": ("- 🧩 **{title}** family is still out of step: {what}", "- 🧩 Семья **{title}** всё ещё вразнобой: {what}"),
    "in-modules": (" (in {modules})", " (в {modules})"),
    "to-product": ("- ⬆️ From tests into the product: {what}", "- ⬆️ Из тестов — в продукт: {what}"),
    "jump": ("- ⚠️ First version number changed ({area}): {what}", "- ⚠️ Сменилось первое число версии ({area}): {what}"),
    "added": ("- ➕ Added", "- ➕ Добавлено"),
    "removed": ("- ➖ Removed", "- ➖ Убрано"),
    "with-it": (", and {count} with it: ", ", и с ней {count}: "),
    "by": (" via `{root}`: ", " через `{root}`: "),
    "through": (" — via `{via}`", " — через `{via}`"),
    "rest": ("**The rest of the product:** {what}", "**Остальное в продукт:** {what}"),
    "libraries": (("{} library", "{} libraries"), ("{} библиотека", "{} библиотеки", "{} библиотек")),
    "more": (" and {count} more", " и ещё {count}"),
    "more-below": ("…and {count} more in the full list", "…и ещё {count} — в полном списке"),
    "modules": ("Modules: {what}", "Модули: {what}"),
    "mixed-old": ("Families out of step before this edit too: {titles}", "Семья вразнобой — было и до этой правки: {titles}"),
    "split-old": ("Different versions in modules, before this edit too: {count}",
                  "Разные версии в модулях — было и до этой правки: {count}"),
    "full-list": ("Full list", "Полный список"),
    "nothing": ("This pull request has no files the bot reads.", "В этом PR нет файлов, которые бот читает."),
    "columns": ("| library | before | after | where |", "| библиотека | было | стало | куда |"),
    "lost-rows": ("Rows that did not fit: {count}.", "Не поместилось строк: {count}."),
    "lost-projects": ("Parts that did not fit: {count}.", "Не поместилось частей: {count}."),
    "not-checked": ("⚠️ **Not checked:** {what}.", "⚠️ **Не проверено:** {what}."),
    "outside": ("`{pom}` — this `pom.xml` is not part of the checked builds, its libraries are not listed",
                "`{pom}` — этот `pom.xml` не входит в проверенные сборки, его библиотек в списке нет"),
    "not-run": ("{what} — to list these libraries the build has to run, and `mode: single` runs nothing: use two jobs",
                "{what} — чтобы узнать эти библиотеки, надо запустить сборку, а `mode: single` ничего не запускает: "
                "нужны две задачи"),
    "outside-broken": ("`{pom}` — not part of the main build, and does not build on its own: {why}",
                       "`{pom}` — не входит в основную сборку, а отдельно не построился: {why}"),
    "projects": ("Checked: {shown}, unchanged: {quiet}. Edit: {size}.",
                 "Проверено: {shown}, без изменений — {quiet}. Правка: {size}."),
    "extra-project": (" — a separate project", " — отдельный проект"),
    "quiet-projects": ("Unchanged (the number is how many are listed): {what}.",
                       "Без изменений (число — сколько всего в списке): {what}."),
    "foot": ("Verdandi compared {what}", "Бот Verdandi сравнил {what}"),
    "two-commits": ("`{base}` and `{head}`", "`{base}` и `{head}`"),
    "merge": ("`{base}` and its merge with commit `{commit}`", "`{base}` и его слияние с коммитом `{commit}`"),
    "run": ("run", "прогон"),
    "odd-path": ("(path with special characters)", "(путь с особыми знаками)"),
    # the log of the run
    "log-side": ("{pom}, {side}: {status}, modules: {count}", "{pom}, {side}: {status}, модулей {count}"),
    "log-failed": ("::warning::No “{side}” list ({status}), the log is {log}",
                   "::warning::Список «{side}» не построен ({status}), журнал — {log}"),
    "log-twice": ("{pom}: already checked as part of another build", "{pom}: уже проверен вместе с другой сборкой"),
    "log-not-run": ("::notice::Files not checked: {count}. They need a run of the build, and this mode runs nothing.",
                    "::notice::Не проверено файлов: {count}. Ради них надо запускать сборку, а этот режим ничего не запускает."),
    "log-created": ("Comment created", "Комментарий создан"),
    "log-updated": ("Comment updated", "Комментарий обновлён"),
    "log-same": ("Comment is up to date", "Комментарий не изменился"),
    "log-silent": ("Nothing to say, no comment", "Комментарий не нужен"),
    "log-not-pull": ("Not a pull request: the result is only in the run summary.", "Это не PR — итог только в сводке прогона."),
    "log-fork": ("::notice::Pull request from a fork: no right to comment, the result is in the run summary.",
                 "::notice::PR из форка: права писать комментарий нет, итог — в сводке прогона."),
    "log-no-token": ("::notice::No token given, the result is in the run summary.",
                     "::notice::Токен не передан, итог — в сводке прогона."),
    "log-refused": ("::warning::GitHub answered {code}, no comment, the result is in the run summary.",
                    "::warning::GitHub ответил {code}, комментария нет, итог — в сводке прогона."),
    "log-rights": (" Check the pull-requests: write permission.", " Проверьте право pull-requests: write."),
    "log-offline": ("::warning::GitHub did not answer properly ({error}), the result is in the run summary.",
                    "::warning::GitHub не ответил как надо ({error}), итог — в сводке прогона."),
    # refusals
    "bad-file": ("::error::Lists rejected: {why}", "::error::Списки не приняты: {why}"),
    "bad-value": ("unexpected value: {what}", "недопустимое значение: {what}"),
    "bad-size": ("the file is too big", "файл списков слишком большой"),
    "bad-format": ("another format version; both jobs must call the same commit of the bot",
                   "другая версия формата: обе задачи должны звать один и тот же коммит бота"),
    "bad-empty": ("there are no projects in the file", "в файле нет ни одного проекта"),
    "bad-shape": ("the file cannot be read ({error})", "файл списков не читается ({error})"),
    "bad-pom": ("pom: the path leads outside the repository: {pom}", "pom: путь ведёт за пределы репозитория: {pom}"),
    "no-pom": ("pom: no file named", "pom: не назван ни один файл"),
    "bad-ecosystem": ("ecosystems: unknown name: {names}", "ecosystems: незнакомое имя: {names}"),
    "bad-mode": ("::error::mode: there is no “{mode}”; it is one of: {known}",
                 "::error::mode: такого нет — «{mode}»; бывает: {known}"),
    "maven-needs-two": ("ecosystems: Maven runs the code of the pull request and needs two jobs: collect and comment",
                        "ecosystems: Maven исполняет код PR, ему нужны две задачи: collect и comment"),
}
language = "en"


def speak(chosen):
    """The language of every message, one for the whole run."""
    global language
    language = chosen


def say(key, words=WORDS, **values):
    """words is the table of another file; the language is common to all."""
    return words[key][LANGUAGES.index(language)].format(**values)


def count(key, number, words=WORDS):
    """1 library, 2 libraries; Russian has three forms, for 1, 2 and 5."""
    forms = words[key][LANGUAGES.index(language)]
    if language == "ru":
        tail, tens = number % 10, number % 100
        form = 0 if tail == 1 and tens != 11 else 1 if 2 <= tail <= 4 and not 12 <= tens <= 14 else 2
    else:
        form = 0 if number == 1 else 1
    return forms[form].format(number)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Which libraries actually changed in this pull request")
    commands = parser.add_subparsers(dest="command", required=True)
    first = commands.add_parser("collect", help="list the libraries before and after (runs Maven)")
    first.add_argument("--repo", default=".")
    first.add_argument("--base", default="HEAD^1", help="what to compare with; for a pull request, the first parent of the merge")
    first.add_argument("--pom", default="pom.xml", help="root pom.xml; several are separated by commas or line breaks")
    first.add_argument("--mvn", default="mvn")
    first.add_argument("--ecosystems", default="auto", help="auto, or a list: maven, npm, pip, uv, github-actions")
    first.add_argument("--read-only", action="store_true", help="run nothing from the pull request: so no Maven")
    first.add_argument("--timeout", type=int, default=600, help="seconds for one dependency tree")
    first.add_argument("--out", required=True)
    second = commands.add_parser("comment", help="check the lists and write the comment")
    second.add_argument("--data", required=True)
    second.add_argument("--when", choices=("changes", "always"), default="changes")
    second.add_argument("--login", default="github-actions[bot]")
    third = commands.add_parser("stop", help="say that this mode does not exist, and fail")
    third.add_argument("--mode", required=True)
    for command in (first, second, third):
        command.add_argument("--language", choices=LANGUAGES, default=LANGUAGES[0])
    args = parser.parse_args(argv)
    speak(args.language)
    if args.command == "stop":
        print(say("bad-mode", mode=shown_path(args.mode) if args.mode else "", known=", ".join(MODES)))
        return 1
    return collect(args) if args.command == "collect" else comment(args)


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(errors="backslashreplace")  # file names end up in the log, and they can be anything
    # comparison.py must import this very instance, not a second one: they share the language.
    sys.modules["verdandi"] = sys.modules[__name__]
    sys.exit(main())
