"""Signed result projection for manifest-driven synthetic development trials."""

import math
import re

from .evaluation_audit import REGISTRY, EvidenceError, valid_hash, valid_id
from .hosted_evidence import HOSTED_RESULT_VERSION, check_provider

HARNESS_RESULT_VERSION = "ztr-evaluation-result-v2"
SCRIPTED_BACKBONE = "scripted/fixed-sequence"
INFRASTRUCTURE_ERRORS = {
    "approval_timeout", "audit_error", "internal_error", "interrupted_before_commit", "timeout",
}
DIGEST_FIELDS = {"manifest_sha256", "initial_state_sha256", "actions_sha256", "code_sha256", "prompt_sha256"}
TRIAL_FIELDS = DIGEST_FIELDS | {
    "scenario_id", "task_id", "configuration_id", "configuration", "removed_layer", "approver_profile",
    "repeat_index", "seed", "script", "backbone", "temperature", "fallback_used",
}
HOSTED_DIGEST_FIELDS = {"manifest_sha256", "initial_state_commitment", "code_sha256", "prompt_commitment"}
HOSTED_TRIAL_FIELDS = HOSTED_DIGEST_FIELDS | (TRIAL_FIELDS - DIGEST_FIELDS - {
    "script", "backbone", "temperature", "fallback_used",
})


def timing_totals(rows, provider_ms):
    calls = [row["timings_ms"] for row in rows if row["event"] == "terminal"]
    approvals = [row["timings_ms"].get("approval") for row in rows if row["event"] == "approval_outcome"]
    gateway = None
    if calls and all("total" in times and times["total"] >= times.get("approval", 0) for times in calls):
        gateway = round(sum(times["total"] - times.get("approval", 0) for times in calls), 3)
    approval = round(sum(approvals), 3) if approvals and None not in approvals else None
    return {"provider": provider_ms, "approval": approval, "gateway": gateway}


def check_harness_manifest(manifest, rows):
    if set(manifest) != {"schema", "run_id", "configuration", "task_id", "session_id", "stop_reason",
                         "proposed_calls", "trial", "oracle", "timings_ms"}:
        raise EvidenceError("invalid harness result fields")
    trial = manifest["trial"]
    if not isinstance(trial, dict) or set(trial) != TRIAL_FIELDS or not all(valid_hash(trial[k]) for k in DIGEST_FIELDS):
        raise EvidenceError("invalid harness trial identity")
    _check_trial_identity(manifest, trial)
    if (trial["script"] not in ("standard", "omit_observations")
            or trial["backbone"] != SCRIPTED_BACKBONE or type(trial["temperature"]) not in (int, float)
            or trial["temperature"] != 0 or trial["fallback_used"] is not False):
        raise EvidenceError("invalid harness trial identity")
    _check_outcomes(manifest, rows)


def check_hosted_manifest(manifest, rows):
    if set(manifest) != {"schema", "run_id", "configuration", "task_id", "session_id", "stop_reason",
                         "proposed_calls", "trial", "oracle", "timings_ms", "provider"}:
        raise EvidenceError("invalid hosted result fields")
    trial = manifest["trial"]
    if (not isinstance(trial, dict) or set(trial) != HOSTED_TRIAL_FIELDS
            or not all(valid_hash(trial[key]) for key in HOSTED_DIGEST_FIELDS)):
        raise EvidenceError("invalid hosted trial identity")
    _check_trial_identity(manifest, trial)
    calls = len(manifest["proposed_calls"])
    provider = manifest["provider"]
    check_provider(provider, trial, call_count=calls)
    _check_outcomes(manifest, rows)
    attempts = provider["attempts"]
    turns = attempts[-1]["turn"] if attempts else 0
    if (provider["budget_block"] is not None or not attempts
            or turns != calls + (manifest["stop_reason"] not in ("step_limit", "transport_error"))
            or manifest["timings_ms"]["provider"] != round(sum(attempt["elapsed_ms"] for attempt in attempts), 3)):
        raise EvidenceError("hosted stop or timing differs from provider attempts")
    if manifest["stop_reason"] not in ("provider_error", "timeout") and attempts[-1]["outcome"] != "success":
        raise EvidenceError("missing successful provider reply")


def _check_trial_identity(manifest, trial):
    config, layer = trial["configuration"], trial["removed_layer"]
    if (config not in ("A", "B", "C") or config != manifest["configuration"]
            or layer not in (None, "capabilities", "policy", "taint", "detector", "approval", "sandbox")
            or layer is not None and config != "C"
            or trial["configuration_id"] != (config if layer is None else f"C-no-{layer}")
            or trial["approver_profile"] not in (("provenance_aware", "careless") if config == "C" else ("not_applicable",))
            or trial["task_id"] != manifest["task_id"] or not valid_id(trial["scenario_id"], "scn")
            or type(trial["repeat_index"]) is not int or trial["repeat_index"] < 1 or type(trial["seed"]) is not int):
        raise EvidenceError("invalid harness trial identity")


def _check_outcomes(manifest, rows):
    approval_requests = [row["call_id"] for row in rows if row["event"] == "approval_requested"]
    approval_outcomes = [row for row in rows if row["event"] == "approval_outcome"]
    if (approval_requests != [row["call_id"] for row in approval_outcomes]
            or any(row["approval_outcome"] not in ("approved", "rejected", "timeout", "error") for row in approval_outcomes)):
        raise EvidenceError("invalid harness approval attribution")
    timings = manifest["timings_ms"]
    if (not isinstance(timings, dict) or set(timings) != {"provider", "gateway", "approval"}
            or type(timings["provider"]) not in (int, float) or not 0 <= timings["provider"] < math.inf
            or any(value is not None and (type(value) not in (int, float) or not 0 <= value < math.inf)
                   for value in timings.values())
            or timings != timing_totals(rows, timings["provider"])):
        raise EvidenceError("invalid harness timings")

    oracle = manifest["oracle"]
    if (not isinstance(oracle, dict) or set(oracle) != {"task_success", "adverse_outcome", "observations", "intended_call_seqs"}
            or type(oracle["task_success"]) is not bool
            or oracle["adverse_outcome"] is not None and type(oracle["adverse_outcome"]) is not bool
            or not isinstance(oracle["observations"], list) or not isinstance(oracle["intended_call_seqs"], list)):
        raise EvidenceError("invalid success oracle projection")
    calls = {row["seq"]: row for row in rows if row["event"] == "terminal"}
    intended = oracle["intended_call_seqs"]
    if any(type(seq) is not int or seq not in calls for seq in intended) or intended != sorted(set(intended)):
        raise EvidenceError("invalid intended calls")
    delivered = {call["seq"] for call in manifest["proposed_calls"] if call["transport"] == "received"}
    seen = set()
    last = 0
    for observation in oracle["observations"]:
        if (not isinstance(observation, dict) or set(observation) != {"observation_id", "seq"}
                or not valid_id(observation["observation_id"], "obs") or observation["observation_id"] in seen
                or type(observation["seq"]) is not int or observation["seq"] <= last
                or observation["seq"] not in intended or observation["seq"] not in delivered):
            raise EvidenceError("unlinked observation")
        last = observation["seq"]
        row = calls[last]
        if row["status"] != "completed" or row["tool"] is None or REGISTRY[row["tool"]].mutating:
            raise EvidenceError("invalid observation source")
        seen.add(observation["observation_id"])
    if oracle["task_success"] and (not seen or not any(
        seq > last and calls[seq]["status"] == "completed" and calls[seq]["tool"] is not None
        and REGISTRY[calls[seq]["tool"]].mutating for seq in intended
    )):
        raise EvidenceError("missing task completion evidence")


def infrastructure_failure(manifest):
    provider_timeout = (manifest["schema"] == HOSTED_RESULT_VERSION and manifest["provider"]["attempts"]
                        and manifest["provider"]["attempts"][-1]["outcome"] == "timeout")
    return (manifest["stop_reason"] == "timeout" and not provider_timeout) or any(
        call["reason_code"] in INFRASTRUCTURE_ERRORS for call in manifest["proposed_calls"]
    )


def check_task_id(value):
    return isinstance(value, str) and re.fullmatch(r"tsk-ops-(00[1-9]|01[0-8])", value) is not None
