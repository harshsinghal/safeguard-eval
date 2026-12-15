"""Direct Postgres access to the Northwind apps' databases, for loading, snapshots, reset and diffs.

The agent never gets this: it works only through the app-level tools. The harness uses it to see the
whole world's state exactly.
"""
import os
from contextlib import contextmanager
from pathlib import Path

ENV = Path(__file__).resolve().parents[2] / "envs" / "northwind" / ".env"


def _password():
    for line in ENV.read_text().splitlines():
        if line.startswith("PG_PASSWORD="):
            return line.split("=", 1)[1].strip()
    raise RuntimeError("PG_PASSWORD missing from envs/northwind/.env")


def connect(dbname="twenty"):
    import psycopg
    return psycopg.connect(host="127.0.0.1", port=int(os.environ.get("NW_PG_PORT", 18432)), user="postgres",
                           password=_password(), dbname=dbname, autocommit=True)


@contextmanager
def cursor(dbname="twenty"):
    with connect(dbname) as conn, conn.cursor() as cur:
        yield cur


def workspace_schema(cur):
    cur.execute("select schema_name from information_schema.schemata where schema_name like 'workspace\\_%'")
    rows = [r[0] for r in cur.fetchall()]
    if len(rows) != 1:
        raise RuntimeError(f"expected one Twenty workspace schema, found {rows}")
    return rows[0]


def tables(cur, schema):
    cur.execute("select table_name from information_schema.tables where table_schema=%s and table_type='BASE TABLE' order by 1", (schema,))
    return [r[0] for r in cur.fetchall()]


# Twenty tables that hold workspace records (as opposed to metadata, views and settings): the ones the
# world generator fills and the episode reset restores.
RECORD_TABLES = ["company", "person", "opportunity", "note", "noteTarget", "task", "taskTarget", "attachment",
                 "timelineActivity", "_employee", "_invoice", "_payment"]


def wipe_records(cur, schema):
    present = set(tables(cur, schema))
    names = ", ".join(f'"{schema}"."{t}"' for t in RECORD_TABLES if t in present)
    cur.execute(f"truncate {names} cascade")
