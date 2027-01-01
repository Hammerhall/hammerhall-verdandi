# GitHub Actions

[Back to the README](../README.md) · [По-русски](ru/github-actions.md)

Every `uses:` in your workflows is somebody else's code that runs with your permissions. Verdandi reads the workflow files before and
after and says in one comment which actions changed. It runs nothing and does not ask GitHub.

## What it looks like

The project and the actions are made up, the text is what the bot really writes:

> ### What actually changed
> **New version: 2 of 4 · added 1 · removed 1 · downgraded 0**
>
> Edit: GitHub Actions — 2 files, +4 −4. A version next to a SHA is what the comment says: the bot did not check it against GitHub.
>
> **Worth a look**
> - 🚨 The comment names the same version, **the commit is different**: `example/upload` v4.4.3 `a1a1a1a1` → `b2b2b2b2`
> - 🚨 Same action name, **another owner**: `example/cache` → `examp1e/cache`
> - 🔗 **An owner not seen in these files before**, `examp1e`: `examp1e/cache` v4.1.0
> - 🔀 **Different versions** in different files: `example/checkout` — v5.0.0 in `ci.yml`; v4.2.2 in `release.yml`
> - ⚠️ Big jump, compatibility not promised: `example/checkout` v4.2.2 → v5.0.0 (in `ci.yml`)
> - ➕ Added: `examp1e/cache` v4.1.0
> - ➖ Removed: `example/cache` v4.1.0
>
> **The rest:** `example/setup` v5.3.0 → v5.4.0 (in `ci.yml`)

Below, under a spoiler, is the full list.

## What it reads

- `uses:` of steps (those inside `parallel` too) and of jobs in `.github/workflows/*.yml` and `*.yaml`, and `uses:` in every
  `action.yml` of the repository;
- `docker://` images, if they are called as actions;
- **all these files together**, the untouched ones too: the same bump in twenty files is one line, and an action left behind in the
  twenty-first is visible.

The version is the tag after `@`, or, next to a SHA, the number from the comment in the same line: `# v4.2.2`, the way Dependabot and
Renovate write it. Local actions, `./…` and `$/…`, are your own code and are not counted.

## What it looks for

| line | why it matters |
|---|---|
| 🚨 the same full version in the comment, a different commit | either the comment or the SHA is not what it seems |
| 🚨 the same action name, another owner | `example/cache` became `examp1e/cache` |
| 🚨 the same image tag, another digest | somebody pushed another image under the old tag |
| 🔗 an owner not seen in these files before | one more person or company whose code you run |
| 🔗 not from a GitHub repository | `docker://` and the server of the image |
| ❔ was pinned to a SHA, now a tag or a branch | tags and branches can be moved to another commit, a SHA cannot |
| ❔ a tag among the pinned | said if most actions here are pinned; if yours all live on tags, the bot does not argue |
| ❔ a SHA without a version, or one commit under two versions | nobody can tell what it is without looking it up |
| 🔀 different versions in different files | said when the pull request made it so |
| 🔄 new commit, no full version | `# v4` next to a new SHA is normal: `v4` moves with every release |
| ⬇️ version went down, ⚠️ big jump | `v5.0.0` → `v4.2.2`, `v4` → `v5` |

## Add it

One job is enough:

```yaml
name: Verdandi

on:
  pull_request:
    paths: ['.github/workflows/**', '**/action.yml', '**/action.yaml']

concurrency:
  group: verdandi-${{ github.event.pull_request.number }}
  cancel-in-progress: true

permissions: {}

jobs:
  actions: # only reads files, runs nothing from the pull request
    runs-on: ubuntu-24.04
    timeout-minutes: 5
    permissions:
      contents: read
      pull-requests: write # one comment
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
        with:
          fetch-depth: 2
          persist-credentials: false
      - uses: Hammerhall/hammerhall-verdandi@<SHA> # vX.Y.Z
        with:
          mode: single
          language: en # or ru
```

Put the full SHA of the [latest release](https://github.com/Hammerhall/hammerhall-verdandi/releases) in place of `<SHA>`.

**Already using the bot?** Keep your file and add these paths to it; do not put a second file next to it. In `ecosystems` this language is
called `github-actions`, as in Dependabot.

## What it does not see

- **Whether the comment tells the truth.** `# v4.2.2` next to a SHA is only text, and a SHA can even come from a fork. To check it, one has
  to ask GitHub; the bot does not go to the network and says so in its comment.
- **What an action calls itself.** A composite action from another repository can use ten more; they are not in your files.
- **Somebody else's code in your folder.** If a step checks out another repository (`actions/checkout` with `repository:`) and the next
  one calls it as `./…`, for the bot it is your own file.
- **Images in `container:` and `services:`**, `FROM` in a Dockerfile, and programs a step downloads with `curl`.
- **Permissions and secrets** of the workflow, and mistakes in its scripts. There are actionlint and zizmor for that.
- **Files it is not sure about.** YAML can say the same thing in many ways, and the Python standard library cannot read it, so the bot has
  a small strict reader of its own. Tags (`!!str`), merge keys (`<<`), repeated keys and the like are “not checked”, never “nothing
  changed”. It says so about the files the pull request touched.
- **A pull request that turns the bot off.** It changes the same folder the bot lives in. If this comment matters to you, let somebody
  review `.github/` (a CODEOWNERS file can ask for that).

## Run it yourself

```bash
python3 verdandi.py collect --read-only --ecosystems github-actions --repo ../my-project --base main --out /tmp/lists
python3 verdandi.py comment --data /tmp/lists/lists.json
```

The code: [`ecosystems/github_actions.py`](../ecosystems/github_actions.py) finds the actions, [`ecosystems/strict_yaml.py`](../ecosystems/strict_yaml.py)
reads YAML, [`comparison.py`](../comparison.py) compares and writes. The syntax is described in the [GitHub
documentation](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax).
