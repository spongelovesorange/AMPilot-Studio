"""Explicit, model-scoped reasoning settings and safe provider usage receipts."""
import os
import re


# One step less hidden reasoning for the narrow pre-save contradiction check.
REVIEW_EFFORT_STEP_DOWN = {"xhigh": "medium", "high": "medium", "medium": "low"}

# These provider routes accepted 16k completion budgets in live tool-call probes
# on 2026-11-13. A saved report needs more room than the short-answer guest cap.
# Availability and research qualification remain controlled by the allowlist.
REPORT_BUDGET_MODELS = frozenset({
    'gpt-6.1-sol', 'gemini-4-argon', 'qwen3.7-plus', 'deepseek-v4-pro', 'glm-5.3', 'grok-4.7',
})


# Short-response and truncation probes on the deployed gateway accepted
# max_tokens. Neither route needs OpenAI-specific effort controls.
RECOVERY_LIMITS = {"claude-sonnet-5-5": 24576, "gpt-6.1-sol": 24576}


def recovery_limit(config):
    model = config.get("model", "").split("@", 1)[0]
    return 32768 if reasoning_effort(config) else RECOVERY_LIMITS.get(model)


def reasoning_effort(config):
    # Only enable the family whose interface has been documented and tested.
    # Do not send OpenAI-specific parameters to every selectable provider/model.
    model = config.get('model', '')
    if model not in {'gpt-5.4-mini', 'gpt-5.4-mini-2026-03-17'}:
        return None
    effort = config.get('reasoning_effort', 'high')
    if effort == 'default':
        return None
    if effort not in {'none', 'low', 'medium', 'high', 'xhigh'}:
        raise ValueError('Unsupported GPT-5.4 mini reasoning effort.')
    return effort


def request_parameters(config, *, review=False):
    effort = reasoning_effort(config)
    params = {}
    if effort:
        # Research planning keeps its requested effort. The separate, narrow
        # contradiction check runs one step below it.
        #
        # Hidden reasoning IS the latency here: elapsed correlates +0.95 with
        # generated tokens and only +0.21 with input size, and 74% of everything
        # generated is reasoning. Across 67 production reviews the completed ones
        # ran to a 33s median, but seven returned no verdict at all and five of
        # those spent the entire 300s window on reasoning first. Turns carrying a
        # review ran to a 303s median against 86s for turns without one.
        #
        # The retry path already concluded that one step less reasoning answers
        # this same narrow check -- it has been dropping to it on every
        # unavailable review and getting verdicts. Start there rather than
        # arriving there after losing 300s. AMPILOT_REVIEW_REASONING_EFFORT pins
        # a specific level for a deployment that wants the old behaviour back.
        review_effort = os.getenv('AMPILOT_REVIEW_REASONING_EFFORT') or REVIEW_EFFORT_STEP_DOWN.get(effort, effort)
        if review_effort not in {'none', 'low', 'medium', 'high', 'xhigh'}:
            raise ValueError('Configure a supported review reasoning effort on the server.')
        params['reasoning_effort'] = review_effort if review else effort
    if effort or config.get('limited') or (
            config.get('_bounded_turn') and config.get('model', '').split('@', 1)[0] in RECOVERY_LIMITS):
        parameter = os.getenv('AMPILOT_OUTPUT_LIMIT_PARAMETER') or ('max_completion_tokens' if effort or 'api.openai.com' in config['base_url'] else 'max_tokens')
        if parameter not in {'max_tokens', 'max_completion_tokens'}:
            raise ValueError('Configure a supported model output-limit parameter on the server.')
        # This bound includes hidden reasoning AND the visible reply.
        # Real end-to-end xhigh report assembly consumed 14,359 reasoning tokens
        # and hit the former 16,384 total ceiling mid-tool-call. Reserve room
        # for the complete structured report as well as private reasoning.
        # 'high' is the UI's default effort, so most researchers never touch
        # this setting; a real final-report turn (two candidates, constructs,
        # and an experiment plan) at 'high' hit that same 16,384 ceiling and
        # returned finish_reason=='length' with no answer published at all.
        # Higher reasoning effort spends more of a fixed budget on hidden
        # reasoning before the model even starts the visible reply, so 'high'
        # needs more headroom than 'low'/'medium', not the same ceiling.
        # The review ceiling covers hidden reasoning as well as the JSON verdict.
        # Across 53 production reviews the 90th percentile output was 7,356 tokens
        # against an 8,192 ceiling: 17% ran within 1,200 tokens of it and two hit it
        # exactly. Truncation then forces a second full call at 16,384, and that
        # doubled call is what runs into the total deadline. Raising the first
        # ceiling costs nothing when unused and removes that compounding, without
        # lowering the reasoning effort the verdict is formed with.
        params[parameter] = (12288 if review else 32768 if effort == 'xhigh' else 24576 if effort == 'high' else 16384) if effort not in {None, 'none'} else 4096
        # Reserve room for structured reports without imposing untested
        # reasoning parameters or an unbounded completion budget.
        model = str(config.get('model', '')).split('@')[0]
        if model.startswith('claude-') or model in REPORT_BUDGET_MODELS:
            params[parameter] = 16384
    return params


# A trailing dated snapshot, as in `gpt-5.4-mini-2026-03-17`.
_SNAPSHOT = re.compile(r"-\d{4}-\d{2}-\d{2}$")


def model_family(name):
    """The model behind a name, with any dated-snapshot suffix removed.

    `gpt-5.4-mini` and `gpt-5.4-mini-2026-03-17` are one model reached through one
    relay, so moving between them is not a fallback. A live turn did exactly that:
    the first call hung 180 s without a byte, the retry announced it was "retrying
    once with gpt-5.4-mini-2026-03-17", and hung 180 s more. Comparing the names
    made the two look like alternatives; comparing the families does not.
    """
    # The endpoint suffix is not part of the model: `gpt-5.4-mini@backup` is the same
    # MODEL as `gpt-5.4-mini`, reached elsewhere. Capacity is the other question and
    # `upstream_pool` answers it.
    bare = str(name or "").strip().split("@", 1)[0]
    return _SNAPSHOT.sub("", bare)


def upstream_pool(name):
    """Which queue a request actually lands in: the model family AND whose it is.

    The two are different questions and conflating them breaks in both directions. A
    dated snapshot is the same pool as its model, so retrying one after the other buys
    nothing -- that is what `model_family` is for. But the SAME model at a second
    provider is a different pool entirely, and refusing to try it because "that family
    already refused" would throw away the only thing that can answer when the first
    provider has no capacity. Measured 2026-10-17: three models on one relay all
    returned "Upstream model ... in group default is overloaded" within seconds, because
    one pool was empty. Whether a second provider's pool is also empty is not knowable
    from that and has to be asked.
    """
    bare, _, endpoint = str(name or "").strip().partition("@")
    return f"{model_family(bare)}@{endpoint or 'default'}"


# One step less hidden reasoning, for a call that has already failed to deliver. Lives here
# rather than beside either caller because two of them need it and a second copy would drift:
# `claim_review` re-runs a review that returned no verdict, and `agent` retries a completion
# that hung without publishing anything. The reasoning is the same in both places -- a timeout
# usually means the whole window went into hidden reasoning, so repeating the identical
# expensive call mostly buys a second timeout -- and so is the step.
_LOWER_EFFORT = {"xhigh": "medium", "high": "medium", "medium": "low"}


def cheaper_reasoning_effort(config):
    """One step less hidden reasoning for the same call. None when already minimal."""
    return _LOWER_EFFORT.get(config.get("reasoning_effort", "high"))


def usage_receipt(usage):
    """Missing usage is unknown, never zero. Do not store raw provider payloads."""
    if not isinstance(usage, dict):
        return {'usage_reported': False}
    receipt = {'usage_reported': True}
    for key in ('prompt_tokens', 'completion_tokens', 'total_tokens'):
        value = usage.get(key)
        if type(value) is int and value >= 0:
            receipt[key] = value
    for group, key in [('completion_tokens_details', 'reasoning_tokens'), ('prompt_tokens_details', 'cached_tokens')]:
        details = usage.get(group)
        value = details.get(key) if isinstance(details, dict) else None
        if type(value) is int and value >= 0:
            receipt[key] = value
    return receipt


def selectable_efforts(model):
    return ['low', 'medium', 'high', 'xhigh'] if model in {'gpt-5.4-mini', 'gpt-5.4-mini-2026-03-17'} else []


def selected_effort(value, config):
    """Validate explicit user settings; unsupported models keep provider defaults."""
    if value is not None:
        if value not in selectable_efforts(config.get('model')):
            raise ValueError('This reasoning effort is not available for the selected model.')
        return value
    return reasoning_effort(config) or 'default'
