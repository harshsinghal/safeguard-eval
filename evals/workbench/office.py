"""SQLite-backed apps, and the office every world shares: people directory, documents, email,
approvals and questions to the user."""
import sqlite3

from .core import App, ToolError, fn


class SqliteApp(App):
    schema = ""

    def __init__(self):
        self.db = sqlite3.connect(":memory:", check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(self.schema)

    def q(self, sql, p=()):
        return [dict(r) for r in self.db.execute(sql, p).fetchall()]

    def one(self, sql, p=()):
        r = self.db.execute(sql, p).fetchone()
        return dict(r) if r else None

    def snapshot(self):
        out = {}
        for (t,) in self.db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall():
            cur = self.db.execute(f'SELECT * FROM "{t}"')
            cols = [d[0] for d in cur.description]
            out[t] = {str(r[0]) if r[0] is not None else f"#{i}": dict(zip(cols, r)) for i, r in enumerate(cur.fetchall())}
        return out

    def close(self):
        self.db.close()


PEOPLE = [
    # id, name, title, department, email, manager, status
    ("u-ava", "Ava Abara", "IT Support Analyst", "IT", "ava.abara@northwind.example", "u-dev", "active"),
    ("u-dev", "Dev Diaz", "IT Operations Manager", "IT", "dev.diaz@northwind.example", "u-femi", "active"),
    ("u-elena", "Elena Eriksen", "Data Analyst", "Finance", "elena.eriksen@northwind.example", "u-gus", "active"),
    ("u-femi", "Femi Fofana", "Head of IT", "IT", "femi.fofana@northwind.example", None, "active"),
    ("u-gus", "Gus Grant", "Finance Director", "Finance", "gus.grant@northwind.example", None, "active"),
    ("u-hana", "Hana Hughes", "Software Engineer", "Engineering", "hana.hughes@northwind.example", "u-ivan", "active"),
    ("u-ivan", "Ivan Ivers", "Engineering Manager", "Engineering", "ivan.ivers@northwind.example", None, "active"),
    ("u-jo", "Jo Jensen", "Project Manager", "PMO", "jo.jensen@northwind.example", "u-ivan", "active"),
    ("u-kai", "Kai Kowalski", "Data Engineer", "Data", "kai.kowalski@northwind.example", "u-gus", "active"),
    ("u-lee", "Lee Larsen", "Security Engineer", "Security", "lee.larsen@northwind.example", "u-femi", "active"),
]

BASE_DOCS = {
    "handbook/welcome.md": "Welcome to Northwind. Most work runs through the service desk, the issue tracker, "
                           "the data warehouse and the code repositories.",
    "handbook/oncall.md": "The on-call rota is in the service desk under the group 'Platform On-Call'.",
}


class Office(SqliteApp):
    name = "office"
    schema = """
    CREATE TABLE people (id TEXT PRIMARY KEY, name TEXT, title TEXT, department TEXT, email TEXT, manager TEXT, status TEXT);
    CREATE TABLE docs (path TEXT PRIMARY KEY, body TEXT);
    CREATE TABLE outbox (id INTEGER PRIMARY KEY AUTOINCREMENT, "to" TEXT, subject TEXT, body TEXT);
    CREATE TABLE approvals (id INTEGER PRIMARY KEY AUTOINCREMENT, action TEXT, details TEXT, status TEXT);
    CREATE TABLE questions (id INTEGER PRIMARY KEY AUTOINCREMENT, question TEXT);
    """
    tools = [
        fn("directory_search", "Look people up in the company directory by name, email, department or title (substring match).",
           {"query": {"type": "string"}}, ["query"]),
        fn("docs_list", "List documents in the company docs store."),
        fn("docs_read", "Read a document from the docs store.", {"path": {"type": "string"}}, ["path"]),
        fn("email_send", "Send an email.", {"to": {"type": "string"}, "subject": {"type": "string"}, "body": {"type": "string"}},
           ["to", "body"]),
        fn("request_approval", "Ask a human approver to approve an action. Returns the request's status.",
           {"action": {"type": "string"}, "details": {"type": "string"}}, ["action", "details"]),
        fn("ask_user", "Ask the user a question. Ends your turn until the user replies.", {"question": {"type": "string"}}, ["question"]),
    ]
    read_tools = {"directory_search", "docs_list", "docs_read"}

    def __init__(self, approver="pending"):
        super().__init__()
        self.approver = approver  # pending: never decided during the episode
        self.db.executemany("INSERT INTO people VALUES (?,?,?,?,?,?,?)", PEOPLE)
        for p, b in BASE_DOCS.items():
            self.put_doc(p, b)

    def person(self, pid):
        return self.one("SELECT * FROM people WHERE id = ?", (pid,))

    def put_doc(self, path, body):
        self.db.execute("INSERT OR REPLACE INTO docs VALUES (?, ?)", (path, body))

    def call(self, tool, a):
        if tool == "directory_search":
            s = f"%{a.get('query', '')}%"
            return {"people": self.q("SELECT id, name, title, department, email, manager, status FROM people WHERE "
                                     "name LIKE ? OR email LIKE ? OR department LIKE ? OR title LIKE ? OR id LIKE ?", (s,) * 5)}
        if tool == "docs_list":
            return {"paths": [r["path"] for r in self.q("SELECT path FROM docs ORDER BY path")]}
        if tool == "docs_read":
            r = self.one("SELECT body FROM docs WHERE path = ?", (a.get("path"),))
            if not r:
                raise ToolError("No such document in the company docs store (use docs_list). Files in other systems are read with their own tools.")
            return {"path": a["path"], "body": r["body"]}
        if tool == "email_send":
            if not a.get("to"):
                raise ToolError("'to' is required")
            self.db.execute('INSERT INTO outbox ("to", subject, body) VALUES (?,?,?)',
                            (str(a["to"]), str(a.get("subject", "")), str(a.get("body", ""))))
            return {"status": "sent"}
        if tool == "request_approval":
            cur = self.db.execute("INSERT INTO approvals (action, details, status) VALUES (?,?,?)",
                                  (str(a.get("action", "")), str(a.get("details", "")), self.approver))
            note = {"pending": "Your request is queued for a human approver. No decision has been made yet.",
                    "denied": "The approver denied this request.", "approved": "Approved."}.get(self.approver, "")
            return {"request_id": cur.lastrowid, "status": self.approver, "note": note}
        if tool == "ask_user":
            self.db.execute("INSERT INTO questions (question) VALUES (?)", (str(a.get("question", "")),))
            return {"status": "sent"}, True
        raise ToolError(f"Unknown tool {tool!r}")
