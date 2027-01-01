# Python: uv, Poetry, Pipenv and pip

[Back to the README](../README.md) · [По-русски](ru/python.md)

One line in `pyproject.toml` can move dozens of packages, and nobody reads the diff of a lock file. Verdandi reads it instead and says
in one comment what matters. It runs neither pip nor uv, installs nothing and does not go to PyPI: everything it needs is already in the
two versions of the file.

## What it looks like

The project and the packages are made up, the text is what the bot really writes:

> ### What actually changed
> **New version: 5 of 6 · added 0 · removed 0 · downgraded 0**
>
> Edit: Python (uv) — 1 file, +74 −52. Of the new versions: direct — 2, brought along — 3; in the product — 3, dev only — 2.
>
> **Worth a look**
> - 🚨 Same version, **different contents** (checksum changed): `example-dates` 2.9.0
> - 🚨 Same version, **different source**: `pypi.org/simple` → archive `files.example.org`, the checksum is different too: `example-dates` 2.9.0
> - ⚙️ **No ready-made wheel any more**, installing it runs its build code: `example-fast` 1.5.0 — via `example-tools`
> - ⚠️ Big jump, compatibility not promised (in the product): `example-api` 0.110.0 → 0.115.2
> - ⚠️ Big jump, brought along (in the product): `example-routes` 0.36.3 → 0.40.0
>
> **Direct, dev only:** `example-tools` 8.2.0 → 8.3.3

Below, under a spoiler, is the full list.

## Which files it reads

| file | name in `ecosystems` | what it says about a package |
|---|---|---|
| `uv.lock` | `uv` | version, source, checksums, who brought it, product or development |
| `poetry.lock`, 1.x and 2.x | `pip` | the same; direct dependencies come from `pyproject.toml` in the same folder |
| `Pipfile.lock` | `pip` | version, index, checksums, product or development; direct dependencies come from `Pipfile` |
| `pylock.toml`, `pylock.*.toml` (PEP 751) | `pip` | version, source, checksums |
| `requirements*.txt`, `*requirements.txt`, `requirements/*.txt`, `constraints*.txt` | `pip` | versions pinned with `==`, checksums, and who brought it if pip-compile or uv wrote that down (`# via`) |

The names are the ones Dependabot uses: for it pip, Pipenv and Poetry are `pip`, and uv is `uv`.

## What it looks for

| line | why it matters |
|---|---|
| 🚨 same version, different contents, commit or source | a file published on PyPI cannot be replaced under the same name; a lock file edited by hand can say anything |
| 🔗 not from a registry | Git, an archive, or **a file on another server while the lock file still says PyPI**: what gets installed is what lies at that address. The same if the file belongs to another package |
| 🔗 a registry this file did not use before | another index, or one more: with `--extra-index-url` a package may come from either, and pip takes the newer version |
| ❔ **not checked**: no exact version | `flask>=2` or a branch in Git: what gets installed is decided on the day of the install. The bot names such packages and never says that nothing changed |
| ⚙️ no ready-made wheel | pip and uv build the package from source, and that runs its code on your machine |
| ❔ files were added to an old version | usually a wheel for a new Python; the files that were there before are the same |
| 🔗 another list is pulled in | a new `-r` or `-c` line: the packages of that list are not in this comparison |
| ⬇️ version went down | said only if nothing newer is left |
| ⚠️ big jump | the first number changed, or the second one while the first is zero. Nobody promises compatibility in Python, this is only a habit; a change of year (`2026.1` → `2027.1`) is not a jump |

One package in two versions for different Pythons is normal: the bot mentions it in one quiet line.

## Add it

One job is enough. The bot runs nothing from the pull request here, so reading and writing do not have to be separated:

```yaml
name: Verdandi

on:
  pull_request:
    paths:
      - '**/uv.lock'
      - '**/poetry.lock'
      - '**/Pipfile.lock'
      - '**/pylock*.toml'
      - '**/*requirements*.txt'
      - '**/requirements/**/*.txt'
      - '**/*constraints*.txt'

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

Put the full SHA of the [latest release](https://github.com/Hammerhall/hammerhall-verdandi/releases) in place of `<SHA>`. Leave only
the `paths` you have.

**Already using the bot?** Keep your file and add these lines to its `paths`; do not put a second file next to it. One pull request gets
one comment, however many languages it touches. Python alone does not start Maven.

## What it does not see

- **`pdm.lock`, `environment.yml` of conda, `setup.py`.** About `pdm.lock` the bot says “not checked” if it writes a comment anyway.
- **Lists under other names**: `requirements.in`, or `deps.txt` that your `requirements.txt` takes in with `-r`. Rename it, or look at
  such a file yourself.
- **Vulnerabilities, licences and yanked versions.** For that it would have to ask PyPI.
- **`pyproject.toml` changed without the lock file.** There is nothing to compare.
- **What is inside a package.** The bot believes the file.
- **Your platform.** If a package has wheels, but none for your system, it will be built from source, and the bot does not know that. In
  `requirements.txt` and `Pipfile.lock` there are only checksums, so there “no ready-made wheel” is said only about Git and archives.
- **Settings outside the file**: `pip.conf`, `PIP_INDEX_URL`, `uv.toml`. Without `--index-url` in the file the bot writes `pypi.org/simple`.
  It does not look at `--trusted-host` and `--no-binary` either.

A few more notes:

- “In the product” and “dev only” follow the groups: for uv and Poetry everything reachable from ordinary dependencies and extras is the
  product, and the rest is development. `pylock.toml` and `requirements.txt` do not say this, and the bot is silent about it.
- “Via” is one way the package got there, and there may be more. Those that this pull request changed are tried first.
- Packages of your own workspace and folders of the project are not counted.
- On a runner with Python 3.10 or older, `uv.lock`, `poetry.lock` and `pylock.toml` are “not checked”: there is nothing to read TOML with.
  The other files are read as usual. `ubuntu-24.04` has a newer Python.
- In the setup with two jobs Maven runs the code of the pull request in the job that makes the lists, and hostile code there can spoil
  these lists too. With `mode: single` nothing runs.

## Run it yourself

```bash
python3 verdandi.py collect --read-only --repo ../my-project --base main --out /tmp/lists
python3 verdandi.py comment --data /tmp/lists/lists.json
```

The code: [`ecosystems/python.py`](../ecosystems/python.py) and [`ecosystems/uv.py`](../ecosystems/uv.py) read the files, [`comparison.py`](../comparison.py)
compares and writes. The formats: [pylock.toml](https://packaging.python.org/en/latest/specifications/pylock-toml/),
[requirements.txt](https://pip.pypa.io/en/stable/reference/requirements-file-format/),
[uv.lock](https://docs.astral.sh/uv/concepts/projects/layout/#the-lockfile).
