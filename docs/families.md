# Families out of step

[Back to the README](../README.md) · [По-русски](ru/families.md)

A family is a set of libraries that are released together, under one number, and listed in one BOM. Half of Jackson at 2.21 and
half at 2.18 is a build its authors never tested, and `pom.xml` itself does not show it. The bot names the family, the release
lines and the modules. If this edit created or changed the mix, the line is in plain sight; if it was there before, it is folded
in the comment and in the run summary, and the bot does not write a comment just for it.

The bot knows twenty families: Jackson 2 and 3, Spring Framework, Boot and Security, JUnit, Netty, Tomcat, Jetty, Log4j, SLF4J,
Logback, Hibernate ORM, Micrometer, gRPC, Protobuf, Kotlin, Groovy, AWS SDK, Testcontainers. It says nothing about others. The
same group is not enough to guess by: `commons-lang3` and `commons-text` share a group, and each has its own numbers.

What the bot takes for normal:

- **Jackson 2 next to Jackson 3.** These are two families: groups `com.fasterxml.jackson` and `tools.jackson`.
- **`jackson-annotations` 2.x newer than the rest.** Both share the annotations, and Jackson 3 pulls them forward. Older than the
  rest is not normal.
- **A different third number**: `spring-core` 6.2.1 and `spring-web` 6.2.5. The first two numbers are compared. For Netty, Tomcat
  and Jetty it is three: their second number stands still for years.
- **JUnit 5**: Jupiter 5.12 and Platform 1.12 are one line.
- **Neighbours in the group with numbers of their own**: `netty-tcnative`, `micrometer-tracing`,
  `spring-security-oauth2-authorization-server`.
- **Different lines in different modules**: each module has its own classpath.

The table is checked against BOMs from Maven Central: `spring-boot-dependencies` of three branches, 3.2, 3.5 and 4.2, and the
families' own BOMs. A copy is in [`testy/bom.json`](../testy/bom.json), and a test requires that none of them raises an alarm. Next to it,
[`testy/derevya.json`](../testy/derevya.json) holds trees built by Maven itself: ordinary projects and deliberately mixed ones.
