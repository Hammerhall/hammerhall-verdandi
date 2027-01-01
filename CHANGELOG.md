# Changelog

[По-русски](#что-менялось)

Dates and SHAs are on the [releases page](https://github.com/Hammerhall/hammerhall-verdandi/releases). Put the full SHA of a
release into your workflow, not the tag: a tag can be moved, a SHA cannot.

## v0.1.2

The code of the bot is the same as in v0.1.0.

- A new README, short and with pictures. The details moved to [docs](docs/settings.md).
- How to take part: [CONTRIBUTING.md](CONTRIBUTING.md) and forms for issues. We answer, but very slowly.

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

## v0.1.2 — по-русски

Код бота тот же, что в v0.1.0.

- Новый README, короткий и с картинками. Подробности переехали в [docs](docs/ru/settings.md).
- Как участвовать: [CONTRIBUTING.md](CONTRIBUTING.md#как-участвовать) и формы для задач. Отвечаем, но очень нескоро.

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
