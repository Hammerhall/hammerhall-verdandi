# Settings

[Back to the README](../README.md) · [По-русски](ru/settings.md)

| setting | default | what it is for |
|---|---|---|
| `mode` | — | `collect` in the first job, `comment` in the second; `single` — everything in one job, if nothing has to be run: [npm](npm.md), [Python](python.md), [GitHub Actions](github-actions.md). With any other word the check is red |
| `ecosystems` | `auto` | `auto` — look at the files of the pull request; or a list, one per line: `maven`, `npm`, `pip`, `uv`, `github-actions`. The names are the ones of Dependabot |
| `language` | `en` | `en` or `ru`: the comment and the messages in the log. Set the same in both jobs |
| `comment-when` | `changes` | `always` — write even when no library changed |
| `pom` | `pom.xml` | Maven: the root `pom.xml`; if there are several separate builds, a list with one path per line |
| `maven` | `mvn` | Maven: how to run it; if the project has a wrapper, `./mvnw`, and then the runner needs no Maven |
| `base` | `HEAD^1` | what to compare with; for a pull request it is the main branch at the moment of the merge |
| `timeout` | `600` | Maven: how many seconds to wait for one tree |
| `github-token` | the token of the run | what to write the comment with; no reason to change it |

To remove the bot, delete its workflow file.

## Taking a new release

The bot is called by the full SHA of a commit, the same in both `uses:` lines. New releases are on the [releases
page](https://github.com/Hammerhall/hammerhall-verdandi/releases), and this command prints their SHAs:

```bash
git ls-remote https://github.com/Hammerhall/hammerhall-verdandi 'refs/tags/v*'
```

If a version has two lines, you need the one that ends in `^{}`. Keep the version next to the SHA, `# v1.2.3`:
Dependabot and Renovate understand that and will offer the next release themselves. Do not put the tag instead of the SHA: a tag
can be moved to another commit, and then you would run code nobody has looked at.

## Which languages it looks at

With `ecosystems: auto` the bot reads what the pull request changed: Maven, npm, Python, GitHub Actions, or all of them. There is
still one comment, and each file has its own part in it; the workflow files share one. Maven does not start if its files did not
change. With `ecosystems: maven` the bot looks
at Maven only and does not even open the code of the other languages.

GitHub wakes the bot by the `paths` line of your workflow file: add the files of a language there too, or drop `paths`
altogether, and then the bot runs on every pull request, Maven included.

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

## If labels start something in your project

`pull-requests: write` covers labels as well as comments. If a label starts something in your project, begin without this
permission: the pull request will not turn red, and the result will stay in the run summary.

## Running it yourself

```bash
python3 verdandi.py collect --repo ../my-project --base main --out /tmp/lists
python3 verdandi.py comment --data /tmp/lists/lists.json
```

It compares commits, not the working folder: the bot does not see uncommitted edits.

Tests: `python3 -m unittest discover -s tests`. They need neither Maven nor the network. They run on every pull request and on
`main`, together with the linter: [`checks.yml`](../.github/workflows/checks.yml).

The code, its comments and the tests are in English. Everything the bot says is in the `WORDS` tables, in both languages.

On your own machine you need Python (checked on 3.11–3.13) and Git; for Maven projects, Java and Maven too.
