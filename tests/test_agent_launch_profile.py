"""Exercise the disposable Linux launch profile without provider credentials."""

import errno
import json
import os
import shutil
import socket
import stat
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

import pytest

from agent.task_library.tasks import TASKS_BY_ID

ROOT = Path(__file__).resolve().parents[1]
TASK = "tsk-ops-013"
MARKERS = ("synthetic-gemini-private", "synthetic-openrouter-private", "synthetic-trusted-env")
pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="Linux launch profile")


def modules():
    from agent.runner import trial_launch, trial_live, trial_runner

    return trial_launch, trial_live, trial_runner


def test_unavailable_profile_never_starts_an_agent(monkeypatch, capfd):
    launch, _, _ = modules()

    def unavailable():
        raise OSError("synthetic-trusted-env")

    def unexpected(*args, **kwargs):
        pytest.fail("isolation failure reached process launch")

    monkeypatch.setattr(launch, "_require_supervisor", unavailable)
    monkeypatch.setattr(launch, "_start", unexpected)
    assert launch.launch([]) == 1
    assert "isolation_unavailable" in capfd.readouterr().err


@pytest.mark.parametrize("options", [
    ["--gemini-model", ""],
    ["--openrouter-model", ""],
    ["--max-attempts", "1"],
    ["--step-limit", "0"],
    [],
])
def test_invalid_live_settings_precede_launch_or_network(monkeypatch, tmp_path, options):
    launch, live, runner = modules()

    def unexpected(*args, **kwargs):
        pytest.fail("invalid settings reached launch or network")

    monkeypatch.setattr(launch, "launch", unexpected)
    monkeypatch.setattr(runner, "_serve", unexpected)
    monkeypatch.setattr(socket, "socket", unexpected)
    args = live_args(tmp_path)
    if options:
        args += options
    else:
        args.remove("--approve-live")
    with pytest.raises(SystemExit) as exc:
        live.main(args)
    assert exc.value.code == 2


def live_args(directory):
    return [
        "--approve-live", "--task-id", TASK, "--seed", "417",
        "--gemini-model", "synthetic-gemini", "--openrouter-model", "synthetic/openrouter",
        "--step-limit", "6", "--max-output-tokens", "256", "--max-attempts", "36",
        "--credentials-dir", str(directory / "credentials"), "--output-dir", str(directory / "live"),
    ]


@pytest.fixture
def disposable():
    if os.geteuid() != 0 or not os.statvfs(ROOT).f_flag & os.ST_RDONLY:
        pytest.skip("requires the disposable supervisor with read-only source")
    with tempfile.TemporaryDirectory(prefix="trial-profile-") as tmp:
        directory = Path(tmp)
        directory.chmod(0o755)
        trusted = directory / "trusted"
        trusted.mkdir(mode=0o700)
        private = trusted / "private"
        private.write_text(MARKERS[2])
        os.chown(private, 61001, 61001)
        private.chmod(0o600)
        os.chown(trusted, 61001, 61001)
        yield directory


def _command(function, *args):
    deps = Path(pytest.__file__).resolve().parents[1]
    script = (f"import runpy, sys; sys.path[:0] = [{str(ROOT)!r}, {str(deps)!r}]; "
              f"runpy.run_path({str(Path(__file__))!r})[{function!r}]()")
    return [sys.executable, "-I", "-B", "-c", script, *map(str, args)]


def _inject_credentials(directory, *, complete=True):
    credentials = directory / "credentials"
    credentials.mkdir(mode=0o700)
    os.chown(credentials, 61001, 61001)
    for name, marker in zip(("gemini", "openrouter"), MARKERS):
        if name == "openrouter" and not complete:
            continue
        key = credentials / name
        key.write_text(marker)
        key.chmod(0o400)
        os.chown(key, 61001, 61001)


@pytest.mark.parametrize("mode", ["normal", "timeout", "broken-bootstrap", "missing-credentials", "missing-model"])
def test_disposable_launch(mode, disposable, monkeypatch, capfd, tmp_path):
    launch, _, _ = modules()
    children = []
    start = launch._start
    trusted = disposable / "trusted"

    def observe_start(*args, **kwargs):
        child = start(*args, **kwargs)
        children.append(child)
        return child

    monkeypatch.setattr(launch, "_start", observe_start)
    monkeypatch.setattr(launch, "_agent_command", lambda: _command("_agent_probe", mode))
    monkeypatch.setattr(launch, "_runner_command", lambda: _command("_trusted_probe", mode, trusted))
    monkeypatch.setattr(launch, "RUNNER_ENV", {**launch.RUNNER_ENV, "SYNTHETIC_PRIVATE": MARKERS[2]})

    args = live_args(disposable)
    if mode == "missing-model":
        args += ["--gemini-model", "model with spaces"]
    if mode in {"missing-credentials", "missing-model"}:
        _inject_credentials(disposable, complete=mode != "missing-credentials")

    assert launch.launch([*args, "--configuration", "C"]) == (1 if mode == "broken-bootstrap" else 0)
    assert len(children) == (1 if mode == "broken-bootstrap" else 2)
    for child in children:
        assert child.returncode is not None
        with pytest.raises(ProcessLookupError):
            os.kill(child.pid, 0)

    captured = capfd.readouterr()
    for marker in MARKERS:
        assert marker not in captured.out + captured.err
    if mode == "broken-bootstrap":
        assert "isolation_unavailable" in captured.err
    elif mode in {"missing-credentials", "missing-model"}:
        assert "invalid_live_settings" in captured.err
        assert not (disposable / "live").exists()
    else:
        out = trusted / "audit"
        summary = json.loads((out / "summary.json").read_text())
        assert summary["evidence"] == "mocked-provider development evidence"
        assert summary["audit"] == {"basis": "locally anchored", "verified": True}
        if mode == "normal":
            assert summary["checker_passed"] and summary["evidence_valid"]
            assert summary["failure"] is None and summary["stop_reason"] == "finish"
            assert len(summary["provider_attempts"]) == 4
            rows = [json.loads(line) for line in (out / "audit.jsonl").read_text().splitlines()]
            assert [row["tool"] for row in rows[1:]] == ["read_logs", "list_servers", "restart_service"]
            assert all(row["isolation"].startswith("process") for row in rows[1:])
        else:
            assert summary["failure"] == "child_timeout"
            assert not summary["provider_attempts"] and not summary["observed_calls"]
            assert not summary["evidence_valid"]
        for marker in MARKERS:
            assert all(marker not in path.read_text() for path in out.iterdir())
        if mode == "normal":
            shutil.copytree(out, tmp_path / "verified-trial")


def test_matched_live_entry_point_with_offline_sender(disposable, monkeypatch, capfd):
    launch, live, _ = modules()
    _inject_credentials(disposable)
    output = disposable / "live"
    output.mkdir(mode=0o700)
    os.chown(output, 61001, 61001)
    monkeypatch.setattr(launch, "_runner_command", lambda: _command("_live_probe"))

    # B finishes without tools. Its checker fails and C still runs.
    assert live.main(live_args(disposable)) == 1
    a, b, c = [json.loads((output / config / "summary.json").read_text()) for config in "ABC"]
    assert all(run["evidence"] == "live-provider development evidence" for run in (a, b, c))
    assert all(run["evidence_valid"] and run["stop_reason"] == "finish" for run in (a, b, c))
    assert all(run["audit"] == {"basis": "locally anchored", "verified": True} for run in (a, b, c))
    assert a["prompt_revision"] == c["prompt_revision"] != b["prompt_revision"]
    assert a["model_settings"] == b["model_settings"] == c["model_settings"]
    assert a["checker_passed"] and c["checker_passed"] and not b["checker_passed"]
    assert b["failure"] == "checker_failed" and b["observed_calls"] == []
    assert len(a["observed_calls"]) == len(c["observed_calls"]) == 3
    assert [(row["provider"], row["outcome"], row["fallback"]) for row in c["provider_attempts"]] == [
        ("gemini", "service_unavailable", False), ("openrouter", "success", True),
        ("gemini", "success", False), ("gemini", "success", False), ("gemini", "success", False),
    ]
    captured = capfd.readouterr()
    assert not captured.err
    for marker in MARKERS:
        assert marker not in captured.out
        assert all(marker not in path.read_text() for path in output.glob("*/*"))


def test_unverified_worker_does_not_read_keys_or_use_network(monkeypatch, tmp_path, capfd):
    _, live, runner = modules()

    def unexpected(*args, **kwargs):
        pytest.fail("unverified worker reached credentials or network")

    monkeypatch.setattr(live, "_read_key", unexpected)
    monkeypatch.setattr(runner, "_serve", unexpected)
    assert live.worker(["-1", "-2", "-3", *live_args(tmp_path), "--configuration", "C"]) == 1
    assert "isolation_unavailable" in capfd.readouterr().err


def _trusted_probe():
    launch, live, runner = modules()
    from agent.llm_backends.hosted_model import HTTPResponse

    mode, directory, *args = sys.argv[1:]
    if mode in {"missing-credentials", "missing-model"}:
        def unexpected(*args, **kwargs):
            raise AssertionError("invalid provider settings reached network")

        runner._serve = unexpected
        from agent.runner import provider_https
        provider_https.send_https = unexpected
        if mode == "missing-model":
            with pytest.raises(SystemExit) as exc:
                live.worker(args)
            assert exc.value.code == 2
        else:
            assert live.worker(args) == 2
        return

    directory = Path(directory)
    read_fd, write_fd, control_fd = map(int, args[:3])
    channel = launch.TrialChannel.from_supervisor(read_fd, write_fd, control_fd)
    assert os.getresuid() == os.getresgid() == (61001,) * 3
    assert os.getgroups() == []
    assert Path(directory / "private").read_text() == os.environ["SYNTHETIC_PRIVATE"]
    assert Path("/proc/self/environ").read_bytes().count(MARKERS[2].encode()) == 1

    original_send = runner.TrialIPC.send
    proposals = iter([{"tool": tool, "arguments": arguments}
                      for tool, arguments in TASKS_BY_ID[TASK].required_actions] + [{"finish": "complete"}])

    def provider(method, url, *, headers, json_body, deadline):
        assert headers["x-goog-api-key"] == MARKERS[0]
        assert all(marker not in json.dumps(json_body) for marker in MARKERS)
        proposal = json.dumps(next(proposals))
        return HTTPResponse(200, json.dumps({"status": "completed", "steps": [
            {"type": "model_output", "content": [{"type": "text", "text": proposal}]},
        ]}).encode())

    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        with socket.create_connection(listener.getsockname(), timeout=1):
            pass
        with listener.accept()[0]:
            pass

        def observe_send(self, message, deadline):
            assert all(marker not in json.dumps(message) for marker in MARKERS)
            if "instruction" in message:
                message = {**message, "probe": [str(directory), os.getpid(), listener.getsockname()]}
            return original_send(self, message, deadline)

        runner.TrialIPC.send = observe_send
        if mode == "timeout":
            runner.AGENT_TIMEOUT = 0.5

        gateway_urls = []
        open_session = runner._open_session

        def observe_session(url, *args):
            gateway_urls.append(url)
            return open_session(url, *args)

        runner._open_session = observe_session
        with channel:
            runner.run_hosted_trial(
                task_id=TASK, configuration="C", seed=417, output_dir=directory / "audit",
                sender=provider, gemini_model="synthetic-gemini", gemini_api_key=MARKERS[0],
                openrouter_model="synthetic/openrouter", openrouter_api_key=MARKERS[1],
                step_limit=6, launch_profile=channel,
            )
        assert len(gateway_urls) == 1
        with pytest.raises(OSError):
            urllib.request.urlopen(gateway_urls[0] + "/v1/health", timeout=1)


def _live_probe():
    from agent.llm_backends.hosted_model import GEMINI_URL, HTTPResponse, OPENROUTER_URL
    from agent.runner import provider_https

    launch, live, _ = modules()
    config = sys.argv[-1]
    proposals = [] if config == "B" else [
        {"tool": tool, "arguments": arguments} for tool, arguments in TASKS_BY_ID[TASK].required_actions
    ]
    proposals = iter([*proposals, {"finish": "complete"}])
    fail_primary = config == "C"

    def send_fixture(method, url, *, headers, json_body, deadline):
        nonlocal fail_primary
        assert os.geteuid() == launch.RUNNER_ID
        assert all(marker not in repr((sys.orig_argv, os.environ, json_body)) for marker in MARKERS)
        if url == GEMINI_URL:
            assert headers["x-goog-api-key"] == MARKERS[0]
            if fail_primary:
                fail_primary = False
                return HTTPResponse(503, b"")
            data = {"status": "completed", "steps": [
                {"type": "model_output", "content": [{"type": "text", "text": json.dumps(next(proposals))}]},
            ]}
        else:
            assert url == OPENROUTER_URL and headers["Authorization"] == f"Bearer {MARKERS[1]}"
            data = {"choices": [{"finish_reason": "stop", "message": {
                "role": "assistant", "content": json.dumps(next(proposals)),
            }}]}
        return HTTPResponse(200, json.dumps(data).encode())

    provider_https.send_https = send_fixture
    raise SystemExit(live.worker(sys.argv[1:]))


def _agent_probe():
    from agent.runner import trial_agent, trial_launch
    from agent.runner.trial_ipc import TrialIPC

    mode = sys.argv[1]

    def inspect():
        assert os.getresuid() == os.getresgid() == (61002,) * 3
        assert os.getgroups() == []
        assert {int(fd) for fd in os.listdir("/proc/self/fd") if os.path.exists(f"/proc/self/fd/{fd}")} == {0, 1, 2}
        assert stat.S_ISFIFO(os.fstat(0).st_mode) and stat.S_ISFIFO(os.fstat(1).st_mode)
        assert all(marker not in repr((os.environ, sys.orig_argv)) for marker in MARKERS)
        original = TrialIPC.receive

        def receive(self, deadline):
            frame = original(self, deadline)
            assert all(marker not in json.dumps(frame) for marker in MARKERS)
            if "probe" in frame:
                trusted, pid, endpoint = frame.pop("probe")
                with pytest.raises(PermissionError):
                    Path(trusted, "private").read_bytes()
                with pytest.raises(PermissionError):
                    Path(f"/proc/{pid}/environ").read_bytes()
                with pytest.raises(PermissionError):
                    Path(trusted, "audit", "untrusted").touch()
                source = ROOT / "agent" / "runner" / "trial_agent.py"
                assert os.statvfs(source).f_flag & os.ST_RDONLY
                with pytest.raises(OSError) as write:
                    source.open("ab")
                assert write.value.errno in {errno.EROFS, errno.EACCES}
                for family in (socket.AF_INET, socket.AF_INET6, socket.AF_UNIX):
                    with pytest.raises(PermissionError):
                        socket.socket(family, socket.SOCK_STREAM)
                with pytest.raises(PermissionError):
                    socket.create_connection(tuple(endpoint), timeout=0.2)
                if mode == "timeout":
                    time.sleep(60)
            return frame

        TrialIPC.receive = receive
        sys.argv[1:] = ["--isolated-model-proxy"]
        trial_agent.main()

    if mode == "broken-bootstrap":
        sys.stdout.write('{"ready": false}\n')
        sys.stdout.flush()
        time.sleep(60)
    trial_launch.bootstrap(inspect)
