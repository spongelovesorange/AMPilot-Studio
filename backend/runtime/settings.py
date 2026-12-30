"""Every environment variable this server reads, declared once, typed, and checked at boot.

Sixty variables are read with os.getenv across the backend, in two naming eras -- AEGIS_
from before the rename and AMPILOT_ after it -- with each site parsing its own string.
Nothing listed what was configurable, so the only way to find out was to grep; nothing
checked a value, so AEGIS_TC_SRF_TIMEOUT_SEC=abc was a crash minutes into a generation
rather than a refusal at startup; and a variable spelled wrong was silently the default.

This is the declaration. It does not replace the call sites: they read the same
environment and go on working, and rewriting a hundred and fifty-seven files to prove a
point would be a large change with nothing to show for it. What it adds is the two things
that were missing -- a single place that says what exists, and a check at startup that the
values are the shape the code assumes.

pydantic-settings, because pydantic v2 is already here and this is exactly what it is for:
types, defaults, validation and .env support from one declaration. The alternative was
another hand-rolled reader, which is the thing being replaced.
"""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """The server's whole configuration surface.

    Defaults match what the code assumed when the variable was absent, so declaring one
    here changes nothing on a machine that never set it.
    """

    # No env_file. The server assembles its environment first -- .env, then .env.local
    # over it, then anything explicit in the process -- and a second reader here, rooted at
    # whatever the working directory happens to be, would sometimes disagree with that and
    # sometimes not. What is checked is os.environ, which is what the call sites read.
    model_config = SettingsConfigDict(extra="ignore", case_sensitive=True)

    # --- Where state lives ---------------------------------------------------------
    AEGIS_RUNTIME_ROOT: Optional[str] = Field(
        default=None, description="Root for sessions, threads and uploaded material.")
    AEGIS_AMP_DATABASE_ROOT: Optional[str] = Field(
        default=None, description="Root of the imported AMP catalogue.")
    AEGIS_AMP_DATA_ROOT: Optional[str] = Field(default=None, description="Root of the science data.")
    AEGIS_AMP_SELECT_ROOT: Optional[str] = Field(default=None, description="Root of the amp-select package.")
    AMPILOT_CURATED_LIBRARY: Optional[str] = Field(
        default=None, description="Curated clinical library, if one is installed.")
    AMPILOT_CORPUS_ROOT: Optional[str] = Field(
        default=None, description="Root of the research corpus; defaults to data/research_corpus.")
    AEGIS_ESM2_MODEL_PATH: str = Field(default="", description="ESM-2 checkpoint, if one is installed.")
    AMPILOT_HEMOPI2_ROOT: Optional[str] = Field(
        default=None, description="HemoPI2 install; defaults to models/hemopi2.")
    AMPILOT_MACREL_BIN: Optional[str] = Field(
        default=None, description="Macrel executable; defaults to the venv's, then PATH.")

    # --- The model ------------------------------------------------------------------
    OPENAI_API_KEY: Optional[str] = Field(default=None, description="Key for the chat provider.")
    OPENAI_BASE_URL: Optional[str] = Field(default=None, description="Base URL for the chat provider.")
    AEGIS_LLM_API_KEY: Optional[str] = Field(default=None, description="Key, in the older name.")
    AEGIS_LLM_BASE_URL: Optional[str] = Field(default=None, description="Base URL, in the older name.")
    AEGIS_CHAT_MODEL: Optional[str] = Field(default=None, description="Model for ordinary chat.")
    AEGIS_REASONING_MODEL: Optional[str] = Field(default=None, description="Model for reasoning turns.")
    AEGIS_REVIEWER_MODEL: Optional[str] = Field(default=None, description="Model for claim review.")
    AEGIS_MODEL_FALLBACKS: Optional[str] = Field(default=None, description="Comma-separated fallbacks.")
    AEGIS_REVIEWER_FALLBACKS: Optional[str] = Field(default=None, description="Comma-separated reviewer fallbacks.")
    AEGIS_BRIEF_MODEL: Optional[str] = Field(
        default=None,
        description="Model for the short brief pass; falls back to AEGIS_CHAT_MODEL then "
                    "AEGIS_REASONING_MODEL. Read by model_config.brief_model and undeclared "
                    "until 2026-10-17, because it is named in a tuple the guard could not see.")
    AMPILOT_RESEARCH_MODEL: Optional[str] = Field(default=None, description="Model the studio offers first.")
    AMPILOT_ALLOWED_MODELS: Optional[str] = Field(default=None, description="Models a browser may select.")
    AMPILOT_REGISTERED_SOURCES_ONLY: Literal["0", "1"] = Field(
        default="0", description="Use only verified routes from the private model registry. "
        "Ignore the legacy primary, environment endpoints and old model list even when the registry is unavailable.")
    AMPILOT_REASONING_EFFORT: Optional[str] = Field(default=None, description="Default reasoning effort.")
    AMPILOT_REVIEW_REASONING_EFFORT: Optional[str] = Field(
        default=None, description="Effort for review turns; otherwise one step below the turn's own.")
    AMPILOT_OUTPUT_LIMIT_PARAMETER: Optional[str] = Field(
        default=None,
        description="Which field caps output length. Chosen from the provider when unset, because "
                    "the name differs between them: max_completion_tokens or max_tokens.")
    AMPILOT_AGENT_ENGINE: Optional[str] = Field(default=None, description="Which engine drives a turn.")

    # --- What a model call is allowed to cost in time --------------------------------
    # These four were read for months without being declared here. The guard in
    # tests/runtime missed them because `_timeouts` passes the variable NAME to a helper
    # instead of writing os.getenv("...") inline, so a grep for the call never saw them.
    # Declared now so `/api/settings` can show what a deployment is actually running on.
    AMPILOT_MODEL_FIRST_RESPONSE_TIMEOUT_SEC: Optional[str] = Field(
        default=None,
        description="Seconds to wait for a model's FIRST byte before giving up on the call. "
                    "Default 180 (300 at xhigh effort), capped at 600.")
    AMPILOT_MODEL_STREAM_IDLE_TIMEOUT_SEC: Optional[str] = Field(
        default=None,
        description="Seconds a started stream may go silent before it is abandoned. "
                    "Default 120, capped at 600.")
    AMPILOT_MODEL_REQUEST_TIMEOUT_SEC: Optional[str] = Field(
        default=None,
        description="Seconds one model call may take end to end. Default 480, capped at 900.")
    # --- A second provider -----------------------------------------------------------
    # AMPILOT_ENDPOINT_<NAME>_BASE_URL and AMPILOT_ENDPOINT_<NAME>_API_KEY define an
    # alternative endpoint, and an allowed model written `gpt-5-mini@<name>` is sent
    # there. <NAME> is the deployment's own word, so there is no field to declare here
    # and this comment is where it is documented.
    #
    # It exists because a fallback across MODELS is not a fallback when they share one
    # provider's pool: measured 2026-10-17, three models on the configured relay all
    # returned "Upstream model ... in group default is overloaded" within seconds. Both
    # halves must be set or the endpoint is ignored -- a request carrying another
    # provider's key is a credential leak, not a fallback.
    AMPILOT_MEASURE_FOREST_JOBS: Optional[str] = Field(
        default=None,
        description="Forest parallelism for an EXPLORATORY measurement pass only. Default 1, "
                    "and any reported number must come from 1: treatment D refits to a 2e-3 "
                    "tolerance, so parallelism moves its log score by about 0.007 -- the size "
                    "of the differences the comparison reports.")
    AMPILOT_MODEL_HEDGE_AFTER_SEC: Optional[str] = Field(
        default=None,
        description="Seconds without a first byte before a SECOND request is started beside "
                    "the first, the earlier answer winning. Default 60, just above the measured "
                    "p95; 0 disables it. See tools/measure_turn_latency.py --stalls.")
    AMPILOT_MODEL_SATURATION_MEMORY_SEC: Optional[str] = Field(
        default=None,
        description="How long a model family that answered HTTP 429 is skipped before being "
                    "asked again. Default 90. Saturation lasts minutes on this relay, so "
                    "without it every call in a turn pays ~22 s to rediscover it.")
    AMPILOT_MODEL_HEDGES_PER_TURN: Optional[str] = Field(
        default=None,
        description="The most second requests one turn may add in total, so a cluster of "
                    "stalls cannot double a turn's traffic against an already-saturated "
                    "relay. Default 4, against a 32-call turn limit.")
    AMPILOT_MODEL_SATURATION_PAUSE_SEC: Optional[str] = Field(
        default=None,
        description="Seconds to wait before re-asking a relay that answered HTTP 429, when no "
                    "other model is allowed to be asked instead. Default 5.")
    AEGIS_ALLOW_LEGACY_MODEL_ALIASES: str = Field(
        default="0", description="1 keeps retired model names working.")

    # --- Serving and access ----------------------------------------------------------
    AMPILOT_AUTH_MODE: Optional[str] = Field(
        default=None, description="guest uses browser-local history; required uses invited accounts; local trusts only this machine.")
    AMPILOT_PUBLIC_ORIGIN: Optional[str] = Field(default=None, description="Origin the tunnel serves.")
    AMPILOT_ALLOWED_HOSTS: Optional[str] = Field(default=None, description="Hosts the server answers for.")
    AEGIS_LOG_LEVEL: str = Field(default="INFO", description="Logging level.")
    # server.py reads these three and is the one module outside backend/ and packages/, so
    # the scan below used to miss them and PORT=abc crashed on int() after the process had
    # already started. README's "nothing here goes out of date" said otherwise.
    HOST: str = Field(default="127.0.0.1", description="Interface the server binds.")
    PORT: int = Field(default=8000, ge=1, le=65535, description="First port tried.")
    PORT_SCAN_LIMIT: int = Field(
        default=50, ge=1, le=1000, description="How many consecutive ports to try before giving up.")

    # --- Budgets, which are numbers and have to be ------------------------------------
    AMPILOT_RESEARCH_WORKERS: int = Field(
        default=2, ge=1, le=32,
        description="Turns that may run at once, server-wide. Generation and evaluation are "
                    "serialised separately, so this bounds waiting on the model.")
    AMPILOT_DAILY_TURNS: int = Field(default=0, ge=0, description="Turns per account per UTC day; 0 is no cap.")
    AMPILOT_DAILY_MODEL_REQUESTS: int = Field(default=0, ge=0, description="Model requests per day; 0 is no cap.")
    AMPILOT_GENERATION_SOFT_DEADLINE_SEC: Optional[int] = Field(
        default=None, ge=1, description="When a generation starts reporting that it is slow.")
    AEGIS_CANDIDATE_RAW_MAX: Optional[int] = Field(
        default=None, ge=1, description="Ceiling on raw candidates kept from one run.")
    AEGIS_LITERATURE_TIMEOUT: Optional[float] = Field(default=None, gt=0, description="Literature call timeout.")
    AEGIS_LITERATURE_CACHE_TTL: Optional[int] = Field(default=None, ge=0, description="Literature cache seconds.")
    AMPILOT_REVIEW_TIMEOUT_SEC: Optional[float] = Field(
        default=None, gt=0, description="Claim-review call timeout.")
    AMPILOT_HEMOPI2_TIMEOUT_SEC: int = Field(default=900, ge=1, description="HemoPI2 subprocess timeout.")

    # --- The generator ----------------------------------------------------------------
    AEGIS_TC_SRF_ENABLED: Optional[str] = Field(default=None, description="1 runs TC-SRF-AMP.")
    AEGIS_FLOW_MATCHING_ENABLED: Optional[str] = Field(default=None, description="1 enables flow matching.")
    AEGIS_TC_SRF_CHECKPOINT: Optional[str] = Field(default=None, description="Checkpoint path.")
    AEGIS_TC_SRF_PYTHON: Optional[str] = Field(default=None, description="Interpreter for the generator.")
    AMPILOT_HEMOPI2_PYTHON: str = Field(default="", description="Interpreter for HemoPI2, which has its own.")
    AEGIS_ESM2_ENABLED: Optional[str] = Field(default=None, description="1 allows the ESM-2 fallback.")
    AEGIS_ENABLE_ESM2_DOSSIER: str = Field(
        default="1", description="0 leaves ESM-2 evidence out of a candidate dossier.")
    AEGIS_TC_SRF_WORKDIR: Optional[str] = Field(default=None, description="Working directory.")
    AEGIS_TC_SRF_CPU: Optional[str] = Field(default=None, description="1 forces CPU.")
    AEGIS_TC_SRF_SEED: Optional[int] = Field(default=None, description="Seed, for a reproducible batch.")
    AEGIS_TC_SRF_TIMEOUT_SEC: Optional[int] = Field(default=None, ge=1, description="Generator timeout.")
    AEGIS_TC_SRF_GUIDANCE_SCALE: Optional[float] = Field(default=None, description="Guidance scale.")
    AEGIS_TC_SRF_FALLBACK_ESM_COUNT: Optional[int] = Field(default=None, ge=0, description="ESM fallback count.")

    # --- Literature and outside services ----------------------------------------------
    AMPILOT_ONLINE_RESEARCH: Optional[str] = Field(
        default=None, description="0 disables every outbound literature call.")
    AMPILOT_REFERENCE_ONLINE: str = Field(
        default="1", description="0, false or no stops reference lookups from going out.")
    AMPILOT_EMBEDDING_BASE_URL: Optional[str] = Field(
        default=None, description="Embedding provider; the semantic corpus is off without it.")
    AMPILOT_EMBEDDING_API_KEY: Optional[str] = Field(default=None, description="Key for the embedding provider.")
    NCBI_API_KEY: Optional[str] = Field(default=None, description="NCBI key, which raises the rate limit.")
    NCBI_EMAIL: Optional[str] = Field(default=None, description="Contact address NCBI asks for.")
    NCBI_TOOL: Optional[str] = Field(default=None, description="Tool name sent to NCBI.")
    AEGIS_NCBI_EMAIL: Optional[str] = Field(default=None, description="Contact address, in the older name.")
    AMPILOT_CODEX_BIN: Optional[str] = Field(default=None, description="Path to the Codex CLI, if used.")

    # --- Telemetry --------------------------------------------------------------------
    OTEL_EXPORTER_OTLP_ENDPOINT: Optional[str] = Field(
        default=None, description="Where spans go. Unset means they are created and dropped.")
    OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT: Optional[str] = Field(
        default=None,
        description="1 puts prompt and completion text into spans. Off by default: those are "
                    "unpublished peptide designs.")

    @field_validator("AEGIS_LOG_LEVEL")
    @classmethod
    def _a_real_level(cls, value: str) -> str:
        allowed = {"CRITICAL", "ERROR", "WARNING", "INFO", "DEBUG", "NOTSET"}
        if value.upper() not in allowed:
            raise ValueError(f"must be one of {', '.join(sorted(allowed))}")
        return value.upper()


class OnlyWhatItIsGiven(Settings):
    """The same declaration, reading nothing but the values handed to it.

    A plain Settings() consults os.environ no matter what is passed to it -- init values win
    where they overlap, but everything else still comes from the process. That is right at
    startup and wrong for asking what some *other* environment would do, which would
    otherwise be answered partly by the machine asking. settings_customise_sources is
    pydantic-settings' own hook for choosing the sources; here there is one.
    """

    @classmethod
    def settings_customise_sources(cls, settings_cls, init_settings, env_settings,
                                   dotenv_settings, file_secret_settings):
        return (init_settings,)


class ConfigurationIsWrong(RuntimeError):
    """A variable is set to something the code cannot use.

    Raised at startup rather than where the value is finally read: a timeout that is not a
    number should stop the server in the first second, not eleven minutes into a generation
    the researcher is waiting on.
    """


def check(environ=None) -> Settings:
    """Validate the environment and return it. Called once, at startup.

    With no argument this reads os.environ, which is the startup case. Given a mapping it
    validates that mapping alone and consults nothing else, so a caller can ask what a
    particular environment would do without the machine's own leaking into the answer.
    """
    from pydantic import ValidationError
    try:
        return Settings() if environ is None else OnlyWhatItIsGiven(**dict(environ))
    except ValidationError as invalid:
        lines = [f"  {'.'.join(str(p) for p in error['loc'])}: {error['msg']}"
                 for error in invalid.errors()]
        raise ConfigurationIsWrong(
            "The environment has " + str(len(lines)) + " value(s) this server cannot use:\n"
            + "\n".join(lines)
            + "\n\nEvery variable AMPilot reads is declared in backend/runtime/settings.py "
              "with its type and what it does.") from invalid


def documented() -> list[tuple[str, str, str]]:
    """Name, type and description of every variable, for the README and for --help."""
    rows = []
    for name, field in Settings.model_fields.items():
        annotation = getattr(field.annotation, "__name__", str(field.annotation))
        rows.append((name, annotation, field.description or ""))
    return sorted(rows)
