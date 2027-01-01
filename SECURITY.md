# Security

[По-русски](#безопасность)

**Found a vulnerability? Do not write about it in a public issue or pull request.** Open the “Security” tab of this repository
and press “Report a vulnerability”: only the people who maintain the bot will see it.

No such button? Open an ordinary issue with one line, “I need a private channel”, and no details.

## What to write
- what can be done and what harm it does;
- how to repeat it: a short `pom.xml` or `package-lock.json`, or a file with the lists;
- which SHA of the bot was in your workflow file.

We look at such reports first. A fix is an ordinary commit to the main branch and gets a line in the [changelog](CHANGELOG.md); you put
the new SHA in yourself.

## What we count as a vulnerability
- a pull request made the bot write a link, markup or an `@mention` into the comment;
- the bot wrote to the wrong pull request or touched someone else's comment;
- the job where Maven runs got the right to write;
- `mode: single` ran something from the pull request.

Maven executes code from the pull request. That is not a bug of the bot but the reason there are two jobs. More on the page
[Why two jobs](docs/two-jobs.md).

# Безопасность

**Нашли уязвимость — не пишите о ней в открытой задаче и в пул-реквесте.** Откройте вкладку «Security» этого
репозитория и нажмите «Report a vulnerability»: сообщение увидят только те, кто ведёт бота.

Кнопки нет — откройте обычную задачу с одной строкой «нужен закрытый канал», без подробностей.

## Что написать
- что можно сделать и чем это грозит;
- как повторить: короткий `pom.xml` или `package-lock.json` либо файл списков;
- какой SHA бота стоял в вашем файле подключения.

Такие сообщения смотрим первыми. Исправление выходит обычным коммитом в основную ветку и попадает в [журнал](CHANGELOG.md#что-менялось);
новый SHA вы ставите сами.

## Что считаем уязвимостью
- пул-реквест заставил бота написать в комментарий ссылку, разметку или `@упоминание`;
- бот написал не в тот пул-реквест или тронул чужой комментарий;
- задача, где работает Maven, получила право писать;
- `mode: single` запустил что-то из пул-реквеста.

Maven исполняет код из пул-реквеста — это не ошибка бота, а причина, по которой задач две. Подробнее — на странице
[Почему задач две](docs/ru/two-jobs.md).
