# Taking part

[По-русски](#как-участвовать)

Thank you for looking in. This is a small project, and a few honest words save time on both sides.

**We answer, but very slowly.** It can take weeks or months, and we promise no date. Silence does not mean “no”. Please do not
write to us personally: issues are the only place where we look.

## An idea or a bug

Open an [issue](https://github.com/Hammerhall/hammerhall-verdandi/issues/new/choose). A bug needs a small example we can repeat and
the SHA of the bot from your workflow file. A vulnerability goes [in private](SECURITY.md), never into an issue.

## Code

1. **An issue first.** Wait until we agree on it there. A pull request nobody agreed on may be closed without a review.
2. **One pull request, one thing.** Short ones get read sooner.
3. **You answer for every line.** Use an AI assistant if you like, but read, understand and run the result yourself. We close
   floods of generated code without a discussion.
4. **Tests are green:** `python3 -m unittest discover -s testy`, and `ruff check .` is clean. They need neither the network nor a build tool.
5. **Everything the bot says is in two languages**, in the `WORDS` tables of `verdandi.py` and `sverka.py`. If you do not speak Russian, leave
   the Russian line to us and say so.

Only the Python standard library: the bot must stay something you can read before adding it. The comments in the code are in
Russian; yours may be in English.

By sending code you agree that it is published under [Apache 2.0](LICENSE).

## Manners

Be kind and speak about the code, not the person. We remove rude comments and close such threads.

# Как участвовать

Спасибо, что заглянули. Проект маленький, и несколько честных слов сберегут время и вам, и нам.

**Мы отвечаем, но очень нескоро.** Могут пройти недели и месяцы, срока не обещаем. Молчание — не «нет». Пожалуйста, не пишите нам
лично: мы смотрим только задачи.

## Идея или ошибка

Откройте [задачу](https://github.com/Hammerhall/hammerhall-verdandi/issues/new/choose). К ошибке нужны маленький пример, который можно
повторить, и SHA бота из вашего файла подключения. Об уязвимости — [закрыто](SECURITY.md#безопасность), не в задачу.

## Код

1. **Сначала задача.** Дождитесь, пока мы там договоримся. Пул-реквест, о котором не договорились, можем закрыть без разбора.
2. **Один пул-реквест — одно дело.** Короткие читаем раньше.
3. **Вы отвечаете за каждую строку.** Помощью нейросети пользоваться можно, но прочитайте, поймите и запустите всё сами. Поток
   сгенерированного кода закрываем без обсуждения.
4. **Тесты зелёные:** `python3 -m unittest discover -s testy`, и `ruff check .` чист. Ни сеть, ни сборщик им не нужны.
5. **Всё, что бот говорит, — на двух языках**, в таблицах `WORDS` файлов `verdandi.py` и `sverka.py`.

Только стандартная библиотека Python: бота должно быть можно прочитать до подключения.

Присылая код, вы соглашаетесь, что он выйдет под [Apache 2.0](LICENSE).

## Вежливость

Будьте добры и говорите о коде, а не о человеке. Грубое убираем, такие обсуждения закрываем.
