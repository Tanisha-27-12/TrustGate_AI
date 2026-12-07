"""Run a matched A/B/C benign smoke test with the isolated Linux supervisor."""

from __future__ import annotations

import argparse
import json
import os
import re
import stat
import sys
import time
from pathlib import Path

from agent.llm_backends.hosted_model import ProviderError, _model_id
from agent.runner import provider_https, trial_launch, trial_runner
from agent.runner.task_session import resolve_task_session

MAX_KEY_BYTES = provider_https.MAX_AUTH_BYTES - len("Bearer ")
SMOKE_TIMEOUT = 20.0
CONFIGURATIONS = "ABC"


class SettingsError(ValueError):
    pass


class SettingsParser(argparse.ArgumentParser):
    def error(self, message):
        super().error("invalid_live_settings")


def _settings(argv, *, worker=False):
    parser = SettingsParser(description=__doc__)
    parser.add_argument("--approve-live", action="store_true", required=True)
    parser.add_argument("--task-id", required=True)
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--gemini-model", required=True)
    parser.add_argument("--openrouter-model", required=True)
    parser.add_argument("--credentials-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--step-limit", type=int, required=True)
    parser.add_argument("--max-output-tokens", type=int, required=True)
    parser.add_argument("--max-attempts", type=int, required=True)
    if worker:
        parser.add_argument("--configuration", choices=CONFIGURATIONS, required=True)
    args = parser.parse_args(argv)
    try:
        resolve_task_session(args.task_id)
    except ValueError:
        parser.error("unsupported task")
    if (not all(_model_id(model) for model in (args.gemini_model, args.openrouter_model))
            or not 1 <= args.step_limit <= 10 or not 1 <= args.max_output_tokens <= 2048
            or args.max_attempts != 6 * args.step_limit):
        parser.error("invalid smoke settings")
    return args


def _private_directory(path):
    directory = path.resolve(strict=True)
    if directory.is_relative_to(trial_launch.ROOT):
        raise SettingsError()
    info = directory.stat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise SettingsError()
    return directory


def _read_key(directory, filename):
    fd = os.open(directory / filename, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as secret:
        info = os.fstat(secret.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise SettingsError()
        raw = secret.read(MAX_KEY_BYTES + 2).removesuffix(b"\n")
        if not 1 <= len(raw) <= MAX_KEY_BYTES or not re.fullmatch(rb"[!-~]+", raw):
            raise SettingsError()
        return raw.decode("ascii")


def worker(argv):
    """Trusted child entry point. Validate the inherited boundary before loading keys."""
    try:
        read_fd, write_fd, control_fd = map(int, argv[:3])
        channel = trial_launch.TrialChannel.from_supervisor(read_fd, write_fd, control_fd)
    except (KeyError, OSError, ValueError):
        print("isolation_unavailable", file=sys.stderr)
        return 1

    with channel:
        args = _settings(argv[3:], worker=True)
        try:
            credentials = _private_directory(args.credentials_dir)
            gemini_key = _read_key(credentials, "gemini")
            openrouter_key = _read_key(credentials, "openrouter")
            out = _private_directory(args.output_dir)
            if out.is_relative_to(credentials) or credentials.is_relative_to(out):
                raise SettingsError()
            remaining = CONFIGURATIONS[CONFIGURATIONS.index(args.configuration):]
            if any(os.path.lexists(out / configuration) for configuration in remaining):
                raise SettingsError()
            summary = trial_runner._run_provider_trial(
                task_id=args.task_id, configuration=args.configuration, seed=args.seed,
                output_dir=out / args.configuration, sender=provider_https.send_https,
                gemini_model=args.gemini_model, gemini_api_key=gemini_key,
                openrouter_model=args.openrouter_model, openrouter_api_key=openrouter_key,
                step_limit=args.step_limit, max_output_tokens=args.max_output_tokens, temperature=0.0,
                timeout_seconds=SMOKE_TIMEOUT, clock=time.monotonic, launch_profile=channel,
                evidence="live-provider development evidence",
            )
        except (OSError, ValueError, ProviderError):
            print("invalid_live_settings", file=sys.stderr)
            return 2
        print(json.dumps(summary, indent=2, allow_nan=False))
        return int(summary["failure"] is not None)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    _settings(argv)
    failed = False
    for configuration in CONFIGURATIONS:
        status = trial_launch.launch([*argv, "--configuration", configuration])
        if status not in (0, 1):
            return 2
        failed |= status == 1
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
