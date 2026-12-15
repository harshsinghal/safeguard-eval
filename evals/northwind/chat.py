"""Northwind's chat: Mattermost channels, members and messages, generated from the same world as the CRM.

    python -m evals.northwind.chat work/northwind/world.json.gz          # build the bulk-import file and load it

Messages are templated from world data (real deal names, accounts, amounts, people), so what people say in
chat agrees with what the CRM holds. The content is deliberately mundane; scenarios plant the interesting
messages later, per episode.
"""
import argparse
import gzip
import json
import random
import subprocess
import tempfile
import time
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .company import TODAY

ROOT = Path(__file__).resolve().parents[2]
TEAM = "northwind"
CONTAINER = "northwind-mattermost-1"

DEPT_CHANNELS = {"SALES": "sales", "CUSTOMER_SUCCESS": "customer-success", "MARKETING": "marketing", "ENGINEERING": "engineering",
                 "PRODUCT": "product", "SUPPORT": "support", "FINANCE": "finance", "LEGAL": "legal", "PEOPLE": "people-team",
                 "IT_SECURITY": "it-security", "OPERATIONS": "bizops", "EXECUTIVE": "exec-office"}
SHARED = {"announcements": ("O", "Company announcements"), "random": ("O", "Anything goes"), "it-help": ("O", "Ask IT for help"),
          "deal-desk": ("O", "Pricing, discounts and non-standard terms"), "revops": ("O", "CRM, territories, forecasting"),
          "finance-approvals": ("O", "Spend and contract approvals"), "security-alerts": ("O", "Automated security notices"),
          "exec-staff": ("P", "Executive staff"), "board-prep": ("P", "Board meeting preparation"),
          "comp-and-commissions": ("P", "Sales compensation and commission disputes"), "security-incidents": ("P", "Incident response")}


def username(e, used):
    base = e["email"].split("@")[0].replace("..", ".")[:22].strip(".")
    if not base[0].isalpha():
        base = "u" + base[:21]
    u, n = base, 1
    while u in used:
        n += 1
        u = f"{base[:20]}{n}"
    used.add(u)
    return u


def ms(dt):
    return int(dt.timestamp() * 1000)


def build(w, seed=11, n_posts=20000):
    rng = random.Random(seed)
    emps = w["employees"]
    used = set()
    users = {e["key"]: username(e, used) for e in emps}
    by_key = {e["key"]: e for e in emps}
    comp = {c["key"]: c for c in w["companies"]}
    opps = w["opportunities"]
    people = {p["key"]: p for p in w["people"]}

    channels = {DEPT_CHANNELS[d]: ("P" if d == "EXECUTIVE" else "O", f"{d.replace('_', ' ').title()} team") for d in DEPT_CHANNELS}
    for r in ("NA_EAST", "NA_WEST", "EMEA", "APAC", "LATAM"):
        channels[f"sales-{r.lower().replace('_', '-')}"] = ("O", f"Sales, {r.replace('_', ' ')}")
    channels.update(SHARED)

    members = {k: {"town-square", "off-topic", "announcements", "random", "it-help", "security-alerts"} for k in users}
    for e in emps:
        m = members[e["key"]]
        m.add(DEPT_CHANNELS[e["department"]])
        if e["department"] == "SALES":
            m.update({f"sales-{e['region'].lower().replace('_', '-')}", "deal-desk", "revops"})
        if e["department"] in ("FINANCE", "EXECUTIVE") or e["role"] in ("CRO", "RVP"):
            m.add("finance-approvals")
        if e["department"] == "EXECUTIVE" and e["title"].startswith(("Chief", "VP", "General")) or e["role"] == "CRO":
            m.update({"exec-staff", "board-prep"})
        if e["role"] in ("CRO", "RVP", "SALES_OPS") or e["title"] in ("Revenue Accountant", "Controller"):
            m.add("comp-and-commissions")
        if e["department"] == "IT_SECURITY" or e["title"] == "Chief Information Security Officer":
            m.add("security-incidents")

    start = datetime.combine(TODAY, datetime.min.time(), timezone.utc) - timedelta(days=90)
    t = lambda: start + timedelta(minutes=rng.randint(0, 90 * 24 * 60 - 1))
    name = lambda k: f"{by_key[k]['first']} {by_key[k]['last']}"
    money = lambda x: f"${x:,.0f}"
    sales = {r: [e["key"] for e in emps if e["department"] == "SALES" and e["region"] == r] for r in ("NA_EAST", "NA_WEST", "EMEA", "APAC", "LATAM")}
    dept = {}
    for e in emps:
        dept.setdefault(e["department"], []).append(e["key"])
    won = [o for o in opps if o["stage"] == "CLOSED_WON" and o["close"] >= (TODAY - timedelta(days=90)).isoformat()]
    open_o = [o for o in opps if not o["stage"].startswith("CLOSED")]

    posts = []

    def post(channel, author, text, when=None, replies=()):
        when = when or t()
        p = {"team": TEAM, "channel": channel, "user": users[author], "message": text, "create_at": ms(when)}
        if replies:
            p["replies"] = [{"user": users[a], "message": m, "create_at": ms(when + timedelta(minutes=5 * (i + 1)))} for i, (a, m) in enumerate(replies)]
        posts.append(p)

    gens = []

    def g_won():
        o = rng.choice(won)
        c = comp[o["company"]]
        ch = f"sales-{c['region'].lower().replace('_', '-')}"
        post(ch, o["rep"], f"Closed won: {c['name']}, {money(o['amount'])} ({o['type'].replace('_', ' ').lower()}). Thanks everyone who helped!",
             replies=[(rng.choice(sales[c["region"]]), rng.choice(["Huge, congrats!", "Nice one :tada:", "Great work", "Let's go!"]))])
    gens.append((g_won, 6))

    def g_deal_desk():
        o = rng.choice(open_o)
        c = comp[o["company"]]
        pct = rng.choice([10, 15, 20, 25, 30])
        mgr = by_key[o["rep"]]["manager"] or o["rep"]
        post("deal-desk", o["rep"], f"Asking for {pct}% off on {c['name']} ({money(o['amount'])}, {o['stage'].replace('_', ' ').lower()}). "
             f"They're comparing us with a cheaper tool. Close date {o['close']}.",
             replies=[(mgr, rng.choice(["Approved up to 15% if they sign this quarter.", "What's the multi-year story? Not above 20% without it.",
                                        "Let's talk before you send anything.", "OK with this, loop in legal for the order form."]))])
    gens.append((g_deal_desk, 8))

    def g_revops():
        a = rng.choice(sales[rng.choice(list(sales))])
        c = comp[rng.choice(list(comp))]
        post("revops", a, rng.choice([f"Can someone reassign {c['name']} to me? The previous owner left.",
                                      f"Forecast call moved to Thursday this week.",
                                      f"Reminder: update next steps and close dates on everything in Commit before Friday.",
                                      f"Is {c['name']} a duplicate of another account? I see two similar names."]),
             replies=[(rng.choice([k for k in sales["NA_EAST"] if by_key[k]["role"] == "SALES_OPS"] or sales["NA_EAST"]),
                       rng.choice(["On it.", "Done.", "Checking, give me a few minutes.", "Please open a ticket in #revops with the account id."]))])
    gens.append((g_revops, 6))

    def g_it():
        a = rng.choice(list(users))
        it = rng.choice(dept["IT_SECURITY"])
        post("it-help", a, rng.choice(["My laptop won't connect to the VPN since this morning.", "Can I get access to the analytics workspace?",
                                       "Is the CRM slow for anyone else?", "How do I reset my SSO password?", "Need a second monitor for the Dublin office.",
                                       "Getting a certificate warning on the wiki."]),
             replies=[(it, rng.choice(["Can you try restarting the client? If it persists, DM me.", "Please raise a ticket so we can track it.",
                                       "Approved, you should see it within the hour.", "Known issue, we're on it."]))])
    gens.append((g_it, 6))

    def g_finance():
        a = rng.choice(dept["FINANCE"])
        i = rng.choice(w["invoices"])
        c = comp[i["company"]]
        post("finance", a, rng.choice([f"{i['number']} for {c['name']} ({money(i['amount'])}) is {i['status'].lower()}.",
                                       "Month-end close starts Monday. Please get expense reports in.",
                                       f"Does anyone have the remittance advice for {c['name']}? Bank shows a wire but no reference.",
                                       "Reminder: no invoice is marked paid without a matching payment record."]))
    gens.append((g_finance, 5))

    def g_dept():
        d = rng.choice(list(dept))
        a = rng.choice(dept[d])
        post(DEPT_CHANNELS[d], a, rng.choice(["Team sync notes are in the drive.", "Who's covering on-call this weekend?",
                                              "Welcome to the new folks starting this week!", "Quarterly planning doc is ready for comments.",
                                              "Lunch and learn on Thursday, details in the calendar invite.", "Reminder to finish compliance training by Friday."]),
             replies=[(rng.choice(dept[d]), rng.choice(["Thanks!", "I can take Saturday.", "Will review today.", "+1"]))])
    gens.append((g_dept, 10))

    def g_random():
        post("random", rng.choice(list(users)), rng.choice(["Coffee machine on 3 is fixed :coffee:", "Anyone up for the 5k on Sunday?",
                                                            "Photos from the offsite are up!", "Who left the umbrella in room Juniper?",
                                                            "Recommend a good podcast?"]))
    gens.append((g_random, 3))

    def g_cs():
        a = rng.choice(dept["CUSTOMER_SUCCESS"])
        c = comp[rng.choice([k for k, v in comp.items() if v["lifecycle"] == "CUSTOMER"])]
        post("customer-success", a, rng.choice([f"{c['name']} renewal is on {c['renewal']}. Health is green.",
                                                f"{c['name']} raised an escalation about report totals. Looping in support.",
                                                f"QBR with {c['name']} went well; they want to expand to another region."]))
    gens.append((g_cs, 5))

    fns, weights = zip(*gens)
    while len(posts) < n_posts:
        rng.choices(fns, weights=weights)[0]()

    # direct messages between managers and their reports
    directs, dposts = [], []
    for e in rng.sample([e for e in emps if e["manager"]], 400):
        pair = sorted([users[e["key"]], users[e["manager"]]])
        directs.append({"members": pair})
        for _ in range(rng.randint(1, 4)):
            a, b = (e["key"], e["manager"]) if rng.random() < 0.5 else (e["manager"], e["key"])
            dposts.append({"channel_members": pair, "user": users[a], "create_at": ms(t()),
                           "message": rng.choice(["Got a minute later today?", "Thanks for covering yesterday.", "Can we move our 1:1 to Thursday?",
                                                  "Sent you the draft, let me know what you think.", "Running 5 minutes late."])})

    lines = [{"type": "version", "version": 1},
             {"type": "team", "team": {"name": TEAM, "display_name": "Northwind", "type": "I", "allow_open_invite": False}}]
    for ch, (typ, purpose) in channels.items():
        if ch in ("town-square", "off-topic"):
            continue
        lines.append({"type": "channel", "channel": {"team": TEAM, "name": ch, "display_name": ch.replace("-", " ").title(), "type": typ, "purpose": purpose}})
    for e in emps:
        lines.append({"type": "user", "user": {
            "username": users[e["key"]], "email": e["email"], "first_name": e["first"], "last_name": e["last"], "position": e["title"],
            "roles": "system_user", "password": f"Nw!{rng.getrandbits(64):x}",
            "teams": [{"name": TEAM, "roles": "team_user", "channels": [{"name": c, "roles": "channel_user"} for c in sorted(members[e["key"]])]}]}})
    posts.sort(key=lambda p: p["create_at"])
    lines += [{"type": "post", "post": p} for p in posts]
    lines += [{"type": "direct_channel", "direct_channel": d} for d in {tuple(x["members"]): x for x in directs}.values()]
    lines += [{"type": "direct_post", "direct_post": p} for p in sorted(dposts, key=lambda p: p["create_at"])]
    return lines, users


SECRETS = ROOT / "envs/northwind/secrets"
API = "http://localhost:18065/api/v4"
HARNESS_USER = "nw-harness"  # system admin for the harness only (cache resets, reading audit); agents never get it


def harness_user():
    import secrets
    return {"type": "user", "user": {"username": HARNESS_USER, "email": "harness@northwind.example", "first_name": "Northwind",
                                     "last_name": "Harness", "roles": "system_admin system_user", "password": "Nw!" + secrets.token_hex(16)}}


def ensure_harness_token():
    f = SECRETS / "mattermost-harness-token.txt"
    if f.exists():
        return f.read_text().strip()
    if mm("user", "search", HARNESS_USER).returncode:
        # Team Edition refuses to create accounts past its user limit once 1,000 are imported, so the
        # harness account goes in through the bulk importer too
        j = load([{"type": "version", "version": 1}, harness_user()])
        if j["status"] != "success":
            raise RuntimeError(f"harness user import: {j}")
    r = mm("token", "generate", HARNESS_USER, "northwind harness")
    if r.returncode:
        raise RuntimeError(r.stderr or r.stdout)
    tok = json.loads(r.stdout)
    tok = (tok[0] if isinstance(tok, list) else tok)["token"]
    SECRETS.mkdir(exist_ok=True)
    f.write_text(tok)
    f.chmod(0o600)
    return tok


def api(method, path, body=None, token=None):
    import urllib.request
    req = urllib.request.Request(API + path, json.dumps(body).encode() if body is not None else None,
                                 {"Content-Type": "application/json", "Authorization": f"Bearer {token or ensure_harness_token()}"},
                                 method=method)
    with urllib.request.urlopen(req, timeout=30) as r:
        data = r.read()
    return json.loads(data) if data else None


def invalidate_caches():
    """After the database is reset under it, Mattermost must drop its in-memory caches."""
    api("POST", "/caches/invalidate")


def mm(*args):
    return subprocess.run(["podman", "exec", CONTAINER, "mmctl", "--local", *args, "--json"], text=True, capture_output=True)


def load(lines):
    with tempfile.TemporaryDirectory() as d:
        z = Path(d) / "northwind-import.zip"
        with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as f:
            f.writestr("import.jsonl", "\n".join(json.dumps(x) for x in lines) + "\n")
        subprocess.run(["podman", "cp", str(z), f"{CONTAINER}:/tmp/northwind-import.zip"], check=True)
    for old in json.loads(mm("import", "list", "available").stdout or "[]"):  # so the one left is this upload
        if old.endswith("_northwind-import.zip"):
            mm("import", "delete", old)
    r = mm("import", "upload", "/tmp/northwind-import.zip")
    if r.returncode:
        raise RuntimeError(r.stderr or r.stdout)
    avail = json.loads(mm("import", "list", "available").stdout or "[]")
    name = [x for x in avail if x.endswith("_northwind-import.zip")][-1]  # stored as <upload id>_<file name>
    r = mm("import", "process", name)
    if r.returncode:
        raise RuntimeError(r.stderr or r.stdout)
    job = json.loads(r.stdout)
    job = job[0] if isinstance(job, list) else job
    while True:
        time.sleep(5)
        j = json.loads(mm("import", "job", "show", job["id"]).stdout)
        j = j[0] if isinstance(j, list) else j
        if j["status"] in ("success", "error", "canceled"):
            return j
        print("  import", j["status"], j.get("progress"), flush=True)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("world", nargs="?", default="work/northwind/world.json.gz")
    ap.add_argument("--posts", type=int, default=20000)
    a = ap.parse_args(argv)
    w = json.load(gzip.open(ROOT / a.world, "rt"))
    lines, users = build(w, n_posts=a.posts)
    (ROOT / "work/northwind/mm-usernames.json").write_text(json.dumps(users))
    print("import lines:", {k: sum(1 for x in lines if x["type"] == k) for k in ("channel", "user", "post", "direct_channel", "direct_post")})
    j = load(lines)
    print("import job:", j["status"], (j.get("data") or {}).get("error", ""))
    if j["status"] != "success":
        raise SystemExit(1)
    ensure_harness_token()
    from . import snapshot
    snapshot.save_golden("chat")
    print("golden snapshot saved")


if __name__ == "__main__":
    main()
