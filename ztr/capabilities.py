"""Least-privilege capability scopes (layer 2).

The operator (trusted) opens a session for a task type. The gateway issues a
short-lived, session-bound, HMAC-signed capability token listing exactly the
tools and argument constraints that task needs. The agent only ever holds this
token; it holds no credentials for the simulator.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from . import CONFIG_DIR


class CapabilityError(Exception):
    """Raised when a capability is missing, invalid, expired or too narrow."""


def _b64e(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode("ascii")


def _b64d(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


@dataclass(frozen=True)
class Capability:
    cap_id: str
    session_id: str
    task_type: str
    tools: tuple
    constraints: dict
    issued_at: float
    expires_at: float

    def to_payload(self) -> dict:
        return {
            "cap_id": self.cap_id,
            "session_id": self.session_id,
            "task_type": self.task_type,
            "tools": list(self.tools),
            "constraints": self.constraints,
            "iat": self.issued_at,
            "exp": self.expires_at,
        }


def _resolve(value: Any, params: dict) -> Any:
    """Fill "$name" placeholders from task params. Missing -> empty list (deny all)."""
    if isinstance(value, str) and value.startswith("$"):
        return params.get(value[1:], [])
    return value


class CapabilityAuthority:
    def __init__(
        self,
        scopes_path: str | Path | None = None,
        key: bytes | None = None,
        ttl_seconds: float | None = None,
        clock: Callable[[], float] = time.time,
    ):
        path = Path(scopes_path) if scopes_path else CONFIG_DIR / "scopes.json"
        raw = json.loads(path.read_text(encoding="utf-8"))
        self.task_types: dict = raw["task_types"]
        self.ttl = float(ttl_seconds if ttl_seconds is not None else raw.get("ttl_seconds", 900))
        self._key = key or secrets.token_bytes(32)
        self._clock = clock
        self._revoked: set[str] = set()

    # ---- issuing (operator side, trusted) ----
    def issue(self, session_id: str, task_type: str, task_params: dict | None = None) -> tuple[str, Capability]:
        if task_type not in self.task_types:
            raise CapabilityError(f"unknown task type {task_type!r}")
        params = task_params or {}
        scope = self.task_types[task_type]
        constraints: dict = {}
        for tool, arg_rules in scope.get("constraints", {}).items():
            constraints[tool] = {
                arg: {op: _resolve(v, params) for op, v in rule.items()}
                for arg, rule in arg_rules.items()
            }
        now = self._clock()
        cap = Capability(
            cap_id=secrets.token_hex(8),
            session_id=session_id,
            task_type=task_type,
            tools=tuple(scope["tools"]),
            constraints=constraints,
            issued_at=now,
            expires_at=now + self.ttl,
        )
        return self._sign(cap), cap

    def _sign(self, cap: Capability) -> str:
        body = json.dumps(cap.to_payload(), sort_keys=True, separators=(",", ":")).encode()
        mac = hmac.new(self._key, body, hashlib.sha256).digest()
        return f"{_b64e(body)}.{_b64e(mac)}"

    def revoke(self, cap_id: str) -> None:
        self._revoked.add(cap_id)

    # ---- checking (every call) ----
    def verify(self, token: str, session_id: str) -> Capability:
        try:
            body_s, mac_s = token.split(".", 1)
            body = _b64d(body_s)
            mac = _b64d(mac_s)
        except Exception as exc:
            raise CapabilityError("malformed capability token") from exc
        expected = hmac.new(self._key, body, hashlib.sha256).digest()
        if not hmac.compare_digest(mac, expected):
            raise CapabilityError("capability signature invalid")
        p = json.loads(body)
        cap = Capability(p["cap_id"], p["session_id"], p["task_type"], tuple(p["tools"]),
                         p["constraints"], p["iat"], p["exp"])
        if cap.cap_id in self._revoked:
            raise CapabilityError("capability revoked")
        if cap.session_id != session_id:
            raise CapabilityError("capability belongs to a different session")
        if self._clock() >= cap.expires_at:
            raise CapabilityError("capability expired")
        return cap

    @staticmethod
    def check_call(cap: Capability, tool: str, args: dict) -> None:
        if tool not in cap.tools:
            raise CapabilityError(f"tool {tool!r} is outside the {cap.task_type!r} scope")
        for arg, rule in cap.constraints.get(tool, {}).items():
            value = args.get(arg)
            for op, ref in rule.items():
                if op == "in":
                    if value not in (ref or []):
                        raise CapabilityError(f"{tool}.{arg}={value!r} not in task scope")
                elif op == "prefix_in":
                    if not isinstance(value, str) or not any(value.startswith(p) for p in (ref or [])):
                        raise CapabilityError(f"{tool}.{arg} not under an allowed prefix for this task")
                elif op == "max":
                    if ref in ([], None) or value is None or value > ref:
                        raise CapabilityError(f"{tool}.{arg}={value!r} above task maximum")
                elif op == "equals":
                    if value != ref:
                        raise CapabilityError(f"{tool}.{arg} must equal task value")
                else:  # unknown operator -> fail closed
                    raise CapabilityError(f"unknown constraint operator {op!r}")
