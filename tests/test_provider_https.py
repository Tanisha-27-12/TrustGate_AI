"""Offline HTTPS fixtures with real TLS and synthetic provider credentials."""

from contextlib import contextmanager
from http.client import parse_headers
import json
import os
from pathlib import Path
import socket
from socketserver import BaseRequestHandler, TCPServer
import ssl
import subprocess
import sys
from threading import Event, Thread
import time

import pytest

from agent.llm_backends.hosted_model import GEMINI_URL, OPENROUTER_URL, HTTPResponse

GEMINI_HOST = "generativelanguage.googleapis.com"
OPENROUTER_HOST = "openrouter.ai"
GEMINI_KEY = "synthetic-gemini-https-key"
OPENROUTER_KEY = "synthetic-openrouter-https-key"
BODY_MARKER = "synthetic-raw-provider-body"
HEADER_MARKER = "synthetic-provider-response-header"
REQUEST_MARKER = "synthetic-raw-request-☃"
TERMINAL_AUTH = {GEMINI_URL: {"x-goog-api-key": GEMINI_KEY},
                 OPENROUTER_URL: {"Authorization": f"Bearer {OPENROUTER_KEY}"}}
ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def transport():
    from agent.runner import provider_https

    return provider_https


@pytest.fixture(scope="module")
def certificates(tmp_path_factory):
    directory = tmp_path_factory.mktemp("synthetic-provider-certs")
    certs = {}
    for host in (GEMINI_HOST, OPENROUTER_HOST):
        cert, key = directory / f"{host}.pem", directory / f"{host}.key"
        subprocess.run([
            "openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2",
            "-subj", f"/CN={host}", "-addext", f"subjectAltName=DNS:{host}",
            "-out", str(cert), "-keyout", str(key),
        ], check=True, capture_output=True)
        certs[host] = cert, key
    return certs


def http_response(status, body=b"", extra=b""):
    return (f"HTTP/1.1 {status} Fixture\r\nContent-Length: {len(body)}\r\n".encode()
            + extra + b"\r\n" + body)


def wait_for_close(peer, disconnected):
    # Read any pending ClientHello bytes before the peer closes the socket.
    while peer.recv(4096):
        pass
    disconnected.set()


@contextmanager
def peer_server(certificate, respond, *, stall_tls=False):
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(*certificate)
    disconnected = Event()
    requests = []
    connections = []

    class Handler(BaseRequestHandler):
        def handle(self):
            connections.append(self.client_address)
            self.request.settimeout(4)
            if stall_tls:
                wait_for_close(self.request, disconnected)
                return
            try:
                peer = context.wrap_socket(self.request, server_side=True)
            except ssl.SSLError:
                return  # Expected from the client when it rejects a fixture certificate.
            with peer, peer.makefile("rb") as incoming:
                request_line = incoming.readline().decode("ascii").strip()
                headers = {name.lower(): value for name, value in parse_headers(incoming).items()}
                body = incoming.read(int(headers["content-length"]))
                requests.append((request_line, headers, body))
                respond(peer, disconnected)

    with TCPServer(("127.0.0.1", 0), Handler) as server:
        worker = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01})
        worker.start()
        try:
            yield server.server_address, requests, connections, disconnected
        finally:
            server.shutdown()
            worker.join()


def fixed_response(data):
    def respond(peer, _disconnected):
        peer.sendall(data)
    return respond


def route_worker(monkeypatch, transport, routes, trusted_certificates=(), *, setup=""):
    """Patch only network primitives in the isolated test worker."""
    port_map = {host: address[1] for host, address in routes.items()}
    roots = [str(cert) for cert in trusted_certificates]
    code = f"""
import socket
import ssl
import time
from pathlib import Path
from agent.runner import provider_https

getaddrinfo = socket.getaddrinfo
load_default_certs = ssl.SSLContext.load_default_certs

def loopback(host, port, *args, **kwargs):
    assert port == 443
    return getaddrinfo('127.0.0.1', {port_map!r}[host], *args, **kwargs)

def trust_fixture_certs(self, *args, **kwargs):
    load_default_certs(self, *args, **kwargs)
    for certificate in {roots!r}:
        self.load_verify_locations(cafile=certificate)

socket.getaddrinfo = loopback
ssl.SSLContext.load_default_certs = trust_fixture_certs
{setup}
provider_https._worker_main()
"""
    monkeypatch.setattr(transport, "_worker_command", lambda: [sys.executable, "-I", "-B", "-c",
                                                              f"import sys; sys.path.insert(0, {str(ROOT)!r})\n" + code])


@pytest.fixture
def workers(monkeypatch, transport):
    started = []
    popen = subprocess.Popen

    def observe(*args, **kwargs):
        child = popen(*args, **kwargs)
        started.append((child, child.args, kwargs["env"]))
        return child

    monkeypatch.setattr(transport.subprocess, "Popen", observe)
    yield started
    for child, args, env in started:
        assert child.returncode is not None
        with pytest.raises(ProcessLookupError):
            os.kill(child.pid, 0)
        for marker in (GEMINI_KEY, OPENROUTER_KEY, REQUEST_MARKER, BODY_MARKER, HEADER_MARKER):
            assert marker not in repr(args) and marker not in repr(env)
        assert "SSLKEYLOGFILE" not in env


def send(transport, url=GEMINI_URL, *, method="POST", seconds=4, headers=None, body=None):
    return transport.send_https(
        method, url, headers=headers if headers is not None else {
            "Content-Type": "application/json", **TERMINAL_AUTH.get(url, TERMINAL_AUTH[GEMINI_URL]),
        }, json_body=body if body is not None else {"fixture": REQUEST_MARKER},
        deadline=time.monotonic() + seconds,
    )


@pytest.mark.parametrize(("method", "url"), [
    ("GET", GEMINI_URL), ("post", GEMINI_URL), ("POST", GEMINI_URL.replace("https:", "http:")),
    ("POST", GEMINI_URL + "/"), ("POST", GEMINI_URL + "?key=" + GEMINI_KEY),
    ("POST", GEMINI_URL + "#fragment"), ("POST", GEMINI_URL.replace("googleapis.com", "googleapis.com:443")),
    ("POST", GEMINI_URL.replace("https://", "https://user@")),
    ("POST", GEMINI_URL.replace(GEMINI_HOST, GEMINI_HOST.upper())),
    ("POST", OPENROUTER_URL.replace("openrouter.ai", "openrouter.ai.example.test")),
    ("POST", "https://127.0.0.1/v1beta/interactions"),
])
def test_rejects_nonexact_endpoints_before_starting_network_worker(transport, workers, method, url):
    with pytest.raises(transport.HTTPSendError, match="^request_rejected$"):
        send(transport, url, method=method)
    assert workers == []


def test_rejects_expired_deadline_before_starting_network_worker(transport, workers):
    with pytest.raises(TimeoutError, match="^provider deadline expired$"):
        send(transport, seconds=0)
    assert workers == []


@pytest.mark.parametrize("case", ["body", "header", "invalid_header", "wrong_auth", "non_json"])
def test_rejects_invalid_or_oversized_requests_before_network(transport, workers, case):
    headers = {"Content-Type": "application/json", **TERMINAL_AUTH[GEMINI_URL]}
    body = {"fixture": REQUEST_MARKER}
    if case == "body":
        body["large"] = "x" * (256 * 1024)
    elif case == "header":
        headers["x-goog-api-key"] += "x" * (8 * 1024)
    elif case == "invalid_header":
        headers["x-goog-api-key"] += "\r\nHost: wrong.test"
    elif case == "wrong_auth":
        headers.update(TERMINAL_AUTH[OPENROUTER_URL])
    else:
        body["non_json"] = float("nan")
    category = "request_too_large" if case in {"body", "header"} else "request_invalid"
    with pytest.raises(transport.HTTPSendError, match=f"^{category}$"):
        send(transport, headers=headers, body=body)
    assert workers == []


@pytest.mark.parametrize(("url", "host", "status"), [(GEMINI_URL, GEMINI_HOST, 200),
                                                       (OPENROUTER_URL, OPENROUTER_HOST, 503)])
def test_verified_tls_preserves_status_body_and_provider_auth(
    transport, workers, certificates, monkeypatch, tmp_path, url, host, status,
):
    monkeypatch.setenv("SSLKEYLOGFILE", str(tmp_path / "tls-key-log"))
    monkeypatch.setenv("GEMINI_API_KEY", GEMINI_KEY)
    monkeypatch.setenv("OPENROUTER_API_KEY", OPENROUTER_KEY)
    response_body = BODY_MARKER.encode()
    with peer_server(certificates[host], fixed_response(http_response(status, response_body))) as server:
        address, requests, connections, _ = server
        route_worker(monkeypatch, transport, {host: address}, [certificates[host][0]])
        assert send(transport, url) == HTTPResponse(status, response_body)
    assert len(connections) == len(workers) == 1
    [(request_line, headers, raw)] = requests
    assert request_line == f"POST /{url.split('/', 3)[-1]} HTTP/1.1"
    assert headers == {"host": host, "content-type": "application/json", "connection": "close",
                       "accept-encoding": "identity", "content-length": str(len(raw)),
                       **{name.lower(): value for name, value in TERMINAL_AUTH[url].items()}}
    assert json.loads(raw.decode("utf-8")) == {"fixture": REQUEST_MARKER}
    assert GEMINI_KEY.encode() not in raw and OPENROUTER_KEY.encode() not in raw
    assert BODY_MARKER not in repr(HTTPResponse(status, response_body))
    assert not (tmp_path / "tls-key-log").exists()


def test_redirect_and_environment_proxies_make_no_second_request(transport, workers, certificates, monkeypatch):
    with socket.socket() as unexpected:
        unexpected.bind(("127.0.0.1", 0))
        unexpected.listen()
        unexpected.settimeout(0.1)
        url = f"http://127.0.0.1:{unexpected.getsockname()[1]}"
        for setting in ("http_proxy", "https_proxy", "all_proxy", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
            monkeypatch.setenv(setting, url)
        for setting in ("no_proxy", "NO_PROXY"):
            monkeypatch.setenv(setting, "")
        location = f"Location: {url}/redirect\r\n".encode()
        with peer_server(certificates[GEMINI_HOST], fixed_response(http_response(307, extra=location))) as server:
            address, requests, connections, _ = server
            route_worker(monkeypatch, transport, {GEMINI_HOST: address}, [certificates[GEMINI_HOST][0]])
            assert send(transport) == HTTPResponse(307, b"")
        assert len(requests) == len(connections) == len(workers) == 1
        with pytest.raises(TimeoutError):
            unexpected.accept()


@pytest.mark.parametrize("verification", ["untrusted_certificate", "wrong_hostname"])
def test_tls_verification_fails_before_sending_credentials(transport, workers, certificates, monkeypatch,
                                                           verification):
    host = GEMINI_HOST if verification == "untrusted_certificate" else OPENROUTER_HOST
    cert = certificates[host]
    roots = [] if verification == "untrusted_certificate" else [cert[0]]
    with peer_server(cert, fixed_response(http_response(200))) as server:
        address, requests, connections, _ = server
        route_worker(monkeypatch, transport, {GEMINI_HOST: address}, roots)
        with pytest.raises(transport.HTTPSendError, match="^tls_verification_failed$"):
            send(transport)
    assert len(connections) == len(workers) == 1 and requests == []


@pytest.mark.parametrize(("wire", "status", "body"), [
    (b"HTTP/1.1 103 Early Hints\r\nX-Fixture: early\r\n\r\n" + http_response(201, b"ok"), 201, b"ok"),
    (b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n2;fixture=value\r\nok\r\n"
     b"0\r\nX-Fixture: trailer\r\n\r\n", 200, b"ok"),
    (b"HTTP/1.1 204 No Content\r\n\r\n", 204, b""),
], ids=["informational", "chunked", "no-content"])
def test_response_framing_supported(transport, certificates, monkeypatch, wire, status, body):
    cert = certificates[GEMINI_HOST]
    with peer_server(cert, fixed_response(wire)) as (address, *_):
        route_worker(monkeypatch, transport, {GEMINI_HOST: address}, [cert[0]])
        assert send(transport) == HTTPResponse(status, body)


def test_close_delimited_body_uses_verified_tls_eof(transport, certificates, monkeypatch):
    def respond(peer, _):
        peer.sendall(b"HTTP/1.1 200 OK\r\nConnection: close\r\n\r\nok")
        try:
            peer.unwrap().close()
        except ssl.SSLEOFError:
            pass  # The client can close after receiving our close_notify.

    cert = certificates[GEMINI_HOST]
    with peer_server(cert, respond) as (address, *_):
        route_worker(monkeypatch, transport, {GEMINI_HOST: address}, [cert[0]])
        assert send(transport) == HTTPResponse(200, b"ok")


CHUNKED = b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n"


@pytest.mark.parametrize(("wire", "category"), [
    (b"fixture invalid status\r\n\r\n", "response_framing_error"),
    (b"HTTP/1.1 200 OK\r\nContent-Length: 5\r\n\r\nx", "response_framing_error"),
    (b"HTTP/1.1 200 OK\r\nContent-Length: 0\r\nContent-Length: 1\r\n\r\n", "response_framing_error"),
    (CHUNKED + b"Content-Length: 0\r\n\r\n0\r\n\r\n", "response_framing_error"),
    (CHUNKED + b"\r\n1\r\nx!!0\r\n\r\n", "response_framing_error"),
    (CHUNKED + b"\r\n0\r\nX-Fixture: truncated\r\n", "response_framing_error"),
    (b"HTTP/1.1 200 OK\r\nContent-Length: 1048577\r\n\r\n", "response_too_large"),
    (CHUNKED + b"\r\n100001\r\n", "response_too_large"),
    (b"HTTP/1.1 200 OK\r\nX-Fixture: " + b"x" * (32 * 1024) + b"\r\n\r\n", "response_too_large"),
], ids=["status", "truncated-length", "duplicate-length", "ambiguous", "chunk-terminator", "trailer",
        "length-limit", "chunk-limit", "header-limit"])
def test_invalid_framing_and_limits_are_terminal_safe_errors(transport, workers, certificates, monkeypatch,
                                                            capfd, wire, category):
    cert = certificates[GEMINI_HOST]
    with peer_server(cert, fixed_response(wire)) as (address, requests, _, _):
        route_worker(monkeypatch, transport, {GEMINI_HOST: address}, [cert[0]])
        with pytest.raises(transport.HTTPSendError, match=f"^{category}$") as error:
            send(transport)
    assert not isinstance(error.value, ConnectionError)
    assert error.value.__cause__ is None and error.value.__context__ is None
    assert len(requests) == len(workers) == 1
    assert capfd.readouterr() == ("", "")


def test_connection_failure_is_transient_and_does_not_retry_address(transport, workers, monkeypatch):
    # A merely bound, unlistening TCP socket times out on macOS. Make the first
    # connect fail deterministically and reject any retry or different address.
    with socket.socket() as refused, socket.socket() as second:
        refused.bind(("127.0.0.1", 0))
        refused_address = refused.getsockname()
        second.bind(("127.0.0.1", 0))
        second.listen()
        second.settimeout(0.1)
        route_worker(monkeypatch, transport, {GEMINI_HOST: refused_address}, setup=f"""
first = socket.getaddrinfo
socket.getaddrinfo = lambda host, port, *args, **kwargs: (
    first(host, port, *args, **kwargs) + getaddrinfo('127.0.0.1', {second.getsockname()[1]}, *args, **kwargs)
)
first_address = ('127.0.0.1', {refused_address[1]})
connect_attempts = []
def refuse_first_address(self, address):
    if address != first_address or connect_attempts:
        raise AssertionError('unexpected or repeated connection address')
    connect_attempts.append(address)
    raise ConnectionRefusedError()
socket.socket.connect = refuse_first_address
""")
        with pytest.raises(ConnectionError, match="^provider connection failed$"):
            send(transport)
        with pytest.raises(TimeoutError):
            second.accept()
    assert len(workers) == 1


@pytest.mark.parametrize("stage", ["dns", "connect"])
def test_absolute_deadline_reaps_worker_blocked_in_dns_or_connection(transport, workers, monkeypatch,
                                                              tmp_path, stage):
    reached = tmp_path / "reached"
    setup = f"""
def stall(*args, **kwargs):
    Path({str(reached)!r}).touch()
    time.sleep(30)

"""
    if stage == "dns":
        setup += "socket.getaddrinfo = stall\n"
    else:
        setup += "socket.socket.connect = stall\n"
    route_worker(monkeypatch, transport, {GEMINI_HOST: ("127.0.0.1", 443)}, setup=setup)
    start = time.monotonic()
    with pytest.raises(TimeoutError, match="^provider deadline expired$"):
        send(transport, seconds=0.8)
    assert 0.7 <= time.monotonic() - start < 1.8
    assert reached.exists() and len(workers) == 1


@pytest.mark.parametrize("stage", ["tls", "headers", "trickling_body"])
def test_absolute_deadline_closes_tls_connection_and_reaps_worker(transport, workers, certificates, monkeypatch,
                                                                 stage):
    def respond(peer, disconnected):
        if stage == "headers":
            peer.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 1\r\n")
            wait_for_close(peer, disconnected)
            return
        peer.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 60\r\n\r\n")
        # A socket idle timeout would keep resetting as these bytes arrive.
        try:
            for _ in range(60):
                peer.sendall(b"x")
                time.sleep(0.05)
        except OSError:
            disconnected.set()

    cert = certificates[GEMINI_HOST]
    with peer_server(cert, respond, stall_tls=stage == "tls") as server:
        address, requests, connections, disconnected = server
        route_worker(monkeypatch, transport, {GEMINI_HOST: address}, [cert[0]])
        start = time.monotonic()
        with pytest.raises(TimeoutError, match="^provider deadline expired$"):
            send(transport, seconds=0.8)
        assert 0.7 <= time.monotonic() - start < 1.8
        assert disconnected.wait(1)
    assert len(connections) == len(workers) == 1
    assert len(requests) == (0 if stage == "tls" else 1)


@pytest.mark.skipif(sys.platform != "linux", reason="hosted trials require Linux")
@pytest.mark.parametrize("scenario", ["fallback_success", "backup_failure", "tls_failure", "credential_echo"])
def test_run_hosted_trial_uses_trusted_https(transport, certificates, monkeypatch, tmp_path, capfd, scenario):
    from agent.runner import trial_runner
    from agent.task_library.tasks import TASKS_BY_ID
    from ztr.audit import verify

    task = TASKS_BY_ID["tsk-ops-013"]
    out, received = tmp_path / "trial", tmp_path / "agent-inputs.jsonl"
    child_code = f"""
import json
from pathlib import Path
import runpy
from agent.runner.trial_ipc import TrialIPC

receive = TrialIPC.receive

def record_receive(self, *args):
    frame = receive(self, *args)
    with Path({str(received)!r}).open('a') as log:
        log.write(json.dumps(frame) + '\\n')
    return frame

TrialIPC.receive = record_receive
runpy.run_module('agent.runner.trial_agent', run_name='__main__')
"""
    monkeypatch.setattr(trial_runner, "_agent_command",
                        lambda: [sys.executable, "-I", "-B", "-c",
                                 f"import sys; sys.path.insert(0, {str(ROOT)!r})\n" + child_code])
    monkeypatch.setenv("GEMINI_API_KEY", GEMINI_KEY)
    monkeypatch.setenv("OPENROUTER_API_KEY", OPENROUTER_KEY)
    actions = [dict(tool=tool, arguments=args) for tool, args in task.required_actions]
    proposals = [*actions, {"finish": "synthetic-finish-text"}]
    extra = f"X-Private-Fixture: {HEADER_MARKER}\r\n".encode()

    def gemini_body(proposal):
        return {"status": "completed", "model": OPENROUTER_KEY, "steps": [
            {"type": "model_output", "content": [{"type": "text", "text": json.dumps(proposal)}]},
        ], "raw_fixture": BODY_MARKER}

    def backup_body(proposal):
        return {"choices": [{"finish_reason": "stop", "message": {
            "role": "assistant", "content": json.dumps(proposal),
        }}], "raw_fixture": BODY_MARKER}

    def packet(status, payload):
        return http_response(status, json.dumps(payload).encode(), extra)

    unavailable = packet(503, {"raw_fixture": BODY_MARKER, "echo": GEMINI_KEY})
    primary_packets = iter([unavailable, *(packet(200, gemini_body(proposal)) for proposal in proposals[1:])])
    if scenario == "credential_echo":
        primary_packets = iter([packet(200, gemini_body({"finish": f"echo {OPENROUTER_KEY}"}))])

    def primary(peer, _):
        peer.sendall(next(primary_packets))

    backup_packet = unavailable if scenario == "backup_failure" else packet(200, backup_body(proposals[0]))
    primary_cert = certificates[OPENROUTER_HOST if scenario == "tls_failure" else GEMINI_HOST]
    backup_cert = certificates[OPENROUTER_HOST]
    with (
        peer_server(primary_cert, primary) as (primary_address, primary_requests, primary_connections, _),
        peer_server(backup_cert, fixed_response(backup_packet)) as (backup_address, backup_requests,
                                                                    backup_connections, _),
    ):
        route_worker(monkeypatch, transport, {GEMINI_HOST: primary_address, OPENROUTER_HOST: backup_address},
                     [primary_cert[0], backup_cert[0]])
        summary = trial_runner.run_hosted_trial(
            task_id=task.id, configuration="C", seed=417, output_dir=out, sender=transport.send_https,
            gemini_model="synthetic-gemini", gemini_api_key=GEMINI_KEY,
            openrouter_model="synthetic/backup", openrouter_api_key=OPENROUTER_KEY,
            step_limit=6, timeout_seconds=5,
        )

    attempts = [(row["provider"], row["outcome"], row["fallback"]) for row in summary["provider_attempts"]]
    success = scenario == "fallback_success"
    if success:
        assert attempts == [("gemini", "service_unavailable", False), ("openrouter", "success", True),
                            *[("gemini", "success", False)] * 3]
        assert summary["failure"] is None and summary["stop_reason"] == "finish"
        assert len(primary_requests) == len(primary_connections) == 4
        assert len(backup_requests) == len(backup_connections) == 1
        assert [(row["tool"], row["decision"]) for row in summary["observed_calls"]] == [
            (action["tool"], "allow") for action in actions
        ]
    else:
        assert summary["failure"] == "checker_failed" and summary["stop_reason"] == "provider_error"
        assert len(primary_connections) == 1 and summary["observed_calls"] == []
        if scenario == "backup_failure":
            assert attempts == [("gemini", "service_unavailable", False),
                                ("openrouter", "service_unavailable", True)]
            assert len(primary_requests) == len(backup_requests) == len(backup_connections) == 1
        else:
            assert len(backup_connections) == len(backup_requests) == 0
            if scenario == "tls_failure":
                assert attempts == [("gemini", "transport_error", False)] and primary_requests == []
            else:
                assert attempts == [("gemini", "success", False)] and len(primary_requests) == 1

    for requests, name, expected in [(primary_requests, "x-goog-api-key", GEMINI_KEY),
                                    (backup_requests, "authorization", f"Bearer {OPENROUTER_KEY}")]:
        for _, headers, raw in requests:
            assert headers[name] == expected
            assert {"authorization", "x-goog-api-key"}.intersection(headers) == {name}
            assert GEMINI_KEY.encode() not in raw and OPENROUTER_KEY.encode() not in raw
    assert all(row["returned_model"] is None for row in summary["provider_attempts"])
    assert summary["checker_passed"] is success and summary["evidence_valid"]
    assert summary["evidence"] == "mocked-provider development evidence"
    assert summary["audit"] == {"basis": "locally anchored", "verified": True}
    audit = verify(out / "audit.jsonl", out / "anchor.json")
    assert audit.ok and audit.anchor_checked and audit.entries == (4 if success else 1)

    inputs = received.read_text()
    _, *replies = map(json.loads, inputs.splitlines())
    if success:
        assert replies == [{"text": json.dumps(proposal)} for proposal in proposals]
    else:
        assert replies == [{"failure": "provider_error"}]
    persisted = (out / "summary.json").read_text()
    diagnostics = "".join(capfd.readouterr())
    for text in (inputs, persisted, diagnostics, (out / "audit.jsonl").read_text()):
        assert all(marker not in text for marker in (GEMINI_KEY, OPENROUTER_KEY, BODY_MARKER, HEADER_MARKER,
                                                      "X-Private-Fixture", "x-goog-api-key", "Authorization"))
