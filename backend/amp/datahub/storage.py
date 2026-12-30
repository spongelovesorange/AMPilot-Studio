from __future__ import annotations

import os
from pathlib import Path

from runtime.project_paths import runtime_root


def amp_data_root() -> Path:
    return Path(os.getenv("AEGIS_AMP_DATA_ROOT", str(runtime_root() / "amp_data"))).expanduser()


def ensure_amp_data_dirs(root: Path | None = None) -> dict[str, Path]:
    base = root or amp_data_root()
    paths = {
        "root": base,
        "raw": base / "raw",
        "normalized": base / "normalized",
        "indexes": base / "indexes",
        "source_manifests": base / "source_manifests",
        "ingestion_runs": base / "ingestion_runs",
        "exports": base / "exports",
    }
    for path in paths.values():
        path.mkdir(parents=True, exist_ok=True)
    return paths


def default_sqlite_path(root: Path | None = None) -> Path:
    paths = ensure_amp_data_dirs(root)
    return paths["indexes"] / "amp_datahub.sqlite"
