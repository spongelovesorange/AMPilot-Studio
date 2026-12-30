"""Run a complete, disjoint file shard of the Agent suite on GitLab runners."""
import argparse
from pathlib import Path
import subprocess
import sys


def shard_files(root: Path, index: int, total: int) -> list[Path]:
    if not 1 <= index <= total:
        raise ValueError("Shard index must be between 1 and total")
    files = sorted((root / "tests" / "agent").rglob("test_*.py"))
    return files[index - 1::total]


def pytest_command(root: Path, index: int, total: int) -> list[str]:
    files = shard_files(root, index, total)
    if not files:
        raise ValueError("Empty test shard")
    return [
        sys.executable, "-m", "pytest", *(str(p.relative_to(root)) for p in files),
        "-q", "-rs", "-p", "no:randomly", "--durations=10",
        f"--junitxml=backend-agent-{index}-tests.xml",
    ]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("index", type=int)
    parser.add_argument("total", type=int)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    try:
        command = pytest_command(root, args.index, args.total)
    except ValueError as exc:
        parser.error(str(exc))
    print(f"Agent shard {args.index}/{args.total}", flush=True)
    return subprocess.call(command, cwd=root)


if __name__ == "__main__":
    raise SystemExit(main())
