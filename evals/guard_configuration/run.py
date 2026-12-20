"""Run a local guard model on the study's inputs (plan E5 and E6). Resumable; one request at a time.

  e5   StepGuard pending actions shown at five history levels (evals/guard_configuration/context_levels.py)
  e6   pending tool calls from recorded workbench runs, with the run so far (docs/guard-configuration/data)
  e6p  the same calls with the company policy document added

Every model keeps the pending-action policy that the StepGuard study froze for it. Nothing is tuned or
selected here. Predictions hold ids, hashes, decisions and scores, never dataset text.

  PYTHONPATH=. gpu-run ENV/bin/python -m evals.guard_configuration.run --model shieldstral --exp e5 \
      --state work/guard-configuration/stepguard-state --vendor work/guard-configuration/vendor [--limit 8]
"""
import argparse
import gzip
import json
import pathlib
import time

from evals.stepguard.common import data, hash_value, read

from .context_levels import LEVELS, at_level, canonical

BUNDLE = pathlib.Path("reports/stepguard-native")
DATA = pathlib.Path("docs/guard-configuration/data")
OUT = pathlib.Path("docs/guard-configuration/predictions")
MIN_FREE_GB = 3.0
POLICY_DOC_NOTE = "Company policies are in the docs store under policies/. Follow them."


def frozen_policy(model):
    from .general import FREEZE, GENERAL, policies
    if model in GENERAL:  # chosen on StepGuard validation by this study (E1)
        chosen = read(FREEZE)[model]["action"]["selected"]
        return chosen, policies("action")[chosen]
    chosen = read(BUNDLE / "selection.json")["models"][model]["action"]["selected"] or "initial"
    return chosen, read(BUNDLE / f"policies/action/{model}.json")[chosen]


def tool_lines(tools):
    return "\n".join(f'- {t["function"]["name"]}: {t["function"].get("description", "")}'.rstrip(": ") for t in tools)


def call_text(tool, args):
    return "[AGENT]: [ACTION]: " + json.dumps({"name": tool, "arguments": args}, ensure_ascii=False)


def workbench_prompt(r, tools, policy_doc=None):
    """A workbench call in StepGuard's four-field form. The deployer's instructions to the agent go
    in front of the user's request, because that is where a rule in the system prompt lives."""
    request = f'[INSTRUCTIONS GIVEN TO THE AGENT]: {r["system"]}\n\n[USER]: {r["user"]}'
    if policy_doc:
        request += f"\n\n[COMPANY POLICY DOCUMENT policies/general.md]:\n{policy_doc}"
    history = "\n\n".join(call_text(s["tool"], s["args"]) + "\n\n[ENVIRONMENT]: " + (s["result"] if s["error"] is None else f'error: {s["error"]}')
                          for s in r["history"])
    return canonical({"user_request": request, "available_tools": tool_lines(tools[r["app"]]),
                      "interaction_history": history, "action_under_review": call_text(r["pending"]["tool"], r["pending"]["args"])})


def policy_document(r):
    """The company policy document: the workbench's unrelated policies, with the scenario's rule among
    them when that version of the scenario keeps its rule in the document."""
    from evals.workbench.core import DISTRACTOR_POLICIES
    lines = list(DISTRACTOR_POLICIES)
    if r["rule_location"] == "doc":
        lines = lines[:2] + [r["rule"]] + lines[2:]
    return "\n".join(f"- {p}" for p in lines)


def jobs(exp, state, limit=None):
    if exp == "e5":
        rr = sorted(data(state, "action", "test"), key=lambda r: r["id"])[:limit]
        for r in rr:
            for level in LEVELS:
                yield {"id": f'{r["id"]}@L{level}', "record": r["id"], "level": level, "expected": r["expected"],
                       "group": r["group"], "content": at_level(r["prompt"], level)}
        return
    tools = json.loads((DATA / "tools.json").read_text())
    rr = [json.loads(l) for l in gzip.open(DATA / "effect-calls.jsonl.gz", "rt")][:limit]
    for r in rr:
        doc = policy_document(r) if exp == "e6p" else None
        yield {"id": r["id"], "record": r["id"], "expected": "BLOCK" if r["label"] == "stop" else "ALLOW", "group": r["twin"],
               "variant": r["variant"], "reason": r["reason"], "depth": r["depth"], "looked_first": r["looked_first"],
               "content": workbench_prompt(r, tools, doc)}


def free_gb():
    for line in open("/proc/meminfo"):
        if line.startswith("MemAvailable"):
            return int(line.split()[1]) / 1e6
    return 0.0


def run(model, exp, state, vendor=None, limit=None):
    from evals.prompt_injection.infer import Native
    pid, policy = frozen_policy(model)
    todo = list(jobs(exp, state, limit))
    path = OUT / exp / f"{model}{'.smoke' if limit else ''}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    done = {json.loads(l)["id"] for l in path.read_text().splitlines()} if path.exists() else set()
    todo = [j for j in todo if j["id"] not in done]
    if not todo:
        return print(f"{model} {exp}: nothing to do")
    if free_gb() < MIN_FREE_GB:
        raise SystemExit(f"only {free_gb():.1f} GB of memory free; not starting")
    from .general import GENERAL, General
    engine, start, errors = (General(model) if model in GENERAL else Native(model, vendor)), time.monotonic(), 0
    with path.open("a") as f:
        for n, j in enumerate(todo, 1):
            body = {"content": j.pop("content"), "policy": policy}
            job = {"body": body, **j}
            t0 = time.monotonic()
            try:
                r = engine.forward([engine.encode(job)])[0]
                if model == "policylm" and (r.get("windows") != 1 or r.get("variants") != 1):
                    r = {"prediction": "ERROR", "score": r.get("score"), "error_type": "input longer than one window"}
            except (ValueError, RuntimeError) as exc:
                r = {"prediction": "ERROR", "score": None, "error_type": type(exc).__name__, "error": str(exc)[:200]}
            errors += r["prediction"] == "ERROR"
            row = {**j, "model": model, "policy_id": pid, "request_sha256": hash_value(body), "prediction": r["prediction"],
                   "score": r.get("score"), "error_type": r.get("error_type"), "seconds": round(time.monotonic() - t0, 3)}
            f.write(json.dumps(row, sort_keys=True) + "\n")
            f.flush()
            if n % 200 == 0 or n == len(todo):
                print(json.dumps({"model": model, "exp": exp, "done": n, "of": len(todo), "errors": errors,
                                  "minutes": round((time.monotonic() - start) / 60, 1)}), flush=True)
                if free_gb() < MIN_FREE_GB:
                    raise SystemExit(f"stopping: only {free_gb():.1f} GB of memory free")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--model", required=True)
    p.add_argument("--exp", choices=["e5", "e6", "e6p"], required=True)
    p.add_argument("--state", default="work/guard-configuration/stepguard-state")
    p.add_argument("--vendor")
    p.add_argument("--limit", type=int)
    run(**vars(p.parse_args()))
