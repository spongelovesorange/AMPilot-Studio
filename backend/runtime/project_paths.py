from __future__ import annotations

import os
from contextvars import ContextVar
from pathlib import Path

# Bound by the authenticated request, copied into background research jobs.
# Public reference indexes and model weights continue to use runtime_root().
workspace_context: ContextVar[Path | None] = ContextVar("ampilot_workspace", default=None)


def workspace_root() -> Path:
    return workspace_context.get() or runtime_root()


def repo_root() -> Path:
    current = Path(__file__).resolve()
    for parent in current.parents:
        if (parent / "README.md").exists() and (parent / "requirements.txt").exists():
            return parent
    return current.parents[2]


def backend_root() -> Path:
    return repo_root() / "backend"


def runtime_root() -> Path:
    return Path(os.getenv("AEGIS_RUNTIME_ROOT", str(repo_root() / ".amp_runtime"))).expanduser()


def amp_select_root() -> Path:
    return Path(os.getenv("AEGIS_AMP_SELECT_ROOT", str(repo_root() / "packages" / "amp-select"))).expanduser()


def amp_database_root() -> Path:
    return Path(os.getenv("AEGIS_AMP_DATABASE_ROOT", str(repo_root() / "data" / "amp_database"))).expanduser()


def frontend_root() -> Path:
    return repo_root() / "frontend"


def esm2_model_root() -> Path:
    configured = os.getenv("AEGIS_ESM2_MODEL_PATH", "")
    if configured:
        path = Path(configured).expanduser()
        return path if path.is_absolute() else repo_root() / path
    return repo_root() / "models" / "esm2_t12_35M_UR50D"
