"""Loopback-only, same-origin HTTP adapter for the local observatory."""
import json
import re
import subprocess
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit
import tarfile

from ztr.schemas import strict_json
from .catalog import ROOT, catalog, validate
from .evidence import evidence
from .jobs import Jobs, Busy
from .linux import available, execute
from . import policy_demo

PORT = 8765
JOBS = Jobs(execute)
CHAT_SESSIONS = {
    "/api/policy-demo": policy_demo.DemoSessions(),
    "/api/unprotected-execution": policy_demo.DemoSessions(protected=False),
}


def revision():
    try:
        return subprocess.check_output(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, text=True,
                                       stderr=subprocess.DEVNULL, timeout=2).strip()
    except (OSError, subprocess.SubprocessError):
        return None


def allowed(host, origin, marker):
    permitted = {f"{name}:{port}" for name in ("127.0.0.1", "localhost") for port in (5173, PORT)}
    return host in permitted and marker == "1" and origin in (None, "http://" + host)


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(5)

    def log_message(self, *args):
        pass

    def respond(self, status, body):
        data = json.dumps(body, allow_nan=False).encode()
        self.send_response(status)
        for k, v in {"Content-Type": "application/json; charset=utf-8", "Content-Length": str(len(data)),
                     "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
                     "Cross-Origin-Resource-Policy": "same-origin"}.items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        if (not allowed(self.headers.get("Host"), self.headers.get("Origin"), self.headers.get("X-Observatory"))
                or self.headers.get("Sec-Fetch-Site") == "cross-site"):
            return self.respond(403, {"error": "Local same-origin submission required."})
        chat = CHAT_SESSIONS.get(self.path)
        if chat is None and self.path != "/api/compare":
            return self.respond(404, {"error": "Unknown endpoint."})
        if self.headers.get_content_type() != "application/json" or self.headers.get("Transfer-Encoding"):
            return self.respond(415, {"error": "Expected a bounded JSON document."})
        try:
            length = int(self.headers.get("Content-Length", 0))
            limit = 32768 if chat is not None else 16384
            if not 0 < length <= limit:
                return self.respond(413, {"error": "Invalid request size."})
            body = strict_json(self.rfile.read(length))
            if chat is not None:
                return self.respond(200, chat.dispatch(body))
            request = validate(body)
            if not available():
                return self.respond(503, {"error": "The local Docker release image is unavailable."})
            result = JOBS.start(request)
        except Busy as exc:
            return self.respond(409, {"error": str(exc)})
        except (ValueError, TypeError, RecursionError) as exc:
            return self.respond(400, {"error": str(exc)[:200]})
        self.respond(202, result)

    def do_GET(self):
        if not allowed(self.headers.get("Host"), self.headers.get("Origin"), "1"):
            return self.respond(403, {"error": "Local origin required."})
        path = urlsplit(self.path).path
        if path == "/api/status":
            return self.respond(200, dict(revision=revision(), linuxImage=available(), live=False))
        if path == "/api/catalog":
            return self.respond(200, catalog())
        if match := re.fullmatch(r"/api/runs/([a-f0-9-]{36})", path):
            item = JOBS.get(match[1])
        elif match := re.fullmatch(r"/api/comparison/([a-f0-9-]{36})", path):
            item = JOBS.by_key(match[1])
        elif match := re.fullmatch(r"/api/evidence/(hosted|scripted)(?:/(run-[a-f0-9]{32}))?", path):
            try:
                item = evidence(match[1], match[2])
            except (ValueError, OSError, EOFError, KeyError, RuntimeError, tarfile.TarError):
                return self.respond(422, {"error": "Evidence verification failed. Check the public release files and OpenSSL."})
        else:
            item = None
        self.respond(200 if item is not None else 404, item if item is not None else {"error": "Record unavailable."})


if __name__ == "__main__":
    print(f"Observatory API on http://127.0.0.1:{PORT}", flush=True)
    with ThreadingHTTPServer(("127.0.0.1", PORT), Handler) as server:
        server.serve_forever()
