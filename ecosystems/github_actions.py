"""Verdandi, the GitHub Actions language: uses: in .github/workflows and in action.yml → a list of actions.

It runs nothing and does not go to the network: bytes in, records out. What is in a record is said next door, in __init__.py.

The version is the tag after @ or, if there is a SHA, the number from the comment in the same line, the way Dependabot and
Renovate write it. Whether the comment tells the truth cannot be known without the network; so the SHA goes into the record as a
checksum, and it shows when it changed under the same number. Syntax:
https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax
"""
from __future__ import annotations

import re
from collections import deque

from . import strict_yaml as yaml

TITLE = "GitHub Actions"
FILES = (".github/workflows/*.yml", ".github/workflows/*.yaml", "**/action.yml", "**/action.yaml")
NOT_YET = ()
BESIDE = {}
READS = "YAML"
USUAL = "git"
WHOLE = True  # one action is called from many files: seen together, or different versions stay unseen
AREAS = ("any",)
MAX_BYTES = 2 * 1024 * 1024
MAX_USES = 5000  # in one file
VALUES = {"with", "env", "inputs", "outputs", "secrets", "strategy", "services", "container", "defaults"}  # no steps in here

NAME = re.compile(r"(docker://)?[A-Za-z0-9_.\-]{1,100}(:[0-9]{1,5})?(/[A-Za-z0-9_.\-]{1,100}){0,12}")
VERSION = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._/+\-]{0,99}")
COMMIT = re.compile(r"[0-9a-f]{40}([0-9a-f]{24})?", re.I)
NUMBER = re.compile(r"v?([0-9]{1,9}(?:\.[0-9]{1,9}){0,3})(?:[-.+]?([0-9A-Za-z][0-9A-Za-z.\-+]*))?")
# A version in a comment: v4.1.2, tag=v4.1.2, pin@v4, ratchet:owner/name@v4. With v, anywhere; without it, the first word.
NOTED = (re.compile(r"(?<![\w.])v[0-9]+(?:\.[0-9]+){0,3}(?:-[0-9A-Za-z.]+)?(?![\w\-/])", re.A),
         re.compile(r"^(?:[\w:=/\-]*[=@])?([0-9]+(?:\.[0-9]+){1,3}(?:-[0-9A-Za-z.]+)?)(?=[\s,;)]|$)", re.A),
         re.compile(r"^(main|master|stable|nightly|release/[\w.\-]+)$", re.A))
WORDS = {
    "packages": (("{} action", "{} actions"), ("{} действие", "{} действия", "{} действий")),
    "columns": ("| action | before | after | |", "| действие | было | стало | |"),
    "same": ("Same actions: {count}, versions and commits match{size}.",
             "Действия те же: {count}, версии и коммиты совпали{size}."),
    "same-versions": ("Same actions: {count}, versions match{size}.", "Действия те же: {count}, версии совпали{size}."),
    "registries": ("Owners: {what}.", "Владельцы: {what}."),
    "new": ("**First workflow files, actions: {count}**", "**Первые файлы проверок: действий {count}**"),
    "gone": ("**No workflow files left, actions they had: {count}**", "**Файлов проверок не осталось: действий было {count}**"),
    "trust": ("A version next to a SHA is what the comment says: the bot did not check it against GitHub.",
              "Версия рядом с SHA — со слов комментария: с GitHub бот её не сверял."),
    "no-version": ("no version", "без версии"),
    "with-it": (", and {count} with it: ", ", и с ним {count}: "),
    "odd-names": ("- 🚨 Actions whose names have special characters, not shown: {count}",
                  "- 🚨 Действия, у которых в имени особые знаки, не показаны: {count}"),
    "contents": ("- 🚨 Same tag, **another image** (the digest changed): {what}",
                 "- 🚨 Метка та же, **образ другой** (сменилась контрольная сумма): {what}"),
    "commits": ("- 🚨 The comment names the same version, **the commit is different**: {what} {old} → {new}",
                "- 🚨 В комментарии та же версия, **а коммит другой**: {what} {old} → {new}"),
    "drift": ("- 🔄 New commit, no full version to go by: {what} {old} → {new}",
              "- 🔄 Новый коммит, полной версии при нём нет: {what} {old} → {new}"),
    "owners": ("- 🚨 Same action name, **another owner**: {what}", "- 🚨 Имя действия то же, **владелец другой**: {what}"),
    "claims": ("- ❔ One commit under different version numbers: {what}", "- ❔ Один коммит под разными номерами версий: {what}"),
    "outside": ("- 🔗 **Not from a GitHub repository**, {place}: {what}", "- 🔗 **Не из репозитория GitHub**, {place}: {what}"),
    "hosts": ("- 🔗 **An owner not seen in these files before**, {place}: {what}",
              "- 🔗 **Владелец, которого в этих файлах не было**, {place}: {what}"),
    "lost": ("- ❔ Was pinned to a SHA, now a tag or a branch, and those can be moved ({count}): {what}",
             "- ❔ Был SHA, теперь метка или ветка, а их можно передвинуть ({count}): {what}"),
    "unsigned": ("- ❔ A tag or a branch and not a SHA, though most here are pinned ({count}): {what}",
                 "- ❔ Метка или ветка, а не SHA, хотя у большинства здесь SHA ({count}): {what}"),
    "loose": ("- ❔ A SHA without a version next to it, which one it is the bot cannot tell ({count}): {what}",
              "- ❔ SHA без версии рядом, что это за версия — боту не узнать ({count}): {what}"),
    "copies": ("Versions of one action side by side: one more — {more}, one fewer — {fewer}.",
               "Разных версий одного действия: стало больше — у {more}, меньше — у {fewer}."),
}


# ---------------------------------------------------------------- versions

def numbers(version):
    """v4.1.2-rc1 → ([4, 1, 2], "rc1"); a branch → (None, …)."""
    found = NUMBER.fullmatch(version)
    return ([int(n) for n in found[1].split(".")], found[2] or "") if found else (None, "")


def order(version):
    """An order to sort by: branches before tags, v4.1.0-rc1 before v4.1.0."""
    found, early = numbers(version)
    return found is not None, found or [], not early, early, version


def lower(old, new):
    """Did it go down. v4.1.2 → v4 did not: v4 is the latest of the fourth. Branches cannot be compared."""
    (was, _), (now, _) = numbers(old), numbers(new)
    if was is None or now is None:
        return False
    return (was[:len(now)] != now[:len(was)] and now < was) or (len(was) == len(now) and order(new) < order(old))


def exact(version):
    """A full number is not moved; v4 and main point to something new with every release."""
    return len(numbers(version)[0] or ()) > 2


def breaking(old, new):
    (was, _), (now, _) = numbers(old), numbers(new)
    if was is None or now is None:
        return False
    deep = 2 if was[0] == 0 == now[0] else 1
    return any(a != b for a, b in zip(was[:deep], now[:deep], strict=False))


def family(name):
    """github/codeql-action/init and …/analyze are one repository and one version."""
    parts = name.split("/")
    return "/".join(parts[:2]) + "/" if len(parts) > 2 and not name.startswith("docker:") else ""


def twin(name):
    """The name without its owner: actions/cache and someone/cache are namesakes."""
    return "" if name.startswith("docker:") else name.partition("/")[2].lower()


# ---------------------------------------------------------------- reading the file

def noted(note):
    """The version from the comment next to a SHA, or an empty string if it does not look like one."""
    for pattern in NOTED:
        if found := pattern.search(note[:200]):
            return found[found.re.groups]
    return ""


def image(where):
    """alpine:3.20@sha256:… → (name, version, checksums, where from)."""
    where, _, digest = where.partition("@")
    name, colon, tag = where.rpartition(":")
    if not colon or "/" in tag:  # the colon belongs to a port: example.test:5000/image
        name, tag = where, ""
    first = name.partition("/")[0]
    host = first if "/" in name and re.search(r"[.:]|^localhost$", first) else "docker.io"
    return f"docker://{name}", tag, [digest.replace(":", "-", 1)] if re.fullmatch(r"sha256:[0-9a-f]{64}", digest) else [], host


def action(word):
    """One value of uses: → a copy, or None for a file of this very repository."""
    asked, kind = word.strip(), "git"
    if asked.startswith(("./", ".\\", "$/")):
        return None
    if asked.startswith("docker://"):
        kind = "image"
        name, version, sums, address = image(asked[9:])
    else:
        # The runner splits the name at \ too and drops empty parts: owner\\name@v1 is owner/name
        left, _, ref = asked.partition("@")
        name = "/".join(filter(None, re.split(r"[/\\]", left)))
        pinned = COMMIT.fullmatch(ref)
        version, sums = (noted(getattr(word, "note", "")), [f"git-{ref.lower()}"]) if pinned else (ref, [])
        address = name.partition("/")[0]
        if "/" not in name:
            name = "?"  # cannot happen: it will be shown as a strange name
    return {"name": name, "version": version, "area": "any", "kind": kind, "address": address, "sums": sums, "script": False,
            "alias": ""}


def get(table, key):
    """A key whatever its case: an extra action in the list is better than a missing one."""
    return next((value for name, value in table.items() if name.lower() == key), None) if isinstance(table, dict) else None


def used(document):
    """Every uses: of the file, in jobs and in steps, at any depth: steps can sit inside steps (parallel), and nobody knows
    where else GitHub will allow them tomorrow. Only places that hold values, not steps, are left out."""
    jobs, runs, seen = get(document, "jobs"), get(document, "runs"), set()
    places = deque([*(jobs.values() if isinstance(jobs, dict) else [jobs]), runs])
    while places:
        place = places.popleft()
        if not isinstance(place, (dict, list)) or id(place) in seen:  # an anchor repeats the same thing: once is enough
            continue
        seen.add(id(place))
        for key, value in place.items() if isinstance(place, dict) else ((None, one) for one in place):
            word = key and key.lower()
            docker = word == "image" and place is runs
            if isinstance(value, str) and (word == "uses" or (docker and value.startswith("docker://"))):
                yield value
            elif word not in VALUES:
                places.append(value)


def read(data, path="", beside=None):
    if len(data) > MAX_BYTES:
        return "too-big"
    try:
        document = yaml.load(data.decode("utf-8-sig"))
    except (ValueError, RecursionError):
        return "unreadable"
    copies, loose = {}, {}
    for word in used(document):
        if len(copies) == MAX_USES:
            return "too-big"
        if copy := action(word):
            copies[str(len(copies))] = copy
            if copy["sums"] and not copy["version"]:
                loose[copy["name"]] = " ".join(sorted({*loose.get(copy["name"], "").split(), *copy["sums"]}))
    direct = [{"from": ".", "as": copy["name"], "name": copy["name"],
               "version": copy["version"], "spot": spot} for spot, copy in copies.items()]
    return {"copies": copies, "direct": direct, "own": 1, "tree": False, "loose": loose, "nested": []}


def brought(tree, first):
    return {}  # every action is named in the file directly
