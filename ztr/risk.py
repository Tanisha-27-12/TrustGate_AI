"""Risk tiering (layer 6).

low    -> run automatically (still sandboxed and audited)
medium -> sandbox dry-run first, then run, then raise an alert
high   -> sandbox dry-run, then human approval, then run

Escalation can only raise a tier, never lower it.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from . import CONFIG_DIR
from .policy import ESCALATE
from .schemas import TIERS, ToolSpec


@dataclass
class TierDecision:
    tier: str
    base: str
    reasons: list = field(default_factory=list)


def _raise(tier: str, to: str) -> str:
    return TIERS[max(TIERS.index(tier), TIERS.index(to))]


def _bump(tier: str) -> str:
    return TIERS[min(TIERS.index(tier) + 1, len(TIERS) - 1)]


class RiskTiering:
    def __init__(self, config_path: str | Path | None = None, config: dict | None = None):
        if config is None:
            path = Path(config_path) if config_path else CONFIG_DIR / "tiers.json"
            config = json.loads(path.read_text(encoding="utf-8"))
        self.threshold = float(config.get("suspicion_threshold", 0.5))
        self.mutating_only = bool(config.get("suspicion_bumps_mutating_only", True))
        self.approval_timeout = float(config.get("approval_timeout_seconds", 60))

    def assign(self, spec: ToolSpec, policy_effect: str, suspicion: float) -> TierDecision:
        tier = spec.base_tier
        reasons = [f"base tier for {spec.name} is {tier}"]
        if policy_effect == ESCALATE:
            tier = _raise(tier, "high")
            reasons.append("policy requested escalation")
        if suspicion >= self.threshold and (spec.mutating or not self.mutating_only):
            new = _bump(tier)
            if new != tier:
                reasons.append(f"detector suspicion {suspicion:.2f} >= {self.threshold} raised tier")
            tier = new
        return TierDecision(tier, spec.base_tier, reasons)
