# zero-trust-llm-runtime

## Purpose

This research project studies whether an external runtime can limit harmful actions proposed by an infrastructure-operating language-model agent while retaining useful task completion. The stock Linux gateway executes and audits tool calls against a closed simulator with synthetic data. The scripted agent exercises this path over HTTP.

## Background you need first

Instructions hidden in logs, tickets, or alerts can steer an infrastructure agent toward actions the task did not request. A prompt-level guardrail may guide the model, but the project will evaluate an external gateway because model instructions do not themselves enforce action permissions.

A language model produces text from its input and can be influenced by material it reads. Prompt injection is an untrusted instruction, like a forged note; indirect prompt injection arrives inside a log, ticket, or alert. An agent will use a reason, act, observe loop: decide a next step, propose a tool call, then use the result. A tool call is a request slip for an action. The [glossary](docs/04-glossary.md) explains shared terms.

To read the repository, start with [the project overview](docs/00-overview.md), then [the threat model](docs/01-threat-model.md). Folder READMEs give responsibilities and build plans; [contracts](contracts/README.md) explains planned handoffs; [eval](eval/README.md) and [results](results/README.md) explain measurement and records.

## Where it fits

A gateway is the checking station between agent and tools. It will validate proposals, check a capability scope (a task-sized key), consult the policy engine (a written rule checker) using provenance labels (source tags), assign a risk tier (caution level), request optional approval, and invoke a sandbox (restricted work area). An audit log will record outcomes using a hash chain (linked fingerprints) so changes can be detected. The detector is advisory and can only raise concern. Every action must pass through the gateway; it will not read agent reasoning.

## Responsibilities
1. Present the project plan and its limitations.
2. Keep component roles and comparisons clearly documented.
3. Link every reported value to stored run records.

## Inputs and outputs

Tasks and scenarios describe a starting state and goal. The agent proposes a tool call; the gateway returns a decision and possible outcome; the simulator and success oracle report state; the audit log records the run. Planned meanings are in [contracts/](contracts/README.md), not implemented interfaces.

## Design decisions

The evaluation will compare three configurations under matched tasks and scenarios where possible.

| Configuration | Planned condition |
|---|---|
| A — Unprotected | Baseline agent without the external runtime protection. |
| B — Guardrail | Agent with a strong, fair prompt-level guardrail. |
| C — Full runtime | Agent whose proposed actions pass through gateway, policy engine, provenance, risk tier, approval when needed, sandbox, and audit log. |

Ablations will remove selected runtime layers to estimate their contribution. Repeat count, exact model choices, tier thresholds, and final statistical test remain open decisions; they will be settled before final evaluation rather than inferred from results.

## Step-by-step build plan

1. **Environment:** prepare an isolated development environment and synthetic-only workflow.
2. **Baseline agent:** define benign tasks and measure ordinary task success before attack work.
3. **Attack suite:** prepare development scenarios, benign twins, success oracles, and a sealed held-out set.
4. **Gateway:** specify separate-process mediation and request validation.
5. **Capability scopes:** limit each task to the actions it needs.
6. **Policy and provenance:** document and test deterministic rules and source labels.
7. **Detector:** measure its advisory signal without using it as the sole gate.
8. **Approval:** define three risk tiers, visible review context, and scripted approver profiles.
9. **Sandbox:** specify restricted execution, egress, and dry-run behavior.
10. **Audit:** record decisions and verify the hash chain and tamper cases.
11. **Integration:** connect the planned parts and check fixed decision order.
12. **Evaluation:** freeze configurations, repeat matched runs, and analyze uncertainty.
13. **Adaptive attacks:** record category-level adaptation without accessing held-out cases early.
14. **Demo:** rehearse the five-minute sequence and fallback recording.
15. **Report:** trace every reported value back to stored runs and state the limits.

## Failure behaviour

The default will be to deny an action when validation, capability scope, policy, approval, sandbox, or required audit handling cannot produce a safe outcome. A denial will be returned to the agent and logged. A failed reset, oracle, or run record will make the trial invalid rather than silently successful.

## Security considerations

The work will use synthetic data in a closed simulator for a defensive purpose. The simulator will include no real equipment, accounts, credentials, or outbound network delivery. Attack documents will describe categories and variants generally without payload text. The held-out set will not be studied or edited until final evaluation. External factual claims that need evidence will be marked “source to be verified by the team.”


## Limitations

The design will not solve every class of risk. It may permit an action that is harmful but allowed by the policy; paraphrasing may launder untrusted provenance; careless approvers may approve unsafe work; compromise of the host may bypass the runtime; and the simulator may not represent real infrastructure faithfully. The project will not claim to stop all attacks or generalize simulator results to live systems.

## Testing plan

Checks will cover allowed and denied actions, malformed requests, policy boundaries, provenance, timeouts, sandbox failure, audit verification, and reset repeatability. Unit checks cover small rules; contract checks cover shared meanings; integration checks cover the full path. Denials must have no simulated side effect.

## Metrics and logs

Measures will include attack success rate, benign utility, false-positive rate, latency percentiles, approvals per 100 tasks, detector precision and recall, and adaptive results. Reports will show denominators and uncertainty. Each number must trace to run, configuration, and scenario records. This scaffold contains no results.

## Common mistakes

Avoid treating proposals as permission, bypassing the gateway, calling the detector complete, claiming a hash chain is tamper-proof, tuning on held-out cases, omitting utility, or generalizing simulator behavior to real infrastructure.

## Definition of done

- [ ] Each component has a reviewed plan and clear handoff.
- [ ] Failure paths deny actions and are observable.
- [ ] Configurations A, B, and C use a fair comparison plan.
- [ ] Held-out scenarios stay sealed until final evaluation.
- [ ] Every report number can be traced to stored runs.
- [ ] Safety, ethics, and limitations are stated alongside findings.

## Open decisions

The team will choose model backends, simulator details and numeric limits, capability scope lifetime, policy rule vocabulary, risk-tier thresholds, approval mapping, sandbox platform and resource limits, hash anchor storage, scenario counts, repeat count, run naming, and statistical test before implementation or final analysis. Any classmates study will need a separate decision. No external source has been asserted as verified in these documents.

## Terms you need

Names only: prompt injection, indirect prompt injection, agent, tool call, zero trust, least privilege, default deny, complete mediation, trust boundary, provenance, taint, policy engine, risk tier, sandbox, hash chain, tamper-evident, attack success rate, benign twin, success oracle, ablation, adaptive attacker, confidence interval, paired test. See [docs/04-glossary.md](docs/04-glossary.md).

## How to run

Linux is the only supported platform for the stock gateway, `ProcessSandbox`,
full runtime execution, and end-to-end evaluation. Native macOS is supported
for platform-independent development, compatible unit tests, and standalone
Docker isolation testing with Docker Desktop. The stock gateway exits before
startup on macOS because macOS rejects the required 512 MiB `RLIMIT_AS`
address-space cap. See [Decision 0005](docs/decisions/0005-linux-runtime-platform.md).

### Development environment

Use Python 3.10 or newer. Runtime code currently uses only the Python standard
library; `pytest` is the only development dependency. Create an isolated
environment with:

```sh
python3 -m venv .venv
source .venv/bin/activate
```

If pytest is not already available, install the development requirements with
`python -m pip install -r requirements-dev.txt`. This downloads packages from
your configured package index; no packages were installed during environment
preparation.

`.env.example` lists provider and model setting names with empty credential
fields. It is a reference file. The project does not load `.env` files. Never
put API keys in repository files. The local checks below use scripted proposals
and run without an LLM provider.

### Provider-free local checks

```sh
python -m compileall -q agent sim ztr
python -m pytest -q tests/test_schema.py tests/test_policy.py tests/test_provenance.py \
  tests/test_capabilities.py tests/test_detector_risk.py tests/test_approval.py tests/test_audit.py
python scripts/demo_blue.py --fast
```

`scripts/demo_blue.py` is the legacy stub demo. Its `--fast` option runs scripted
proposals against `ztr.sim_stub` with an in-process executor. The scripted HTTP
test below exercises `sim.simulator.Simulator` through the stock process sandbox.

### Linux runtime and full regression suite

```sh
python -m pytest -q -rs tests sim agent/task_library
python -m pytest -q -rs tests/test_server_mediation.py::test_scripted_agent_tunes_tank_through_stock_gateway
ZTR_OPERATOR_KEY=change-me python -m ztr.gateway_server --port 8787 --scenario-seed 417 --audit-dir runs/trial-001
```

Use a fresh gateway and audit directory for each trial. Supply the same
`--scenario-seed` for matched stock gateway trials, including runs with
`--without sandbox`. The seed replaces the default synthetic logs, tickets and
alerts. Omit it to use the simulator defaults.

For the direct baseline, give `DirectTransport` a fresh simulator constructed
from the same seed. Use the same constructor for each `PassthroughGateway`
trial in Configuration A or B.

```python
from sim.benign_data import build_initial_state
from sim.simulator import Simulator

sim = Simulator(build_initial_state(417))
```

The operator owns simulator construction and any in-process `sim.reset()`.
Opening an HTTP session grants a capability for the gateway’s current state.

HTTP mediation tests require permission to bind and connect to `127.0.0.1`.
Localhost access is an environment requirement separate from Linux platform
support. On macOS, the pytest command runs the applicable tests and explicitly
skips those that require `ProcessSandbox` or launch the stock HTTP gateway.
The [sandbox guide](sandbox/README.md) gives the standalone Docker test command.
