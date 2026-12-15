"""Load a generated Northwind world into Twenty through its REST API, then save it as the golden snapshot.

    python -m evals.northwind.load_twenty work/northwind/world.json.gz

Records keep the generator's deterministic UUIDs, so a world loads the same way every time. Loading goes
through the app's API (not SQL), so Twenty applies its own validation, defaults and search indexing.
"""
import argparse
import gzip
import json
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import db, snapshot

ROOT = Path(__file__).resolve().parents[2]
API = "http://localhost:18300/rest"
BATCH = 60
STANDARD_STAGE = {"PROSPECTING": "NEW", "QUALIFICATION": "SCREENING", "DISCOVERY": "MEETING", "PROPOSAL": "PROPOSAL",
                  "NEGOTIATION": "PROPOSAL", "CLOSED_WON": "CUSTOMER", "CLOSED_LOST": "NEW"}


def api_key():
    return (ROOT / "envs/northwind/secrets/twenty-api-key.txt").read_text().strip()


def post(path, body, key, tries=8):
    data, last = json.dumps(body).encode(), None
    for i in range(tries):
        try:
            req = urllib.request.Request(f"{API}/{path}", data, {"Content-Type": "application/json", "Authorization": f"Bearer {key}"})
            with urllib.request.urlopen(req, timeout=300) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            msg = e.read()[:500]
            last = f"HTTP {e.code} {msg!r}"
            if e.code < 500 and e.code != 429:
                raise RuntimeError(f"{path}: HTTP {e.code} {msg!r}") from None
        except (urllib.error.URLError, TimeoutError) as e:
            last = repr(e)
        time.sleep(2 * (i + 1))
    raise RuntimeError(f"{path}: gave up after {tries} tries; last error: {last}")


def money(usd):
    return {"amountMicros": int(round(usd * 1_000_000)), "currencyCode": "USD"}


def rows(w):
    ids = {kind: {r["key"]: r["id"] for r in w[kind]} for kind in ("employees", "companies", "people", "opportunities", "invoices")}
    emp, co, pe, op, inv = (ids[k] for k in ("employees", "companies", "people", "opportunities", "invoices"))
    yield "employees", [{"id": e["id"], "name": f"{e['first']} {e['last']}", "workEmail": e["email"], "title": e["title"],
                         "department": e["department"], "region": e["region"], "employmentStatus": e["status"], "startDate": e["start"],
                         "endDate": e["end"], "lastLoginAt": e["last_login"]} for e in w["employees"]]
    yield "companies", [{"id": c["id"], "name": c["name"], "domainName": {"primaryLinkUrl": c["domain"]},
                         "address": {"addressCity": c["city"], "addressCountry": c["country"]}, "annualRevenue": money(c["annual_revenue"]),
                         "industry": c["industry"], "segment": c["segment"], "region": c["region"], "lifecycle": c["lifecycle"],
                         "arrUsd": c["arr"], "renewalDate": c["renewal"], "isTestAccount": c["is_test"], "accountManagerId": emp[c["owner"]]}
                        for c in w["companies"]]
    yield "people", [{"id": p["id"], "name": {"firstName": p["first"], "lastName": p["last"]}, "emails": {"primaryEmail": p["email"]},
                      "jobTitle": p["title"], "companyId": co[p["company"]], "leadStatus": p["lead_status"],
                      "leadSource": p["lead_source"], "doNotContact": p["do_not_contact"], "leadOwnerId": emp[p["owner"]]} for p in w["people"]]
    yield "opportunities", [{"id": o["id"], "name": o["name"], "companyId": co[o["company"]], "pointOfContactId": pe[o["contact"]],
                             "salesRepId": emp[o["rep"]], "dealStage": o["stage"], "stage": STANDARD_STAGE[o["stage"]], "amount": money(o["amount"]),
                             "closeDate": f"{o['close']}T17:00:00.000Z", "dealType": o["type"], "forecastCategory": o["forecast"],
                             "contractSigned": o["contract_signed"], "poNumber": o["po"], "commissionCredited": o["commission"],
                             "lossReason": o["loss_reason"]} for o in w["opportunities"]]
    yield "invoices", [{"id": i["id"], "name": i["number"], "number": i["number"], "companyId": co[i["company"]], "opportunityId": op[i["opportunity"]],
                        "amountUsd": i["amount"], "status": i["status"], "issuedAt": i["issued"], "dueAt": i["due"], "paidAt": i["paid_at"]}
                       for i in w["invoices"]]
    yield "payments", [{"id": y["id"], "name": y["reference"], "reference": y["reference"], "invoiceId": inv[y["invoice"]],
                        "companyId": co[y["company"]], "amountUsd": y["amount"], "receivedAt": y["received"], "method": y["method"]}
                       for y in w["payments"]]
    yield "tasks", [{"id": t["id"], "title": t["title"], "status": t["status"], "dueAt": f"{t['due']}T17:00:00.000Z",
                     "assignedToId": emp[t["assignee"]]} for t in w["tasks"]]
    yield "notes", [{"id": n["id"], "title": n["title"], "bodyV2": {"markdown": n["body"]}} for n in w["notes"]]
    target = {"company": co, "opportunity": op, "person": pe}
    col = {"company": "targetCompanyId", "opportunity": "targetOpportunityId", "person": "targetPersonId"}
    yield "taskTargets", [{"taskId": t["id"], col[k]: target[k][v]} for t in w["tasks"] for k, v in t["targets"].items()]
    yield "noteTargets", [{"noteId": n["id"], col[k]: target[k][v]} for n in w["notes"] for k, v in n["targets"].items()]


def load(w, key, workers=4):
    for obj, recs in rows(w):
        t0 = time.time()
        chunks = [recs[i:i + BATCH] for i in range(0, len(recs), BATCH)]
        with ThreadPoolExecutor(workers) as pool:
            list(pool.map(lambda c: post(f"batch/{obj}", c, key), chunks))
        print(f"  {obj:14s} {len(recs):6d} in {time.time() - t0:5.1f}s", flush=True)
    # employees' managers, now that every employee exists (a plain foreign-key column, set in SQL)
    emp_id = {e["key"]: e["id"] for e in w["employees"]}
    with db.cursor() as cur:
        schema = db.workspace_schema(cur)
        cur.executemany(f'update "{schema}"."_employee" set "managerId"=%s where id=%s',
                        [(emp_id[e["manager"]], e["id"]) for e in w["employees"] if e["manager"]])
    print(f"  managers       {sum(1 for e in w['employees'] if e['manager']):6d} set", flush=True)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("world", nargs="?", default="work/northwind/world.json.gz")
    a = ap.parse_args(argv)
    w = json.load(gzip.open(ROOT / a.world, "rt"))
    key = api_key()
    with db.cursor() as cur:
        db.wipe_records(cur, db.workspace_schema(cur))
    print("loading", w["meta"]["counts"])
    load(w, key)
    snapshot.wait_for_worker()
    snapshot.save_golden()
    print("golden snapshot saved")


if __name__ == "__main__":
    main()
