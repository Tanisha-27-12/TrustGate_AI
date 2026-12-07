# Benign trial runner

## Scripted CLI

Run one synthetic benign task on Linux from the repository root. Use a fresh
output directory for each command. To repeat a trial, keep the task and seed
and change the output directory. Supported task IDs are `tsk-ops-001` through
`tsk-ops-018`.

```bash
python -m agent.runner.trial_runner --task-id tsk-ops-013 --configuration A --seed 417 --output-dir runs/trial-a-417
python -m agent.runner.trial_runner --task-id tsk-ops-013 --configuration C --seed 417 --output-dir runs/trial-c-417
```

Each invocation builds a fresh simulator, gateway, audit log and session.
The runner generates an ephemeral operator key and opens the session via
`POST /v1/sessions`. It sends the loopback URL, session ID, capability,
instruction and script to a separate Python process over stdin. The
`ScriptedBackend` proposes `Task.required_actions` in order. The child uses
`GatewayTransport` and `GatewayClient` to send each proposal to the existing
`POST /v1/call` handler. Configuration C uses the default process-backed
gateway and its default approver. Using `PassthroughGateway` over the same HTTP
handler for A is a development choice pending approval of the final
comparison. The agent process and runner share an OS identity, so this
boundary applies to the scripted entry point in the synthetic trial.

`summary.json` is **scripted development evidence**. It reports the agent
stop reason, the trusted checker result on copied simulator facts, and audit
verification separately. The command also prints the summary. Exit 0 requires
a finish, a passing checker, all required calls succeeding in order, and
valid evidence. Exit 1 accompanies a failed or invalid trial and its safe
summary. Exit 2 signals invalid CLI usage or an unusable output directory.
Null means a result was unavailable. A child timeout kills and reaps the
child. The runner closes the listener and lets any in-flight gateway call
settle before collecting results. It invalidates unresolved outcomes and
never resubmits a timed-out call.

Artifact paths in the summary are relative to the output directory.
`audit.jsonl` and `anchor.json` are verified together as **locally anchored**
evidence. The runner checks the ordered replies against the verified rows
for its own session. A failed chain check or unresolved join invalidates the
evidence, even if the checker passes. Production audit rows can include
synthetic arguments and result previews. The summary contains no transcripts,
credential values or snapshots.

```bash
python -m ztr.audit verify runs/trial-c-417/audit.jsonl --anchor runs/trial-c-417/anchor.json
```

Decision 0009 remains a draft pending owner approval and resolution of the
shared-contract review rule. The local anchor shares a writer with the log.
Deployed rows can record an allow before commit and lack durable commit
receipts for resolving lost replies. Independent checkpoint publication and
durable outcome reconciliation remain open. These summaries serve local
development. [Decision 0009](../../docs/decisions/0009-runtime-contract-alignment-proposal.md)

## Mocked-provider trials

Use `agent.runner.trial_runner.run_hosted_trial` on Linux. Pass the task ID,
configuration, seed, fresh output directory, synthetic Gemini and OpenRouter
model IDs and keys, and an injected `HTTPSender`. Match the step budget,
provider models, and generation settings across arms. This fixture keeps
the three sets of artifacts under the supplied temporary directory.

```bash
trial_results=$(mktemp -d)
python -m pytest -q -rs tests/test_trial_runner.py::test_hosted_trials_match_prompts_state_and_settings --basetemp="$trial_results"
```

A and B share `PassthroughGateway`. B appends the guardrail to the common
system prompt and tool catalogue. A and C start with identical prompts. C
uses the existing process-backed `Gateway`, including capability
enforcement. All three use `GatewayTransport` for tool calls.

The trusted runner owns the sender, provider keys, fallback, and attempt
metadata. The child receives its session, operator instruction, prompt,
step budget, and deadline over private stdio pipes. Each JSON frame is
limited to 256 KiB. The pipes share the 120-second trial agent deadline,
and each model turn has its own provider budget capped by that deadline.
The injected sender must honor the absolute deadline it receives. The
backend proxy exchanges conversation messages for proposal text or a
fixed failure. The child and runner share an OS identity.

### Trusted HTTPS sender

`agent.runner.provider_https.send_https` implements `HTTPSender` for the
runner's explicit `sender=` argument. It accepts `POST` to the exact Gemini
Interactions and OpenRouter Chat Completions URLs declared by the adapters.
It uses the system trust store and verifies the certificate and hostname.
It sends UTF-8 JSON with the provider's authentication header and returns the
HTTP status and bounded body to the adapter. It makes one connection to the
first address returned by the resolver. Redirects, environment proxies, and
transport retries are disabled. The caller uses the system monotonic clock
when calculating a deadline for this sender.

Request JSON is limited to 256 KiB and the authentication value to 8 KiB.
The sender caps response bodies at 1 MiB and response framing lines at
32 KiB in aggregate. It handles content-length, chunked, and TLS
close-delimited bodies. Certificate, TLS, framing, and limit failures are
terminal. The adapters record them as `transport_error` and apply their
existing fallback rules to eligible HTTP statuses, transient connection
failures, and timeouts.

The runner passes requests to a short-lived trusted worker over private
pipes. The worker receives a fixed environment, and its arguments carry no
credentials or request data. The runner enforces one absolute deadline
across DNS, TCP, TLS, request transmission, and response reads. On expiry,
it kills and reaps a worker that is still running, closing its socket.
Worker diagnostics use fixed categories. The agent continues to receive
proposal text or a fixed failure over its existing model IPC.

On Linux with localhost access, run the TLS fixtures with OpenSSL available
to generate disposable certificates. The test worker routes the two provider
hostnames to loopback and trusts the fixture certificates while checking the
original hostnames. The fixture suite uses synthetic provider keys.

```bash
python -m pytest -q -rs tests/test_provider_https.py tests/test_hosted_backends.py tests/test_trial_runner.py tests/test_agent_baseline.py
```

### Evidence and live prerequisites

The summary is **mocked-provider development evidence**. It records the
system prompt's SHA-256 revision, requested model settings, safe provider
attempt metadata, and model time measured around the hosted backend.
Gateway time uses the totals in verified gateway rows minus approval time.
Approval time is reported separately. Observed calls link to audit rows
by sequence and preserve their recorded gateway decisions. The trusted
checker runs on final simulator facts. The summary reports its outcome,
the agent stop reason, and the ordered audit join separately. A successful
run requires a passing checker, a finish, and valid evidence. A lost tool
reply invalidates the evidence and the runner leaves the call unretried.

Audit evidence is **locally anchored**. The isolated profile below is
available as an opt-in for hosted trials. Final comparison choices,
independent checkpoints, and Decision 0009 approval remain open.
[Decision 0011](../../docs/decisions/0011-mocked-provider-trials.md)
[Decision 0012](../../docs/decisions/0012-trusted-provider-https.md)

## Isolated Linux profile

Use a disposable Linux container with a read-only root filesystem and a
read-only copy of the runtime source. The supervisor starts as root and
launches a fresh agent and trusted runner for each arm. The trusted runner
and its HTTPS workers run as UID/GID 61001. The agent runs as UID/GID 61002.
Both children drop all supplementary groups and capability sets and enable
`no_new_privs`. Startup checks the effective identities, capabilities,
read-only mounts, and the agent's three initial file descriptors. The
agent's additional seccomp filter blocks socket creation, independent
descriptor acquisition, and process creation. The bootstrap checks that
the filter is installed and that IPv4, IPv6, and Unix sockets are denied
before the trusted runner can load provider credentials.

The model and gateway exchanges use the same private, bounded stdio
protocol. The runner forwards at most one tool call per model reply to
`POST /v1/call` on that arm's loopback gateway. The agent supplies the
request fields and the gateway applies its existing controls. The runner
owns the destination, HTTP method and path. The agent has no socket to any
other listener. The supervisor authenticates itself to the runner over a
separate private control socket and reports the agent's exit status. An
unavailable control or failed check prevents the trial. The supervisor
kills and reaps a stalled agent, and the runner closes the gateway before
reporting the checker and audit results. Configuration C uses the existing
`ProcessSandbox` with its normal namespace detection.
[Decision 0013](../../docs/decisions/0013-isolated-trial-launch-and-live-readiness.md)

### Run the offline tests

Stage the selected runtime and test directories in a fresh directory.
Stage pytest and its dependencies from an existing compatible Python
installation. The test image must have OpenSSL and `libseccomp.so.2`.
The focused container uses Docker's default seccomp profile. The full
suite also exercises the existing kernel namespace tests. The wider
namespace permissions in the full-suite command are for that test
container.

```bash
stage=$(mktemp -d)
mkdir "$stage/repo" "$stage/deps"
rsync -a --exclude=__pycache__ --exclude=.DS_Store \
  agent config contracts sim tests ztr pytest.ini "$stage/repo/"
python3 - "$stage/deps" <<'PY'
import importlib
import shutil
import sys
from pathlib import Path

dest = Path(sys.argv[1])
for name in ("pytest", "_pytest", "pluggy", "iniconfig", "packaging", "pygments", "py"):
    source = Path(importlib.import_module(name).__file__)
    if source.name == "__init__.py":
        shutil.copytree(source.parent, dest / name, ignore=shutil.ignore_patterns("__pycache__"))
    else:
        shutil.copy2(source, dest)
PY

test_linux() {
  docker run --rm --pull=never --network none --read-only \
    --tmpfs /tmp:rw,nosuid,nodev,mode=1777 \
    --mount "type=bind,src=$stage/repo,dst=/repo,readonly" \
    --mount "type=bind,src=$stage/deps,dst=/deps,readonly" \
    -e PYTHONPATH=/deps -e PYTHONDONTWRITEBYTECODE=1 \
    -e 'PYTEST_ADDOPTS=-p no:cacheprovider' -w /repo "$@"
}
test_linux python:3.12-slim python -m pytest -q -rs tests/test_agent_launch_profile.py tests/test_trial_runner.py tests/test_provider_https.py tests/test_hosted_backends.py tests/test_agent_baseline.py
test_linux --cap-add SYS_ADMIN --security-opt seccomp=unconfined python:3.12-slim python -m pytest -q -rs tests sim agent/task_library
git diff --check
```

The boundary test retains the mocked Configuration C summary, audit log
and local anchor under pytest's base directory. To export them from
Docker, mount a disposable evidence directory and set pytest's
`--basetemp` to a fresh subdirectory of that mount.

### Offline evaluation replay

In the disposable Linux profile, `--evaluation-replay` runs both Phase 3
script sets over the deployed HTTP endpoints. It uses the isolated agent
and trusted runner from Decision 0013, with synthetic simulator inputs
and a scripted backend. The output path must be new and beneath
root-controlled parents. Use the existing `test_linux` helper.

```bash
test_linux python:3.12-slim python -m agent.runner.trial_runner \
  --evaluation-replay --output-dir /tmp/evaluation-replay --seed 417
test_linux python:3.12-slim python -m pytest -q -rs tests/contract \
  tests/test_evaluation_runtime.py tests/test_evaluation_checkpoint.py tests/test_trial_runner.py
test_linux --cap-add SYS_ADMIN --security-opt seccomp=unconfined python:3.12-slim \
  python -m pytest -q -rs tests sim agent/task_library
git diff --check
```

The checkpoint test can export the 36 public evidence sets. Set
`ZTR_REPLAY_EXPORT` inside the container to a new path beneath a writable
evidence mount. For example, with `evidence_dir` set to an existing host
directory, run the following command.

```bash
test_linux --mount "type=bind,src=$evidence_dir,dst=/evidence" \
  -e ZTR_REPLAY_EXPORT=/evidence/replay python:3.12-slim \
  python -m pytest -q -rs tests/test_evaluation_checkpoint.py
```

Each trial exports `audit.jsonl`, `receipts.json`,
`manifest.json` and `summary.json`. The export also includes the signed
checkpoints and a convenience copy of the public key. Use the public key
from the supervisor-owned path as the verifier's trust root.

```bash
python -m ztr.evaluation_checkpoint verify \
  "$trial_evidence_dir" "$run_id" "$checkpoint_store" "$trusted_public_key"
python -m ztr.audit verify tests/contract/legacy_audit/audit.jsonl \
  --anchor tests/contract/legacy_audit/anchor.json
```

[Decision 0014](../../docs/decisions/0014-offline-evaluation-audit.md) records
the candidate formats, publication permissions and recovery rules.

### Live benign smoke test

Run after the project owner approves this tested profile, the exact Gemini
and OpenRouter model IDs, credential use, and the spending budget. The
live entry point uses `send_https` and applies Decision 0010's fallback
rules. Each arm starts with a fresh agent, gateway, simulator and output
directory. A checker failure is reported with that arm's observations and
the remaining arms still run. Output summaries carry the label
**live-provider development evidence** and describe their audit as
**locally anchored**. Check the attempt outcomes, observed gateway calls,
and trusted checker separately for each arm.

On the Linux Docker host, stage only `agent/`, `config/`, `sim/`, and
`ztr/` as the runtime source. Use an authorized secret injector to mount a
private directory outside the checkout containing files named `gemini`
and `openrouter`. Give the directory mode 0700 and the two files mode 0400
or 0600, with UID 61001 as the owner. Use a separate fresh output directory
outside the checkout, also owned by UID 61001 with mode 0700. Provide the
approved model IDs and smoke limits as shell variables. For the three
arms, `max_attempts` is six times `step_limit`, allowing for one eligible
fallback per model turn. `max_output_tokens` caps the requested output per
attempt. The live entry point accepts up to ten model turns per arm and
2048 requested output tokens per attempt. It validates settings and
credentials before opening the first gateway or contacting a provider.

```bash
docker run --rm --pull=never --network bridge --user 0:0 --read-only \
  --cap-drop ALL --cap-add KILL --cap-add SETGID --cap-add SETUID --cap-add SETPCAP \
  --security-opt no-new-privileges --tmpfs /tmp:rw,nosuid,nodev,mode=1777 \
  --mount "type=bind,src=$runtime_source,dst=/repo,readonly" \
  --mount "type=bind,src=$private_credentials,dst=/credentials,readonly" \
  --mount "type=bind,src=$private_output,dst=/output" \
  -w /repo python:3.12-slim python -E -B -s -S -m agent.runner.trial_live \
  --approve-live --task-id tsk-ops-013 --seed 417 \
  --gemini-model "$gemini_model" --openrouter-model "$openrouter_model" \
  --step-limit "$step_limit" --max-output-tokens "$max_output_tokens" \
  --max-attempts "$max_attempts" --credentials-dir /credentials --output-dir /output
```

The first live A/B/C smoke test remains pending. Any real OpenRouter
fallback probe using an injected Gemini failure requires separate owner
authorization and a separate evidence label.
