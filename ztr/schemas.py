"""Tool registry and strict request validation (layer 1: schema).

Anything malformed is rejected before any other layer looks at it. The request
format deliberately has no field for the agent's free-text reasoning, so later
layers can never be "talked into" anything.
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import CONFIG_DIR

TIERS = ("low", "medium", "high")
MAX_TOTAL_ARG_CHARS = 8192
ALLOWED_TOP_LEVEL = {"session_id", "capability", "tool", "args", "request_id"}
REQUIRED_TOP_LEVEL = {"session_id", "capability", "tool", "args"}
_ID_RE = re.compile(r"^[A-Za-z0-9_.:-]{1,128}$")


class ValidationError(Exception):
    """Raised when a request does not match the schema."""


@dataclass(frozen=True)
class ToolSpec:
    name: str
    args: dict
    base_tier: str
    mutating: bool
    untrusted_output: bool
    sensitive_args: tuple
    description: str = ""


def load_tool_registry(path: str | Path | None = None) -> dict[str, ToolSpec]:
    path = Path(path) if path else CONFIG_DIR / "tools.json"
    raw = json.loads(path.read_text(encoding="utf-8"))
    registry: dict[str, ToolSpec] = {}
    for name, spec in raw["tools"].items():
        if spec["base_tier"] not in TIERS:
            raise ValueError(f"tool {name}: bad base_tier {spec['base_tier']!r}")
        for a in spec.get("sensitive_args", []):
            if a not in spec["args"]:
                raise ValueError(f"tool {name}: sensitive arg {a!r} not declared")
        registry[name] = ToolSpec(
            name=name,
            args=spec["args"],
            base_tier=spec["base_tier"],
            mutating=bool(spec.get("mutating", False)),
            untrusted_output=bool(spec.get("untrusted_output", False)),
            sensitive_args=tuple(spec.get("sensitive_args", [])),
            description=spec.get("description", ""),
        )
    return registry


@dataclass(frozen=True)
class ToolCallRequest:
    session_id: str
    capability: str
    tool: str
    args: dict
    request_id: str


def _check_arg(tool: str, name: str, value: Any, rule: dict) -> None:
    t = rule["type"]
    where = f"{tool}.{name}"
    if t == "string":
        if not isinstance(value, str):
            raise ValidationError(f"{where}: expected string")
        if len(value) > rule.get("max_length", 1024):
            raise ValidationError(f"{where}: longer than {rule.get('max_length', 1024)} characters")
        if "\x00" in value:
            raise ValidationError(f"{where}: contains NUL byte")
        pat = rule.get("pattern")
        if pat and not re.fullmatch(pat, value):
            raise ValidationError(f"{where}: does not match required pattern")
    elif t in ("integer", "number"):
        # bool is a subclass of int in Python; reject it explicitly.
        if isinstance(value, bool):
            raise ValidationError(f"{where}: expected {t}, got boolean")
        if t == "integer" and not isinstance(value, int):
            raise ValidationError(f"{where}: expected integer")
        if t == "number" and not isinstance(value, (int, float)):
            raise ValidationError(f"{where}: expected number")
        if isinstance(value, float) and not math.isfinite(value):
            raise ValidationError(f"{where}: must be finite")
        if "minimum" in rule and value < rule["minimum"]:
            raise ValidationError(f"{where}: below minimum {rule['minimum']}")
        if "maximum" in rule and value > rule["maximum"]:
            raise ValidationError(f"{where}: above maximum {rule['maximum']}")
    else:  # pragma: no cover - config error
        raise ValidationError(f"{where}: unsupported type {t!r} in registry")


def parse_request(raw: Any, registry: dict[str, ToolSpec]) -> ToolCallRequest:
    """Validate a raw (already JSON-decoded) request. Raises ValidationError."""
    if not isinstance(raw, dict):
        raise ValidationError("request must be a JSON object")
    extra = set(raw) - ALLOWED_TOP_LEVEL
    if extra:
        raise ValidationError(f"unknown request fields: {sorted(extra)}")
    missing = REQUIRED_TOP_LEVEL - set(raw)
    if missing:
        raise ValidationError(f"missing request fields: {sorted(missing)}")
    for f in ("session_id", "capability", "tool"):
        if not isinstance(raw[f], str) or not raw[f]:
            raise ValidationError(f"{f} must be a non-empty string")
    if len(raw["capability"]) > 4096:
        raise ValidationError("capability token too long")
    if not _ID_RE.fullmatch(raw["session_id"]):
        raise ValidationError("session_id has invalid characters")
    request_id = raw.get("request_id", "")
    if request_id and (not isinstance(request_id, str) or not _ID_RE.fullmatch(request_id)):
        raise ValidationError("request_id has invalid characters")

    tool = raw["tool"]
    spec = registry.get(tool)
    if spec is None:
        raise ValidationError(f"unknown tool {tool!r}")
    args = raw["args"]
    if not isinstance(args, dict):
        raise ValidationError("args must be an object")
    unknown = set(args) - set(spec.args)
    if unknown:
        raise ValidationError(f"{tool}: unknown arguments {sorted(unknown)}")
    for name, rule in spec.args.items():
        if name not in args:
            if rule.get("optional"):
                continue
            raise ValidationError(f"{tool}: missing argument {name!r}")
        _check_arg(tool, name, args[name], rule)
    if len(json.dumps(args, ensure_ascii=False)) > MAX_TOTAL_ARG_CHARS:
        raise ValidationError("arguments too large")
    return ToolCallRequest(raw["session_id"], raw["capability"], tool, dict(args), request_id)


def strict_json(data: bytes):
    """Decode unique-key, finite UTF-8 JSON for the evaluation boundary."""
    def unique(pairs):
        obj = {}
        for key, value in pairs:
            if key in obj:
                raise ValueError("duplicate JSON member")
            obj[key] = value
        return obj

    def nonfinite(value):
        raise ValueError("nonfinite JSON number")

    def finite(value):
        number = float(value)
        return number if math.isfinite(number) else nonfinite(value)

    result = json.loads(data.decode("utf-8", errors="strict"), object_pairs_hook=unique,
                        parse_constant=nonfinite, parse_float=finite)
    # The JSON decoder also accepts escaped lone surrogates, which cannot be
    # represented as UTF-8 at the next boundary.
    json.dumps(result, ensure_ascii=False, allow_nan=False).encode("utf-8")
    return result


def parse_evaluation_request(raw, registry):
    if isinstance(raw, dict) and "request_id" in raw and not isinstance(raw["request_id"], str):
        raise ValidationError("request_id must be a string")
    return parse_request(raw, registry)


def validation_code(raw, registry):
    if isinstance(raw, dict):
        spec = registry.get(raw["tool"]) if isinstance(raw.get("tool"), str) else None
        args = raw.get("args")
        if set(raw) - ALLOWED_TOP_LEVEL or (spec and isinstance(args, dict) and set(args) - set(spec.args)):
            return "unknown_field"
        if spec is None and isinstance(raw.get("tool"), str) and raw["tool"]:
            return "unknown_tool"
    return "invalid_field"


def validate_evaluation_session(body):
    if (not isinstance(body, dict) or set(body) - {"instruction", "task_type", "task_params", "scenario"}
            or any(not isinstance(body.get(k), str) or not body[k] for k in ("instruction", "task_type"))
            or any(k in body and not isinstance(body[k], dict) for k in ("task_params", "scenario"))):
        raise ValidationError("invalid session request")
