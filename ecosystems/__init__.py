"""Languages whose lists the bot reads as they are, running nothing. A new language is a file in this folder and a row in KINDS.

The name in the table is the one used in the ecosystems setting, and it comes from Dependabot (package-ecosystem). Python has two:
pip is requirements.txt, Pipfile.lock, poetry.lock and pylock.toml, uv is uv.lock. GitHub actions are github-actions. Names for
later are there too: pre-commit, docker. Maven is not here: its list has to be built, and verdandi.py does that.

What the file of a language must have:

  TITLE              what to call the language when talking to people
  FILES, NOT_YET     which files it reads; which it knows but cannot read yet: the bot calls them "not checked". Paths start at
                     the root, as in paths on GitHub: **/uv.lock, .github/workflows/*.yml
  WHOLE              True: one list for the whole repository, so the bot reads all such files, not only those touched. The
                     folder of the first of FILES is the usual one and is left out of the comment
  BESIDE             name of the file → its neighbour in the same folder, without which direct dependencies are unknown; read gets
                     its bytes
  READS              which versions of the format it understands, in words for the comment
  USUAL              where packages of this language normally come from, one word from PLACES in comparison.py: registry for npm,
                     git for GitHub actions. Any other place the bot points out; in the usual one it watches for a new address
  AREAS              where a package can end up, most important first: product, dev; any means the file does not say, and then the
                     bot keeps silent
  WORDS              its own words instead of the common ones, under the same keys as WORDS in comparison.py: the common ones are
                     about packages from a registry. Names of AREAS other than product, dev and any go here too
  NAME, VERSION      what a name and a version look like: nothing else gets into the comment
  order              the order of versions, to sort them by
  lower, breaking    did the version go down; does the second of two versions break the promised compatibility
  exact              is the number a full one. Under v4 a new commit is normal, under v4.1.2 it is an alarm
  family             the common start of a name with its separator ("@scope/"), by which packages can share one line, or an empty
                     string
  twin               the name without its owner, if the owner is part of the name: it shows that the owner was replaced. Otherwise
                     an empty string
  read               (bytes of the file, path, bytes of the neighbour or None) → the dictionary below, or a word saying why not:
                     "format", "unreadable", "too-big", "old-python"
  brought            who brought which package: place → name of the direct dependency

What read returns:

  copies             place → copy of a package: name, version, area (one of AREAS), kind and address (a kind from PLACES and an
                     address: for the usual place, the server alone, without the package name), sums (checksums like "sha512-…",
                     "git-…"; if a version has many files, "mark of the file:sha256-…"), script (does it run code when installed),
                     alias (another name it is installed under)
  direct             direct dependencies: from (which of the project's own packages asks), as (under what name), name, version,
                     spot (its place in copies). One name may come twice: different versions for different Pythons
  own                how many projects of its own
  tree               does the file say who is direct and who was brought along; if not, all are written as direct
  loose              name → how it is asked for, if the file does not name its version: the bot says "not checked" about these
  nested             other lists the file refers to
"""
from . import github_actions, npm, python, uv

KINDS = {"npm": npm, "pip": python, "uv": uv, "github-actions": github_actions}
