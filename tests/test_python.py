"""Python: uv.lock, poetry.lock, Pipfile.lock, pylock.toml, requirements.txt. All projects and packages are made up."""
import contextlib
import hashlib
import io
import json
import re
import subprocess
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import comparison
import test_verdandi as common
import verdandi as bot
from ecosystems import KINDS, python, uv

ROOT = Path(__file__).resolve().parents[1]
PYPI, FILES = "https://pypi.org/simple", "https://files.pythonhosted.org/packages/aa"
COMMIT, OTHER = "a1" * 20, "b2" * 20


def setUpModule():
    bot.speak("ru")


def digest(word):
    return hashlib.sha256(word.encode()).hexdigest()


def package(name, version, needs="", source=f'registry = "{PYPI}"', wheel=True, sdist=True, server=FILES, salt="", more=""):
    """A uv.lock record about a package. needs is written as in the file itself: { name = "b" }, …"""
    def file(ending):
        title = f"{name.replace('-', '_')}-{version}{ending}"
        return f'{{ url = "{server}/{title}", hash = "sha256:{digest(title + salt)}", size = 1 }}'
    text = f'[[package]]\nname = "{name}"\nversion = "{version}"\nsource = {{ {source} }}\n'
    text += f"dependencies = [{needs}]\n" if needs else ""
    text += f"sdist = {file('.tar.gz')}\n" if sdist else ""
    return text + (f"wheels = [{file('-py3-none-any.whl')}]\n" if wheel else "") + more


def names(*found):
    return ", ".join(f'{{ name = "{name}" }}' for name in found)


def locked(*packages, needs="", dev="", more=""):
    """A whole uv.lock: the project itself asks for needs, and for development, for dev."""
    own = (f'[[package]]\nname = "example"\nversion = "0.1"\nsource = {{ virtual = "." }}\ndependencies = [{needs}]\n{more}\n'
           f'[package.dev-dependencies]\ndev = [{dev}]\n')
    return "\n".join(['version = 1\nrevision = 3\nrequires-python = ">=3.11"\n', own, *packages])


def raw_project(kind, path, before, after, beside=(None, None)):
    def data(text):
        return text.encode() if isinstance(text, str) else text
    return comparison.read_project(kind, path, [3, 1], {"before": data(before), "after": data(after)},
                               {side: data(text) for side, text in zip(("before", "after"), beside, strict=True)})


def compared(before, after, path="uv.lock", beside=(None, None)):
    raw = raw_project("uv" if path.endswith("uv.lock") else "pip", path, before, after, beside)
    project = comparison.load({"projects": [json.loads(json.dumps(raw))], "unread": []})["projects"][0]
    return project, comparison.compare(project)


def lists(*projects):
    return {"format": bot.FORMAT, "base": "a" * 40, "head": "b" * 40, "changed_poms": [], "lines": [0, 0], "projects": [],
            "unchecked": [], "lists": {"projects": list(projects), "unread": []}}


def said(before, after, path="uv.lock", beside=(None, None)):
    kind = "uv" if path.endswith("uv.lock") else "pip"
    return bot.render(common.loaded(lists(raw_project(kind, path, before, after, beside))))


def called(rows):
    return [row["name"] for row in rows]


def sample():
    """The made-up project from the pages docs/python.md and docs/ru/python.md."""
    def side(api, routes, model, tools, fast, **salt):
        return locked(package("example-api", api, names("example-routes", "example-model")), package("example-routes", routes),
                      package("example-model", model), package("example-dates", "2.9.0", **salt),
                      package("example-tools", tools, names("example-fast")), package("example-fast", fast, wheel=fast < "1.5"),
                      needs=names("example-api", "example-dates"), dev=names("example-tools"))
    raw = raw_project("uv", "uv.lock", side("0.110.0", "0.36.3", "2.6.4", "8.2.0", "1.4.0"),
                      side("0.115.2", "0.40.0", "2.9.2", "8.3.3", "1.5.0", server="https://files.example.org/packages", salt="x"))
    return lists({**raw, "lines": [74, 52]})


class Versions(unittest.TestCase):
    def test_order_is_the_one_of_pep_440(self):
        ladder = ["1.0.dev456", "1.0a1", "1.0a2.dev456", "1.0a12.dev456", "1.0a12", "1.0b1.dev456", "1.0b2",
                  "1.0b2.post345.dev456",
                  "1.0b2.post345", "1.0rc1.dev456", "1.0rc1", "1.0", "1.0+abc.5", "1.0+abc.7", "1.0+5", "1.0.post456.dev34",
                  "1.0.post456", "1.0.15", "1.1.dev1", "1!0.1"]  # the example from PEP 440 itself
        self.assertEqual(sorted(reversed(ladder), key=python.order), ladder)
        self.assertEqual(python.order("1.0"), python.order("1.0.0"))
        self.assertLess(python.order("not a version"), python.order("0"))

    def test_one_version_has_one_spelling(self):
        for text, short in (("v1.0-RC.1", "1.0rc1"), ("1.0alpha", "1.0a0"), ("1.0-1", "1.0.post1"), ("2024.01.05", "2024.1.5"),
                            ("1!2.0+CU-12_1", "1!2.0+cu.12.1"), ("0!1.0", "1.0"), ("1.0.0", "1.0.0"), ("1.0-rev", "1.0.post0")):
            self.assertEqual(python.canon(text), short)
            self.assertTrue(python.VERSION.fullmatch(short))

    def test_big_jump(self):
        for old, new, big in (("2.31.0", "2.32.0", False), ("2.31.0", "3.0.0", True), ("0.3.1", "0.4.0", True),
                              ("0.3.1", "0.3.9", False), ("2026.1", "2027.1", False), ("1.0", "1!1.0", True)):
            self.assertEqual(python.breaking(old, new), big, (old, new))

    def test_names_are_one_package(self):
        self.assertEqual({python.plain(name) for name in ("Foo.Bar_baz", "foo-bar-baz", "FOO__bar.-baz")}, {"foo-bar-baz"})


class Uv(unittest.TestCase):
    def test_changed_added_removed_and_who_brought(self):
        before = locked(package("a", "1.0", names("b", "old")), package("b", "1.0"), package("old", "1.0"), package("t", "1.0"),
                        package("calm", "1.0"), needs=names("a", "calm"), dev=names("t"))
        after = locked(package("a", "2.0", names("b", "new")), package("b", "0.9"), package("new", "1.0"), package("t", "1.1"),
                       package("calm", "1.0"), needs=names("a", "calm"), dev=names("t"))
        project, diff = compared(before, after)
        self.assertEqual((diff["before"], diff["after"], project["same"], project["tree"]), (5, 5, 1, True))
        self.assertEqual([(a["name"], a["step"], a["direct"], a["area"], a["via"]) for a in diff["changed"]], [
            ("a", "major", True, "product", ""), ("b", "down", False, "product", "a"), ("t", "up", True, "dev", "")])
        self.assertEqual([(a["name"], a["via"]) for a in (*diff["added"], *diff["removed"])], [("new", "a"), ("old", "a")])

    def test_own_folders_are_not_packages(self):
        """The root and the members of the workspace are our own; a folder for development puts nothing in the product."""
        folder = ('[[package]]\nname = "tools"\nversion = "0.1"\nsource = { editable = "../tools" }\n'
                  'dependencies = [{ name = "deep" }]\n')
        tree = uv.read(locked(package("a", "1.0"), folder, package("deep", "1.0"), needs=names("a"), dev=names("tools")).encode())
        self.assertEqual({copy["name"]: (copy["kind"], copy["area"]) for copy in tree["copies"].values()},
                         {"a": ("registry", "product"), "tools": ("folder", "dev"), "deep": ("registry", "dev")})
        self.assertEqual([d["name"] for d in tree["direct"]], ["a"])
        member = 'version = 1\n[manifest]\nmembers = ["app", "a"]\n' + folder.replace("tools", "app") + package("a", "1.0")
        copies = uv.read(member.encode())["copies"].values()  # a member by name, but downloaded from a registry: not to be hidden
        self.assertEqual([copy["name"] for copy in copies], ["a"])

    def test_extras_bring_only_what_was_asked(self):
        extra = '[package.optional-dependencies]\nfast = [{ name = "f" }]\nslow = [{ name = "s" }]\n'
        text = locked(package("a", "1.0", more=extra), package("f", "1.0"), package("s", "1.0"),
                      needs='{ name = "a", extra = ["fast"] }', dev=names("s"))
        tree = uv.read(text.encode())
        self.assertEqual({copy["name"]: copy["area"] for copy in tree["copies"].values()}, {"a": "product", "f": "product",
                                                                                            "s": "dev"})
        came = uv.brought(tree, set())
        self.assertEqual({tree["copies"][spot]["name"]: root for spot, root in came.items() if spot in tree["copies"]},
                         {"a": "a", "f": "a", "s": "s"})

    def test_versions_for_different_pythons(self):
        """One library in two versions for different Pythons is normal, and one line of the project asks for both."""
        def side(new):
            both = ", ".join(f'{{ name = "n", version = "{v}", marker = "python_version {m}" }}' for v, m in (
                ("1.0", "< '3.12'"), (new, ">= '3.12'")))
            return locked(package("n", "1.0"), package("n", new), needs=both)
        diff = compared(side("2.0"), side("2.1"))[1]
        self.assertEqual([(a["pairs"], a["direct"]) for a in diff["changed"]], [([("2.0", "2.1")], True)])
        diff = compared(locked(package("n", "1.0"), needs=names("n")), side("2.0"))[1]
        self.assertEqual((called(diff["changed"]), called(diff["more"])), ([], ["n"]))

    def test_equal_versions_do_not_trade_places(self):
        """1 and 1.0 are one version in two spellings: their order must not change from run to run."""
        one = ["1", "1.0", "1.0.0", "1.0.0.0", "1.0.0.0.0"]
        self.assertEqual({str(python.order(version)) for version in one}, {str(python.order("1"))})
        old, new = (locked(*(package("n", version) for version in found), needs=names("n")) for found in (["0.9"], one))
        self.assertEqual([(a["pairs"], a["new"]) for a in compared(old, new)[1]["changed"]], [([("0.9", "1")], one)])
        self.assertIn(f"| `n` | 0.9 | {', '.join(one)} |", said(old, new)[1])
        changed = compared(new, locked(package("n", "2.0"), needs=names("n")))[1]["changed"]
        self.assertEqual(changed[0]["pairs"], [(version, "2.0") for version in one])

    def test_wheel_from_a_foreign_server(self):
        """The registry in the file is PyPI, but the wheel has another address. What lies there is what gets installed."""
        honest = locked(package("a", "1.0"), needs=names("a"))
        for server, shown in (("https://evil.test/p", "архив `evil.test`"), ("http://files.pythonhosted.org/p",
                                                                        "архив `http://files.pythonhosted.org`"),
                              ("https://evil.test\\\\@files.pythonhosted.org/p", "архив (особые знаки)"),
                              ("https:///files.pythonhosted.org/p", "архив (особые знаки)"),
                              ("https://files.pythonhosted.org:8443/p", "архив `files.pythonhosted.org:8443`")):
            with self.subTest(server):
                body = said(honest, locked(package("a", "1.0", server=server), needs=names("a")))[1]
                self.assertIn(f"Источник другой, содержимое то же (суммы совпали): `pypi.org/simple` → {shown}", body)
                body = said(honest, locked(package("a", "1.0", server=server, salt="x"), needs=names("a")))[1]
                self.assertIn(f"**источник другой**: `pypi.org/simple` → {shown}, сумма тоже другая: `a` 1.0", body)
                body = said(honest, locked(package("a", "1.1", server=server), needs=names("a")))[1]
                self.assertIn(f"🔗 **Не из реестра**, {shown}: `a` 1.1", body)

    def test_foreign_index_is_named_even_if_the_files_are_on_pypi(self):
        """New versions will come from it, so it must not go unmentioned."""
        body = said(locked(package("a", "1.0")), locked(package("a", "1.0", source='registry = "https://evil.test/simple"')))[1]
        self.assertIn("`pypi.org/simple` → архив `evil.test/simple+files.pythonhosted.org`", body)

    def test_one_honest_file_does_not_vouch_for_the_others(self):
        """The source archive is the same, but the wheel is new and from another server: "checksums match" would be untrue."""
        good = package("a", "1.0")
        for wheel in ("a-1.0-1-py3-none-any.whl", "a-1.0-py3-none-evil.whl"):
            evil = f'wheels = [{{ url = "https://evil.test/{wheel}", hash = "sha256:{digest("evil")}" }}]\n'
            _, body = said(locked(good), locked(package("a", "1.0", wheel=False) + evil))
            self.assertIn("🚨 Версия та же, **источник другой**: `pypi.org/simple` → архив `evil.test`, "
                          "есть файлы, которых раньше не было: `a` 1.0", body)
            self.assertNotIn("содержимое то же", body)
        git = package("a", "1.0", source=f'git = "https://example.test/someone/a#{COMMIT}"')  # the files of the old record stayed
        self.assertIn("→ Git `example.test/someone/a`, сверить суммы нельзя: `a` 1.0", said(locked(good), locked(git))[1])

    def test_file_of_another_package(self):
        """The list has one name, and the file at the address belongs to another package."""
        honest = locked(package("a", "1.0"), needs=names("a"))
        for file in ("other-1.0-py3-none-any.whl", "a-2.0-py3-none-any.whl", "a_evil-1.0.tar.gz", "a-evil-1.0.zip"):
            with self.subTest(file):
                wrong = re.sub(r"a-1\.0\.tar\.gz|a-1\.0-py3-none-any\.whl", file, honest)
                self.assertIn(f"архив `files.pythonhosted.org/{file}`", said(honest, wrong)[1])
        for name, version, file in (("zope-interface", "5.0", "zope.interface-5.0.tar.gz"), ("foo", "1.0b0",
                                                                                             "Foo-1.0-beta.tar.gz"),
                                    ("foo-bar", "1.0+cu12", "foo_bar-1.0+cu12-cp312-cp312-linux_x86_64.whl")):
            self.assertTrue(python.fits(name, version, file), file)

    def test_sources(self):
        """Where a package comes from: two places at once, or none, is not a registry."""
        for source, kind, address in (
                (f'git = "https://github.com/someone/a?rev=main#{COMMIT}"', "git", "github.com/someone/a"),
                ('url = "https://example.test/a-1.0-py3-none-any.whl"', "url", "example.test/a-*-py3-none-any.whl"),
                ('registry = "https://u:p@example.test/simple/"', "url", "example.test/simple+files.pythonhosted.org"),
                ('path = "wheels/a.whl"', "file", "wheels/a.whl"), ('directory = "../a"', "folder", "../a"),
                (f'registry = "{PYPI}", virtual = "x"', "url", "?"), ("", "url", "?")):
            with self.subTest(source):
                tree = uv.read(locked(package("a", "1.0", source=source), needs=names("a")).encode())
                self.assertEqual([(c["kind"], c["address"]) for c in tree["copies"].values()], [(kind, address)])
        tree = uv.read(locked(package("a", "1.0", source=f'git = "https://github.com/someone/a#{COMMIT}"', wheel=False,
                                      sdist=False)).encode())
        self.assertEqual([(c["sums"], c["script"]) for c in tree["copies"].values()], [([f"git-{COMMIT}"], True)])

    def test_contents(self):
        """A file is checked against the same file: a new one next to it is normal, another under the same name is an alarm."""
        before = locked(package("a", "1.0"), needs=names("a"))
        fresh = f'{{ url = "{FILES}/a-1.0-cp314-cp314-win32.whl", hash = "sha256:{digest("w")}" }}'
        more = before.replace("wheels = [", f"wheels = [{fresh}, ")
        news, body = said(before, more)
        self.assertTrue(news)
        self.assertIn("❔ Версия та же, но у неё появились новые файлы, прежние не изменились (1): `a` 1.0", body)
        self.assertNotIn("🚨", body)
        self.assertFalse(said(more, before)[0])  # fewer files, the rest are the same
        self.assertIn("**содержимое другое** (сменилась контрольная сумма): `a` 1.0",
                      said(before, locked(package("a", "1.0", salt="x"), needs=names("a")))[1])
        self.assertIn("Пропала контрольная сумма", said(before, re.sub(r', hash = "[^"]+"', "", before))[1])

    def test_build_at_install(self):
        before = locked(package("a", "1.0"), needs=names("a"))
        after = locked(package("a", "1.1", wheel=False), package("b", "1.0", wheel=False), needs=names("a", "b"))
        body = said(before, after)[1]
        self.assertIn("**Готового колеса больше нет**, при установке исполнится код сборки: `a` 1.1", body)
        self.assertIn("Новый пакет без готового колеса, при установке исполнится код сборки: `b` 1.0", body)
        self.assertNotIn("⚙️", said(before, locked(package("a", "1.1"), needs=names("a")))[1])

    def test_files_it_cannot_read(self):
        for text, why in (("version = 2\n", "format"), ("", "format"), ("{", "unreadable"), (b"\xff", "unreadable"),
                          ("a = " + "[" * 5000, "unreadable"), ("version = 1\n[manifest]\nmembers = 5\n", "unreadable"),
                          ("#" * (python.MAX_BYTES + 1), "too-big")):
            self.assertEqual(uv.read(text if isinstance(text, bytes) else text.encode()), why)

    def test_runner_with_an_old_python(self):
        """There is no tomllib before Python 3.11: TOML files are "not checked", and everything else works as usual."""
        before, after = (locked(package("a", version), needs=names("a")) for version in ("1.0", "1.1"))
        with mock.patch.object(python, "tomllib", None):
            for path in ("uv.lock", "poetry.lock", "pylock.toml"):
                news, body = said(before, after, path)
                self.assertTrue(news)
                self.assertRegex(body, f"`{path}` — .*чтобы его прочесть, боту нужен Python 3.11 или новее")
            self.assertEqual(len(python.read(b"a==1.0\n", "requirements.txt")["copies"]), 1)
            self.assertEqual(len(python.read(b'{"_meta": {"pipfile-spec": 6}, "default": {"a": {"version": "==1.0"}}}',
                                             "Pipfile.lock", b"[packages]\na = '*'\n")["copies"]), 1)
        code = ("import sys; sys.modules['tomllib'] = None; sys.path.insert(0, sys.argv[1])\n"
                "import comparison; print(sorted(comparison.KINDS))")
        done = subprocess.run([sys.executable, "-I", "-c", code, str(ROOT)], capture_output=True, text=True, check=True)
        self.assertEqual(done.stdout.strip(), str(sorted(KINDS)))


def poetry(*packages, version="2.1", more=""):
    return "\n".join([*packages, f'[metadata]\nlock-version = "{version}"\n{more}'])


def entry(name, version, needs="", groups='groups = ["main"]', files=(".tar.gz", "-py3-none-any.whl"), more=""):
    """A record of poetry.lock."""
    listed = ", ".join(f'{{file = "{name}-{version}{end}", hash = "sha256:{digest(name + version + end)}"}}' for end in files)
    return (f'[[package]]\nname = "{name}"\nversion = "{version}"\noptional = false\n{groups}\nfiles = [{listed}]\n'
            + (f"[package.dependencies]\n{needs}\n" if needs else "") + more)


class Poetry(unittest.TestCase):
    TOML = '[project]\ndependencies = ["A[fast]>=1 ; python_version > \'3.9\'"]\n[tool.poetry.group.dev.dependencies]\nt = "*"\n'

    def test_direct_ones_are_named_next_door(self):
        def side(version):
            return poetry(entry("a", version, 'b = ">=1"\nf = {version = "*", optional = true}',
                                more='[package.extras]\nfast = ["f (>=1)"]\n'),
                          entry("b", version), entry("f", version), entry("t", version, groups='groups = ["dev"]'))
        diff = compared(side("1.0"), side("1.1"), "poetry.lock", (self.TOML, self.TOML))[1]
        self.assertEqual([(a["name"], a["direct"], a["area"], a["via"]) for a in diff["changed"]], [
            ("a", True, "product", ""), ("b", False, "product", "a"), ("f", False, "product", "a"), ("t", True, "dev", "")])
        # No neighbour: direct are those nobody else asks for
        diff = compared(side("1.0"), side("1.1"), "poetry.lock")[1]
        self.assertEqual([a["name"] for a in diff["changed"] if a["direct"]], ["a", "t"])

    def test_old_files(self):
        """Before Poetry 1.5 the checksums lay apart, and there were no groups in the file at all until 2.1."""
        files = f'[metadata.files]\na = [{{file = "a-1.0.tar.gz", hash = "sha256:{digest("a")}"}}]\n'
        text = poetry(entry("a", "1.0", groups='category = "dev"', files=()), version="1.1", more=files)
        copies = python.read(text.encode(), "poetry.lock")["copies"].values()
        self.assertEqual([(c["area"], len(c["sums"]), c["script"]) for c in copies], [("dev", 1, True)])
        text = poetry(entry("a", "1.0", 'b = "*"', groups=""), entry("b", "1.0", groups=""), entry("t", "1.0", groups=""),
                      version="2.0")
        copies = python.read(text.encode(), "poetry.lock", self.TOML.encode())["copies"].values()
        self.assertEqual({c["name"]: c["area"] for c in copies}, {"a": "product", "b": "product", "t": "dev"})
        self.assertEqual(python.read(poetry(version="3.0").encode(), "poetry.lock"), "format")

    def test_sources(self):
        def source(kind, url, more=""):
            return entry("a", "1.0", files=(), more=f'[package.source]\ntype = "{kind}"\nurl = "{url}"\n{more}')
        for text, place in ((source("git", "git@github.com:someone/a.git", f'resolved_reference = "{COMMIT}"'),
                             ("git", "github.com/someone/a")),
                            (source("legacy", "https://example.test/simple/"), ("registry", "example.test/simple")),
                            (source("directory", "../a"), ("folder", "../a")), (source("file", "a.whl"), ("file", "a.whl")),
                            (source("url", "https://example.test/a-1.0.zip"), ("url", "example.test/a-*.zip")),
                            (source("unfamiliar", "https://example.test/a"), ("url", "example.test/a")),
                            (entry("a", "1.0"), ("registry", "pypi.org/simple"))):
            copies = python.read(poetry(text).encode(), "poetry.lock")["copies"].values()
            self.assertEqual([(c["kind"], c["address"]) for c in copies], [place])
        body = said(poetry(source("legacy", "https://example.test/simple")), poetry(entry("a", "1.1")), "poetry.lock")[1]
        self.assertIn("🔗 **Реестр, которого в этом файле не было**, `pypi.org/simple`: `a` 1.1", body)
        moved = [poetry(source("git", "https://github.com/someone/a", f'resolved_reference = "{commit}"')) for commit in (COMMIT,
                                                                                                                      OTHER)]
        self.assertIn("**коммит другой**: `a` 1.0 `a1a1a1a1` → `b2b2b2b2`", said(*moved, "poetry.lock")[1])


class Pipenv(unittest.TestCase):
    @staticmethod
    def lock(version="1.0", index="pypi", extra=None, url=PYPI):
        found = {"_meta": {"pipfile-spec": 6, "sources": [{"name": "pypi", "url": url}, {"name": "ours",
                                                                                         "url": "https://example.test/s"}]},
                 "default": {"a": {"version": f"=={version}", "index": index, "hashes": ["sha256:" + digest("a" + version)]},
                             "b": {"version": "==1.0"}, **(extra or {})}, "develop": {"t": {"version": "==1.0"}}}
        return json.dumps(found)

    def test_read(self):
        project, diff = compared(self.lock(), self.lock("1.1"), "Pipfile.lock", ('[packages]\na = "*"\n',) * 2)
        self.assertEqual([(a["name"], a["direct"], a["area"]) for a in diff["changed"]], [("a", True, "product")])
        self.assertEqual((project["tree"], project["same"]), (True, 2))
        self.assertFalse(compared(self.lock(), self.lock("1.1"), "Pipfile.lock")[0]["tree"])  # no Pipfile

    def test_index_is_looked_up_by_name(self):
        for after in (self.lock(index="ours"), self.lock(url="https://example.test/s")):
            self.assertIn("источник другой", said(self.lock(), after, "Pipfile.lock")[1].lower())

    def test_odd_entries(self):
        extra = {"g": {"git": "https://github.com/someone/g", "ref": COMMIT}, "u": {"file": "https://example.test/u-1.0.zip"},
                 "p": {"path": ".", "editable": True}, "n": {"version": "*"}}
        body = said(self.lock(), self.lock(extra=extra), "Pipfile.lock")[1]
        for line in ("**Не из реестра**, Git `github.com/someone/g`: `g`", "архив `example.test/u-1.0.zip`: `u`",
                     "**Не проверено:** точной версии здесь нет, и что поставится, неизвестно (1): `n`"):
            self.assertIn(line, body)
        self.assertNotIn("`p`", body)
        for vcs in ("hg", "svn", "bzr"):  # Pipenv knows more than Git
            after = self.lock(extra={"b": {"version": "==1.0", vcs: "https://example.test/b", "ref": "x"}})
            body = said(self.lock(), after, "Pipfile.lock")[1]
            self.assertIn("**источник другой**: `pypi.org/simple` → Git `example.test/b`", body)
        for text in ("{", '{"_meta": {"pipfile-spec": 6}, "default": {"a": 5}}'):
            self.assertEqual(python.read(text.encode(), "Pipfile.lock"), "unreadable")
        self.assertEqual(python.read(b"{}", "Pipfile.lock"), "format")
        self.assertEqual(python.read(b"[]", "Pipfile.lock"), "format")


class Pylock(unittest.TestCase):
    @staticmethod
    def lock(version="1.0", server=FILES, index=f'index = "{PYPI}"', salt=""):
        file = f"a-{version}-py3-none-any.whl"
        return (f'lock-version = "1.0"\ncreated-by = "example"\n[[packages]]\nname = "a"\nversion = "{version}"\n{index}\n'
                f'wheels = [{{ url = "{server}/{file}", hashes = {{ sha256 = "{digest(file + salt)}" }} }}]\n')

    def test_read(self):
        project, diff = compared(self.lock(), self.lock("1.1"), "pylock.dev.toml")
        self.assertEqual((called(diff["changed"]), project["tree"]), (["a"], False))
        body = said(self.lock(), self.lock("1.1"), "pylock.toml")[1]
        self.assertIn("**Остальные:** `a` 1.0 → 1.1", body)
        self.assertNotRegex(body, "прям|в продукт|разработк")  # the file does not say this
        self.assertIn("содержимое другое", said(self.lock(), self.lock(salt="x"), "pylock.toml")[1])
        self.assertIn("архив `evil.test`", said(self.lock(), self.lock(server="https://evil.test"), "pylock.toml")[1])
        self.assertEqual(python.read(self.lock(index="").encode(), "pylock.toml")["copies"]["0"]["address"], "pypi.org/simple")

    def test_file_renamed_with_the_same_checksum(self):
        """Pipenv began to write a_b-1.0.whl instead of a-b-1.0.whl: same checksums, so the contents are the same too."""
        before = self.lock().replace(f'url = "{FILES}/a-1.0', 'name = "a-b-1.0').replace('name = "a"', 'name = "a-b"')
        same = before.replace("a-b-1.0", "a_b-1.0")
        more = f'}}, {{ name = "a_b-1.0-2-py3-none-any.whl", hashes = {{ sha256 = "{digest("fresh")}" }} }}]'
        for after in (same, same.replace("}]", more)):
            _, body = said(before, after, "pylock.toml")
            self.assertNotIn("🚨", body)
            self.assertEqual("новые файлы" in body, "1.0-2" in after, body)

    def test_other_sources(self):
        for text, kind, address in ((f'vcs = {{ type = "git", url = "https://github.com/someone/a", commit-id = "{COMMIT}" }}',
                                     "git", "github.com/someone/a"), ('directory = { path = "../a" }', "folder", "../a"),
                                    ('archive = { path = "a.zip", url = "https://example.test/a.zip", hashes = {} }', "file",
                                     "a.zip"),
                                    ('wheels = [{ name = "a-1.0-py3-none-any.whl", hashes = {} }]', "unknown", "")):
            tree = python.read(f'lock-version = "1.0"\n[[packages]]\nname = "a"\n{text}\n'.encode(), "pylock.toml")
            self.assertEqual((tree["copies"]["0"]["kind"], tree["copies"]["0"]["address"]), (kind, address))


class Requirements(unittest.TestCase):
    def read(self, text):
        return python.read(text.encode(), "requirements.txt")

    def said(self, before, after):
        return said(before, after, "requirements.txt")

    def test_only_pinned_versions_are_versions(self):
        tree = self.read('A_b[x,y] == 1.0 ; python_version > "3.9"  # why\nc===2.0\nd==1.*\ne>=1,<2\nf\n'
                         "g (==3.0)\nh>=1,==1.5\n")
        self.assertEqual({c["name"]: c["version"] for c in tree["copies"].values()},
                         {"a-b": "1.0", "c": "2.0", "d": "", "e": "", "f": "", "g": "3.0", "h": "1.5"})
        self.assertEqual(sorted(tree["loose"]), ["d", "e", "f"])

    def test_not_pinned_is_not_clean(self):
        news, body = self.said("a>=1\n", "a>=2\n")  # not a single version: nothing to compare, and the bot says so
        self.assertTrue(news)
        self.assertIn("⚠️ **Не проверено:** `requirements.txt` — после правки, точные версии не названы", body)
        self.assertNotIn("те же", body)
        news, body = self.said("a>=1\nb==1.0\nc\n", "a>=2\nb==1.0\nc\n")
        self.assertTrue(news)
        self.assertIn("❔ **Не проверено:** точной версии здесь нет, и что поставится, неизвестно (2): `a`, `c`", body)
        news, body = self.said("a>=1\nb==1.0\n", "a>=1\n# word\nb==1.0\n")
        self.assertFalse(news)
        self.assertIn("Пакеты те же: 1, версии совпали", body)
        self.assertIn("неизвестно (1): `a`", body)
        self.assertIn("`a` 1.0 → без версии", self.said("a==1.0\nb==1.0\n", "a\nb==1.0\n")[1])

    def test_second_index(self):
        """A second index means a package may come from there too: pip takes the newer version. Checksums protect from that."""
        pinned = f"a==1.0 --hash=sha256:{digest('a')}\n"
        for line in ("--extra-index-url https://evil.test/simple", "--extra-index=https://evil.test/simple",
                     "--no-index --index-url https://pypi.org/simple --extra-index-url https://evil.test/simple/"):
            self.assertIn("🚨 Версия та же, **источник другой**: `pypi.org/simple` → `pypi.org/simple+evil.test/simple`, "
                          "сверить суммы нельзя: `a` 1.0", self.said("a==1.0\n", f"{line}\na==1.0\n")[1])
            self.assertIn("содержимое то же (суммы совпали): `pypi.org/simple` → `pypi.org/simple+evil.test/simple`: `a` 1.0",
                          self.said(pinned, f"{line}\n{pinned}")[1])
        body = self.said("a==1.0\n", "-i https://evil.test/simple\na==1.0\n")[1]
        self.assertIn("`pypi.org/simple` → `evil.test/simple`", body)
        self.assertIn("**Реестр, которого в этом файле не было**, `pypi.org/simple+evil.test/wheels`",
                      self.said("a==1.0\n", "-f https://evil.test/wheels\na==1.1\n")[1])

    def test_lines_pip_and_uv_read_differently(self):
        """a==1.0 # \\ and a line below: pip glues it to the comment, uv installs it. The bot takes no side and says so."""
        before = "a==1.0\n"
        for after in ("a==1.0 # \\\nevil==6.6.6\n", "a==1.0 \\\n  # x \\\nevil==6.6.6\n"):
            body = said(before, after, "requirements.txt")[1]
            self.assertTrue("файл не читается" in body or "`evil` 6.6.6" in body, body)

    def test_line_it_does_not_understand_is_said_aloud(self):
        """pip and uv replace ${X} with an environment variable, and it can bring anything."""
        before = "a==1.0\nb==1.0\n"
        for line in ("${X}/y", "git@example.test:evil/evil.git", "b @ ${X}", "-e ${X}/b",
                     "b==1.0 https://example.test/b", "b==1.0#https://example.test/b"):
            news, body = said(before, f"a==1.0\n{line}\n", "requirements.txt")
            self.assertTrue(news, line)
            self.assertRegex(body, "не читается|точной версии здесь нет|особыми знаками", line)
        for line in (".", "../lib", "/opt/lib", "-e .", "-e lib/x", "lib/x", "file:///${ROOT}/lib", "b @ file:l", "-e l/x[a]"):
            self.assertIn("убрано 1", said(before, f"a==1.0\n{line}\n", "requirements.txt")[1], line)  # a folder of our own

    def test_lines_are_joined_as_pip_joins_them(self):
        """What is a comment for pip is one for the bot, and the other way round: \\x0c and \\u2028 end a line too."""
        for text, found in (("# word \\\nb==1.0\n", "b"), ("a==\\\n1.0\n", "a"),
                            ("# word\x0cb==1.0\n", "b"), ("# word\u2028b==1.0\n", "b"),
                            ("a==1.0 \\\n  --hash=sha256:" + digest("a") + "\n", "a")):
            self.assertEqual([c["name"] for c in self.read(text)["copies"].values()], [found], text)
        self.assertEqual(self.read("a==1.0#b\n")["copies"]["0"]["version"], "1.0#b")  # not a version: it will not be shown

    def test_files_it_cannot_read(self):
        for text in ("a==1.0\n<html>\n", "--unfamiliar\n", "a=1.0\n", "# coding: utf-7\na==1.0\n", "--index-url\n",
                     "a==1.0 --hash 'x\n"):
            self.assertEqual(self.read(text), "unreadable", text)
        self.assertEqual(python.read("a==1.0\n".encode("utf-16"), "requirements.txt"), "unreadable")

    def test_addresses(self):
        tree = self.read(f"a @ git+https://github.com/someone/a@{COMMIT}\ngit+ssh://git@github.com/someone/b.git@main\n"
                         f"c[x] @ https://example.test/c-1.0-py3-none-any.whl#sha256={digest('c')}\n"
                         "-e git+https://github.com/someone/d#egg=D_d\n"
                         "./svoe\n-e .\nlib/wheels/e-1.0-py3-none-any.whl\n"
                         "https://example.test/f-1.0.tar.gz ; python_version > '3'\n")
        self.assertEqual([(c["name"], c["version"], c["kind"], c["address"], bool(c["sums"]),
                           c["script"]) for c in tree["copies"].values()], [
            ("a", "", "git", "github.com/someone/a", True, True), ("b", "", "git", "github.com/someone/b", False, True),
            ("c", "1.0", "url", "example.test/c-*-py3-none-any.whl", True, False),
            ("d-d", "", "git", "github.com/someone/d", False, True),
            ("e", "", "file", "lib/wheels/e-1.0-py3-none-any.whl", False, False),
            ("f", "", "url", "example.test/f-1.0.tar.gz", False, True)])
        self.assertEqual(sorted(tree["loose"]), ["b", "d-d"])  # a branch is not a version
        body = self.said(f"a @ git+https://github.com/someone/a@{COMMIT}\n", f"a @ git+https://github.com/someone/a@{OTHER}\n")[1]
        self.assertIn("🔄 Новый коммит, версия не названа: `a` `a1a1a1a1` → `b2b2b2b2`", body)

    def test_who_brought_is_written_by_pip_compile(self):
        def side(version):
            return (f"flask=={version}\n    # via -r requirements.in\n"
                    f"click=={version}\n    # via\n    #   flask\n    #   other[x]\n"
                    f"other=={version}  # via -r requirements.in\n"
                    f"own=={version}\n    # via\n    #   flask\n    #   example (pyproject.toml)\n")
        project, diff = compared(side("1.0"), side("1.1"), "requirements.txt")
        self.assertTrue(project["tree"])
        self.assertEqual({a["name"]: (a["direct"], a["via"]) for a in diff["changed"]},
                         {"click": (False, "flask"), "flask": (True, ""), "other": (True, ""), "own": (True, "")})
        self.assertFalse(compared("a==1.0\n", "a==1.1\n", "requirements.txt")[0]["tree"])

    def test_another_list(self):
        body = self.said("a==1.0\n-r base.txt\n", "a==1.0\n-r base.txt\n-r https://evil.test/r.txt\n-c old.txt\n")[1]
        self.assertIn("🔗 Берёт пакеты ещё из одного списка, здесь он не сравнивается: `evil.test/r.txt`, `old.txt`", body)
        self.assertNotIn("base.txt", body)

    def test_hashes_without_file_names(self):
        def line(*words):
            return "a==1.0 " + " ".join(f"--hash=sha256:{digest(word)}" for word in words) + "\n"
        self.assertIn("появились новые файлы, прежние не изменились (1): `a` 1.0", self.said(line("1"), line("1", "2"))[1])
        self.assertIn("**содержимое другое**", self.said(line("1", "2"), line("3"))[1])
        self.assertFalse(self.said(line("1", "2"), line("2"))[0])


class Together(unittest.TestCase):
    def test_which_file_belongs_to_whom(self):
        files = {"uv.lock": "uv", "a/poetry.lock": "pip", "Pipfile.lock": "pip", "pylock.toml": "pip", "a/pylock.dev.toml": "pip",
                 "requirements.txt": "pip", "requirements_all.txt": "pip", "a/dev-requirements.txt": "pip",
                 "requirements/dev.txt": "pip", "constraints.txt": "pip", "a/b/action.yml": "github-actions",
                 ".github/workflows/ci.yaml": "github-actions", "package-lock.json": "npm", "pdm.lock": None, "a/readme.txt": ()}
        with tempfile.TemporaryDirectory() as folder:
            for path in files:
                Path(folder, path).parent.mkdir(parents=True, exist_ok=True)
                Path(folder, path).write_text("x")
            for words in (("init", "-q"), ("commit", "-qm", "x", "--allow-empty"), ("add", "-A"), ("commit", "-qm", "x")):
                subprocess.run(["git", "-C", folder, "-c", "user.name=t", "-c", "user.email=t@example.test", *words], check=True)
            found = {path: kind for kind, path, *_ in comparison.touched(folder, "HEAD^", "HEAD", set(KINDS))}
        self.assertEqual(found, {path: kind for path, kind in files.items() if kind != ()})

    def test_pages_show_what_the_bot_really_writes(self):
        self.addCleanup(bot.speak, "ru")
        for language, file in (("en", "docs/python.md"), ("ru", "docs/ru/python.md")):
            bot.speak(language)
            quote = "".join(re.findall(r"^> ?(.*\n)", (ROOT / file).read_text(encoding="utf-8"), re.M))
            body = bot.render(common.loaded(sample()))[1]
            self.assertEqual(quote.strip(), body[len(bot.MARKER):body.index("<details>")].strip(), file)

    def test_file_made_to_take_forever(self):
        """Thousands of packages with one name, and each asks for all: reading is cut short, not left to eat minutes."""
        text = locked(*(package("a", f"1.{i}", names("a")) for i in range(3000)), needs=names("a"))
        start = time.monotonic()
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(comparison.TooLong), comparison.limit(1):
            raw_project("uv", "uv.lock", None, text)
        self.assertLess(time.monotonic() - start, 5)

    def test_system_without_such_signals(self):
        """On Windows nothing can cut the reading short: there the bot reads without a limit, but it does not fall."""
        with mock.patch.object(comparison, "signal", types.SimpleNamespace()), comparison.limit(1):
            raw = raw_project("uv", "uv.lock", None, locked(package("a", "1.0")))
        self.assertEqual(raw["sides"]["after"]["status"], "ok")

    def test_big_file_takes_seconds(self):
        def side(version):
            return locked(*(package(f"p{i}", version if i % 4 == 0 else "1.0",
                                    names(*(f"p{(i * 7 + k) % 2000}" for k in range(1, 6))))
                            for i in range(2000)), needs=names(*(f"p{i}" for i in range(0, 2000, 40))))
        start = time.monotonic()
        self.assertEqual(len(compared(side("1.0"), side("1.1"))[1]["changed"]), 500)
        self.assertLess(time.monotonic() - start, 20)


if __name__ == "__main__":
    unittest.main()
