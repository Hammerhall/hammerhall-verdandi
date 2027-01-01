"""Verdandi, the common part for languages whose list of packages already sits in a file: take "before" and "after" from Git,
check, compare, tell. Nothing runs here: neither the code of the project nor a package manager.

This file knows nothing about the languages themselves: they are in the ecosystems folder, which also says what a new one needs.

A record: name, version, area (where the package ends up; the language says which areas there are), kind and address (where it is
taken from), sums (checksums), script (does it run code when installed), direct (is it named in the project itself), via (which
direct dependency brought it), aliases (other names it is installed under). One version in ten folders is one record.
"""
from __future__ import annotations

import functools
import json
import re
import subprocess
import time
from collections import Counter, defaultdict

import verdandi as base
from ecosystems import KINDS

MAX_FILE = 60 * 1024 * 1024
MAX_READ = 200 * 1024 * 1024  # for all files of the pull request together
MAX_LISTS = 15 * 1024 * 1024  # for all projects: the second job refuses a file over 20 MB
MAX_PROJECTS = 100
COUNT_SECONDS = 30  # for counting lines in all the files
MAX_TEXT = 40_000  # characters for the lines of all projects; the rest of the room is for the full lists
FEW, SOME = 6, 12  # how many packages to name in one line
ADDRESS = re.compile(r"[A-Za-z0-9._/:@~+*\-]{1,200}")
ODD = "?"  # stands for special characters: they are never passed on or shown as they are
SUM = re.compile(r"[a-z0-9]{2,8}-[A-Za-z0-9+/=]{1,140}")
STRENGTH = ("md5", "sha1", "sha256", "sha384", "sha512", "git")  # from the weakest checksum to the strongest
PLACES = ("registry", "git", "url", "file", "folder", "bundle", "unknown")
NOWHERE = ("bundle", "unknown")  # bundle: came inside another package; unknown: the file does not say where from
FOREIGN = {"node_modules"}  # folders with other people's packages: files inside them are not ours
UNREAD = {"format", "unreadable", "too-big", "too-many"}

# ---------------------------------------------------------------- first half: reading


def touched(repo, old, new, kinds):
    """Files with lists that the pull request changed: [(language, path, before, after)]; a side is (mode, SHA) or None.
    None instead of a language: the bot knows this file but cannot read it yet."""
    found = []
    for kind, reads in ((kind, reads) for kind in sorted(kinds) for reads in (True, False)):
        files = KINDS[kind].FILES if reads else KINDS[kind].NOT_YET
        rows = base.git(repo, "diff", "--raw", "--no-abbrev", "--no-renames", "-z", old, new, "--",
                        *(f":(glob){file}" for file in files)).split("\0") if files else []
        for about, path in zip(rows[::2], rows[1::2], strict=False):
            modes, shas = about.lstrip(":").split()[:2], about.split()[2:4]
            if not FOREIGN & set(path.split("/")):
                found.append((kind if reads else None, path,
                              *(None if set(sha) == {"0"} else (mode, sha) for mode, sha in zip(modes, shas, strict=True))))
    return sorted(found, key=lambda row: (row[1].count("/"), row[1], str(row[0])))


def blob(repo, side, room):
    """The bytes of a file from Git, not from the disk, or a word saying why not. A symlink is not a list: it is not followed."""
    if side is None:
        return None
    mode, sha = side
    if not mode.startswith("100"):
        return "unreadable"
    if int(base.git(repo, "cat-file", "-s", sha)) > min(MAX_FILE, room):
        return "too-big"
    return subprocess.run(["git", "-C", str(repo), "cat-file", "blob", sha], capture_output=True, check=True).stdout


def lines(repo, old, new, blobs, seconds):
    """[added, removed]. Compared by SHA, without a path: by path, .gitattributes often calls such files binary."""
    if any(isinstance(data, str) for data in blobs.values()):
        return [0, 0]
    if old and new:
        try:
            done = subprocess.run(["git", "-C", str(repo), "diff", "--numstat", old[1], new[1], "--"], capture_output=True,
                                  text=True, check=True, timeout=max(0.1, seconds))
        except subprocess.TimeoutExpired:  # Git can spend minutes on two big and very different files: count in a simpler way
            before, after = (Counter(blobs[side].splitlines()) for side in ("before", "after"))
            return [(after - before).total(), (before - after).total()]
        plus, minus = done.stdout.split("\t")[:2]
        return [int(plus), int(minus)] if plus.isdigit() else [0, 0]
    before, after = (len(blobs[side].splitlines()) if blobs[side] else 0 for side in ("before", "after"))
    return [after, before]


def fit(value, pattern, other):
    return value if value and pattern.fullmatch(value) else other


def records(tree, language, first):
    """Every place where a package stands → records without repeats, and the names that must not be shown."""
    came, direct, found, odd = language.brought(tree, first), {d["spot"] for d in tree["direct"]}, {}, set()
    for place, copy in tree["copies"].items():
        if not language.NAME.fullmatch(copy["name"]):
            odd.add(copy["name"])
            continue
        address = fit(copy["address"], ADDRESS, ODD if copy["address"] else "")
        version = fit(copy["version"], language.VERSION, "")
        one = found.setdefault((copy["name"], version, copy["kind"], address, tuple(copy["sums"])), {
            "name": copy["name"], "version": version, "area": copy["area"], "kind": copy["kind"], "address": address,
            "sums": copy["sums"], "script": False, "direct": False, "via": set(), "aliases": set()})
        one["area"] = min(one["area"], copy["area"], key=language.AREAS.index)
        one["script"] |= copy["script"]
        one["direct"] |= place in direct
        if language.NAME.fullmatch(came.get(place, "")):
            one["via"].add(came[place])
        if copy["alias"]:
            one["aliases"].add(fit(copy["alias"], language.NAME, ODD))
    for one in found.values():
        one["via"] = "" if one["direct"] or not one["via"] else min(one["via"], key=lambda name: (name not in first, name))
        one["aliases"] = sorted(one["aliases"])
    return list(found.values()), odd


def asked(tree, language):
    """Direct dependencies: (who asks, under what name) → (name, version)."""
    return {(fit(d["from"], ADDRESS, ODD), d["as"]): (d["name"], fit(d["version"], language.VERSION, ""))
            for d in tree["direct"] if language.NAME.fullmatch(d["name"]) and language.NAME.fullmatch(d["as"])}


def bare(record):
    """A record without via: who brought a package can change even when the package itself does not."""
    return json.dumps({**record, "via": ""}, sort_keys=True)


def by_name(found):
    names = defaultdict(list)
    for record in found:
        names[record["name"]].append(record)
    return names


def read_project(kind, path, size, blobs):
    """One file before and after. Packages the edit did not touch are only counted: there is no need to pass them on."""
    language, sides, trees = KINDS[kind], {}, {}
    for side, data in blobs.items():
        read = data if data is None or isinstance(data, str) else language.read(data)
        status = "absent" if read is None else read if isinstance(read, str) else "ok"
        trees[side] = read if status == "ok" else {"copies": {}, "direct": [], "own": 0, "packages": {}}
        sides[side] = {"status": status, "packages": [], "direct": [], "own": trees[side]["own"]}
    result = {"ecosystem": kind, "path": base.shown_path(path), "lines": size, "same": 0, "odd": 0,
              "known": {"addresses": [], "names": [], "sums": False}, "sides": sides}
    if any(side["status"] in UNREAD for side in sides.values()):
        return result
    before, after = (asked(trees[side], language) for side in ("before", "after"))
    moved = {pair for pair in before.keys() | after.keys() if before.get(pair) != after.get(pair)}
    first = {found[pair][0] for pair in moved for found in (before, after) if pair in found}
    (old, old_odd), (new, new_odd) = (records(trees[side], language, first) for side in ("before", "after"))
    old_names, new_names = by_name(old), by_name(new)
    for name in sorted(old_names.keys() | new_names.keys()):
        was, now = old_names.get(name, []), new_names.get(name, [])
        folders = [any(r["kind"] == "folder" for r in found) for found in (was, now)]
        if any(folders) and (all(folders) or not (was and now)):  # a folder of the project itself, not a package from outside
            was, now = ([r for r in found if r["kind"] != "folder"] for found in (was, now))
        if name not in first and sorted(map(bare, was)) == sorted(map(bare, now)):
            result["same"] += bool(now)
        else:
            sides["before"]["packages"] += was
            sides["after"]["packages"] += now
    for side, found in (("before", before), ("after", after)):
        sides[side]["direct"] = [[*pair, *found[pair]] for pair in sorted(moved) if pair in found]
    aliases = {alias for r in new for alias in r["aliases"]}
    usual = [r for r in new if r["kind"] == language.USUAL]
    result["known"] = {"addresses": sorted({r["address"] for r in old if r["kind"] == language.USUAL}),
                       "names": sorted(aliases & old_names.keys()),
                       "sums": 2 * sum(bool(r["sums"]) for r in usual) > len(usual)}  # here a checksum is the usual thing
    result["odd"] = len(new_odd - old_odd)
    return result


def collect(repo, old, new, kinds):
    """Everything the second job will learn about the files with lists in this pull request."""
    projects, unread, room, left, until = [], [], MAX_LISTS, MAX_READ, time.monotonic() + COUNT_SECONDS
    for kind, path, was, now in touched(repo, old, new, kinds):
        if kind is None:
            unread.append(base.shown_path(path))
            continue
        many, blobs = len(projects) >= MAX_PROJECTS, {}
        for side, found in (("before", was), ("after", now)):
            blobs[side] = data = "too-many" if many else blob(repo, found, left)
            left -= len(data) if isinstance(data, bytes) else 0
        one = read_project(kind, path, lines(repo, was, now, blobs, until - time.monotonic()), blobs)
        size = len(json.dumps(one))
        if size > room:
            one = read_project(kind, path, one["lines"], {"before": "too-big", "after": "too-big"})
        else:
            room -= size
        projects.append(one)
        before, after = (one["sides"][side] for side in ("before", "after"))
        print(say("log-file", path=one["path"], before=before["status"], after=after["status"], same=one["same"],
                  other=len({r["name"] for r in (*before["packages"], *after["packages"])})), flush=True)
    return {"projects": projects, "unread": unread}


# ---------------------------------------------------------------- checking the untrusted JSON


def known(value, words, what):
    if not isinstance(value, str) or value not in words:
        raise base.BadData(base.say("bad-value", what=what))
    return value


def number(value, what):
    if type(value) is not int or not 0 <= value <= base.MAX_NUMBER:
        raise base.BadData(base.say("bad-value", what=what))
    return value


def maybe(value, pattern, what, empty=("", ODD)):
    """A field that may be empty or replaced with the ODD mark."""
    return value if value in empty else base.need(value, pattern, what)


def load_record(raw, language):
    if type(raw["script"]) is not bool or type(raw["direct"]) is not bool:
        raise base.BadData(base.say("bad-value", what="script, direct"))
    return {"name": base.need(raw["name"], language.NAME, "name"),
            "version": maybe(raw["version"], language.VERSION, "version", ("",)),
            "area": known(raw["area"], language.AREAS, "area"), "kind": known(raw["kind"], PLACES, "kind"),
            "address": maybe(raw["address"], ADDRESS, "address"), "sums": [base.need(s, SUM, "sums") for s in raw["sums"]],
            "script": raw["script"], "direct": raw["direct"], "via": maybe(raw["via"], language.NAME, "via"),
            "aliases": [maybe(a, language.NAME, "aliases") for a in raw["aliases"]]}


def load_project(raw):
    language, sides = KINDS[known(raw["ecosystem"], KINDS, "ecosystem")], {}
    for side in ("before", "after"):
        source = raw["sides"][side]
        direct = {(maybe(place, ADDRESS, "from"), base.need(alias, language.NAME, "as")):
                  (base.need(name, language.NAME, "name"), maybe(version, language.VERSION, "version", ("",)))
                  for place, alias, name, version in source["direct"]}
        sides[side] = {"status": known(source["status"], {"ok", "absent", *UNREAD}, "status"), "direct": direct,
                       "packages": [load_record(r, language) for r in source["packages"]], "own": number(source["own"], "own")}
    plus, minus = raw["lines"]
    if type(raw["known"]["sums"]) is not bool:
        raise base.BadData(base.say("bad-value", what="sums"))
    return {"ecosystem": raw["ecosystem"], "path": base.shown_path(raw["path"]),
            "lines": (number(plus, "lines"), number(minus, "lines")), "sides": sides,
            "same": number(raw["same"], "same"), "odd": number(raw["odd"], "odd"),
            "known": {"sums": raw["known"]["sums"],
                      "addresses": {maybe(a, ADDRESS, "address") for a in raw["known"]["addresses"]},
                      "names": {base.need(n, language.NAME, "name") for n in raw["known"]["names"]}}}


def load(raw):
    return {"projects": [load_project(p) for p in raw["projects"]], "unread": [base.shown_path(p) for p in raw["unread"]]}


# ---------------------------------------------------------------- before → after


def heir(old, came, stays, language):
    """Which version took the place of the one that left; None: nothing did, there is just one version fewer.

    Look on the same line first, then everywhere. It is a downgrade only if nothing newer remains in the tree.
    """
    def key(version):
        return language.order(version)
    near = [v for v in came if not language.breaking(old, v)]
    if newer := [v for v in near if key(v) > key(old)]:
        return min(newer, key=key)
    if any(key(v) > key(old) for v in stays if not language.breaking(old, v)):
        return None
    if near:
        return max(near, key=key)
    if newer := [v for v in (*came, *stays) if key(v) > key(old)]:
        return found if (found := min(newer, key=key)) in came else None
    return max(came, key=key) if came else None


def step(old, new, language):
    if not old or not new:
        return "up"
    if language.order(new) < language.order(old):
        return "down"
    return "major" if language.breaking(old, new) else "up"


def sums_of(found):
    """kind of checksum → the checksums: sha1 cannot be compared with sha512."""
    kinds = defaultdict(set)
    for record in found:
        for one in record["sums"]:
            kinds[one.partition("-")[0]].add(one)
    return kinds


def agree(old, new):
    """Same contents (True), different (False), nothing to compare (None). A commit outweighs a sum: Git archives are repacked."""
    common = old.keys() & new.keys()
    if "git" in common:
        common = {"git"}
    return all(new[kind] <= old[kind] for kind in common) if common else None


def strength(found):
    """The weakest protection among the copies: the index of its best checksum in STRENGTH, −1 if some copy has no checksum."""
    return min((max((STRENGTH.index(kind) if kind in STRENGTH else 0 for kind in sums_of([r])), default=-1) for r in found),
               default=len(STRENGTH))


def compare(project):
    """What changed in one file."""
    language = KINDS[project["ecosystem"]]
    before, after = (by_name(project["sides"][side]["packages"]) for side in ("before", "after"))
    asked_old, asked_new = (project["sides"][side]["direct"] for side in ("before", "after"))
    is_new = project["sides"]["before"]["status"] == "absent"
    straight, places = defaultdict(set), defaultdict(set)
    for (place, alias), (name, version) in asked_new.items():
        was = asked_old.get((place, alias))
        if was and was[0] == name and was[1] != version:
            straight[name].add((was[1], version))
            places[name].add(place)
    diff = {"before": project["same"] + len(before), "after": project["same"] + len(after), "places": places,
            **{what: [] for what in ("changed", "added", "removed", "more", "fewer", "raised", "contents", "commits",
                                     "renamed", "moved", "switched", "hosts", "outside", "started", "scripts", "weaker", "lost",
                                     "unsigned")}}
    for name in sorted(before.keys() | after.keys()):
        old, new = before.get(name, []), after.get(name, [])
        had, has = {r["version"] for r in old}, {r["version"] for r in new}
        found = new or old
        about = {"name": name, "old": sorted(had, key=language.order), "new": sorted(has, key=language.order),
                 "area": best_area(found, language),
                 "direct": any(r["direct"] for r in found), "via": next((r["via"] for r in found if r["via"]), ""), "pairs": []}
        if not old or not new:
            diff["added" if new else "removed"].append(about)
        else:
            pairs = set(straight.get(name, ()))
            for version in had - has - {left for left, _ in pairs}:
                if follower := heir(version, has - had, had & has, language):
                    pairs.add((version, follower))
            if pairs:
                steps = {step(*pair, language) for pair in pairs}
                about["pairs"] = sorted(pairs, key=lambda pair: (language.order(pair[0]), language.order(pair[1])))
                about["step"] = next(kind for kind in ("down", "major", "up") if kind in steps)
                about["direct"] = name in straight
                diff["changed"].append(about)
            elif had != has:
                diff["more" if has - had else "fewer"].append(about)
            if language.AREAS.index(about["area"]) < language.AREAS.index(best_area(old, language)):
                diff["raised"].append(about)
        warn(diff, project, about, old, new, is_new)
    return diff


def best_area(found, language):
    """The most important area that at least one copy ends up in."""
    return min((r["area"] for r in found), key=language.AREAS.index)


def sources(found):
    return sorted({(r["kind"], r["address"]) for r in found if r["kind"] not in NOWHERE})


def warn(diff, project, about, old, new, is_new):
    """What matters more than a new version: different contents, a different source, code at install."""
    language, name, seen, had = KINDS[project["ecosystem"]], about["name"], set(), {r["version"] for r in old}
    for version in sorted({r["version"] for r in old} & {r["version"] for r in new}):
        was, now = ([r for r in found if r["version"] == version] for found in (old, new))
        sums, sums_now = sums_of(was), sums_of(now)
        checked = [r for r in now if r["kind"] not in ("folder", "bundle")]
        if agree(sums, sums_now) is False:
            commits = [sorted(one[4:12] for one in found) for found in (sums["git"], sums_now["git"] - sums["git"])]
            diff["commits" if all(commits) else "contents"].append((name, version, *commits))
        elif strength(checked) < strength(was):
            diff["lost" if strength(checked) < 0 else "weaker"].append((name, version))
        known_places = set(sources(was))
        for record in now:
            place = (record["kind"], record["address"])
            if known_places and place not in known_places and record["kind"] not in NOWHERE:
                diff["moved"].append((name, version, min(known_places), place, agree(sums_of(was), sums_of([record]))))
                seen.add((version, place))
    was_places = {(r["kind"], r["address"]) for r in old}
    was_alias = {alias for r in old for alias in r["aliases"]}
    for record in new:
        place = (record["kind"], record["address"])
        if (record["version"], place) not in seen:
            usual = record["kind"] == language.USUAL
            if not usual and record["kind"] not in NOWHERE and (place not in was_places or record["address"] == ODD):
                diff["outside"].append((name, record["version"], place))
            elif usual and not is_new and record["address"] not in project["known"]["addresses"]:
                diff["hosts"].append((name, record["version"], place))
            elif usual and place not in was_places and (left := sources(old)):
                diff["switched"].append((name, record["version"], left[0], place))  # private packages get hijacked this way
        fetched = record["kind"] in (language.USUAL, "url", "unknown")
        if fetched and project["known"]["sums"] and not record["sums"] and record["version"] not in had:
            diff["unsigned"].append((name, record["version"]))
        for alias in record["aliases"]:
            if alias in project["known"]["names"] and alias not in was_alias:
                diff["renamed"].append((alias, name, record["version"]))
    if (scripts := [r for r in new if r["script"]]) and not any(r["script"] for r in old):
        latest = max(scripts, key=lambda r: language.order(r["version"]))
        diff["started" if old else "scripts"].append((name, latest["version"], about["via"]))


# ---------------------------------------------------------------- text


def quoted(value):
    """Names and addresses go into backquotes only: without them @scope/name would call people."""
    return f"`{value}`" if value not in ("", ODD) else say("odd")


def titled(name, *versions):
    """`name` 1.0.0, 2.0.0"""
    return f"{quoted(name)} {numbers(versions, 3)}".rstrip()


def few(texts, limit=FEW, between=", "):
    return between.join(texts[:limit]) + (base.say("more", count=len(texts) - limit) if len(texts) > limit else "")


def numbers(versions, limit=FEW):
    return few([base.shown(version) for version in versions], limit)


def place_words(place, language):
    kind, address = place
    return quoted(address) if kind == language.USUAL else f"{say(kind, language)} {quoted(address)}"


def jump(about):
    """5.7.1 → 5.7.2, 7.3.8 → 7.5.4; two old versions into one new: 5.1.0, 5.2.0 → 5.3.0"""
    ends = defaultdict(list)
    for old, new in about["pairs"]:
        ends[new].append(old or say("no-version"))
    return few([f"{numbers(olds)} → {base.shown(new or say('no-version'))}" for new, olds in ends.items()])


def grouped(rows, language, places=None):
    """The same jump in packages of one @scope is one line. places: which of our own packages ask, if there are several."""
    groups = defaultdict(list)
    for about in rows:
        family = language.family(about["name"])
        groups[(family or about["name"], jump(about))].append(about["name"])
    texts = []
    for (family, versions), names in sorted(groups.items(), key=lambda pair: (-len(pair[1]), pair[0])):
        title = quoted(names[0]) if len(names) == 1 else f"`{family}*` ({base.count('packages', len(names), words(language))})"
        where = sorted({place for name in names for place in (places or {}).get(name, ())})
        named = where and where != ["."]  # only the root asks: nothing unusual
        texts.append(f"{title} {versions}" + (say("at", places=few([quoted(p) for p in where], 3)) if named else ""))
    return texts


def area_note(rows, language):
    """The note " (dev only)", if none of them gets into the main area of the language."""
    area = best_area(rows, language)
    return "" if area == language.AREAS[0] else f" ({say(area, language)})"


def in_area(area, language):
    """The area in words, needed only if the language has more than one."""
    return say(area, language) if len(language.AREAS) > 1 else ""


def fallen(down, language, places):
    """Downgrades: the same step in packages of one @scope is one line. "via" is added only if it is the same for all of them."""
    groups = defaultdict(list)
    for about in down:
        groups[(about["area"], language.family(about["name"]) or about["name"], jump(about))].append(about)
    return [grouped(rows, language, places)[0] + area_note(rows, language)
            + base.through(rows[0]["via"] if len({about["via"] for about in rows}) == 1 else "") for rows in groups.values()]


def arrivals(rows, word, versions, language):
    """Added and removed, grouped by who brought them."""
    groups, out = defaultdict(list), []
    for about in rows:
        groups[about["via"] or about["name"]].append(about)
    for root, found in sorted(groups.items(), key=lambda pair: (not any(a["direct"] for a in pair[1]), -len(pair[1]), pair[0])):
        own = [a for a in found if not a["via"]]
        rest = [titled(a["name"], *a[versions]) for a in found if a["via"]]
        text = base.say(word) + (f": {titled(root, *own[0][versions])}" if own else base.say("by", root=root))
        if rest:
            text += (say("with-it", language, count=len(rest)) if own else "") + few(rest)
        out.append(text + area_note(found, language))
    return base.limited(out)


def alarms(diff, language):
    """The lines worth stopping for, the most important first."""
    tell, rows = functools.partial(say, language=language), []
    if found := diff["contents"]:
        rows.append(tell("contents", what=few([titled(name, version) for name, version, *_ in found], SOME)))
    found = [tell("commits", what=titled(name, version), old=quoted(old[0]), new=quoted(new[0]))
             for name, version, old, new in diff["commits"]]
    rows += found[:SOME] + ([tell("more-rows", count=len(found) - SOME)] if len(found) > SOME else [])
    if found := diff["renamed"]:
        rows.append(tell("renamed", what=few([tell("as", alias=quoted(a), name=titled(n, v)) for a, n, v in found], SOME)))
    for what in ("moved", "switched", "hosts", "outside"):
        groups = defaultdict(list)
        for name, version, *rest in diff[what]:
            groups[tuple(rest)].append(titled(name, version))
        found = sorted(groups.items(), key=lambda pair: (pair[0][-1] is True, -len(pair[1]), str(pair[0])))
        for rest, names in found[:SOME]:
            word, places = what, [place_words(place, language) for place in rest[:2]]
            if what == "moved":  # the third item says whether the checksums match
                word = "moved-same" if rest[2] else "moved"
            rows.append(tell(word, what=few(names), old=places[0], place=places[-1],
                            sum=tell("sum-other" if rest[-1] is False else "sum-none")))
        if len(found) > SOME:
            rows.append(tell("more-rows", count=len(found) - SOME))
    for what in ("started", "scripts"):
        if found := diff[what]:
            rows.append(tell(what, what=few([titled(n, v) + base.through(via) for n, v, via in found], SOME)))
    for what in ("weaker", "lost", "unsigned"):
        if found := diff[what]:
            rows.append(tell(what, count=len(found), what=few([titled(name, version) for name, version in found])))
    return rows


def different(diff):
    return any(value for what, value in diff.items() if what not in ("before", "after", "places"))


def headline(project, diff, size, language):
    tell = functools.partial(say, language=language)
    second = [base.say("edit", size=size)] if size else []
    before, after = (project["sides"][side]["status"] for side in ("before", "after"))
    changed = diff["changed"]
    if before == "absent":
        first = tell("new", count=diff["after"])
        if hosts := sorted({r["address"] for r in project["sides"]["after"]["packages"] if r["kind"] == language.USUAL}):
            second.append(tell("registries", what=few([quoted(host) for host in hosts])))
    elif after == "absent":
        first = tell("gone", count=diff["before"])
    elif not different(diff):
        exactly = not any(side["packages"] for side in project["sides"].values())  # what changed is not worth an alarm
        return [tell("same" if exactly else "same-versions", count=diff["after"], size=f" ({size})" if size else "")]
    else:
        first = base.say("changed", changed=len(changed), before=diff["before"], added=len(diff["added"]),
                         removed=len(diff["removed"]), down=sum(a["step"] == "down" for a in changed))
        if changed:
            direct, parts = sum(a["direct"] for a in changed), []
            if language.TREE:
                parts.append(tell("direct-along", direct=direct, along=len(changed) - direct))
            if len(language.AREAS) > 1:
                parts.append(", ".join(f"{tell(area)} — {sum(a['area'] == area for a in changed)}" for area in language.AREAS))
            if parts:
                second.append(base.say("changed-where", parts="; ".join(parts)))
    return [first, *(["", " ".join(second)] if second else [])]


def section(project, room, size=""):
    """One file → (is there anything to say, lines of text, rows of the full list)."""
    language, diff = KINDS[project["ecosystem"]], compare(project)
    tell = functools.partial(say, language=language)
    absent = [side for side in ("before", "after") if project["sides"][side]["status"] == "absent"]
    out, changed = headline(project, diff, size, language), diff["changed"]
    places = diff["places"] if project["sides"]["after"]["own"] > 1 else {}
    rows = [tell("odd-names", count=project["odd"])] if project["odd"] else []
    rows += alarms(diff, language)
    down = [a for a in changed if a["step"] == "down"]
    rows += base.limited([base.say("down", what=text) for text in fallen(down, language, places)])
    for area in language.AREAS:
        if found := [titled(a["name"], *a["new"]) + base.through(a["via"]) for a in diff["raised"] if a["area"] == area]:
            rows.append(tell("raised", area=tell(area), what=few(found, SOME)))
    major = [a for a in changed if a["step"] == "major"]
    brackets = {area: f" ({text})" if (text := in_area(area, language)) else "" for area in language.AREAS}
    for area in language.AREAS:
        if found := grouped([a for a in major if a["direct"] and a["area"] == area], language, places):
            rows.append(tell("jump", area=brackets[area], what=few(found, SOME, " · ")))
    if found := grouped([a for a in major if not a["direct"] and a["area"] == language.AREAS[0]], language):
        rows.append(tell("jump-along", area=brackets[language.AREAS[0]], what=few(found, SOME, " · ")))
    if not absent:
        rows += arrivals(diff["added"], "added", "new", language) + arrivals(diff["removed"], "removed", "old", language)
    if rows:
        out += ["", base.say("look"), *rows]
    for area in language.AREAS:
        if rest := grouped([a for a in changed if a["direct"] and a["step"] == "up" and a["area"] == area], language, places):
            text = in_area(area, language)
            out += ["", tell("rest", area=f", {text}" if text else "", what=few(rest, base.REST, " · "))]
    if diff["more"] or diff["fewer"]:
        out += ["", tell("copies", more=len(diff["more"]), fewer=len(diff["fewer"]))]
    used = 0
    for number, text in enumerate(out):
        used += len(text) + 1
        if used > room:  # alarms come first: long names cannot push them out of the comment
            out = [*out[:number], "", tell("lost-lines", count=len(out) - number)]
            break
    table = []
    for about in (about for what in ("changed", "added", "removed", "more", "fewer") for about in diff[what]):
        if about["direct"] or not absent:
            where = [in_area(about["area"], language), tell("direct") if language.TREE and about["direct"] else ""]
            table.append(f"| {quoted(about['name'])} | {numbers(about['old'], 5) or '—'} | {numbers(about['new'], 5) or '—'} | "
                         f"{', '.join(filter(None, where)) or '—'} |")
    return different(diff) or bool(absent) or bool(project["odd"]), out, table


def broken(project):
    return next(((side, found["status"]) for side, found in project["sides"].items() if found["status"] in UNREAD), None)


def views(lists):
    """The files that were read, in the form the frame of the comment expects."""
    read = [p for p in lists["projects"] if not broken(p)]
    room, paths = max(2_000, MAX_TEXT // max(1, len(read))), Counter(p["path"] for p in read)
    found = []
    for project in read:
        language = KINDS[project["ecosystem"]]
        title = quoted(project["path"]) + (f" — {language.TITLE}" if paths[project["path"]] > 1 else "")  # same path twice
        found.append(base.View(title, lambda size="", p=project: section(p, room, size),
                               lambda p=project: p["same"] + len({r["name"] for r in p["sides"]["after"]["packages"]}),
                               say("columns", language)))
    return found


def size(lists):
    """npm — 2 files, +412 −230"""
    texts = []
    for kind, language in KINDS.items():
        if own := [p["lines"] for p in lists["projects"] if p["ecosystem"] == kind]:
            files = f"{language.TITLE} — {base.count('files', len(own), WORDS)}"
            texts.append(base.say("size", files=files, plus=sum(plus for plus, _ in own), minus=sum(minus for _, minus in own)))
    return "; ".join(texts)


def missed(lists):
    """→ (what was not read, is any of it worth a comment)."""
    failed = [(p, *broken(p)) for p in lists["projects"] if broken(p)]
    bad = [say("unread", path=quoted(p["path"]), side=say(side), why=say(status) if status != "format" else
               say("format", reads=KINDS[p["ecosystem"]].READS)) for p, side, status in failed]
    return bad + [say("not-yet", path=quoted(path)) for path in lists["unread"]], bool(bad)


# ---------------------------------------------------------------- words

# The default words are about packages from a registry: that is npm and Python. A language that has something else, say GitHub
# actions, brings its own in the WORDS of its file, under the same keys. Nothing has to change here for a new language.
WORDS = {
    "files": (("{} file", "{} files"), ("{} файл", "{} файла", "{} файлов")),
    "packages": (("{} package", "{} packages"), ("{} пакет", "{} пакета", "{} пакетов")),
    "columns": ("| package | before | after | where |", "| пакет | было | стало | куда |"),
    "product": ("in the product", "в продукт"),
    "dev": ("dev only", "только разработка"),
    "direct": ("direct", "прямая"),
    "with-it": (", and {count} with it: ", ", и следом {count}: "),
    "no-version": ("no version", "без версии"),
    "odd": ("(special characters)", "(особые знаки)"),
    "at": (" (in {places})", " (в {places})"),
    "as": ("{alias} is now {name}", "{alias} — теперь {name}"),
    "git": ("Git", "Git"),
    "url": ("archive", "архив"),
    "file": ("file", "файл"),
    "folder": ("folder", "папка"),
    "same": ("Same packages: {count}, versions, sources and checksums match{size}.",
             "Пакеты те же: {count}, версии, источники и контрольные суммы совпали{size}."),
    "same-versions": ("Same packages: {count}, versions match{size}.", "Пакеты те же: {count}, версии совпали{size}."),
    "registries": ("Registries: {what}.", "Реестры: {what}."),
    "new": ("**New file, packages: {count}**", "**Новый файл: пакетов {count}**"),
    "gone": ("**File removed, packages it had: {count}**", "**Файл убран: пакетов было {count}**"),
    "direct-along": ("direct — {direct}, brought along — {along}", "прямых — {direct}, приехавших следом — {along}"),
    "odd-names": ("- 🚨 Package names with special characters, not shown: {count}",
                  "- 🚨 Имена пакетов с особыми знаками, не показаны: {count}"),
    "contents": ("- 🚨 Same version, **different contents** (checksum changed): {what}",
                 "- 🚨 Версия та же, **содержимое другое** (сменилась контрольная сумма): {what}"),
    "commits": ("- 🚨 Same version, **different commit**: {what} {old} → {new}",
                "- 🚨 Версия та же, **коммит другой**: {what} {old} → {new}"),
    "moved": ("- 🚨 Same version, **different source**: {old} → {place}, {sum}: {what}",
              "- 🚨 Версия та же, **источник другой**: {old} → {place}, {sum}: {what}"),
    "moved-same": ("- 🔗 Different source, same contents (checksums match): {old} → {place}: {what}",
                   "- 🔗 Источник другой, содержимое то же (суммы совпали): {old} → {place}: {what}"),
    "sum-other": ("the checksum is different too", "сумма тоже другая"),
    "sum-none": ("no checksum to compare", "сверить суммы нельзя"),
    "outside": ("- 🔗 **Not from a registry**, {place}: {what}", "- 🔗 **Не из реестра**, {place}: {what}"),
    "hosts": ("- 🔗 **A registry this file did not use before**, {place}: {what}",
              "- 🔗 **Реестр, которого в этом файле не было**, {place}: {what}"),
    "switched": ("- 🔗 **Now from another source**: {old} → {place}: {what}",
                 "- 🔗 **Теперь из другого источника**: {old} → {place}: {what}"),
    "renamed": ("- 🚨 A **different package** under a familiar name: {what}",
                "- 🚨 Под знакомым именем **другой пакет**: {what}"),
    "started": ("- ⚙️ **Now runs code when installed**, did not before: {what}",
                "- ⚙️ **Теперь запускает код при установке**, раньше не запускал: {what}"),
    "scripts": ("- ⚙️ New package that runs code when installed: {what}",
                "- ⚙️ Новый пакет, запускает код при установке: {what}"),
    "lost": ("- ❔ Checksum is gone, contents cannot be verified ({count}): {what}",
             "- ❔ Пропала контрольная сумма, содержимое не сверить ({count}): {what}"),
    "weaker": ("- ❔ Checksum is weaker than before, contents cannot be compared ({count}): {what}",
               "- ❔ Контрольная сумма стала слабее, содержимое не сверить ({count}): {what}"),
    "unsigned": ("- ❔ New version without a checksum, though others here have one ({count}): {what}",
                 "- ❔ Новая версия без контрольной суммы, хотя у остальных она есть ({count}): {what}"),
    "more-rows": ("- …and {count} more lines like this", "- …и ещё {count} таких строк"),
    "raised": ("- ⬆️ Now {area}, was not before: {what}", "- ⬆️ Теперь {area}, раньше — нет: {what}"),
    "jump": ("- ⚠️ Big jump, compatibility not promised{area}: {what}",
             "- ⚠️ Большой скачок, совместимость не обещана{area}: {what}"),
    "jump-along": ("- ⚠️ Big jump, brought along{area}: {what}", "- ⚠️ Большой скачок, приехало следом{area}: {what}"),
    "rest": ("**Direct{area}:** {what}", "**Прямые{area}:** {what}"),
    "copies": ("Several versions side by side are normal here: one more — {more} packages, one fewer — {fewer}.",
               "Несколько версий рядом здесь — норма: стало больше — пакетов {more}, меньше — {fewer}."),
    "lost-lines": ("Lines that did not fit: {count}.", "Не поместилось строк: {count}."),
    "unread": ("{path} — {side}, {why}", "{path} — {side}, {why}"),
    "before": ("before the edit", "до правки"),
    "after": ("after the edit", "после правки"),
    "format": ("another file format, the bot reads {reads}", "другой формат файла, бот читает {reads}"),
    "unreadable": ("the file cannot be read", "файл не читается"),
    "too-big": ("the file is too big", "файл слишком большой"),
    "too-many": ("too many such files in one pull request", "слишком много таких файлов в одном PR"),
    "not-yet": ("{path} — the bot does not read this format yet", "{path} — этот формат бот пока не читает"),
    "log-file": ("{path}: before — {before}, after — {after}; packages untouched: {same}, touched: {other}",
                 "{path}: до — {before}, после — {after}; пакетов не тронуто: {same}, тронуто: {other}"),
}


@functools.cache
def words(language):
    return WORDS | language.WORDS


def say(key, language=None, **values):
    return base.say(key, words(language) if language else WORDS, **values)
