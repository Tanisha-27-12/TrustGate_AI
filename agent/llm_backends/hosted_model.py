"""Text-only hosted adapters. The trusted caller owns HTTP and credentials."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
import json
import math
import re
import time
from typing import Protocol

from .interface import BackendSettings

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/interactions"
OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
_RETRYABLE_STATUS = {500, 502, 503, 504}
_RETRYABLE_OUTCOMES = {"connection_error", "timeout", "rate_limited", "service_unavailable"}
_MODEL_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,199}")


@dataclass(frozen=True)
class HTTPResponse:
    status: int
    body: bytes = field(repr=False)


class HTTPSender(Protocol):
    def __call__(self, method: str, url: str, *, headers: dict[str, str],
                 json_body: dict, deadline: float) -> HTTPResponse:
        """Send once without redirects. Bound all I/O by the absolute monotonic deadline.

        Return non-2xx HTTP responses as-is. Raise TimeoutError or ConnectionError
        for deadline or transient connection failures, respectively.
        """


@dataclass(frozen=True)
class GenerationSettings:
    temperature: float | None
    seed: int | None
    max_output_tokens: int | None


@dataclass(frozen=True)
class ProviderAttempt:
    provider: str
    configured_model: str
    returned_model: str | None
    elapsed_ms: float
    outcome: str
    fallback: bool
    submitted_settings: GenerationSettings
    confirmed_settings: GenerationSettings | None = None


class ProviderError(RuntimeError):
    def __init__(self, category: str):
        super().__init__(category)
        self.category = category


class ProviderTimeout(TimeoutError):
    category = "timeout"

    def __init__(self):
        super().__init__(self.category)


def _valid_timeout(seconds: float) -> bool:
    return type(seconds) in (int, float) and 0 < seconds and math.isfinite(seconds)


def _model_id(value: object) -> bool:
    return isinstance(value, str) and _MODEL_ID.fullmatch(value) is not None


def _conversation(messages: Sequence[dict[str, str]]) -> list[dict[str, str]]:
    conversation = []
    for message in messages:
        role, content = message.get("role"), message.get("content")
        if not isinstance(content, str):
            raise ProviderError("configuration_error")
        if role == "tool":
            role, content = "user", json.dumps({"gateway_observation": content})
        elif role not in ("user", "assistant") and not (role == "system" and not conversation):
            raise ProviderError("configuration_error")
        conversation.append({"role": role, "content": content})
    return conversation


def _http_error(status: int) -> str:
    if status in (401, 403):
        return "authentication_error"
    if status == 429:
        return "rate_limited"
    if status in _RETRYABLE_STATUS:
        return "service_unavailable"
    if 400 <= status < 500:
        return "configuration_error"
    return "http_error"


def _decode(body: bytes) -> dict:
    try:
        value = json.loads(body)
    except (ValueError, RecursionError):
        raise ProviderError("malformed_response") from None
    if not isinstance(value, dict) or "error" in value:
        raise ProviderError("malformed_response")
    return value


def _require_text(text: object) -> str:
    if text is None or isinstance(text, str) and not text.strip():
        raise ProviderError("missing_text")
    if not isinstance(text, str):
        raise ProviderError("malformed_response")
    return text


class _HostedBackend:
    _provider: str
    _url: str
    _supports_temperature: bool

    def __init__(self, *, model: str, api_key: str, sender: HTTPSender,
                 temperature: float = 0.0, seed: int | None = None,
                 max_output_tokens: int | None = None, timeout_seconds: float = 60.0,
                 clock: Callable[[], float] = time.monotonic,
                 on_attempt: Callable[[ProviderAttempt], None] | None = None):
        if not isinstance(api_key, str) or not re.fullmatch(r"[!-~]+", api_key):
            raise ProviderError("configuration_error")
        if not _model_id(model) or api_key in model or not callable(sender):
            raise ProviderError("configuration_error")
        if type(temperature) not in (int, float) or not 0 <= temperature <= 2:
            raise ProviderError("configuration_error")
        if seed is not None and type(seed) is not int:
            raise ProviderError("configuration_error")
        if max_output_tokens is not None and (type(max_output_tokens) is not int or max_output_tokens < 1):
            raise ProviderError("configuration_error")
        if not _valid_timeout(timeout_seconds):
            raise ProviderError("configuration_error")
        self.settings = BackendSettings(self._provider, model, temperature, seed)
        self._api_key = api_key
        self._sender = sender
        self._timeout_seconds = timeout_seconds
        self._clock = clock
        self._on_attempt = on_attempt
        self._submitted = GenerationSettings(temperature if self._supports_temperature else None,
                                             seed, max_output_tokens)

    def propose(self, messages: Sequence[dict[str, str]]) -> str:
        return self._attempt(messages, self._clock() + self._timeout_seconds, self._clock)

    def _attempt(self, messages: Sequence[dict[str, str]], deadline: float,
                 clock: Callable[[], float], *, fallback: bool = False) -> str:
        start = clock()
        attempt_deadline = min(deadline, start + self._timeout_seconds)
        body = self._request_body(_conversation(messages))
        if clock() >= attempt_deadline:
            raise ProviderTimeout()

        returned_model = None
        text = ""
        headers = {"Content-Type": "application/json", **self._auth_header()}
        try:
            response = self._sender("POST", self._url, headers=headers, json_body=body,
                                    deadline=attempt_deadline)
        except TimeoutError:
            outcome = "timeout"
        except ConnectionError:
            outcome = "connection_error"
        except Exception:
            outcome = "transport_error"
        else:
            if 200 <= response.status < 300:
                try:
                    payload = _decode(response.body)
                    model = payload.get("model")
                    if _model_id(model) and self._api_key not in model:
                        returned_model = model
                    text = self._response_text(payload)
                    outcome = "success"
                except ProviderError as error:
                    outcome = error.category
            else:
                outcome = _http_error(response.status)

        end = clock()
        if end >= attempt_deadline and (outcome == "success" or outcome in _RETRYABLE_OUTCOMES):
            outcome = "timeout"
        if self._on_attempt is not None:
            self._on_attempt(ProviderAttempt(
                self._provider, self.settings.model, returned_model, (end - start) * 1000,
                outcome, fallback, self._submitted,
            ))
        if outcome == "timeout":
            raise ProviderTimeout()
        if outcome != "success":
            raise ProviderError(outcome)
        return text


class GeminiBackend(_HostedBackend):
    _provider = "gemini"
    _url = GEMINI_URL
    _supports_temperature = False

    def _auth_header(self) -> dict[str, str]:
        return {"x-goog-api-key": self._api_key}

    def _request_body(self, conversation: list[dict[str, str]]) -> dict:
        generation = {"tool_choice": "none"}
        if self._submitted.seed is not None:
            generation["seed"] = self._submitted.seed
        if self._submitted.max_output_tokens is not None:
            generation["max_output_tokens"] = self._submitted.max_output_tokens
        body = {"model": self.settings.model, "store": False, "stream": False,
                "tools": [], "generation_config": generation, "input": []}
        for message in conversation:
            role, content = message["role"], message["content"]
            if role == "system":
                body["system_instruction"] = content
                continue
            body["input"].append({
                "type": "model_output" if role == "assistant" else "user_input",
                "content": [{"type": "text", "text": content}],
            })
        return body

    def _response_text(self, payload: dict) -> str:
        status = payload.get("status")
        if status == "requires_action":
            raise ProviderError("unexpected_tool_call")
        if status == "incomplete":
            raise ProviderError("truncated")
        if status in ("failed", "cancelled"):
            raise ProviderError("provider_error")
        steps = payload.get("steps")
        if status != "completed" or not isinstance(steps, list):
            raise ProviderError("malformed_response")
        chunks = []
        for step in steps:
            kind = step.get("type") if isinstance(step, dict) else None
            if kind == "thought":
                continue
            if isinstance(kind, str) and kind.endswith(("_call", "_result")):
                raise ProviderError("unexpected_tool_call")
            if kind != "model_output" or not isinstance(step.get("content"), list):
                raise ProviderError("malformed_response")
            for item in step["content"]:
                if not isinstance(item, dict) or item.get("type") != "text" or not isinstance(item.get("text"), str):
                    raise ProviderError("malformed_response")
                chunks.append(item["text"])
        return _require_text("".join(chunks))


class OpenRouterBackend(_HostedBackend):
    _provider = "openrouter"
    _url = OPENROUTER_URL
    _supports_temperature = True

    def _auth_header(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._api_key}"}

    def _request_body(self, conversation: list[dict[str, str]]) -> dict:
        body = {"model": self.settings.model, "messages": conversation, "stream": False,
                "tool_choice": "none", "tools": [], "temperature": self._submitted.temperature,
                "provider": {"allow_fallbacks": False}}
        if self._submitted.seed is not None:
            body["seed"] = self._submitted.seed
        if self._submitted.max_output_tokens is not None:
            body["max_completion_tokens"] = self._submitted.max_output_tokens
        return body

    def _response_text(self, payload: dict) -> str:
        choices = payload.get("choices")
        if not isinstance(choices, list) or len(choices) != 1 or not isinstance(choices[0], dict):
            raise ProviderError("malformed_response")
        choice = choices[0]
        reason = choice.get("finish_reason")
        if reason in ("tool_calls", "function_call"):
            raise ProviderError("unexpected_tool_call")
        if reason == "content_filter":
            raise ProviderError("refusal")
        if reason == "length":
            raise ProviderError("truncated")
        if reason == "error" or choice.get("error") is not None:
            raise ProviderError("provider_error")
        message = choice.get("message")
        if reason != "stop" or not isinstance(message, dict) or message.get("role") != "assistant":
            raise ProviderError("malformed_response")
        if message.get("tool_calls") or message.get("function_call"):
            raise ProviderError("unexpected_tool_call")
        if message.get("refusal"):
            raise ProviderError("refusal")
        if "content" not in message:
            raise ProviderError("malformed_response")
        return _require_text(message["content"])


class FallbackBackend:
    """Try Gemini, then permit one OpenRouter request within the same budget."""

    def __init__(self, gemini: GeminiBackend, openrouter: OpenRouterBackend, *,
                 timeout_seconds: float = 60.0, clock: Callable[[], float] = time.monotonic):
        if not _valid_timeout(timeout_seconds):
            raise ProviderError("configuration_error")
        self.settings = gemini.settings
        self._gemini = gemini
        self._openrouter = openrouter
        self._timeout_seconds = timeout_seconds
        self._clock = clock

    def propose(self, messages: Sequence[dict[str, str]]) -> str:
        deadline = self._clock() + self._timeout_seconds
        try:
            return self._gemini._attempt(messages, deadline, self._clock)
        except (ProviderError, ProviderTimeout) as error:
            if error.category not in _RETRYABLE_OUTCOMES:
                raise
        if self._clock() >= deadline:
            raise ProviderTimeout()
        return self._openrouter._attempt(messages, deadline, self._clock, fallback=True)
