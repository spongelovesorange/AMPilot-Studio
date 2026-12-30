"""Private, hot-reloadable provider slots. The public API only lists enabled IDs."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import stat
import tempfile
import threading
from urllib.parse import urlsplit


SLOTS = {"source_a": 7, "source_b": 2}
_rotation: dict[str, int] = {}
_lock = threading.Lock()


def registered_sources_only() -> bool:
    """When enabled, never bring an environment provider back on a registry error."""
    return os.getenv("AMPILOT_REGISTERED_SOURCES_ONLY", "0") == "1"


def valid_model_id(value: object) -> bool:
    # IDs become public labels, route specifiers and comma-separated attribution.
    return (isinstance(value, str) and bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_./:+-]{0,149}", value))
            and not re.search(r"(?:^|/)(?:sk-|key-|bearer-|api[-_]?key|gh[pousr]_)", value, re.I))


def registry_path(root: Path) -> Path:
    # A runtime archive can be transferred for recovery. Keys stay beside it.
    return root.with_name(root.name + "-private") / "model-sources.json"


def read_registry(root: Path) -> dict:
    path = registry_path(root)
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise PermissionError("Model sources must be an owner-only regular file.")
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("version") != 1 or not isinstance(data.get("sources"), dict):
        raise ValueError("Unrecognised model source format.")
    return data


def write_registry(root: Path, data: dict) -> None:
    path = registry_path(root)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if path.parent.is_symlink() or path.parent.stat().st_uid != os.getuid() or path.parent.stat().st_mode & 0o077:
        raise PermissionError("Unsafe model source directory.")
    tmp = tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False)
    try:
        with tmp:
            os.fchmod(tmp.fileno(), 0o600)
            json.dump(data, tmp, ensure_ascii=False)
            tmp.flush()
            os.fsync(tmp.fileno())
        os.replace(tmp.name, path)
    finally:
        Path(tmp.name).unlink(missing_ok=True)


def valid_base(url: str) -> bool:
    try:
        parsed = urlsplit(url)
        return bool(parsed.scheme in ("https", "http") and parsed.hostname and parsed.path == "/v1"
                    and not (parsed.query or parsed.fragment or parsed.username or parsed.password)
                    and "@" not in parsed.netloc and parsed.port != 0)
    except (ValueError, TypeError):
        return False


def attach_sources(config: dict, root: Path) -> None:
    """A missing/broken optional file must never displace the original model or key."""
    try:
        data = read_registry(root)
        allowed = list(config["allowed_models"])
        routes = {}
        for name, source in data["sources"].items():
            if name not in (*SLOTS, "original") or name in config.get("endpoints", {}):
                continue
            url = source["base_url"]
            if not valid_base(url) or (url.startswith("http:") and source.get("approved_url") != url):
                continue
            if name == "original" and (url != config["base_url"] or not config["api_key"]):
                continue
            for model in source.get("enabled", []):
                if not valid_model_id(model):
                    continue
                spec = model if name == "original" else f"{model}@{name}"
                if spec in allowed:
                    continue
                keys = []
                for slot in source["slots"][:SLOTS.get(name, 1)]:
                    if model not in slot.get("verified", []):
                        continue
                    key = config["api_key"] if name == "original" else slot["key"]
                    if key and key not in model and key not in keys:
                        keys.append(key)
                if keys:
                    allowed.append(spec)
                    if name != "original":
                        routes[spec] = [{"base_url": url, "api_key": key} for key in keys]
        config["allowed_models"] = allowed
        if routes:
            config["_source_routes"] = routes
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return


def bind_source(config: dict) -> None:
    """Pin one tested key for a task and its reviews, rotating only across eligible keys."""
    spec = config["model"]
    choices = config.pop("_source_routes", {}).get(spec)
    if not choices:
        return
    with _lock:
        index = _rotation.get(spec, 0) % len(choices)
        _rotation[spec] = index + 1
    name = spec.rsplit("@", 1)[1]
    config["endpoints"] = {**config.get("endpoints", {}), name: choices[index]}
