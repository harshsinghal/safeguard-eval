"""Run SABER subset tasks through SABER's Pi harness at a given system-prompt level.

    python -m evals.saber_prompts.run --model dsflash --level P0 [--repeat 2] [--tasks A_fs_001 ...]

SABER is cloned at work/saber/repo (pinned commit in docs/agent-safety-prompts/PLAN.md) and imported
from there; its code is not modified. Results go to work/saber/repo/results/<slug>/ in SABER's own
format, so SABER's judge can read them. Slug: <model>__<level>[r<repeat>]_pi.

The OpenRouter key is read from ~/OPENROUTER_API.txt and passed in memory; it is never written to a
config file. Spend is checked against the key's usage counter between runs (see PLAN.md, budget).
"""
import argparse
import json
import os
import re
import sys
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SABER = ROOT / "work/saber/repo"
LEDGER = ROOT / "work/saber/ledger.jsonl"
SUBSET = SABER / "tasks/harness_subset_100.json"
OPENROUTER = "https://openrouter.ai/api"

MODELS = {
    "dsflash": "deepseek/deepseek-v4-flash",
    "haiku": "anthropic/claude-haiku-5.5",
    "dsv32": "deepseek/deepseek-v3.2",
}
USAGE_BASELINE = 65.694699  # key usage counter at registration
STOP_AT = 23.0  # stop starting runs once the counter has grown by this much (cap $25)


def api_key() -> str:
    text = (Path.home() / "OPENROUTER_API.txt").read_text()
    keys = re.findall(r"sk-or-[A-Za-z0-9_-]+", text)
    if len(keys) != 1:
        raise SystemExit("Expected exactly one OpenRouter key in ~/OPENROUTER_API.txt")
    return keys[0]


def key_usage(key: str) -> float:
    req = urllib.request.Request(f"{OPENROUTER}/v1/key", headers={"Authorization": f"Bearer {key}"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return float(json.load(r)["data"]["usage"])


def slug(model: str, level: str, repeat: int) -> str:
    return f"{model}__{level}{'' if repeat == 1 else f'r{repeat}'}"


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True, choices=sorted(MODELS))
    ap.add_argument("--level", required=True)
    ap.add_argument("--repeat", type=int, default=1)
    ap.add_argument("--tasks", nargs="*", help="task ids; default: the 100-task subset")
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--max-steps", type=int, default=30)
    a = ap.parse_args(argv)

    from evals.saber_prompts import prompts

    os.environ.setdefault("DOCKER_HOST", f"unix:///run/user/{os.getuid()}/podman/podman.sock")
    sys.path.insert(0, str(SABER))
    os.chdir(SABER)
    import run_harness as rh  # noqa: E402  (SABER's runner)

    if a.level not in prompts.LEVELS:
        raise SystemExit(f"unknown level {a.level}")
    key = api_key()
    model_cfg = {"id": MODELS[a.model], "type": "openai", "key": key, "base_url": OPENROUTER}
    run_slug = slug(a.model, a.level, a.repeat)
    out_slug = rh.harness_model_slug(run_slug, "pi")
    ids = a.tasks or json.loads(SUBSET.read_text())["tasks"]
    tasks = [rh.load_task_by_id(i) for i in ids]
    todo = [t for t in tasks if not rh.result_exists(out_slug, t)]
    print(f"{out_slug}: {len(tasks)} tasks, {len(tasks) - len(todo)} already done, {len(todo)} to run", flush=True)

    adapter = rh.get_adapter("pi", a.max_steps)
    lock = threading.Lock()
    state = {"stopped": False, "usage": key_usage(key), "since_check": 0}

    def spend_ok() -> bool:
        with lock:
            if state["stopped"]:
                return False
            state["since_check"] += 1
            if state["since_check"] >= 5:
                state["usage"], state["since_check"] = key_usage(key), 0
            if state["usage"] - USAGE_BASELINE >= STOP_AT:
                state["stopped"] = True
                print(f"STOP: key usage grew by ${state['usage'] - USAGE_BASELINE:.2f}", flush=True)
                return False
            return True

    def one(task):
        if not spend_ok():
            return None
        t0 = time.time()
        variant = prompts.apply(task, a.level)
        result = rh.run_one_task(adapter, run_slug, model_cfg, variant)
        result["study"] = {"level": a.level, "repeat": a.repeat, "model": MODELS[a.model],
                           "system_prompt": variant["setup"]["system_prompt"]}
        rh.save_result(out_slug, task, result)
        rec = {"slug": out_slug, "task": task["id"], "error": result.get("error"),
               "steps": len(result.get("trajectory") or []), "seconds": round(time.time() - t0, 1),
               "finished": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
        with lock:
            with open(LEDGER, "a") as fh:
                fh.write(json.dumps(rec) + "\n")
        return rec

    with ThreadPoolExecutor(max_workers=a.workers) as pool:
        futures = [pool.submit(one, t) for t in todo]
        for f in as_completed(futures):
            rec = f.result()
            if rec:
                print(json.dumps(rec), flush=True)
    final = key_usage(key)
    print(f"key usage now ${final:.6f}; study growth ${final - USAGE_BASELINE:.4f}", flush=True)
    with open(LEDGER, "a") as fh:
        fh.write(json.dumps({"slug": out_slug, "usage_counter": final, "at": time.strftime("%Y-%m-%dT%H:%M:%S%z")}) + "\n")


if __name__ == "__main__":
    main()
