# Decision 0013 — Isolate hosted trials before live provider acceptance

**Status** Implemented for disposable Linux trials. Live acceptance is pending.

Use a trusted root supervisor in a disposable container with read-only
runtime mounts. The supervisor starts the runner as UID/GID 61001 and the
agent as UID/GID 61002. It clears supplementary groups and all child
capabilities and sets `no_new_privs`. The trusted HTTPS worker inherits the
runner's identity. The agent begins with two private pipes and stderr
connected to the null device. Its bootstrap installs and verifies a
seccomp filter that blocks socket creation, independent descriptor
acquisition, and additional processes. The runner verifies the supervisor
and its own effective controls before credential loading.

Use the existing bounded IPC for model messages and gateway requests.
The trusted runner forwards up to one gateway request per model reply to
the fixed loopback endpoint for that arm. That endpoint uses the existing
gateway and audit handling, including the process-backed executor for C.
The supervisor reports the agent's exit status and reaps the children.
Unavailable isolation terminates the profile startup.

Use `agent.runner.trial_live` for matched benign A/B/C development trials
with the trusted HTTPS sender. The owner confirms the tested profile,
both provider model IDs, private credential injection and the smoke
budget. Each arm records attempts, gateway decisions and the trusted
checker outcome even when the task fails. Preserve Decision 0010's
eligible fallback and label results as live-provider development evidence
with a locally anchored audit. A real fallback probe after an injected
Gemini failure requires separate authorization.

[Hosted adapter and fallback decision](0010-hosted-backends-and-fallback.md)
[Matched mocked trial decision](0011-mocked-provider-trials.md)
[Trusted HTTPS transport decision](0012-trusted-provider-https.md)
[Runner and reproduction commands](../../agent/runner/README.md)

## Verification

The Phase 8 Linux baseline was 413 passes and two Docker-daemon skips.
The original 12 launch tests failed before implementation at import
because the launch module was absent. All 13 cases in the final launch
test file also failed at the same import when run against the Phase 8
snapshot. The disposable Linux checks use synthetic credentials and a
network-disabled container. Raw logs and the retained mocked trial
artifacts are under `results/raw/phase9-launch-profile/`.

The offline live-entry fixture covers a matched A/B/C set. It verifies
that a failed B checker is reported and C still runs. A synthetic eligible
Gemini failure exercises the adapter fallback in that fixture. No live
provider attempt has been recorded.

The retained Configuration C run of `tsk-ops-013` at seed 417 finished
after four mocked provider attempts. Its three allowed gateway calls were
`read_logs`, `list_servers`, and `restart_service`. The trusted checker
passed. The standalone verifier checked all four audit rows and the local
anchor. The agent could read the staged runtime source. Both source-write
probes observed a read-only mount and a denied write. Linux returned
`EROFS` on the read-only bind mount and `EACCES` on the read-only image
layer. The agent could neither open the trusted fixture or environment nor
write the audit directory. A second listener accepted a trusted connection
and the agent's connection attempt failed.

The initial offline harness needed pytest's `py` shim. Reducing the
harness capabilities also prevented fixture ownership and permission
setup. The final harness uses Docker's default setup capabilities and the
supervisor drops every capability from the runner and agent. Overlapping
Linux suites produced deadline failures. The reproduction commands run the
suites sequentially.

The final focused Linux suite passed all 177 tests in 54.19 seconds. The
full Linux suite passed 426 tests in 84.17 seconds with two Docker-daemon
skips and zero failures or setup errors. The logs are
`accepted-focused.log` and `accepted-full.log`. The mocked summary, log,
and anchor are in `accepted-c/`. The standalone verifier result is
`accepted-audit-verification.json` in the same evidence directory.
