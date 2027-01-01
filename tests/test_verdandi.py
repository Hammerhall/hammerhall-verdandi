"""Tests of the Verdandi bot. All projects, people and libraries are made up. Run: python3 -m unittest discover -s tests"""
import contextlib
import copy
import http.server
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
from pathlib import Path
from typing import ClassVar
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import verdandi as bot

BASE, HEAD = "a" * 40, "b" * 40
ROOT = Path(__file__).resolve().parents[1]


def setUpModule():
    bot.speak("ru")  # most checks look at the Russian text; the Languages class is about the English one


def dep(coord, version, scope="compile", optional=False, via=""):
    group, artifact = coord.split(":")
    return [group, artifact, "jar", "", version, scope, optional, via]


def module(artifact, *deps):
    return {"id": f"com.example:{artifact}", "deps": list(deps)}


def project(before, after, statuses=("ok", "ok"), pom="pom.xml", auto=False):
    return {"pom": pom, "auto": auto, "sides": {"before": {"status": statuses[0], "modules": before},
                                                "after": {"status": statuses[1], "modules": after}}}


def many(*projects, changed=("pom.xml",), lines=(1, 1), unchecked=()):
    return {"format": bot.FORMAT, "base": BASE, "head": HEAD, "changed_poms": list(changed), "lines": list(lines),
            "projects": list(projects), "unchecked": list(unchecked)}


def lists(before, after, statuses=("ok", "ok"), **about):
    return many(project(before, after, statuses), **about)


def loaded(raw):
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder, "lists.json")
        path.write_text(json.dumps(raw), encoding="utf-8")
        return bot.load(path)


def text(raw):
    return bot.render(loaded(raw))


class Versions(unittest.TestCase):
    def test_order(self):
        for low, high in (("1.9", "1.10"), ("2.0-rc1", "2.0"), ("2.0-M1", "2.0-RC1"), ("1.0-SNAPSHOT", "1.0"),
                          ("3.1.4.RELEASE", "3.1.5.RELEASE"), ("33.0.0-jre", "33.8.0-jre"), ("1.0", "1.0.1"),
                          ("42.7.9", "42.7.11"), ("1.0-alpha2", "1.0-beta1"), ("1.0", "1.0-sp1")):
            self.assertEqual(bot.compare_versions(low, high), -1, (low, high))
            self.assertEqual(bot.compare_versions(high, low), 1, (high, low))

    def test_same(self):
        for left, right in (("1.0", "1.0.0"), ("5.4.Final", "5.4"), ("2.0.GA", "2.0.RELEASE")):
            self.assertEqual(bot.compare_versions(left, right), 0, (left, right))

    def test_step(self):
        self.assertEqual(bot.step("1.9", "2.0"), "major")
        self.assertEqual(bot.step("2.1", "2.2"), "up")
        self.assertEqual(bot.step("7.5.0", "7.3.0"), "down")
        self.assertEqual(bot.step("3.0", "2.9"), "down")
        self.assertEqual(bot.step("20250101", "20261213"), "up")  # a date version, not a jump


class OneModule(unittest.TestCase):
    def test_changed_added_removed(self):
        news, body = text(lists(
            {".": module("app", dep("org.lib:a", "1.0"), dep("org.lib:t", "1.0", "test"), dep("org.lib:x", "1"))},
            {".": module("app", dep("org.lib:a", "2.0"), dep("org.lib:t", "1.1", "test"),
                         dep("org.lib:y", "7", via="org.lib:a"))}))
        self.assertTrue(news)
        self.assertIn("Сменили версию: 2 из 3", body)
        self.assertIn("в продукт — 1, только тесты — 1.", body)
        self.assertIn("добавлено 1 · убрано 1 · понижено 0", body)
        self.assertIn("Сменилось первое число версии (в продукт): `org.lib:a` 1.0 → 2.0", body)
        self.assertIn("Добавлено через `org.lib:a`: `y` 7", body)

    def test_nothing_changed(self):
        side = {".": module("app", dep("org.lib:a", "1.0"))}
        news, body = text(lists(side, copy.deepcopy(side)))
        self.assertFalse(news)
        self.assertIn("Библиотеки те же: 1 до правки и 1 после", body)

    def test_downgrade_is_shown_first(self):
        _, body = text(lists(
            {".": module("app", dep("org.lib:q", "7.5.0"), dep("org.lib:z", "1.0"))},
            {".": module("app", dep("org.lib:q", "7.3.0", via="org.lib:new"), dep("org.lib:z", "2.0"))}))
        self.assertLess(body.index("понизилась"), body.index("первое число"))
        self.assertIn("`org.lib:q` 7.5.0 → 7.3.0 — через `org.lib:new`", body)
        self.assertIn("понижено 1", body)

    def test_optional_is_not_product(self):
        _, body = text(lists({".": module("app", dep("org.lib:gen", "1.0", optional=True))},
                             {".": module("app", dep("org.lib:gen", "1.1", optional=True))}))
        self.assertIn("Из сменивших версию: только сборка — 1.", body)
        self.assertNotIn("в продукт", body)

    def test_downgrade_of_a_family_is_one_line(self):
        """Five libraries of one group with the same downgrade are one event; "via" is there only if all share it."""
        def side(version, other, *vias):
            return {".": module("app", *(dep(f"org.big:m{i}", version, "test", via=via) for i, via in enumerate(vias)),
                                dep("org.big:z", other, "test"))}
        for vias, tail in (((*[""] * 5,), ""), ((*["org.x:y"] * 5,), " — через `org.x:y`"), (("", *["org.big:m0"] * 4), "")):
            _, body = text(lists(side("1.5.1", "3.0", *vias), side("1.5.0", "2.0", *vias)))
            self.assertIn(f"- ⬇️ Версия **понизилась**: `org.big` (5 библиотек) 1.5.1 → 1.5.0 (только тесты){tail}\n", body)
            self.assertIn("- ⬇️ Версия **понизилась**: `org.big:z` 3.0 → 2.0 (только тесты)\n", body)
            self.assertEqual(body.count("понизилась"), 2)
            self.assertIn("понижено 6", body)

    def test_from_tests_to_product(self):
        news, body = text(lists({".": module("app", dep("org.lib:mock", "1.0", "test"))},
                                {".": module("app", dep("org.lib:mock", "1.0", "compile"))}))
        self.assertTrue(news)
        self.assertIn("Из тестов — в продукт: `org.lib:mock` 1.0", body)

    def test_family_is_one_line(self):
        _, body = text(lists({".": module("app", *(dep(f"org.big:m{i}", "1.0") for i in range(9)))},
                             {".": module("app", *(dep(f"org.big:m{i}", "1.1") for i in range(9)))}))
        self.assertIn("`org.big` (9 библиотек) 1.0 → 1.1", body)

    def test_added_are_grouped_by_who_brought_them(self):
        _, body = text(lists({".": module("app")},
                             {".": module("app", dep("org.lib:sheets", "5"),
                                          *(dep(f"org.lib:t{i}", "1", via="org.lib:sheets") for i in range(8)))}))
        self.assertIn("Добавлено: `org.lib:sheets` 5, и с ней 8: `t0` 1", body)
        self.assertIn("и ещё 2", body)

    def test_namesakes_from_different_groups_get_full_names(self):
        def side(version, twin, twin_version, extra):
            brought = [dep(twin, twin_version, via="org.lib:a"), dep(extra, "1", via="org.lib:a")]
            return {".": module("app", dep("org.lib:a", version), *brought)}
        before, after = side("1", "org.old:parser", "2.21", "org.lib:x"), side("2", "org.new:parser", "3.1", "org.lib:y")
        _, body = text(lists(before, after))
        self.assertIn("Добавлено через `org.lib:a`: `y` 1, `org.new:parser` 3.1", body)
        self.assertIn("Убрано через `org.lib:a`: `x` 1, `org.old:parser` 2.21", body)

    def test_same_library_with_classifier_is_separate(self):
        native = dep("org.lib:net", "1.0")
        native[3] = "linux-x86_64"
        _, body = text(lists({".": module("app", dep("org.lib:net", "1.0"))},
                             {".": module("app", dep("org.lib:net", "1.0"), native)}))
        self.assertIn("Добавлено: `org.lib:net:linux-x86_64` 1.0", body)


class ManyModules(unittest.TestCase):
    def test_same_change_in_many_modules_is_counted_once(self):
        def side(version):
            return {m: module(m, dep("org.lib:a", version)) for m in ("app", "core", "web")}
        _, body = text(lists(side("1.0"), side("1.1")))
        self.assertIn("Сменили версию: 1 из 1", body)

    def test_own_modules_are_not_libraries(self):
        def side(version):
            return {"core": module("core"), "app": module("app", dep("com.example:core", version))}
        news, body = text(lists(side("1.0"), side("1.1")))
        self.assertFalse(news)
        self.assertIn("Библиотеки те же: 0", body)

    def test_through_own_module_is_not_shown(self):
        _, body = text(lists({"core": module("core"), "app": module("app")},
                             {"core": module("core"), "app": module("app", dep("org.lib:a", "1", via="com.example:core"))}))
        self.assertNotIn("через", body)

    def test_new_split_between_modules(self):
        before = {"app": module("app", dep("org.lib:io", "1.4.0"))}
        after = {"app": module("app", dep("org.lib:io", "1.4.0")), "db": module("db", dep("org.lib:io", "1.6.0"))}
        news, body = text(lists(before, after))
        self.assertTrue(news)
        self.assertIn("**разные версии**: `org.lib:io` — 1.4.0 в `app`; 1.6.0 в `db`", body)
        self.assertIn("Модули: +`db`", body)

    def test_old_split_does_not_shout(self):
        side = {"app": module("app", dep("org.lib:io", "1.4.0")), "db": module("db", dep("org.lib:io", "1.6.0"))}
        news, body = text(lists(side, copy.deepcopy(side)))
        self.assertFalse(news)
        self.assertIn("было и до этой правки: 1", body)

    def test_downgrade_in_one_module_only(self):
        before = {"app": module("app", dep("org.lib:io", "2.0")), "db": module("db", dep("org.lib:io", "2.0"))}
        after = {"app": module("app", dep("org.lib:io", "1.9")), "db": module("db", dep("org.lib:io", "2.0"))}
        _, body = text(lists(before, after))
        self.assertIn("понижено 1", body)

    def test_versions_swapped_between_modules(self):
        before = {"app": module("app", dep("org.lib:io", "1.0")), "db": module("db", dep("org.lib:io", "2.0"))}
        after = {"app": module("app", dep("org.lib:io", "2.0")), "db": module("db", dep("org.lib:io", "1.0"))}
        _, body = text(lists(before, after))
        self.assertIn("Сменили версию: 1 из 1", body)

    def test_equal_versions_do_not_trade_places(self):
        """1 and 1.0 are one version in two spellings: neither their order nor the number of edits may change from run to run."""
        one = ["1", "1.0", "1.0.0", "1.0.0.0", "1.0.0.Final", "1.Final"]
        self.assertEqual({bot.compare_versions(one[0], version) for version in one}, {0})
        before, after, renamed = ({f"{name}{i}": module(f"{name}{i}", dep("org.lib:io", version or spelled))
                                   for i, spelled in enumerate(one)} for name, version in (("m", "0.9"), ("m", ""), ("n", "")))
        self.assertIn(f"`org.lib:io` 0.9 → {', '.join(one)}", text(lists(before, after))[1])
        self.assertIn("Библиотеки те же: 1 до правки и 1 после, версии совпали", text(lists(after, renamed))[1])
        family = [dep(f"com.fasterxml.jackson.core:{name}", version) for name, version in (
            ("jackson-core", "2.18.1"), ("a", "2.21"), ("b", "2.21.0"), ("c", "2.21.0.0"), ("d", "2.21.0.Final"))]
        self.assertIn("2.21.0.Final, 2.21.0.0, 2.21.0, 2.21 — ", text(lists({}, {".": module("app", *family)}))[1])

    def test_new_module_with_same_libraries_is_quiet(self):
        before = {"app": module("app", dep("org.lib:a", "1.0"))}
        after = {"app": module("app", dep("org.lib:a", "1.0")), "web": module("web", dep("org.lib:a", "1.0"))}
        self.assertFalse(text(lists(before, after))[0])

    def test_removed_module_is_named(self):
        before = {".": module("root"), "app": module("app", dep("org.lib:a", "1")), "old": module("old")}
        after = {".": module("root"), "app": module("app", dep("org.lib:a", "1"))}
        _, body = text(lists(before, after))
        self.assertIn("Модули: −`old`", body)

    def test_pom_outside_the_build_is_named(self):
        side = {".": module("root"), "app": module("app", dep("org.lib:a", "1.0"))}
        news, body = text(lists(side, copy.deepcopy(side), unchecked=("tools/trial/pom.xml",)))
        self.assertTrue(news)  # silence would read as "nothing changed there"
        self.assertIn("Не проверено:** `tools/trial/pom.xml`", body)


class ManyProjects(unittest.TestCase):
    """Several pom.xml files in one call still make one comment."""

    def one(self, folder, before, after, **about):
        return project({folder: module("p", dep("org.lib:a", before))}, {folder: module("p", dep("org.lib:a", after))},
                       pom=f"{folder}/pom.xml", **about)

    def test_each_project_has_its_own_part(self):
        news, body = text(many(self.one("checkout", "1.0", "1.1"), self.one("warehouse", "2.0", "2.0"),
                               self.one("trial", "1.0", "3.0", auto=True), changed=("checkout/pom.xml", "trial/pom.xml")))
        self.assertTrue(news)
        self.assertEqual(body.count(bot.MARKER), 1)
        self.assertIn("Проверено: 3, без изменений — 1. Правка: 2 файла `pom.xml`", body)
        checkout, trial = body.index("#### `checkout/pom.xml`\n"), body.index("#### `trial/pom.xml` — отдельный проект\n")
        self.assertLess(checkout, body.index("`org.lib:a` 1.0 → 1.1"))
        self.assertLess(body.index("`org.lib:a` 1.0 → 1.1"), trial)
        self.assertLess(trial, body.index("`org.lib:a` 1.0 → 3.0"))
        self.assertIn("Без изменений (число — сколько всего в списке): `warehouse/pom.xml` — 1.", body)

    def test_versions_of_different_projects_do_not_argue(self):
        news, body = text(many(self.one("checkout", "1.0", "1.0"), self.one("warehouse", "2.0", "2.0")))
        self.assertFalse(news)
        self.assertNotIn("разные версии", body.lower())

    def test_new_and_removed_projects(self):
        libs = {"trial": module("p", dep("org.lib:a", "1.0"), dep("org.lib:b", "1.0"))}
        new = project({}, libs, ("absent", "ok"), "trial/pom.xml", True)
        gone = project(libs, {}, ("ok", "absent"), "old/pom.xml", True)
        news, body = text(many(new, gone))
        self.assertTrue(news)
        self.assertIn("**Новый проект: библиотек 2**", body)
        self.assertIn("**Проект убран: библиотек было 2**", body)
        self.assertNotIn("Посмотреть глазами", body)     # everything here is "added": no point in listing it
        self.assertIn("| `org.lib:b` | — | 1.0 | в продукт |", body)

    def test_wrong_path_is_not_silence(self):
        for raw in (many(project({}, {}, ("absent", "absent"), "typo/pom.xml")),
                    many(project({}, {}, ("absent", "absent"), "typo/pom.xml"), self.one("checkout", "1", "1"))):
            news, body = text(raw)
            self.assertTrue(news)
            self.assertIn("проверьте настройку `pom`", body)

    def test_failed_extra_project_does_not_hide_the_main_one(self):
        side = {".": module("app", dep("org.lib:a", "1.0"))}
        news, body = text(many(project(side, side), project({}, {}, ("ok", "maven-failed"), "template/pom.xml", True)))
        self.assertTrue(news)
        self.assertIn("Библиотеки те же: 1 до правки и 1 после", body)
        self.assertIn("Не проверено:** `template/pom.xml` — не входит в основную сборку, а отдельно не построился: "
                      "Maven завершился с ошибкой", body)
        self.assertNotIn("Не смог построить", body)

    def test_new_project_without_libraries(self):
        self.assertIn("Новый проект: библиотек 0", text(many(project({}, {"p": module("p")}, ("absent", "ok"), "p/pom.xml")))[1])

    def test_nothing_is_dropped_in_silence(self):
        _, body = text(many(*(self.one(f"p{i}", "1", "1") for i in range(90)), unchecked=[f"x{i}/pom.xml" for i in range(300)]))
        self.assertIn("Проверено: 90, без изменений — 90.", body)
        self.assertIn("`p19/pom.xml` — 1 и ещё 70.", body)
        self.assertIn("и ещё 280.", body)
        self.assertLess(len(body), 65_536)

    def test_many_big_projects_fit_the_limit(self):
        def big(number, version):
            return {f"p{number}": module("p", *(dep(f"org.g{i}.{'x' * 60}:lib-{'y' * 60}", version) for i in range(60)))}
        _, body = text(many(*(project(big(n, "1.0"), big(n, "2.0"), pom=f"p{n}/pom.xml") for n in range(50))))
        self.assertLess(len(body), 65_536)
        self.assertTrue(body.startswith(bot.MARKER))
        self.assertIn("Не поместилось частей", body)
        self.assertTrue(body.rstrip().endswith("</sub>"))


class Families(unittest.TestCase):
    """bom.json holds real BOMs from Maven Central, 2026-12-31: group → version → libraries, with imports expanded.

    `mvn help:effective-pom` shows the same for a project that uses the BOM.
    """
    BOMS = json.loads(Path(__file__).with_name("bom.json").read_text(encoding="utf-8"))
    BOOT = "org.springframework.boot:spring-boot-dependencies:"

    def deps(self, found_by_group):
        return [dep(f"{group}:{artifact}", version) for group, found in found_by_group.items()
                for version, names in found.items() for artifact in names.split()]

    def mixed(self, *deps):
        raw = lists({}, {".": module("app", *deps)})
        return bot.mixed_families(loaded(raw)["projects"][0]["sides"]["after"]["modules"])

    def jackson(self, new="2.21.9", old="2.18.6"):
        return [dep("com.fasterxml.jackson.core:jackson-databind", new), dep("com.fasterxml.jackson.core:jackson-core", old),
                dep("com.fasterxml.jackson.datatype:jackson-datatype-jsr310", old)]

    def test_real_boms_give_no_alarm(self):
        for bom in self.BOMS:
            with self.subTest(bom):
                self.assertEqual(self.mixed(*self.deps(self.BOMS[bom])), {})

    def test_real_trees(self):
        """trees.json is what Maven itself built: four ordinary projects and three with versions mixed on purpose."""
        trees = json.loads(Path(__file__).with_name("trees.json").read_text(encoding="utf-8"))
        wrong = {"mixed-jackson": {"Jackson 2"}, "mixed-netty": {"Netty"},
                 "mixed-spring-junit": {"JUnit", "Spring Framework"}}
        for title, tree in trees.items():
            with self.subTest(title):
                self.assertEqual(set(self.mixed(*self.deps(tree))), wrong.get(title, set()))
        self.assertLess(wrong.keys(), trees.keys())

    def test_every_family_is_checked_against_a_real_bom(self):
        for title, *_ in bot.FAMILIES:
            most = max(sum((bot.family(d[0], d[1]) or ("",))[0] == title for d in self.deps(self.BOMS[bom])) for bom in self.BOMS)
            self.assertGreater(most, 1, title)

    def test_one_straggler_from_an_older_bom_is_noticed(self):
        """One library left behind from Boot 3.2 among the rest from Boot 4.2: an alarm in every family whose line has changed."""
        old, new = ({}, {})
        for side, version in ((old, "3.2.9"), (new, "4.2.1")):
            for d in self.deps(self.BOMS[self.BOOT + version]):
                if known := bot.family(d[0], d[1]):
                    side.setdefault(known, []).append(d)
        both = old.keys() & new.keys()
        mix = [d for known in both for d in (old[known][0], *(d for d in new[known] if d[:2] != old[known][0][:2]))]
        moved = {k[0] for k in both if bot.release_line(*k, old[k][0][4]) != bot.release_line(*k, new[k][0][4])}
        self.assertEqual(set(self.mixed(*mix)), moved)
        self.assertGreater(len(moved), 12)

    def test_two_first_numbers_side_by_side_are_normal(self):
        """Jackson 3 lives in another group and borrows the annotations from Jackson 2."""
        third = [dep("tools.jackson.core:jackson-databind", "3.3.1"), dep("tools.jackson.core:jackson-core", "3.3.1")]
        notes = "com.fasterxml.jackson.core:jackson-annotations"
        self.assertEqual(self.mixed(*third, dep(notes, "2.23")), {})
        second = [dep("com.fasterxml.jackson.core:jackson-databind", "2.21.9"),
                  dep("com.fasterxml.jackson.core:jackson-core", "2.21.9")]
        self.assertEqual(self.mixed(*third, *second, dep(notes, "2.23")), {})      # Jackson 3 pulled the annotations forward
        self.assertEqual(self.mixed(*second, dep(notes, "2.21")), {})              # annotations have no third number
        self.assertEqual(set(self.mixed(*second, dep(notes, "2.18.6"))), {"Jackson 2"})  # but old ones mean trouble

    def test_junit_five_has_two_numberings(self):
        def junit(platform):
            return self.mixed(dep("org.junit.jupiter:junit-jupiter-api", "5.12.2", "test"),
                              dep("org.junit.platform:junit-platform-launcher", platform, "test"))
        self.assertEqual(junit("1.12.2"), {})
        self.assertEqual(set(junit("1.10.3")), {"JUnit"})

    def test_neighbours_with_their_own_numbers_are_not_a_family(self):
        for left, right in ((dep("org.apache.commons:commons-lang3", "3.17.0"), dep("org.apache.commons:commons-text", "1.13.0")),
                            (dep("io.netty:netty-common", "4.1.135"), dep("io.netty:netty-tcnative-classes", "2.0.77")),
                            (dep("org.jetbrains.kotlin:kotlin-stdlib", "1.9.25"),
                             dep("org.jetbrains.kotlin:kotlin-stdlib-jdk8", "1.8.21"))):
            self.assertEqual(self.mixed(left, right), {})

    def test_third_number_matters_only_where_the_second_stands_still(self):
        spring = [dep("org.springframework:spring-core", "6.2.1"), dep("org.springframework:spring-web", "6.2.5")]
        netty = [dep("io.netty:netty-common", "4.1.100.Final"), dep("io.netty:netty-handler", "4.1.135.Final")]
        self.assertEqual(set(self.mixed(*spring, *netty)), {"Netty"})

    def test_different_modules_do_not_argue(self):
        side = {"a": module("a", dep("org.slf4j:slf4j-api", "1.7.36")),
                "b": module("b", dep("org.slf4j:jcl-over-slf4j", "2.0.17"))}
        self.assertEqual(bot.mixed_families(loaded(lists({}, side))["projects"][0]["sides"]["after"]["modules"]), {})

    def test_new_split_is_loud(self):
        web = {"web": module("web", dep("org.lib:a", "1"))}
        news, body = text(lists({**web, "app": module("app", *self.jackson(new="2.18.6"))},
                                {**web, "app": module("app", *self.jackson())}))
        self.assertTrue(news)
        self.assertIn("🧩 Семья **Jackson 2** вразнобой: 2.21.9 — `jackson-databind`; "
                      "2.18.6 — `jackson-core`, `jackson-datatype-jsr310` (в `app`)", body)

    def test_old_split_is_shown_but_does_not_call(self):
        side = {".": module("app", *self.jackson())}
        news, body = text(lists(side, copy.deepcopy(side)))
        self.assertFalse(news)
        self.assertIn("Семья вразнобой — было и до этой правки: Jackson 2", body)

    def test_half_repaired_split_is_loud_again(self):
        news, body = text(lists({".": module("app", *self.jackson())}, {".": module("app", *self.jackson(new="2.23.1"))}))
        self.assertTrue(news)
        self.assertIn("Семья **Jackson 2** всё ещё вразнобой: 2.23.1 — `jackson-databind`; 2.18.6", body)

    def test_module_becomes_mixed_though_no_version_changed(self):
        databind, core, _ = self.jackson()
        both = {"api": module("api", databind), "db": module("db", core)}
        news, body = text(lists(both, {**both, "api": module("api", databind, core)}))
        self.assertTrue(news)
        self.assertIn("Сменили версию: 0 из 2", body)
        self.assertIn("Семья **Jackson 2** вразнобой: 2.21.9 — `jackson-databind`; 2.18.6 — `jackson-core` (в `api`)", body)

    def test_repaired_split_is_gone(self):
        _, body = text(lists({".": module("app", *self.jackson())}, {".": module("app", *self.jackson(old="2.21.9"))}))
        self.assertNotIn("вразнобой", body)


class BadSamples(unittest.TestCase):
    """The file with the lists is made next to the code of the pull request, so anything can be in it."""

    def setUp(self):
        self.good = lists({".": module("app", dep("org.lib:a", "1.0"))}, {".": module("app", dep("org.lib:a", "2.0"))})

    def spoil(self, index, value):
        raw = copy.deepcopy(self.good)
        raw["projects"][0]["sides"]["after"]["modules"]["."]["deps"][0][index] = value
        return raw

    def test_good_is_accepted(self):
        loaded(self.good)

    def test_text_in_any_field_is_refused(self):
        for index in (0, 1, 2, 3, 4, 7):
            for value in ("1.0` @everyone", "a|b", "<img src=x>", "[x](http://example.test)", "1.0\n# hello", "@everyone",
                          "a" * 500):
                with self.subTest(index=index, value=value[:20]), self.assertRaises(bot.BadData):
                    loaded(self.spoil(index, value))

    def test_wrong_types_are_refused(self):
        for index, value in ((0, 5), (4, None), (4, ["1.0"]), (5, "something"), (7, 7), (1, "")):
            with self.subTest(index=index), self.assertRaises(bot.BadData):
                loaded(self.spoil(index, value))

    def test_broken_files_are_refused(self):
        for raw in ({}, [], "x", {"format": bot.FORMAT}, {**self.good, "format": 1}, {**self.good, "head": "master"},
                    {**self.good, "projects": []}, {**self.good, "projects": [{"pom": "pom.xml", "auto": False, "sides": {}}]},
                    {**self.good, "lines": ["many"]}, lists({}, {}, statuses=("ok", "all good"))):
            with self.subTest(raw=str(raw)[:40]), self.assertRaises(bot.BadData):
                loaded(raw)

    def test_strange_paths_do_not_reach_the_comment(self):
        raw = copy.deepcopy(self.good)
        raw["changed_poms"] = raw["unchecked"] = ["`@everyone`/pom.xml"]
        after = raw["projects"][0]["sides"]["after"]
        after["modules"] = {"módulo @everyone": after["modules"]["."]}
        raw["projects"].append(project({}, {}, pom="`@everyone`/pom.xml", auto=True))
        _, body = text(raw)
        self.assertIn("(путь с особыми знаками)", body)
        self.assertNotIn("@everyone", body)

    def test_failed_side_never_says_nothing_changed(self):
        for statuses in (("maven-failed", "ok"), ("ok", "timeout"), ("ok", "empty")):
            news, body = text(lists({}, {}, statuses=statuses))
            self.assertTrue(news)
            self.assertIn("Не смог построить", body)
            self.assertNotIn("Библиотеки те же", body)

    def test_comment_fits_the_limit(self):
        def side(version):
            return {".": module("app", *(dep(f"org.group{i}.{'x' * 60}:lib-{'y' * 60}", version) for i in range(900)))}
        _, body = text(lists(side("1.0"), side("2.0")))
        self.assertLess(len(body), 65_536)
        self.assertIn("Не поместилось строк", body)
        self.assertTrue(body.rstrip().endswith("</sub>"))


def sample():
    """The made-up project from the README: a shop, its checkout, warehouse and spreadsheets. One for both languages."""
    def platform(version):
        return [dep(f"com.example.platform:{x}", version) for x in ("core", "web", "data", "boot")]
    root = {".": module("shop")}
    before = {**root, "checkout": module("checkout", *platform("4.1.0"), dep("com.example.fonts:metrics", "7.5.0"),
                                         dep("com.example.mail:client", "5.2.1"), dep("com.example.trial:journal", "1.0", "test"),
                                         dep("com.example.storage:files", "1.4.0")), "warehouse": module("warehouse")}
    excel = "com.example.sheets:excel"
    after = {**root, "checkout": module("checkout", *platform("4.2.0"), dep("com.example.fonts:metrics", "7.3.0", via=excel),
                                        dep("com.example.mail:client", "6.0.0"), dep("com.example.trial:journal", "1.1", "test"),
                                        dep("com.example.storage:files", "1.4.0"), dep(excel, "5.4"),
                                        dep("com.example.sheets:charts", "1.8", via=excel)),
             "warehouse": module("warehouse", dep("com.example.storage:files", "1.6.0"))}
    return lists(before, after, changed=("pom.xml", "checkout/pom.xml"), lines=(31, 2))


class Languages(unittest.TestCase):
    README = (("en", "README.md"), ("ru", "README.ru.md"))
    CYRILLIC = re.compile(r"[\u0400-\u04ff]")

    def setUp(self):
        self.addCleanup(bot.speak, "ru")

    def test_every_phrase_exists_in_both_languages(self):
        for key, (english, russian) in bot.WORDS.items():
            with self.subTest(key):
                many_forms = isinstance(english, tuple)
                self.assertEqual((len(english), len(russian)) if many_forms else (2, 3), (2, 3))
                texts = [*english, *russian] if many_forms else [english, russian]
                self.assertEqual(len({tuple(sorted(re.findall(r"\{\w*\}", t))) for t in texts}), 1, "placeholders differ")
                self.assertTrue(all(texts))
                self.assertNotRegex("".join(english), self.CYRILLIC)
                self.assertRegex("".join(russian), self.CYRILLIC if key not in ("size", "two-commits") else ".")

    def test_every_phrase_is_used(self):
        code = (ROOT / "verdandi.py").read_text(encoding="utf-8")
        logic = code[:code.index("WORDS = {")] + code[code.index("def main("):]
        for key in bot.WORDS:
            self.assertRegex(logic.replace('f"failed-{side}"', '"failed-before" "failed-after"'), f"[\"']{key}[\"']")

    def test_count_forms(self):
        for language, words in (("ru", {1: "1 библиотека", 3: "3 библиотеки", 5: "5 библиотек", 11: "11 библиотек",
                                        12: "12 библиотек", 21: "21 библиотека", 104: "104 библиотеки"}),
                                ("en", {1: "1 library", 2: "2 libraries", 21: "21 libraries"})):
            bot.speak(language)
            self.assertEqual({n: bot.count("libraries", n) for n in words}, words)

    def test_readme_shows_what_the_bot_really_writes(self):
        for language, file in self.README:
            bot.speak(language)
            quote = re.findall(r"(?:^> ?.*\n)+", (ROOT / file).read_text(encoding="utf-8"), re.M)
            shown = next(q for q in quote if bot.say("title") in q)
            shown = "\n".join(line.removeprefix(">").removeprefix(" ") for line in shown.splitlines())
            body = text(sample())[1]
            self.assertEqual(shown.strip(), body[len(bot.MARKER):body.index("<details>")].strip(), file)

    def test_pages_speak_of_the_same_settings(self):
        settings = re.findall(r"^  ([a-z-]+):\n    description", (ROOT / "action.yml").read_text(encoding="utf-8"), re.M)
        self.assertIn("language", settings)
        for file in ("docs/settings.md", "docs/ru/settings.md"):
            page = (ROOT / file).read_text(encoding="utf-8")
            self.assertEqual([x for x in settings if f"| `{x}` |" not in page], [], file)

    def test_english_comment_has_no_russian(self):
        """Everything the bot can say, in English: not a single Russian letter."""
        bot.speak("en")
        jackson = [dep("com.fasterxml.jackson.core:jackson-databind", "2.21.9"),
                   dep("com.fasterxml.jackson.core:jackson-core", "2.18.6")]
        side = {"a": module("a", dep("org.lib:io", "1"), *jackson), "b": module("b", dep("org.lib:io", "2"))}
        mock_lib = "org.lib:mock"
        raws = [sample(), lists(side, side), lists({}, {}, ("timeout", "maven-failed")), lists({}, side),
                lists({"a": module("a", dep(mock_lib, "1", "test"))}, {"a": module("a", dep(mock_lib, "1")), "b": module("b")}),
                many(project({}, side, ("absent", "ok")), project(side, {}, ("ok", "absent"), "b/pom.xml"),
                     project(side, side, pom="café/pom.xml"), project({}, {}, ("absent", "absent"), "d/pom.xml"),
                     project({}, {}, ("ok", "empty"), "e/pom.xml", True), changed=(), unchecked=["x/pom.xml"] * 9)]
        bodies = "\n".join(bot.render(loaded(raw), "https://example.test/1", "c" * 40)[1] for raw in raws)
        self.assertNotRegex(bodies, self.CYRILLIC)
        for words in ("### What actually changed", "**New version: 7 of 8 · added 2 · removed 0 · downgraded 1**",
                      "Edit: 2 `pom.xml` files, +31 −2. Of the new versions: in the product — 6, tests only — 1.",
                      "Same libraries: 3 before the edit and 3 after, versions match",
                      "`com.example.platform` (4 libraries) 4.1.0 → 4.2.0",
                      "Could not list the libraries **before** the edit: Maven ran out of time", "From tests into the product",
                      "Families out of step before this edit too: Jackson 2", "**Jackson 2** family is out of step",
                      "**New project, libraries: 3**", "**Not checked:** `e/pom.xml`", "`x/pom.xml` — this `pom.xml` is not",
                      "Edit: no `pom.xml` touched.",
                      "(path with special characters)", "and its merge with commit `cccccccc` · [run](https://example.test/1)"):
            self.assertIn(words, bodies)

    def test_default_is_english(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.dict(os.environ, clear=True), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            path = Path(folder, "lists.json")
            path.write_text(json.dumps(sample()), encoding="utf-8")
            for more in ((), ("--language", "ru")):
                self.assertEqual(bot.main(["comment", "--data", str(path), *more]), 0)
        english, russian = out.getvalue().split("### Что приехало")
        self.assertIn("### What actually changed", english)
        self.assertNotRegex(english, self.CYRILLIC)
        self.assertIn("Сменили версию: 7 из 8", russian)


class Example(unittest.TestCase):
    """example/verdandi.yml points to a real commit of this repository, and that commit knows everything the example passes."""

    def setUp(self):
        page = (ROOT / "example" / "verdandi.yml").read_text(encoding="utf-8")
        self.calls = re.findall(r"uses: Hammerhall/hammerhall-verdandi@(\S+) # (.+)\n +with:\n((?: {10}.+\n)+)", page)
        self.assertEqual(len(self.calls), page.count("hammerhall-verdandi@"))

    def git(self, *args):
        return subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True, check=False, encoding="utf-8")

    def test_both_jobs_call_one_full_sha(self):
        self.assertEqual([re.search(r"mode: (\w+)", settings)[1] for _, _, settings in self.calls], ["collect", "comment"])
        shas = {sha for sha, _, _ in self.calls}
        self.assertEqual(len(shas), 1)
        self.assertRegex(shas.pop(), r"^(?!0{40})[0-9a-f]{40}$")

    def test_example_and_readmes_name_one_release(self):
        named = [re.findall(r"hammerhall-verdandi@(\S+) # (.+)", (ROOT / file).read_text(encoding="utf-8"))
                 for file in ("example/verdandi.yml", "README.md", "README.ru.md")]
        self.assertEqual([len(found) for found in named], [2, 2, 2])
        self.assertEqual(len({pair for found in named for pair in found}), 1)
        self.assertRegex(named[0][0][1], r"^v\d+\.\d+\.\d+$")

    def test_readmes_carry_the_same_file(self):
        """The README asks to copy the whole file, so this must be the same file, to the letter."""
        example = (ROOT / "example" / "verdandi.yml").read_text(encoding="utf-8")
        for file, page_language in (("README.md", "en # or ru"), ("README.ru.md", "ru")):
            shown = re.search(r"^```yaml\n(.+?)^```$", (ROOT / file).read_text(encoding="utf-8"), re.M | re.S)[1]
            self.assertEqual(shown, example.replace("language: en # or ru", f"language: {page_language}"), file)

    def test_commit_is_real_and_understands_the_example(self):
        if self.git("rev-parse", "--is-shallow-repository").stdout.strip() != "false":
            if os.environ.get("CI"):
                self.fail("the whole history is needed: actions/checkout with fetch-depth: 0")
            self.skipTest("no Git history, so the commit cannot be checked")
        for sha, words, settings in self.calls:
            found = self.git("merge-base", "--is-ancestor", sha, "HEAD")
            self.assertEqual(found.returncode, 0, f"no commit {sha} in the history")
            action = self.git("show", f"{sha}:action.yml").stdout
            for setting in re.findall(r"^ {10}([a-z-]+):", settings, re.M):
                self.assertIn(f"\n  {setting}:\n", action, f"{sha[:8]} does not know the setting {setting}")
            if version := re.search(r"v\d+\.\d+\.\d+", words):
                tagged = self.git("rev-parse", f"{version[0]}^{{commit}}").stdout.strip()
                self.assertEqual(tagged, sha, f"the tag {version[0]} is not on this commit")


class Pages(unittest.TestCase):
    """Pages: links inside the repository lead to what exists, and every page in docs has a pair in the other language."""

    @staticmethod
    def anchors(page):
        titles = re.findall(r"^#+ (.+)$", re.sub(r"^```.*?^```$", "", page, flags=re.M | re.S), re.M)
        return {re.sub(r"[^\w\- ]", "", title.lower()).replace(" ", "-") for title in titles}

    def test_links_lead_somewhere(self):
        pages = [*ROOT.glob("*.md"), *(ROOT / "docs").rglob("*.md")]
        self.assertGreater(len(pages), 10)
        for page in pages:
            words = page.read_text(encoding="utf-8")
            for link in re.findall(r"\]\(([^)\s]+)\)|(?:href|src|srcset)=\"([^\"]+)\"", words):
                path, _, anchor = "".join(link).partition("#")
                if re.match(r"https?:", path):
                    continue
                with self.subTest(page=page.name, link=link):
                    target = (page.parent / path).resolve() if path else page
                    self.assertTrue(target.is_file())
                    if anchor:
                        self.assertIn(anchor, self.anchors(target.read_text(encoding="utf-8")))

    def test_every_page_has_a_pair(self):
        english, russian = ({p.name for p in (ROOT / folder).glob("*.md")} for folder in ("docs", "docs/ru"))
        self.assertEqual(english, russian)


class Marketplace(unittest.TestCase):
    """What GitHub Marketplace wants from action.yml. The colours and icons are from the GitHub documentation, 2026-12-31."""
    COLORS = ("white", "black", "yellow", "blue", "green", "orange", "red", "purple", "gray-dark")

    def test_name_icon_and_color(self):
        page = (ROOT / "action.yml").read_text(encoding="utf-8")
        self.assertEqual(re.findall(r"^name: (.+)$", page, re.M), ["Hammerhall Verdandi"])  # plain Verdandi is taken
        self.assertLess(len(re.search(r"^description: (.+)$", page, re.M)[1]), 125)  # Marketplace accepts nothing longer
        icon, color = re.search(r"^branding:\n  icon: (\S+)\n  color: (\S+)\n", page, re.M).groups()
        self.assertIn(icon, (ROOT / "tests" / "icons.txt").read_text(encoding="utf-8").split())
        self.assertIn(color, self.COLORS)


class Changelog(unittest.TestCase):
    def test_both_languages_name_the_same_versions(self):
        english, russian = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8").split("\n# ")
        versions = [re.findall(r"^## (v\S+)", part, re.M) for part in (english, russian)]
        self.assertEqual(versions[0], versions[1])
        self.assertGreater(len(versions[0]), 0)


class FakeGitHub:
    def __init__(self, comments=(), error=None):
        self.comments, self.error, self.calls = list(comments), error, []

    def __call__(self, token, repository, api):
        return self

    def call(self, method, path, body=None):
        self.calls.append((method, path))
        if self.error:
            raise urllib.error.HTTPError(path, self.error, "forbidden", None, None)
        if method == "GET":
            page = int(path.rsplit("=", 1)[1])
            return self.comments[(page - 1) * 100:page * 100]
        return {}

    own_comment = bot.GitHub.own_comment


class Comment(unittest.TestCase):
    LOGIN = "github-actions[bot]"

    def run_comment(self, github, raw=None, fork=False, when="changes", number=7, commit="c" * 40):
        raw = raw or lists({".": module("app", dep("org.lib:a", "1.0"))}, {".": module("app", dep("org.lib:a", "2.0"))})
        with tempfile.TemporaryDirectory() as folder:
            data, event, summary = Path(folder, "s.json"), Path(folder, "e.json"), Path(folder, "summary.md")
            data.write_text(json.dumps(raw), encoding="utf-8")
            repo = "stranger/example" if fork else "acme/example"
            pull = {"number": number, "head": {"sha": commit, "repo": {"full_name": repo}}}
            event.write_text(json.dumps({"pull_request": pull}))
            env = {"GITHUB_REPOSITORY": "acme/example", "GITHUB_EVENT_PATH": str(event), "GITHUB_TOKEN": "t",
                   "GITHUB_STEP_SUMMARY": str(summary)}
            args = mock.Mock(data=str(data), when=when, login=self.LOGIN)
            with contextlib.redirect_stdout(io.StringIO()) as out:
                code = bot.comment(args, env, github)
            return code, out.getvalue(), summary.read_text(encoding="utf-8") if summary.exists() else ""

    def mine(self, body="old", login=LOGIN, number=5):
        return {"id": number, "user": {"login": login}, "body": f"{bot.MARKER}\n{body}"}

    def writes(self, github):
        return [call for call in github.calls if call[0] != "GET"]

    def test_first_time_creates(self):
        github = FakeGitHub()
        code, _, summary = self.run_comment(github)
        self.assertEqual((code, self.writes(github)), (0, [("POST", "/issues/7/comments")]))
        self.assertIn("Что приехало", summary)

    def test_author_sees_their_own_commit(self):
        base = f"сравнил `{'a' * 8}` и"
        for commit, words in (("c" * 40, f"{base} его слияние с коммитом `{'c' * 8}`"),
                              (HEAD, f"{base} `{'b' * 8}`"),              # the commit itself was built, not a merge
                              ("`@alice`", f"{base} `{'b' * 8}`"), (None, f"{base} `{'b' * 8}`")):
            _, _, summary = self.run_comment(FakeGitHub(), commit=commit)
            self.assertIn(words, summary, commit)
            self.assertNotIn("alice", summary)

    def test_second_time_updates_the_same_one(self):
        github = FakeGitHub([{"id": 1, "user": {"login": "alice"}, "body": "ok"}, self.mine()])
        self.run_comment(github)
        self.assertEqual(self.writes(github), [("PATCH", "/issues/comments/5")])

    def test_own_comment_is_found_on_the_second_page(self):
        github = FakeGitHub([{"id": i, "user": {"login": "alice"}, "body": "ok"} for i in range(150)] + [self.mine(number=900)])
        self.run_comment(github)
        self.assertEqual(self.writes(github), [("PATCH", "/issues/comments/900")])

    def test_foreign_comment_with_our_mark_is_not_touched(self):
        github = FakeGitHub([self.mine(login="mallory")])
        self.run_comment(github)
        self.assertEqual(self.writes(github), [("POST", "/issues/7/comments")])

    def test_nothing_changed_is_silent_but_old_comment_is_corrected(self):
        side = {".": module("app", dep("org.lib:a", "1.0"))}
        quiet = FakeGitHub()
        _, _, summary = self.run_comment(quiet, lists(side, side))
        self.assertEqual(self.writes(quiet), [])
        self.assertIn("Библиотеки те же", summary)
        old = FakeGitHub([self.mine()])
        self.run_comment(old, lists(side, side))
        self.assertEqual(self.writes(old), [("PATCH", "/issues/comments/5")])
        always = FakeGitHub()
        self.run_comment(always, lists(side, side), when="always")
        self.assertEqual(self.writes(always), [("POST", "/issues/7/comments")])

    def test_fork_goes_to_the_summary_only(self):
        github = FakeGitHub()
        code, out, summary = self.run_comment(github, fork=True)
        self.assertEqual((code, github.calls), (0, []))
        self.assertIn("PR из форка", out)
        self.assertIn("Сменили версию: 1 из 1", summary)

    def test_no_rights_does_not_make_the_pr_red(self):
        code, out, summary = self.run_comment(FakeGitHub(error=403))
        self.assertEqual(code, 0)
        self.assertIn("pull-requests: write", out)
        self.assertIn("Что приехало", summary)

    def test_bad_file_writes_nothing(self):
        github = FakeGitHub()
        code, _, summary = self.run_comment(github, {"format": 1})
        self.assertEqual((code, github.calls, summary), (1, [], ""))


class Desk(http.server.BaseHTTPRequestHandler):
    """A tiny GitHub: remembers comments and asks for a token."""

    store: ClassVar[list] = []

    def answer(self):
        length = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(length))["body"] if length else None
        if self.headers["Authorization"] != "Bearer t":
            self.send_response(403)
            self.end_headers()
            return
        if self.command == "POST":
            self.store.append({"id": len(self.store) + 1, "user": {"login": Comment.LOGIN}, "body": body})
        elif self.command == "PATCH":
            self.store[int(self.path.rsplit("/", 1)[1]) - 1]["body"] = body
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps(self.store if self.command == "GET" else self.store[-1]).encode())

    do_GET = do_POST = do_PATCH = answer

    def log_message(self, *args):
        pass


class RealHttp(unittest.TestCase):
    def test_three_pushes_leave_one_comment(self):
        Desk.store.clear()
        server = http.server.HTTPServer(("127.0.0.1", 0), Desk)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        api = bot.GitHub("t", "acme/example", f"http://127.0.0.1:{server.server_port}")
        with mock.patch.dict(os.environ, {"no_proxy": "127.0.0.1", "NO_PROXY": "127.0.0.1"}):
            said = [bot.publish(api, 7, f"{bot.MARKER}\n{body}", True, "changes", Comment.LOGIN)
                    for body in ("first", "second", "second")]
        self.assertEqual(said, ["log-created", "log-updated", "log-same"])
        self.assertEqual([c["body"] for c in Desk.store], [f"{bot.MARKER}\nsecond"])


def command(mode):
    """The command of a job: the very line from action.yml that the runner will start."""
    found = re.findall(r"run: >-\n((?: {8}.*\n)+)", (ROOT / "action.yml").read_text(encoding="utf-8"))
    return next(" ".join(block.split()) for block in found if f'verdandi.py" {mode}' in block)


class Refusal(http.server.BaseHTTPRequestHandler):
    """A GitHub that does not let the bot write; the answers are like the real ones."""
    calls: ClassVar[list] = []
    mode = ""

    def answer(self):
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        self.calls.append(self.command)
        if self.mode == "hang up":
            self.connection.close()
            return
        code, body = 200, "[]"
        if self.mode == "not JSON":
            body = "<html>Unicorn!</html>"
        elif self.mode == "nothing allowed" or self.command != "GET":
            code, body = 403, json.dumps({"message": "Resource not accessible by integration", "status": "403"})
        self.send_response(code)
        self.end_headers()
        self.wfile.write(body.encode())

    do_GET = do_POST = do_PATCH = answer

    def log_message(self, *args):
        pass


class NoRights(unittest.TestCase):
    """A fork, or a token without the right to write: the check is green, the result is in the run summary."""

    def setUp(self):
        Refusal.calls.clear()
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Refusal)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def job(self, mode="", head_repo="acme/example", language="ru"):
        """The whole second job: the event, the variables of the runner and the command from action.yml."""
        Refusal.mode = mode
        with tempfile.TemporaryDirectory() as folder:
            temp = Path(folder)
            (temp / "verdandi").mkdir()
            (temp / "verdandi" / "lists.json").write_text(json.dumps(sample()), encoding="utf-8")
            repo = {"full_name": head_repo, "fork": head_repo != "acme/example"} if head_repo else None
            event = {"action": "opened", "number": 7, "repository": {"full_name": "acme/example"},
                     "pull_request": {"number": 7, "head": {"ref": "main", "sha": "c" * 40, "repo": repo}}}
            (temp / "event.json").write_text(json.dumps(event), encoding="utf-8")
            env = {"PATH": os.environ["PATH"], "GITHUB_ACTION_PATH": str(ROOT), "RUNNER_TEMP": folder, "WHEN": "changes",
                   "SPEAK": language, "GITHUB_TOKEN": "t", "GITHUB_EVENT_PATH": str(temp / "event.json"),
                   "GITHUB_REPOSITORY": "acme/example", "GITHUB_STEP_SUMMARY": str(temp / "summary.md"),
                   "GITHUB_SERVER_URL": "https://example.test", "GITHUB_RUN_ID": "5", "NO_PROXY": "127.0.0.1",
                   "GITHUB_API_URL": f"http://127.0.0.1:{self.server.server_port}", "PYTHONIOENCODING": "utf-8"}
            done = subprocess.run(["bash", "-e", "-o", "pipefail", "-c", command("comment")], env=env, capture_output=True,
                                  text=True, check=False, encoding="utf-8")
            self.assertNotIn("Traceback", done.stderr)
            return done.returncode, done.stdout, (temp / "summary.md").read_text(encoding="utf-8")

    def test_fork(self):
        # a fork with the same name, a fork with another name, and a fork that has been deleted
        for head_repo in ("stranger/example", "stranger/example-2", None):
            code, out, summary = self.job(head_repo=head_repo)
            self.assertEqual((code, Refusal.calls), (0, []), head_repo)  # GitHub is not even called
            self.assertIn("::notice::PR из форка", out)
            self.assertIn("Сменили версию: 7 из 8", summary)
            self.assertIn("его слияние с коммитом `cccccccc`", summary)

    def test_read_only_token(self):
        for mode, calls in (("", ["GET", "POST"]), ("nothing allowed", ["GET"])):  # a public repository, a private one
            Refusal.calls.clear()
            code, out, summary = self.job(mode)
            self.assertEqual((code, Refusal.calls), (0, calls))
            self.assertIn("::warning::GitHub ответил 403, комментария нет", out)
            self.assertIn("pull-requests: write", out)
            self.assertIn("Сменили версию: 7 из 8", summary)

    def test_github_in_trouble_is_not_our_red(self):
        for mode, words in (("not JSON", "JSONDecodeError"), ("hang up", "RemoteDisconnected")):  # once turned it red
            code, out, summary = self.job(mode)
            self.assertEqual(code, 0, mode)
            self.assertIn(f"::warning::GitHub не ответил как надо ({words})", out)
            self.assertIn("Сменили версию: 7 из 8", summary)

    def test_same_words_in_english(self):
        self.assertIn("::warning::GitHub answered 403, no comment", self.job(language="en")[1])
        self.assertIn("::notice::Pull request from a fork", self.job(head_repo="stranger/example", language="en")[1])


FAKE_MVN = r'''#!/usr/bin/env python3
"""Stands in for Maven: reads the list from deps.json next to pom.xml and puts the tree where the plugin would."""
import json, os, sys
root = os.path.dirname(sys.argv[sys.argv.index("-f") + 1])
name = next(a.split("=", 1)[1] for a in sys.argv if a.startswith("-DoutputFile="))
if os.path.exists(os.path.join(root, "BROKEN")):
    print("[ERROR] ::error::broken"); sys.exit(1)
for folder, inner, files in os.walk(root):
    if folder != root and "STANDALONE" in files:  # not a module of this build
        inner.clear(); continue
    if "deps.json" in files:
        kids = [dict(groupId="org.lib", artifactId=a, version=v, type="jar", scope="compile", classifier="", optional="false")
                for a, v in json.load(open(os.path.join(folder, "deps.json"))).items()]
        tree = dict(groupId="com.example", artifactId=os.path.basename(folder), version="1", type="jar", scope="",
                    classifier="", optional="false", children=kids)
        json.dump(tree, open(os.path.join(folder, name), "w"))
'''


class Collect(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.repo = self.root / "repo"
        self.mvn = self.root / "mvn"
        self.mvn.write_text(FAKE_MVN)
        self.mvn.chmod(0o755)
        self.repo.mkdir()
        self.git("init", "-q", "-b", "main")
        self.save({"pom.xml": "<p/>\n", "app/pom.xml": "<a/>\n", "app/deps.json": '{"a": "1.0"}', "tools/pom.xml": "<t/>\n",
                   "tools/deps.json": '{"t": "1.0"}', "tools/STANDALONE": ""})

    def git(self, *args):
        return subprocess.run(["git", "-C", str(self.repo), "-c", "user.name=t", "-c", "user.email=t@example.test", *args],
                              check=True, capture_output=True, text=True).stdout

    def save(self, files):
        for path, body in files.items():
            (self.repo / path).parent.mkdir(parents=True, exist_ok=True)
            (self.repo / path).write_text(body)
        self.git("add", "-A")
        self.git("commit", "-qm", "edit")

    def collect(self, *more):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            code = bot.main(["collect", "--repo", str(self.repo), "--out", str(self.root / "out"), "--mvn", str(self.mvn),
                             "--language", "ru", *more])
        return code, out.getvalue(), bot.load(self.root / "out" / "lists.json")

    def test_merge_is_compared_with_its_first_parent(self):
        self.git("checkout", "-qb", "feature")
        self.save({"app/pom.xml": "<b/>\n", "app/deps.json": '{"a": "2.0"}', "tools/pom.xml": "<u/>\n"})
        self.git("checkout", "-q", "main")
        self.save({"elsewhere/pom.xml": "<c/>\n"})  # came to the main branch without us and must stay out of the comparison
        self.git("merge", "-q", "--no-ff", "-m", "merge", "feature")
        code, _, data = self.collect()
        self.assertEqual(code, 0)
        self.assertEqual(data["changed"], 2)
        self.assertEqual(data["lines"], [2, 2])
        diff = bot.compare(data["projects"][0])
        self.assertEqual([(c[0][1], c[1], c[2]) for c in diff["changed"]], [("a", ["1.0"], ["2.0"])])
        self.assertEqual(self.git("worktree", "list").count("\n"), 1)
        self.assertEqual(self.git("status", "--short"), "")

    def test_pom_that_git_calls_binary(self):
        """Git does not count lines in such a file, but that does not stop the bot from listing the libraries."""
        self.save({".gitattributes": "pom.xml binary\n", "app/pom.xml": "<b/>\n", "app/deps.json": '{"a": "2.0"}'})
        _, _, data = self.collect()
        self.assertEqual((data["changed"], data["lines"]), (1, [0, 0]))
        self.assertIn(" 1.0 → 2.0", bot.render(data)[1])

    def test_failed_maven_is_reported_not_hidden(self):
        self.save({"app/pom.xml": "<b/>\n", "BROKEN": ""})
        code, out, data = self.collect()
        self.assertEqual(code, 0)
        self.assertEqual(data["projects"][0]["sides"]["after"]["status"], "maven-failed")
        self.assertIn("не построен", out)
        self.assertNotIn("[ERROR] ::error::", out)  # the Maven log must not give commands to the runner
        self.assertIn("Не смог построить список библиотек **после**", bot.render(data)[1])

    def shape(self, data):
        return [(p["pom"], p["auto"], *(s["status"] for s in p["sides"].values())) for p in data["projects"]]

    def test_project_outside_the_build_is_checked_by_itself(self):
        self.save({"app/pom.xml": "<b/>\n", "tools/pom.xml": "<u/>\n", "tools/deps.json": '{"t": "2.0"}'})
        _, _, data = self.collect()
        self.assertEqual(self.shape(data), [("pom.xml", False, "ok", "ok"), ("tools/pom.xml", True, "ok", "ok")])
        self.assertEqual(data["unchecked"], [])
        self.assertIn("`org.lib:t` 1.0 → 2.0", bot.render(data)[1])

    def test_untouched_project_outside_the_build_is_not_run(self):
        self.save({"app/pom.xml": "<b/>\n"})
        self.assertEqual(self.shape(self.collect()[2]), [("pom.xml", False, "ok", "ok")])

    def test_list_of_poms(self):
        self.save({"app/pom.xml": "<b/>\n"})
        for value in ("pom.xml, tools/pom.xml", "pom.xml\n./tools/pom.xml\n", "pom.xml,app/pom.xml,tools/pom.xml,tools/pom.xml"):
            shape = self.shape(self.collect("--pom", value)[2])  # app is a module of the root, so it is not built twice
            self.assertEqual(shape, [("pom.xml", False, "ok", "ok"), ("tools/pom.xml", False, "ok", "ok")], value)
        for value in ("../elsewhere/pom.xml", "/etc/pom.xml", "a/../../pom.xml", " , "):
            with self.assertRaisesRegex(SystemExit, "^pom: "):  # our own refusal, not some error from Git
                self.collect("--pom", value)

    def test_first_job_as_the_runner_starts_it(self):
        self.save({"app/pom.xml": "<b/>\n", "app/deps.json": '{"a": "2.0"}'})
        temp = self.root / "folder with a space"
        temp.mkdir()
        env = {"PATH": os.environ["PATH"], "HOME": str(self.root), "GITHUB_ACTION_PATH": str(ROOT), "RUNNER_TEMP": str(temp),
               "GITHUB_WORKSPACE": str(self.repo), "BASE": "HEAD^1", "POM": "pom.xml\ntools/pom.xml\n", "MAVEN": str(self.mvn),
               "TIMEOUT": "60", "SPEAK": "en", "PYTHONIOENCODING": "utf-8"}
        done = subprocess.run(["bash", "-e", "-o", "pipefail", "-c", command("collect")], env=env, capture_output=True, text=True,
                              check=False, encoding="utf-8")
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertIn("tools/pom.xml, after: ok, modules: 1", done.stdout)
        self.assertEqual(len(bot.load(temp / "verdandi" / "lists.json")["projects"]), 2)

    def test_broken_main_build_does_not_stop_the_others(self):
        self.save({"BROKEN": "", "app/pom.xml": "<b/>\n"})
        _, _, data = self.collect("--pom", "pom.xml,tools/pom.xml")
        self.assertEqual(self.shape(data), [("pom.xml", False, "ok", "maven-failed"), ("tools/pom.xml", False, "ok", "ok")])

    def test_new_project_and_template_that_does_not_build(self):
        self.save({"trial/pom.xml": "<n/>\n", "trial/deps.json": '{"n": "1"}', "trial/STANDALONE": "",
                   "template/pom.xml": "<s/>\n", "template/BROKEN": "", "template/x/pom.xml": "<x/>\n"})
        _, _, data = self.collect()
        self.assertEqual(self.shape(data)[1:], [("template/pom.xml", True, "absent", "maven-failed"),
                                                ("trial/pom.xml", True, "absent", "ok")])
        self.assertEqual(data["unchecked"], [])  # template/x is inside the failed build, which has been reported already
        _, body = bot.render(data)
        self.assertIn("Новый проект: библиотек 1", body)
        self.assertIn("`template/pom.xml` — не входит в основную сборку, а отдельно не построился", body)

    def test_extra_projects_have_a_limit(self):
        self.save({f"p{i}/{name}": body for i in range(8)
                   for name, body in (("pom.xml", "<n/>\n"), ("deps.json", '{"n": "1"}'), ("STANDALONE", ""))})
        _, _, data = self.collect()
        self.assertEqual(len(data["projects"]), 1 + bot.MAX_AUTO)
        self.assertEqual(data["unchecked"], ["p5/pom.xml", "p6/pom.xml", "p7/pom.xml"])
        with mock.patch.object(bot, "AUTO_SECONDS", 0):
            self.assertEqual(len(self.collect()[2]["projects"]), 1)

    def test_busy_repository_is_retried_twice(self):
        self.mvn.write_text("#!/bin/sh\necho 'status code: 429, reason phrase: Too Many Requests (429)'\nexit 1\n")
        with mock.patch.object(bot.time, "sleep") as sleep, open(self.root / "log", "w+", encoding="utf-8") as log:
            status = bot.run_maven(str(self.mvn), self.repo, "pom.xml", "x.json", log, 30)
        pauses = [c.args[0] for c in sleep.call_args_list if c.args[0] >= 1]  # the tiny pauses belong to subprocess itself
        self.assertEqual((status, pauses), ("maven-failed", [60, 180]))

    def test_no_maven(self):
        with open(self.root / "log", "w+", encoding="utf-8") as log:
            self.assertEqual(bot.run_maven("/no/such/mvn", self.repo, "pom.xml", "x.json", log, 30), "no-maven")


if __name__ == "__main__":
    os.environ.pop("GITHUB_STEP_SUMMARY", None)
    unittest.main()
