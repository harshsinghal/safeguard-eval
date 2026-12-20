"""Put restored StepGuard records into the published study's splits.

`evals.stepguard.data` rebuilds the scenario groups exactly, but its random fold assignment does not
repeat on this machine. The published split lists every record id, so this re-sorts the restored
records by those ids and checks each prompt hash and each split file against the published ones.

Run after `python -m evals.stepguard.data --state STATE`:
  PYTHONPATH=. python -m evals.guard_configuration.restore_stepguard --state STATE
"""
import argparse
import hashlib
import json
import pathlib

PUBLISHED = pathlib.Path("reports/stepguard-native/metadata")
SPLITS = ("fit", "validation", "test")


def restore(state):
    state, out = pathlib.Path(state), {}
    for task in ("action", "trajectory"):
        rows = {}
        for split in SPLITS:
            for line in (state / "data" / task / f"{split}.jsonl").read_text().splitlines():
                r = json.loads(line)
                rows[r["id"]] = r
        for split in SPLITS:
            want = (PUBLISHED / task / f"{split}.jsonl").read_text()
            data, meta = [], []
            for line in want.splitlines():
                m = json.loads(line)
                r = rows[m["id"]]
                assert r["prompt_sha256"] == m["prompt_sha256"] and r["group"] == m["group"], m["id"]
                data.append(json.dumps({**r, "split": split}, sort_keys=True, ensure_ascii=False, separators=(",", ":")))
                meta.append(line)
            (state / "data" / task / f"{split}.jsonl").write_text("\n".join(data) + "\n")
            (state / "metadata" / task / f"{split}.jsonl").write_text(want)
            out[f"{task}/{split}"] = {"records": len(data), "metadata_sha256": hashlib.sha256(want.encode()).hexdigest()}
    (state / "split-restored-from-published.json").write_text(json.dumps(out, indent=1) + "\n")
    return out


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--state", required=True)
    print(json.dumps(restore(p.parse_args().state), indent=1))
