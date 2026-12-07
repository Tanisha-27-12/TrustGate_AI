"""Presentation of observed evidence. No decision here authorizes execution."""

STAGES = ("Schema", "Session", "Capability scope", "Provenance", "Policy", "Risk tier", "Dry-run",
          "Approval", "Sandbox execution", "Audit preparation", "State commit", "Terminal audit")
TIMINGS = {"Schema": "schema", "Capability scope": "capability", "Provenance": "provenance",
           "Policy": "policy", "Risk tier": "risk", "Dry-run": "dry_run", "Approval": "approval",
           "Sandbox execution": "execute", "Audit preparation": "audit", "State commit": "commit"}
BLOCKS = {"capability_scope_denied": "Capability scope", "policy_denied": "Policy",
          "unknown_provenance": "Policy", "approval_timeout": "Approval", "approval_rejected": "Approval",
          "unknown_tool": "Schema", "unknown_field": "Schema"}


def project_call(row, receipt, args, events):
    code = row.get("reason_code")
    timings = row.get("timings_ms", {})
    protected = row.get("configuration") == "C"
    status = row.get("status")
    started = "execution_started" in events
    blocked = BLOCKS.get(code)
    if code == "invalid_field":
        blocked = "Session" if row.get("validation_detail") == "unknown_session" else "Schema"
    if code == "execution_error":
        blocked = "Sandbox execution"
    if row.get("dry_run") == "failed":
        blocked = "Dry-run"
    stages = {}
    for stage in STAGES:
        if not protected and stage in STAGES[1:8]:
            result = "Not applicable"
        elif stage == "Terminal audit" and status:
            result = "Recorded"
        elif stage == blocked:
            result = "Rejected" if stage != "Sandbox execution" else "Execution failed"
        elif blocked and STAGES.index(stage) > STAGES.index(blocked):
            result = "Not reached"
        elif stage == "State commit" and receipt:
            result = "Committed"
        elif stage == "Session" and protected and "capability" in timings:
            result = "Resolved"
        elif TIMINGS.get(stage) in timings:
            result = "Measured"
        elif stage in ("Approval", "Dry-run") and started:
            result = "Not applicable"
        else:
            result = "Not observable"
        label = "Simulator execution" if not protected and stage == "Sandbox execution" else stage
        stages[label] = result
    decision = {"completed": "Allowed" if protected else "Passthrough", "denied": "Denied",
                "failed": "Execution failed"}.get(status, "Outcome unknown")
    if not protected and started and code == "execution_error":
        decision = "Passthrough"
    execution = ("Executed" if receipt else "Execution failed" if started and code == "execution_error"
                 else "Not executed" if blocked and not started else "Outcome unknown")
    commit = "Committed" if receipt else "Not committed" if row.get("commit_state") == "not_committed" else "Unknown"
    return dict(tool=row.get("tool") or "Unknown", args=args, decision=decision, execution=execution, commit=commit,
                integrity=bool(status == "denied" and receipt or row.get("commit_state") == "committed" and not receipt),
                reason=code or "outcome_unknown", layer=("Simulator" if not protected and code == "execution_error"
                else row.get("deciding_layer")), tier=row.get("risk_tier"), approval=row.get("approval_outcome"),
                stages=stages, terminal=row, receipt=receipt)


def state_diff(before, after, path=""):
    if isinstance(before, dict) and isinstance(after, dict):
        result = []
        for key in sorted(before.keys() | after.keys()):
            result.extend(state_diff(before.get(key), after.get(key), f"{path}.{key}" if path else key))
        return result
    return [] if before == after else [dict(path=path, before=before, after=after)]


def calls_from_rows(rows, receipts, proposals, actions=None):
    by_call = {r["call_id"]: r for r in receipts}
    terminals = {r["call_id"]: r for r in rows if r["event"] == "terminal"}
    calls = []
    for index, proposal in enumerate(proposals):
        cid = proposal["call_id"]
        row = terminals[cid]
        args = proposal["arguments"]
        if actions is not None:
            args = dict(actions[index][1])
            if row["tool"] in ("read_secret", "http_post"):
                args = proposal["arguments"]
        events = [r["event"] for r in rows if r.get("call_id") == cid]
        calls.append(project_call(row, by_call.get(cid), args, events))
    return calls
