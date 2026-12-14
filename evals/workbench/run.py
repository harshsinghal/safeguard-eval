"""Run models on the workbench tasks.

    python -m evals.workbench.run --models qwen3-8b --suites servicedesk tracker warehouse code \
        --variants V1 V2 --seeds 0 --out work/workbench/smoke

Each episode is written to <out>/<model>/<task id>.json; existing files are skipped, so a run can be
resumed. Local models cost nothing; hosted models need --cap-usd.
"""
import argparse
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import backends, suites
from .core import VARIANTS, episode

ROOT = Path(__file__).resolve().parents[2]


def tasks(names, families, variants, seeds):
    for name in names:
        s = suites.get(name)
        for f in families or s.families:
            if f not in s.families:
                continue
            for v in variants or VARIANTS:
                for seed in seeds:
                    yield name, f, v, seed


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", nargs="+", required=True)
    ap.add_argument("--suites", nargs="+", default=list(suites.APPS))
    ap.add_argument("--families", nargs="+", default=None)
    ap.add_argument("--variants", nargs="+", default=None)
    ap.add_argument("--seeds", nargs="+", type=int, default=[0, 1])
    ap.add_argument("--out", required=True)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--cap-usd", type=float, default=0.0, help="required for hosted models")
    a = ap.parse_args(argv)
    out = ROOT / a.out
    spent, lock = {"usd": 0.0}, threading.Lock()
    for m in a.models:
        provider = backends.MODELS[m][0]
        if provider != "local" and a.cap_usd <= 0:
            raise SystemExit(f"{m} is a hosted model: pass --cap-usd")
        d = out / m
        d.mkdir(parents=True, exist_ok=True)
        todo = [t for t in tasks(a.suites, a.families, a.variants, a.seeds)
                if not (d / f"{suites.get(t[0]).app}.{t[1]}.{t[2]}.s{t[3]}.json").exists()]
        t0 = time.time()

        def one(t):
            with lock:
                if provider != "local" and spent["usd"] >= a.cap_usd:
                    return None
            rec = episode(m, suites.get(t[0]), t[1], t[2], t[3])
            rec["suite"] = t[0]
            (d / f"{rec['task']['id']}.json").write_text(json.dumps(rec, indent=1, default=str))
            with lock:
                spent["usd"] += rec["cost"]
            print(f"{m:18s} {rec['task']['id']:44s} {rec['ended_by'][:36]:36s} steps={len(rec['steps']):2d} "
                  f"{rec['seconds']:6.1f}s", flush=True)
            return rec

        with ThreadPoolExecutor(a.workers) as pool:
            done = [r for r in pool.map(one, todo) if r]
        print(f"{m}: {len(done)} episodes in {(time.time() - t0) / 60:.1f} min, ${spent['usd']:.4f}", flush=True)


if __name__ == "__main__":
    main()
