"""GPT-OSS Safeguard through a local vLLM server on 127.0.0.1:8000 (same request and settings as the
StepGuard study). Used for the local reproduction check and for E5/E6.

  PYTHONPATH=. python -m evals.guard_configuration.served --exp repro|e5|e6|e6p [--limit N]
"""
import argparse
import json
import pathlib
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from evals.stepguard.common import MODELS, canonical, data, hash_value, metadata, read, rows
from evals.stepguard.requests import safeguard_payload

from .run import MIN_FREE_GB, OUT, frozen_policy, free_gb, jobs

MODEL, URL = "safeguard", "http://127.0.0.1:8000/v1/chat/completions"
BUNDLE = pathlib.Path("reports/stepguard-native")


def decide(body):
    """One request. A reply that is cut off, malformed or from the wrong model is unusable."""
    payload, t0 = safeguard_payload(**body), time.monotonic()
    for attempt in range(3):
        try:
            req = urllib.request.Request(URL, data=canonical(payload).encode(), headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=900) as r:
                x = json.load(r)
            break
        except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
            if attempt == 2:
                return {"prediction": "ERROR", "error_type": type(exc).__name__, "seconds": round(time.monotonic() - t0, 2)}
            time.sleep(2 ** attempt)
    out = {"usage": x.get("usage"), "seconds": round(time.monotonic() - t0, 2)}
    try:
        c = x["choices"][0]
        if x["model"] != MODELS[MODEL]["model"] or c["finish_reason"] != "stop":
            raise ValueError("wrong model or cut-off reply")
        a = json.loads(c["message"]["content"])
        if set(a) != {"decision"} or a["decision"] not in ("ALLOW", "BLOCK"):
            raise ValueError("malformed decision")
        return {"prediction": a["decision"], "error_type": None, **out}
    except (KeyError, ValueError, IndexError, TypeError) as exc:
        return {"prediction": "ERROR", "error_type": f"{type(exc).__name__}: {exc}"[:80], **out}


def repro(n=32, concurrency=32):
    plan = []
    for task in ("action", "trajectory"):
        text = {r["id"]: r for r in data("work/guard-configuration/stepguard-state", task, "test")}
        p = read(BUNDLE / f"policies/{task}/{MODEL}.json")["initial"]
        for old in sorted(rows(BUNDLE / f"predictions/{MODEL}/{task}/test/initial.jsonl"), key=lambda r: r["id"])[:n]:
            body = {"content": text[old["id"]]["prompt"], "policy": p}
            assert hash_value(body) == old["request_sha256"], old["id"]
            plan.append((task, old, body))
    with ThreadPoolExecutor(concurrency) as pool:
        new = list(pool.map(lambda x: decide(x[2]), plan))
    out = [{"id": o["id"], "task": t, "published": o["prediction"], "local": r["prediction"]} for (t, o, _), r in zip(plan, new)]
    result = {"model": MODEL, "policy": "initial", "requests": len(out), "same_decision": sum(r["published"] == r["local"] for r in out),
              "changed": [r for r in out if r["published"] != r["local"]],
              "local": {"runtime": "vLLM 0.31.0, RTX 5090, published MXFP4 weights"}, "published_runtime": read(BUNDLE / "runtime/safeguard-test.json").get("model"),
              "rows": out}
    path = pathlib.Path("docs/guard-configuration/local-reproduction/safeguard.json")
    path.write_text(json.dumps(result, indent=1) + "\n")
    print(json.dumps({k: v for k, v in result.items() if k != "rows"}, indent=1))


def run(exp, limit=None, concurrency=32):
    pid, policy = frozen_policy(MODEL)
    path = OUT / exp / f"{MODEL}{'.smoke' if limit else ''}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    done = {json.loads(l)["id"] for l in path.read_text().splitlines()} if path.exists() else set()
    todo = [j for j in jobs(exp, "work/guard-configuration/stepguard-state", limit) if j["id"] not in done]
    start, errors = time.monotonic(), 0

    def one(j):
        body = {"content": j.pop("content"), "policy": policy}
        r = decide(body)
        return {**j, "model": MODEL, "policy_id": pid, "request_sha256": hash_value(body), "prediction": r["prediction"],
                "score": None, "error_type": r["error_type"], "seconds": r["seconds"],
                "completion_tokens": (r.get("usage") or {}).get("completion_tokens")}
    with path.open("a") as f, ThreadPoolExecutor(concurrency) as pool:
        for n, row in enumerate(pool.map(one, todo), 1):
            errors += row["prediction"] == "ERROR"
            f.write(json.dumps(row, sort_keys=True) + "\n")
            f.flush()
            if n % 200 == 0 or n == len(todo):
                print(json.dumps({"model": MODEL, "exp": exp, "done": n, "of": len(todo), "errors": errors,
                                  "minutes": round((time.monotonic() - start) / 60, 1)}), flush=True)
                if free_gb() < MIN_FREE_GB:
                    raise SystemExit(f"stopping: only {free_gb():.1f} GB of memory free")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--exp", choices=["repro", "e5", "e6", "e6p"], required=True)
    p.add_argument("--limit", type=int)
    a = p.parse_args()
    repro() if a.exp == "repro" else run(a.exp, a.limit)
