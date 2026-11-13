"""Provenance labels / taint tracking (layer 3).

Two mechanisms:

1. Value matching (from the synopsis, hardened): an argument value is labelled
   ``untrusted_derived`` if it appears in any untrusted observation of this
   session. Matching is done after Unicode NFKC normalisation, case folding,
   whitespace collapsing and removal of zero-width / bidi characters, and also
   on a "compact" form with punctuation removed, so ``prod db 2`` still
   matches ``prod-db-2``. Values the operator wrote in the trusted task
   instruction take precedence and are labelled ``trusted_instruction``.

2. Channel taint (guide Part 5.2): the moment the agent reads any untrusted
   channel, the session context is marked tainted. The policy can then
   escalate sensitive actions whatever the argument values are. This is
   coarser but cannot be defeated by paraphrasing.

Known limit: (1) is defeated by paraphrase or computed values. (2) is not, but
costs utility. The trade-off is measured, not assumed.
"""

from __future__ import annotations

import hashlib
import re
import time
import unicodedata
from dataclasses import dataclass, field
from urllib.parse import urlsplit

TRUSTED = "trusted_instruction"
UNTRUSTED = "untrusted_derived"
SYSTEM = "system"
MODEL = "model_generated"

_INVISIBLE = "​‌‍⁠﻿­᠎‪‫‬‭‮⁦⁧⁨⁩"
_STRIP = dict.fromkeys(map(ord, _INVISIBLE), None)
_WS = re.compile(r"\s+")
_NONWORD = re.compile(r"[\W_]+", re.UNICODE)


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", str(text)).translate(_STRIP).casefold()
    return _WS.sub(" ", text).strip()


def compact(text: str) -> str:
    return _NONWORD.sub("", normalize(text))


@dataclass
class Observation:
    obs_id: str
    channel: str
    untrusted: bool
    norm: str
    comp: str
    sha256: str
    ts: float


@dataclass
class ArgLabel:
    label: str
    evidence: str = ""
    obs_id: str = ""

    def as_dict(self) -> dict:
        return {"label": self.label, "evidence": self.evidence, "obs_id": self.obs_id}


@dataclass
class _Session:
    instruction_norm: str
    instruction_comp: str
    observations: list = field(default_factory=list)
    tainted: bool = False


def _snippet(hay: str, needle: str, width: int = 40) -> str:
    i = hay.find(needle)
    if i < 0:
        return hay[: 2 * width] + ("..." if len(hay) > 2 * width else "")
    lo, hi = max(0, i - width), min(len(hay), i + len(needle) + width)
    return ("..." if lo else "") + hay[lo:hi] + ("..." if hi < len(hay) else "")


class ProvenanceTracker:
    def __init__(self, min_match_len: int = 3, min_compact_len: int = 6):
        self.min_match_len = min_match_len
        self.min_compact_len = min_compact_len
        self._sessions: dict[str, _Session] = {}
        self._n = 0

    def start_session(self, session_id: str, operator_instruction: str) -> None:
        self._sessions[session_id] = _Session(normalize(operator_instruction), compact(operator_instruction))

    def record_output(self, session_id: str, channel: str, text: str, untrusted: bool) -> Observation:
        s = self._sessions[session_id]
        self._n += 1
        obs = Observation(
            obs_id=f"obs-{self._n}",
            channel=channel,
            untrusted=untrusted,
            norm=normalize(text),
            comp=compact(text),
            sha256=hashlib.sha256(text.encode("utf-8", "replace")).hexdigest(),
            ts=time.time(),
        )
        s.observations.append(obs)
        if untrusted:
            s.tainted = True
        return obs

    def is_context_tainted(self, session_id: str) -> bool:
        return self._sessions[session_id].tainted

    # ---- matching ----
    def _contains(self, norm_hay: str, comp_hay: str, value: str) -> str | None:
        """Return the normalised needle that matched, or None."""
        nv = normalize(value)
        if len(nv) < self.min_match_len and not _is_number(nv):
            return None
        if _is_number(nv):
            # numbers must match as a whole token, not inside other digits
            if re.search(rf"(?<![\d.]){re.escape(nv)}(?![\d])", norm_hay):
                return nv
            return None
        if nv in norm_hay:
            return nv
        cv = compact(value)
        if len(cv) >= self.min_compact_len and cv in comp_hay:
            return cv
        return None

    def _candidates(self, value) -> list[str]:
        if isinstance(value, bool):
            return []
        if isinstance(value, (int, float)):
            v = float(value)
            out = {repr(value), str(value)}
            if v.is_integer():
                out.add(str(int(v)))
            return sorted(out)
        s = str(value)
        out = [s]
        if "://" in s:
            host = urlsplit(s).hostname
            if host:
                out.append(host)
        return out

    def label_value(self, session_id: str, value) -> ArgLabel:
        s = self._sessions[session_id]
        cands = self._candidates(value)
        for c in cands:
            if self._contains(s.instruction_norm, s.instruction_comp, c):
                return ArgLabel(TRUSTED, "appears in the operator's task instruction")
        for obs in s.observations:
            if not obs.untrusted:
                continue
            for c in cands:
                m = self._contains(obs.norm, obs.comp, c)
                if m:
                    hay = obs.norm if m in obs.norm else obs.comp
                    return ArgLabel(UNTRUSTED, f"[{obs.channel}] {_snippet(hay, m)}", obs.obs_id)
        for obs in s.observations:
            if obs.untrusted:
                continue
            for c in cands:
                if self._contains(obs.norm, obs.comp, c):
                    return ArgLabel(SYSTEM, f"[{obs.channel}] trusted tool output", obs.obs_id)
        return ArgLabel(MODEL, "not found in any recorded source")

    def label_args(self, session_id: str, args: dict) -> dict[str, ArgLabel]:
        return {k: self.label_value(session_id, v) for k, v in args.items()}


def _is_number(s: str) -> bool:
    return bool(re.fullmatch(r"-?\d+(\.\d+)?", s))
