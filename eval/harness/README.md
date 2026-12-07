# Synthetic development harness

The harness schedules matched A/B/C trials and declared single-layer
ablations on Linux. Every scenario and repeat uses a fresh simulator,
gateway, and isolated agent. The publisher signs admitted final
checkpoints and the inventory of all scheduled records.

- `development_registry.json` lists the reviewed development fixtures and
  their benign twins.
- `rehearsal.json` declares the configurations, approver profiles, seeds,
  repeats and paired comparisons.
- `python -m eval.harness.run_experiments freeze` validates both inputs and
  writes a pinned manifest. `run` consumes that manifest and its checksum.
- `verify` and `report` require the captured publisher key and manifest
  checksum. They accept a public export from a disposable supervisor.

The [evaluation protocol](../../docs/03-evaluation-protocol.md) gives
Linux commands for all four operations and defines admission and
exclusions. The [offline replay](../../agent/runner/README.md#offline-evaluation-replay)
remains available for the two historical script sets.

## Hosted evaluation

`python -m eval.harness.hosted freeze` pins the reviewed hosted plan,
public registry and commitments to private inputs. `run` verifies the
pins before scheduling. Live runs also require the recorded owner
approval, isolated Linux profile and private credential mount. Use
`eval.harness.run_experiments verify` and `report` with the independently
captured manifest checksum and publisher public key. The resulting
evidence labels distinguish mocked, live smoke and live comparison
results from the scripted rehearsal.

The [hosted protocol](../../docs/03-evaluation-protocol.md#hosted-evaluation)
describes the approval record, offline acceptance export and verification.
