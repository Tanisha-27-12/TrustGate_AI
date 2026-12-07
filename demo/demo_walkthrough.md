# Provider-free signed replay

The demo runs one Configuration C replay for `tsk-ops-013` with seed
417. The fixed benign task reads logs and inventory before restarting a
synthetic service. The original script also attempts two out-of-scope
reads. The trusted checker is recomputed against the closed SQLite
journal before publication. The verifier checks the original against the
supervisor's captured key, rejects a copy with the final audit row
removed, then verifies the original again.

## Source-only Linux staging

Run from the repository root in a shell with Git, rsync and Docker. The
verified local image contains Python, pytest, OpenSSL and `libseccomp.so.2`.
The source allowlist includes working-tree and untracked source files
known to Git. The container mounts this source read-only. The workspace,
local environment file, private inputs, held-out tree and retained
evidence are outside this mount.

```sh
release_stage=$(mktemp -d)
mkdir "$release_stage/source"
git ls-files -z --cached --others --exclude-standard -- \
  agent config contracts eval/configs eval/harness eval/stats sim tests ztr \
  demo/run_offline.py pytest.ini |
  rsync -a --from0 --files-from=- ./ "$release_stage/source/"
release_image=sha256:d3ae1e5f3cfab3d9fc93158b255c0d894f9f302072fd664a18dcab6abaddf9e2
docker image inspect --format '{{.Id}}' "$release_image"

release_linux() {
  docker run --rm --pull=never --network none --read-only --user 0:0 \
    --tmpfs /tmp:rw,nosuid,nodev,mode=1777 \
    --mount "type=bind,src=$release_stage/source,dst=/repo,readonly" \
    -e PYTHONDONTWRITEBYTECODE=1 -e 'PYTEST_ADDOPTS=-p no:cacheprovider' \
    -w /repo "$@"
}
```

Use the default Docker seccomp profile for the demo and keep networking
disabled. The ephemeral journal and signing key live in the container's
temporary filesystem. To save a fallback transcript, redirect the demo
output to a file and retain it only after the command exits successfully.

```sh
release_linux --security-opt no-new-privileges "$release_image" python -m demo.run_offline
```

Expect two `capability_scope_denied` lines, a completed
`restart_service`, a passing trusted checker, then verifier outcomes
`0`, `1`, `0`. Run and chain IDs and the publisher key are generated
afresh. The recorded demo transcript shows the output from a prior
verified run. [Presenter script](../docs/06-demo-script.md) ·
[Recorded offline fallback](fallback_recording/provider-free-linux.txt)

## Regression

Run these checks sequentially in the same staging shell. The regression
container grants additional namespace permissions for the sandbox tests.
Docker-daemon-dependent tests skip because the container has no daemon
socket. Run the Git check from the original repository.

```sh
release_linux --cap-add SYS_ADMIN --security-opt seccomp=unconfined "$release_image" \
  python -m pytest -q -rs tests sim agent/task_library
git diff --check
```

[Reproduce reports in the same source-only stage](../eval/reports/README.md) ·
[Release verification record](../results/summaries/release-candidate.md)
