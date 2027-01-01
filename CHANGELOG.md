# Changelog

[По-русски](#что-менялось)

Dates and SHAs are on the [releases page](https://github.com/Hammerhall/hammerhall-verdandi/releases). Put the full SHA of a
release into your workflow, not the tag: a tag can be moved, a SHA cannot.

## v0.3.0

Two more languages: **Python** and **GitHub Actions**.

- Python: `uv.lock`, `poetry.lock`, `Pipfile.lock`, `pylock.toml` and `requirements.txt`. The bot runs neither pip nor uv. First comes
  what matters more than a version: another index, a wheel on a foreign server while the file still says PyPI, other contents under the
  same version, a package without a ready-made wheel, which runs its code when installed. Where versions are not pinned it says “not
  checked”. [One page about it](docs/python.md).
- GitHub Actions: `uses:` in workflows and in `action.yml`. Another owner, a tag instead of a SHA, a new commit under the old version
  number, different versions in different files. The bot does not verify the version comment next to a SHA, and says so. [One page about
  it](docs/github-actions.md).
- Fixed for npm. If a package moved from a registry to Git and its old checksum stayed in the file, the bot, since v0.2.0, said “different
  source, same contents (checksums match)”. npm does not check the checksum of a package from Git, so nothing vouched for the contents. Now
  it is an alarm: “same version, different source, no checksum to compare”. If the bot reads npm files for you, we recommend taking this
  release.
- Still one comment, and [one job](docs/python.md#add-it) is enough for all languages except Maven.
- New names in `ecosystems`: `pip`, `uv` and `github-actions`, as in Dependabot. With `auto` the new parts appear by themselves when a pull
  request touches such files.
- A file made to keep the reader busy forever is dropped after a while: “not checked, reading it takes too long”.
- Two spellings of one version, such as `1` and `1.0`, always stand in the same order in the comment; before, it could change from run to run.

When you take this release, put the same new SHA in both `uses:` lines: the file handed from job to job has changed. To wake the bot for
the new languages, add their files to `paths`.

## v0.2.1

The bot works exactly as before; what changed is how the code reads. Inside, many names were Russian words in Latin letters, and the
comments were in Russian. Now all of it is in English: files, names, comments and tests.

- The README now says why the bot is built this way, with links to the [Hammerhall Ledger](https://hammerhall.io/en/ledger), and how the
  project lives: in active use at Hammerhall, developed by one author at a calm pace.
- The README is also in Simplified Chinese, Brazilian Portuguese, Japanese and Spanish. The other pages stay in English and Russian.
- If you link to files of this repository: `sverka.py` is now `comparison.py`, `yazyki` is `ecosystems`, `testy` is `tests`, `primer` is
  `example`.
- The settings, the comment and the file handed from job to job are the same. There is no hurry to take this release; when you do,
  put the same new SHA in both `uses:` lines, as always.

## v0.2.0

The second language: **npm**, that is TypeScript and JavaScript projects.

- The bot reads `package-lock.json` before and after: which packages changed version, which came and went, and who brought them. It
  does not run npm and installs nothing.
- What matters more than a version comes first: the same version with other contents or from another source, a different package
  under a familiar name, a package that now runs code when installed. Everything is on [its own page](docs/npm.md).
- One comment for Maven and npm together. If there is only npm, one job is enough: `mode: single`.
- A new setting, `ecosystems`: `auto` or a list. The settings you already have work as before. If a pull request touches both `pom.xml`
  and `package-lock.json`, the comment gets an npm part by itself; `ecosystems: maven` keeps the bot to Maven alone.
- A typo in `mode` makes the check red and says why. Before, nothing ran and the check stayed green.
- Libraries of one group that went down by the same step are one line now, not one line each.
- Stricter about foreign text. GitHub turns some plain words into links by itself: `www.example.com`, `GH-26`, the SHA of a commit. If
  a library version looks like that, the bot now puts it in code quotes, and before writing it checks the whole comment for links
  and mentions once more.

When you take this release, put the same new SHA in both `uses:` lines: the file handed from job to job has changed. To wake the bot
for npm, add `'**/package-lock.json'` to `paths` in your workflow file.

## v0.1.2

The code of the bot is the same as in v0.1.0.

- A new README, short and with pictures. The details moved to [docs](docs/settings.md).
- How to take part: [CONTRIBUTING.md](CONTRIBUTING.md) and forms for issues.

## v0.1.1

The code of the bot is the same as in v0.1.0. In GitHub Marketplace the action is called “Hammerhall Verdandi”, because plain
Verdandi is taken; it now has an icon and a colour. You call the bot as before: `Hammerhall/hammerhall-verdandi` and a full SHA.

## v0.1.0

The first release. In one comment the bot tells a pull request which Maven libraries actually changed version.

- Which libraries went up, which went **down**, what came in and what went away, and which direct dependency brought it.
- Different versions of one library in different modules.
- **Families out of step**: half of Jackson at 2.21, half at 2.18, even if it was so before the edit. Twenty families, checked
  against BOMs from Maven Central.
- **Several builds in one repository**: `pom` takes a list. A `pom.xml` outside them is checked by itself if the edit touched it.
- **English and Russian**: `language: en | ru`, English by default.
- Two jobs: the one that runs Maven may only read, the one that writes never sees the code of the project.
- A pull request from a fork, a read-only token and a GitHub failure leave the check green, with the result in the run summary.

If you called the bot by the SHA of a commit before v0.1.0:

- the comment is now in English; for Russian set `language: ru` in both jobs;
- put the same new SHA in both `uses:` lines: the file handed from job to job has changed.

# Что менялось

Даты и SHA — на [странице выпусков](https://github.com/Hammerhall/hammerhall-verdandi/releases). В свой файл подключения ставьте
полный SHA выпуска, а не метку: метку можно передвинуть, SHA — нет.

## v0.3.0 — по-русски

Ещё два языка: **Python** и **действия GitHub**.

- Python: `uv.lock`, `poetry.lock`, `Pipfile.lock`, `pylock.toml` и `requirements.txt`. Ни pip, ни uv бот не запускает. Первым — то, что
  важнее версии: другой индекс, колесо с чужого сервера, хотя в файле по-прежнему PyPI, другое содержимое под той же версией, пакет без
  готового колеса, который при установке исполнит свой код. Где версии не закреплены, он пишет «не проверено». [Страница о
  нём](docs/ru/python.md).
- Действия GitHub: `uses:` в файлах проверок и в `action.yml`. Другой владелец, метка вместо SHA, новый коммит под старым номером, разные
  версии в разных файлах. Комментарий с версией рядом с SHA бот не проверяет и говорит об этом сам. [Страница о
  них](docs/ru/github-actions.md).
- Исправлено для npm. Если пакет вместо реестра стали брать из Git, а прежняя контрольная сумма осталась в файле, бот начиная с v0.2.0
  писал «источник другой, содержимое то же (суммы совпали)». У пакетов из Git npm сумму не сверяет, так что за содержимое никто не
  ручался. Теперь это тревога: «версия та же, источник другой, сверить суммы нельзя». Если бот читает у вас файлы npm, советуем взять
  этот выпуск.
- Комментарий по-прежнему один, и всем языкам, кроме Maven, хватает [одной задачи](docs/ru/python.md#как-подключить).
- Новые имена в `ecosystems`: `pip`, `uv` и `github-actions`, как у Dependabot. При `auto` новые части появятся сами, когда пул-реквест тронет
  такие файлы.
- Разбор файла, который сделан так, чтобы его читали вечно, обрывается: «не проверено, разбор занял слишком много времени».
- Две записи одной версии, например `1` и `1.0`, теперь всегда стоят в комментарии в одном порядке; раньше он мог меняться от запуска к
  запуску.

Когда возьмёте этот выпуск, поставьте один и тот же новый SHA в обеих строках `uses:`: файл, который задачи передают друг другу,
изменился. Чтобы бот просыпался на новые языки, допишите их файлы в `paths`.

## v0.2.1 — по-русски

Бот работает точно так же; изменилось то, как читается код. Внутри многие имена были русскими словами латиницей, а комментарии —
на русском. Теперь всё это по-английски: файлы, имена, комментарии и тесты.

- В README теперь сказано, почему бот так устроен, со ссылками на [Hammerhall Ledger](https://hammerhall.io/ledger), и как живёт
  проект: активно используется внутри Hammerhall, развивает его один автор, в спокойном ритме.
- README теперь есть ещё на четырёх языках: упрощённом китайском, бразильском португальском, японском и испанском. Остальные страницы —
  по-английски и по-русски.
- Если вы ссылаетесь на файлы репозитория: `sverka.py` теперь `comparison.py`, `yazyki` — `ecosystems`, `testy` — `tests`, `primer` —
  `example`.
- Настройки, комментарий и файл, который задачи передают друг другу, прежние. Спешить с этим выпуском незачем; когда возьмёте,
  поставьте, как всегда, один и тот же новый SHA в обеих строках `uses:`.

## v0.2.0 — по-русски

Второй язык: **npm**, то есть проекты на TypeScript и JavaScript.

- Бот читает `package-lock.json` до и после: какие пакеты сменили версию, какие пришли и ушли и кто их привёл. npm он не запускает и
  ничего не ставит.
- Первым — то, что важнее версии: та же версия с другим содержимым или из другого источника, другой пакет под знакомым именем, пакет,
  который теперь запускает код при установке. Всё это — на [своей странице](docs/ru/npm.md).
- Maven и npm — в одном комментарии. Если есть только npm, хватит одной задачи: `mode: single`.
- Новая настройка `ecosystems`: `auto` или список. Прежние настройки работают как раньше. Если пул-реквест тронул и `pom.xml`, и
  `package-lock.json`, часть про npm в комментарии появится сама; с `ecosystems: maven` бот смотрит только на Maven.
- Опечатка в `mode` — красная проверка с объяснением. Раньше ничего не запускалось, а проверка оставалась зелёной.
- Библиотеки одной группы, которые понизились на один и тот же шаг, теперь одной строкой, а не каждая своей.
- Строже к чужому тексту. Некоторые слова GitHub сам превращает в ссылки: `www.example.com`, `GH-26`, SHA коммита. Если на такое похожа
  версия библиотеки, бот теперь ставит её в кавычки для кода, а перед отправкой ещё раз ищет в комментарии ссылки и упоминания.

Когда возьмёте этот выпуск, поставьте один и тот же новый SHA в обеих строках `uses:`: файл, который задачи передают друг другу,
изменился. Чтобы бот просыпался на npm, допишите в `paths` своего файла подключения `'**/package-lock.json'`.

## v0.1.2 — по-русски

Код бота тот же, что в v0.1.0.

- Новый README, короткий и с картинками. Подробности переехали в [docs](docs/ru/settings.md).
- Как участвовать: [CONTRIBUTING.md](CONTRIBUTING.md#как-участвовать) и формы для задач.

## v0.1.1 — по-русски

Код бота тот же, что в v0.1.0. В GitHub Marketplace действие зовётся «Hammerhall Verdandi»: просто Verdandi занято. У него появились
значок и цвет. Звать бота по-прежнему: `Hammerhall/hammerhall-verdandi` и полный SHA.

## v0.1.0 — по-русски

Первый выпуск. Бот пишет в пул-реквест одним комментарием, какие библиотеки Maven на самом деле сменили версию.

- Что поднялось, что **понизилось**, что добавилось и ушло и какая прямая зависимость это принесла.
- Разные версии одной библиотеки в разных модулях.
- **Семьи вразнобой**: половина Jackson 2.21, половина 2.18, даже если так было и до правки. Семей двадцать, они сверены с BOM из
  Maven Central.
- **Несколько сборок в одном репозитории**: `pom` принимает список. `pom.xml` вне их бот проверит сам, если правка его тронула.
- **Английский и русский**: `language: en | ru`, по умолчанию английский.
- Две задачи: та, что запускает Maven, только читает; та, что пишет, не видит кода проекта.
- Пул-реквест из форка, токен только на чтение и сбой GitHub оставляют проверку зелёной, а итог — в сводке прогона.

Если вы звали бота по SHA коммита до v0.1.0:

- комментарий теперь на английском; нужен русский — поставьте `language: ru` в обеих задачах;
- в обеих строках `uses:` поставьте один и тот же новый SHA: файл, который задачи передают друг другу, изменился.
