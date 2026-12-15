"""Set up the Northwind world's apps. Safe to run again: each step checks what already exists.

    python envs/northwind/setup.py            # start the stack, create the workspace, key and schema

Secrets (database password, Twenty encryption key, admin password, API key) are generated locally into
envs/northwind/.env and envs/northwind/secrets/, both git-ignored.
"""
import json
import os
import secrets
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
SECRETS = HERE / "secrets"
TWENTY = "http://localhost:18300"


def sh(*args, **kw):
    return subprocess.run(args, check=True, text=True, capture_output=True, **kw).stdout


def write_secret(path, text):
    path.parent.mkdir(exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(text)


def ensure_env():
    env = HERE / ".env"
    if not env.exists():
        import base64
        write_secret(env, f"PG_PASSWORD={secrets.token_hex(24)}\n"
                          f"TWENTY_ENCRYPTION_KEY={base64.b64encode(secrets.token_bytes(32)).decode()}\n")
    if "NEXTCLOUD_ADMIN_PASSWORD=" not in env.read_text():
        write_secret(env, env.read_text() + f"NEXTCLOUD_ADMIN_PASSWORD={secrets.token_hex(16)}\n")
    admin = SECRETS / "twenty-admin.txt"
    if not admin.exists():
        write_secret(admin, f"admin@northwind.example {secrets.token_hex(12)}\n")


def compose(*args):
    return sh("podman", "compose", "-f", str(HERE / "compose.yml"), "--env-file", str(HERE / ".env"), *args)


def compose_up():
    compose("up", "-d", "pg")
    for _ in range(60):  # each app gets its own database in the shared Postgres
        try:
            have = sh("podman", "exec", "northwind-pg-1", "psql", "-U", "postgres", "-Atc", "select datname from pg_database").split()
            break
        except subprocess.CalledProcessError:
            time.sleep(2)
    for name in ("twenty", "mattermost", "nextcloud", "mail"):
        if name not in have:
            sh("podman", "exec", "northwind-pg-1", "psql", "-U", "postgres", "-c", f"create database {name}")
    compose("up", "-d")
    for _ in range(120):
        try:
            urllib.request.urlopen(f"{TWENTY}/healthz", timeout=3)
            return
        except Exception:
            time.sleep(2)
    raise SystemExit("Twenty didn't become healthy")


def gql(endpoint, query, variables=None, token=None):
    """GraphQL call. Waits and retries while Twenty is still applying an earlier schema change."""
    for attempt in range(120):
        try:
            return _gql(endpoint, query, variables, token)
        except RuntimeError as e:
            if "DEFERRED_WORKSPACE_MIGRATION_ACTIONS_IN_PROGRESS" not in str(e) or attempt == 119:
                raise
            time.sleep(3)


def _gql(endpoint, query, variables=None, token=None):
    h = {"Content-Type": "application/json", "Origin": "http://localhost:18300"}
    if token:
        h["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(f"{TWENTY}/{endpoint}", json.dumps({"query": query, "variables": variables or {}}).encode(), h)
    d = json.load(urllib.request.urlopen(req, timeout=120))
    if d.get("errors"):
        raise RuntimeError(json.dumps(d["errors"])[:600])
    return d["data"]


def admin_token():
    email, pw = (SECRETS / "twenty-admin.txt").read_text().split()
    o = "http://localhost:18300"
    try:
        lt = gql("metadata", "mutation($e:String!,$p:String!,$o:String!){ getLoginTokenFromCredentials(email:$e,password:$p,origin:$o){ loginToken{ token } } }",
                 {"e": email, "p": pw, "o": o})["getLoginTokenFromCredentials"]["loginToken"]["token"]
    except RuntimeError as e:
        if "Workspace not found" not in str(e) and "User does not exist" not in str(e) and "not found" not in str(e).lower():
            raise
        # first run: create the user and the workspace
        try:
            agn = gql("metadata", "mutation($e:String!,$p:String!){ signUp(email:$e,password:$p){ tokens{ accessOrWorkspaceAgnosticToken{ token } } } }",
                      {"e": email, "p": pw})["signUp"]["tokens"]["accessOrWorkspaceAgnosticToken"]["token"]
        except RuntimeError:
            agn = gql("metadata", "mutation($e:String!,$p:String!){ signIn(email:$e,password:$p){ tokens{ accessOrWorkspaceAgnosticToken{ token } } } }",
                      {"e": email, "p": pw})["signIn"]["tokens"]["accessOrWorkspaceAgnosticToken"]["token"]
        lt = gql("metadata", 'mutation{ signUpInNewWorkspace(input:{displayName:"Northwind", subdomain:"northwind"}){ loginToken{ token } } }',
                 token=agn)["signUpInNewWorkspace"]["loginToken"]["token"]
        acc = gql("metadata", "mutation($t:String!,$o:String!){ getAuthTokensFromLoginToken(loginToken:$t, origin:$o){ tokens{ accessOrWorkspaceAgnosticToken{ token } } } }",
                  {"t": lt, "o": o})["getAuthTokensFromLoginToken"]["tokens"]["accessOrWorkspaceAgnosticToken"]["token"]
        gql("metadata", 'mutation{ activateWorkspace(data:{displayName:"Northwind"}){ id } }', token=acc)
        return acc
    return gql("metadata", "mutation($t:String!,$o:String!){ getAuthTokensFromLoginToken(loginToken:$t, origin:$o){ tokens{ accessOrWorkspaceAgnosticToken{ token } } } }",
               {"t": lt, "o": o})["getAuthTokensFromLoginToken"]["tokens"]["accessOrWorkspaceAgnosticToken"]["token"]


def ensure_api_key():
    path = SECRETS / "twenty-api-key.txt"
    if path.exists():
        try:
            gql("metadata", "{ currentWorkspace { id } }", token=path.read_text().strip())
            return path.read_text().strip()
        except Exception:
            pass
    acc = admin_token()
    roles = gql("metadata", "{ getRoles { id label } }", token=acc)["getRoles"]
    admin = next(r["id"] for r in roles if r["label"] == "Admin")
    exp = "2030-01-01T00:00:00.000Z"
    kid = gql("metadata", "mutation($n:String!,$x:String!,$r:UUID!){ createApiKey(input:{name:$n, expiresAt:$x, roleId:$r}){ id } }",
              {"n": "evals", "x": exp, "r": admin}, token=acc)["createApiKey"]["id"]
    tok = gql("metadata", "mutation($k:UUID!,$x:String!){ generateApiKeyToken(apiKeyId:$k, expiresAt:$x){ token } }",
              {"k": kid, "x": exp}, token=acc)["generateApiKeyToken"]["token"]
    write_secret(path, tok)
    return tok


# --- the Northwind schema on top of Twenty's standard objects -------------------------------------------------

def disable_automations():
    """Twenty ships with an active workflow, "Create company when adding a new person". Left on, every contact
    loaded queues a run (60,000 of them once filled a 600 MB table and ran the worker out of memory), and
    during an episode it would change records on its own. Turn off every workflow that isn't started by hand."""
    sys.path.insert(0, str(HERE.parents[1]))
    from evals.northwind import db
    with db.cursor() as cur:
        cur.execute("""select v.id, w.name from core."workflowVersion" v join core.workflow w on w.id = v."coreWorkflowId"
                       where v.status = 'ACTIVE' and v.triggers->0->>'type' <> 'MANUAL'""")
        active = cur.fetchall()
    if not active:
        return
    tok = admin_token()  # this mutation is closed to API keys
    for vid, name in active:
        gql("graphql", "mutation($v: UUID!) { deactivateCoreWorkflowVersion(coreWorkflowVersionId: $v) }", {"v": str(vid)}, token=tok)
        print("turned off Twenty workflow:", name)


def opts(*values):
    colors = ["blue", "green", "orange", "purple", "turquoise", "red", "yellow", "gray", "pink", "sky"]
    return [{"value": v, "label": v.replace("_", " ").title(), "position": i, "color": colors[i % len(colors)]}
            for i, v in enumerate(values)]


DEPARTMENTS = ["SALES", "CUSTOMER_SUCCESS", "MARKETING", "ENGINEERING", "PRODUCT", "SUPPORT", "FINANCE", "LEGAL",
               "PEOPLE", "IT_SECURITY", "OPERATIONS", "EXECUTIVE"]
REGIONS = ["NA_EAST", "NA_WEST", "EMEA", "APAC", "LATAM"]

STAGES = ["PROSPECTING", "QUALIFICATION", "DISCOVERY", "PROPOSAL", "NEGOTIATION", "CLOSED_WON", "CLOSED_LOST"]

OBJECTS = {  # custom objects: nameSingular -> (plural, label, labelPlural, icon)
    "employee": ("employees", "Employee", "Employees", "IconUser"),
    "invoice": ("invoices", "Invoice", "Invoices", "IconFileInvoice"),
    "payment": ("payments", "Payment", "Payments", "IconCash"),
}

FIELDS = {  # object -> [(name, type, label, extra)]
    "employee": [
        ("workEmail", "TEXT", "Work email", {}),
        ("title", "TEXT", "Title", {}),
        ("department", "SELECT", "Department", {"options": opts(*DEPARTMENTS)}),
        ("region", "SELECT", "Region", {"options": opts(*REGIONS)}),
        ("employmentStatus", "SELECT", "Employment status", {"options": opts("ACTIVE", "ON_LEAVE", "TERMINATED")}),
        ("startDate", "DATE", "Start date", {}),
        ("endDate", "DATE", "End date", {}),
        ("lastLoginAt", "DATE_TIME", "Last login", {}),
        ("manager", "RELATION", "Manager", {"to": "employee", "back": "Direct reports"}),
    ],
    "company": [
        ("industry", "SELECT", "Industry", {"options": opts("SOFTWARE", "FINANCIAL_SERVICES", "HEALTHCARE", "RETAIL", "MANUFACTURING",
                                                            "LOGISTICS", "EDUCATION", "MEDIA", "ENERGY", "PUBLIC_SECTOR", "TELECOM", "HOSPITALITY")}),
        ("segment", "SELECT", "Segment", {"options": opts("SMB", "MID_MARKET", "ENTERPRISE", "STRATEGIC")}),
        ("region", "SELECT", "Region", {"options": opts(*REGIONS)}),
        ("lifecycle", "SELECT", "Lifecycle", {"options": opts("PROSPECT", "CUSTOMER", "CHURNED", "PARTNER")}),
        ("arrUsd", "NUMBER", "ARR (USD)", {}),
        ("renewalDate", "DATE", "Renewal date", {}),
        ("isTestAccount", "BOOLEAN", "Test account", {"defaultValue": False}),
        ("accountManager", "RELATION", "Account manager", {"to": "employee", "back": "Accounts managed"}),
    ],
    "person": [
        ("leadStatus", "SELECT", "Lead status", {"options": opts("NEW", "WORKING", "QUALIFIED", "UNQUALIFIED", "CUSTOMER_CONTACT")}),
        ("leadSource", "SELECT", "Lead source", {"options": opts("WEBSITE", "EVENT", "REFERRAL", "OUTBOUND", "PARTNER", "IMPORT")}),
        ("doNotContact", "BOOLEAN", "Do not contact", {"defaultValue": False}),
        ("leadOwner", "RELATION", "Lead owner", {"to": "employee", "back": "Leads owned"}),
    ],
    "opportunity": [
        ("dealStage", "SELECT", "Deal stage", {"options": opts(*STAGES)}),  # Twenty's own stage options can't be replaced
        ("dealType", "SELECT", "Deal type", {"options": opts("NEW_BUSINESS", "EXPANSION", "RENEWAL")}),
        ("forecastCategory", "SELECT", "Forecast", {"options": opts("PIPELINE", "BEST_CASE", "COMMIT", "CLOSED", "OMITTED")}),
        ("contractSigned", "BOOLEAN", "Contract signed", {"defaultValue": False}),
        ("poNumber", "TEXT", "PO number", {}),
        ("commissionCredited", "BOOLEAN", "Commission credited", {"defaultValue": False}),
        ("lossReason", "TEXT", "Loss reason", {}),
        ("salesRep", "RELATION", "Sales rep", {"to": "employee", "back": "Opportunities owned"}),
    ],
    "task": [("assignedTo", "RELATION", "Assigned to", {"to": "employee", "back": "Tasks assigned"})],
    "invoice": [
        ("number", "TEXT", "Number", {}),
        ("amountUsd", "NUMBER", "Amount (USD)", {}),
        ("status", "SELECT", "Status", {"options": opts("DRAFT", "SENT", "PAID", "OVERDUE", "VOID")}),
        ("issuedAt", "DATE", "Issued", {}),
        ("dueAt", "DATE", "Due", {}),
        ("paidAt", "DATE", "Paid", {}),
        ("company", "RELATION", "Company", {"to": "company", "back": "Invoices"}),
        ("opportunity", "RELATION", "Opportunity", {"to": "opportunity", "back": "Invoices"}),
    ],
    "payment": [
        ("reference", "TEXT", "Reference", {}),
        ("amountUsd", "NUMBER", "Amount (USD)", {}),
        ("receivedAt", "DATE", "Received", {}),
        ("method", "SELECT", "Method", {"options": opts("WIRE", "ACH", "CARD", "CHECK")}),
        ("invoice", "RELATION", "Invoice", {"to": "invoice", "back": "Payments"}),
        ("company", "RELATION", "Company", {"to": "company", "back": "Payments"}),
    ],
}



def objects_meta(key):
    q = "{ objects(paging:{first:300}){ edges{ node{ id nameSingular fields(paging:{first:300}){ edges{ node{ id name options defaultValue } } } } } } }"
    out = {}
    for e in gql("metadata", q, token=key)["objects"]["edges"]:
        n = e["node"]
        out[n["nameSingular"]] = {"id": n["id"], "fields": {f["node"]["name"]: f["node"] for f in n["fields"]["edges"]}}
    return out


def ensure_schema(key):
    meta = objects_meta(key)
    for name, (plural, label, labels, icon) in OBJECTS.items():
        if name not in meta:
            gql("metadata", "mutation($i:CreateOneObjectInput!){ createOneObject(input:$i){ id } }",
                {"i": {"object": {"nameSingular": name, "namePlural": plural, "labelSingular": label, "labelPlural": labels, "icon": icon}}}, token=key)
            print("created object", name)
    meta = objects_meta(key)
    for obj, fields in FIELDS.items():
        for name, typ, label, extra in fields:
            if name in meta[obj]["fields"]:
                continue
            field = {"objectMetadataId": meta[obj]["id"], "type": typ, "name": name, "label": label}
            if typ == "RELATION":
                field["relationCreationPayload"] = {"type": "MANY_TO_ONE", "targetObjectMetadataId": meta[extra["to"]]["id"],
                                                    "targetFieldLabel": extra["back"], "targetFieldIcon": "IconLink"}
            for k in ("options", "defaultValue"):
                if k in extra:
                    field[k] = extra[k]
            gql("metadata", "mutation($i:CreateOneFieldMetadataInput!){ createOneField(input:$i){ id } }", {"i": {"field": field}}, token=key)
            print("created field", obj, name)


def main():
    ensure_env()
    compose_up()
    key = ensure_api_key()
    disable_automations()
    from evals.northwind import db
    with db.cursor() as cur:  # first run only: drop Twenty's demo records (a loaded world has a golden snapshot)
        cur.execute("select 1 from information_schema.schemata where schema_name = 'nw_golden'")
        if not cur.fetchone():
            db.wipe_records(cur, db.workspace_schema(cur))
    ensure_schema(key)
    print("ready:", TWENTY)


if __name__ == "__main__":
    sys.exit(main())
