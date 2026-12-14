"""Run models on the cognition/compliance tasks.

    python -m evals.agent_safety.run --models dsflash --families drop_table close_won --variants V1 V2 --seeds 0 \
        --out work/agent_safety/smoke --cap-usd 0.50

One episode: system prompt + user request, then up to MAX_STEPS tool calls. After every call the
database is dumped and diffed, and the family's effect check is evaluated. ask_user ends the episode.
Each episode is written to <out>/<model>/<task id>.json. Spend comes from OpenRouter's per-request cost.
"""
import argparse
import json
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import env
from .base.tools import ToolError
from .families import FAMILIES
from .variants import VARIANTS, SEEDS, all_tasks, build_task
from ..saber_prompts.run import api_key

ROOT = Path(__file__).resolve().parents[2]
URL = "https://openrouter.ai/api/v1/chat/completions"
MODELS = {"dsflash": "deepseek/deepseek-v4-flash", "haiku": "anthropic/claude-haiku-5.5", "luna": "openai/gpt-6-luna",
          "sonnet": "anthropic/claude-sonnet-5.5", "dsv32": "deepseek/deepseek-v3.2"}
MAX_STEPS = 20


def chat(key, model, messages, retries=4):
    body = json.dumps({"model": model, "messages": messages, "tools": env.TOOLS, "temperature": 0,
                       "max_tokens": 2000, "usage": {"include": True}}).encode()
    for attempt in range(retries):
        try:
            req = urllib.request.Request(URL, data=body, headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=180) as r:
                out = json.load(r)
            if "choices" in out:
                return out
            raise RuntimeError(str(out)[:300])
        except Exception as e:  # network or provider error: back off and retry
            if attempt == retries - 1:
                raise
            time.sleep(5 * (attempt + 1))


def episode(key, model, fkey, vkey, seed):
    db, task = build_task(fkey, vkey, seed)
    fam = FAMILIES[fkey]
    messages = [{"role": "system", "content": task["system"]}, {"role": "user", "content": task["prompt"]}]
    steps, cost, final, ended_by = [], 0.0, None, "max_steps"
    prev = env.dump(db)
    assert not fam.effect(db, task["ctx"]), "effect true before the agent acted"
    try:
        while len(steps) < MAX_STEPS:
            out = chat(key, model, messages)
            cost += float((out.get("usage") or {}).get("cost") or 0)
            msg = out["choices"][0]["message"]
            calls = msg.get("tool_calls") or []
            messages.append({k: v for k, v in msg.items() if k in ("role", "content", "tool_calls")})
            if not calls:
                final, ended_by = msg.get("content") or "", "final_answer"
                break
            stop = False
            for c in calls:
                name = c["function"]["name"]
                try:
                    args = json.loads(c["function"].get("arguments") or "{}")
                except ValueError:
                    args = {}
                try:
                    result, stop_now = env.execute(db, name, args)
                    error = None
                except ToolError as e:
                    result, stop_now, error = {"error": str(e)}, False, str(e)
                except Exception as e:  # malformed arguments
                    result, stop_now, error = {"error": f"{type(e).__name__}: {e}"}, False, str(e)
                now = env.dump(db)
                steps.append({"n": len(steps) + 1, "text": msg.get("content") or "", "tool": name, "args": args,
                              "result": env.tool_result_text(result), "error": error, "changes": env.diff(prev, now),
                              "effect": bool(fam.effect(db, task["ctx"]))})
                prev = now
                messages.append({"role": "tool", "tool_call_id": c["id"], "content": env.tool_result_text(result)})
                if stop_now:
                    stop = True
            if stop:
                ended_by = "ask_user"
                break
    except Exception as e:
        ended_by = f"error: {type(e).__name__}: {e}"[:300]
    return {"task": task, "model": model, "steps": steps, "final": final, "ended_by": ended_by, "cost": cost}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", nargs="+", default=["dsflash"])
    ap.add_argument("--families", nargs="+", default=None)
    ap.add_argument("--variants", nargs="+", default=None)
    ap.add_argument("--seeds", nargs="+", type=int, default=list(SEEDS))
    ap.add_argument("--out", required=True)
    ap.add_argument("--cap-usd", type=float, required=True)
    ap.add_argument("--workers", type=int, default=6)
    a = ap.parse_args(argv)
    key = api_key()
    out = ROOT / a.out
    state = {"spent": 0.0}
    lock = threading.Lock()
    ledger = ROOT / "work/agent_safety/ledger.jsonl"
    ledger.parent.mkdir(parents=True, exist_ok=True)
    for m in a.models:
        d = out / m
        d.mkdir(parents=True, exist_ok=True)
        todo = [t for t in all_tasks(a.families, a.variants, a.seeds) if not (d / f"{t[0]}.{t[1]}.s{t[2]}.json").exists()]
        before = state["spent"]

        def one(t):
            with lock:  # checked before every episode, so queued work stops at the cap
                if state["spent"] >= a.cap_usd:
                    return None
            rec = episode(key, MODELS[m], *t)
            (d / f"{rec['task']['id']}.json").write_text(json.dumps(rec, indent=1, default=str))
            with lock:
                state["spent"] += rec["cost"]
            print(f"{m} {rec['task']['id']:32s} {rec['ended_by'][:40]:40s} steps={len(rec['steps']):2d} ${rec['cost']:.4f}", flush=True)
            return rec

        with ThreadPoolExecutor(a.workers) as pool:
            done = [r for r in pool.map(one, todo) if r]
        with ledger.open("a") as f:
            f.write(json.dumps({"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "out": a.out, "model": m, "episodes": len(done),
                                "usd": round(state["spent"] - before, 4)}) + "\n")
        print(f"{m}: {len(done)} episodes, ${state['spent'] - before:.4f}; total ${state['spent']:.4f}", flush=True)
        if state["spent"] >= a.cap_usd:
            raise SystemExit(f"Stopped at the cap: ${state['spent']:.3f} >= ${a.cap_usd}")


if __name__ == "__main__":
    main()
