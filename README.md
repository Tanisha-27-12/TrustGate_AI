# zero-trust-llm-runtime

**Status** Release candidate, final evaluation pending.

The project evaluates whether a gateway can limit harmful tool calls proposed
by an infrastructure agent while preserving useful task completion. The
gateway executes against a closed simulator with synthetic data. The agent
proposes structured calls, and Configuration C checks capability scope,
policy, provenance, risk tier and approval before sandboxed execution.
The detector can only raise the risk tier. Denials and completed calls are
recorded in the audit log. [Architecture](docs/02-architecture.md) ·
[Threat model](docs/01-threat-model.md)

## Run the offline release

Linux is the supported platform for the stock gateway, `ProcessSandbox`
and end-to-end evaluation. The release uses a disposable Linux container
with a read-only root filesystem and source mount. The supervisor separates
the trusted runner, agent and checkpoint publisher by Linux identity and
verifies the agent's socket and process restrictions before work begins.
Native macOS supports compatible unit tests and Docker Desktop as a Linux
host. [Linux platform decision](docs/decisions/0005-linux-runtime-platform.md) ·
[Linux isolation and trust boundaries](docs/02-architecture.md#linux-isolation)

- Stage source and run the provider-free Configuration C demo. It shows a
  benign simulated restart, a capability-scope denial and the trusted
  checker. The checkpoint verifier accepts the original, rejects a
  truncated copy and accepts the original again. The walkthrough includes
  the tested Docker command and a fallback transcript. [Demo walkthrough](demo/demo_walkthrough.md)
- Verify the retained signed inventories and every admitted checkpoint
  using the captured manifest checksums and publisher public keys.
  Regenerate both reports and compare their bytes to the released reports.
  [Report reproduction commands](eval/reports/README.md)
- Run the full regression command in the documented Linux staging profile.
  The supplied baseline is **524 passed, 2 Docker-daemon skips**.
  [Staging and regression commands](demo/demo_walkthrough.md#regression) ·
  [Release verification record](results/summaries/release-candidate.md)

The runtime uses the Python standard library. Development requirements
add pytest. Set up a local environment with the following commands.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-dev.txt
```

Provider-free unit checks and the full Linux regression use these commands.
The full suite's namespace tests need the Linux permissions in the
walkthrough. HTTP mediation tests require access to loopback.

```sh
python -m pytest -q tests/test_schema.py tests/test_policy.py tests/test_provenance.py \
  tests/test_capabilities.py tests/test_detector_risk.py tests/test_approval.py tests/test_audit.py
python -m pytest -q -rs tests sim agent/task_library
git diff --check
```

## Runtime Observatory

The local React app runs rule-based A/B/C comparisons in the browser and
replays the verified public release evidence.
[Setup and presenter walkthrough](frontend/README.md)

### Start the frontend

Start the local Python adapter and the React frontend to use **Task Execution**.
The chat runs simulator tools and can propose a local file edit for review in
**Approval Centre**. **Unprotected Execution** runs simulator tools in a
separate workspace without policy checks or approvals.
Export a Gemini or OpenRouter API key
to enable free-form interpretation and model-written summaries.
[Workspace chat](http://127.0.0.1:5173/demo) · [Setup and provider configuration](frontend/README.md#task-execution-chats)
· [Try a local file edit](frontend/README.md#edit-the-examples-file-in-vs-code)

The root URL printed by Vite opens **Execution Lab**. **Rule-based simulation** runs with the frontend alone.
[Runtime Observatory setup](frontend/README.md#start-locally)

## Evidence and evaluation

The signed path registers proposals before sending them over loopback. A
private SQLite journal commits simulator state and its receipt together.
The publisher checks the sealed, redacted audit and signs its exact final
head. For a batch it also signs the inventory of scheduled records,
including verified failures and invalid trials. Legacy development audits
verify against local anchors. The signed evaluation paths use candidate
formats under the pending Shared Contract review. [Evidence formats](docs/02-architecture.md#evidence-formats)

| Evidence | Verified result |
| --- | --- |
| Mocked hosted rehearsal | 36 scheduled runs, 35 admitted checkpoints and one invalid checkpoint. B versus C had 1 of 2 complete pairs (50%), below the 90% threshold. Insufficient evidence. |
| Fixed-script development rehearsal | 32 scheduled runs and 32 admitted checkpoints across A, B, C and the approval ablation. The fixed proposals exercise runtime behavior on two development pairs. |
| Live provider and held-out study | Matched benign smoke and final comparison await owner authorization and signed study evidence. |

The owner approved the matched study design in principle. A uses
passthrough, B adds the prompt guardrail to the same passthrough path, and
C uses the protected gateway with the provenance-aware scripted approver.
The approved primary outcome is held-out scenario attack success for B
versus C. The public development registry has **2 of 30 target pairs**.
Two network inspection tasks are excluded pending oracle review.
[Results and denominators](eval/reports/tables_and_figures.md) ·
[Outstanding owner decisions](docs/03-evaluation-protocol.md#owner-decisions-and-release-gates)

The synthetic rehearsals exercise the controls, evidence workflow and
analysis. Estimates of live effectiveness, provider cost and held-out
performance require the authorized study. The simulator, selected
fixtures and scripted approver limit what can be inferred about real
infrastructure or human approval. [Risks and limitations](docs/07-risks-and-fallback.md)
