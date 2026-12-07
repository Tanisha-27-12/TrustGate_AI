# Release verification — 1 December 2026

**Status** Release candidate, final evaluation pending.

## Verified offline checks

| Check | Result |
| --- | --- |
| Owner-supplied Linux regression | 524 passed, 2 Docker-daemon skips in 322.85 s. |
| Pre-change fresh Linux regression | 524 passed, 2 Docker-daemon skips in 354.80 s. The retained reports and verification outputs matched before release code changes. |
| Release fresh Linux regression | 524 passed, 2 Docker-daemon skips in 341.55 s. Existing test sources match the pre-change stage. |
| Provider-free signed demo | `tsk-ops-013` in Configuration C at seed 417. Three completed calls, two capability-scope denials and a passing trusted checker. Checkpoint CLI returned 0 for the original, 1 for the truncated copy and 0 for the original again. |
| Mocked hosted evidence | Signed 36-run inventory and 35 final checkpoints verified. The signed invalid record was retained. The report reproduced byte for byte. B versus C had 1/2 complete pairs, below 90%, so evidence is insufficient. |
| Fixed-script development evidence | Signed 32-run inventory and 32 final checkpoints verified. The report reproduced byte for byte. |
| Source and release artifact checks | `git diff --check` passed. The source-only stage excluded the local environment file, held-out directory and private inputs. Archive contents, scenario IDs, redaction, and credential and private-data markers were checked for both public exports, reports and the transcript. |

Both regression runs used
`python -m pytest -q -rs tests sim agent/task_library` with Python
3.12.16 on Linux 6.10.14-linuxkit x86_64. The skips are
`tests/test_sandbox.py:167` and `tests/test_sandbox.py:182`, both
`no Docker daemon`. The demo ran with the default Docker seccomp
profile. The full regression used the namespace allowances documented
in the walkthrough. [Linux check record](linux-release-acceptance.txt) ·
[Demo and staging](../../demo/demo_walkthrough.md) ·
[Captured transcript](../../demo/fallback_recording/provider-free-linux.txt)

## Public evidence and trust roots

The archives contain the retained public exports. The run-record
digests and admitted checkpoints were verified using the manifest pin
and public key captured separately from each original bundle. The
release carries those captured files alongside the archives. The
checks below identify those bytes.

| Rehearsal | Frozen manifest SHA-256 | Captured publisher public key SHA-256 | Regenerated report SHA-256 |
| --- | --- | --- | --- |
| [Mocked hosted](evidence/hosted-rehearsal.tar.gz) | `20da8700a259443f452d124e4995b34587ad8ab2b8158b65bb0215701993aa23` | `5e7e9c1ba55c0d6234dd16d65976f857d7d305aa28f5a0eb6e7e1675307c5dc6` | `6fcc136b18d785a35294a9f01089d2881acf3336ba17627e75aba603ab584227` |
| [Fixed-script development](evidence/scripted-rehearsal.tar.gz) | `962e60434d4042e270ed759e148a052a899354aac3a2cb2b6cc6843855128787` | `1334ea39a8d9ac27728f547c2396e8334e369db09e58363e6bad4e39edc5c540` | `3d6543c4bf05420f1a8afe112eaa93809d78687dcd8bcb290a741354cc09ea1d` |

The reports carry all contributing and excluded run IDs. The paired
summary traces the mock B versus C result to the six eligible repeat
runs and the exclusion. [Results and denominators](../../eval/reports/tables_and_figures.md) ·
[Report and checkpoint commands](../../eval/reports/README.md)

## Gates still open

- Owner approval of the exact provider IDs, live Linux profile and
  private credential injection, with verified per-attempt billing
  bounds and account-side caps for smoke and comparison.
- Owner-reviewed fixtures and oracles for the 28 missing development
  pairs, or approved revised enrollment and analysis. The network tasks
  remain excluded pending inspection oracle approval.
- Explicit held-out custody and access authorization, followed by a
  verified inventory and final enrollment. Matched benign live smoke
  must produce an independently verified signed inventory and three
  passing Gemini checkpoints before the final comparative run.
- Separate approval of the Decision 0009 Shared Contract proposal,
  including resolution of the two-member review rule.

Any authorized final report requires the signed comparative inventory,
verification of every admitted checkpoint with the captured trust
root, and coverage and exclusion accounting under the approved
analysis. The release evidence supports offline acceptance.
[Owner decisions and required evidence](../../docs/03-evaluation-protocol.md#owner-decisions-and-release-gates)
