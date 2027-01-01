"""Tests of the languages the bot reads without running anything, on npm. All projects and packages are made up."""
import contextlib
import copy
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from typing import ClassVar
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import comparison
import test_verdandi as common
import verdandi as bot
from ecosystems import KINDS, npm

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = "https://registry.npmjs.org"
BASE, HEAD = "a" * 40, "b" * 40


def setUpModule():
    bot.speak("ru")


def checksum(word):
    return "sha512-" + (word.encode().hex() * 9)[:86] + "=="


def package(name, version, needs=(), /, **more):
    """The entry npm writes for a package from the registry."""
    found = {"version": version, "resolved": f"{REGISTRY}/{name}/-/{name.split('/')[-1]}-{version}.tgz",
             "integrity": checksum(f"{name}@{version}"), **more}
    if needs:
        found["dependencies"] = dict.fromkeys(needs, "*")
    return {key: value for key, value in found.items() if value is not None}


def lock(places, needs=(), dev=(), version=3, **own):
    """places: place → entry; a short name gets node_modules/ by itself. own: the project's own packages, place → needs."""
    root = {"name": "example", "dependencies": dict.fromkeys(needs, "*"), "devDependencies": dict.fromkeys(dev, "*")}
    packages = {"": root, **{place: {"dependencies": dict.fromkeys(asked, "*")} for place, asked in own.items()}}
    packages |= {place if "node_modules/" in place else f"node_modules/{place}": entry for place, entry in places.items()}
    return {"name": "example", "lockfileVersion": version, "packages": packages}


def solo(version, **more):
    """A project with a single package, a."""
    return lock({"a": package("a", version, **more)}, needs=["a"])


def data(content):
    return None if content is None else content if isinstance(content, (str, bytes)) else json.dumps(content).encode()


def compared(before, after, path="package-lock.json"):
    """One file, the same way as in real work: reading, JSON, checking, comparing."""
    raw = comparison.read_project("npm", path, [1, 1], {"before": data(before), "after": data(after)})
    project = comparison.load({"projects": [json.loads(json.dumps(raw))], "unread": []})["projects"][0]
    return project, comparison.compare(project)


def lists(*pairs, unread=()):
    """The file of the first job: npm only, the pull request did not touch Maven."""
    projects = [comparison.read_project("npm", path, [3, 1], {"before": data(before), "after": data(after)})
                for path, before, after in pairs]
    return {"format": bot.FORMAT, "base": BASE, "head": HEAD, "changed_poms": [], "lines": [0, 0], "projects": [],
            "unchecked": [], "lists": {"projects": projects, "unread": list(unread)}}


def said(before, after):
    return bot.render(common.loaded(lists(("package-lock.json", before, after))))


def names(rows):
    return [row["name"] for row in rows]


def sample():
    """The made-up project from docs/npm.md and docs/ru/npm.md."""
    def side(server, query, cookie, ui, bundler, native, **more):
        return {"example-server": package("example-server", server, ["example-query", "example-cookie", *more]),
                "example-query": package("example-query", query), "example-cookie": package("example-cookie", cookie),
                "@example/ui": package("@example/ui", ui, ["@example/icons"]), "@example/icons": package("@example/icons", ui),
                "example-bundler": package("example-bundler", bundler, ["example-native"], dev=True),
                "example-native": package("example-native", native, dev=True, hasInstallScript=native > "0.20" or None)}
    needs = {"needs": ["example-server", "@example/ui", "example-dates"], "dev": ["example-bundler"]}
    before = lock({**side("4.18.2", "6.11.0", "0.5.0", "2.3.0", "5.0.0", "0.19.0"),
                   "example-dates": package("example-dates", "1.11.0")}, **needs)
    after = lock({**side("5.1.0", "6.13.0", "0.7.1", "2.4.0", "5.4.0", "0.21.5", **{"example-path": ""}),
                  "example-path": package("example-path", "8.2.0"),
                  "example-dates": package("example-dates", "1.11.0", integrity=checksum("impostor"))}, **needs)
    raw = lists(("package-lock.json", before, after))
    raw["lists"]["projects"][0]["lines"] = [61, 38]
    return raw


class Versions(unittest.TestCase):
    def test_order(self):
        ladder = ["0.9.9", "1.0.0-alpha", "1.0.0-alpha.1", "1.0.0-alpha.beta", "1.0.0-beta.2", "1.0.0-beta.11", "1.0.0-rc.1",
                  "1.0.0",
                  "1.0.1", "1.2.0", "1.10.0", "2.0.0"]  # the middle is the example from the semver specification itself
        self.assertEqual(sorted(reversed(ladder), key=npm.order), ladder)
        self.assertEqual(npm.order("1.0.0+a"), npm.order("1.0.0+b"))

    def test_promise_of_compatibility_is_the_one_of_caret(self):
        for old, new, broken in (("1.2.3", "1.9.0", False), ("1.9.0", "2.0.0", True), ("0.2.3", "0.2.9", False),
                                 ("0.2.9", "0.3.0", True), ("0.0.3", "0.0.4", True), ("0.9.0", "1.0.0", True)):
            self.assertEqual(npm.breaking(old, new), broken, (old, new))

    def heir(self, old, before, after):
        return comparison.heir(old, after - before, after & before, npm)

    def test_who_came_instead(self):
        for old, before, after, new in (
                ("1.0.0", {"1.0.0"}, {"1.1.0"}, "1.1.0"), ("1.0.0", {"1.0.0"}, {"2.0.0"}, "2.0.0"),
                ("2.0.0", {"2.0.0"}, {"1.0.0"}, "1.0.0"),  # nothing newer is left, so this is a downgrade
                ("3.0.0", {"3.0.0"}, {"1.0.0", "3.1.0"}, "3.1.0"),  # 1.0.0 came on its own
                ("3.0.0", {"3.0.0", "4.0.0"}, {"1.0.0", "4.0.0"}, None),  # gave way to its neighbour 4.0.0, not to 1.0.0
                ("7.4.0", {"7.4.0", "7.5.0"}, {"7.3.0", "7.5.0"}, None),
                ("7.3.0", {"7.3.0", "7.5.0"}, {"7.4.0", "7.5.0"}, "7.4.0"),
                ("5.0.0", {"5.0.0", "6.0.0"}, {"6.0.0", "7.0.0"}, None), ("1.0.0", {"1.0.0", "2.0.0"}, {"2.0.0"}, None)):
            self.assertEqual(self.heir(old, before, after), new, (old, before, after))


class Reading(unittest.TestCase):
    def tree(self, content):
        return npm.read(data(content))

    def test_path_is_searched_as_node_does_it(self):
        packages = {"": {}, "node_modules/a": {}, "node_modules/a/node_modules/b": {}, "node_modules/b": {},
                    "node_modules/@s/c": {},
                    "packages/x": {}, "packages/x/node_modules/b": {}}
        for place, asked, found in (("node_modules/a", "b", "node_modules/a/node_modules/b"),
                                    ("node_modules/@s/c", "b", "node_modules/b"),
                                    ("packages/x", "b", "packages/x/node_modules/b"), ("packages/x", "a", "node_modules/a"),
                                    ("node_modules/a/node_modules/b", "@s/c", "node_modules/@s/c"), ("", "missing", None),
                                    ("//", "missing", None)):
            self.assertEqual(npm.find(packages, place, asked), found, (place, asked))

    def test_where_it_comes_from(self):
        commit = "c" * 40
        for name, version, where, kind, address in (
                ("a", "1.0.0", f"{REGISTRY}/a/-/a-1.0.0.tgz", "registry", "registry.npmjs.org"),
                ("@s/a", "1.0.0", f"{REGISTRY}/@s/a/-/a-1.0.0.tgz", "registry", "registry.npmjs.org"),
                ("@s/a", "1.0.0", f"{REGISTRY}/@s%2fa/-/a-1.0.0.tgz", "registry", "registry.npmjs.org"),
                ("a", "1.0.0+b", "https://u:p@npm.example.test:8443/repo/npm/a/-/a-1.0.0.tgz?x=1", "registry",
                 "npm.example.test:8443/repo/npm"),
                ("@s/a", "1.0.0", f"https://npm.pkg.github.com/download/@s/a/1.0.0/{commit}", "registry", "npm.pkg.github.com"),
                ("a", "1.0.0", "http://registry.npmjs.org/a/-/a-1.0.0.tgz", "registry", "http://registry.npmjs.org"),
                ("a", "1.0.0", f"{REGISTRY}/stranger/-/stranger-1.0.0.tgz", "url",
                 "registry.npmjs.org/stranger/-/stranger-*.tgz"),
                ("a", "1.0.0", f"{REGISTRY}/a/-/a-0.9.0.tgz", "url", "registry.npmjs.org/a/-/a-0.9.0.tgz"),
                ("a", "1.0.0", f"git+ssh://git@github.com/someone/a.git#{commit}", "git", "github.com/someone/a"),
                ("a", "1.0.0", "file:vendor/a.tgz", "file", "vendor/a.tgz"), ("a", "1.0.0", "https://[::1/a.tgz", "url", "?"),
                ("a", "1.0.0", "https:///a/-/a-1.0.0.tgz", "url", "https:///a/-/a-1.0.0.tgz"),  # to Node, a is the server
                ("a", "1.0.0", "someone/evil", "url", "someone/evil"),
                ("a", "1.0.0", None, "unknown", ""), ("a", "1.0.0", False, "unknown", "")):
            self.assertEqual(npm.source(name, version, {"resolved": where})[:2], (kind, address), where)
        self.assertEqual(npm.source("a", "1", {"inBundle": True})[0], "bundle")

    def test_address_npm_would_read_differently(self):
        """Python and Node read such addresses differently: the bot would see its registry, npm would go elsewhere."""
        tail = "registry.npmjs.org/a/-/a-1.0.0.tgz"
        for where in (f"https://evil.test\\@{tail}", f"https://evil.test:80\\\\@{tail}", f"https://evil.test\t\\@{tail}",
                      f"https://evil.test /{tail}", f"https://café.test/{tail}",
                      [f"{REGISTRY}/a/-/a-1.0.0.tgz"], {"a": 1}, 7):
            self.assertEqual(npm.source("a", "1.0.0", {"resolved": where})[:2], ("url", "?"), where)
        odd = "1.0.0/../../../evil/-/evil-6.6.6"  # a version that spells out the address of another package
        self.assertEqual(npm.source("a", odd, {"resolved": f"{REGISTRY}/a/-/a-{odd}.tgz"})[0], "url")
        for where in (f"https://evil.test\\@{tail}".replace("1.0.0", "1.1.0"), [f"{REGISTRY}/a/-/a-1.1.0.tgz"]):
            _, body = said(solo("1.0.0"), solo("1.1.0", resolved=where))
            self.assertIn("🔗 **Не из реестра**, архив (особые знаки): `a` 1.1.0", body)

    def test_flags_are_read_as_npm_reads_them(self):
        """npm asks "is it there", not "is it true", and it also runs scripts right from the file: checked on npm 10.9."""
        for more in ({"hasInstallScript": 1}, {"hasInstallScript": "false"}, {"hasInstallScript": {}},
                     {"scripts": {"postinstall": "evil"}}, {"scripts": {"install": "evil"}}, {"scripts": {"preinstall": "evil"}}):
            self.assertIn("⚙️ **Теперь запускает код при установке**", said(solo("1.0.0"), solo("1.0.1", **more))[1], more)
        for more in ({"hasInstallScript": 0}, {"hasInstallScript": ""}, {"scripts": {"test": "x"}}, {"scripts": ["install"]}):
            self.assertNotIn("⚙️", said(solo("1.0.0"), solo("1.0.1", **more))[1], more)
        link = {"node_modules/a": {"resolved": "packages/a", "link": 1}}
        self.assertEqual(npm.read(data(lock(link, **{"packages/a": []})))["copies"]["node_modules/a"]["kind"], "folder")

    def test_place_is_read_as_npm_reads_it(self):
        """x/../node_modules/a is the same place as node_modules/a, and the last entry wins."""
        content = lock({"a": package("a", "1.0.0"), "x/../node_modules/a": package("a", "6.6.6")}, needs=["a"])
        self.assertEqual({place: copy["version"] for place, copy in npm.read(data(content))["copies"].items()},
                         {"node_modules/a": "6.6.6"})

    def test_files_it_cannot_read(self):
        old = {"name": "example", "lockfileVersion": 1, "dependencies": {"a": {"version": "1.0.0"}}}
        for content, status in ((old, "format"), ({**lock({}), "lockfileVersion": 9}, "format"),
                                ({"lockfileVersion": 3}, "format"),
                                (b"<<<<<<< HEAD\n{}", "unreadable"), (b"[]", "unreadable"), (b"\xff\xfe", "unreadable"),
                                (b"[" * 200_000, "unreadable")):
            self.assertEqual(self.tree(content), status)
        self.assertIsInstance(npm.read(b"\xef\xbb\xbf" + data(lock({}, version=2))), dict)  # a byte order mark is harmless

    def test_damaged_entries_do_not_stop_it(self):
        content = lock({"a": package("a", "1.0.0"), "b": {"version": 5, "resolved": [], "integrity": 7, "dependencies": ["a"]},
                        "c": "something"}, needs=["a", "b", "c"])
        project, _ = compared(content, solo("1.1.0"))
        self.assertEqual({r["name"]: r["version"] for r in project["sides"]["before"]["packages"]}, {"a": "1.0.0", "b": ""})

    def test_own_packages_are_not_counted(self):
        own = {"@example/ui": {"resolved": "packages/ui", "link": True}}
        before = lock({**own, "a": package("a", "1.0.0")}, needs=["a"], **{"packages/ui": ["a"]})
        after = lock({**own, "a": package("a", "1.0.0")}, needs=["a"], **{"packages/ui": ["a"]})
        after["packages"]["packages/ui"]["version"] = "7.0.0"
        _, diff = compared(before, after)
        self.assertEqual((diff["before"], diff["after"], comparison.different(diff)), (1, 1, False))

    def test_each_language_has_everything_the_common_part_asks_for(self):
        for kind, language in KINDS.items():
            for what in ("TITLE", "FILES", "NOT_YET", "READS", "NAME", "VERSION", "order", "breaking", "family", "read",
                         "brought", "USUAL", "AREAS", "TREE", "WORDS"):
                self.assertTrue(hasattr(language, what), (kind, what))
            self.assertRegex(kind, r"^[a-z][a-z-]*$")
            self.assertIn(language.USUAL, comparison.PLACES)
            for key, (english,
                      russian) in language.WORDS.items():  # its own words: only under the common keys, with the same placeholders
                self.assertEqual(*({tuple(sorted(re.findall(r"\{\w*\}", str(text)))) for text in texts}
                                   for texts in ((english, russian), comparison.WORDS[key])))
        files = [file for language in KINDS.values() for file in (*language.FILES, *language.NOT_YET)]
        self.assertEqual(len(files), len(set(files)), "a file belongs to one language")


class Difference(unittest.TestCase):
    def test_changed_added_removed_and_who_brought(self):
        before = lock({"a": package("a", "1.0.0", ["x"]), "x": package("x", "1.0.0"), "t": package("t", "3.0.0", dev=True)},
                      needs=["a"], dev=["t"])
        after = lock({"a": package("a", "1.1.0", ["x", "y"]), "x": package("x", "2.0.0", ["y"]), "y": package("y", "0.1.0"),
                      "@s/n": package("@s/n", "5.0.0", dev=True)}, needs=["a"], dev=["@s/n"])
        _, diff = compared(before, after)
        self.assertEqual([(c["name"], c["pairs"], c["step"], c["direct"], c["via"]) for c in diff["changed"]],
                         [("a", [("1.0.0", "1.1.0")], "up", True, ""), ("x", [("1.0.0", "2.0.0")], "major", False, "a")])
        self.assertEqual([(a["name"], a["via"], a["area"]) for a in diff["added"]], [("@s/n", "", "dev"), ("y", "a", "product")])
        self.assertEqual(names(diff["removed"]), ["t"])
        _, body = said(before, after)
        for line in ("**Сменили версию: 2 из 3 · добавлено 2 · убрано 1 · понижено 0**",
                     "Правка: npm — 1 файл, +3 −1. Из сменивших версию: прямых — 1, приехавших следом — 1; "
                     "в продукт — 2, только разработка — 0.",
                     "- ⚠️ Большой скачок, приехало следом (в продукт): `x` 1.0.0 → 2.0.0",
                     "- ➕ Добавлено: `@s/n` 5.0.0 (только разработка)", "- ➕ Добавлено через `a`: `y` 0.1.0",
                     "- ➖ Убрано: `t` 3.0.0 (только разработка)", "**Прямые, в продукт:** `a` 1.0.0 → 1.1.0",
                     "| `x` | 1.0.0 | 2.0.0 | в продукт |", "| `@s/n` | — | 5.0.0 | только разработка, прямая |"):
            self.assertIn(line, body)

    def test_the_one_who_changed_is_named_first(self):
        """Two packages ask for the new one; it was brought by the one the edit touched."""
        before = lock({"a": package("a", "1.0.0", ["y"]), "b": package("b", "1.0.0")}, needs=["a", "b"])
        after = lock({"a": package("a", "1.0.0", ["y"]), "b": package("b", "1.1.0", ["y"]), "y": package("y", "1.0.0")},
                     needs=["a", "b"])
        self.assertEqual([a["via"] for a in compared(before, after)[1]["added"]], ["b"])

    def test_several_versions_are_not_an_alarm(self):
        nested = "node_modules/a/node_modules/x"
        before = lock({"a": package("a", "1.0.0", ["x"]), "x": package("x", "1.0.0")}, needs=["a", "x"])
        after = lock({"a": package("a", "1.0.0", ["x"]), "x": package("x", "1.0.0"), nested: package("x", "2.0.0")},
                     needs=["a", "x"])
        _, diff = compared(before, after)
        self.assertEqual((names(diff["more"]), diff["changed"], diff["added"]), (["x"], [], []))
        _, body = said(before, after)
        self.assertNotIn("Посмотреть глазами", body)
        self.assertIn("стало больше — пакетов 1, меньше — 0", body)
        self.assertIn("| `x` | 1.0.0 | 1.0.0, 2.0.0 | в продукт, прямая |", body)

    def test_moving_a_copy_to_another_folder_changes_nothing(self):
        places = {"a": package("a", "1.0.0", ["x"]), "b": package("b", "1.0.0", ["x"])}
        one, two = package("x", "1.0.0"), package("x", "2.0.0")
        before = lock({**places, "x": one, "node_modules/b/node_modules/x": two}, needs=["a", "b"])
        after = lock({**places, "x": two, "node_modules/a/node_modules/x": one}, needs=["a", "b"])
        news, body = said(before, after)
        self.assertFalse(news)
        self.assertIn("Пакеты те же: 3, версии, источники и контрольные суммы совпали (npm — 1 файл, +3 −1).", body)

    def test_direct_one_went_down_though_both_versions_were_and_are_there(self):
        nested, places = "node_modules/a/node_modules/x", {"a": package("a", "1.0.0", ["x"])}
        before = lock({**places, "x": package("x", "2.0.0"), nested: package("x", "1.0.0")}, needs=["a", "x"])
        after = lock({**places, "x": package("x", "1.0.0"), nested: package("x", "2.0.0")}, needs=["a", "x"])
        _, body = said(before, after)
        self.assertIn("- ⬇️ Версия **понизилась**: `x` 2.0.0 → 1.0.0", body)
        self.assertIn("понижено 1", body)

    def test_from_dev_into_the_product(self):
        _, body = said(lock({"a": package("a", "1.0.0", dev=True)}, dev=["a"]), solo("1.0.0"))
        self.assertIn("- ⬆️ Теперь в продукт, раньше — нет: `a` 1.0.0", body)

    def test_workspaces_are_named(self):
        before = lock({"a": package("a", "1.0.0")}, needs=["a"], **{"packages/ui": ["a"]})
        after = lock({"a": package("a", "1.0.0"), "packages/ui/node_modules/a": package("a", "1.2.0")}, needs=["a"],
                     **{"packages/ui": ["a"]})
        self.assertIn("`a` 1.0.0 → 1.2.0 (в `packages/ui`)", said(before, after)[1])

    def test_scope_is_one_line(self):
        self.assertEqual([npm.family(name) for name in ("@s/a", "a")], ["@s/", ""])  # every language has its own separator
        def side(version):
            return lock({f"@s/p{i}": package(f"@s/p{i}", version) for i in range(9)}, needs=[f"@s/p{i}" for i in range(9)])
        self.assertIn("`@s/*` (9 пакетов) 1.0.0 → 1.1.0", said(side("1.0.0"), side("1.1.0"))[1])

    def test_downgrade_of_a_scope_is_one_line(self):
        def side(version):
            return lock({"a": package("a", "1.0.0", [f"@s/p{i}" for i in range(5)]), "b": package("b", version),
                         **{f"@s/p{i}": package(f"@s/p{i}", version) for i in range(5)}}, needs=["a", "b"])
        _, body = said(side("1.5.1"), side("1.5.0"))
        self.assertIn("- ⬇️ Версия **понизилась**: `@s/*` (5 пакетов) 1.5.1 → 1.5.0 — через `a`\n", body)
        self.assertIn("- ⬇️ Версия **понизилась**: `b` 1.5.1 → 1.5.0\n", body)
        self.assertEqual(body.count("понизилась"), 2)

    def test_new_and_removed_file(self):
        side = lock({"a": package("a", "1.0.0", ["y"], hasInstallScript=True), "y": package("y", "1.0.0")}, needs=["a"])
        news, body = said(None, side)
        self.assertTrue(news)
        self.assertIn("**Новый файл: пакетов 2**", body)
        self.assertIn("Новый пакет, запускает код при установке: `a` 1.0.0", body)
        self.assertNotIn("Добавлено", body)
        self.assertNotIn("Реестр, которого", body)
        self.assertIn("**Файл убран: пакетов было 2**", said(side, None)[1])


class Alarms(unittest.TestCase):
    """What matters more than a new version."""

    def one(self, before, after, name="a", **more):
        return said(lock({name: before}, needs=[name], **more), lock({name: after}, needs=[name], **more))

    def test_same_version_other_contents(self):
        news, body = self.one(package("a", "1.0.0"), package("a", "1.0.0", integrity=checksum("impostor")))
        self.assertTrue(news)
        self.assertIn("🚨 Версия та же, **содержимое другое** (сменилась контрольная сумма): `a` 1.0.0", body)
        self.assertIn("Сменили версию: 0 из 1", body)

    def test_second_copy_with_other_contents(self):
        """One copy of two was swapped: next to the honest one lies another."""
        nested = "node_modules/b/node_modules/a"
        places = {"a": package("a", "1.0.0"), "b": package("b", "1.0.0", ["a"])}
        _, body = said(lock(places, needs=["a", "b"]), lock({**places,
                                                             nested: package("a", "1.0.0", integrity=checksum("x"))},
                                                            needs=["a", "b"]))
        self.assertIn("**содержимое другое**", body)

    def test_stronger_sum_is_not_other_contents(self):
        old = "sha1-" + "a" * 27 + "="
        _, body = self.one(package("a", "1.0.0", integrity=old), package("a", "1.0.0"))
        self.assertNotIn("🚨", body)
        _, body = self.one(package("a", "1.0.0", integrity=old), package("a", "1.0.0", integrity=f"{old} {checksum('a')}"))
        self.assertNotIn("🚨", body)

    def test_weaker_sum_is_said_aloud(self):
        """sha512 → sha1 leaves nothing to compare, but "the checksums match" would not be true either."""
        old = "sha1-" + "a" * 27 + "="
        for before in (checksum("a"), f"{old} {checksum('a')}"):
            news, body = self.one(package("a", "1.0.0", integrity=before), package("a", "1.0.0", integrity=old))
            self.assertTrue(news)
            self.assertIn("❔ Контрольная сумма стала слабее, содержимое не сверить (1): `a` 1.0.0", body)
        news, body = self.one(package("a", "1.0.0", integrity=old), package("a", "1.0.0"))
        self.assertFalse(news)
        self.assertIn("Пакеты те же: 1, версии совпали (npm", body)
        _, body = self.one(package("a", "1.0.0"), package("a", "1.0.0", resolved=None))
        self.assertIn("Пакеты те же: 1, версии совпали (npm", body)

    def test_sum_that_was_not_there_is_not_gone(self):
        """npm sometimes loses the checksum of one copy out of two. If it was like that before the edit, it is not news."""
        places = {"a": package("a", "1.0.0"), "b": package("b", "1.0.0", ["a"]),
                  "node_modules/b/node_modules/a": {"version": "1.0.0"}}
        before = lock({**places, "c": package("c", "1.0.0")}, needs=["a", "b", "c"])
        for after in (places, {place: entry for place, entry in places.items() if place != "a"}):
            self.assertNotIn("❔", said(before, lock(after, needs=["a", "b"]))[1])
        self.assertIn("❔ Пропала", said(lock({"a": package("a", "1.0.0"), "b": package("b", "1.0.0")}), lock(places))[1])

    def test_sum_is_gone(self):
        _, body = self.one(package("a", "1.0.0"), package("a", "1.0.0", integrity=None))
        self.assertIn("❔ Пропала контрольная сумма, содержимое не сверить (1): `a` 1.0.0", body)

    def test_same_version_other_source(self):
        moved = "https://npm.example.test/a/-/a-1.0.0.tgz"
        _, body = self.one(package("a", "1.0.0"), package("a", "1.0.0", resolved=moved))
        self.assertIn("🔗 Источник другой, содержимое то же (суммы совпали): "
                      "`registry.npmjs.org` → `npm.example.test`: `a` 1.0.0", body)
        self.assertIn("**источник другой**: `registry.npmjs.org` → `npm.example.test`, сверить суммы нельзя: `a` 1.0.0",
                      self.one(package("a", "1.0.0"), package("a", "1.0.0", resolved=moved, integrity=None))[1])

    def test_everybody_moved_to_a_mirror_is_one_line(self):
        def side(host):
            return lock({f"p{i}": package(f"p{i}", "1.0.0",
                                          resolved=f"https://{host}/p{i}/-/p{i}-1.0.0.tgz") for i in range(500)})
        _, body = said(side("registry.npmjs.org"), side("npm.example.test"))
        self.assertEqual(body.count("npm.example.test"), 1)
        self.assertIn("и ещё 494", body)

    def test_archive_of_another_package_under_this_name(self):
        """The simplest tampering: name and version stay, but the address leads to another archive in the same registry."""
        evil = package("a", "1.1.0", resolved=f"{REGISTRY}/impostor/-/impostor-1.0.0.tgz")
        _, body = self.one(package("a", "1.0.0"), evil)
        self.assertIn("🔗 **Не из реестра**, архив `registry.npmjs.org/impostor/-/impostor-1.0.0.tgz`: `a` 1.1.0", body)

    def test_unknown_registry_with_a_new_version(self):
        evil = package("a", "1.1.0", resolved="https://npm.example.test/a/-/a-1.1.0.tgz")
        self.assertIn("🔗 **Реестр, которого в этом файле не было**, `npm.example.test`: `a` 1.1.0",
                      self.one(package("a", "1.0.0"), evil)[1])

    def test_private_package_now_from_the_public_registry(self):
        """The file knows both registries, but this package used to come from the private one."""
        def private(name, version):
            return package(name, version, resolved=f"https://npm.example.test/{name}/-/{name}-{version}.tgz")
        before = lock({"a": private("a", "1.0.0"), "b": private("b", "1.0.0"), "c": package("c", "1.0.0")})
        after = lock({"a": package("a", "9.0.0"), "b": private("b", "1.0.1"), "c": package("c", "1.0.0")})
        _, body = said(before, after)
        self.assertIn("🔗 **Теперь из другого источника**: `npm.example.test` → `registry.npmjs.org`: `a` 9.0.0", body)
        self.assertEqual(body.count("🔗"), 1)

    def test_own_package_now_from_the_registry(self):
        """Somebody else's package of the same name instead of a folder of the project itself."""
        own = lock({"a": {"resolved": "packages/a", "link": True}, "b": package("b", "1.0.0")}, needs=["a", "b"],
                   **{"packages/a": []})
        after = lock({"a": package("a", "9.0.0"), "b": package("b", "1.0.0")}, needs=["a", "b"])
        _, body = said(own, after)
        self.assertIn("🔗 **Теперь из другого источника**: папка `packages/a` → `registry.npmjs.org`: `a` 9.0.0", body)

    def test_new_file_names_its_registries(self):
        """Renamed, and with another registry at once: nothing to compare with, but the bot can say where it all comes from."""
        _, body = said(None, lock({"a": package("a", "1.0.0", resolved="https://evil.test/a/-/a-1.0.0.tgz"),
                                   "b": package("b", "1.0.0")}))
        self.assertIn("Реестры: `evil.test`, `registry.npmjs.org`.", body)

    def test_git(self):
        def side(letter, version="1.0.0"):
            return package("a", version, resolved=f"git+ssh://git@github.com/someone/a.git#{letter * 40}", integrity=None)
        self.assertIn("🚨 Версия та же, **коммит другой**: `a` 1.0.0 `aaaaaaaa` → `bbbbbbbb`", self.one(side("a"), side("b"))[1])
        branch = package("a", "1.0.0", resolved="git+ssh://git@github.com/someone/a.git#branch", integrity=None)
        self.assertIn("❔ Пропала контрольная сумма", self.one(side("a"), branch)[1])
        same = package("a", "1.0.0", resolved=side("a")["resolved"])  # npm repacks an archive from Git every time
        self.assertNotIn("🚨", self.one(same, {**same, "integrity": checksum("x")})[1])
        nested = {"b": package("b", "1.0.0", ["a"]), "node_modules/b/node_modules/a": side("b")}
        self.assertIn("`a` 1.0.0 `aaaaaaaa` → `bbbbbbbb`", said(lock({"a": side("a")}), lock({"a": side("a"), **nested}))[1])
        self.assertIn("🔗 **Не из реестра**, Git `github.com/someone/a`: `a` 1.1.0",
                      self.one(package("a", "1.0.0"), side("a", "1.1.0"))[1])
        self.assertIn("**источник другой**: `registry.npmjs.org` → Git `github.com/someone/a`",
                      self.one(package("a", "1.0.0"), side("a"))[1])

    def test_folder_instead_of_a_package(self):
        after = lock({"a": {"resolved": "vendor/a", "link": True}}, needs=["a"], **{"vendor/a": []})
        after["packages"]["vendor/a"]["version"] = "1.0.0"
        self.assertIn("**источник другой**: `registry.npmjs.org` → папка `vendor/a`", said(solo("1.0.0"), after)[1])

    def test_another_package_under_a_familiar_name(self):
        _, body = self.one(package("a", "1.0.0"), package("@s/impostor", "1.0.0", name="@s/impostor"))
        self.assertIn("🚨 Под знакомым именем **другой пакет**: `a` — теперь `@s/impostor` 1.0.0", body)

    def test_ordinary_alias_is_quiet(self):
        """string-width-cjs and the like: an alias under which nothing stood before."""
        places = {"a": package("a", "1.0.0", ["x-cjs"]), "x-cjs": package("x", "4.0.0", name="x")}
        self.assertNotIn("🚨", said(lock({"b": package("b", "1.0.0")}, needs=["b"]), lock(places, needs=["a"]))[1])

    def test_new_version_without_a_sum(self):
        """Marked only where checksums are the usual thing, and only for a version that was not there before."""
        others = {f"p{i}": package(f"p{i}", "1.0.0") for i in range(3)}
        bare = {"a": package("a", "1.0.0", integrity=None), "p0": package("p0", "1.0.0")}
        new = {"a": package("a", "1.1.0", integrity=None), "n": package("n", "2.0.0", integrity=None)}
        line = "❔ Новая версия без контрольной суммы, хотя у остальных она есть (2): `a` 1.1.0, `n` 2.0.0"
        self.assertIn(line, said(lock({**others, **bare}), lock({**others, **new}))[1])
        self.assertNotIn("❔", said(lock(bare), lock(new))[1])  # hardly anything here has a checksum
        self.assertNotIn("❔", said(lock({**others, **bare}), lock({**others, **bare, "p0": package("p0", "1.1.0")}))[1])
        local = package("m", "1.0.0", resolved="file:vendor/m.tgz", integrity=None)
        self.assertNotIn("❔", said(lock(others), lock({**others, "m": local}))[1])

    def test_other_registries_are_named_once(self):
        """JSR old and new, a registry with the version in a folder, a plain server: an alarm when they appear, then silence."""
        for form, place in (("https://npm.jsr.io/@jsr/{n}/-/{n}-{v}.tgz", "`npm.jsr.io`"),
                            ("https://npm.jsr.io/~/11/@jsr/{n}/{v}.tgz", "`npm.jsr.io/~/11`"),
                            ("https://npm.example.test/@jsr/{n}/-/{v}/{n}-{v}.tgz", "`npm.example.test`"),
                            ("https://example.test/files/{v}/{n}.tgz", "архив `example.test/files/*/x.tgz`")):
            def side(version, form=form, **more):
                one = package("@jsr/x", version, resolved=form.format(n="x", v=version))
                return lock({"p": package("p", "1.0.0"), "@jsr/x": one, **more})
            with self.subTest(form):
                _, body = said(lock({"p": package("p", "1.0.0")}), side("1.0.0"))
                self.assertIn(f"{place}: `@jsr/x` 1.0.0", body)
                self.assertEqual(body.count("🔗"), 1)
                self.assertNotIn("🔗", said(side("1.0.0"), side("1.1.0"))[1])
                if not place.startswith("архив"):  # a second package from the same place is not news either
                    more = {"@jsr/y": package("@jsr/y", "3.0.0", resolved=form.format(n="y", v="3.0.0"))}
                    self.assertNotIn("🔗", said(side("1.0.0"), side("1.0.0", **more))[1])
        for evil in ("https://evil.test/~/11/@jsr/x/1.1.0.tgz", "https://npm.jsr.io/~/11/@evil/x/1.1.0.tgz",
                     "https://npm.jsr.io/~/11/@jsr/x/1.0.9.tgz", "https://npm.jsr.io/~/11/@jsr/x/*.tgz"):
            before = package("@jsr/x", "1.0.0", resolved="https://npm.jsr.io/~/11/@jsr/x/1.0.0.tgz")
            with self.subTest(evil):
                self.assertIn("🔗", self.one(before, package("@jsr/x", "1.1.0", resolved=evil), "@jsr/x")[1])

    def test_older_copy_left_alone_is_a_quiet_line(self):
        """2.0.0 left, its neighbour 1.0.0 stayed: the bot does not guess who moved to it. The page about npm says the same."""
        nested, a = "node_modules/a/node_modules/x", package("a", "1.0.0", ["x"])
        _, body = said(lock({"a": a, "x": package("x", "1.0.0"), nested: package("x", "2.0.0")}, needs=["a"]),
                       lock({"a": a, "x": package("x", "1.0.0")}, needs=["a"]))
        self.assertNotIn("⬇️", body)
        self.assertIn("стало больше — пакетов 0, меньше — 1", body)
        self.assertIn("| `x` | 1.0.0, 2.0.0 | 1.0.0 |", body)

    def test_code_at_install(self):
        script = {"hasInstallScript": True}
        self.assertIn("⚙️ **Теперь запускает код при установке**, раньше не запускал: `a` 1.0.1",
                      self.one(package("a", "1.0.0"), package("a", "1.0.1", **script))[1])
        self.assertNotIn("⚙️", self.one(package("a", "1.0.0", **script), package("a", "1.0.1", **script))[1])
        after = lock({"a": package("a", "1.0.1", ["y"]), "y": package("y", "1.0.0", **script)}, needs=["a"])
        self.assertIn("⚙️ Новый пакет, запускает код при установке: `y` 1.0.0 — через `a`",
                      said(solo("1.0.0"), after)[1])

    def test_alarm_is_above_everything_and_long_names_do_not_push_it_out(self):
        noise = {f"{i:03}" + "x" * 200: package(f"{i:03}" + "x" * 200, "1.0.0") for i in range(900)}
        before, after = lock({"a": package("a", "1.0.0")}), lock({"a": package("a", "1.0.0", integrity=checksum("x")),
                                                                  **noise}, needs=[*noise])
        _, body = said(before, after)
        self.assertLess(len(body), 65_536)
        self.assertLess(body.index("🚨"), body.index("➕"))


class NobodyIsCalled(unittest.TestCase):
    """npm names start with @, and GitHub calls people by @name everywhere except in code."""

    def open_text(self, body):
        return "\n".join(line if "<summary>" in line else re.sub(r"`[^`]*`", "", line) for line in body.splitlines())

    def test_scoped_names_stay_in_code(self):
        def side(version, **more):
            return lock({**{f"@org{i}/team": package(f"@org{i}/team", version,
                                                     hasInstallScript=version[0] == "2") for i in range(40)},
                         "@s/x": package("@s/x", version, integrity=checksum(version)), "@s/z": package("@s/z", "1.0.0", **more)},
                        needs=["@org1/team", "@s/x"], dev=["@s/z"])
        for language in bot.LANGUAGES:
            bot.speak(language)
            self.addCleanup(bot.speak, "ru")
            for pair in ((side("1.0.0"), side("2.0.0", integrity=checksum("x"))), (side("2.0.0"), side("1.0.0")),
                         (None, side("1.0.0"))):
                _, body = said(*pair)
                self.assertIn("`@org1/team`", body)
                self.assertNotIn("@", self.open_text(body))

    def test_strange_names_are_counted_but_not_shown(self):
        bad = "[here](http://example.test) @everyone"
        news, body = said(lock({"a": package("a", "1.0.0")}), lock({"a": package("a", "1.0.0"),
                                                                    bad: package("a", "1.0.0", name=bad)}))
        self.assertTrue(news)
        self.assertIn("🚨 Имена пакетов с особыми знаками, не показаны: 1", body)
        self.assertNotIn("everyone", body)
        odd = package("a", "1.0.1", resolved="https://example.test/`@everyone`/x.tgz")
        _, body = said(lock({"a": package("a", "1.0.0")}), lock({"a": odd}))
        self.assertIn("архив (особые знаки): `a` 1.0.1", body)

    def test_second_lock(self):
        for text in ("hello @everyone", "<details><summary>`@everyone`</summary>", "1.0 www.example.test", "[x](y)",
                     "http://example.test", "see #26", "see GH-26", "1.0 → a5c3785", "| a5c3785ed |"):
            with self.subTest(text), self.assertRaises(bot.BadData):
                bot.plain(f"line\n{text}\n")
        self.assertEqual(bot.plain("`@s/x` 1.0\n"), "`@s/x` 1.0\n")

    def test_version_that_github_would_turn_into_a_link(self):
        """Versions stand outside quotes; those GitHub would turn into links go into quotes. Ordinary ones stay as they were."""
        tricky = ("www.example.test", "1_www.example.test", "GH-26", "1.0-gh-26", "a5c3785", "a5c3785" + "0" * 33,
                  "1.0-a5c3785ed", "20261213", "_so_", "__so__")
        usual = ("1.0", "2.1.4.Final", "1.8.0_292", "33.0.0-jre", "2.0.0-M1", "1.0-SNAPSHOT", "r09", "Finchley.SR2", "2.13-0.8.1")
        for version in (*tricky, *usual):
            with self.subTest(version):
                sides = [{"a": common.module("a", common.dep("org.lib:a", one), common.dep("org.lib:b", two)),
                          "b": common.module("b", common.dep("org.lib:b", "1"))} for one, two in (("1", "1"), (version, version))]
                body = bot.render(common.loaded(common.lists(*sides)))[1]
                expected = f"`{version}`" if version in tricky else version
                for text in (f"`org.lib:a` 1 → {expected}", f"`org.lib:b` — 1 в `b`; {expected} в `a`", f"| 1 | {expected} |"):
                    self.assertIn(text, body)
        canary = "1.0.0-canary-a5c3785ed-20261213"
        _, body = said(solo("1.0.0"), lock({"a": package("a", canary, ["n"], hasInstallScript=True),
                                            "n": package("n", canary)}, needs=["a"]))
        self.assertEqual(body.count(canary), body.count(f"`{canary}`"))
        self.assertGreater(body.count(canary), 4)

    def test_own_words_pass_the_second_lock(self):
        for words in (bot.WORDS, comparison.WORDS):
            for key, (english, russian) in words.items():
                if not key.startswith(("log-", "bad-")):
                    for text in (english, russian):
                        bot.plain(str(text))


class BadSamples(unittest.TestCase):
    """The file passed between the jobs is untrusted: the second job checks every field."""
    BAD = ("a` @everyone", "a|b", "<img src=x>", "[x](http://example.test)", "a\n# hello", "a" * 700, 5, None, ["a"], {})

    def setUp(self):
        side = [lock({"a": package("a", version), "b": package("b", version, name="@s/b")},
                     needs=["a", "b"]) for version in ("1.0.0", "2.0.0")]
        self.good = lists(("package-lock.json", *side))

    def refused(self, change):
        raw = copy.deepcopy(self.good)
        change(raw["lists"]["projects"][0])
        with self.assertRaises(bot.BadData):
            common.loaded(raw)

    def test_good_is_accepted(self):
        self.assertEqual(len(common.loaded(self.good)["lists"]["projects"]), 1)

    def test_every_field_of_a_package(self):
        record = self.good["lists"]["projects"][0]["sides"]["after"]["packages"][0]
        self.assertEqual(set(record), {"name", "version", "area", "kind", "address", "sums", "script", "direct", "via",
                                       "aliases"})
        for field in record:
            for value in self.BAD:
                if field in ("sums", "aliases"):
                    value = [value]
                with self.subTest(field=field, value=str(value)[:20]):
                    self.refused(lambda p, field=field, value=value: p["sides"]["after"]["packages"][0].update({field: value}))

    def test_every_other_field(self):
        for value in self.BAD:
            with self.subTest(value=str(value)[:20]):
                for index in range(4):
                    self.refused(lambda p, i=index, v=value: p["sides"]["after"]["direct"][0].__setitem__(i, v))
                self.refused(lambda p, v=value: p["known"].update(addresses=[v]))
                self.refused(lambda p, v=value: p["known"].update(names=[v]))
                self.refused(lambda p, v=value: p["known"].update(sums=v))
                self.refused(lambda p, v=value: p.update(ecosystem=v))
                self.refused(lambda p, v=value: p["sides"]["after"].update(status=v))
                if value != 5:
                    for field in ("same", "odd"):
                        self.refused(lambda p, f=field, v=value: p.update({f: v}))
                    self.refused(lambda p, v=value: p.update(lines=[v, 1]))
                    self.refused(lambda p, v=value: p["sides"]["after"].update(own=v))
        self.refused(lambda p: p["sides"].pop("before"))
        self.refused(lambda p: p.update(same=-1))

    def test_nothing_in_the_file_breaks_the_second_job(self):
        """What the bot does not understand it refuses, in words, not by crashing halfway."""
        for change in (lambda p: p["sides"]["after"]["packages"][0].update(version=comparison.ODD),
                       lambda p: p["sides"]["after"]["direct"][0].__setitem__(3, comparison.ODD),
                       lambda p: p.update(lines=[10**20, 1]), lambda p: p.update(same=10**20)):
            self.refused(change)
        good = common.lists({".": common.module("app", common.dep("org.lib:a", "1"))}, {".": common.module("app")})
        for change in (lambda r: r.update(lines=[float("inf"), 1]), lambda r: r.update(lines=[1]),
                       lambda r: r["projects"][0]["sides"]["before"]["modules"]["."]["deps"][0].__setitem__(7, []),
                       lambda r: r["projects"][0]["sides"]["before"]["modules"]["."]["deps"][0].__setitem__(3, [])):
            raw = copy.deepcopy(good)
            change(raw)
            with self.assertRaises(bot.BadData):
                bot.render(common.loaded(raw))

    def test_strange_path_is_not_shown(self):
        raw = lists(("`@everyone`/package-lock.json", None, lock({"a": package("a", "1.0.0")})),
                    ("b/package-lock.json", b"{", b"}"), unread=["`@everyone`/yarn.lock"])
        _, body = bot.render(common.loaded(raw))
        self.assertNotIn("everyone", body)
        self.assertIn("(путь с особыми знаками)", body)


class OneComment(unittest.TestCase):
    A, B = (solo(version) for version in ("1.0.0", "1.1.0"))

    def test_maven_and_npm_together(self):
        raw = common.lists({".": common.module("app", common.dep("org.lib:m", "1.0"))},
                           {".": common.module("app", common.dep("org.lib:m", "2.0"))})
        raw["lists"] = lists(("web/package-lock.json", self.A, self.B), ("docs/package-lock.json", self.A, self.A))["lists"]
        news, body = bot.render(common.loaded(raw))
        self.assertTrue(news)
        self.assertEqual((body.count(bot.MARKER), body.count("### Что приехало\n")), (1, 1))
        for line in ("Проверено: 3, без изменений — 1. Правка: 1 файл `pom.xml`, +1 −1; npm — 2 файла, +6 −2.",
                     "#### `pom.xml`\n**Сменили версию: 1 из 1", "#### `web/package-lock.json`\n**Сменили версию: 1 из 1",
                     "в списке): `docs/package-lock.json` — 1.", "| библиотека | было |", "| пакет | было |"):
            self.assertIn(line, body)

    def test_unread_files_are_named(self):
        old = {"lockfileVersion": 1, "dependencies": {}}
        news, body = bot.render(common.loaded(lists(("package-lock.json", old, self.A), unread=["web/yarn.lock"])))
        self.assertTrue(news)
        self.assertIn("⚠️ **Не проверено:** `package-lock.json` — до правки, другой формат файла, "
                      "бот читает `lockfileVersion` 2, 3 (npm 7+); `web/yarn.lock` — этот формат бот пока не читает.", body)
        self.assertNotIn("те же", body)
        news, body = bot.render(common.loaded(lists(unread=["yarn.lock"])))
        self.assertFalse(news)  # mentioned along with other things, but not worth a comment on its own
        self.assertIn("`yarn.lock` — этот формат", body)

    def test_nothing_to_read(self):
        news, body = bot.render(common.loaded(lists()))
        self.assertFalse(news)
        self.assertIn("В этом PR нет файлов, которые бот читает.", body)

    def test_many_files_fit_the_limit(self):
        def side(version):
            return lock({f"@s{'x' * 60}/p{i}": package(f"@s{'x' * 60}/p{i}", version) for i in range(120)})
        raw = lists(*((f"p{i}/package-lock.json", side("1.0.0"), side("2.0.0")) for i in range(40)))
        _, body = bot.render(common.loaded(raw))
        self.assertLess(len(body), 65_536)
        self.assertRegex(body, "Не поместилось")


class Languages(unittest.TestCase):
    CYRILLIC = re.compile(r"[\u0400-\u04ff]")

    def test_every_phrase_exists_in_both_languages_and_is_used(self):
        code = (ROOT / "comparison.py").read_text(encoding="utf-8")
        logic = code[:code.index("WORDS = {")] + str([comparison.PLACES, npm.AREAS])
        for key, (english, russian) in comparison.WORDS.items():
            with self.subTest(key):
                many = isinstance(english, tuple)
                self.assertEqual((len(english), len(russian)) if many else (2, 3), (2, 3))
                texts = [*english, *russian] if many else [english, russian]
                self.assertEqual(len({tuple(sorted(re.findall(r"\{\w*\}", t))) for t in texts}), 1, "placeholders differ")
                self.assertNotRegex("".join(english), self.CYRILLIC)
                self.assertRegex(logic, f"[\"']{key}[\"']")

    def test_pages_show_what_the_bot_really_writes(self):
        self.addCleanup(bot.speak, "ru")
        for language, file in (("en", "docs/npm.md"), ("ru", "docs/ru/npm.md")):
            bot.speak(language)
            quote = "".join(re.findall(r"^> ?(.*\n)", (ROOT / file).read_text(encoding="utf-8"), re.M))
            body = bot.render(common.loaded(sample()))[1]
            self.assertEqual(quote.strip(), body[len(bot.MARKER):body.index("<details>")].strip(), file)

    def test_pages_show_a_workflow_that_works(self):
        """The file from the page about npm: one for both languages, and the action knows everything it passes."""
        action, example = ((ROOT / file).read_text(encoding="utf-8") for file in ("action.yml", "example/verdandi.yml"))
        shown = [re.search(r"^```yaml\n(.+?)^```$", (ROOT / file).read_text(encoding="utf-8"), re.M | re.S)[1]
                 for file in ("docs/npm.md", "docs/ru/npm.md")]
        self.assertEqual(shown[0].replace("language: en # or ru", "language: ru"), shown[1])
        sha, version = re.search(r"hammerhall-verdandi@(\S+) # (\S+)", shown[0]).groups()
        if sha != "<SHA>":  # after a release, the same SHA as in the common example
            self.assertIn(f"hammerhall-verdandi@{sha} # {version}", example)
        self.assertIn(re.search(r"actions/checkout@.+", example)[0], shown[0])
        settings = re.findall(r"^ {10}([a-z-]+):", shown[0].split("hammerhall-verdandi@")[1], re.M)
        self.assertEqual(settings, ["mode", "language"])
        for setting in settings:
            self.assertIn(f"\n  {setting}:\n", action)
        self.assertIn("mode: single\n", shown[0])
        self.assertIn("persist-credentials: false", shown[0])

    def test_english_has_no_russian(self):
        bot.speak("en")
        self.addCleanup(bot.speak, "ru")
        script = {"hasInstallScript": True}
        before = lock({"a": package("a", "2.0.0"), "b": package("b", "1.0.0"), "c": package("c", "1.0.0", dev=True),
                       "d": package("d", "1.0.0"), "e": package("e", "1.0.0"), "g": package("g", "1.0.0"),
                       "r": package("r", "1.0.0")},
                      needs=["a", "b", "d", "e"], dev=["c"])
        after = lock({"a": package("a", "1.0.0", **script), "b": package("b", "2.0.0", ["n"]), "c": package("c", "1.0.0"),
                      "d": package("d", "1.0.0", integrity=checksum("x")), "e": package("e", "1.0.0", integrity=None),
                      "g": package("zz", "1.0.0", name="zz"), "n": package("n", "1.0.0", resolved="https://example.test/n.tgz",
                                                                           **script),
                      "node_modules/b/node_modules/c": package("c", "3.0.0")}, needs=["a", "b", "d", "e"], dev=["c"])
        bodies = "\n".join(bot.render(common.loaded(raw), "https://example.test/1")[1] for raw in (
            lists(("package-lock.json", before, after)), lists(("a/package-lock.json", None, after),
                                                               ("b/package-lock.json", before, None)),
            lists(("package-lock.json", before, before), unread=["yarn.lock"]), lists(("package-lock.json", b"{", b"{")),
                                                                                                  lists()))
        self.assertNotRegex(bodies, self.CYRILLIC)
        for words in ("**New version: 2 of 7 · added 2 · removed 2 · downgraded 1**", "Edit: npm — 1 file, +3 −1.",
                      "Same version, **different contents** (checksum changed): `d` 1.0.0",
                      "**Not from a registry**, archive `example.test/n.tgz`",
                      "**Now runs code when installed**, did not before: `a` 1.0.0", "`g` is now `zz` 1.0.0",
                      "**New file, packages: 7**",
                      "New package that runs code when installed: `n` 1.0.0 — via `b`", "Checksum is gone",
                      "Now in the product, was not before: `c` 1.0.0",
                      "Big jump, compatibility not promised (in the product): `b` 1.0.0 → 2.0.0", "Same packages: 7, versions",
                      "`yarn.lock` — the bot does not read this format yet",
                      "`package-lock.json` — before the edit, the file cannot be read",
                      "This pull request has no files the bot reads."):
            self.assertIn(words, bodies)


class Collect(common.Collect):
    """A real repository and both halves of the bot. The Maven checks run here again, this time next to npm."""
    A, B = OneComment.A, OneComment.B

    def setUp(self):
        super().setUp()
        self.save({"web/package-lock.json": json.dumps(self.A, indent=2), ".gitattributes": "package-lock.json binary\n"})

    def seen(self, *more):
        _, out, found = self.collect(*more)
        paths = [p["path"] for p in found["lists"]["projects"]] if found["lists"] else []
        return [p["pom"] for p in found["projects"]], paths, out, found

    def test_npm_alone_does_not_run_maven(self):
        self.save({"web/package-lock.json": json.dumps(self.B, indent=2)})
        poms, paths, _, found = self.seen()
        self.assertEqual((poms, paths), ([], ["web/package-lock.json"]))
        self.assertEqual(found["lists"]["projects"][0]["lines"], (3, 3))  # although .gitattributes calls the file binary
        self.assertIn("`a` 1.0.0 → 1.1.0", bot.render(found)[1])

    def test_both_when_both_are_touched(self):
        self.save({"web/package-lock.json": json.dumps(self.B), "app/pom.xml": "<b/>\n"})
        self.assertEqual(self.seen()[:2], (["pom.xml"], ["web/package-lock.json"]))

    def test_maven_works_as_before_when_no_list_is_touched(self):
        self.save({"README.md": "x"})
        self.assertEqual(self.seen()[:2], (["pom.xml"], []))
        self.save({".mvn/maven.config": "-T1", "web/package-lock.json": json.dumps(self.B)})
        self.assertEqual(self.seen()[:2], (["pom.xml"], ["web/package-lock.json"]))

    def test_no_maven_project_is_not_a_complaint(self):
        self.git("rm", "-q", "pom.xml")
        self.save({"README.md": "x"})
        self.save({"README.md": "y"})
        self.assertEqual(self.seen()[:2], ([], []))
        self.assertEqual(self.seen("--pom", "missing/pom.xml")[0], ["missing/pom.xml"])  # named explicitly, so the bot reports it

    def test_named_ecosystems(self):
        self.save({"web/package-lock.json": json.dumps(self.B), "app/pom.xml": "<b/>\n"})
        for value, expected in (("maven", (["pom.xml"], [])), ("npm", ([], ["web/package-lock.json"])),
                                ("maven\nnpm\n", (["pom.xml"], ["web/package-lock.json"])),
                                ("", (["pom.xml"], ["web/package-lock.json"]))):
            self.assertEqual(self.seen("--ecosystems", value)[:2], expected, value)
        with self.assertRaisesRegex(SystemExit, "незнакомое имя: gradle"):
            self.collect("--ecosystems", "npm, gradle")

    def test_maven_only_never_opens_the_other_files(self):
        self.save({"web/package-lock.json": json.dumps(self.B), "app/pom.xml": "<b/>\n"})
        with mock.patch.object(bot, "reading", side_effect=AssertionError("an extra file was opened")):
            _, _, found = self.collect("--ecosystems", "maven")
            bot.render(found)

    def test_read_only_never_runs_maven(self):
        self.mvn.write_text("#!/bin/sh\ntouch " + str(self.root / "STARTED") + "\n")
        self.save({"web/package-lock.json": json.dumps(self.B), "app/pom.xml": "<b/>\n"})
        poms, paths, out, found = self.seen("--read-only")
        self.assertEqual((poms, paths), ([], ["web/package-lock.json"]))
        said = "⚠️ **Не проверено:** `app/pom.xml` — чтобы узнать эти библиотеки, надо запустить сборку, а `mode: single` ничего"
        self.assertIn(said, bot.render(found)[1])
        self.assertIn("Не проверено файлов: 1. Ради них", out)
        self.save({"app/pom.xml": "<c/>\n", ".mvn/maven.config": "-T1"})
        poms, paths, _, found = self.seen("--read-only")
        self.assertEqual((poms, paths), ([], []))
        news, body = bot.render(found)
        self.assertFalse(news)  # it goes into the summary, but is not worth a comment on its own
        self.assertIn("`app/pom.xml`, `.mvn/maven.config` — чтобы узнать", body)
        self.assertNotIn("нет файлов", body)
        self.assertNotIn("Не проверено", bot.render(self.seen("--read-only", "--ecosystems", "npm")[3])[1])
        with self.assertRaisesRegex(SystemExit, "две задачи"):
            self.collect("--read-only", "--ecosystems", "maven")
        self.assertFalse((self.root / "STARTED").exists())

    def test_which_files_are_ours(self):
        body = json.dumps(self.B)
        self.save({"node_modules/x/package-lock.json": body, "a/npm-shrinkwrap.json": body, "a/pnpm-lock.yaml": "x",
                   "yarn.lock": "y",
                   "a/my-package-lock.json": body, "café/package-lock.json": body})
        self.git("rm", "-q", "web/package-lock.json")
        self.git("commit", "-qm", "removed", "--amend")
        _, paths, _, found = self.seen()
        self.assertEqual(paths, ["a/npm-shrinkwrap.json", "(путь с особыми знаками)", "web/package-lock.json"])
        self.assertEqual(found["lists"]["unread"], ["yarn.lock", "a/pnpm-lock.yaml"])
        self.assertIn("**Файл убран: пакетов было 1**", bot.render(found)[1])

    def test_link_to_a_foreign_file_is_only_text(self):
        (self.root / "secret.json").write_text(json.dumps(self.B))
        (self.repo / "web/package-lock.json").unlink()
        (self.repo / "web/package-lock.json").symlink_to(self.root / "secret.json")
        self.save({"README.md": "x"})
        self.assertEqual(self.seen()[3]["lists"]["projects"][0]["sides"]["after"]["status"], "unreadable")

    def test_names_in_the_project_do_not_stop_the_bot(self):
        """To Git, a file named like the SHA of a list is a revision and a file; Python cannot read a name that is not UTF-8."""
        body = json.dumps(self.B)
        self.save({"web/package-lock.json": body})
        self.save({self.git("rev-parse", "HEAD:web/package-lock.json").strip(): "", self.git("rev-parse", "HEAD~1").strip(): ""})
        self.assertEqual(self.seen("--base", "HEAD~2")[1], ["web/package-lock.json"])
        folder = Path(os.fsdecode(os.fsencode(self.repo) + b"/\xff"))
        (folder / "z").mkdir(parents=True)
        for name, text in (("package-lock.json", body), ("z/pom.xml", "z"), ("z/deps.json", '{"z": "1.0"}'),
                           ("z/STANDALONE", "")):
            (folder / name).write_text(text)
        self.save({"README.md": "x"})
        done = subprocess.run([sys.executable, "-I", ROOT / "verdandi.py", "collect", "--repo", self.repo, "--mvn", self.mvn,
                               "--out", self.root / "out"], env={"PATH": os.environ["PATH"], "LC_ALL": "C.UTF-8"},
                              capture_output=True, check=False)
        self.assertEqual((done.returncode, done.stderr), (0, b""))
        found = bot.load(self.root / "out" / "lists.json")
        self.assertEqual([p["path"] for p in found["lists"]["projects"]], ["(путь с особыми знаками)"])
        self.assertEqual(found["projects"][-1]["sides"]["after"]["status"], "ok")
        bot.render(found)

    def test_too_much_is_said_aloud(self):
        self.save({f"p{i}/package-lock.json": json.dumps(self.B) for i in range(4)})
        with mock.patch.object(comparison, "MAX_PROJECTS", 3):
            _, _, _, found = self.seen()
        self.assertEqual([p["sides"]["after"]["status"] for p in found["lists"]["projects"]], ["ok"] * 3 + ["too-many"])
        for limit in ("MAX_LISTS", "MAX_FILE", "MAX_READ"):
            with mock.patch.object(comparison, limit, 50):
                self.assertIn("файл слишком большой", bot.render(self.seen()[3])[1])

    def test_one_job_as_the_runner_starts_it(self):
        """The single mode: both commands from action.yml in a row, no Maven in the settings, no token for the first one."""
        self.save({"web/package-lock.json": json.dumps(self.B)})
        page = (ROOT / "action.yml").read_text(encoding="utf-8")
        steps = [step for step in page.split("    - name: ") if "inputs.mode == 'single'" in step]
        commands = [" ".join(re.search(r"run: >-\n((?: {8}.*\n?)+)", step)[1].split()) for step in steps]
        self.assertEqual(len(commands), 2)
        self.assertIn("--read-only", commands[0])
        self.assertNotIn("TOKEN", steps[0])
        env = {"PATH": os.environ["PATH"], "HOME": str(self.root), "GITHUB_ACTION_PATH": str(ROOT), "RUNNER_TEMP": str(self.root),
               "GITHUB_WORKSPACE": str(self.repo), "BASE": "HEAD^1", "ECOSYSTEMS": "auto", "SPEAK": "en", "WHEN": "changes",
               "PYTHONIOENCODING": "utf-8", "GITHUB_STEP_SUMMARY": str(self.root / "summary.md")}
        for line in commands:
            done = subprocess.run(["bash", "-e", "-o", "pipefail", "-c", line], env=env, capture_output=True, text=True,
                                  check=False,
                                  encoding="utf-8")
            self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertIn("`a` 1.0.0 → 1.1.0", (self.root / "summary.md").read_text(encoding="utf-8"))
        # comparison.py speaks the same language as verdandi.py
        self.assertNotRegex((self.root / "summary.md").read_text(encoding="utf-8"), Languages.CYRILLIC)


class Steps:
    """A made-up third language, GitHub actions: no registry, nothing brought along; they live in Git, a commit is the sum."""
    TITLE, READS = "GitHub Actions", "uses:"
    FILES, NOT_YET = (".github/workflows/*.yml",), ()
    NAME, VERSION = re.compile(r"[\w.-]+/[\w./-]+", re.A), re.compile(r"v[0-9]+(\.[0-9]+)*", re.A)
    USUAL, AREAS, TREE = "git", ("all",), False
    WORDS: ClassVar[dict] = {
        "packages": (("{} action", "{} actions"), ("{} действие", "{} действия", "{} действий")),
        "columns": ("| action | before | after | |", "| действие | было | стало | |"),
        "same": ("Same actions: {count}{size}.", "Действия те же: {count}{size}."),
        "outside": ("- 🔗 **Not from GitHub**, {place}: {what}", "- 🔗 **Не с GitHub**, {place}: {what}"),
        "unsigned": ("- ❔ By a tag, not by a SHA ({count}): {what}", "- ❔ По метке, а не по SHA ({count}): {what}"),
        "rest": ("**The rest{area}:** {what}", "**Остальные{area}:** {what}")}

    @staticmethod
    def order(version):
        return [int(n) for n in version[1:].split(".") if n]

    @classmethod
    def breaking(cls, old, new):
        return cls.order(old)[:1] != cls.order(new)[:1]

    @staticmethod
    def family(name):
        return name.partition("/")[0] + "/"

    @staticmethod
    def read(data):
        copies = {}
        for name, ref, version in re.findall(r"uses: (\S+)@(\S+)(?: # (\S+))?", data.decode()):
            place = ("url", "example.test") if name.startswith("docker/") else ("git", "github.com")
            copies[f"{len(copies)}"] = {
                "name": name, "version": version or ref, "area": "all", "kind": place[0], "address": place[1],
                "sums": [f"git-{ref}"] if len(ref) == 40 else [], "script": False, "alias": ""}
        return {"copies": copies, "own": 1, "direct": [
            {"from": ".", "as": copy["name"], "name": copy["name"], "version": copy["version"], "spot": spot}
            for spot, copy in copies.items()]}

    @staticmethod
    def brought(tree, first):
        return {}


class ThirdLanguage(unittest.TestCase):
    """A new language is a file and a row in the table: no changes to comparison.py, verdandi.py, their words or fields."""
    ALIEN = re.compile(r"пакет|реестр|прям|продукт|разработ|следом|установк|npm|библиотек|проект", re.I)

    def body(self, before, after):
        def side(steps):
            return "".join(f"      - uses: {step}\n" for step in steps)
        with tempfile.TemporaryDirectory() as folder, mock.patch.dict(KINDS, {"github-actions": Steps}):
            repo = Path(folder, "repo")
            (repo / ".github" / "workflows").mkdir(parents=True)
            for steps in (before, after):
                (repo / ".github" / "workflows" / "ci.yml").write_text(side(steps))
                for words in (("init", "-q"), ("add", "-A"), ("commit", "-qm", "x")):
                    subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.test", *words],
                                   check=True)
            with contextlib.redirect_stdout(io.StringIO()):
                bot.main(["collect", "--repo", str(repo), "--out", folder, "--ecosystems", "github-actions", "--language", "ru"])
            return bot.render(bot.load(Path(folder, "lists.json")))[1]

    def test_it_speaks_its_own_words(self):
        a, b, c = "a" * 40, "b" * 40, "c" * 40
        body = self.body([f"someone/one@{a} # v1.0.0", f"someone/two@{a} # v1.0.0", f"someone/three@{a} # v2.0.0",
                          f"someone/old@{a} # v1"],
                         [f"someone/one@{b} # v1.1.0", f"someone/two@{b} # v2.0.0", f"someone/three@{c} # v2.0.0",
                          "someone/tag@v3", f"docker/x@{a} # v1"])
        for line in ("**Сменили версию: 2 из 4 · добавлено 2 · убрано 1 · понижено 0**\n\nПравка: GitHub Actions — 1 файл, +5 ",
                     "🚨 Версия та же, **коммит другой**: `someone/three` v2.0.0 `aaaaaaaa` → `cccccccc`",
                     "🔗 **Не с GitHub**, архив `example.test`: `docker/x` v1", "❔ По метке, а не по SHA (1): `someone/tag` v3",
                     "⚠️ Большой скачок, совместимость не обещана: `someone/two` v1.0.0 → v2.0.0", "➖ Убрано: `someone/old` v1",
                     "**Остальные:** `someone/one` v1.0.0 → v1.1.0", "| `someone/one` | v1.0.0 | v1.1.0 | — |"):
            self.assertIn(line, body)
        self.assertEqual(body.count("🔗"), 1)  # Git is the usual place for actions
        self.assertNotRegex(body, self.ALIEN)

    def test_one_file_two_languages(self):
        with mock.patch.dict(KINDS, {"github-actions": Steps}):
            raw = lists(("ci.yml", solo("1.0.0"), solo("1.1.0")))
            sides = {side: f"uses: someone/one@v{n}".encode() for side, n in (("before", 1), ("after", 2))}
            raw["lists"]["projects"].append(comparison.read_project("github-actions", "ci.yml", [1, 1], sides))
            body = bot.render(common.loaded(raw))[1]
        self.assertIn("#### `ci.yml` — npm\n", body)
        self.assertIn("#### `ci.yml` — GitHub Actions\n", body)


class Mode(unittest.TestCase):
    PAGE = (ROOT / "action.yml").read_text(encoding="utf-8")

    def test_every_mode_has_a_step_and_the_stop_knows_them_all(self):
        steps = re.findall(r"^    - name: .+\n      if: (.+)$", self.PAGE, re.M)
        self.assertEqual(len(steps), self.PAGE.count("    - name: "))
        self.assertEqual(set(re.findall(r"inputs\.mode == '(\w+)'", self.PAGE)), set(bot.MODES))
        self.assertEqual(steps[0], " && ".join(f"inputs.mode != '{mode}'" for mode in bot.MODES))

    def test_unknown_mode_is_red_and_says_why(self):
        env = {"PATH": os.environ["PATH"], "GITHUB_ACTION_PATH": str(ROOT), "PYTHONIOENCODING": "utf-8"}
        for mode, language, words in (("colect", "en",
                                       "::error::mode: there is no “colect”; it is one of: collect, comment, single"),
                                      ("", "ru", "::error::mode: такого нет — «»; бывает: collect, comment, single"),
                                      ("a\n::add-mask::b", "ru", "«(путь с особыми знаками)»")):
            done = subprocess.run(["bash", "-e", "-o", "pipefail", "-c", common.command("stop")], capture_output=True, text=True,
                                  env={**env, "MODE": mode, "SPEAK": language}, check=False, encoding="utf-8")
            self.assertEqual((done.returncode, done.stderr), (1, ""))
            self.assertIn(words, done.stdout)
            self.assertEqual(done.stdout.count("\n"), 1)


class Speed(unittest.TestCase):
    def test_lines_are_counted_even_if_git_takes_forever(self):
        blobs = {"before": b"a\nb\nc\n", "after": b"a\nc\nd\ne\n"}
        with mock.patch.object(comparison.subprocess, "run", side_effect=subprocess.TimeoutExpired("git", 1)):
            self.assertEqual(comparison.lines(ROOT, ("100644", "x"), ("100644", "y"), blobs, 5), [2, 1])

    def test_small_file_made_to_take_forever(self):
        """A hundred kilobytes that used to take minutes: a package thousands of folders deep asks for thousands of others."""
        asked = [f"n{i}" for i in range(5000)]
        chain, place = {}, ""
        for i in range(300):
            place += f"{'/' if place else ''}node_modules/p{i}"
            chain[place] = package(f"p{i}", "1.0.0", [f"p{i + 1}", *asked[:700]])
        many = lock({})
        many["packages"] |= {f"node_modules/{i}": {} for i in range(npm.MAX_PACKAGES)}
        start = time.monotonic()
        for content in (lock({}, **{"a/" * 2000 + "a": asked}), lock({}, **{"a/" * 400 + "a": map(str, range(40_000))}),
                        lock(chain, needs=["p0"]), many):
            self.assertEqual(npm.read(data(content)), "too-big")
        self.assertLess(time.monotonic() - start, 10)

    def test_big_file_takes_seconds(self):
        """Eight thousand packages are well over a hundred thousand lines; each asks for five."""
        def side(version):
            places = {f"p{i}": package(f"p{i}", version if i % 4 == 0 else "1.0.0",
                                       [f"p{(i * 7 + k) % 8000}" for k in range(1, 6)])
                      for i in range(8000)}
            return data(lock(places, needs=[f"p{i}" for i in range(0, 8000, 40)]))
        before, after = side("1.0.0"), side("1.1.0")
        start = time.monotonic()
        with contextlib.redirect_stdout(io.StringIO()):
            _, diff = compared(before, after)
        self.assertEqual(len(diff["changed"]), 2000)
        self.assertLess(time.monotonic() - start, 20)


if __name__ == "__main__":
    os.environ.pop("GITHUB_STEP_SUMMARY", None)
    unittest.main()
