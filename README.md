<img src="docs/pictures/banner.svg" alt="Verdandi: see what a pull request really changes in your dependencies" width="100%">

<p align="center">
<a href="README.md">English</a> &nbsp;·&nbsp;
<a href="README.ru.md">Русский</a> &nbsp;·&nbsp;
<a href="README.zh-CN.md">简体中文</a> &nbsp;·&nbsp;
<a href="README.pt-BR.md">Português (Brasil)</a> &nbsp;·&nbsp;
<a href="README.ja.md">日本語</a> &nbsp;·&nbsp;
<a href="README.es.md">Español</a>
</p>

<p align="center">
<a href="https://github.com/marketplace/actions/hammerhall-verdandi"><img src="https://img.shields.io/badge/marketplace-Hammerhall%20Verdandi-3D1C52?logo=githubactions&amp;logoColor=white" alt="GitHub Marketplace: Hammerhall Verdandi"></a>
<a href="https://github.com/Hammerhall/hammerhall-verdandi/releases"><img src="https://img.shields.io/github/v/release/Hammerhall/hammerhall-verdandi?color=3D1C52&amp;label=release" alt="Latest release"></a>
<a href="https://github.com/Hammerhall/hammerhall-verdandi/actions/workflows/checks.yml"><img src="https://github.com/Hammerhall/hammerhall-verdandi/actions/workflows/checks.yml/badge.svg?branch=main" alt="Checks on main"></a>
<a href="LICENSE"><img src="https://img.shields.io/badge/license-Apache%202.0-3D1C52" alt="Licence: Apache 2.0"></a>
</p>

<p align="center">
<a href="#quick-start">Quick start</a> &nbsp;|&nbsp;
<a href="#what-it-points-out">What it points out</a> &nbsp;|&nbsp;
<a href="#what-it-can-read">What it can read</a> &nbsp;|&nbsp;
<a href="#documentation">Documentation</a>
</p>

You change one line, and dozens of libraries change with it. The diff shows only that line. Verdandi compares the whole
dependency tree before and after, and tells the pull request, **in one comment**, what really changed:

<picture>
<source media="(prefers-color-scheme: dark)" srcset="docs/pictures/comment-en-dark.png">
<img src="docs/pictures/comment-en-light.png" alt="The bot's comment: 7 of 8 libraries have a new version, 2 added, 1 downgraded. The same text is folded below." width="100%">
</picture>

<details>
<summary>The same comment as text. The project and its libraries are made up, the words are what the bot really writes</summary>

> ### What actually changed
> **New version: 7 of 8 · added 2 · removed 0 · downgraded 1**
>
> Edit: 2 `pom.xml` files, +31 −2. Of the new versions: in the product — 6, tests only — 1.
>
> **Worth a look**
> - ⬇️ Version went **down**: `com.example.fonts:metrics` 7.5.0 → 7.3.0 — via `com.example.sheets:excel`
> - 🔀 Modules use **different versions**: `com.example.storage:files` — 1.4.0 in `checkout`; 1.6.0 in `warehouse`
> - ⚠️ First version number changed (in the product): `com.example.mail:client` 5.2.1 → 6.0.0
> - ➕ Added: `com.example.sheets:excel` 5.4, and 1 with it: `charts` 1.8
>
> **The rest of the product:** `com.example.platform` (4 libraries) 4.1.0 → 4.2.0

</details>

It never turns the pull request red and never edits anything. A new push updates the same comment. If no library changed,
the bot stays silent.

## What it points out

| sign | what it tells you |
|---|---|
| ⬇️ **Downgrades** | a version went down, and which library pulled it down |
| 🔀 **Different versions** | one library, two versions in different modules |
| 🧩 **Families out of step** | half of Jackson at 2.21 and half at 2.18, a mix its authors never tested |
| ⚠️ **Big jumps** | the first version number changed: 5.2.1 → 6.0.0 |
| 🚨 **Same version, other contents** | the version stayed, the checksum, the commit or the source did not (npm, Python, GitHub Actions) |
| ⚙️ **Code at install** | a package now runs its own code when it is installed (npm, Python) |
| ➕ **New and gone** | what came in, what it brought along, what went away |
| 📦 **Where it lands** | in your product, or only in tests and development |

## Quick start

Save this as `.github/workflows/verdandi.yml`:

```yaml
name: Verdandi

on:
  pull_request:
    paths: # leave the ones you have
      - '**/pom.xml'
      - '.mvn/**'
      - '**/package-lock.json'
      - '**/uv.lock'
      - '**/poetry.lock'
      - '**/*requirements*.txt'
      - '.github/workflows/**'

concurrency:
  group: verdandi-${{ github.event.pull_request.number }}
  cancel-in-progress: true

permissions: {}

jobs:
  lists: # runs Maven on the code of the pull request, so it may only read
    runs-on: ubuntu-24.04
    timeout-minutes: 15
    permissions:
      contents: read
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
        with:
          fetch-depth: 2
          persist-credentials: false
      - uses: Hammerhall/hammerhall-verdandi@488e32815893e1731065cb357180da0a4db37d8d # v0.3.0
        with:
          mode: collect
          language: en # or ru

  comment: # writes to the pull request, so the code of the project never gets here
    needs: lists
    runs-on: ubuntu-24.04
    timeout-minutes: 5
    permissions:
      pull-requests: write # one comment; this job has no code and no secrets
    steps:
      - uses: Hammerhall/hammerhall-verdandi@488e32815893e1731065cb357180da0a4db37d8d # v0.3.0
        with:
          mode: comment
          language: en # or ru
```

That is all. No secrets, no account, no server. The next pull request that touches dependencies gets its comment.

To remove the bot, delete the file.

## What it can read

| language | state |
|---|---|
| **Maven** | works today |
| **npm**: TypeScript and JavaScript | works today, [one page about it](docs/npm.md) |
| **Python**: uv, Poetry, Pipenv, pip | works today, [one page about it](docs/python.md) |
| **GitHub Actions**: `uses:` in workflows | works today, [one page about it](docs/github-actions.md) |
| Scripts | planned |

Next to that, Verdandi is learning to open update pull requests itself, in groups that belong together.

## Safe to add

- **Two jobs.** One runs the build and can only read. The other writes the comment and never sees your code.
  [Why it matters](docs/two-jobs.md).
- **Works for forks.** No `pull_request_target`: without the right to write, the result stays in the run summary.
- **Nothing to install.** Python and its standard library. You can read all of it before adding it: Maven is one file,
  `verdandi.py`, and the other languages add `comparison.py` and the folder `ecosystems`.
- **Pinned.** The bot is called by a full commit SHA, and so are the two actions it uses.

It is young, but we already rely on it, and it is checked: on real projects its lists match `mvn dependency:tree` line by line,
and for npm the names and versions match `npm query`, for uv those of `uv export`. What changed from release
to release is in the [changelog](CHANGELOG.md).

## Documentation

| page | what is there |
|---|---|
| [Settings](docs/settings.md) | all settings, several builds in one repository, new releases, running it yourself |
| [npm](docs/npm.md) | what it looks for in `package-lock.json`, and how to add it with a single job |
| [Python](docs/python.md) | the same for `uv.lock`, `poetry.lock`, `Pipfile.lock`, `pylock.toml` and `requirements.txt` |
| [GitHub Actions](docs/github-actions.md) | tags, SHAs and owners in `uses:`, and what cannot be known without asking GitHub |
| [Why two jobs](docs/two-jobs.md) | what each job may do, and what the bot does not trust |
| [Families out of step](docs/families.md) | the twenty families it knows, and what it takes for normal |
| [Limits](docs/limits.md) | what the bot does not see, and what a run costs |

## Why it is built this way

The ideas behind the bot are worked out step by step, with experiments you can repeat, in the [Hammerhall Ledger](https://hammerhall.io/en/ledger):

- [How much access a check needs](https://hammerhall.io/en/ledger/assurance/4-token-rights): why there are two jobs, each with
  permissions of its own.
- [Pin GitHub Actions to a full SHA](https://hammerhall.io/en/ledger/assurance/5-pinned-actions): why you call the bot by a full SHA
  and not by a tag.
- [The license nobody read](https://hammerhall.io/en/ledger/assurance/9-dependency-license): what else a new library brings along.
  The bot shows that it came; its terms are for you to read.

## Taking part

Verdandi is in active use at Hammerhall, where it reads our own pull requests. One author develops it at a calm pace: every issue
gets read, though an answer may take a while. Ideas and bug reports are welcome in
[issues](https://github.com/Hammerhall/hammerhall-verdandi/issues). Before you write code, please open one too:
[how it works here](CONTRIBUTING.md).

Found a vulnerability? Report it [in private](SECURITY.md).

## The name

Verdandi is one of the three Norns of Norse myth, who spin the threads of fate. Urd is what was, Skuld is what will be, and
Verdandi is what is happening now. The bot looks the same way: at what this pull request is changing.

Made by [Hammerhall](https://hammerhall.io). Licence: [Apache 2.0](LICENSE).
