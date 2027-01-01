"""GitHub Actions: uses: in workflow files and in action.yml, and the strict YAML reader. All owners and actions are made up."""
import contextlib
import io
import re
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import comparison
import test_verdandi as common
import verdandi as bot
from ecosystems import github_actions as gha
from ecosystems import strict_yaml

ROOT = Path(__file__).resolve().parents[1]
A, B, C = "a1" * 20, "b2" * 20, "c3" * 20
CI, RELEASE = ".github/workflows/ci.yml", ".github/workflows/release.yml"


def setUpModule():
    bot.speak("ru")


def flow(*uses):
    """A workflow file with one job."""
    return "on: push\njobs:\n  test:\n    runs-on: ubuntu-24.04\n    steps:\n" + "".join(f"      - uses: {one}\n" for one in uses)


def commented(before, after, *more, language="ru"):
    """Two states of a repository → (is there something to write, the comment). The way is the runner's: Git, lists, text."""
    with tempfile.TemporaryDirectory() as folder:
        repo = Path(folder, "repo")
        repo.mkdir()
        subprocess.run(["git", "init", "-q", str(repo)], check=True)
        for files in (before, after):
            for old in [path for path in repo.rglob("*") if path.is_file() and ".git" not in path.relative_to(repo).parts]:
                old.unlink()
            for name, text in files.items():
                (repo / name).parent.mkdir(parents=True, exist_ok=True)
                (repo / name).write_bytes(text if isinstance(text, bytes) else text.encode())
            for words in (("add", "-Af"), ("commit", "-qm", "x", "--allow-empty")):
                subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.test", *words],
                               check=True)
        with contextlib.redirect_stdout(io.StringIO()):
            bot.main(["collect", "--read-only", "--repo", str(repo), "--out", folder, "--language", language, *more])
        return bot.render(bot.load(Path(folder, "lists.json")))


def one(before, after):
    return commented({CI: flow(before)}, {CI: flow(after)})


def sample(language):
    """The made-up project from the pages docs/github-actions.md and docs/ru/github-actions.md."""
    before = {CI: flow(f"example/checkout@{A} # v4.2.2", f"example/cache@{A} # v4.1.0", f"example/setup@{A} # v5.3.0"),
              RELEASE: flow(f"example/checkout@{A} # v4.2.2", f"example/upload@{A} # v4.4.3")}
    after = {CI: flow(f"example/checkout@{B} # v5.0.0", f"examp1e/cache@{C} # v4.1.0", f"example/setup@{B} # v5.4.0"),
             RELEASE: flow(f"example/checkout@{A} # v4.2.2", f"example/upload@{B} # v4.4.3")}
    return commented(before, after, language=language)[1]


class Names(unittest.TestCase):
    def test_what_is_called(self):
        for text, name, version, sums, kind, address in (
                (f"someone/thing@{A} # v4.1.2", "someone/thing", "v4.1.2", [f"git-{A}"], "git", "someone"),
                (f"someone/thing@{A.upper()} # v4.1.2", "someone/thing", "v4.1.2", [f"git-{A}"], "git", "someone"),
                ("someone/thing/where@v4", "someone/thing/where", "v4", [], "git", "someone"),
                ("a/b/.github/workflows/x.yml@main", "a/b/.github/workflows/x.yml", "main", [], "git", "a"),
                ("who\\\\thing//where@release/v1", "who/thing/where", "release/v1", [], "git", "who"),  # as the runner does
                ("docker://alpine:3.20", "docker://alpine", "3.20", [], "image", "docker.io"),
                ("docker://example.test:5000/a/b", "docker://example.test:5000/a/b", "", [], "image", "example.test:5000"),
                (f"docker://ghcr.io/a/b:1@sha256:{'0' * 64}", "docker://ghcr.io/a/b", "1", [f"sha256-{'0' * 64}"], "image",
                 "ghcr.io")):
            with self.subTest(text):
                found = gha.read(flow(text).encode())["copies"]["0"]
                self.assertEqual([found[key] for key in ("name", "version", "sums", "kind", "address")],
                                 [name, version, sums, kind, address])
                self.assertTrue(gha.NAME.fullmatch(name) and (not version or gha.VERSION.fullmatch(version)))

    def test_own_files_are_not_counted(self):
        self.assertEqual(gha.read(flow("./.github/actions/svoe", "$/.github/actions/svoe").encode())["copies"], {})

    def test_version_in_the_comment(self):
        for note, version in (("v4.1.2", "v4.1.2"), ("tag=v4.1.2", "v4.1.2"), ("pin@v4", "v4"), ("4.1.2", "4.1.2"), ("main",
                                                                                                                     "main"),
                              ("ratchet:someone/thing@v4.1.2", "v4.1.2"), ("v4.1.2 zizmor: ignore[x]", "v4.1.2"), ("v4.1.2-rc.1",
                                                                                                              "v4.1.2-rc.1"),
                              ("https://github.com/a/b/releases/tag/v4.1.2", "v4.1.2"), ("needs node 20", ""), ("2026-01-02", ""),
                              ("zizmor: ignore[unpinned-uses]", ""), ("4 times", ""), ("", "")):
            self.assertEqual(gha.noted(note), version, note)

    def test_order_and_jumps(self):
        ladder = ["main", "v1", "v1.2.0-rc1", "v1.2.0", "v1.10.0", "v2", "v2.0.1"]
        self.assertEqual(sorted(reversed(ladder), key=gha.order), ladder)
        for old, new, lower, big in (("v4.1.2", "v4", False, False), ("v4", "v4.1.2", False, False), ("v4.2.0", "v4.1.9", True,
                                                                                                      False),
                                     ("v5", "v4.9.9", True, True), ("main", "v4", False, False), ("v4", "main", False, False),
                                     ("v0.3.1", "v0.4.0", False, True), ("v4", "v5", False, True), ("v1.0.0", "v1.0.0-rc1", True,
                                                                                                    False)):
            self.assertEqual((gha.lower(old, new), gha.breaking(old, new)), (lower, big), (old, new))


class Comment(unittest.TestCase):
    """One list for the whole repository."""
    ALIEN = re.compile(r"пакет|реестр|прям|продукт|разработ|следом|установк|npm|библиотек", re.I)

    def test_one_action_in_many_files_is_one_line(self):
        names = [f".github/workflows/{i}.yml" for i in range(9)]
        before, after = ({name: flow(f"someone/thing@{sha} # {version}", "someone/tihoe@v1") for name in names}
                         for sha, version in ((A, "v4.1.0"), (B, "v4.2.0")))
        news, body = commented(before, after)
        self.assertTrue(news)
        self.assertIn("**Сменили версию: 1 из 2 · добавлено 0 · убрано 0 · понижено 0**\n\n"
                      "Правка: GitHub Actions — 9 файлов, +9 −9. "
                      "Версия рядом с SHA — со слов комментария: с GitHub бот её не сверял.", body)
        self.assertIn("**Остальные:** `someone/thing` v4.1.0 → v4.2.0 (в `0.yml`, `1.yml`, `2.yml` и ещё 6)", body)
        self.assertNotRegex(body, self.ALIEN)

    def test_different_versions_in_different_files(self):
        """The bot also read the file the pull request did not touch."""
        before = {CI: flow(f"someone/thing@{A} # v4.1.0"), RELEASE: flow(f"someone/thing@{A} # v4.1.0")}
        body = commented(before, {**before, CI: flow(f"someone/thing@{B} # v5.0.0")})[1]
        self.assertIn("🔀 В разных файлах **разные версии**: `someone/thing` — v5.0.0 в `ci.yml`; v4.1.0 в `release.yml`", body)
        self.assertNotIn("🔀", commented(before, {name: flow(f"someone/thing@{B} # v5.0.0") for name in before})[1])

    def test_comment_and_sha(self):
        for before, after, line in (
                (f"someone/a@{A} # v1.2.3", f"someone/a@{B} # v1.2.3",
                 "🚨 В комментарии та же версия, **а коммит другой**: `someone/a` v1.2.3 `a1a1a1a1` → `b2b2b2b2`"),
                (f"someone/a@{A} # v1", f"someone/a@{B} # v1",
                 "🔄 Новый коммит, полной версии при нём нет: `someone/a` v1 `a1a1a1a1` → `b2b2b2b2`"),
                (f"someone/a@{A}", f"someone/a@{B}",
                 "🔄 Новый коммит, полной версии при нём нет: `someone/a` `a1a1a1a1` → `b2b2b2b2`"),
                (f"someone/a@{A} # v1.2.3", f"someone/a@{A} # v1.3.0",
                 "❔ Один коммит под разными номерами версий: `someone/a` v1.2.3, v1.3.0"),
                (f"someone/a@{A} # v1.2.3", "someone/a@v1.2.3",
                 "❔ Был SHA, теперь метка или ветка, а их можно передвинуть (1): `someone/a` v1.2.3"),
                (f"someone/a@{A} # v1.2.3", "someone/a@v2",
                 "❔ Был SHA, теперь метка или ветка, а их можно передвинуть (1): `someone/a` v2"),
                (f"someone/a@{A} # v1.2.3", f"someone/a@{B}",
                 "❔ SHA без версии рядом, что это за версия — боту не узнать (1): `someone/a`"),
                (f"someone/a@{A} # v1.2.3", f"someone/a@{B} # v1.2.0", "⬇️ Версия **понизилась**: `someone/a` v1.2.3 → v1.2.0"),
                ("someone/a@v1", "someone/a@v2", "⚠️ Большой скачок, совместимость не обещана: `someone/a` v1 → v2"),
                ("someone/a@v1.2.3", f"someone/a@{A} # v1.2.3", "Действия те же: 1")):
            with self.subTest(after):
                self.assertIn(line, one(before, after)[1])
        # The comment was made more exact or removed, and the commit is the same: the version did not change
        for after in (f"someone/a@{A} # v1.2.3", f"someone/a@{A}"):
            self.assertNotIn("v1 →", one(f"someone/a@{A} # v1", after)[1])

    def test_many_numbers_of_one_commit_keep_their_order(self):
        one = [f"v1.2.{i}" for i in range(6)]
        before, after = ({f".github/workflows/{i}.yml": flow(f"someone/a@{A} # {version or old}") for i, old in enumerate(one)}
                         for version in ("", "v1.3.0"))
        self.assertIn("номерами версий: " + ", ".join(f"`someone/a` {old}, v1.3.0" for old in one), commented(before, after)[1])

    def test_tag_among_the_pinned(self):
        pinned = [f"someone/p{i}@{A} # v1.0.0" for i in range(3)]
        body = commented({CI: flow(*pinned)}, {CI: flow(*pinned, "someone/newcomer@v1")})[1]
        self.assertIn("❔ Метка или ветка, а не SHA, хотя у большинства здесь SHA (1): `someone/newcomer` v1", body)
        tags = "someone/a@v1", "someone/b@v1"
        body = commented({CI: flow(*tags)}, {CI: flow(*tags, "someone/c@v1")})[1]
        self.assertNotIn("❔", body)  # everything in the project lives on tags, and that is its choice

    def test_owner(self):
        body = one(f"someone/thing@{A} # v1.0.0", f"evil/thing@{A} # v1.0.0")[1]
        self.assertIn("🚨 Имя действия то же, **владелец другой**: `someone/thing` → `evil/thing`", body)
        self.assertIn("🔗 **Владелец, которого в этих файлах не было**, `evil`: `evil/thing` v1.0.0", body)
        body = one("someone/thing@v1", "someone/other@v1")[1]
        self.assertNotRegex(body, "🚨|🔗")
        body = commented({}, {CI: flow("someone/thing@v1", "docker/x@v2")})[1]
        self.assertIn("**Первые файлы проверок: действий 2**", body)
        self.assertIn("Владельцы: `docker`, `someone`.", body)

    def test_image(self):
        digests = [f"docker://alpine:3.20.1@sha256:{sign * 64}" for sign in "01"]
        self.assertIn("🚨 Метка та же, **образ другой** (сменилась контрольная сумма): `docker://alpine` 3.20.1",
                      one(*digests)[1])
        self.assertIn("🔗 **Не из репозитория GitHub**, образ Docker `docker.io`: `docker://alpine` 3.20",
                      one("someone/a@v1", "docker://alpine:3.20")[1])

    def test_composite_and_reusable(self):
        composite = "runs:\n  using: composite\n  steps:\n    - uses: someone/a@{}\n"
        image = "runs:\n  using: docker\n  image: docker://example.test/a:{}\n"
        called = "on: push\njobs:\n  a:\n    uses: someone/b/.github/workflows/x.yml@{}\n"
        before, after = ({"action.yml": composite.format(v), "inner/node_modules/x/action.yaml": composite.format(v),
                          "image/action.yml": image.format(v), CI: called.format(v)} for v in ("v1", "v2"))
        body = commented(before, after)[1]
        for line in ("**Сменили версию: 3 из 3", "`someone/a` v1 → v2 (в `action.yml`, `inner/node_modules/x/action.yaml`)",
                     "`someone/b/.github/workflows/x.yml` v1 → v2 (в `ci.yml`)",
                     "`docker://example.test/a` v1 → v2 (в `image/action.yml`)"):
            self.assertIn(line, body)

    def test_unread_file_is_said_aloud_and_others_are_compared(self):
        before = {CI: flow("someone/a@v1"), RELEASE: flow("someone/b@v1")}
        for text in (flow("someone/a@v1") + "  <<: *net\n", b"\xff", "? a\n: b\n", "a: !!str b\n", "a: 1\na: 2\n"):
            news, body = commented(before, {CI: text, RELEASE: flow("someone/b@v2")})
            self.assertTrue(news)
            self.assertIn("⚠️ **Не проверено:** `.github/workflows/ci.yml` — после правки, файл не читается.", body)
            self.assertIn("`someone/b` v1 → v2", body)
            self.assertNotIn("`someone/a`", body)  # neither "removed" nor "the same"

    def test_nobody_is_called(self):
        """Nothing foreign gets from a workflow file into the comment: no links, no mentions, no markup."""
        evil = flow(f"'someone/@everyone@{A}' # v1", "'<img src=x>/y@v1'", "someone/a@GH-26", "someone/b@www.evil.test",
                    "someone/c@abcdef1",
                    "'someone/d@v1 [x](http://evil.test)'", "docker://evil.test/$(x):1", "someone/\u202eolz@v1")
        body = commented({CI: flow("someone/a@v1")}, {CI: evil})[1]
        self.assertNotRegex(re.sub(r"`[^`]*`", "", body), r"@|www\.|://|GH-26|abcdef1|<img|\u202e")
        self.assertNotRegex(body, r"everyone|<img|\u202e|\$\(")
        self.assertIn("🚨 Действия, у которых в имени особые знаки, не показаны: 4", body)

    def test_with_npm_in_one_comment(self):
        lock = '{{"lockfileVersion": 3, "packages": {{"": {{}}, "node_modules/a": {{"version": "{}"}}}}}}'
        body = commented({CI: flow("someone/a@v1"), "package-lock.json": lock.format("1.0.0")},
                         {CI: flow("someone/a@v2"), "package-lock.json": lock.format("1.1.0")})[1]
        self.assertEqual(body.count(bot.MARKER), 1)
        for line in ("Проверено: 2, без изменений — 0. Правка: npm — 1 файл, +1 −1; GitHub Actions — 1 файл, +1 −1.",
                     "#### GitHub Actions\n**Сменили версию: 1 из 1", "#### `package-lock.json`\n**Сменили версию: 1 из 1"):
            self.assertIn(line, body)

    def test_pages_show_what_the_bot_really_writes(self):
        self.addCleanup(bot.speak, "ru")
        for language, file in (("en", "docs/github-actions.md"), ("ru", "docs/ru/github-actions.md")):
            quote = "".join(re.findall(r"^> ?(.*\n)", (ROOT / file).read_text(encoding="utf-8"), re.M))
            body = sample(language)
            self.assertEqual(quote.strip(), body[len(bot.MARKER):body.index("<details>")].strip(), file)

    def test_english_has_no_russian(self):
        self.addCleanup(bot.speak, "ru")
        self.assertNotRegex(sample("en"), r"[\u0400-\u04ff]")


class Yaml(unittest.TestCase):
    """Checked against PyYAML on a thousand real files and a million spoilt ones; here is one example for every trick."""

    def test_hidden_uses_is_found(self):
        for text in ('"uses": someone/a@v1', "'uses': someone/a@v1", '"\\x75ses": someone/a@v1',
                     "uses: >-\n          someone/a@v1",
                     "uses: |\n          someone/a@v1", "uses:\n          someone/a@v1", 'uses: "someone/\\x61@v1"',
                     "uses :   someone/a@v1",
                     'uses: "someone/a\\\n          @v1"', "name: x\n        uses: 'someone/a@v1'",
                     "uses:\tsomeone/a@v1", "USES: someone/a@v1"):
            with self.subTest(text):
                document = f"jobs:\n  a:\n    steps:\n      - {text}\n"
                self.assertEqual([c["name"] for c in gha.read(document.encode())["copies"].values()], ["someone/a"])
        for document in ("{jobs: {a: {steps: [{uses: someone/a@v1}]}}}", 'jobs: {"a":{"steps":[{"uses":"someone/a@v1"}]}}',
                         "jobs:\n  a: &a\n    steps:\n    - &s\n      uses: someone/a@v1\n",
                         "---\njobs:\n  a:\n    steps:\n    -\n      uses: someone/a@v1",
                         "jobs:\r\n  a:\r\n    steps:\r\n    - uses: someone/a@v1\r\n"):
            self.assertEqual([c["name"] for c in gha.read(document.encode())["copies"].values()], ["someone/a"], document)
        both = "jobs:\n  a:\n    env: &s\n      - uses: someone/a@v1\n  b:\n    steps: *s\n"  # the anchor is elsewhere
        self.assertEqual(len(gha.read(both.encode())["copies"]), 1)

    def test_uses_is_found_at_any_depth(self):
        """Steps inside parallel: GitHub runs them, so the bot must see them, and whatever GitHub thinks of next."""
        before = {CI: flow(f"someone/thing@{A} # v1.0.0")}
        hidden = "      - parallel:\n          - uses: evil/evil@v1\n          - run: make\n"
        _, body = commented(before, {CI: before[CI] + hidden})
        self.assertIn("**Владелец, которого в этих файлах не было**, `evil`: `evil/evil` v1", body)
        def found(text):
            return [c["name"] for c in gha.read(text.encode())["copies"].values()]
        for body in ("jobs: {a: {stages: [{steps: [{uses: evil/evil@v1}]}]}}", "jobs: {with: {steps: [{Uses: evil/evil@v1}]}}",
                     "runs: {steps: [{parallel: [{parallel: [{uses: evil/evil@v1}]}]}]}"):
            self.assertEqual(found(body), ["evil/evil"], body)
        for body in ("jobs: {a: {steps: [{uses: someone/thing@v1, with: {uses: evil/a@v1}, env: {uses: evil/b@v1}}]}}",
                     "jobs: {a: {strategy: {matrix: {include: [{uses: evil/a@v1}]}}, uses: someone/thing@v1}}",
                     "env: {uses: someone/thing@v1}\njobs: {a: {outputs: {uses: evil/a@v1}, uses: someone/thing@v1}}"):
            self.assertEqual(found(body), ["someone/thing"], body)
        twice = "".join(f"  a{i}: &a{i}\n    - p: *a{i - 1}\n      q: *a{i - 1}\n" for i in range(1, 40))
        self.assertEqual(found(f"jobs:\n  a0: &a0\n    - uses: a/b@v1\n{twice}"), ["a/b"])  # there are 2 to the 40th ways to it

    def test_text_is_not_a_step(self):
        for text in ("run: |\n          uses: net/net@v1", "run: >\n          x\n\n          - uses: net/net@v1",
                     "name: 'a\n          uses net/net@v1'",
                     "name: x # uses: net/net@v1", "with:\n          uses: net/net@v1", "env: {uses: net/net@v1}"):
            document = f"jobs:\n  a:\n    steps:\n      - {text}\n"
            self.assertEqual(gha.read(document.encode())["copies"], {}, text)

    def test_note_stands_in_the_same_line(self):
        for text, version in ((f"uses: someone/a@{A}   #   v1.2.3", "v1.2.3"), (f"uses: 'someone/a@{A}' # v1.2.3", "v1.2.3"),
                              (f"{{uses: someone/a@{A}}} # v1.2.3", "v1.2.3"), (f"uses: someone/a@{A}\n        # v1.2.3", ""),
                              (f"uses: someone/a@{A}#v1.2.3", "")):
            found = gha.read(f"jobs:\n  a:\n    steps:\n      - {text}\n".encode())["copies"]["0"]
            self.assertEqual(found["version"] if "#" not in found["version"] else "", version, text)

    def test_what_it_refuses(self):
        for text in ("a: !!str b", "? a\n: b", "a: 1\na: 2", "a: 1\n<<: {b: 2}", "\ta: 1", "a:\n\tb: 1", "a: b: c", "a: *net",
                     "a: &x 1\nb: &x 2",
                     "a: [1", "a: 'x", "a: 1\n---\nb: 2", "%YAML 1.1\n---\na: 1", "a: 1\n  b: 2", "a: [b: c]", "a: @b", "a: `b`",
                     "a: x\u2028b: y",
                     "a: x\rb: y", "a: \x07", 'a: "\\q"', "a: |\n    x\n  y", "a: [x}", "a: 'x' y", "a:\n  - x\n y: 1",
                     "- a\nb: 1", "..."):
            with self.assertRaises(strict_yaml.Odd, msg=repr(text)):
                strict_yaml.load(text)
        self.assertEqual(gha.read(b"[" * 100_000), "unreadable")
        self.assertEqual(gha.read(b"- " * 100_000), "unreadable")
        self.assertEqual(gha.read(b"#" * (gha.MAX_BYTES + 1)), "too-big")

    def test_what_it_reads(self):
        text = ("a: 1 # x\nb:\n- x\n-   - y\n    - z\nc: [1, 'two', {k: v}, ]\nd: {a: , b}\ne: |-\n  x\n   y\n\n  z\n"
                "f: >\n  x\n  y\ng: 'it''s'\nh: \"a\\tb\\u0041\"\ni: one\n  two\n\n  three\nj:\nk: -x\nl: a#b\n")
        self.assertEqual(strict_yaml.load(text), {
            "a": "1", "b": ["x", ["y", "z"]], "c": ["1", "two", {"k": "v"}], "d": {"a": None, "b": None}, "e": "x\n y\n\nz",
            "f": "x y", "g": "it's", "h": "a\tbA", "i": "one two\nthree", "j": None, "k": "-x", "l": "a#b"})
        self.assertIsNone(strict_yaml.load("\n# empty\n"))

    def test_aliases_do_not_multiply_forever(self):
        """Anchors multiply steps: a hundred lines turn into millions of actions, and the list stays the same."""
        steps = "".join("      - uses: someone/a@v1\n" for _ in range(300))
        jobs = "".join(f"  j{i}:\n    steps: *s\n" for i in range(3000))
        start = time.monotonic()
        self.assertEqual(len(gha.read(f"jobs:\n  a:\n    steps: &s\n{steps}{jobs}".encode())["copies"]), 300)
        self.assertLess(time.monotonic() - start, 5)

    def test_big_file_takes_seconds(self):
        text = flow(*(f"someone/a{i}@{A} # v1.0.0" for i in range(4000)))
        start = time.monotonic()
        self.assertEqual(len(gha.read(text.encode())["copies"]), 4000)
        self.assertLess(time.monotonic() - start, 5)


class BadSamples(unittest.TestCase):
    """The file with the lists was replaced: the second job refuses in words or writes a clean comment, but does not fall."""

    def test_any_place_has_a_word(self):
        for kind in comparison.PLACES:
            def sides(sha):
                tree = gha.read(flow(f"someone/a@{sha} # v1.0.0").encode())
                return comparison.together([(CI, {**tree, "copies": {"0": {**tree["copies"]["0"], "address": sha[:2]}}})], gha)
            raw = comparison.sift("github-actions", ".github/workflows", [1, 1], {"before": sides(A), "after": sides(B)})
            raw["sides"]["after"]["packages"][0]["kind"] = kind
            self.assertIn("someone/a", bot.render(common.loaded({
                "format": bot.FORMAT, "base": A, "head": B, "changed_poms": [], "lines": [0, 0], "projects": [], "unchecked": [],
                "lists": {"projects": [raw], "unread": []}}))[1])


class Chosen(unittest.TestCase):
    def test_named_ecosystems(self):
        for named, line in (("github-actions", "`someone/a` v1 → v2"), ("npm, pip, uv", "нет файлов, которые бот читает")):
            self.assertIn(line, commented({CI: flow("someone/a@v1")}, {CI: flow("someone/a@v2")}, "--ecosystems", named)[1])


if __name__ == "__main__":
    unittest.main()
