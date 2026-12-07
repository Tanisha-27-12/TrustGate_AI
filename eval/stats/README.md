# Evaluation statistics

Rate estimates show the numerator, denominator, contributing run IDs,
exclusions, and two-sided 95% Wilson interval. Approval burden counts
verified request events. Provider, approval and gateway latency each use
their own set of measured trial totals.

Each predeclared paired test uses one sign per scenario across its complete
matched repeats. Ties, missing pairs and excluded runs remain visible.
Zero denominators and comparisons without discordant scenario pairs
report `insufficient_evidence`.

Run `python -m eval.harness.run_experiments report` on a verified bundle to
regenerate the report. The [evaluation protocol](../../docs/03-evaluation-protocol.md#measures-and-comparisons)
defines the measures and the paired sign test.
