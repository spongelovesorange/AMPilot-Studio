"""Fail a push on the static findings that are always defects, never style.

    python ops/lint.py                 # the default tree
    python ops/lint.py backend ops     # or named paths

Nothing had ever checked this repository for undefined names, and four had accumulated:
an engine that raised NameError on every model call the moment the documented tracing
flag was set; a report-recovery retry that raised UnboundLocalError on exactly the branch
written to handle it; a model card's named generator script that could not start; and a
scientific method string silently overwritten by a duplicate dictionary key.

All four were invisible to the whole suite, for the same reason each time: a test that
calls a function directly never reaches the line that calls it wrong.

Only findings that are always a bug fail this gate. Unused imports and the other style
findings are printed and do not fail, so the gate stays something a push can clear rather
than something a push learns to ignore.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PATHS = ("backend", "ops", "tools", "tests", "packages")

# The pin, from pyproject.toml's dev extra, and what CI installs. It is repeated here
# because this script reports it: see PINNED_NOTE below.
PINNED_PYFLAKES = "4.0.3"

try:
    import pyflakes
    from pyflakes import api, messages, reporter
except ImportError:
    # Exit non-zero, because a gate that cannot run must not look like a gate that passed.
    # But say plainly that NOTHING WAS EXAMINED: the old wording was a bare "needs pyflakes"
    # plus "this gate is not optional there", and a non-zero exit with that text reads like a
    # failing gate rather than a missing tool. One session read it that way and attributed a
    # red gate to another session's commit, which cost both of them an hour and put a false
    # statement in a commit message.
    raise SystemExit(
        "ops/lint.py DID NOT RUN: pyflakes is not importable, so no file was examined and\n"
        "this exit code says nothing about the code. It is an environment problem, not a\n"
        "finding -- do not attribute it to a commit.\n"
        "  fix: pip install pyflakes==4.0.3   (or PYTHONPATH=<dir with pyflakes>)\n"
        "The CI lint job installs it, where this gate is not optional.")

# WHICH PYFLAKES RAN IS PART OF THE RESULT. The checks below are pyflakes' own, and
# pyflakes changes them between versions, so the same file at the same commit can be a BUG
# under one version and clean under another. A real case, on 2026-10-15: at 5b80095,
# `def mean(field: str)` inside `summarise` in backend/amp/measure/replay.py drew
#
#   3.2.0 -> replay.py:328:18: import 'field' from line 35 shadowed by loop variable
#   4.0.3 -> nothing
#
# because 3.2.0 raised ImportShadowedByLoopVar for a function PARAMETER and 4.0.3 does not.
# ImportShadowedByLoopVar is in the tuple below, so under 3.2.0 this gate failed and under
# the pinned 4.0.3 it passed. One session had fetched an unpinned wheel, read the BUG line,
# and committed a message blaming another session's commit for breaking lint; a second
# session verified the gate was green and had to correct the record. Both were reading their
# own instrument correctly and neither could reconcile it with the other, because nothing
# printed the version. That is why the summary does now.
#
# Each of these is a defect in every codebase, with no style opinion attached.
ALWAYS_A_BUG = (
    messages.UndefinedName,                 # a name that does not exist at that point
    messages.UndefinedLocal,                # assigned later in the same scope: UnboundLocalError
    messages.UndefinedExport,               # __all__ names something that is not there
    messages.MultiValueRepeatedKeyLiteral,  # one key, two values, one silently discarded
    messages.MultiValueRepeatedKeyVariable,
    messages.DuplicateArgument,
    messages.ReturnOutsideFunction,
    messages.YieldOutsideFunction,
    messages.BreakOutsideLoop,
    messages.ContinueOutsideLoop,
    messages.DefaultExceptNotLast,          # a later except clause can never run
    messages.IsLiteral,                     # `is` against a literal: CPython-version dependent
    messages.AssertTuple,                   # a non-empty tuple is always true
    messages.IfTuple,
    messages.RaiseNotImplemented,           # raises the class, not NotImplementedError
    messages.ImportShadowedByLoopVar,
    messages.TwoStarredExpressions,
    messages.TooManyExpressionsInStarredAssignment,
    messages.ForwardAnnotationSyntaxError,
    messages.FutureFeatureNotDefined,
)


class _Collect(reporter.Reporter):
    """Keeps the message objects, so classification is by type and not by wording."""

    def __init__(self):
        super().__init__(sys.stdout, sys.stderr)
        self.found: list = []
        self.syntax: list = []

    def flake(self, message):
        self.found.append(message)

    def unexpectedError(self, filename, msg):
        self.syntax.append(f"{filename}: {msg}")

    def syntaxError(self, filename, msg, lineno, offset, text):
        self.syntax.append(f"{filename}:{lineno}: {msg}")


def main(argv: list[str]) -> int:
    paths = [str(ROOT / p) for p in (argv or DEFAULT_PATHS)]
    collector = _Collect()
    api.checkRecursive(paths, collector)

    bugs = [m for m in collector.found if isinstance(m, ALWAYS_A_BUG)]
    style = len(collector.found) - len(bugs)

    for problem in collector.syntax:
        print(f"SYNTAX  {problem}")
    for message in bugs:
        print(f"BUG     {message}")

    version = getattr(pyflakes, "__version__", "unknown")
    print(f"\n{len(bugs)} always-a-bug finding(s), {style} style finding(s) not enforced, "
          f"{len(collector.syntax)} file(s) that would not parse."
          f"\npyflakes {version}"
          + ("" if version == PINNED_PYFLAKES else
             f" -- NOT the pinned {PINNED_PYFLAKES}, which is what CI runs. The checks "
             "above are pyflakes' own and differ between versions, so a finding here may "
             "not be one there. Confirm against the pin before attributing it to a commit."))
    if bugs or collector.syntax:
        print("\nEach of the above is a defect, not a preference. Fix it or the push does not go.")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
