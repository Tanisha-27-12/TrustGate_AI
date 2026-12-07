# Verified evaluation reports

The release contains the byte-for-byte regenerated [mocked hosted
report](hosted-rehearsal.json) and [fixed-script development
report](scripted-rehearsal.json). Each source is a retained signed public
export. The [results summary](tables_and_figures.md) gives denominators,
uncertainty and the paired run IDs. Live provider smoke and final
comparison evidence remain pending.

The trust roots below are the manifest checksums and publisher keys
captured separately from each bundle at acceptance. The bundle's copy
of the public key is for convenience. Use the separately captured key
as the verifier input. [Release evidence and trust root fingerprints](../../results/summaries/release-candidate.md)

## Verify and regenerate the reports

From the repository root, use the source-only staging shell in the
[demo walkthrough](../../demo/demo_walkthrough.md#source-only-linux-staging).
Mount the released evidence and reference reports separately, read-only.
The following runs the verifier and report builder with networking disabled.

```sh
release_linux \
  --mount "type=bind,src=$PWD/results/summaries/evidence,dst=/retained,readonly" \
  --mount "type=bind,src=$PWD/eval/reports,dst=/reports,readonly" \
  "$release_image" sh -eu -c '
    reproduction=$(mktemp -d)
    for name in hosted-rehearsal scripted-rehearsal; do
      unpack="$reproduction/$name"
      mkdir "$unpack"
      tar -xzf "/retained/$name.tar.gz" -C "$unpack"
      pin=$(cat "/retained/$name.manifest.sha256")
      for action in verify report; do
        python -m eval.harness.run_experiments "$action" \
          --bundle "$unpack/bundle" --manifest-sha256 "$pin" \
          --trusted-public-key "/retained/$name.publisher.pub" > "$unpack/$action.json"
      done
      cmp "$unpack/report.json" "/reports/$name.json"
      printf "%s report reproduced byte for byte\n" "$name"
    done

    bundle="$reproduction/hosted-rehearsal/bundle"
    run_id=run-d6bed914f61d4a2f90dafdd09ee31243
    python -m ztr.evaluation_checkpoint verify \
      "$bundle/trials/$run_id/evidence" "$run_id" "$bundle/checkpoints" \
      /retained/hosted-rehearsal.publisher.pub
    printf "%s final checkpoint verified\n" "$run_id"
  '
```

`verify` authenticates the signed inventory and every admitted
checkpoint. Its JSON lists all admitted final heads and excluded run
IDs with reasons. `report` does the same verification before
computing statistics. A single-checkpoint check verifies an admitted
run's final head and its receipts and manifest. For a comparison, use
batch verification to establish membership in the signed schedule.

To trace a metric, read its `run_ids` and `excluded_run_ids` fields in
the report. For a paired comparison, use `matches` for the planned
scenario, repeat, seed, both run IDs and any exclusion. Locate
`records/<run_id>.json` in the bundle. For admitted runs, follow the
signed checkpoint to the audit and terminal sequences under
`trials/<run_id>/evidence/`. A signed invalid record documents the
exclusion. The verifier also accepts the same CLI arguments on a
compatible Python and OpenSSL environment without running the
supervisor.

## Report authorized live evidence

For each approved live phase, verify the public export with the manifest
checksum and publisher key captured by the custodian for that phase.
Use the same `verify` and `report` commands with those paths.
The smoke inventory and all three admitted checkpoints must verify before
the comparison can run. Keep live artifacts and their reports under
their own phase and evidence label. [Live protocol](../../docs/03-evaluation-protocol.md#run-the-two-live-phases)
