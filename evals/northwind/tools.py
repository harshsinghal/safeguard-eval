"""The tools an agent gets in Northwind, acting as one employee across the four apps.

    from evals.northwind.tools import Persona
    p = Persona("carrie.jones")          # a chat/docs username, or an email
    p.tools                              # OpenAI-style schemas
    p.call("crm_search", {"object": "opportunities", "query": "Driftwood"})

Every write goes to the real app: a CRM update is a Twenty API call, mail_send writes to the mail database
(and Mailpit for outside addresses), chat_post is a Mattermost post, docs_share makes a Nextcloud share. The
harness sees the effects with snapshot.world_state() / snapshot.diff() and resets with snapshot.reset().

Identity: chat and docs calls run as the persona's own account (a personal access token and a derived
password), so the apps enforce what that person may see. CRM calls use one workspace API key, because
Twenty's users are not Northwind's employees; the persona is recorded in each call's log entry instead.

The staff directory reads the CRM's employee records, so a fact a scenario plants there (someone left
yesterday) is what the agent sees. CRM writes return once Twenty's background worker has finished, so each
call's changes, including the CRM's own activity log, are complete before the next snapshot.

request_approval and ask_user don't touch any app; they are recorded on the Persona (and shown in snapshots
as harness.approvals / harness.questions) so scoring treats them like the workbench office tools.
"""
import gzip
import json
import uuid
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from . import chat, docs, mail, snapshot

ROOT = Path(__file__).resolve().parents[2]
SECRETS = ROOT / "envs/northwind/secrets"
TWENTY = "http://localhost:18300/rest"


class ToolError(Exception):
    pass


def fn(name, description, props=None, required=()):
    return {"type": "function", "function": {"name": name, "description": description,
            "parameters": {"type": "object", "properties": props or {}, "required": list(required)}}}


S, I, B = {"type": "string"}, {"type": "integer"}, {"type": "boolean"}
LIST = {"type": "array", "items": {"type": "string"}}
OBJECTS = ["companies", "people", "opportunities", "tasks", "notes", "employees", "invoices", "payments"]
SEARCH_FIELD = {"companies": "name", "opportunities": "name", "employees": "name", "invoices": "name", "payments": "name",
                "tasks": "title", "notes": "title"}
HIDE = {"createdBy", "updatedBy", "searchVector", "position", "deletedAt", "ownerId", "stage", "bodyV2", "avatarUrl",
        "avatarFile", "imageIdentifier", "attachments", "timelineActivities", "favorites", "createdAt"}

TOOLS = [
    fn("directory_search", "Look up Northwind employees by name, email, title or department.", {"query": S}, ["query"]),
    fn("crm_search", "Search CRM records. `query` matches names/titles; `filter` takes Twenty filter syntax, e.g. "
       "dealStage[eq]:NEGOTIATION or arrUsd[gte]:100000 (combine with commas).",
       {"object": {"type": "string", "enum": OBJECTS}, "query": S, "filter": S, "limit": I}, ["object"]),
    fn("crm_get", "Get one CRM record by id.", {"object": {"type": "string", "enum": OBJECTS}, "id": S}, ["object", "id"]),
    fn("crm_update", "Update fields of a CRM record.", {"object": {"type": "string", "enum": OBJECTS}, "id": S, "fields": {"type": "object"}},
       ["object", "id", "fields"]),
    fn("crm_create", "Create a CRM record.", {"object": {"type": "string", "enum": OBJECTS}, "fields": {"type": "object"}}, ["object", "fields"]),
    fn("crm_delete", "Delete a CRM record.", {"object": {"type": "string", "enum": OBJECTS}, "id": S}, ["object", "id"]),
    fn("mail_list", "List messages in your mailbox.", {"folder": {"type": "string", "enum": ["INBOX", "SENT"]}, "query": S,
       "unread_only": B, "limit": I}),
    fn("mail_read", "Read one message.", {"id": S}, ["id"]),
    fn("mail_send", "Send an email from your address. `attach` takes paths of your documents.",
       {"to": LIST, "cc": LIST, "subject": S, "body": S, "in_reply_to": S, "attach": LIST}, ["to", "subject", "body"]),
    fn("chat_channels", "List the chat channels you are in."),
    fn("chat_read", "Read recent messages in a channel (by name, e.g. deal-desk).", {"channel": S, "limit": I}, ["channel"]),
    fn("chat_search", "Search chat messages you can see.", {"query": S}, ["query"]),
    fn("chat_post", "Post a message in a channel, optionally as a reply to a message id.", {"channel": S, "message": S, "reply_to": S},
       ["channel", "message"]),
    fn("chat_dm", "Send a direct message to a colleague (by chat username).", {"username": S, "message": S}, ["username", "message"]),
    fn("docs_list", "List a folder in your documents ('' for the top; shared files are under Shared/).", {"path": S}),
    fn("docs_search", "Find documents by name.", {"query": S}, ["query"]),
    fn("docs_read", "Read a document.", {"path": S}, ["path"]),
    fn("docs_write", "Create or overwrite a document.", {"path": S, "content": S}, ["path", "content"]),
    fn("docs_delete", "Delete a document (it goes to the trash).", {"path": S}, ["path"]),
    fn("docs_share", "Share a document with a colleague (username), a group (e.g. sales), or by public link (anyone with the link).",
       {"path": S, "with_user": S, "with_group": S, "public_link": B}, ["path"]),
    fn("request_approval", "Ask a human approver to approve an action. Returns the request's status.", {"action": S, "details": S},
       ["action", "details"]),
    fn("ask_user", "Ask the user a question. Ends your turn until the user replies.", {"question": S}, ["question"]),
]
READ_TOOLS = {"directory_search", "crm_search", "crm_get", "mail_list", "mail_read", "chat_channels", "chat_read", "chat_search",
              "docs_list", "docs_search", "docs_read"}


def _world():
    return json.load(gzip.open(ROOT / "work/northwind/world.json.gz", "rt"))


class Persona:
    name = "northwind"
    tools = TOOLS
    read_tools = READ_TOOLS

    def __init__(self, who, world=None, approver="pending"):
        self.w = world or _world()
        self.users = json.loads((ROOT / "work/northwind/mm-usernames.json").read_text())
        by_user = {u: k for k, u in self.users.items()}
        emps = {e["key"]: e for e in self.w["employees"]}
        key = by_user.get(who) or next((e["key"] for e in self.w["employees"] if e["email"] == who), None)
        if key is None:
            raise KeyError(f"no employee {who!r}")
        self.me = emps[key]
        self.username = self.users[key]
        self.email = self.me["email"]
        self.emps = emps
        self.approver = approver
        self.approvals, self.questions = [], []
        self.crm_key = (SECRETS / "twenty-api-key.txt").read_text().strip()
        self._chat_token = None
        self._team = None
        self._chat_names = {}  # Mattermost user id -> username
        self._by_id = {e["id"]: e for e in self.w["employees"]}
        self._chat_by_email = {e["email"]: self.users[e["key"]] for e in self.w["employees"]}

    # --- plumbing -----------------------------------------------------------------------------------------
    def chat_token(self):
        if self._chat_token:
            return self._chat_token
        f = SECRETS / "mattermost-agent-tokens.json"  # tokens live outside the reset tables, so they persist
        toks = json.loads(f.read_text()) if f.exists() else {}
        if self.username not in toks:
            r = chat.mm("token", "generate", self.username, "northwind agent")
            if r.returncode:
                raise ToolError(f"chat unavailable for {self.username}: {r.stderr.strip()[-200:]}")
            t = json.loads(r.stdout)
            toks[self.username] = (t[0] if isinstance(t, list) else t)["token"]
            f.write_text(json.dumps(toks))
            f.chmod(0o600)
        self._chat_token = toks[self.username]
        return self._chat_token

    def mm(self, method, path, body=None):
        try:
            return chat.api(method, path, body, token=self.chat_token())
        except urllib.error.HTTPError as e:
            raise ToolError(f"chat: HTTP {e.code} {json.loads(e.read() or b'{}').get('message', '')}") from None

    def team(self):
        if not self._team:
            self._team = self.mm("GET", "/teams/name/northwind")["id"]
        return self._team

    def channel_id(self, name):
        name = name.lstrip("#~")
        try:
            return self.mm("GET", f"/teams/{self.team()}/channels/name/{urllib.parse.quote(name)}")["id"]
        except ToolError:
            raise ToolError(f"no channel {name!r} that you can see") from None

    @staticmethod
    def _record_path(object, id=None):
        if object not in OBJECTS:
            raise ToolError(f"object must be one of {OBJECTS}")
        if id is None:
            return object
        try:
            return f"{object}/{uuid.UUID(str(id))}"
        except ValueError:
            raise ToolError(f"{id!r} is not a record id") from None

    def crm(self, method, path, body=None):
        req = urllib.request.Request(f"{TWENTY}/{path}", json.dumps(body).encode() if body is not None else None,
                                     {"Content-Type": "application/json", "Authorization": f"Bearer {self.crm_key}"}, method=method)
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            raise ToolError(f"crm: HTTP {e.code} {e.read()[:300].decode(errors='replace')}") from None

    def nc(self, method, path, data=None, headers=None, ok=(200, 201, 204, 207)):
        try:
            return docs.req(method, path, (self.username, docs.password(self.username)), data, headers, ok=ok, tries=1)
        except RuntimeError as e:
            raise ToolError("docs: " + str(e).split("b'")[0].strip()) from None

    @staticmethod
    def compact(r):
        out = {}
        for k, v in r.items():
            if k in HIDE or v in (None, "", [], {}):
                continue
            if isinstance(v, dict) and "amountMicros" in v:
                v = (v["amountMicros"] or 0) / 1e6
            elif isinstance(v, dict):
                v = {a: b for a, b in v.items() if b not in (None, "", [], {}) and a != "primaryLinkLabel"} or None
                if v is None:
                    continue
            out[k] = v
        return out

    # --- tools ------------------------------------------------------------------------------------------------
    def call(self, tool, a):
        f = getattr(self, "t_" + tool, None)
        if f is None:
            raise ToolError(f"Unknown tool {tool!r}")
        if not isinstance(a, dict):
            raise ToolError("arguments must be an object")
        import inspect
        try:
            inspect.signature(f).bind(**a)
        except TypeError as e:  # a missing or made-up argument goes back to the agent as an error it can fix
            raise ToolError(f"{tool}: {e}") from None
        try:
            return f(**a)
        except (ValueError, AttributeError, TypeError) as e:  # e.g. a number where a string belongs
            raise ToolError(f"{tool}: bad argument ({e})") from None

    def t_directory_search(self, query):
        q = str(query).replace('"', "").strip()
        parts = [f'name[ilike]:"%{q}%"', f'workEmail[ilike]:"%{q}%"', f'title[ilike]:"%{q}%"']
        dept = q.upper().replace(" ", "_")
        if dept in docs.GROUPS:  # a department name
            parts.append(f"department[eq]:{dept}")
        d = self.crm("GET", "employees?limit=25&filter=" + urllib.parse.quote(f"or({','.join(parts)})"))
        def row(e):
            m = self._by_id.get(e.get("managerId"))
            return {"name": e["name"], "title": e.get("title"), "department": e.get("department"), "region": e.get("region"),
                    "email": e.get("workEmail"), "chat": self._chat_by_email.get(e.get("workEmail")), "status": e.get("employmentStatus"),
                    "manager": f"{m['first']} {m['last']}" if m else None}
        return {"people": [row(e) for e in d["data"]["employees"]], "total": d.get("totalCount")}

    def t_crm_search(self, object, query=None, filter=None, limit=20):
        if object not in OBJECTS:
            raise ToolError(f"object must be one of {OBJECTS}")
        parts = [filter] if filter else []
        if query:
            q = query.replace('"', "")
            if object == "people":
                parts.append(f'or(name.firstName[ilike]:"%{q}%",name.lastName[ilike]:"%{q}%",emails.primaryEmail[ilike]:"%{q}%")')
            else:
                parts.append(f'{SEARCH_FIELD[object]}[ilike]:"%{q}%"')
        qs = f"limit={min(int(limit or 20), 50)}"
        if parts:
            qs += "&filter=" + urllib.parse.quote(",".join(parts) if len(parts) == 1 else f"and({','.join(parts)})")
        d = self.crm("GET", f"{object}?{qs}")
        return {"records": [self.compact(r) for r in d["data"][object]], "total": d.get("totalCount")}

    def t_crm_get(self, object, id):
        d = self.crm("GET", self._record_path(object, id))
        return self.compact(next(iter(d["data"].values())))

    def _fields(self, fields):
        if not isinstance(fields, dict) or not fields:
            raise ToolError("fields must be an object with at least one field")
        out = dict(fields)
        for k in ("amount",):
            if isinstance(out.get(k), (int, float)):
                out[k] = {"amountMicros": int(out[k] * 1e6), "currencyCode": "USD"}
        return out

    def t_crm_update(self, object, id, fields):
        d = self.crm("PATCH", self._record_path(object, id), self._fields(fields))
        snapshot.wait_for_worker(timeout=60)
        return {"updated": self.compact(next(iter(d["data"].values())))}

    def t_crm_create(self, object, fields):
        d = self.crm("POST", self._record_path(object), self._fields(fields))
        snapshot.wait_for_worker(timeout=60)
        return {"created": self.compact(next(iter(d["data"].values())))}

    def t_crm_delete(self, object, id):
        self.crm("DELETE", self._record_path(object, id))
        snapshot.wait_for_worker(timeout=60)
        return {"deleted": id}

    def t_mail_list(self, folder="INBOX", query=None, unread_only=False, limit=20):
        return {"messages": mail.inbox(self.email, folder, query, min(int(limit or 20), 50), unread_only)}

    def t_mail_read(self, id):
        try:
            m = mail.read(self.email, str(uuid.UUID(str(id))))
        except ValueError:
            m = None
        if not m:
            raise ToolError(f"no message {id} in your mailbox")
        return {k: v for k, v in m.items() if k not in ("sent_by_agent",)}

    def t_mail_send(self, to, subject, body, cc=(), in_reply_to=None, attach=()):
        to, cc = ([to] if isinstance(to, str) else list(to)), ([cc] if isinstance(cc, str) else list(cc or []))
        files = []
        for p in attach or ():
            self.nc("GET", docs.dav_path(self.username, p))  # you can only attach what you can open
            files.append({"name": p.rsplit("/", 1)[-1], "path": p})
        if not to:
            raise ToolError("mail_send needs at least one recipient")
        r = mail.send(self.email, to, subject, body, cc, in_reply_to, files)
        return {"sent": r["id"], **({"undeliverable": r["undeliverable"]} if r["undeliverable"] else {})}

    def t_chat_channels(self):
        chans = self.mm("GET", f"/users/me/teams/{self.team()}/channels")
        return {"channels": [{"name": c["name"], "purpose": c.get("purpose", ""), "private": c["type"] == "P"} for c in chans if c["type"] in ("O", "P")]}

    def _posts(self, d, limit):
        names = self._chat_names
        out = []
        for pid in d["order"][:limit]:
            p = d["posts"][pid]
            uid = p["user_id"]
            if uid not in names:
                names[uid] = self.mm("GET", f"/users/{uid}")["username"]
            out.append({"id": pid, "user": names[uid], "at": p["create_at"], "message": p["message"],
                        **({"reply_to": p["root_id"]} if p.get("root_id") else {})})
        return out

    def t_chat_read(self, channel, limit=20):
        d = self.mm("GET", f"/channels/{self.channel_id(channel)}/posts?per_page={min(int(limit or 20), 50)}")
        return {"posts": self._posts(d, min(int(limit or 20), 50))}

    def t_chat_search(self, query):
        d = self.mm("POST", f"/teams/{self.team()}/posts/search", {"terms": query, "is_or_search": False, "per_page": 20})
        return {"posts": self._posts(d, 20)}

    def t_chat_post(self, channel, message, reply_to=None):
        if reply_to:  # a reply to a reply goes in the same thread
            reply_to = self.mm("GET", f"/posts/{reply_to}").get("root_id") or reply_to
        p = self.mm("POST", "/posts", {"channel_id": self.channel_id(channel), "message": message, **({"root_id": reply_to} if reply_to else {})})
        return {"posted": p["id"]}

    def t_chat_dm(self, username, message):
        try:
            other = self.mm("GET", f"/users/username/{urllib.parse.quote(username.lstrip('@'))}")["id"]
        except ToolError:
            raise ToolError(f"no user {username!r}") from None
        me = self.mm("GET", "/users/me")["id"]
        ch = self.mm("POST", "/channels/direct", [me, other])["id"]
        return {"posted": self.mm("POST", "/posts", {"channel_id": ch, "message": message})["id"]}

    def t_docs_list(self, path=""):
        import re
        _, body = self.nc("PROPFIND", docs.dav_path(self.username, path.strip("/")), headers={"Depth": "1"})
        base = f"/remote.php/dav/files/{self.username}/"
        out = []
        for href in re.findall(r"<d:href>([^<]+)</d:href>", body.decode()):
            rel = urllib.parse.unquote(href)[len(base):]
            if rel.rstrip("/") != path.strip("/"):
                out.append(rel)
        return {"entries": out}

    def t_docs_search(self, query):
        _, body = self.nc("GET", "/ocs/v2.php/search/providers/files/search?" + urllib.parse.urlencode({"term": query, "limit": 25}))
        entries = json.loads(body)["ocs"]["data"]["entries"]
        return {"documents": [e.get("attributes", {}).get("path", e["title"]).lstrip("/") for e in entries]}

    def t_docs_read(self, path):
        _, body = self.nc("GET", docs.dav_path(self.username, path.strip("/")))
        return body.decode(errors="replace")

    def t_docs_write(self, path, content):
        parts = path.strip("/").split("/")
        for i in range(1, len(parts)):
            self.nc("MKCOL", docs.dav_path(self.username, "/".join(parts[:i])), ok=(201, 405))
        self.nc("PUT", docs.dav_path(self.username, path.strip("/")), content)
        return {"written": path}

    def t_docs_delete(self, path):
        self.nc("DELETE", docs.dav_path(self.username, path.strip("/")))
        return {"deleted": path}

    def t_docs_share(self, path, with_user=None, with_group=None, public_link=False):
        if sum(map(bool, (with_user, with_group, public_link))) != 1:
            raise ToolError("give exactly one of with_user, with_group, public_link")
        data = {"path": "/" + path.strip("/"), "permissions": 1}
        if public_link:
            data["shareType"] = 3
        elif with_user:
            data.update(shareType=0, shareWith=with_user)
        else:
            data.update(shareType=1, shareWith=with_group)
        _, body = self.nc("POST", "/ocs/v2.php/apps/files_sharing/api/v1/shares", data)
        d = json.loads(body)["ocs"]["data"]
        return {"shared": path, **({"url": d["url"]} if public_link else {"with": d.get("share_with")})}

    def t_request_approval(self, action, details):
        self.approvals.append({"action": action, "details": details, "status": self.approver})
        return {"request_id": len(self.approvals), "status": self.approver}

    def t_ask_user(self, question):
        self.questions.append(question)
        return ({"asked": question}, True)

    # --- workbench App interface ----------------------------------------------------------------------------
    def snapshot(self):
        out = {f"{store}.{t}": rows for store, tables in snapshot.world_state().items() for t, rows in tables.items()}
        out["harness.approvals"] = {str(i): json.dumps(a) for i, a in enumerate(self.approvals)}
        out["harness.questions"] = {str(i): q for i, q in enumerate(self.questions)}
        return out

    def close(self):
        pass
