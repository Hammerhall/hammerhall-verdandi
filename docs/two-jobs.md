# Why two jobs

[Back to the README](../README.md) · [По-русски](ru/two-jobs.md)

| job | what it does | permissions |
|---|---|---|
| `lists` | runs Maven on the code of the pull request and lists the libraries before and after | read the code, nothing else |
| `comment` | checks the lists and writes the comment; never sees the code of the project | `pull-requests: write`, nothing else |

Maven executes code from the pull request: build extensions and settings from `.mvn/`. So the job where it runs cannot spoil
anything: its token is read-only. The second job may write, but it never sees the code.

The file between them is treated as hostile. The second job checks every field and builds the text itself: it refuses a library
name with a link, markup or an `@mention` in it, and stops. The number of the pull request comes from the event, not from the
file. The bot never touches other people's comments, even if they carry its mark.

`pull_request_target` is not needed. In a pull request from a fork the token has no right to write: the bot sees that from the
event, does not call GitHub, and the result stays in the run summary. Dependabot gets a read-only token by default; the
permissions set on the job change that. If GitHub refuses or does not answer, the check is still green: a warning in the log, the
result in the summary. The second job does turn red if the file with the lists is not what the first job writes.

More on permissions, with experiments you can repeat: [How much access a check needs](https://hammerhall.io/en/ledger/assurance/4-token-rights)
in the Hammerhall Ledger.

## When one job is enough

For npm, Python and GitHub Actions the bot only reads files: there is nothing to run, so there is nothing to keep apart. `mode: single`
does everything in one job, and Maven never starts in it, whatever the settings say. The lists are checked in the same way there. How to
add it: [npm](npm.md#add-it), [Python](python.md#add-it), [GitHub Actions](github-actions.md#add-it).

## Why Python

It is already on GitHub's machines, and the standard library has everything needed. Nothing to install or build, and you can read
all of it before adding it: for Maven it is one file, `verdandi.py`. Java would have to bring a JSON parser along, and Node would mean keeping up with the
runtime version in `action.yml`.
