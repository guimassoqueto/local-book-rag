"""Name each package that an upgrade of uv.lock lowered.

`uv lock --upgrade` prints a line per package it changes, and a version that went down reads like
one that went up: #27's `make update` wrote ragas 0.4.4 -> 0.3.1 among fifteen upgrades, and
nothing pointed it out (.specify/bugs/ragas-downgrade). An upgrade lowers a package only when the
resolver gives it up to fit another package's bounds. `make update` and `make check-updates` pass
uv's lines through this script, which names each downgrade so it is read before the lock is kept.

    uv lock --upgrade --dry-run 2>&1 | uv run --no-sync python devtools/lock_downgrades.py
"""

import re
import sys
from collections.abc import Iterable

from packaging.version import InvalidVersion, Version

# "Update" in a dry run, "Updated" when the lock is written.
_CHANGE = re.compile(r"^Updated? (?P<name>\S+) v(?P<old>\S+) -> v(?P<new>\S+)$")


def downgrades(lines: Iterable[str]) -> list[tuple[str, str, str]]:
    """Each package whose version went down, with its version before and after, in uv's order."""
    found = []
    for line in lines:
        change = _CHANGE.match(line.strip())
        if change is None:
            continue
        try:
            lower = Version(change["new"]) < Version(change["old"])
        except InvalidVersion:  # uv writes PEP 440 versions; one it doesn't can't be ordered
            continue
        if lower:
            found.append((change["name"], change["old"], change["new"]))
    return found


def report(found: list[tuple[str, str, str]]) -> str:
    """What to print: nothing when no package went down."""
    if not found:
        return ""
    lines = [
        "",
        "Went down, which an upgrade does only when the resolver gives a package up to fit another's bounds:",
        *(f"  {name} {old} -> {new}" for name, old, new in found),
        "Hold it with a lower bound in pyproject.toml, as ragas>=0.4.4 is (docs/decisions.md, Dependencies),",
        "or find what pushed it down, before keeping the lock.",
    ]
    return "\n".join(lines)


def main() -> int:
    text = report(downgrades(sys.stdin))
    if text:
        print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
