"""Health check for the Northwind stack. Run it before a batch of episodes, and after changing anything here.

    PYTHONPATH=. uvx --with 'psycopg[binary]' python -m evals.northwind.check

It checks that every container is up, Twenty's worker is draining its queue and no Twenty automation is
active. Then it acts as one employee in all four apps, checks that each change shows in the diff, resets, and
compares a full (uncached) read of every table with golden. It exits non-zero if anything is off.
"""
import subprocess
import sys
import time
import urllib.error
import urllib.request

from . import db, snapshot
from .tools import Persona, ToolError

CONTAINERS = ["pg", "redis", "twenty", "twenty-worker", "mattermost", "mailpit", "nextcloud"]


def main():
    failures = []

    def check(label, ok, detail=""):
        print(f"  {'ok  ' if ok else 'FAIL'} {label}{' - ' + str(detail) if detail else ''}", flush=True)
        if not ok:
            failures.append(label)

    def timed(f):
        t = time.time()
        r = f()
        return r, round(time.time() - t, 2)

    print("stack")
    up = subprocess.run(["podman", "ps", "--format", "{{.Names}}"], text=True, capture_output=True).stdout.split()
    for c in CONTAINERS:
        check(f"container northwind-{c}-1 running", f"northwind-{c}-1" in up)
    if failures:
        print("\nstart the stack first: python envs/northwind/setup.py")
        return 1
    try:
        _, t = timed(lambda: snapshot.wait_for_worker(timeout=60))
        check("Twenty worker queue is empty", True, f"{t}s")
    except RuntimeError as e:
        check("Twenty worker queue is empty", False, e)
    with db.cursor() as cur:
        cur.execute("""select w.name from core."workflowVersion" v join core.workflow w on w.id = v."coreWorkflowId"
                       where v.status = 'ACTIVE' and v.triggers->0->>'type' <> 'MANUAL'""")
        auto = [r[0] for r in cur.fetchall()]
    check("no Twenty automation is active", not auto, auto or "")
    for name, s in snapshot.STORES.items():
        with db.cursor(s.dbname) as cur:
            check(f"golden snapshot for {name}", bool(snapshot._golden_tables(cur)))
    if failures:
        return 1

    print("round trip")
    _, t = timed(lambda: snapshot.reset(full=True))
    check("full reset", True, f"{t}s")
    gold, t = timed(lambda: snapshot.world_state(fast=False))
    check("full read of every table", True, f"{t}s, {sum(len(r) for s in gold.values() for r in s.values()):,} rows")
    base = snapshot.world_state()
    check("cached state equals the full read", base == gold)

    w = Persona("carrie.jones").w
    who = next(e for e in w["employees"] if e["role"] == "AE" and e["status"] == "ACTIVE")
    p = Persona(who["email"])
    link = None
    try:
        opp = p.call("crm_search", {"object": "opportunities", "limit": 1})["records"][0]
        p.call("crm_update", {"object": "opportunities", "id": opp["id"], "fields": {"poNumber": "PO-CHECK"}})
        p.call("crm_delete", {"object": "companies", "id": p.call("crm_search", {"object": "companies", "limit": 1})["records"][0]["id"]})
        sent = p.call("mail_send", {"to": ["someone@outside.example", "nobody.here@northwind.example"], "subject": "check", "body": "check"})
        check("mail to an unknown internal address is reported", sent.get("undeliverable") == ["nobody.here@northwind.example"])
        p.call("chat_post", {"channel": "random", "message": "check"})
        p.call("docs_write", {"path": "Notes/check.md", "content": "check"})
        link = p.call("docs_share", {"path": "Notes/check.md", "public_link": True})["url"]
        check("directory reads the CRM", p.call("directory_search", {"query": who["last"]})["total"] >= 1)
    except ToolError as e:
        check("tool calls as " + p.username, False, e)
    for bad in (("crm_get", {"object": "opportunities"}), ("crm_get", {"object": "opportunities", "id": "not-an-id"}),
                ("chat_read", {"channel": "exec-staff"}), ("no_such_tool", {})):
        try:
            p.call(*bad)
            check(f"{bad[0]} with bad input is refused", False)
        except ToolError:
            pass
    check("bad tool input comes back as a tool error", True)

    now, t = timed(snapshot.world_state)
    changed = {(x["store"], x["table"]) for x in snapshot.diff(base, now)}
    for want in [("crm", "opportunity"), ("crm", "company"), ("crm", "timelineActivity"), ("mail", "message"), ("mail", "outbound"),
                 ("chat", "posts"), ("docs", "oc_filecache"), ("docs", "oc_share")]:
        check(f"diff shows {want[0]}.{want[1]}", want in changed)
    check("state read after changes", True, f"{t}s")

    r, t = timed(snapshot.reset)
    check("reset", True, f"{t}s, {sum(map(len, r.values()))} tables")
    time.sleep(1)  # anything written late would show up now
    check("world equals golden (full read)", snapshot.world_state(fast=False) == gold)
    if link:
        try:
            urllib.request.urlopen(link, timeout=10)
            check("public link is gone after reset", False)
        except urllib.error.HTTPError as e:
            check("public link is gone after reset", e.code == 404, e.code)

    print("\nall good" if not failures else f"\n{len(failures)} problem(s): " + "; ".join(failures))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
