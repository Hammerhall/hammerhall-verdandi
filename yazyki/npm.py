"""Verdandi, язык npm: package-lock.json → список пакетов.

npm не запускает, в сеть не ходит, файлов не открывает: на входе байты, на выходе записи. Что в записи — сказано рядом,
в __init__.py; общее для всех языков — в sverka.py. Здесь только то, что знает один npm. О формате файла:
https://docs.npmjs.com/cli/v11/configuring-npm/package-lock-json
"""
from __future__ import annotations

import json
import posixpath
import re
from collections import deque
from urllib.parse import unquote, urlsplit

TITLE = "npm"
FILES = ("**/package-lock.json", "**/npm-shrinkwrap.json")
NOT_YET = ("**/pnpm-lock.yaml", "**/yarn.lock")  # тоже пакеты npm, но своя запись: пока только говорим, что не прочли
INSIDE = "node_modules/"
FORMATS = (2, 3)  # 1 — это npm 5 и 6: в нём нет раздела packages
READS = "`lockfileVersion` 2, 3 (npm 7+)"
USUAL = "registry"
AREAS = ("product", "dev")
TREE = True
WORDS = {}  # хватает общих: npm — это и есть пакеты из реестра
# Больше этого не бывает: в больших проектах — тысячи пакетов, места до 110 знаков, поиска до миллиона.
MAX_PACKAGES, MAX_PLACE = 200_000, 1000
MAX_SEARCH = 30_000_000  # длина места × сколько пакетов оттуда просят, по всем местам

NAME = re.compile(r"(@[A-Za-z0-9._~\-]{1,214}/)?[A-Za-z0-9._~\-]{1,214}")
VERSION = re.compile(r"[0-9]{1,16}(\.[0-9]{1,16}){0,3}(-[0-9A-Za-z.\-]{1,100})?(\+[0-9A-Za-z.\-]{1,100})?")
SUM = re.compile(r"(md5|sha1|sha256|sha384|sha512)-[A-Za-z0-9+/]{16,100}={0,2}")
COMMIT = re.compile(r"[0-9a-f]{40}([0-9a-f]{24})?")
# Адрес с обратной чертой, пробелом или не латиницей Python и Node разбирают по-разному: https://zlo\\@registry.npmjs.org/… для
# Python — реестр npm, а npm идёт на zlo. Сам npm таких адресов не пишет.
CLEAR = re.compile(r"[!-\[\]-~]+")
SCRIPTS = ("preinstall", "install", "postinstall")


# ---------------------------------------------------------------- версии

def order(version):
    """Порядок semver: 1.0.0-rc.2 < 1.0.0-rc.10 < 1.0.0. Хвост после «+» порядка не меняет."""
    numbers, _, early = version.partition("+")[0].partition("-")
    words = [(0, int(word), "") if word.isdigit() else (1, 0, word) for word in early.split(".")] if early else []
    return [int(n) for n in numbers.split(".") if n], not early, words


def line(version):
    """Линия, внутри которой обещана совместимость: 1.2.3 → [1], 0.3.1 → [0, 3]. Так же считает ^ в package.json."""
    numbers = order(version)[0]
    first = next((i for i, n in enumerate(numbers) if n), len(numbers))
    return numbers[:first + 1]


def breaking(old, new):
    return line(old) != line(new)


def family(name):
    """Пакеты одного @scope с одинаковым скачком читаются как одно событие."""
    return name.partition("/")[0] + "/" if name.startswith("@") else ""


# ---------------------------------------------------------------- разбор файла

def source(name, version, entry):
    """→ (вид, адрес, коммит). Логин с паролем и хвост после «?» из адреса не берём."""
    where = entry.get("resolved")
    if not yes(where):
        return ("bundle" if yes(entry.get("inBundle")) else "unknown"), "", ""
    if not isinstance(where, str):
        return "url", "?", ""  # адрес списком npm тоже поймёт
    if where.startswith("file:"):
        return "file", where[5:], ""
    git = where.startswith("git")
    if not CLEAR.fullmatch(where):
        return "git" if git else "url", "?", ""
    try:
        url = urlsplit(where)
        host = (url.hostname or "") + (f":{url.port}" if url.port else "")
    except ValueError:
        return "git" if git else "url", "?", ""
    path = unquote(url.path)
    if not host and not git:
        return "url", where, ""  # имя пакета, папка, https:///…: такого в поле resolved не бывает
    if git:
        return "git", host + path.removesuffix(".git"), url.fragment if COMMIT.fullmatch(url.fragment) else ""
    host = ("" if url.scheme == "https" else f"{url.scheme}://") + host
    if not VERSION.fullmatch(version):
        return "url", host + path, ""
    # В адресе архива из реестра после имени пакета — только та же версия. Иначе под этим именем приедет что-то другое. Что стоит
    # перед именем, входит в адрес реестра: npm.jsr.io/~/11 — такой же реестр, как и registry.npmjs.org.
    number, short = version.partition("+")[0], name.rpartition("/")[2]
    if path.endswith(f"{number}.tgz"):
        for folder in ("-/", "download/", "", f"-/{number}/"):
            for file in (f"{short}-", f"{name}-", ""):
                if path.endswith(end := f"/{name}/{folder}{file}{number}.tgz"):
                    return "registry", host + path.removesuffix(end), ""
    if path.startswith(start := f"/download/{name}/{number}/") and COMMIT.fullmatch(path.removeprefix(start)):
        return "registry", host, ""  # так устроен адрес в GitHub Packages
    # Не реестр: версию в адресе заменяем звёздочкой, чтобы о том же месте не говорить при каждой новой версии.
    return "url", "?" if "*" in path else host + path.replace(number, "*"), ""


def sums(entry, commit):
    """Контрольные суммы содержимого; у пакета из Git это коммит."""
    text = entry.get("integrity")
    found = [part.partition("?")[0] for part in text.split()] if isinstance(text, str) else []
    return sorted({part for part in found if SUM.fullmatch(part)} | ({f"git-{commit}"} if commit else set()))


def needs(entry, own):
    """Кого просит пакет. devDependencies ставят только своим пакетам, чужим — нет."""
    for part in ("dependencies", "optionalDependencies", "peerDependencies", *(("devDependencies",) if own else ())):
        if isinstance(entry.get(part), dict):
            yield from entry[part]


def find(packages, place, name):
    """Место, где Node найдёт пакет: в node_modules этой папки, потом папки выше — и так до корня."""
    while True:
        spot = f"{place}/{INSIDE}{name}" if place else INSIDE + name
        if spot in packages:
            return spot
        if not place:
            return None
        place = place.rpartition("/")[0]


def text(entry, key):
    return entry[key] if isinstance(entry.get(key), str) else ""


def yes(value):
    """Да ли это для npm: он написан на JavaScript, и там «да» — всё, кроме пустого, нуля и false."""
    return value not in (None, False, "", 0)


def runs(entry):
    """Запустит ли npm код при установке. Сценарии, вписанные прямо в файл, он тоже выполняет, хотя сам их туда не пишет."""
    scripts = entry.get("scripts")
    return yes(entry.get("hasInstallScript")) or (
        isinstance(scripts, dict) and any(yes(scripts.get(name)) for name in SCRIPTS))


def spot_of(place):
    """Место в том виде, в каком его поймёт npm: x/../node_modules/a — это node_modules/a."""
    return "" if (clean := posixpath.normpath(place)) == "." else clean


def read(data):
    """Байты файла → записи и прямые зависимости; не вышло — слово, почему."""
    try:
        lock = json.loads(data.decode("utf-8-sig"))
    except (ValueError, RecursionError):
        return "unreadable"
    if not isinstance(lock, dict):
        return "unreadable"
    if lock.get("lockfileVersion") not in FORMATS or not isinstance(lock.get("packages"), dict):
        return "format"
    packages = {spot_of(place): entry for place, entry in lock["packages"].items() if isinstance(entry, dict)}
    search = sum((len(place) + 1) * sum(1 for _ in needs(entry, True)) for place, entry in packages.items())
    if len(packages) > MAX_PACKAGES or max(map(len, packages), default=0) > MAX_PLACE or search > MAX_SEARCH:
        return "too-big"
    copies, direct = {}, []
    for place, entry in packages.items():
        inside, folder = place.rpartition(INSIDE)[2], None
        if INSIDE not in place:
            continue  # корень и свои пакеты: их собирает сам проект
        if yes(entry.get("link")):
            folder = text(entry, "resolved")
            entry = packages.get(spot_of(folder), {})
        name, version = text(entry, "name") or inside, text(entry, "version")
        kind, address, commit = ("folder", folder, "") if folder is not None else source(name, version, entry)
        copies[place] = {
            "name": name, "version": version, "area": "dev" if entry.get("dev") is True else "product",
            "kind": kind, "address": address, "sums": [] if folder is not None else sums(entry, commit),
            "script": folder is None and runs(entry), "alias": inside if inside != name else ""}
    own = [place for place in packages if INSIDE not in place]
    for place in own:
        for asked in sorted(set(needs(packages[place], True))):
            spot = find(packages, place, asked)
            if spot and copies[spot]["kind"] != "folder":
                direct.append({"from": place or ".", "as": asked, "name": copies[spot]["name"],
                               "version": copies[spot]["version"], "spot": spot})
    return {"copies": copies, "direct": direct, "own": len(own), "packages": packages}


def brought(tree, first):
    """место → имя прямой зависимости, которая привела пакет. Начинаем с first — с тех, кого PR изменил."""
    came = {}
    for chosen in (True, False):
        queue = deque((d["spot"], d["name"]) for d in tree["direct"] if (d["name"] in first) is chosen)
        while queue:
            place, root = queue.popleft()
            if place in came or tree["copies"][place]["kind"] == "folder":
                continue
            came[place] = root
            queue.extend((spot, root) for asked in needs(tree["packages"][place], False)
                         if (spot := find(tree["packages"], place, asked)) and spot not in came)
    return came
