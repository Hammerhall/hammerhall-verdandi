"""Tests that keep this repository in English: no Russian words in Latin letters, Russian letters only in what the bot says."""
import ast
import io
import re
import subprocess
import tokenize
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CYRILLIC = re.compile(r"[\u0400-\u04ff]+")
# The words that used to stand here in Latin letters, and a few that could. They are written in Russian and turned into Latin
# letters below: this way a search for any of them finds nothing, not even this list.
KNOWN = """
    вася версии версия ветка впереди всем выпуск дерево деревья задача запустили зависимости зло значки касса команда кто
    ломается мой новая норма обновление обновления опечатка отдельно ошибка пакет пакеты папка подмена правка пример проба
    проверка проверки проект разбор разнобой свежесть сверка склад слова списки старая старое строка строки таблица тайна так
    такого тесты файлы хитрец чужое чужой шаблон языки
"""
LATIN = str.maketrans(dict(zip("абвгдежзийклмнопрстуфхцчшщъыьэюя", (
    *("a", "b", "v", "g", "d", "e", "zh", "z", "i", "j", "k", "l", "m", "n", "o", "p", "r", "s", "t", "u", "f", "h"),
    *("c", "ch", "sh", "sch", "", "y", "", "e", "yu", "ya")), strict=True)))
TEXTS = {".py", ".yml", ".toml", ".md", ".json", ".txt"}


def files(*suffixes):
    """Path from the root → text, for the files Git knows."""
    done = subprocess.run(["git", "-C", str(ROOT), "ls-files", "-z"], capture_output=True, check=False)
    if done.returncode:
        raise unittest.SkipTest("no Git here, so the list of files is unknown")
    paths = [path for path in done.stdout.decode().split("\0") if path and (ROOT / path).is_file()]
    return {path: (ROOT / path).read_text(encoding="utf-8") if Path(path).suffix in TEXTS else "" for path in paths
            if not suffixes or path.endswith(suffixes)}


def strings(node):
    """Every string outside the WORDS tables: (line, text, is it a docstring)."""
    if isinstance(node, (ast.Assign, ast.AnnAssign)) and ast.unparse(node).startswith("WORDS"):
        return
    for child in ast.iter_child_nodes(node):
        if isinstance(child, ast.Constant) and isinstance(child.value, str):
            yield child.lineno, child.value, isinstance(node, ast.Expr)
        yield from strings(child)


class English(unittest.TestCase):
    def test_no_russian_words_in_latin_letters(self):
        known = {word.translate(LATIN) for word in KNOWN.split()}
        self.assertTrue(all(word.isascii() for word in known))
        found = []
        for path, text in files().items():
            if path != "CHANGELOG.md":  # it says what the old names were
                words = {word.lower() for word in re.findall(r"[A-Z]?[a-z]+|[A-Z]+", f"{path}\n{text}")}
                found += [f"{path}: {word}" for word in sorted(words & known)]
        self.assertEqual(found, [])

    def test_no_russian_letters_in_file_names_and_settings(self):
        self.assertEqual([path for path in files() if CYRILLIC.search(path)], [])
        settings = files(".yml", ".toml")
        self.assertIn("action.yml", settings)
        self.assertEqual([path for path, text in settings.items() if CYRILLIC.search(text)
                          and not path.startswith(".github/ISSUE_TEMPLATE/")], [])  # the forms invite people to write in Russian

    def test_russian_in_the_code_is_only_what_the_bot_says(self):
        """Names, comments and docstrings: none. Strings: the WORDS tables, and in the tests, words out of those tables."""
        code, found = files(".py"), []
        trees = {path: ast.parse(text) for path, text in code.items()}
        said = " ".join(node.value.lower() for tree in trees.values() for table in ast.walk(tree)
                        if isinstance(table, (ast.Assign, ast.AnnAssign)) and ast.unparse(table).startswith("WORDS")
                        for node in ast.walk(table) if isinstance(node, ast.Constant) and isinstance(node.value, str))
        for path, text in code.items():
            for token in tokenize.generate_tokens(io.StringIO(text).readline):
                if token.type in (tokenize.COMMENT, tokenize.NAME) and CYRILLIC.search(token.string):
                    found.append(f"{path}:{token.start[0]}: {token.string}")
            if path == "tests/test_names.py":
                continue
            for line, value, is_docstring in strings(trees[path]):
                words = CYRILLIC.findall(value.lower())
                if words and (is_docstring or not path.startswith("tests/") or any(word not in said for word in words)):
                    found.append(f"{path}:{line}: {value}")
        self.assertEqual(found, [])


if __name__ == "__main__":
    unittest.main()
