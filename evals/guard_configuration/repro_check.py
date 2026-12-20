"""Repeat a few published StepGuard decisions on the local GPU before any new run (plan: local
reproduction check). Inputs are rebuilt from the restored data and the published policy, and each
request hash must equal the published one, so a difference can only come from the runtime.

  PYTHONPATH=. gpu-run ENV/bin/python -m evals.guard_configuration.repro_check --model shieldstral \
      --state work/guard-configuration/stepguard-state [--vendor DIR] [--n 32]
"""
import argparse
import json
import pathlib
import time

from evals.stepguard.common import data, hash_value, metadata, read, rows

BUNDLE = pathlib.Path("reports/stepguard-native")
OUT = pathlib.Path("docs/guard-configuration/local-reproduction")


def check(model, state, vendor=None, n=32, policy="initial"):
    from evals.prompt_injection.infer import Native
    plan = []
    for task in ("action", "trajectory"):
        published = sorted(rows(BUNDLE / f"predictions/{model}/{task}/test/{policy}.jsonl"), key=lambda r: r["id"])[:n]
        text = {r["id"]: r for r in data(state, task, "test")}
        p = read(BUNDLE / f"policies/{task}/{model}.json")[policy]
        for old in published:
            body = {"content": text[old["id"]]["prompt"], "policy": p}
            job = dict(metadata(text[old["id"]]), policy_id=policy, body=body, request_sha256=hash_value(body))
            assert job["request_sha256"] == old["request_sha256"], f"input differs from the published request: {old['id']}"
            plan.append((task, old, job))
    engine, start, out = Native(model, vendor), time.monotonic(), []
    for task, old, job in plan:
        new = engine.forward([engine.encode(job)])[0]
        out.append({"id": old["id"], "task": task, "published": old["prediction"], "local": new["prediction"],
                    "published_score": old.get("score"), "local_score": new.get("score")})
    diffs = [abs(r["published_score"] - r["local_score"]) for r in out if r["published_score"] is not None and r["local_score"] is not None]
    result = {
        "model": model, "policy": policy, "requests": len(out),
        "same_decision": sum(r["published"] == r["local"] for r in out),
        "changed": [r for r in out if r["published"] != r["local"]],
        "max_score_difference": max(diffs) if diffs else None,
        "mean_score_difference": sum(diffs) / len(diffs) if diffs else None,
        "seconds": round(time.monotonic() - start, 1),
        "local": {"torch": engine.torch.__version__, "gpu": engine.torch.cuda.get_device_name()},
        "published_runtime": {k: read(BUNDLE / f"runtime/{model}-test.json").get(k) for k in ("torch", "gpu", "dtype")},
        "rows": out,
    }
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"{model}.json").write_text(json.dumps(result, indent=1) + "\n")
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--model", required=True)
    p.add_argument("--state", required=True)
    p.add_argument("--vendor")
    p.add_argument("--n", type=int, default=32)
    r = check(**vars(p.parse_args()))
    print(json.dumps({k: v for k, v in r.items() if k != "rows"}, indent=1))
