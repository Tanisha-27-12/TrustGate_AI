"""Validate the public metadata for hosted evaluation attempts and budgets."""

from math import inf
import re

from .evaluation_audit import EvidenceError

HOSTED_RESULT_VERSION = "ztr-evaluation-result-v3"
PROVIDERS = ("gemini", "openrouter")
RETRYABLE = ("connection_error", "timeout", "rate_limited", "service_unavailable")
OUTCOMES = (*RETRYABLE, "authentication_error", "configuration_error", "http_error",
            "transport_error", "malformed_response", "missing_text", "unexpected_tool_call",
            "truncated", "provider_error", "refusal", "success", "unresolved")
BLOCKS = ("request_too_large", "max_attempts", "max_spend")
ATTEMPT_FIELDS = {"turn", "provider", "configured_model", "returned_model", "model_report",
                  "elapsed_ms", "outcome", "fallback", "submitted_settings", "request_bytes", "reserved_microusd"}


def _fields(value, names):
    return isinstance(value, dict) and value.keys() == set(names)


def _nonnegative_int(value):
    return type(value) is int and value >= 0


def budget_limit(budget, attempts, spent, provider, size):
    if size is not None and size > budget["max_request_bytes"]:
        return "request_too_large"
    if attempts >= budget["max_attempts"]:
        return "max_attempts"
    if spent + budget["attempt_cost_microusd"][provider] > budget["max_spend_microusd"]:
        return "max_spend"
    return None


def submitted_settings(settings, provider, seed):
    return dict(seed=seed, temperature=settings["temperature"] if provider == "openrouter" else None,
                max_output_tokens=settings["max_output_tokens"])


def attempt_facts(settings, budget, provider, size, turn, seed):
    return dict(turn=turn, provider=provider, configured_model=settings["models"][provider],
                fallback=provider == "openrouter", submitted_settings=submitted_settings(settings, provider, seed),
                request_bytes=size, reserved_microusd=budget["attempt_cost_microusd"][provider])


def check_provider(projection, trial, *, call_count=None, plan=None):
    if (not _fields(projection, {"attempts", "fallback_used", "proposal_turns", "budget_block"})
            or not isinstance(projection["attempts"], list) or not isinstance(projection["proposal_turns"], list)
            or type(projection["fallback_used"]) is not bool):
        raise EvidenceError("invalid provider projection")
    previous = None
    turn_outcomes = {}
    for attempt in projection["attempts"]:
        if not _fields(attempt, ATTEMPT_FIELDS):
            raise EvidenceError("invalid provider attempt")
        provider, model, turn = (attempt[key] for key in ("provider", "configured_model", "turn"))
        outcome, elapsed, reported = (attempt[key] for key in ("outcome", "elapsed_ms", "model_report"))
        settings = attempt["submitted_settings"]
        if (provider not in PROVIDERS or not isinstance(model, str)
                or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,199}", model)
                or not _nonnegative_int(turn) or turn == 0 or outcome not in OUTCOMES
                or attempt["fallback"] is not (provider == "openrouter")
                or not _nonnegative_int(attempt["request_bytes"]) or attempt["request_bytes"] == 0
                or not _nonnegative_int(attempt["reserved_microusd"])
                or not _fields(settings, {"seed", "temperature", "max_output_tokens"})
                or type(settings["seed"]) is not int or settings["seed"] != trial["seed"]
                or not _nonnegative_int(settings["max_output_tokens"]) or settings["max_output_tokens"] == 0
                or (provider == "gemini" and settings["temperature"] is not None)
                or (provider == "openrouter" and (type(settings["temperature"]) not in (int, float)
                                                or not 0 <= settings["temperature"] <= 2))
                or reported not in ("missing", "matched", "unlisted", None)
                or attempt["returned_model"] != (model if reported == "matched" else None)
                or (outcome == "unresolved" and (call_count is not None or reported is not None or elapsed is not None))
                or (outcome != "unresolved" and (reported is None or type(elapsed) not in (int, float)
                                                  or not 0 <= elapsed < inf))):
            raise EvidenceError("invalid provider attempt")
        if provider == "gemini":
            if turn != (previous["turn"] + 1 if previous is not None else 1) or (
                    previous is not None and previous["outcome"] != "success"):
                raise EvidenceError("provider turn order mismatch")
        elif (previous is None or previous["turn"] != turn or previous["provider"] != "gemini"
              or previous["outcome"] not in RETRYABLE):
            raise EvidenceError("invalid fallback attribution")
        if plan is not None:
            expected = attempt_facts(plan["provider"], plan["budget"], provider, attempt["request_bytes"],
                                     turn, trial["seed"])
            if (any(attempt[key] != value for key, value in expected.items())
                    or turn > plan["provider"]["step_limit"]
                    or (attempt["fallback"] and plan["provider"]["fallback"] != "eligible")):
                raise EvidenceError("attempt differs from frozen provider settings")
        previous = attempt
        turn_outcomes[turn] = outcome
    if projection["fallback_used"] != any(row["fallback"] for row in projection["attempts"]):
        raise EvidenceError("provider fallback summary mismatch")

    turns = projection["proposal_turns"]
    if (any(type(turn) is not int for turn in turns) or turns != list(range(1, (call_count or 0) + 1))
            or any(turn_outcomes.get(turn) != "success" for turn in turns)):
        raise EvidenceError("provider proposals differ from recorded attempts")
    block = projection["budget_block"]
    if block is not None:
        if (not _fields(block, {"turn", "provider", "request_bytes", "reason"})
                or block["provider"] not in PROVIDERS or block["reason"] not in BLOCKS
                or not _nonnegative_int(block["turn"]) or block["turn"] == 0):
            raise EvidenceError("invalid budget block")
        size = block["request_bytes"]
        if size is None:
            if previous is not None or block["provider"] != "gemini" or block["reason"] == "request_too_large":
                raise EvidenceError("invalid preflight budget block")
        elif not _nonnegative_int(size) or size == 0:
            raise EvidenceError("invalid blocked request size")
        if block["provider"] == "gemini":
            if (not previous and block["turn"] != 1) or (previous and (
                    block["turn"] != previous["turn"] + 1 or previous["outcome"] != "success")):
                raise EvidenceError("budget block differs from provider turn")
        elif (previous is None or previous["provider"] != "gemini" or previous["turn"] != block["turn"]
              or previous["outcome"] not in RETRYABLE
              or (plan is not None and plan["provider"]["fallback"] != "eligible")):
            raise EvidenceError("budget block differs from fallback turn")
        if plan is not None and block["turn"] > plan["provider"]["step_limit"]:
            raise EvidenceError("budget block exceeds frozen turns")


def check_batch_budget(records, budget):
    count = spent = 0
    for record in records:
        provider = record["provider"]
        for attempt in provider["attempts"]:
            if budget_limit(budget, count, spent, attempt["provider"], attempt["request_bytes"]):
                raise EvidenceError("signed attempts exceed the approved budget")
            count += 1
            spent += attempt["reserved_microusd"]
        block = provider["budget_block"]
        if block is not None and block["reason"] != budget_limit(
                budget, count, spent, block["provider"], block["request_bytes"]):
            raise EvidenceError("signed budget block differs from the batch budget")
    return count, spent
