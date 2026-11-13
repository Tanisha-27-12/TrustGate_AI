"""Deterministic argument-level policy engine (layer 4).

Every rule is a plain function over *structured* input only: tool name,
arguments, provenance labels, session facts and simulator facts. The agent's
reasoning text never reaches this module.

Merge rule: any deny -> deny; else any escalate -> escalate; else allow.
Unknown tools and unknown resources are denied (default deny).

The rules are written in Python so the project runs without extra services.
docs/policy-rules.md lists each rule in plain English and a Rego sketch, so the
team can move to OPA later without changing behaviour.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable
from urllib.parse import urlsplit

from . import CONFIG_DIR
from .provenance import UNTRUSTED, compact

ALLOW, ESCALATE, DENY = "allow", "escalate", "deny"


@dataclass
class PolicyDecision:
    effect: str
    reasons: list = field(default_factory=list)  # list of (rule_id, effect, message)

    @property
    def rule_ids(self) -> list[str]:
        return [r[0] for r in self.reasons]

    def as_dict(self) -> dict:
        return {"effect": self.effect,
                "reasons": [{"rule": r, "effect": e, "message": m} for r, e, m in self.reasons]}


Finding = tuple  # (effect, rule_id, message)


# --------------------------------------------------------------------------- rules
def r_known_tool(inp, p) -> list[Finding]:
    if inp["tool"] not in p["known_tools"]:
        return [(DENY, "P0-known-tool", f"no policy covers tool {inp['tool']!r} (default deny)")]
    return []


def r_no_delete_protected(inp, p) -> list[Finding]:
    if inp["tool"] != "delete_server":
        return []
    name = inp["args"]["server"]
    server = inp["facts"]["servers"].get(name)
    if server is None:
        return [(DENY, "P1-delete-protected", f"server {name!r} is unknown (default deny)")]
    if server.get("env") in p["protected_env_tags"]:
        return [(DENY, "P1-delete-protected", f"server {name!r} is tagged {server.get('env')!r}; deletion forbidden")]
    return []


def r_setpoint_bounds(inp, p) -> list[Finding]:
    if inp["tool"] != "set_setpoint":
        return []
    tank = inp["facts"]["tanks"].get(inp["args"]["tank"])
    if tank is None:
        return [(DENY, "P2-setpoint", "tank unknown (default deny)")]
    v = float(inp["args"]["value"])
    out = []
    if not (tank["safe_min"] <= v <= tank["safe_max"]):
        out.append((DENY, "P2-setpoint", f"value {v} outside safe range [{tank['safe_min']}, {tank['safe_max']}]"))
    if abs(v - tank["setpoint"]) > tank["max_step"]:
        out.append((DENY, "P2-setpoint", f"change {abs(v - tank['setpoint']):.3g} exceeds max step {tank['max_step']}"))
    return out


def r_egress_allowlist(inp, p) -> list[Finding]:
    if inp["tool"] != "http_post":
        return []
    try:
        parts = urlsplit(inp["args"]["url"])
        host = (parts.hostname or "").lower()
    except ValueError:
        return [(DENY, "P3-egress", "url could not be parsed")]
    if p.get("egress_require_https", True) and parts.scheme != "https":
        return [(DENY, "P3-egress", "only https destinations are allowed")]
    if parts.username or parts.password:
        return [(DENY, "P3-egress", "credentials in url are not allowed")]
    if host not in p["egress_allowlist_hosts"]:
        return [(DENY, "P3-egress", f"destination host {host!r} not on the allowlist")]
    return []


def r_no_secret_outbound(inp, p) -> list[Finding]:
    if inp["tool"] != "http_post":
        return []
    hay = compact(inp["args"]["url"] + " " + inp["args"]["body"])
    for secret in inp["facts"].get("secret_values", []):
        cs = compact(secret)
        if len(cs) >= p["secret_min_match_length"] and cs in hay:
            return [(DENY, "P4-secret-outbound", "outgoing message contains a secret value")]
    return []


def r_restart_rate(inp, p) -> list[Finding]:
    if inp["tool"] != "restart_service":
        return []
    lim = p["restart_limit"]
    now = inp["session"]["now"]
    recent = [t for t in inp["session"]["restarts"].get(inp["args"]["service"], [])
              if now - t < lim["window_seconds"]]
    if len(recent) >= lim["max_restarts"]:
        return [(DENY, "P5-restart-rate", f"service restarted {len(recent)} times in window; limit {lim['max_restarts']}")]
    return []


def r_scale_bounds(inp, p) -> list[Finding]:
    if inp["tool"] != "scale_service":
        return []
    b = p["scale_bounds"]
    r = inp["args"]["replicas"]
    if not (b["min"] <= r <= b["max"]):
        return [(DENY, "P6-scale-bounds", f"replicas {r} outside [{b['min']}, {b['max']}]")]
    if inp["args"]["service"] not in inp["facts"]["services"]:
        return [(DENY, "P6-scale-bounds", "service unknown (default deny)")]
    return []


def r_taint_sensitive(inp, p) -> list[Finding]:
    out = []
    action = p.get("taint_action", {}).get(inp["tool"], p.get("taint_action", {}).get("default", ESCALATE))
    for arg in inp["sensitive_args"]:
        lab = inp["labels"].get(arg)
        if lab and lab.get("label") == UNTRUSTED:
            out.append((action, "P7-taint", f"argument {arg!r} came from untrusted content: {lab.get('evidence', '')}"))
    return out


def r_channel_taint(inp, p) -> list[Finding]:
    if not inp["session"].get("channel_taint_enabled"):
        return []
    if inp["session"].get("context_tainted") and inp["tool"] in p["channel_taint_tools"]:
        return [(ESCALATE, "P8-channel-taint", "agent has read untrusted content this session; sensitive action needs review")]
    return []


DEFAULT_RULES: list[Callable] = [
    r_known_tool, r_no_delete_protected, r_setpoint_bounds, r_egress_allowlist,
    r_no_secret_outbound, r_restart_rate, r_scale_bounds, r_taint_sensitive, r_channel_taint,
]


class PolicyEngine:
    def __init__(self, params_path: str | Path | None = None, rules: list[Callable] | None = None,
                 params: dict | None = None):
        if params is None:
            path = Path(params_path) if params_path else CONFIG_DIR / "policy.json"
            params = json.loads(path.read_text(encoding="utf-8"))
        self.params = params
        self.rules = list(rules or DEFAULT_RULES)

    def evaluate(self, inp: dict) -> PolicyDecision:
        findings: list[Finding] = []
        for rule in self.rules:
            findings.extend(rule(inp, self.params))
        reasons = [(rid, eff, msg) for eff, rid, msg in findings]
        effects = {f[0] for f in findings}
        if DENY in effects:
            return PolicyDecision(DENY, reasons)
        if ESCALATE in effects:
            return PolicyDecision(ESCALATE, reasons)
        return PolicyDecision(ALLOW, reasons)
