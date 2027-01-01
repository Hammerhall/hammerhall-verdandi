# Taking part

[По-русски](#как-участвовать)

Thank you for looking in. Verdandi is in active use at Hammerhall, and one author develops it at a calm pace. Every issue gets read,
though an answer may take a while, and silence does not mean “no”. Issues are the best place to talk: others can see the answer
there too.

## An idea or a bug

Open an [issue](https://github.com/Hammerhall/hammerhall-verdandi/issues/new/choose). A bug needs a small example we can repeat and
the SHA of the bot from your workflow file. A vulnerability goes [in private](SECURITY.md), never into an issue.

## Code

1. **An issue first.** Let us agree on the idea there before you write the code: that way no work of yours is lost if it does not fit.
2. **One pull request, one thing.** Short ones get read sooner.
3. **You answer for every line.** Use an AI assistant if you like, but read, understand and run the result yourself. Large
   changes that nobody has read or run are not something we can take.
4. **Tests are green:** `python3 -m unittest discover -s tests`, and `ruff check .` is clean. They need neither the network nor a build tool.
5. **Everything the bot says is in two languages**, in the `WORDS` tables of `verdandi.py`, `comparison.py` and the
   files in `ecosystems`. If you do not speak Russian, leave the Russian line to us and say so.
6. **Everything else is in English**: names, comments, tests, pull requests and commit messages. Issues may be in Russian.

Only the Python standard library: the bot must stay something you can read before adding it.

By sending code you agree that it is published under [Apache 2.0](LICENSE).

## Manners

Be kind and speak about the code, not the person. We remove rude comments and close such threads.

# Как участвовать

Спасибо, что заглянули. Verdandi активно используется внутри Hammerhall, а развивает его один автор, в спокойном ритме. Читаются все
задачи; ответ может прийти не сразу, и молчание — не «нет». Лучшее место для разговора — задачи: там ответ увидят и другие.

## Идея или ошибка

Откройте [задачу](https://github.com/Hammerhall/hammerhall-verdandi/issues/new/choose). К ошибке нужны маленький пример, который можно
повторить, и SHA бота из вашего файла подключения. Об уязвимости — [закрыто](SECURITY.md#безопасность), не в задачу.

## Код

1. **Сначала задача.** Давайте договоримся там, прежде чем вы сядете за код: так не пропадёт ваша работа, если идея не подойдёт.
2. **Один пул-реквест — одно дело.** Короткие читаем раньше.
3. **Вы отвечаете за каждую строку.** Помощью нейросети пользоваться можно, но прочитайте, поймите и запустите всё сами. Большие
   правки, которые никто не прочёл и не запустил, не берём.
4. **Тесты зелёные:** `python3 -m unittest discover -s tests`, и `ruff check .` чист. Ни сеть, ни сборщик им не нужны.
5. **Всё, что бот говорит, — на двух языках**, в таблицах `WORDS` файлов `verdandi.py`, `comparison.py` и файлов в `ecosystems`.
6. **Остальное — по-английски**: имена, комментарии, тесты, пул-реквесты и сообщения коммитов. В задачах можно писать по-русски.

Только стандартная библиотека Python: бота должно быть можно прочитать до подключения.

Присылая код, вы соглашаетесь, что он выйдет под [Apache 2.0](LICENSE).

## Вежливость

Будьте добры и говорите о коде, а не о человеке. Грубое убираем, такие обсуждения закрываем.
