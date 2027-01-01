# npm: TypeScript and JavaScript projects

[Back to the README](../README.md) · [По-русски](ru/npm.md)

One line in `package.json` can move hundreds of packages, and nobody reads the diff of `package-lock.json`. Verdandi reads it instead
and says in one comment what matters. It does not run npm, installs nothing and does not go to the registry: everything it needs
is already in the two versions of the file.

## What it looks like

The project and the packages are made up, the text is what the bot really writes:

> ### What actually changed
> **New version: 7 of 8 · added 1 · removed 0 · downgraded 0**
>
> Edit: npm — 1 file, +61 −38. Of the new versions: direct — 3, brought along — 4; in the product — 5, dev only — 2.
>
> **Worth a look**
> - 🚨 Same version, **different contents** (checksum changed): `example-dates` 1.11.0
> - ⚙️ **Now runs code when installed**, did not before: `example-native` 0.21.5 — via `example-bundler`
> - ⚠️ Big jump, compatibility not promised (in the product): `example-server` 4.18.2 → 5.1.0
> - ⚠️ Big jump, brought along (in the product): `example-cookie` 0.5.0 → 0.7.1
> - ➕ Added via `example-server`: `example-path` 8.2.0
>
> **Direct, in the product:** `@example/ui` 2.3.0 → 2.4.0
>
> **Direct, dev only:** `example-bundler` 5.0.0 → 5.4.0

Below, under a spoiler, is the full list. Names are always in code quotes: `@scope/name` in plain text would call a person or a team
on GitHub.

## What it looks for

| line | why it matters |
|---|---|
| 🚨 same version, different contents, commit or source | a published version does not change by itself; a file edited by hand does |
| 🚨 a different package under a familiar name | `npm:` aliases can replace a package without changing a line of your code |
| 🔗 not from a registry, or not from where it came from before | Git, an archive, an address that does not match the name; a private package, or one of your own, now taken from the public registry |
| ❔ a new version without a checksum | only if the other packages in the file have one |
| ⚙️ runs code when installed | only packages that are new or did not do it before; npm 12 blocks such scripts until you allow them |
| ❔ the checksum is gone or weaker (`sha512` replaced by `sha1`) | npm cannot verify what it downloads, or the bot cannot compare it with what was there |
| ⬇️ version went down | said only if nothing newer is left in the tree |
| ⚠️ big jump | the first number changed, or the second one while the first is zero: `^` in `package.json` counts the same way |

Several versions of one package side by side are normal for npm: the bot mentions them in one quiet line.

## Add it

One job is enough. The bot runs nothing from the pull request here, so reading and writing do not have to be separated:

```yaml
name: Verdandi

on:
  pull_request:
    paths: ['**/package-lock.json', '**/npm-shrinkwrap.json']

concurrency:
  group: verdandi-${{ github.event.pull_request.number }}
  cancel-in-progress: true

permissions: {}

jobs:
  packages: # only reads files, runs nothing from the pull request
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

**Already using the bot for Maven?** Keep your file with two jobs and add one line to `paths`: `'**/package-lock.json'`. Do not add
this one next to it: the two would cancel each other and write over the same comment. A pull request with both kinds of files still
gets one comment. A pull request with npm files only does not start Maven. In `mode: single` Maven never runs, whatever the settings
say; if the pull request touches Maven files too, the bot writes that it did not check them.

| setting | default | what for |
|---|---|---|
| `mode` | — | `single` — everything in one job; or `collect` and `comment` in two |
| `ecosystems` | `auto` | `auto` — look at the files of the pull request; or a list: `maven`, `npm` |

## What it does not see

- **`pnpm-lock.yaml` and `yarn.lock`.** If one of them changed, the bot says “not checked” in its comment, but it does not start a
  comment for that alone.
- **Files of npm 5 and 6** (`lockfileVersion` 1). It says so. Any `npm install` with npm 7 or newer rewrites the file.
- **Vulnerabilities and licences**, and the messages of deprecated packages.
- **`package.json` changed without the lock file.** There is nothing to compare.
- **What is inside a package.** The bot believes the file. A package that builds native code (`binding.gyp`) runs it at install even if
  somebody removed the mark from the file by hand.
- **The old half of a `lockfileVersion` 2 file.** npm 7 and newer do not read the `dependencies` section, and neither does the bot; npm 5
  and 6 read only that.

A few more notes:

- “In the product” and “dev only” come from the marks npm itself puts in the file. A package that both a development tool and an
  optional dependency of the product ask for (`devOptional`) counts as “in the product”. Projects that keep everything in
  `devDependencies` will see “dev only” everywhere.
- “Via” is one way the package got there, and there may be more. Those that this pull request changed are tried first.
- Packages of your own workspaces are not counted; their folders are named when it matters who asks for a version.
- If the newer of two copies went away and the older one stayed, the bot says “one fewer” and not “went down”: it does not guess who
  uses the older one now.
- JSR (`npm.jsr.io`) and private registries are registries like any other. The bot names a registry once, when it first appears in
  the file, and then is silent, unless a package moves from one registry to another. A server that is not a registry is named once
  for each package. JSR may pack the same version anew; that is an honest “same version, different contents”.
- A stronger checksum (`sha1` replaced by `sha512`) is not an alarm, although there is nothing to compare.
- In the setup with two jobs Maven runs the code of the pull request in the job that makes the lists, and hostile code there can
  spoil the npm list too. It cannot put a link or a mention into the comment, but it can hide a line or make one up. With
  `mode: single` nothing runs.

## Run it yourself

```bash
python3 verdandi.py collect --read-only --repo ../my-project --base main --out /tmp/lists
python3 verdandi.py comment --data /tmp/lists/lists.json
```

The code: [`yazyki/npm.py`](../yazyki/npm.py) reads the file, [`sverka.py`](../sverka.py) compares and writes. The format is described
in the [npm documentation](https://docs.npmjs.com/cli/v11/configuring-npm/package-lock-json).
