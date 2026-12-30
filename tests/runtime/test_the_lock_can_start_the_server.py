"""Everything the server imports at startup has to be in the file Docker installs.

Docker installs requirements.lock, not requirements.txt, and settings.py imports
pydantic_settings unconditionally at module scope. pydantic-settings, opentelemetry-api and
opentelemetry-sdk were declared in requirements.txt and absent from the lock, so building a
fresh image from the declared dependencies produced a container that could not start. CI
installs from requirements.txt, so nothing in the test suite could see it.

This matters beyond deployment hygiene: the repository is submitted to a competition whose
judges may clone it and run it.
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def named(path: Path) -> dict[str, str]:
    """Distribution names in a requirements file, lowercased, with their pin if any."""
    found = {}
    for line in path.read_text().splitlines():
        line = line.split("#", 1)[0].strip()
        if not line or line.startswith("-"):
            continue
        name = re.split(r"[<>=!~;\[]", line, 1)[0].strip().lower().replace("_", "-")
        if name:
            found[name] = line
    return found


def test_every_declared_dependency_is_pinned_in_the_lock():
    declared = named(ROOT / "requirements.txt")
    locked = named(ROOT / "requirements.lock")
    missing = sorted(set(declared) - set(locked))
    assert not missing, (
        "requirements.lock is what Docker installs, and these are declared without being "
        "locked, so a fresh image would not have them: " + ", ".join(missing))


def test_the_lock_is_fully_pinned():
    """A range in the lock is not a lock. Two builds a week apart would differ."""
    loose = [line for line in named(ROOT / "requirements.lock").values()
             if "==" not in line]
    assert not loose, "unpinned entries in the lock: " + ", ".join(loose)


def test_what_the_server_imports_before_anything_else_is_locked():
    """Named explicitly, because these three are the ones that were missing and the failure
    they cause is a container that exits at import rather than a missing feature."""
    locked = named(ROOT / "requirements.lock")
    for distribution in ("pydantic-settings", "opentelemetry-api", "opentelemetry-sdk"):
        assert distribution in locked, distribution + " is imported at startup and not locked"
