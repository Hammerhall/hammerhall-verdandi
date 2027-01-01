"""Tests that every README.<language>.md still says what README.md says: no line is lost, and none falls behind a release.

That links lead somewhere, and that README.md and README.ru.md carry the file from example/, is checked in test_verdandi.py.
Here the other languages are compared with README.md. A new README.<language>.md is picked up by itself.
"""
import re
import unicodedata
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PAGES = {path.name: path.read_text(encoding="utf-8") for path in sorted(ROOT.glob("README*.md"))}
MAIN = PAGES["README.md"]
TRANSLATIONS = {name: page for name, page in PAGES.items() if name not in ("README.md", "README.ru.md")}
ISSUES = "https://github.com/Hammerhall/hammerhall-verdandi/issues"
LINK = re.compile(r"\]\(([^)\s]+)\)|(?:href|src|srcset)=\"([^\"]+)\"")


def workflow(page):
    return re.search(r"^```yaml\n(.+?)^```$", page, re.M | re.S)[1]


def comment(page):
    """What the bot writes, as the folded text under the picture shows it."""
    return re.search(r"(?:^>.*\n)+", page, re.M)[0]


def row(page):
    """The languages: what stands right under the banner."""
    return page.split("\n\n")[1]


def text(page):
    """The page without what is the same in all languages and has tests of its own."""
    return page.replace(row(page), "").replace(workflow(page), "").replace(comment(page), "")


def sections(page):
    """The page cut at its headings; first comes what stands above them."""
    return re.split(r"^(?=## )", text(page), flags=re.M)


def links(page):
    """Where the links lead, without the menu of the page itself."""
    return [link for link in map("".join, LINK.findall(page)) if not link.startswith("#")]


def anchor(title):
    """The anchor GitHub gives a heading: small letters, hyphens for spaces; no punctuation, and the full-width one goes too."""
    kinds = ((sign, unicodedata.category(sign)) for sign in title.lower())
    return "".join(sign for sign, kind in kinds if sign in "- " or kind[0] in "LM" or kind in ("Nd", "Pc")).replace(" ", "-")


class Readmes(unittest.TestCase):
    def same(self, found, pages=PAGES):
        """found(page) gives for every page what it gives for README.md."""
        for name, page in pages.items():
            with self.subTest(name):
                self.assertEqual(found(page), found(MAIN))

    def test_translations_are_here(self):
        self.assertGreater(len(TRANSLATIONS), 0)

    def test_one_row_of_languages_names_every_page(self):
        self.same(row)
        named = re.findall(r'<a href="([^"]+)">[^<]+</a>', row(MAIN))
        self.assertEqual(named[0], "README.md")
        self.assertEqual(sorted(named), sorted(PAGES))

    def test_same_workflow_file(self):
        self.same(workflow, TRANSLATIONS)

    def test_same_comment_of_the_bot(self):
        """The bot does not speak these languages, so its words stay as they are."""
        self.same(comment, TRANSLATIONS)

    def test_same_versions_and_commits(self):
        self.same(lambda page: Counter(re.findall(r"\b[0-9a-f]{40}\b|\d+(?:\.\d+)+", page)))

    def test_same_sections(self):
        """In every section: as many lines in the lists and tables, the same names in code quotes, the same signs."""
        self.same(lambda page: len(sections(page)))
        self.same(lambda page: [Counter(re.findall(r"^(?:#+ |- |\| ?)", part, re.M)) for part in sections(page)])
        self.same(lambda page: [Counter(re.findall(r"`([^`\n]+)`", part)) for part in sections(page)])
        self.same(lambda page: re.findall(r"^\| (\W+) \*\*", page, re.M))

    def test_same_links(self):
        """Section by section. A translation has two more at the very end: the main text, and where to report a mistake."""
        main = [Counter(links(part)) for part in sections(MAIN)]
        for name, page in TRANSLATIONS.items():
            with self.subTest(name):
                last = page.strip().split("\n\n")[-1]
                self.assertEqual(links(last), ["README.md", ISSUES])
                self.assertEqual([Counter(links(part)) for part in sections(page.replace(last, ""))], main)
        with self.subTest("README.ru.md"):  # documents, pictures and anchors of its own, but for the same things
            page = PAGES["README.ru.md"]
            for russian, english in (("docs/ru/", "docs/"), ("/comment-ru-", "/comment-en-"), (".io/ledger", ".io/en/ledger")):
                page = page.replace(russian, english)
            page = re.sub(r"(\]\(\w+\.md)#[^)]+", r"\1", page)
            self.assertEqual([Counter(links(part)) for part in sections(page)], main)

    def test_menu_leads_to_the_same_sections(self):
        def menu(page):
            titles = [anchor(title) for title in re.findall(r"^## (.+)$", text(page), re.M)]
            self.assertEqual(len(set(titles)), len(titles), "GitHub adds -1 to the second of two equal anchors")
            return [titles.index(link) for link in re.findall(r'href="#([^"]+)"', page)]
        self.assertGreater(len(menu(MAIN)), 0)
        self.same(menu)


if __name__ == "__main__":
    unittest.main()
