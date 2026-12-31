#!/usr/bin/env python3
"""Verdandi: какие библиотеки Maven на самом деле сменили версию в этом PR.

Две половины, у каждой своя задача в workflow:

  collect  запускает Maven на коде PR и пишет списки в JSON. Прав нет, токена нет.
  comment  кода проекта не видит. Читает JSON, проверяет каждое поле и пишет один комментарий.

JSON из первой половины — чужие данные: PR мог подменить в нём что угодно. Поэтому текст комментария
целиком собирает вторая половина, а из файла берёт только то, что похоже на координаты библиотеки.
Только стандартная библиотека Python, ставить ничего не нужно.
"""
from __future__ import annotations

import argparse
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

PLUGIN = "org.apache.maven.plugins:maven-dependency-plugin:3.9.0:tree"
MARKER = "<!-- verdandi -->"
FORMAT = 2
MAX_JSON = 20 * 1024 * 1024
MAX_BODY = 60_000  # предел GitHub — 65 536 знаков
SHOW = 12  # строк в одном разделе до «и ещё N»
SPOILER = 250  # знаков на спойлер полного списка без самих строк
REST = 25  # семей в строке «Остальное»
MANY = 20  # проектов или путей в одной строке
MAX_AUTO, AUTO_SECONDS = 5, 300  # проектов вне названных сборок и секунд на всех: задача не должна упереться в свой предел

# ---------------------------------------------------------------- первая половина: списки


def git(repo, *args):
    done = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=False)
    if done.returncode:
        raise SystemExit(f"git {args[0]}: {done.stderr.strip()}")
    return done.stdout


def run_maven(mvn, folder, pom, out_name, log, timeout, pauses=(60, 180)):
    """Одно дерево. 429 от хранилища — не ошибка проекта: ждём и повторяем, но не больше двух раз."""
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
    """Дерево каждого модуля → плоский список. via — прямая зависимость, которая принесла библиотеку."""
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
    """Настройка pom: один путь или несколько, через запятую или с новой строки."""
    poms = []
    for item in filter(None, (part.strip() for part in re.split(r"[\n,]", text))):
        path = posixpath.normpath(item)
        if path.startswith(("/", "../")) or path == "..":
            raise SystemExit(f"pom: путь ведёт за пределы репозитория: {item}")
        if path not in poms:
            poms.append(path)
    if not poms:
        raise SystemExit("pom: не назван ни один файл")
    return poms


def folder_of(pom):
    return posixpath.dirname(pom) or "."


def changed_poms(repo, base, head, poms):
    """→ (какие pom.xml изменились, [строк добавлено, строк убрано])."""
    changed, lines = [], [0, 0]
    rows = git(repo, "diff", "--no-renames", "--numstat", "-z", base, head, "--", ":(glob)**/pom.xml",
               *(f":(literal){pom}" for pom in poms)).split("\0")
    for row in filter(None, rows):
        plus, minus, path = row.split("\t", 2)
        changed.append(path)
        lines = [lines[0] + int(plus), lines[1] + int(minus)]
    return changed, lines


def seen_poms(projects):
    """pom.xml всех модулей, которые вошли в проверенные сборки."""
    seen = {project["pom"] for project in projects}
    for project in projects:
        folders = {folder for side in project["sides"].values() for folder in side["modules"]} - {folder_of(project["pom"])}
        seen |= {posixpath.normpath(f"{folder}/pom.xml") for folder in folders}
    return seen


def broken(project):
    """[(сторона, статус)] — где список не построился."""
    return [(side, found["status"]) for side, found in project["sides"].items() if found["status"] in WHY]


def outside(changed, projects):
    """Изменённые pom.xml, которых нет ни в одной из проверенных сборок."""
    seen = seen_poms(projects)
    # Что входит в упавшую сборку, не узнать: молчим о её папке, потому что о самой сборке скажем.
    fallen = [folder_of(project["pom"]) for project in projects if broken(project)]
    return [pom for pom in changed if pom not in seen
            and not any(folder == "." or pom.startswith(folder + "/") for folder in fallen)]


def build(args, work, out, pom, number, auto=False, seconds=None):
    """Списки одного проекта до и после правки."""
    sides = {}
    until = time.monotonic() + seconds if auto else None
    for side in ("before", "after"):
        folder, modules = work / side, {}
        # Имя файла случайное: PR не сможет подложить готовый список под этим именем.
        out_name = f"derevo-{secrets.token_hex(12)}.json"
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
                print(f"::warning::Список «{side}» не построен ({status}), журнал — {log_path.name}")
                tail = log_path.read_text(encoding="utf-8", errors="replace").splitlines()[-25:]
                print("\n".join("  " + line.replace("::", ": :") for line in tail))
        sides[side] = {"status": status, "modules": modules}
        print(f"{pom.replace('::', ': :')}, {side}: {status}, модулей {len(modules)}", flush=True)
    return {"pom": pom, "auto": auto, "sides": sides}


def collect(args):
    repo, out, poms = Path(args.repo).resolve(), Path(args.out).resolve(), pom_list(args.pom)
    out.mkdir(parents=True, exist_ok=True)
    head = git(repo, "rev-parse", "HEAD").strip()
    base = git(repo, "rev-parse", "--verify", f"{args.base}^{{commit}}").strip()
    changed, lines = changed_poms(repo, base, head, poms)
    work, projects = Path(tempfile.mkdtemp(prefix="verdandi-")), []
    try:
        for side, revision in (("before", base), ("after", head)):
            git(repo, "worktree", "add", "--quiet", "--detach", str(work / side), revision)
        for pom in poms:
            if pom in seen_poms(projects):
                print(f"{pom}: уже проверен вместе с другой сборкой")
            else:
                projects.append(build(args, work, out, pom, len(projects) + 1))
        # Правка тронула pom.xml вне названных сборок — проверяем его отдельно. Ближние к корню — первыми: дальние
        # могут входить в них.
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
    result = {"format": FORMAT, "base": base, "head": head, "changed_poms": changed, "lines": lines,
              "projects": projects, "unchecked": outside(changed, projects)}
    (out / "spiski.json").write_text(json.dumps(result), encoding="utf-8")
    return 0


# ---------------------------------------------------------------- проверка чужого JSON

WORD = re.compile(r"[A-Za-z0-9_.\-]{1,200}")
VERSION = re.compile(r"[A-Za-z0-9_.\-+]{1,120}")
PATH = re.compile(r"[A-Za-z0-9_./\-]{1,200}")
SHA = re.compile(r"[0-9a-f]{40}")
SCOPES = {"compile", "runtime", "provided", "system", "test", ""}
WHY = {"maven-failed": "Maven завершился с ошибкой", "timeout": "Maven не уложился в отведённое время",
       "no-maven": "на раннере нет Maven", "empty": "Maven не отдал ни одного списка"}
STATUSES = {"ok", "absent", *WHY}  # absent — такого pom.xml на этой стороне нет


class BadData(ValueError):
    """Файл списков не такой, каким его пишет collect."""


def need(value, pattern, what):
    if not isinstance(value, str) or not pattern.fullmatch(value):
        raise BadData(f"недопустимое значение: {what}")
    return value


def shown_path(path):
    """Путь с пробелами или кириллицей — не нападение, но в комментарий его дословно не пускаем."""
    return path if isinstance(path, str) and PATH.fullmatch(path) else "(путь с особыми знаками)"


def load_side(source):
    if source["status"] not in STATUSES:
        raise BadData("неизвестный статус")
    modules = {}
    for number, (folder, module) in enumerate(sorted(source["modules"].items())):
        name = folder if PATH.fullmatch(folder) else f"modul-{number}"
        group, artifact = need(module["id"], re.compile(r"[^:]+:[^:]+"), "модуль").split(":")
        deps = []
        for dep in module["deps"]:
            g, a, kind, classifier, version, scope, optional, via = dep
            if scope not in SCOPES:
                raise BadData("неизвестная область")
            for part in via.split(":") if via else ():
                need(part, WORD, "via")
            if classifier:
                need(classifier, WORD, "classifier")
            deps.append(((need(g, WORD, "groupId"), need(a, WORD, "artifactId"), need(kind, WORD, "type"), classifier),
                         need(version, VERSION, "version"), scope, bool(optional), via))
        modules[name] = {"id": (need(group, WORD, "модуль"), need(artifact, WORD, "модуль")), "deps": deps}
    return {"status": source["status"], "modules": modules}


def load(path):
    if os.path.getsize(path) > MAX_JSON:
        raise BadData("файл списков слишком большой")
    try:
        with open(path, encoding="utf-8") as file:
            raw = json.load(file)
        if raw["format"] != FORMAT:
            raise BadData("другая версия формата")
        projects = [{"pom": shown_path(p["pom"]), "auto": bool(p["auto"]),
                     "sides": {side: load_side(p["sides"][side]) for side in ("before", "after")}}
                    for p in raw["projects"]]
        if not projects:
            raise BadData("в файле нет ни одного проекта")
        return {"base": need(raw["base"], SHA, "base"), "head": need(raw["head"], SHA, "head"),
                "changed": len(raw["changed_poms"]), "lines": [max(0, int(n)) for n in raw["lines"][:2]],
                "projects": projects, "unchecked": [shown_path(p) for p in raw["unchecked"]]}
    except BadData:
        raise
    except (KeyError, TypeError, ValueError, AttributeError, IndexError) as error:
        raise BadData(f"файл списков не читается ({type(error).__name__})") from error


# ---------------------------------------------------------------- сравнение версий

QUALIFIERS = {"alpha": -5, "a": -5, "beta": -4, "b": -4, "milestone": -3, "m": -3, "rc": -2, "cr": -2,
              "snapshot": -1, "": 0, "final": 0, "ga": 0, "release": 0, "sp": 1}


def version_key(version):
    """Порядок версий, как у Maven, в объёме нужном боту: числа числами, буквы по известному списку."""
    key = []
    for part in re.findall(r"\d+|[a-z]+", version.lower()):
        if part.isdigit():
            key.append((2, int(part), ""))
            continue
        drop_zeros(key)  # 2.0-rc1 и 2-rc1 — одно и то же
        key.append((1, QUALIFIERS[part], "") if part in QUALIFIERS else (1, 2, part))
    return drop_zeros(key)


def drop_zeros(key):
    while key and key[-1][:2] in ((2, 0), (1, 0)):
        key.pop()
    return key


def compare_versions(left, right):
    a, b = version_key(left), version_key(right)
    empty = (1, 0, "")  # 1.0 старше 1.0-rc1, но младше 1.0.1 и 1.0-sp1
    for i in range(max(len(a), len(b))):
        x, y = a[i] if i < len(a) else empty, b[i] if i < len(b) else empty
        if x != y:
            return -1 if x < y else 1
    return 0


def step(before, after):
    if compare_versions(before, after) > 0:
        return "down"
    first = [int(m.group()) if (m := re.match(r"\d+", v)) else -1 for v in (before, after)]
    # Версии-даты (20261213) меняют первое число каждый год — это не скачок.
    return "major" if first[0] != first[1] and max(first) < 1900 else "up"


# ---------------------------------------------------------------- семьи

# Семья — библиотеки, которые выходят вместе, под одним номером, и перечислены в общем BOM. Строка таблицы: имя, сколько
# первых чисел версии должны совпасть, «группа:имя» участника. Кто живёт в той же группе, но нумеруется сам
# (netty-tcnative, micrometer-tracing), в семью не входит. Таблица сверена с настоящими BOM — testy/bom.json.
FAMILIES = [(title, depth, re.compile(member)) for title, depth, member in (
    ("Jackson 2", 2, r"com\.fasterxml\.jackson(\.\w+)*:.+"),
    ("Jackson 3", 2, r"tools\.jackson(\.\w+)*:.+"),
    ("Spring Framework", 2, r"org\.springframework:spring-.+"),
    ("Spring Boot", 2, r"org\.springframework\.boot:.+"),
    ("Spring Security", 2, r"org\.springframework\.security:spring-security-(?!oauth2-authorization-server|rsa|jwt).+"),
    ("JUnit", 2, r"org\.junit\.(jupiter|platform|vintage):.+"),
    ("Netty", 3, r"io\.netty:(?!netty-tcnative).+"),  # второе число у Netty, Tomcat и Jetty не меняется годами
    ("Tomcat", 3, r"org\.apache\.tomcat(\.embed)?:tomcat-.+"),
    ("Jetty", 3, r"org\.eclipse\.jetty(\.(websocket|http2|http3|fcgi|compression|ee\d*)(\.\w+)*)?:(?!jetty-reactive).+"),
    ("Log4j", 2, r"org\.apache\.logging\.log4j:(?!log4j-(flume-ng|api-kotlin|api-scala)).+"),
    ("SLF4J", 2, r"org\.slf4j:.+"),
    ("Logback", 2, r"ch\.qos\.logback:.+"),
    ("Hibernate ORM", 2, r"org\.hibernate\.orm:.+"),
    ("Micrometer", 2, r"io\.micrometer:micrometer-(?!tracing).+"),
    ("gRPC", 2, r"io\.grpc:(?!grpc-kotlin).+"),
    ("Protobuf", 2, r"com\.google\.protobuf:protobuf-.+"),
    ("Kotlin", 2, r"org\.jetbrains\.kotlin:(?!kotlin-stdlib-(common|jdk7|jdk8)$).+"),  # эти три — пустые оболочки
    ("Groovy", 2, r"org\.apache\.groovy:.+"),
    ("AWS SDK", 2, r"software\.amazon\.awssdk:.+"),
    ("Testcontainers", 2, r"org\.testcontainers:.+"),
)]


def family(group, artifact):
    """→ (имя семьи, сколько чисел версии сверять) или None."""
    return next(((title, depth) for title, depth, rule in FAMILIES if rule.fullmatch(f"{group}:{artifact}")), None)


def release_line(title, depth, version):
    """Линия выпусков: 2.21.4 и 2.21 — одна и та же, 2.21 и 2.18 — разные."""
    found = re.match(r"\d+(\.\d+)*", version)
    numbers = ([int(n) for n in found.group().split(".")] if found else [])[:depth]
    numbers += [0] * (depth - len(numbers))
    if title == "JUnit" and numbers[0] == 1:
        numbers[0] = 5  # до JUnit 6 одна и та же линия звалась Jupiter 5.12 и Platform 1.12
    return tuple(numbers)


def mixed_families(modules):
    """семья → ({линия: (версии, библиотеки)}, модули), если в одном модуле встретились разные линии.

    Смотрим по модулю: у каждого свой classpath, и разные линии в разных модулях друг другу не мешают.
    """
    mixed = {}
    for place, module in sorted(modules.items()):
        members = defaultdict(set)
        for (group, artifact, _, _), version, *_ in module["deps"]:
            if known := family(group, artifact):
                members[known].add((artifact, version, release_line(*known, version)))
        for (title, _), found in members.items():
            lines = {line for artifact, _, line in found if artifact != "jackson-annotations"}
            # Аннотации у Jackson 2 и 3 общие, и третий тянет их вперёд: новее остальных — норма, старше — нет.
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


# ---------------------------------------------------------------- сравнение списков

PRODUCT, BUILD, TESTS = "product", "build", "tests"


def area(uses):
    """Куда попадает библиотека, если смотреть на все модули сразу."""
    if any(scope in ("compile", "runtime", "") and not optional for _, scope, optional, _ in uses.values()):
        return PRODUCT
    return BUILD if any(scope != "test" for _, scope, _, _ in uses.values()) else TESTS


def by_library(modules, own):
    """библиотека → {модуль: (версия, область, optional, via)}; собственные модули проекта не считаем."""
    found = defaultdict(dict)
    for name, module in modules.items():
        for key, version, scope, optional, via in module["deps"]:
            if key[:2] not in own:
                found[key][name] = (version, scope, optional, "" if tuple(via.split(":")) in own else via)
    return found


def versions(uses):
    return sorted({use[0] for use in uses.values()}, key=version_key)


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
        where = where if len(after_modules) > 1 else []  # модуль один — называть его незачем
        result["mixed_old" if same else "mixed_new"].append((title, lines, where, title in mixed_before))
    return result


def any_via(uses):
    vias = sorted({use[3] for use in uses.values()})
    return "" if "" in vias else vias[0]  # объявлена напрямую хоть где-то — «через» не нужно


def worst_step(old, new):
    """Модуль за модулем, а если общих модулей нет — по крайним версиям. Важнее всего понижение."""
    pairs = [(old[m][0], new[m][0]) for m in old.keys() & new.keys() if old[m][0] != new[m][0]]
    pairs = pairs or [(versions(old)[-1], versions(new)[-1])]
    kinds = {step(*pair) for pair in pairs}
    return next(kind for kind in ("down", "major", "up") if kind in kinds)


# ---------------------------------------------------------------- текст

AREA = {PRODUCT: "в продукт", BUILD: "только сборка", TESTS: "только тесты"}


def plural(number, one, few, many):
    tail, tens = number % 10, number % 100
    word = one if tail == 1 and tens != 11 else few if 2 <= tail <= 4 and not 12 <= tens <= 14 else many
    return f"{number} {word}"


def name(key):
    group, artifact, kind, classifier = key
    extra = "".join(f":{part}" for part in (kind if kind != "jar" else "", classifier) if part)
    return f"`{group}:{artifact}{extra}`"


def joined(values):
    return ", ".join(values)


def places(where):
    """1.4.0 в `app`; 1.6.0 в `db`"""
    return "; ".join(f"{version} в " + ", ".join(f"`{m}`" for m in modules[:4]) for version, modules in where.items())


def mixture(lines, where):
    """2.21.4 — `databind`; 2.18.6 — `core`, `jsr310` (в `app`)"""
    parts = []
    for _, (found, artifacts) in sorted(lines.items(), reverse=True):
        names = sorted(artifacts)
        more = f" и ещё {len(names) - 5}" if len(names) > 5 else ""
        parts.append(f"{joined(sorted(found, key=version_key, reverse=True))} — " + ", ".join(f"`{n}`" for n in names[:5]) + more)
    more = f" и ещё {len(where) - 4}" if len(where) > 4 else ""
    return "; ".join(parts) + ("" if not where else " (в " + ", ".join(f"`{m}`" for m in where[:4]) + more + ")")


def some(texts, limit=REST):
    return " · ".join(texts[:limit]) + (f" · и ещё {len(texts) - limit} — в полном списке" if len(texts) > limit else "")


def limited(rows, limit=SHOW):
    return rows if len(rows) <= limit + 1 else [*rows[:limit], f"- …и ещё {len(rows) - limit} — в полном списке"]


def families(changed):
    """Одна строка на семью: 15 модулей Spring с одинаковым скачком читаются как одно событие."""
    groups = defaultdict(list)
    for key, old, new, where, _, kind in changed:
        groups[(where, key[0], joined(old), joined(new), kind)].append(key)
    rows = []
    for (where, group, old, new, kind), keys in groups.items():
        count = plural(len(keys), "библиотека", "библиотеки", "библиотек")
        title = name(keys[0]) if len(keys) == 1 else f"`{group}` ({count})"
        rows.append((where, kind, len(keys), f"{title} {old} → {new}"))
    order = {PRODUCT: 0, BUILD: 1, TESTS: 2}
    return sorted(rows, key=lambda row: (order[row[0]], -row[2], row[3]))


def namesakes(diff):
    """Имена, под которыми в списке стоят библиотеки разных групп: их коротко не называем."""
    groups = defaultdict(set)
    for row in (*diff["changed"], *diff["added"], *diff["removed"]):
        groups[row[0][1]].add(row[0][0])
    return {artifact for artifact, found in groups.items() if len(found) > 1}


def arrivals(rows, sign, word, twins=frozenset()):
    """Добавленное и убранное — по тому, кто принёс: одна строка `poi` и с ней 8 вместо девяти строк."""
    groups = defaultdict(list)
    for key, found, where, via in rows:
        groups[via or ":".join(key[:2])].append((key, found, where, via))
    out = []
    for root, items in sorted(groups.items(), key=lambda pair: (-len(pair[1]), pair[0])):
        own = [f"{name(k)} {joined(v)}{note(w)}" for k, v, w, via in items if not via]
        rest = [f"{name(k) if k[1] in twins else f'`{k[1]}`'} {joined(v)}{note(w)}" for k, v, w, via in items if via]
        line = f"{word}: {', '.join(own)}" if own else f"{word} через `{root}`: "
        if rest:
            line += (f", и с ней {len(rest)}: " if own else "") + ", ".join(rest[:6])
            line += f" и ещё {len(rest) - 6}" if len(rest) > 6 else ""
        out.append(f"- {sign} {line}")
    return limited(out)


def through(via):
    return f" — через `{via}`" if via else ""


def note(where):
    return "" if where == PRODUCT else f" ({AREA[where]})"


def compared(data, commit):
    """Что с чем сравнили. В PR проверка собирает слияние — коммит, которого у автора нет: называем и его собственный."""
    base, head = data["base"][:8], data["head"]
    if SHA.fullmatch(commit) and commit != head:
        return f"`{base}` и его слияние с коммитом `{commit[:8]}`"
    return f"`{base}` и `{head[:8]}`"


def headline(project, diff, down, size):
    """Первые строки проекта: сколько чего сменилось."""
    before, after = (project["sides"][side]["status"] for side in ("before", "after"))
    if before == after == "absent":
        return ["⚠️ Такого файла нет ни до правки, ни после: проверьте настройку `pom`."]
    if before == "absent":
        return [f"**Новый проект: библиотек {diff['after']}**" + (f"\n\nПравка: {size}." if size else "")]
    if after == "absent":
        return [f"**Проект убран: библиотек было {diff['before']}**" + (f"\n\nПравка: {size}." if size else "")]
    changed = diff["changed"]
    if not different(diff):
        return [f"Библиотеки те же: {diff['before']} до правки и {diff['after']} после, версии совпали"
                + (f" ({size})." if size else ".")]
    parts = [(where, sum(c[3] == where for c in changed)) for where in (PRODUCT, BUILD, TESTS)]
    split = ", ".join(f"{AREA[where]} — {n}" for where, n in parts if n)
    second = " ".join(filter(None, [f"Правка: {size}." if size else "", f"Из сменивших версию: {split}." if split else ""]))
    return [f"**Сменили версию: {len(changed)} из {diff['before']} · добавлено {len(diff['added'])} · "
            f"убрано {len(diff['removed'])} · понижено {len(down)}**", *(["", second] if second else [])]


def different(diff):
    return any(diff[what] for what in ("changed", "added", "removed", "to_product", "split_new", "mixed_new"))


def section(project, size=""):
    """Один проект → (есть ли о чём писать, строки текста, строки полного списка)."""
    if failed := broken(project):
        return True, [f"⚠️ Не смог построить список библиотек **{'до' if side == 'before' else 'после'}** правки: "
                      f"{WHY[status]}. Сравнения нет — это не значит, что изменений нет. Журнал — в прогоне."
                      for side, status in failed], []
    absent = [side for side, found in project["sides"].items() if found["status"] == "absent"]
    diff = compare(project)
    changed = diff["changed"]
    down = [c for c in changed if c[5] == "down"]
    major = [c for c in changed if c[5] == "major"]
    out = headline(project, diff, down, size)
    rows = [f"- ⬇️ Версия **понизилась**: {name(k)} {joined(o)} → {joined(n)}{note(w)}{through(v)}"
            for k, o, n, w, v, _ in down]
    rows += [f"- 🔀 В модулях **разные версии**: {name(k)} — {places(where)}" for k, where in diff["split_new"]]
    rows += [f"- 🧩 Семья **{title}** {'всё ещё ' if was else ''}вразнобой: {mixture(lines, where)}"
             for title, lines, where, was in diff["mixed_new"]]
    rows += [f"- ⬆️ Из тестов — в продукт: {name(k)} {joined(v)}{through(via)}" for k, v, via in diff["to_product"]]
    for place in (PRODUCT, BUILD, TESTS):
        jumps = [text for w, _, _, text in families(major) if w == place]
        if jumps:
            rows.append(f"- ⚠️ Сменилось первое число версии ({AREA[place]}): {some(jumps)}")
    if not absent:  # у нового проекта «добавлено» всё: перечислять это по одной незачем
        twins = namesakes(diff)
        rows += arrivals(diff["added"], "➕", "Добавлено", twins) + arrivals(diff["removed"], "➖", "Убрано", twins)
    if rows:
        out += ["", "**Посмотреть глазами**", *rows]
    rest = [text for w, _, _, text in families([c for c in changed if c[5] == "up"]) if w == PRODUCT]
    if rest:
        out += ["", f"**Остальное в продукт:** {some(rest)}"]
    if not absent and (diff["modules_added"] or diff["modules_removed"]):
        marks = [f"+`{m}`" for m in diff["modules_added"]] + [f"−`{m}`" for m in diff["modules_removed"]]
        out += ["", "Модули: " + ", ".join(limited(marks, 8))]
    if diff["mixed_old"]:
        out += ["", "<details><summary>Семья вразнобой — было и до этой правки: "
                f"{joined([title for title, *_ in diff['mixed_old']])}</summary>\n"]
        out += [f"- **{title}**: {mixture(lines, where)}" for title, lines, where, _ in diff["mixed_old"]] + ["</details>"]
    if diff["split_old"]:
        out += ["", "<details><summary>Разные версии в модулях — было и до этой правки: "
                f"{len(diff['split_old'])}</summary>\n"]
        out += [f"- {name(k)} — {places(where)}" for k, where in diff["split_old"][:30]] + ["</details>"]
    table = [f"| {name(k)} | {joined(o)} | {joined(n)} | {AREA[w]} |" for k, o, n, w, _, _ in changed]
    table += [f"| {name(k)} | — | {joined(v)} | {AREA[w]} |" for k, v, w, _ in diff["added"]]
    table += [f"| {name(k)} | {joined(v)} | — | {AREA[w]} |" for k, v, w, _ in diff["removed"]]
    return different(diff) or bool(absent), out, table


def full_list(table, room):
    """Полный список под спойлером — сколько строк поместится."""
    head = "\n<details><summary>Полный список</summary>\n\n| библиотека | было | стало | куда |\n|---|---|---|---|\n"
    tail, rows = "\n</details>\n", []
    room -= SPOILER
    for row in table:
        room -= len(row) + 1
        if room < 0:
            rows.append(f"\nНе поместилось строк: {len(table) - len(rows)}.")
            break
        rows.append(row)
    return head + "\n".join(rows) + tail if table else ""


def not_checked(data):
    """Чего бот не видел, он говорит сам: его молчание прочтут как «ничего не изменилось»."""
    texts = [f"`{p['pom']}` — не входит в основную сборку, а отдельно не построился: {WHY[broken(p)[0][1]]}"
             for p in data["projects"] if p["auto"] and broken(p)]
    texts += [f"`{p}` — этот `pom.xml` не входит в проверенные сборки, его библиотек в списке нет" for p in data["unchecked"]]
    return f"⚠️ **Не проверено:** {row(texts, '; ')}." if texts else ""


def row(texts, between=", "):
    return between.join(texts[:MANY]) + (f"{between}и ещё {len(texts) - MANY}" if len(texts) > MANY else "")


def render(data, run_url="", commit=""):
    """→ (есть ли о чём писать, текст комментария). commit — последний коммит автора PR."""
    link = f" · [прогон]({run_url})" if run_url else ""
    foot = f"\n<sub>Бот Verdandi сравнил {compared(data, commit)}{link}</sub>\n"
    poms = plural(data["changed"], "файл", "файла", "файлов")
    size = f"{poms} `pom.xml`, +{data['lines'][0]} −{data['lines'][1]}" if data["changed"] else "`pom.xml` не менялся"
    missed = not_checked(data)
    shown = [p for p in data["projects"] if not (p["auto"] and broken(p))]
    parts, quiet, news = [], [], bool(missed)  # часть — (текст, строки полного списка)
    if len(shown) == 1:
        loud, lines, table = section(shown[0], size)
        news = news or loud
        parts.append(("\n".join([MARKER, "### Что приехало", *lines]) + "\n", table))
    else:
        for project in shown:
            loud, lines, table = section(project)
            news = news or loud
            if loud or len(lines) > 1:
                mark = " — отдельный проект" if project["auto"] else ""
                parts.append((f"\n#### `{project['pom']}`{mark}\n" + "\n".join(lines) + "\n", table))
            else:
                quiet.append(f"`{project['pom']}` — {compare(project)['after']}")
        top = f"{MARKER}\n### Что приехало\nПроверено проектов: {len(shown)}, без изменений — {len(quiet)}. Правка: {size}.\n"
        parts.insert(0, (top, []))
    end = (f"\nБиблиотеки те же: {row(quiet)}.\n" if quiet else "") + (f"\n{missed}\n" if missed else "") + foot
    room, body = MAX_BODY - len(end), ""
    for number, (text, _) in enumerate(parts):  # сначала место тексту, полным спискам — что осталось
        if number and len(text) + SPOILER > room:
            end = f"\nНе поместилось проектов: {len(parts) - number}.\n" + end
            parts = parts[:number]
            break
        room -= len(text) + SPOILER
    for text, table in parts:
        spoiler = full_list(table, room + SPOILER)
        room -= max(0, len(spoiler) - SPOILER)
        body += text + spoiler
    return news, body + end


# ---------------------------------------------------------------- вторая половина: комментарий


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
        """Свой прежний комментарий. Метку может вписать кто угодно, поэтому сверяем и автора."""
        for page in range(1, 31):
            batch = self.call("GET", f"/issues/{number}/comments?per_page=100&page={page}")
            for item in batch:
                if (item.get("user") or {}).get("login") == login and (item.get("body") or "").startswith(MARKER):
                    return item
            if len(batch) < 100:
                return None
        return None


def publish(api, number, body, news, when, login):
    """Один комментарий на PR: есть — обновить, нет — создать, сказать нечего — молчать."""
    mine = api.own_comment(number, login)
    if mine:
        if mine["body"].strip() == body.strip():
            return "не изменился"
        api.call("PATCH", f"/issues/comments/{int(mine['id'])}", {"body": body})
        return "обновлён"
    if not news and when != "always":
        return "не нужен"
    api.call("POST", f"/issues/{number}/comments", {"body": body})
    return "создан"


def comment(args, env=os.environ, api_class=GitHub):
    run_url = ""
    if env.get("GITHUB_RUN_ID"):
        run_url = f"{env['GITHUB_SERVER_URL']}/{env['GITHUB_REPOSITORY']}/actions/runs/{env['GITHUB_RUN_ID']}"
    # Номер PR и коммит автора берём из события, а не из файла: иначе PR мог бы писать в чужой PR.
    pull = None
    if env.get("GITHUB_EVENT_PATH"):
        with open(env["GITHUB_EVENT_PATH"], encoding="utf-8") as file:
            pull = json.load(file).get("pull_request")
    try:
        news, body = render(load(args.data), run_url, str(pull["head"].get("sha") or "") if pull else "")
    except (BadData, OSError) as error:
        print(f"::error::Списки не приняты: {error}")
        return 1
    if env.get("GITHUB_STEP_SUMMARY"):
        with open(env["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as summary:
            summary.write(body)
    else:
        print(body)
    if not env.get("GITHUB_EVENT_PATH"):
        return 0
    if not pull:
        print("Это не PR — итог только в сводке прогона.")
        return 0
    if ((pull["head"].get("repo") or {}).get("full_name")) != env["GITHUB_REPOSITORY"]:
        print("::notice::PR из форка: права писать комментарий нет, итог — в сводке прогона.")
        return 0
    if not env.get("GITHUB_TOKEN"):
        print("::notice::Токен не передан, итог — в сводке прогона.")
        return 0
    api = api_class(env["GITHUB_TOKEN"], env["GITHUB_REPOSITORY"], env.get("GITHUB_API_URL", "https://api.github.com"))
    try:
        print("Комментарий", publish(api, int(pull["number"]), body, news, args.when, args.login))
    except urllib.error.HTTPError as error:
        # Чужой PR из-за бота красным не делаем: итог уже в сводке.
        print(f"::warning::GitHub ответил {error.code}, комментария нет, итог — в сводке прогона."
              + (" Проверьте право pull-requests: write." if error.code in (403, 404) else ""))
    except urllib.error.URLError as error:
        print(f"::warning::GitHub недоступен ({type(error.reason).__name__}), итог — в сводке прогона.")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description="Какие библиотеки сменили версию в этом PR")
    commands = parser.add_subparsers(dest="command", required=True)
    first = commands.add_parser("collect", help="построить списки до и после (запускает Maven)")
    first.add_argument("--repo", default=".")
    first.add_argument("--base", default="HEAD^1", help="с чем сравнивать; у PR это первый родитель слияния")
    first.add_argument("--pom", default="pom.xml", help="корневой pom.xml; несколько — через запятую или с новой строки")
    first.add_argument("--mvn", default="mvn")
    first.add_argument("--timeout", type=int, default=600, help="секунд на одно дерево")
    first.add_argument("--out", required=True)
    second = commands.add_parser("comment", help="проверить списки и написать комментарий")
    second.add_argument("--data", required=True)
    second.add_argument("--when", choices=("changes", "always"), default="changes")
    second.add_argument("--login", default="github-actions[bot]")
    args = parser.parse_args(argv)
    return collect(args) if args.command == "collect" else comment(args)


if __name__ == "__main__":
    sys.exit(main())
