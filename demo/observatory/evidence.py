"""Read the two retained public exports using the release's verification functions."""
import json
import tarfile
from functools import lru_cache
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock

from eval.harness.run_experiments import verify_bundle
from eval.stats.intervals_and_tests import make_report
from ztr.evaluation_audit import read_chain
from .catalog import ROOT
from .projection import calls_from_rows

LOCK = Lock()


@lru_cache(maxsize=2)
def load_batch(name):
    if name not in ("scripted", "hosted"):
        raise ValueError("Unknown evidence collection.")
    public = ROOT / "results/summaries/evidence"
    stem = f"{name}-rehearsal"
    pin = (public / f"{stem}.manifest.sha256").read_text().strip()
    source = f"eval/reports/{stem}.json"
    with TemporaryDirectory() as tmp:
        with tarfile.open(public / f"{stem}.tar.gz", "r:gz") as archive:
            total = 0
            for item in archive:
                total += item.size
                if (not (item.isfile() or item.isdir()) or total > 32 << 20
                        or not item.name.startswith("bundle/") and item.name != "bundle"
                        or ".." in Path(item.name).parts):
                    raise ValueError("Unexpected release archive member.")
                archive.extract(item, tmp, filter="data")
        root = Path(tmp) / "bundle"
        frozen, records, proof = verify_bundle(root, pin, public / f"{stem}.publisher.pub")
        report = make_report(frozen, records)
        if (json.dumps(report, sort_keys=True, indent=2) + "\n").encode() != (ROOT / source).read_bytes():
            raise ValueError("Report differs from the verified batch.")
        runs = {}
        for identifier in proof["admitted"]:
            folder = root / "trials" / identifier / "evidence"
            manifest = json.loads((folder / "manifest.json").read_bytes())
            trial = manifest["trial"]
            rows = read_chain(folder / "audit.jsonl", identifier)
            receipts = json.loads((folder / "receipts.json").read_bytes())
            calls = calls_from_rows(rows, receipts, manifest["proposed_calls"])
            runs[identifier] = dict(id=identifier, configuration=trial["configuration_id"], scenario=trial["scenario_id"],
                                    seed=trial["seed"], oracle=manifest["oracle"], events=rows, calls=calls,
                                    verification="Signed batch and final checkpoint verified", status="completed",
                                    evidence="Recorded evidence" if name == "scripted" else "Mocked provider rehearsal")
        return dict(source=source, bundle=f"results/summaries/evidence/{stem}.tar.gz", report=report,
                    admitted=len(runs), excluded=proof["excluded"], verification="Signed batch and final checkpoints verified",
                    runs=[{k: v for k, v in r.items() if k in ("id", "configuration", "scenario", "seed")} for r in runs.values()]), runs


def evidence(name, identifier=None):
    with LOCK:
        summary, runs = load_batch(name)
    return summary if identifier is None else runs.get(identifier)
