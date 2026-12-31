# Verdandi

[По-русски](README.ru.md)

Verdandi is one of the three Norns of Norse myth, next to Urd and Skuld. Her name comes from the Old Norse *verða*, “to
become”, and is often read as “that which is happening now”. The bot looks the same way: not at what a project was or will
be, but at what this pull request changes in it.

One line in `pom.xml` changes dozens of libraries. Verdandi tells the pull request, **in one comment**, which libraries
Maven really moved to another version, what came in, what went away and where a version went down. It never turns the pull
request red and never edits anything.

> **Young, but checked.** On real projects the lists match `mvn dependency:tree` line by line. What changed from release to
> release is in [CHANGELOG.md](CHANGELOG.md). We answer once a week.

## What it looks like

The project and its libraries are made up, the text is what the bot really writes:

> ### What actually changed
> **New version: 7 of 8 · added 2 · removed 0 · downgraded 1**
>
> Edit: 2 `pom.xml` files, +31 −2. Of the new versions: in the product — 6, tests only — 1.
>
> **Worth a look**
> - ⬇️ Version went **down**: `ru.primer.utka:proverki` 7.5.0 → 7.3.0 — via `ru.primer.tablicy:excel`
> - 🔀 Modules use **different versions**: `ru.primer.baza:fajly` — 1.4.0 in `kassa`; 1.6.0 in `sklad`
> - ⚠️ First version number changed (in the product): `ru.primer.setka:klient` 5.2.1 → 6.0.0
> - ➕ Added: `ru.primer.tablicy:excel` 5.4, and 1 with it: `cherty` 1.8
>
> **The rest of the product:** `ru.primer.platforma` (4 libraries) 4.1.0 → 4.2.0

The full list is folded below it. A new push updates the same comment. If no library changed, the bot stays silent and the
result stays in the run summary.

## How to add it

Put [`primer/verdandi.yml`](primer/verdandi.yml) into `.github/workflows/`. In GitHub Marketplace the bot is listed as
**Hammerhall Verdandi**. The file has two jobs:

| job | what it does | permissions |
|---|---|---|
| `lists` | runs Maven on the code of the pull request and lists the libraries before and after | read the code, nothing else |
| `comment` | checks the lists and writes the comment; never sees the code of the project | `pull-requests: write`, nothing else |

No secrets are needed. The bot is called by the full SHA of a commit, the same in both `uses:` lines. The example already
carries the SHA of the release:

```yaml
uses: Hammerhall/hammerhall-verdandi@4fa01927b984c580490cb03d11f8f2a6c1d867c8 # v0.1.1
```

Newer ones are on the [releases page](https://github.com/Hammerhall/hammerhall-verdandi/releases), and this command prints their
SHAs:

```bash
git ls-remote https://github.com/Hammerhall/hammerhall-verdandi 'refs/tags/v*'
```

If a version has two lines, you need the one that ends in `^{}`. Keep the version next to the SHA, as
above: Dependabot and Renovate understand that and will offer the next release themselves. Do not put the tag instead of the SHA:
a tag can be moved to another commit, and then you would run code nobody has looked at.

`pull-requests: write` covers labels as well as comments. If a label starts something in your project, begin without this
permission: the pull request will not turn red, and the result will stay in the run summary.

| setting | default | what it is for |
|---|---|---|
| `mode` | — | `collect` in the first job, `comment` in the second |
| `language` | `en` | `en` or `ru`: the comment and the messages in the log. Set the same in both jobs |
| `comment-when` | `changes` | `always` — write even when no library changed |
| `pom` | `pom.xml` | the root `pom.xml`; if there are several separate builds, a list with one path per line |
| `maven` | `mvn` | how to run it; if the project has a wrapper, `./mvnw`, and then the runner needs no Maven |
| `base` | `HEAD^1` | what to compare with; for a pull request it is the main branch at the moment of the merge |
| `timeout` | `600` | how many seconds to wait for one tree |
| `github-token` | the token of the run | what to write the comment with; no reason to change it |

To remove the bot, delete that one file.

## Why two jobs

Maven executes code from the pull request: build extensions and settings from `.mvn/`. So the job where it runs cannot spoil
anything: its token is read-only. The second job may write, but it never sees the code.

The file between them is treated as hostile. The second job checks every field and builds the text itself: it refuses a library
name with a link, markup or an `@mention` in it, and stops. The number of the pull request comes from the event, not from the
file. The bot never touches other people's comments, even if they carry its mark.

`pull_request_target` is not needed. In a pull request from a fork the token has no right to write: the bot sees that from the
event, does not call GitHub, and the result stays in the run summary. Dependabot gets a read-only token by default; the
permissions set on the job change that. If GitHub refuses or does not answer, the check is still green: a warning in the log, the
result in the summary. The second job does turn red if the file with the lists is not what the first job writes.

## Several builds in one repository

Name their root files in the first job:

```yaml
        with:
          mode: collect
          pom: |
            pom.xml
            tools/pom.xml
```

There is still one comment: each project has its own part in it, and those with the same libraries share one line.

If the pull request touches a `pom.xml` outside the builds you named, the bot checks it by itself, as a separate project. No more
than five of them per run, and no more than five minutes for all; the rest, and those that do not build on their own (templates,
test samples), are listed as “not checked”. Every project costs two more trees. If there are many, raise `timeout-minutes` of
the first job.

## Families out of step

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
families' own BOMs. A copy is in [`testy/bom.json`](testy/bom.json), and a test requires that none of them raises an alarm. Next to it,
[`testy/derevya.json`](testy/derevya.json) holds trees built by Maven itself: ordinary projects and deliberately mixed ones.

## What the bot does not see

- **Maven plugins, annotation processors, Node versions.** It looks at dependencies only.
- **Vulnerabilities and licences.** There are GitHub dependency review, Trivy and OSV for that.
- **A `pom.xml` outside the root build whose parent alone changed.** The edit did not touch the file itself, so the bot does not
  know about it. Name it in `pom`, and it will always be checked.
- **A mix in a family it does not know.** The list is in “Families out of step”.
- **One library replaced by another.** A renamed starter is a “removed” and an “added”.
- **Enforcer bans.** The tree is built without them; the bot will show a banned library, and Enforcer will turn the build red.
- **Npm, Gradle.** Maven only, for now.

A few more notes:

- “Via” is the one path Maven picked. There may be more.
- “In the product” means scopes `compile` and `runtime`, except `optional`. The bot did not look inside the finished jar.
- Date versions such as `20261213` do not count as a jump of the first number.
- Versions are ordered as in Maven, except for one rare case: `1.0-1` and `1.0.1` are equal to the bot.
- If the `pom.xml` edit is dropped from the pull request altogether, GitHub does not start the bot and the old comment stays. It
  says which commits were compared.
- A private Maven repository needs its own settings in the first job. This has not been tested.

## What it costs

On a small example of our own — a root and two modules, 82 libraries — both trees take less than a minute if the libraries are
already downloaded. With an empty cache it takes longer: Maven downloads the `pom.xml` of every library. Sources are not compiled
and tests are not run.

In a private repository GitHub counts minutes: every job is at least one, so a run of the bot is at least two.

## Running it yourself

```bash
python3 verdandi.py collect --repo ../my-project --base main --out /tmp/lists
python3 verdandi.py comment --data /tmp/lists/lists.json
```

It compares commits, not the working folder: the bot does not see uncommitted edits.

Tests: `python3 -m unittest discover -s testy`. They need neither Maven nor the network. They run on every pull request, together
with the linter: [`proverki.yml`](.github/workflows/proverki.yml).

The code comments and tests are in Russian. Everything the bot says is in one table, `WORDS`, in both languages.

## Why Python

It is already on GitHub's machines, and the standard library has everything needed. Nothing to install or build: one file, which
you can read in full before adding it. Java would have to bring a JSON parser along, and Node would mean keeping up with the
runtime version in `action.yml`. On your own machine you need Python (checked on 3.11–3.13), Git, Java and Maven.

## Security and licence

Report a vulnerability in private only: [SECURITY.md](SECURITY.md).

The licence is Apache 2.0, the text is in [LICENSE](LICENSE).
