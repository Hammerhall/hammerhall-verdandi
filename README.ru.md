<img src="docs/pictures/banner.svg" alt="Verdandi: что на самом деле меняет пул-реквест в ваших библиотеках" width="100%">

<p align="center">
<a href="README.md">English</a> &nbsp;·&nbsp;
<a href="README.ru.md">Русский</a> &nbsp;·&nbsp;
<a href="README.zh-CN.md">简体中文</a> &nbsp;·&nbsp;
<a href="README.pt-BR.md">Português (Brasil)</a> &nbsp;·&nbsp;
<a href="README.ja.md">日本語</a> &nbsp;·&nbsp;
<a href="README.es.md">Español</a>
</p>

<p align="center">
<a href="https://github.com/marketplace/actions/hammerhall-verdandi"><img src="https://img.shields.io/badge/marketplace-Hammerhall%20Verdandi-3D1C52?logo=githubactions&amp;logoColor=white" alt="GitHub Marketplace: Hammerhall Verdandi"></a>
<a href="https://github.com/Hammerhall/hammerhall-verdandi/releases"><img src="https://img.shields.io/github/v/release/Hammerhall/hammerhall-verdandi?color=3D1C52&amp;label=release" alt="Последний выпуск"></a>
<a href="https://github.com/Hammerhall/hammerhall-verdandi/actions/workflows/checks.yml"><img src="https://github.com/Hammerhall/hammerhall-verdandi/actions/workflows/checks.yml/badge.svg?branch=main" alt="Проверки на main"></a>
<a href="LICENSE"><img src="https://img.shields.io/badge/license-Apache%202.0-3D1C52" alt="Лицензия: Apache 2.0"></a>
</p>

<p align="center">
<a href="#как-подключить">Как подключить</a> &nbsp;|&nbsp;
<a href="#на-что-он-укажет">На что он укажет</a> &nbsp;|&nbsp;
<a href="#что-он-умеет-читать">Что он умеет читать</a> &nbsp;|&nbsp;
<a href="#документация">Документация</a>
</p>

Вы меняете одну строку, а вместе с ней меняются десятки библиотек. В диффе видна только эта строка. Verdandi сравнивает всё
дерево библиотек до правки и после и пишет в пул-реквест **одним комментарием**, что поменялось на самом деле:

<picture>
<source media="(prefers-color-scheme: dark)" srcset="docs/pictures/comment-ru-dark.png">
<img src="docs/pictures/comment-ru-light.png" alt="Комментарий бота: 7 библиотек из 8 сменили версию, 2 добавлены, 1 понизилась. Тот же текст свёрнут ниже." width="100%">
</picture>

<details>
<summary>Тот же комментарий текстом. Проект и библиотеки выдуманы, слова — настоящий вывод бота</summary>

> ### Что приехало
> **Сменили версию: 7 из 8 · добавлено 2 · убрано 0 · понижено 1**
>
> Правка: 2 файла `pom.xml`, +31 −2. Из сменивших версию: в продукт — 6, только тесты — 1.
>
> **Посмотреть глазами**
> - ⬇️ Версия **понизилась**: `com.example.fonts:metrics` 7.5.0 → 7.3.0 — через `com.example.sheets:excel`
> - 🔀 В модулях **разные версии**: `com.example.storage:files` — 1.4.0 в `checkout`; 1.6.0 в `warehouse`
> - ⚠️ Сменилось первое число версии (в продукт): `com.example.mail:client` 5.2.1 → 6.0.0
> - ➕ Добавлено: `com.example.sheets:excel` 5.4, и с ней 1: `charts` 1.8
>
> **Остальное в продукт:** `com.example.platform` (4 библиотеки) 4.1.0 → 4.2.0

</details>

Пул-реквест он не красит и ничего не правит. Новый push обновляет тот же комментарий. Если библиотеки не изменились, бот
молчит.

## На что он укажет

| знак | о чём говорит |
|---|---|
| ⬇️ **Понижение** | версия стала ниже, и какая библиотека её утянула |
| 🔀 **Разные версии** | одна библиотека, а в модулях две версии |
| 🧩 **Семья вразнобой** | половина Jackson — 2.21, половина — 2.18: такую смесь её авторы не проверяли |
| ⚠️ **Большой скачок** | сменилось первое число версии: 5.2.1 → 6.0.0 |
| 🚨 **Версия та же, содержимое другое** | версия осталась, а контрольная сумма, коммит или источник сменились (npm, Python, действия GitHub) |
| ⚙️ **Код при установке** | пакет теперь исполняет свой код, когда его ставят (npm, Python) |
| ➕ **Новое и ушедшее** | что добавилось, что приехало следом, что пропало |
| 📦 **Куда попадёт** | в продукт или только в тесты и разработку |

## Как подключить

Сохраните это как `.github/workflows/verdandi.yml`:

```yaml
name: Verdandi

on:
  pull_request:
    paths: # leave the ones you have
      - '**/pom.xml'
      - '.mvn/**'
      - '**/package-lock.json'
      - '**/uv.lock'
      - '**/poetry.lock'
      - '**/*requirements*.txt'
      - '.github/workflows/**'

concurrency:
  group: verdandi-${{ github.event.pull_request.number }}
  cancel-in-progress: true

permissions: {}

jobs:
  lists: # runs Maven on the code of the pull request, so it may only read
    runs-on: ubuntu-24.04
    timeout-minutes: 15
    permissions:
      contents: read
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
        with:
          fetch-depth: 2
          persist-credentials: false
      - uses: Hammerhall/hammerhall-verdandi@488e32815893e1731065cb357180da0a4db37d8d # v0.3.0
        with:
          mode: collect
          language: ru

  comment: # writes to the pull request, so the code of the project never gets here
    needs: lists
    runs-on: ubuntu-24.04
    timeout-minutes: 5
    permissions:
      pull-requests: write # one comment; this job has no code and no secrets
    steps:
      - uses: Hammerhall/hammerhall-verdandi@488e32815893e1731065cb357180da0a4db37d8d # v0.3.0
        with:
          mode: comment
          language: ru
```

Это всё. Ни секретов, ни учётной записи, ни сервера. Следующий пул-реквест, который тронет библиотеки, получит комментарий.

Убрать бота — удалить этот файл.

## Что он умеет читать

| язык | сейчас |
|---|---|
| **Maven** | работает |
| **npm**: TypeScript и JavaScript | работает, [страница о нём](docs/ru/npm.md) |
| **Python**: uv, Poetry, Pipenv, pip | работает, [страница о нём](docs/ru/python.md) |
| **Действия GitHub**: `uses:` в файлах проверок | работает, [страница о них](docs/ru/github-actions.md) |
| Скрипты | в плане |

А ещё Verdandi учится сам открывать пул-реквесты с обновлениями: по группам, которые должны обновляться вместе.

## Почему его не страшно ставить

- **Две задачи.** Одна запускает сборку и может только читать. Другая пишет комментарий и не видит вашего кода.
  [Зачем это нужно](docs/ru/two-jobs.md).
- **Работает с форками.** `pull_request_target` не нужен: нет права писать — итог остаётся в сводке прогона.
- **Ставить нечего.** Python и его стандартная библиотека. Всё можно прочитать до подключения: Maven — это один файл,
  `verdandi.py`, остальные языки добавляют `comparison.py` и папку `ecosystems`.
- **Точный адрес.** Бота зовут по полному SHA коммита, и оба действия внутри него — тоже.

Он молодой, но уже работает у нас самих и проверен: на настоящих проектах его списки построчно совпадают с `mvn dependency:tree`,
а у npm имена и версии — с `npm query`, у uv — с `uv export`. Что меняется от выпуска к выпуску — в [журнале](CHANGELOG.md#что-менялось).

## Документация

| страница | что там |
|---|---|
| [Настройки](docs/ru/settings.md) | все настройки, несколько сборок в одном репозитории, новые выпуски, запуск у себя |
| [npm](docs/ru/npm.md) | на что он смотрит в `package-lock.json` и как обойтись одной задачей |
| [Python](docs/ru/python.md) | то же о `uv.lock`, `poetry.lock`, `Pipfile.lock`, `pylock.toml` и `requirements.txt` |
| [Действия GitHub](docs/ru/github-actions.md) | метки, SHA и владельцы в `uses:` и чего не узнать, не спросив GitHub |
| [Почему задач две](docs/ru/two-jobs.md) | что можно каждой задаче и чему бот не доверяет |
| [Семьи вразнобой](docs/ru/families.md) | двадцать семей, которые он знает, и что считает нормой |
| [Чего он не видит](docs/ru/limits.md) | границы и сколько стоит запуск |

## Почему он так устроен

Мысли, на которых держится бот, разобраны по шагам, с опытами, которые можно повторить у себя, в [Hammerhall Ledger](https://hammerhall.io/ledger):

- [Сколько прав нужно проверке](https://hammerhall.io/ledger/assurance/4-token-rights) — почему задач две и у каждой свои права.
- [Действия GitHub Actions только по SHA](https://hammerhall.io/ledger/assurance/5-pinned-actions) — почему бота зовут по полному SHA,
  а не по метке.
- [Лицензия, которую никто не читал](https://hammerhall.io/ledger/assurance/9-dependency-license) — что ещё приносит с собой новая
  библиотека. Бот покажет, что она приехала, а её условия читать вам.

## Как участвовать

Verdandi активно используется внутри Hammerhall: он разбирает и наши собственные пул-реквесты. Развивает его один автор, в спокойном
ритме: читаются все задачи, а ответ может прийти не сразу. Идеи и ошибки приносите в
[задачи](https://github.com/Hammerhall/hammerhall-verdandi/issues). Перед тем как писать код, тоже откройте задачу:
[как здесь всё устроено](CONTRIBUTING.md#как-участвовать).

Нашли уязвимость — напишите [закрыто](SECURITY.md#безопасность).

## Имя

Верданди — одна из трёх норн скандинавских мифов: они прядут нити судьбы. Урд — то, что было, Скульд — то, что будет, а
Верданди — то, что происходит сейчас. Бот смотрит туда же: что меняет этот пул-реквест.

Сделано в [Hammerhall](https://hammerhall.io). Лицензия — [Apache 2.0](LICENSE).
