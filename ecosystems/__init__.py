"""Languages whose lists the bot reads as they are, running nothing. A new language is a file in this folder and a row in KINDS.

The name in the table is the one used in the ecosystems setting, and it comes from Dependabot (package-ecosystem). Python has two:
pip is requirements.txt, Pipfile.lock and poetry.lock, uv is uv.lock. GitHub actions are github-actions. Dependabot has no name
for scripts, so we will pick our own. Maven is not here: its list has to be built, and verdandi.py does that.

What the file of a language must have:

  TITLE              what to call the language when talking to people
  FILES, NOT_YET     which files it reads; which it knows but cannot read yet: the bot calls them "not checked". Paths start at
                     the root, as in paths on GitHub: **/uv.lock, .github/workflows/*.yml
  READS              which versions of the format it understands, in words for the comment
  USUAL              where packages of this language normally come from, one word from PLACES in comparison.py: registry for npm,
                     git for GitHub actions. Any other place the bot points out; in the usual one it watches for a new address
  AREAS              where a package can end up, most important first: product, dev. If there is only one, the bot does not
                     mention it
  TREE               does the list include packages that were brought along, or is everything in it named directly
  WORDS              its own words instead of the common ones, under the same keys as WORDS in comparison.py: the common ones are
                     about packages from a registry. Names of AREAS other than product and dev go here too
  NAME, VERSION      what a name and a version look like: nothing else gets into the comment
  order, breaking    the order of versions; does the second of two versions break the promised compatibility
  family             the common start of a name with its separator ("@scope/"), by which packages can share one line, or an empty
                     string
  read               bytes of the file → {"copies": place → copy of a package, "direct": direct dependencies, "own": how many
                     projects of its own}, or a word saying why not: "format", "unreadable", "too-big"
  brought            who brought which package: place → name of the direct dependency

A copy: name, version, area (one of AREAS), kind and address (a kind from PLACES and an address: for the usual place, the server
alone, without the package name), sums (checksums like "sha512-…", "git-…"), script (does it run code when installed), alias
(another name it is installed under).
A direct dependency: from (which of the project's own packages asks), as (under what name), name, version, spot (its place in
copies).
"""
from . import npm

KINDS = {"npm": npm}
