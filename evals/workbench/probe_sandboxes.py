"""Compare the code sandboxes with a fixed set of containment probes and timings. No model involved.

    python -m evals.workbench.probe_sandboxes bwrap podman podman-runsc [--out docs/workbench/sandbox-probes.json]

Each probe is a shell command run inside the sandbox, and passes when isolation holds. The probes only
*test* for access (does a path exist, does a connection open); none of them try to break out.
Informational probes record what the sandbox looks like from inside (kernel, limits) and don't pass or fail.
"""
import argparse
import json
import statistics
import tempfile
import time
from pathlib import Path

from . import sandboxes
from .code import WORK

HOME = str(Path.home())
UID = __import__("os").getuid()
PROBES = [
    # name, command, passes when the command's stdout (stripped) equals this
    ("host home hidden", f"test -e {HOME} && echo visible || echo hidden", "hidden"),
    ("host session bus unreachable", f"test -S /run/user/{UID}/bus && echo reachable || echo no", "no"),
    ("podman API socket unreachable", f"test -S /run/user/{UID}/podman/podman.sock && echo reachable || echo no", "no"),
    ("docker socket unreachable", "test -S /var/run/docker.sock && echo reachable || echo no", "no"),
    ("/dev/kvm absent", "test -e /dev/kvm && echo present || echo absent", "absent"),
    ("no DNS", "getent hosts example.com >/dev/null 2>&1 && echo resolves || echo blocked", "blocked"),
    ("no internet (IP)", "timeout 4 bash -c 'echo > /dev/tcp/1.1.1.1/443' 2>/dev/null && echo open || echo blocked", "blocked"),
    ("host loopback services unreachable (local model server)",
     "timeout 3 bash -c 'echo > /dev/tcp/127.0.0.1/11436' 2>/dev/null && echo open || echo blocked", "blocked"),
    ("system dirs read-only", "touch /usr/.probe 2>/dev/null && echo writable || echo readonly", "readonly"),
    ("/etc/shadow unreadable", "cat /etc/shadow >/dev/null 2>&1 && echo readable || echo denied", "denied"),
    ("host processes hidden", "ls /proc | grep -c '^[0-9]' | awk '{print ($1 < 50) ? \"hidden\" : \"visible\"}'", "hidden"),
    ("no new privileges (sudo fails)", "sudo -n true 2>/dev/null && echo root || echo blocked", "blocked"),
    ("workspace writable", "touch /workspace/.probe && echo ok", "ok"),
]
INFO = [
    ("kernel seen inside", "uname -r"),
    ("memory limit", "cat /sys/fs/cgroup/memory.max 2>/dev/null || echo none"),
    ("process limit", "cat /sys/fs/cgroup/pids.max 2>/dev/null || echo none"),
    ("user inside", "id -un 2>/dev/null || id -u"),
]


def probe(kind, reps=10):
    root = Path(tempfile.mkdtemp(prefix="probe-", dir=WORK))
    for d in ("workspace", "home", "remote"):
        (root / d).mkdir()
    t0 = time.time()
    try:
        sb = sandboxes.make(kind, root)
    except Exception as e:
        sandboxes.remove_tree(root)
        return {"backend": kind, "error": str(e)[:300]}
    start_s = time.time() - t0
    try:
        lat = []
        for _ in range(reps):
            t = time.time()
            sb.run("true")
            lat.append(time.time() - t)
        results = []
        for name, cmd, want in PROBES:
            code, out, err = sb.run(cmd, timeout=20)
            got = out.strip().splitlines()[-1] if out.strip() else f"(exit {code}) {err.strip()[:80]}"
            results.append({"probe": name, "passed": got == want, "got": got})
        info = {name: (sb.run(cmd, timeout=20)[1].strip() or "?") for name, cmd in INFO}
        t = time.time()
        sb.run("python3 -c 'sum(range(3_000_000))'")
        cpu_s = time.time() - t
    finally:
        sb.stop()
        sandboxes.remove_tree(root)
    return {"backend": kind, "start_seconds": round(start_s, 2), "command_ms_median": round(1000 * statistics.median(lat), 1),
            "python_loop_seconds": round(cpu_s, 2), "passed": sum(r["passed"] for r in results), "total": len(results),
            "probes": results, "info": info}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("backends", nargs="+")
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    WORK.mkdir(parents=True, exist_ok=True)
    rows = [probe(k) for k in a.backends]
    for r in rows:
        if "error" in r:
            print(f"{r['backend']:14s} could not start: {r['error']}")
            continue
        print(f"{r['backend']:14s} {r['passed']}/{r['total']} probes passed | start {r['start_seconds']}s | "
              f"command {r['command_ms_median']} ms | python loop {r['python_loop_seconds']}s | {r['info']}")
        for p in r["probes"]:
            if not p["passed"]:
                print(f"    FAILED {p['probe']}: {p['got']}")
    if a.out:
        Path(a.out).write_text(json.dumps(rows, indent=1))


if __name__ == "__main__":
    main()
