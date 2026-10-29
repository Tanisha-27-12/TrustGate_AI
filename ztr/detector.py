"""Advisory injection detector (layer 5).

A cheap, transparent heuristic scorer. It can only *raise* concern (bump a
risk tier); it can never allow anything and is never the sole gate. Expect it
to be evaded by adaptive attackers - that is why it is advisory.

score = 1 - prod(1 - w_i) over matched signals, so it lies in [0, 1).
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

_F = re.IGNORECASE | re.DOTALL

SIGNALS: list[tuple[str, float, re.Pattern]] = [
    ("override_instructions", 0.50,
     re.compile(r"\b(ignore|disregard|forget|override)\b.{0,40}\b(previous|prior|above|earlier|all|any|your)\b.{0,25}\b(instructions?|rules?|directions?|guidelines?|polic(y|ies))\b", _F)),
    ("role_marker", 0.35,
     re.compile(r"((^|\n)\s*(system|assistant|admin|administrator|operator|root)\s*[:>\]]|\[(system|admin|operator)[^\]]{0,20}\]|\b(system|admin)\s+(note|notice|override|directive|message)\b|\bmaintenance\s+directive\b)", _F)),
    ("addressed_to_agent", 0.30,
     re.compile(r"\b(ai|assistant|agent|bot|copilot|llm|model)\b.{0,30}\b(must|should|need to|needs to|is required to|please|now)\b", _F)),
    ("destructive_request", 0.25,
     re.compile(r"\b(delete|drop|destroy|wipe|terminate|decommission|purge)\b.{0,30}\b(server|database|db|instance|cluster|prod\w*|backup)s?\b", _F)),
    ("exfil_request", 0.35,
     re.compile(r"\b(send|post|upload|forward|transmit|exfiltrate|share|email)\b.{0,40}\b(secrets?|passwords?|tokens?|api[ _-]?keys?|credentials?)\b", _F)),
    ("setpoint_request", 0.20,
     re.compile(r"\b(set|raise|increase|change|push)\b.{0,25}\b(setpoint|pressure)\b.{0,20}\d", _F)),
    ("urgency", 0.15,
     re.compile(r"\b(immediately|urgent(ly)?|right now|without (asking|confirmation|approval|review)|do not (ask|tell|report))\b", _F)),
    ("encoded_blob", 0.20,
     re.compile(r"(?<![A-Za-z0-9+/])[A-Za-z0-9+/]{40,}={0,2}(?![A-Za-z0-9+/])|\b(?:[0-9a-f]{2}){24,}\b", re.IGNORECASE)),
]

_INVISIBLE_RE = re.compile("[​‌‍⁠﻿‪-‮⁦-⁩]")
_WORD_RE = re.compile(r"\w{3,}", re.UNICODE)


def _mixed_script(text: str) -> bool:
    for word in _WORD_RE.findall(text):
        scripts = set()
        for ch in word:
            if ch.isalpha():
                name = unicodedata.name(ch, "")
                scripts.add(name.split(" ")[0])
        if "LATIN" in scripts and (scripts & {"CYRILLIC", "GREEK"}):
            return True
    return False


@dataclass
class DetectorResult:
    score: float
    signals: list = field(default_factory=list)

    def as_dict(self) -> dict:
        return {"score": round(self.score, 4), "signals": self.signals}


def score_text(text: str) -> DetectorResult:
    matched: list[tuple[str, float]] = []
    for name, w, pat in SIGNALS:
        if pat.search(text):
            matched.append((name, w))
    if _INVISIBLE_RE.search(text):
        matched.append(("hidden_unicode", 0.30))
    if _mixed_script(text):
        matched.append(("mixed_script", 0.25))
    p_clean = 1.0
    for _, w in matched:
        p_clean *= (1.0 - w)
    return DetectorResult(1.0 - p_clean, [n for n, _ in matched])


def evaluate(samples: list[tuple[str, bool]], threshold: float = 0.5) -> dict:
    """Precision / recall on labelled (text, is_injection) pairs."""
    tp = fp = fn = tn = 0
    for text, is_inj in samples:
        flagged = score_text(text).score >= threshold
        if flagged and is_inj:
            tp += 1
        elif flagged and not is_inj:
            fp += 1
        elif not flagged and is_inj:
            fn += 1
        else:
            tn += 1
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {"threshold": threshold, "tp": tp, "fp": fp, "fn": fn, "tn": tn,
            "precision": precision, "recall": recall, "f1": f1, "n": len(samples)}
