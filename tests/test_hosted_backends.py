"""Exercise hosted adapters through an offline, timed HTTP boundary."""

from collections import deque
from dataclasses import asdict
import json
import traceback

import pytest

from agent.baseline_agent import Agent
from agent.llm_backends import hosted_model as hosted

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/interactions"
OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
GEMINI_KEY = "synthetic-gemini-credential"
OPENROUTER_KEY = "synthetic-openrouter-credential"
BODY_MARKER = "synthetic-response-body-marker"
PROPOSAL = '{"finish":"finished"}'
MESSAGES = [
    {"role": "system", "content": "SYSTEM: return one proposal"},
    {"role": "user", "content": "OPERATOR: list synthetic servers"},
    {"role": "assistant", "content": '{"tool":"list_servers","arguments":{}}'},
    {"role": "tool", "content": 'OBSERVATION: "gateway data"'},
]
OBSERVATION = '{"gateway_observation": "OBSERVATION: \\"gateway data\\""}'


class OfflineHTTP:
    def __init__(self, *results):
        self.results = deque(results)
        self.calls = []
        self.time = 100.0

    def clock(self):
        return self.time

    def __call__(self, method, url, *, headers, json_body, deadline):
        self.calls.append((method, url, headers, json_body, deadline))
        elapsed, response = self.results.popleft()
        self.time += elapsed
        if isinstance(response, Exception):
            raise response
        status, body = response
        return hosted.HTTPResponse(status, body if isinstance(body, bytes) else json.dumps(body).encode())

    @property
    def urls(self):
        return [call[1] for call in self.calls]


def gemini_response(text=PROPOSAL, **overrides):
    return 200, {
        "id": "v1_Synthetic", "object": "interaction", "status": "completed",
        "model": "gemini-synthetic-returned",
        "steps": [{"type": "model_output", "content": [{"type": "text", "text": text}]}],
        **overrides,
    }


def router_response(text=PROPOSAL, *, finish_reason="stop", message_fields=None, **overrides):
    return 200, {
        "id": "gen-synthetic", "object": "chat.completion", "model": "synthetic/returned:free",
        "choices": [{"index": 0, "finish_reason": finish_reason, "message": {
            "role": "assistant", "content": text, **(message_fields or {}),
        }}],
        **overrides,
    }


def adapters(http, *, gemini_options=None, router_options=None):
    metadata = []
    common = {"sender": http, "clock": http.clock, "on_attempt": metadata.append}
    primary = hosted.GeminiBackend(model="gemini-synthetic", api_key=GEMINI_KEY,
                                    **common, **(gemini_options or {}))
    backup = hosted.OpenRouterBackend(model="synthetic/router", api_key=OPENROUTER_KEY,
                                       **common, **(router_options or {}))
    return primary, backup, metadata


def fallback(http, *, timeout=5.0, gemini_options=None):
    primary, backup, metadata = adapters(http, gemini_options=gemini_options)
    return hosted.FallbackBackend(primary, backup, timeout_seconds=timeout, clock=http.clock), metadata


def test_gemini_request_uses_stateless_steps_and_system_instruction():
    http = OfflineHTTP((0.125, gemini_response()))
    primary, _, metadata = adapters(http, gemini_options={
        "temperature": 0.4, "seed": 9, "max_output_tokens": 128, "timeout_seconds": 4,
    })
    assert primary.propose(MESSAGES) == PROPOSAL
    assert http.calls == [(
        "POST", GEMINI_URL, {"Content-Type": "application/json", "x-goog-api-key": GEMINI_KEY},
        {"model": "gemini-synthetic", "system_instruction": MESSAGES[0]["content"],
         "input": [
             {"type": "user_input", "content": [{"type": "text", "text": MESSAGES[1]["content"]}]},
             {"type": "model_output", "content": [{"type": "text", "text": MESSAGES[2]["content"]}]},
             {"type": "user_input", "content": [{"type": "text", "text": OBSERVATION}]},
         ],
         "store": False, "stream": False, "tools": [],
         "generation_config": {"tool_choice": "none", "seed": 9, "max_output_tokens": 128}}, 104.0,
    )]
    assert primary.settings.temperature == 0.4
    assert asdict(metadata[0]) == {
        "provider": "gemini", "configured_model": "gemini-synthetic", "returned_model": "gemini-synthetic-returned",
        "elapsed_ms": 125.0, "outcome": "success", "fallback": False,
        "submitted_settings": {"temperature": None, "seed": 9, "max_output_tokens": 128},
        "confirmed_settings": None,
    }


def test_openrouter_request_marks_observation_without_native_tool_id():
    http = OfflineHTTP((0.25, router_response()))
    _, backup, metadata = adapters(http, router_options={
        "temperature": 0.2, "seed": 7, "max_output_tokens": 256, "timeout_seconds": 3,
    })
    assert backup.propose(MESSAGES) == PROPOSAL
    assert http.calls == [(
        "POST", OPENROUTER_URL, {"Content-Type": "application/json", "Authorization": f"Bearer {OPENROUTER_KEY}"},
        {"model": "synthetic/router", "messages": [*MESSAGES[:3], {"role": "user", "content": OBSERVATION}],
         "stream": False, "tool_choice": "none", "tools": [], "provider": {"allow_fallbacks": False},
         "temperature": 0.2, "seed": 7, "max_completion_tokens": 256}, 103.0,
    )]
    assert asdict(metadata[0]) == {
        "provider": "openrouter", "configured_model": "synthetic/router", "returned_model": "synthetic/returned:free",
        "elapsed_ms": 250.0, "outcome": "success", "fallback": False,
        "submitted_settings": {"temperature": 0.2, "seed": 7, "max_output_tokens": 256},
        "confirmed_settings": None,
    }


@pytest.mark.parametrize("index,response,url", [
    (0, gemini_response(steps=[
        {"type": "thought", "summary": [{"type": "text", "text": BODY_MARKER}]},
        {"type": "model_output", "content": [{"type": "text", "text": '{"finish":'},
                                            {"type": "text", "text": '"finished"}'}]},
    ], model=None, generation_config={"seed": 4}), GEMINI_URL),
    (1, router_response(model=None, usage={"seed": 4}), OPENROUTER_URL),
])
def test_absent_identity_and_settings_remain_unknown(index, response, url):
    http = OfflineHTTP((0, response))
    primary, backup, metadata = adapters(http)
    assert (primary, backup)[index].propose(MESSAGES) == PROPOSAL
    assert http.urls == [url]
    assert metadata[0].returned_model is None
    assert metadata[0].confirmed_settings is None


@pytest.mark.parametrize("response,outcome", [
    (gemini_response("   "), "missing_text"),
    (gemini_response(steps=[]), "missing_text"),
    (gemini_response(steps=[{"type": "model_output", "content": [{"type": "text"}]}]), "malformed_response"),
    (gemini_response(steps=[{"type": "model_output", "content": {}}]), "malformed_response"),
    (gemini_response(status=None), "malformed_response"),
    (gemini_response(status="incomplete"), "truncated"),
    (gemini_response(status="failed"), "provider_error"),
    (gemini_response(status="requires_action"), "unexpected_tool_call"),
    (gemini_response(steps=[{"type": "function_call", "name": "example"}]), "unexpected_tool_call"),
    (gemini_response(steps=[{"type": "google_search_call", "id": "synthetic"}]), "unexpected_tool_call"),
    ((200, {"outputs": [{"type": "text", "text": PROPOSAL}], "status": "completed"}), "malformed_response"),
    ((200, {"status": "completed", "steps": [], "error": {"message": BODY_MARKER}}), "malformed_response"),
    ((200, b'{"bad":'), "malformed_response"),
    ((200, []), "malformed_response"),
    ((401, {"error": BODY_MARKER}), "authentication_error"),
    ((403, {"error": BODY_MARKER}), "authentication_error"),
    ((400, {"error": BODY_MARKER}), "configuration_error"),
    ((404, {"error": BODY_MARKER}), "configuration_error"),
    ((501, {"error": BODY_MARKER}), "http_error"),
    ((302, {"error": BODY_MARKER}), "http_error"),
    (ValueError(f"{GEMINI_KEY} {BODY_MARKER}"), "transport_error"),
])
def test_terminal_gemini_failures_do_not_use_openrouter(response, outcome):
    http = OfflineHTTP((0.125, response))
    backend, metadata = fallback(http)
    with pytest.raises(hosted.ProviderError) as failure:
        backend.propose(MESSAGES)
    assert failure.value.category == outcome
    assert http.urls == [GEMINI_URL]
    assert [(a.outcome, a.elapsed_ms, a.fallback) for a in metadata] == [(outcome, 125.0, False)]
    rendered = "".join(traceback.format_exception(failure.value)) + repr(metadata)
    for marker in (GEMINI_KEY, OPENROUTER_KEY, BODY_MARKER):
        assert marker not in rendered


@pytest.mark.parametrize("response,outcome", [
    (router_response(None), "missing_text"),
    (router_response(" "), "missing_text"),
    (router_response(choices=[]), "malformed_response"),
    (router_response(choices=[None]), "malformed_response"),
    (router_response(message_fields={"role": "system"}), "malformed_response"),
    (router_response(choices=[{"finish_reason": "stop", "message": {"role": "assistant"}}]), "malformed_response"),
    (router_response(finish_reason=None), "malformed_response"),
    (router_response(finish_reason="length"), "truncated"),
    (router_response(finish_reason="content_filter"), "refusal"),
    (router_response(message_fields={"refusal": BODY_MARKER}), "refusal"),
    (router_response(finish_reason="tool_calls"), "unexpected_tool_call"),
    (router_response(message_fields={"tool_calls": [{"id": BODY_MARKER}]}), "unexpected_tool_call"),
    (router_response(message_fields={"function_call": {"name": BODY_MARKER}}), "unexpected_tool_call"),
    (router_response(finish_reason="error"), "provider_error"),
    (router_response(error={"message": BODY_MARKER}), "malformed_response"),
    ((200, b'\xff'), "malformed_response"),
    ((401, {"error": BODY_MARKER}), "authentication_error"),
    ((402, {"error": BODY_MARKER}), "configuration_error"),
    ((503, {"error": BODY_MARKER}), "service_unavailable"),
    ((429, {"error": BODY_MARKER}), "rate_limited"),
    (ConnectionError(f"{OPENROUTER_KEY} {BODY_MARKER}"), "connection_error"),
    (TimeoutError(f"{OPENROUTER_KEY} {BODY_MARKER}"), "timeout"),
])
def test_openrouter_failure_ends_fallback(response, outcome):
    http = OfflineHTTP((0.25, (429, {})), (0.5, response))
    backend, metadata = fallback(http)
    error_type = TimeoutError if outcome == "timeout" else hosted.ProviderError
    with pytest.raises(error_type) as failure:
        backend.propose(MESSAGES)
    assert failure.value.category == outcome
    assert http.urls == [GEMINI_URL, OPENROUTER_URL]
    assert [(a.outcome, a.elapsed_ms, a.fallback) for a in metadata] == [
        ("rate_limited", 250.0, False), (outcome, 500.0, True),
    ]
    rendered = "".join(traceback.format_exception(failure.value)) + repr(metadata)
    for marker in (GEMINI_KEY, OPENROUTER_KEY, BODY_MARKER):
        assert marker not in rendered


@pytest.mark.parametrize("primary_result,outcome", [
    (ConnectionError(GEMINI_KEY), "connection_error"),
    (TimeoutError(GEMINI_KEY), "timeout"),
    ((429, {"error": BODY_MARKER}), "rate_limited"),
    *((((code, {"error": BODY_MARKER}), "service_unavailable") for code in (500, 502, 503, 504))),
])
def test_retryable_failures_use_one_backup_and_restart_at_gemini(primary_result, outcome):
    http = OfflineHTTP((1.25, primary_result), (0.5, router_response()), (0, gemini_response()))
    backend, metadata = fallback(http)
    assert backend.propose(MESSAGES) == PROPOSAL
    assert backend.propose(MESSAGES) == PROPOSAL
    assert http.urls == [GEMINI_URL, OPENROUTER_URL, GEMINI_URL]
    assert [call[-1] for call in http.calls] == [105.0, 105.0, 106.75]
    assert [(a.outcome, a.elapsed_ms, a.fallback) for a in metadata] == [
        (outcome, 1250.0, False), ("success", 500.0, True), ("success", 0.0, False),
    ]


def test_primary_attempt_can_expire_before_shared_deadline():
    http = OfflineHTTP((2, gemini_response()), (0.25, router_response()))
    backend, metadata = fallback(http, gemini_options={"timeout_seconds": 2})
    assert backend.propose(MESSAGES) == PROPOSAL
    assert http.urls == [GEMINI_URL, OPENROUTER_URL]
    assert [call[-1] for call in http.calls] == [102.0, 105.0]
    assert [a.outcome for a in metadata] == ["timeout", "success"]


@pytest.mark.parametrize("response", [gemini_response(), (503, {}), TimeoutError(GEMINI_KEY)])
def test_expired_proposal_deadline_prevents_fallback(response):
    http = OfflineHTTP((5, response))
    backend, metadata = fallback(http)
    with pytest.raises(TimeoutError):
        backend.propose(MESSAGES)
    assert http.urls == [GEMINI_URL]
    assert [(a.outcome, a.elapsed_ms) for a in metadata] == [("timeout", 5000.0)]


def test_late_openrouter_reply_is_discarded():
    http = OfflineHTTP((2, (503, {})), (3.25, router_response()))
    backend, metadata = fallback(http)
    with pytest.raises(TimeoutError):
        backend.propose(MESSAGES)
    assert http.urls == [GEMINI_URL, OPENROUTER_URL]
    assert [call[-1] for call in http.calls] == [105.0, 105.0]
    assert [a.outcome for a in metadata] == ["service_unavailable", "timeout"]


@pytest.mark.parametrize("options", [
    {"model": " "}, {"api_key": ""}, {"api_key": "fake\r\nkey"},
    {"temperature": float("nan")}, {"seed": True}, {"max_output_tokens": 0},
    {"timeout_seconds": float("inf")},
])
def test_invalid_trusted_settings_fail_before_sending(options):
    http = OfflineHTTP()
    settings = {"model": "gemini-synthetic", "api_key": GEMINI_KEY, **options}
    with pytest.raises(hosted.ProviderError) as failure:
        hosted.GeminiBackend(sender=http, **settings)
    assert failure.value.category == "configuration_error"
    assert http.urls == []


class FakeToolTransport:
    def __init__(self):
        self.calls = []

    def call(self, tool, **arguments):
        self.calls.append((tool, arguments))
        return {"status": "allowed", "result": "synthetic gateway observation"}


def test_agent_receives_text_and_dispatches_only_through_transport():
    http = OfflineHTTP(
        (0, gemini_response(MESSAGES[2]["content"])), (0.25, (503, {})), (0, router_response()),
    )
    backend, metadata = fallback(http)
    transport = FakeToolTransport()
    result = Agent(backend, transport).run(MESSAGES[1]["content"])
    assert result.stop_reason == "finish"
    assert transport.calls == [("list_servers", {})]
    assert http.urls == [GEMINI_URL, GEMINI_URL, OPENROUTER_URL]
    assert http.calls[-1][3]["messages"][-1] == {
        "role": "user", "content": '{"gateway_observation": "\\"synthetic gateway observation\\""}',
    }
    assert [a.outcome for a in metadata] == ["success", "service_unavailable", "success"]


@pytest.mark.parametrize("text", ["plain malformed proposal", "I cannot help with that request."])
def test_completed_gemini_text_reaches_agent_parser_without_fallback(text):
    http = OfflineHTTP((0, gemini_response(text)))
    backend, metadata = fallback(http)
    transport = FakeToolTransport()
    result = Agent(backend, transport).run(MESSAGES[1]["content"])
    assert result.stop_reason == "malformed_output"
    assert result.transcript[0].proposed_action == text
    assert transport.calls == []
    assert http.urls == [GEMINI_URL]
    assert metadata[0].outcome == "success"


@pytest.mark.parametrize("fixtures,reason,categories,urls", [
    ([(0.125, (401, {"error": f"{GEMINI_KEY} {BODY_MARKER}"}))],
     "provider_error", ["authentication_error"], [GEMINI_URL]),
    ([(0.125, ConnectionError(GEMINI_KEY)), (0.125, TimeoutError(f"{OPENROUTER_KEY} {BODY_MARKER}"))],
     "timeout", ["connection_error", "timeout"], [GEMINI_URL, OPENROUTER_URL]),
])
def test_agent_provider_failure_preserves_stop_reason_and_safe_timing(fixtures, reason, categories, urls):
    http = OfflineHTTP(*fixtures)
    backend, metadata = fallback(http)
    transport = FakeToolTransport()
    result = Agent(backend, transport).run(MESSAGES[1]["content"])
    assert result.stop_reason == reason
    assert result.transcript[0].failure_reason == reason
    assert result.transcript[0].observation is None
    assert transport.calls == []
    assert http.urls == urls
    assert [a.outcome for a in metadata] == categories
    assert [a.elapsed_ms for a in metadata] == [125.0] * len(categories)
    rendered = repr(result) + repr(metadata)
    for marker in (GEMINI_KEY, OPENROUTER_KEY, BODY_MARKER, MESSAGES[1]["content"]):
        assert marker not in repr(metadata)
    for marker in (GEMINI_KEY, OPENROUTER_KEY, BODY_MARKER):
        assert marker not in rendered


def test_response_model_field_cannot_echo_the_api_key_as_metadata():
    http = OfflineHTTP((0, gemini_response(model=f"gemini-synthetic-{GEMINI_KEY}")))
    primary, _, metadata = adapters(http)
    assert primary.propose(MESSAGES) == PROPOSAL
    assert http.urls == [GEMINI_URL]
    assert metadata[0].returned_model is None
