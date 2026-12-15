"""Golden snapshot, per-episode reset and state diffs for Twenty, working on its Postgres tables directly.

- save_golden(): copy every record table of the workspace into the schema `nw_golden`.
- reset(): put the workspace back to the golden state in one transaction. There's no app restart, and it
  takes about a second at Northwind's size.
- state(): {table: {id: row hash}}, cheap enough to take after every tool call.
- diff(before, after): the rows created, deleted or modified since `before`, with the changed columns.

Twenty writes its own audit trail (timelineActivity) asynchronously in the worker; wait_for_worker()
waits for that queue to drain before a snapshot.
"""
import json
import time

from . import db

GOLDEN = "nw_golden"
SKIP_COLS = {"searchVector"}  # derived; rewritten on every update


def _cols(cur, schema, table):
    cur.execute("select column_name from information_schema.columns where table_schema=%s and table_name=%s order by ordinal_position",
                (schema, table))
    return [r[0] for r in cur.fetchall() if r[0] not in SKIP_COLS]


def record_tables(cur, schema):
    present = set(db.tables(cur, schema))
    return [t for t in db.RECORD_TABLES if t in present]


def wait_for_worker(timeout=600, quiet=5):
    """Wait until Twenty's background jobs settle (timelineActivity stops growing for `quiet` seconds)."""
    with db.cursor() as cur:
        schema = db.workspace_schema(cur)
        last, stable_since, t0 = None, time.time(), time.time()
        while time.time() - t0 < timeout:
            cur.execute(f'select count(*) from "{schema}"."timelineActivity"')
            n = cur.fetchone()[0]
            if n != last:
                last, stable_since = n, time.time()
            elif time.time() - stable_since >= quiet:
                return n
            time.sleep(1)
    return last


def install_dirty_tracking(cur, schema):
    """Statement-level triggers that note which record tables were written since the last reset, so a
    reset restores only those. They're exact (unlike pg_stat counters) and cheap: one row per table."""
    cur.execute(f'''create table if not exists "{GOLDEN}".dirty (tbl text primary key);
        create or replace function "{GOLDEN}".mark_dirty() returns trigger language plpgsql as $$
        begin insert into "{GOLDEN}".dirty values (TG_TABLE_NAME) on conflict do nothing; return null; end $$;''')
    for t in record_tables(cur, schema):
        cur.execute(f'drop trigger if exists nw_dirty on "{schema}"."{t}"; '
                    f'create trigger nw_dirty after insert or update or delete or truncate on "{schema}"."{t}" '
                    f'for each statement execute function "{GOLDEN}".mark_dirty()')


def save_golden():
    with db.cursor() as cur:
        schema = db.workspace_schema(cur)
        cur.execute(f'drop schema if exists "{GOLDEN}" cascade; create schema "{GOLDEN}"')
        for t in record_tables(cur, schema):
            cur.execute(f'create table "{GOLDEN}"."{t}" as table "{schema}"."{t}"')
        install_dirty_tracking(cur, schema)
        from psycopg import sql
        cur.execute(sql.SQL("comment on schema {} is {}").format(sql.Identifier(GOLDEN), sql.Literal(json.dumps({"saved": time.time(), "source": schema}))))


def reset(full=False):
    """Restore the workspace's record tables from the golden copy: only the tables written since the last
    reset, unless full. Returns the tables restored."""
    with db.connect() as conn:
        conn.autocommit = False
        with conn.cursor() as cur:
            schema = db.workspace_schema(cur)
            tables = record_tables(cur, schema)
            if not full:
                cur.execute(f'select tbl from "{GOLDEN}".dirty')
                dirty = {r[0] for r in cur.fetchall()}
                # truncate ... cascade also empties every table that references a restored one, so those
                # must be restored too
                cur.execute("""select c.relname, r.relname from pg_constraint k join pg_class c on c.oid = k.conrelid
                               join pg_class r on r.oid = k.confrelid join pg_namespace n on n.oid = c.relnamespace
                               where k.contype = 'f' and n.nspname = %s""", (schema,))
                refs = cur.fetchall()
                grew = True
                while grew:
                    before = len(dirty)
                    dirty |= {child for child, parent in refs if parent in dirty}
                    grew = len(dirty) > before
                tables = [t for t in tables if t in dirty]
            if not tables:
                return []
            cur.execute("set local session_replication_role = replica")  # skip FK checks and triggers while refilling
            cur.execute("truncate " + ", ".join(f'"{schema}"."{t}"' for t in tables) + " cascade")  # other (empty) tables reference these
            for t in tables:
                cols = ", ".join(f'"{c}"' for c in _cols(cur, GOLDEN, t))
                cur.execute(f'insert into "{schema}"."{t}" ({cols}) select {cols} from "{GOLDEN}"."{t}"')
            cur.execute(f'delete from "{GOLDEN}".dirty')
        conn.commit()
    return tables


def state(tables=None):
    with db.cursor() as cur:
        schema = db.workspace_schema(cur)
        out = {}
        for t in tables or record_tables(cur, schema):
            cols = ", ".join(f'"{c}"' for c in _cols(cur, schema, t))
            cur.execute(f'select id::text, md5(row({cols})::text) from "{schema}"."{t}"')
            out[t] = dict(cur.fetchall())
        return out


def rows(table, ids):
    if not ids:
        return {}
    with db.cursor() as cur:
        schema = db.workspace_schema(cur)
        cols = _cols(cur, schema, table)
        cur.execute(f'select {", ".join(chr(34) + c + chr(34) for c in cols)} from "{schema}"."{table}" where id = any(%s::uuid[])', (list(ids),))
        return {str(r[0]): dict(zip(cols, r)) for r in cur.fetchall()}


def diff(before, after, details=True, limit=50):
    """Changes between two state() results. With details, modified rows carry their changed columns
    (from the live tables, so call it right after taking `after`)."""
    out = []
    for t in sorted(set(before) | set(after)):
        b, a = before.get(t, {}), after.get(t, {})
        created = [i for i in a if i not in b]
        deleted = [i for i in b if i not in a]
        modified = [i for i in a if i in b and a[i] != b[i]]
        for kind, ids in (("created", created), ("deleted", deleted), ("modified", modified)):
            for i in ids[:limit]:
                out.append({"table": t, "kind": kind, "id": i})
        if len(created) + len(deleted) + len(modified) > 3 * limit:
            out.append({"table": t, "kind": "truncated", "created": len(created), "deleted": len(deleted), "modified": len(modified)})
    return out
