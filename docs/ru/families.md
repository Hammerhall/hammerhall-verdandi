# Семьи вразнобой

[К README](../../README.ru.md) · [In English](../families.md)

Семья — библиотеки, которые выходят вместе, под одним номером, и перечислены в общем BOM. Половина Jackson 2.21, половина
2.18 — это сборка, которую её авторы не проверяли; в самом `pom.xml` такого не видно. Бот называет семью, линии версий и
модули. Разнобой появился или изменился этой правкой — строка на виду; был и раньше — под спойлером и в сводке прогона,
а отдельного комментария ради него не будет.

Бот знает двадцать семей: Jackson 2 и 3, Spring Framework, Boot и Security, JUnit, Netty, Tomcat, Jetty, Log4j, SLF4J,
Logback, Hibernate ORM, Micrometer, gRPC, Protobuf, Kotlin, Groovy, AWS SDK, Testcontainers. О других он молчит. Догадываться
по одинаковой группе нельзя: у `commons-lang3` и `commons-text` группа одна, а номера у каждой свои.

Что бот считает нормой:

- **Jackson 2 рядом с Jackson 3.** Это две семьи: группы `com.fasterxml.jackson` и `tools.jackson`.
- **`jackson-annotations` 2.x новее остальных.** Аннотации у них общие, и третий тянет их вперёд. Старше остальных — уже нет.
- **Разное третье число**: `spring-core` 6.2.1 и `spring-web` 6.2.5. Сверяются два первых числа. У Netty, Tomcat и Jetty — три:
  второе у них не меняется годами.
- **JUnit 5**: Jupiter 5.12 и Platform 1.12 — одна линия.
- **Соседи по группе со своим номером**: `netty-tcnative`, `micrometer-tracing`, `spring-security-oauth2-authorization-server`.
- **Разные линии в разных модулях**: classpath у каждого модуля свой.

Список сверен с BOM из Maven Central: `spring-boot-dependencies` трёх веток, 3.2, 3.5 и 4.2, и BOM самих семей. Копия
лежит в [`testy/bom.json`](../../testy/bom.json), и тест требует, чтобы ни на одном из них тревоги не было. Рядом,
в [`testy/derevya.json`](../../testy/derevya.json), — деревья, которые построил сам Maven: обычные проекты и нарочно смешанные.
