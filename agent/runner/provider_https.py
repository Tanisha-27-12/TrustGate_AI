"""Single-attempt HTTPS transport for the trusted hosted trial runner."""

from enum import IntEnum
from http.client import HTTPConnection
import json
import math
from pathlib import Path
import re
import socket
import ssl
import subprocess
import sys
import time
from urllib.parse import urlsplit

from agent.llm_backends.hosted_model import GEMINI_URL, OPENROUTER_URL, HTTPResponse

MAX_REQUEST_BYTES = 256 * 1024
MAX_AUTH_BYTES = 8 * 1024
MAX_FRAMING_BYTES = 32 * 1024
MAX_RESPONSE_BYTES = 1024 * 1024
_ROOT = Path(__file__).resolve().parents[2]
_AUTH_HEADERS = {GEMINI_URL: "x-goog-api-key", OPENROUTER_URL: "Authorization"}
_STATUS_LINE = re.compile(rb"HTTP/1\.[01] ([1-5][0-9]{2})(?: [\t\x20-\x7e\x80-\xff]*)?")
_HEADER_LINE = re.compile(rb"([!#$%&'*+.^_`|~0-9A-Za-z-]+):([\t\x20-\x7e\x80-\xff]*)")
_CHUNK_SIZE = re.compile(rb"([0-9A-Fa-f]+)(?:;[\t\x20-\x7e\x80-\xff]*)?")


class HTTPSendError(RuntimeError):
    """A terminal transport failure with a fixed, safe diagnostic."""

    def __init__(self, category: str):
        super().__init__(category)
        self.category = category


class _WorkerExit(IntEnum):
    # The worker sends fixed failure codes over its exit status, with no exception text.
    timeout = 10
    connection_error = 11
    tls_verification_failed = 12
    tls_error = 13
    response_framing_error = 14
    response_too_large = 15
    transport_error = 16


def _remaining(deadline: float) -> float:
    seconds = deadline - time.monotonic()
    if not math.isfinite(seconds) or seconds <= 0:
        raise TimeoutError("provider deadline expired")
    return seconds


def _request_auth(url, headers):
    name = _AUTH_HEADERS[url].lower()
    if not isinstance(headers, dict) or len(headers) != 2 or not all(isinstance(k, str) for k in headers):
        raise HTTPSendError("request_invalid")
    fields = {key.lower(): value for key, value in headers.items()}
    value = fields.get(name)
    if fields.get("content-type") != "application/json" or not isinstance(value, str):
        raise HTTPSendError("request_invalid")
    if len(value) > MAX_AUTH_BYTES:
        raise HTTPSendError("request_too_large")
    prefix = "Bearer " if url == OPENROUTER_URL else ""
    if not value.startswith(prefix) or not re.fullmatch(r"[!-~]+", value[len(prefix):]):
        raise HTTPSendError("request_invalid")
    return value


def _request_bytes(body):
    if isinstance(body, dict):
        try:
            return json.dumps(body, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
        except (ValueError, TypeError, RecursionError):
            pass
    raise HTTPSendError("request_invalid")


def _worker_command():
    return [sys.executable, "-E", "-B", "-s", "-m", "agent.runner.provider_https"]


def _exchange(data, deadline):
    _remaining(deadline)
    try:
        with subprocess.Popen(
            _worker_command(), cwd=_ROOT, env={"LANG": "C.UTF-8"},
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        ) as worker:
            try:
                reply, _ = worker.communicate(data, timeout=_remaining(deadline))
            finally:
                if worker.poll() is None:
                    worker.kill()
                    worker.wait()
            return worker.returncode, reply
    except subprocess.TimeoutExpired:
        return _WorkerExit.timeout, b""
    except OSError:
        return _WorkerExit.transport_error, b""


def send_https(method: str, url: str, *, headers: dict[str, str], json_body: dict,
               deadline: float) -> HTTPResponse:
    """Implement HTTPSender using the runner's absolute monotonic deadline."""
    if method != "POST" or url not in _AUTH_HEADERS:
        raise HTTPSendError("request_rejected")
    _remaining(deadline)
    auth = _request_auth(url, headers)
    body = _request_bytes(json_body)
    if len(body) > MAX_REQUEST_BYTES:
        raise HTTPSendError("request_too_large")
    envelope = json.dumps([url, auth, deadline], allow_nan=False).encode("ascii") + b"\n"
    code, reply = _exchange(envelope + body, deadline)
    _remaining(deadline)
    if code == _WorkerExit.timeout:
        raise TimeoutError("provider deadline expired")
    if code == _WorkerExit.connection_error:
        raise ConnectionError("provider connection failed")
    if code != 0:
        try:
            category = _WorkerExit(code).name
        except ValueError:
            category = "transport_error"
        raise HTTPSendError(category)
    if not re.fullmatch(rb"[1-5][0-9]{2}", reply[:3]):
        raise HTTPSendError("transport_error")
    if len(reply) > MAX_RESPONSE_BYTES + 3:
        raise HTTPSendError("response_too_large")
    return HTTPResponse(int(reply[:3]), reply[3:])


class _ResponseReader:
    """Read one HTTP response with strict, bounded message framing."""

    def __init__(self, stream):
        self.stream = stream
        self.framing_left = MAX_FRAMING_BYTES

    def line(self):
        line = self.stream.readline(self.framing_left + 1)
        self.framing_left -= len(line)
        if self.framing_left < 0:
            raise HTTPSendError("response_too_large")
        if not line.endswith(b"\r\n"):
            raise HTTPSendError("response_framing_error")
        return line[:-2]

    def headers(self):
        framing = {}
        while line := self.line():
            match = _HEADER_LINE.fullmatch(line)
            if match is None:
                raise HTTPSendError("response_framing_error")
            name = match[1].lower()
            if name in (b"content-length", b"transfer-encoding"):
                if name in framing:
                    raise HTTPSendError("response_framing_error")
                framing[name] = match[2].strip().lower()
        return framing

    def exact(self, size):
        data = self.stream.read(size)
        if len(data) != size:
            raise HTTPSendError("response_framing_error")
        return data

    def chunked(self):
        body = bytearray()
        while True:
            match = _CHUNK_SIZE.fullmatch(self.line())
            if match is None:
                raise HTTPSendError("response_framing_error")
            # The framing limit also bounds the work of parsing chunk sizes.
            size = int(match[1], 16)
            if size == 0:
                if self.headers():
                    raise HTTPSendError("response_framing_error")
                return bytes(body)
            if size > MAX_RESPONSE_BYTES - len(body):
                raise HTTPSendError("response_too_large")
            body.extend(self.exact(size))
            if self.exact(2) != b"\r\n":
                raise HTTPSendError("response_framing_error")

    def read(self):
        while True:
            status_line = _STATUS_LINE.fullmatch(self.line())
            if status_line is None:
                raise HTTPSendError("response_framing_error")
            status = int(status_line[1])
            headers = self.headers()
            if status >= 200 or status == 101:
                return HTTPResponse(status, self.body(status, headers))

    def body(self, status, headers):
        length = headers.get(b"content-length")
        encoding = headers.get(b"transfer-encoding")
        if encoding is not None and (encoding != b"chunked" or length is not None):
            raise HTTPSendError("response_framing_error")
        if length is not None and not length.isdigit():
            raise HTTPSendError("response_framing_error")
        if status in (101, 204, 304):
            return b""
        if encoding is not None:
            return self.chunked()
        if length is not None:
            digits = length.lstrip(b"0")
            if len(digits) > len(str(MAX_RESPONSE_BYTES)):
                raise HTTPSendError("response_too_large")
            size = int(digits or b"0")
            if size > MAX_RESPONSE_BYTES:
                raise HTTPSendError("response_too_large")
            return self.exact(size)
        data = self.stream.read(MAX_RESPONSE_BYTES + 1)
        if len(data) > MAX_RESPONSE_BYTES:
            raise HTTPSendError("response_too_large")
        return data


def _request(url, auth, body, deadline):
    endpoint = urlsplit(url)
    host = endpoint.hostname
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    try:
        context.load_default_certs()
    except OSError:
        raise HTTPSendError("tls_error") from None
    _remaining(deadline)
    addresses = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM, proto=socket.IPPROTO_TCP)
    if not addresses:
        raise ConnectionError("provider connection failed")
    # One address, one socket, and one request. The hosted adapters own fallback.
    family, kind, proto, _, address = addresses[0]
    with socket.socket(family, kind, proto) as raw:
        raw.settimeout(_remaining(deadline))
        raw.connect(address)
        raw.settimeout(_remaining(deadline))
        with context.wrap_socket(raw, server_hostname=host, suppress_ragged_eofs=False) as tls:
            tls.settimeout(_remaining(deadline))
            # Attach the already-verified socket so HTTPConnection only writes the request.
            http = HTTPConnection(host)
            http.sock = tls
            http.request("POST", endpoint.path, body, {
                "Content-Type": "application/json", _AUTH_HEADERS[url]: auth, "Connection": "close",
            })
            tls.settimeout(_remaining(deadline))
            with tls.makefile("rb") as stream:
                try:
                    return _ResponseReader(stream).read()
                except ssl.SSLEOFError:
                    raise HTTPSendError("response_framing_error") from None


def _worker_main():
    try:
        url, auth, deadline = json.loads(sys.stdin.buffer.readline(2 * MAX_AUTH_BYTES + 1024))
        body = sys.stdin.buffer.read(MAX_REQUEST_BYTES + 1)
        if url not in _AUTH_HEADERS or len(body) > MAX_REQUEST_BYTES:
            raise HTTPSendError("transport_error")
        _remaining(deadline)
        response = _request(url, auth, body, deadline)
        _remaining(deadline)
        sys.stdout.buffer.write(str(response.status).encode("ascii") + response.body)
    except TimeoutError:
        raise SystemExit(_WorkerExit.timeout) from None
    except ssl.SSLCertVerificationError:
        raise SystemExit(_WorkerExit.tls_verification_failed) from None
    except ssl.SSLError:
        raise SystemExit(_WorkerExit.tls_error) from None
    except HTTPSendError as error:
        raise SystemExit(_WorkerExit[error.category]) from None
    except OSError:
        raise SystemExit(_WorkerExit.connection_error) from None
    except Exception:
        raise SystemExit(_WorkerExit.transport_error) from None


if __name__ == "__main__":
    _worker_main()
