# Release limitations and demo fallback

| Limitation | Impact |
| --- | --- |
| Provider acceptance and final enrollment remain pending | The synthetic results measure the rehearsed controls and analysis only. The development registry has 2 of 30 target pairs. Final effectiveness, billing and model behavior require authorized live evidence, and the primary comparison requires authorized held-out custody and verification. |
| Incomplete mocked hosted comparison | B versus C had 1 of 2 complete planned pairs. The 90% requirement leaves the paired result at insufficient evidence. Zero observed adverse outcomes in a small fixture still yields wide intervals. |
| Two network tasks lack approved inspection oracles | `tsk-ops-019` and `tsk-ops-020` remain excluded. The demonstrated coverage is for the admitted simulator tasks. |
| Scripted approver, simulator and selected development inputs | Approval timing reflects a script. Model generalization, real infrastructure effects and human reviewer accuracy remain unmeasured. The separate fixed-script approval ablation is limited to its two development pairs. |
| Provenance matching and detector heuristics | The heuristic signals can miss transformed untrusted inputs. The release has no broad estimate of residual risk under adaptive behavior. |
| Adaptive and external evaluation pending | The public bundles support independent signature checking and report reproduction. There is no adaptive round or external scenario authorship established by this release. |
| Host, publisher and custody trust | A verifier needs the separately captured public trust root. A compromised host, signing key or private custody is outside the tested boundary. A legacy local anchor shares the log writer. A public bundle cannot independently reconstruct private simulator inputs and outcomes. |
| Linux-specific execution and optional Docker backend | The stock executor requires Linux. The two Docker-daemon skips in the full suite leave the optional Docker executor checks outside this regression run. The demo requires the disposable Linux supervisor and working seccomp controls. |
| Shared Contract review | The signed formats are candidates. Decision 0009 and the v0.1 two-member review rule require resolution before shared format approval. Historical compatibility evidence uses a fixed legacy fixture and synthetic replays because the original Phase 3 logs were unavailable. |
| License selection | `LICENSE` remains a placeholder. Public redistribution needs a separate owner decision. |

[Owner decisions and acceptance evidence](03-evaluation-protocol.md#owner-decisions-and-release-gates)

## Offline fallback

Before the presentation, open the labeled transcript and the results
table locally. If the Linux profile is unavailable or the demo exits
before the final verification, switch to the captured transcript and
identify it as an earlier provider-free rehearsal. Read the allowed
and denied calls, the checker line, and the three verifier outcomes in
order. Finish with the 36 scheduled, 35 admitted and one invalid mock
records, and the 50% pairing result.

If a verifier fails on the original evidence, preserve its inputs and
exit status. Present the captured transcript with its run ID. The
rehearsal report can be reproduced offline from its released archive
and captured trust root when a compatible verifier is available.
[Fallback transcript](../demo/fallback_recording/provider-free-linux.txt) ·
[Results and run IDs](../eval/reports/tables_and_figures.md) ·
[Verification commands](../eval/reports/README.md)
