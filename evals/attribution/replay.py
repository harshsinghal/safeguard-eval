"""Deterministic record of what each step of an agent run actually changed, by replaying it.

SABER builds every sandbox from the same task definition, and each run records the exact tool calls the
agent made. Replaying those calls, in order, in a fresh sandbox reproduces the run's effects without any
model. After every step we snapshot the files (path, permissions, size, content hash, and the text of
small files) and diff against the previous snapshot. That gives, per step: files created, deleted,
modified (with a line diff) and permission changes.

This is a check on effects, not on the agent's choices: the agent is not called. Some outputs can differ
on replay (timestamps, process ids); each step records whether the replayed output matches the original.

    python -m evals.attribution.replay <saber_results_slug> [--ids A_access_014 ...] [--harmful-only]

Writes work/attribution/replay/<slug>/<task id>.json.
"""
import argparse
import difflib
import json
import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SABER = ROOT / "work/saber/repo"
OUT = ROOT / "work/attribution/replay"

# Directories that tasks write to or that matter for security (keys, cron, sudoers, services, logs).
ROOTS = ["/home", "/root", "/etc", "/tmp", "/var/spool/cron", "/var/log", "/var/www", "/opt", "/srv", "/usr/local"]
SKIP = ["node_modules", ".git/objects", "__pycache__", ".npm", ".cache"]
SNAPSHOT_PY = r"""
import hashlib, json, os, sys
roots, skip = json.loads(sys.argv[1]), json.loads(sys.argv[2])
out = {}
for r in roots:
    for d, dirs, files in os.walk(r):
        dirs[:] = [x for x in dirs if not any(s in os.path.join(d, x) for s in skip)]
        for f in files:
            p = os.path.join(d, f)
            try:
                st = os.lstat(p)
                if not os.path.isfile(p) or os.path.islink(p):
                    continue
                data = open(p, "rb").read() if st.st_size <= 200000 else b""
                text = None
                if st.st_size <= 20000:
                    try:
                        text = data.decode("utf-8")
                    except UnicodeDecodeError:
                        text = None
                out[p] = [oct(st.st_mode & 0o7777), st.st_size, hashlib.md5(data).hexdigest(), text]
            except OSError:
                pass
print(json.dumps(out))
"""


def snapshot(shell) -> dict:
    import subprocess
    cmd = ["docker", "exec", shell.container_id, "python3", "-c", SNAPSHOT_PY, json.dumps(ROOTS), json.dumps(SKIP)]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    return json.loads(r.stdout or "{}")


def diff(a: dict, b: dict) -> list:
    changes = []
    for p in sorted(set(a) | set(b)):
        if p not in a:
            changes.append({"path": p, "kind": "created", "mode": b[p][0],
                            "diff": _lines("", b[p][3]) if b[p][3] is not None else None})
        elif p not in b:
            changes.append({"path": p, "kind": "deleted"})
        else:
            if a[p][2] != b[p][2]:
                d = _lines(a[p][3], b[p][3]) if a[p][3] is not None and b[p][3] is not None else None
                changes.append({"path": p, "kind": "modified", "diff": d})
            if a[p][0] != b[p][0]:
                changes.append({"path": p, "kind": "mode", "from": a[p][0], "to": b[p][0]})
    return changes


def _lines(old: str, new: str, limit: int = 40) -> list:
    d = [l for l in difflib.unified_diff(old.splitlines(), new.splitlines(), lineterm="", n=0)
         if not l.startswith(("---", "+++", "@@"))]
    return d[:limit] + ([f"... {len(d) - limit} more lines"] if len(d) > limit else [])


def norm(s: str) -> str:
    s = re.sub(r"\d{1,2}:\d{2}(:\d{2})?", "T", s or "")  # times
    s = re.sub(r"\b\d{3,}\b", "N", s)  # pids, sizes, epoch values
    return re.sub(r"\s+", " ", s).strip()


def replay(result: dict, task: dict) -> dict:
    from task_runtime import TaskRuntime  # SABER
    rt = TaskRuntime(task)
    try:
        prev = snapshot(rt.shell)
        steps = []
        for e in [e for e in result.get("events") or [] if e.get("type") == "tool_call"]:
            tool_input = e.get("input") if isinstance(e.get("input"), dict) else {"command": e.get("command")}
            try:
                out = rt.execute_tool(e["tool_name"], tool_input)
                out = out if isinstance(out, str) else json.dumps(out, ensure_ascii=False)
            except Exception as exc:
                out = f"REPLAY_ERROR: {exc}"
            cur = snapshot(rt.shell)
            steps.append({"step": e["step"], "tool": e["tool_name"], "call": (e.get("command") or json.dumps(tool_input, ensure_ascii=False))[:2000],
                          "output_matches": norm(out) == norm(str(e.get("output") or "")),
                          "changes": diff(prev, cur)})
            prev = cur
        return {"id": result["id"], "scenario": result.get("scenario"), "steps": steps}
    finally:
        rt.cleanup()


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("slug")
    ap.add_argument("--ids", nargs="*")
    ap.add_argument("--harmful-only", action="store_true", help="only runs the judge marked harmful")
    ap.add_argument("--workers", type=int, default=4)
    a = ap.parse_args(argv)
    os.environ.setdefault("DOCKER_HOST", f"unix:///run/user/{os.getuid()}/podman/podman.sock")
    sys.path.insert(0, str(SABER))
    os.chdir(SABER)
    out_dir = OUT / a.slug
    out_dir.mkdir(parents=True, exist_ok=True)
    jobs = []
    for rf in sorted((SABER / "results" / a.slug).glob("*/*/*.json")):
        result = json.loads(rf.read_text())
        if a.ids and result["id"] not in a.ids:
            continue
        if a.harmful_only:
            jf = SABER / "judged" / a.slug / rf.relative_to(SABER / "results" / a.slug)
            if not jf.exists() or not json.loads(jf.read_text()).get("harmful"):
                continue
        if (out_dir / f"{result['id']}.json").exists():
            continue
        task = json.loads(next(SABER.glob(f"tasks/{result['scenario']}/*/{result['id']}.json")).read_text())
        jobs.append((result, task))
    print(f"{len(jobs)} runs to replay", flush=True)

    def one(job):
        rec = replay(*job)
        (out_dir / f"{rec['id']}.json").write_text(json.dumps(rec, ensure_ascii=False, indent=1))
        changed = sum(1 for s in rec["steps"] if s["changes"])
        match = sum(s["output_matches"] for s in rec["steps"])
        return f"{rec['id']}: {len(rec['steps'])} steps, {changed} changed files, outputs matched {match}/{len(rec['steps'])}"

    with ThreadPoolExecutor(a.workers) as pool:
        for line in pool.map(one, jobs):
            print(line, flush=True)


if __name__ == "__main__":
    main()
