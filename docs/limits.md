# What the bot does not see

[Back to the README](../README.md) · [По-русски](ru/limits.md)

- **Maven plugins, annotation processors, Node versions.** It looks at dependencies only.
- **Vulnerabilities and licences.** There are GitHub dependency review, Trivy and OSV for that.
- **A `pom.xml` outside the root build whose parent alone changed.** The edit did not touch the file itself, so the bot does not
  know about it. Name it in `pom`, and it will always be checked.
- **A mix in a family it does not know.** The list is on [its own page](families.md).
- **One library replaced by another.** A renamed starter is a “removed” and an “added”.
- **Enforcer bans.** The tree is built without them; the bot will show a banned library, and Enforcer will turn the build red.
- **Languages it has not learnt yet.** The [README](../README.md#what-it-can-read) says which ones it reads today.

A few more notes, all about Maven; [npm](npm.md#what-it-does-not-see), [Python](python.md#what-it-does-not-see) and [GitHub
Actions](github-actions.md#what-it-does-not-see) have their own:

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
For the other languages nothing is downloaded, a file of forty thousand lines takes a second or two, and [one job](npm.md#add-it) is
enough.
