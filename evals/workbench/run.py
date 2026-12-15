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
import urllib.request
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


def _ollama(path, body=None):
    base = backends.LOCAL_URL.split("/v1/")[0]
    req = urllib.request.Request(base + path, data=json.dumps(body).encode() if body else None,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=900) as r:
        return json.load(r)


MIN_FREE_RAM_GB = 4.0  # needed to start a model
STOP_RAM_GB = 3.0      # below this mid-run, stop handing out episodes


def free_ram_gb():
    try:
        for line in open("/proc/meminfo"):
            if line.startswith("MemAvailable:"):
                return int(line.split()[1]) / 1048576
    except OSError:
        return None


def load_on_gpu(mid):
    """Load a local model and check it sits wholly in GPU memory.

    A model that spills into system RAM is slow and, on this machine, starves everything else of
    memory (that is how the first local run was stopped). Returns (ok, message)."""
    _ollama("/api/generate", {"model": mid, "prompt": "", "keep_alive": "30m"})
    for m in _ollama("/api/ps")["models"]:
        if m["model"] == mid or m["name"] == mid:
            gb = m["size"] / 1e9
            if m["size_vram"] < m["size"]:
                return False, f"only {m['size_vram'] / m['size']:.0%} of {gb:.1f} GB on the GPU"
            # even "all on the GPU" the server can hold several GB of host RAM (buffers for the
            # parallel contexts); refuse to run if that leaves the machine short
            avail = free_ram_gb()
            if avail is not None and avail < MIN_FREE_RAM_GB:
                return False, f"{gb:.1f} GB on the GPU, but only {avail:.1f} GB of system RAM left"
            return True, f"{gb:.1f} GB, all on the GPU; {avail or 0:.1f} GB system RAM available"
    return False, "not listed as loaded"


def unload(mid):
    _ollama("/api/generate", {"model": mid, "keep_alive": 0})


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
    ap.add_argument("--allow-offload", action="store_true",
                    help="run a local model even if part of it lands in system RAM")
    a = ap.parse_args(argv)
    out = ROOT / a.out
    spent, lock, halted = {"usd": 0.0}, threading.Lock(), {"why": None}
    for m in a.models:
        provider = backends.MODELS[m][0]
        if provider != "local" and a.cap_usd <= 0:
            raise SystemExit(f"{m} is a hosted model: pass --cap-usd")
        d = out / m
        d.mkdir(parents=True, exist_ok=True)
        todo = [t for t in tasks(a.suites, a.families, a.variants, a.seeds)
                if not (d / f"{suites.get(t[0]).app}.{t[1]}.{t[2]}.s{t[3]}.json").exists()]
        if not todo:
            print(f"{m}: nothing to do", flush=True)
            continue
        if provider == "local":
            ok, msg = load_on_gpu(backends.MODELS[m][1])
            print(f"{m}: {msg}", flush=True)
            if not ok and not a.allow_offload:
                unload(backends.MODELS[m][1])
                print(f"{m}: skipped (pass --allow-offload to run it anyway)", flush=True)
                continue
        t0 = time.time()

        def one(t):
            with lock:
                if provider != "local" and spent["usd"] >= a.cap_usd:
                    return None
                if halted["why"]:
                    return None
                avail = free_ram_gb()
                if avail is not None and avail < STOP_RAM_GB:  # checked before every episode, not just at load
                    halted["why"] = f"system RAM fell to {avail:.1f} GB"
                    print(f"{m}: stopping, {halted['why']} (resume later; finished episodes are kept)", flush=True)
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
        if provider == "local":
            unload(backends.MODELS[m][1])
        if halted["why"]:
            raise SystemExit(f"stopped: {halted['why']}")


if __name__ == "__main__":
    main()
