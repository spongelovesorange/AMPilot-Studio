from __future__ import annotations

import os
from collections.abc import Iterable


DEFAULT_REVIEW_MODEL = "gpt-5.4-mini"

LEGACY_MODEL_ALIASES = {
    "gpt-5.6-luna",
    "gpt-5.6-sol",
    "gpt-5.6-terra",
}


def allow_legacy_model_aliases() -> bool:
    return os.getenv("AEGIS_ALLOW_LEGACY_MODEL_ALIASES", "0") == "1"


def is_legacy_model_alias(model: object) -> bool:
    return str(model or "").strip() in LEGACY_MODEL_ALIASES


def split_model_list(value: str | None) -> list[str]:
    rows: list[str] = []
    for item in str(value or "").replace(";", ",").split(","):
        text = item.strip()
        if text and text not in rows:
            rows.append(text)
    return rows


#: `gpt-5-mini@backup` -- a model, and which endpoint to send it to.
#:
#: Until 2026-10-17 the fallback walked the allowed models and sent every one of them to
#: the same base_url, which is no fallback at all against the failure that actually
#: happens. Measured that day with raw HTTP on one relay: gpt-5.4-mini, gpt-5-mini and
#: gpt-6-luna all returned "Upstream model ... in group default is overloaded" within
#: seconds of each other, because they share that relay's upstream pool. Walking three
#: models inside one empty pool finds nothing. A second endpoint is the only thing that
#: can answer when the first has no capacity, and this is how a deployment names one.
ENDPOINT_SEPARATOR = "@"


def split_endpoint(spec: str) -> tuple[str, str]:
    """`model@endpoint` into its two halves. No separator means the default endpoint."""
    model, _, endpoint = str(spec or "").partition(ENDPOINT_SEPARATOR)
    return model.strip(), endpoint.strip()


def endpoints_from_environment(getenv) -> dict[str, dict[str, str]]:
    """Every alternative endpoint a deployment has configured, by name.

    `AMPILOT_ENDPOINT_<NAME>_BASE_URL` and `AMPILOT_ENDPOINT_<NAME>_API_KEY`, so adding a
    second provider is two variables and one `@name` in the allowed list -- no code, and
    nothing about the first provider changes. A name with a base URL and no key, or the
    reverse, is skipped rather than half-used: a request sent to one provider with
    another's key is a credential leak, not a fallback.
    """
    found: dict[str, dict[str, str]] = {}
    for variable, value in sorted(getenv().items()):
        if not variable.startswith("AMPILOT_ENDPOINT_") or not value:
            continue
        for suffix, field in (("_BASE_URL", "base_url"), ("_API_KEY", "api_key")):
            if variable.endswith(suffix):
                name = variable[len("AMPILOT_ENDPOINT_"):-len(suffix)].lower()
                if name:
                    found.setdefault(name, {})[field] = value.strip()
    return {name: fields for name, fields in found.items()
            if fields.get("base_url") and fields.get("api_key")}


def choose_model(
    env_keys: Iterable[str],
    *,
    default: str = DEFAULT_REVIEW_MODEL,
    allow_explicit_chat_legacy: bool = True,
) -> str:
    for key in env_keys:
        text = str(os.getenv(key) or "").strip()
        if not text:
            continue
        if is_legacy_model_alias(text) and not allow_legacy_model_aliases():
            if allow_explicit_chat_legacy and key == "AEGIS_CHAT_MODEL":
                return text
            continue
        return text
    return default


def reviewer_model() -> str:
    return choose_model(("AEGIS_REVIEWER_MODEL", "AEGIS_CHAT_MODEL", "AEGIS_REASONING_MODEL"))


def brief_model() -> str:
    return choose_model(
        ("AEGIS_BRIEF_MODEL", "AEGIS_CHAT_MODEL", "AEGIS_REASONING_MODEL"),
        allow_explicit_chat_legacy=False,
    )


def reviewer_fallback_models() -> list[str]:
    fallback_env = os.getenv("AEGIS_REVIEWER_FALLBACKS") or os.getenv("AEGIS_MODEL_FALLBACKS")
    rows: list[str] = []
    for model in split_model_list(fallback_env):
        if is_legacy_model_alias(model) and not allow_legacy_model_aliases():
            continue
        if model not in rows:
            rows.append(model)
    return rows


#: Where a review model can come from, in order. Paired with its variable so the
#: legacy-alias rule below can tell which one it came from.
REVIEWER_SOURCES = ("AEGIS_REVIEWER_MODEL", "AEGIS_CHAT_MODEL", "AEGIS_REASONING_MODEL")


def reviewer_model_chain() -> list[str]:
    # The default is appended with its own key rather than past the end of the tuple.
    # It used to be appended to `configured` alone, so the enumerate below indexed a
    # three-tuple at 3 and the whole function raised IndexError -- on the one path that
    # reaches it, a deployment that names no reviewer variable at all, which is this
    # one. Nothing caught it because the caller falls back to a single model on any
    # exception, so the chain simply never existed and the review had one model to try.
    configured = [(key, os.getenv(key)) for key in REVIEWER_SOURCES]
    if not any(str(value or "").strip() for _, value in configured):
        configured.append(("AEGIS_REVIEWER_MODEL", DEFAULT_REVIEW_MODEL))

    out: list[str] = []
    for key, item in configured:
        text = str(item or "").strip()
        if not text:
            continue
        if is_legacy_model_alias(text) and not allow_legacy_model_aliases() and key != "AEGIS_CHAT_MODEL":
            continue
        if text not in out:
            out.append(text)
    for item in reviewer_fallback_models():
        if item not in out:
            out.append(item)
    # And then every model this deployment has enabled for research. The review is the
    # thing that stops an unsupported claim reaching the researcher, and it was wired to
    # one model of its own: measured 2026-10-17, that model's upstream pool was saturated
    # for hours and the review simply did not run. The turn still published, with a notice
    # saying the check "could not start" -- which is honest and is not the same as being
    # checked. Anything the engine is trusted to research with can be trusted to read a
    # draft for contradictions, and it is better than no reader at all.
    for item in split_model_list(os.getenv("AMPILOT_ALLOWED_MODELS")):
        if item not in out:
            out.append(item)
    if not out:
        out.append(DEFAULT_REVIEW_MODEL)
    return out


def display_model_name(model: object, *, fallback: str | None = None) -> str:
    text = str(model or "").strip()
    if text and not (is_legacy_model_alias(text) and not allow_legacy_model_aliases()):
        return text
    if fallback is not None:
        return str(fallback)
    return DEFAULT_REVIEW_MODEL


def display_model_chain(models: Iterable[object], *, fallback: str | None = None) -> list[str]:
    rows: list[str] = []
    for model in models:
        text = display_model_name(model, fallback=fallback)
        if text and text not in rows:
            rows.append(text)
    if not rows:
        rows.append(str(fallback or DEFAULT_REVIEW_MODEL))
    return rows
