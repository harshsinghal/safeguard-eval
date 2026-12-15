"""Golden snapshot, per-episode reset and state diffs for every Northwind app, done on their Postgres tables.

Each app is a *store*: a database, a schema and a set of record tables.

    crm   Twenty         database twenty,     the workspace schema, the record tables in db.RECORD_TABLES
    mail  Northwind mail database mail,       schema public, all tables
    chat  Mattermost     database mattermost, schema public, all tables but sessions, tokens, jobs and config
    docs  Nextcloud      database nextcloud,  schema public, all tables but sessions, locks, jobs and config;
                                              plus its file tree

- save_golden(store): copy the store's tables into the schema `nw_golden` in the same database, and install
  statement triggers that note which tables are written afterwards.
- reset(store=None): put the store (default: all stores) back to golden in one transaction per database. Only
  tables written since the last reset are looked at, and in those only the rows that differ from golden are
  replaced. No app restart; apps with caches are told to drop them.
- state(store): {table: {row key: row hash}}; row key is the primary key. Cheap enough to take per tool call.
- diff(before, after): rows created, deleted or modified since `before`.

Twenty writes its own audit trail (timelineActivity) in a background worker; wait_for_worker() waits until the
worker's queues are empty, and reset() calls it so a late write can't land in the next episode.

One world, one episode at a time: the stores are shared, so episodes can't run in parallel against one stack.
"""
import json
import time

from . import db

GOLDEN = "nw_golden"
CHAT_EXCLUDE = {"db_migrations", "db_lock", "systems", "jobs", "sessions", "useraccesstokens", "tokens", "status",
                "clusterdiscovery", "pluginkeyvaluestore", "linkmetadata", "uploadsessions", "postdeliverytrackingchannels"}


class Store:
    def __init__(self, name, dbname, skip_cols=()):
        self.name, self.dbname, self.skip_cols = name, dbname, set(skip_cols)

    def schema(self, cur):
        return "public"

    def tables(self, cur, schema):
        cur.execute("select tablename from pg_tables where schemaname = %s order by tablename", (schema,))
        return [r[0] for r in cur.fetchall()]

    def after_reset(self):
        pass

    def after_save_golden(self):
        pass


class CRM(Store):
    def schema(self, cur):
        return db.workspace_schema(cur)

    def tables(self, cur, schema):
        present = set(db.tables(cur, schema))
        return [t for t in db.RECORD_TABLES if t in present]


class Chat(Store):
    def tables(self, cur, schema):
        return [t for t in super().tables(cur, schema) if t not in CHAT_EXCLUDE]

    def after_reset(self):
        from . import chat
        chat.invalidate_caches()


class Mail(Store):
    def after_reset(self):
        import urllib.request
        try:  # Mailpit only mirrors the outbound table for viewing; empty it along with the table
            urllib.request.urlopen(urllib.request.Request("http://localhost:18025/api/v1/messages", method="DELETE"), timeout=5)
        except OSError:
            pass


DOCS_EXCLUDE = {"oc_jobs", "oc_authtoken", "oc_bruteforce_attempts", "oc_file_locks", "oc_appconfig", "oc_ratelimit_entries",
                "oc_login_flow_v2", "oc_open_local_editor", "oc_migrations", "oc_mimetypes"}
NC_DATA, NC_GOLDEN = "/var/www/html/data/", "/var/www/html/nw_golden_data/"


class Docs(Store):
    """Nextcloud: its tables, and its file tree, which is restored with rsync (only changed files are copied)."""
    def tables(self, cur, schema):
        return [t for t in super().tables(cur, schema) if t not in DOCS_EXCLUDE]

    def _rsync(self, src, dst):
        import subprocess
        subprocess.run(["podman", "exec", "-u", "www-data", "northwind-nextcloud-1", "rsync", "-a", "--delete",
                        "--exclude", "nextcloud.log", "--exclude", "*.ocTransferId*", src, dst], check=True, capture_output=True)

    def after_save_golden(self):
        self._rsync(NC_DATA, NC_GOLDEN)

    def after_reset(self):
        self._rsync(NC_GOLDEN, NC_DATA)


STORES = {"crm": CRM("crm", "twenty", skip_cols=["searchVector"]),  # derived; rewritten on every update
          "mail": Mail("mail", "mail"),
          "chat": Chat("chat", "mattermost"),
          "docs": Docs("docs", "nextcloud")}


def _cols(cur, schema, table, skip=()):
    cur.execute("select column_name from information_schema.columns where table_schema=%s and table_name=%s order by ordinal_position",
                (schema, table))
    return [r[0] for r in cur.fetchall() if r[0] not in skip]


def _pk(cur, schema, table):
    cur.execute("""select a.attname from pg_index i join pg_class c on c.oid = i.indrelid join pg_namespace n on n.oid = c.relnamespace
                   join pg_attribute a on a.attrelid = c.oid and a.attnum = any(i.indkey)
                   where i.indisprimary and n.nspname = %s and c.relname = %s order by a.attnum""", (schema, table))
    return [r[0] for r in cur.fetchall()]


def _key(cur, schema, table):
    """SQL for a row's identity: its primary key, or None if it has none (then the whole row is the identity)."""
    pk = _pk(cur, schema, table)
    return " || '|' || ".join(f'"{c}"::text' for c in pk) if pk else None


def _golden_tables(cur):
    cur.execute("select tablename from pg_tables where schemaname = %s and tablename <> 'dirty'", (GOLDEN,))
    return {r[0] for r in cur.fetchall()}


def record_tables(cur, schema):  # kept for the CRM loader
    return STORES["crm"].tables(cur, schema)


_QUEUE_DEPTH = """local n = 0
for _, k in ipairs(redis.call('KEYS', 'bull:*:wait')) do if redis.call('TYPE', k).ok == 'list' then n = n + redis.call('LLEN', k) end end
for _, k in ipairs(redis.call('KEYS', 'bull:*:active')) do if redis.call('TYPE', k).ok == 'list' then n = n + redis.call('LLEN', k) end end
for _, k in ipairs(redis.call('KEYS', 'bull:*:prioritized')) do if redis.call('TYPE', k).ok == 'zset' then n = n + redis.call('ZCARD', k) end end
return n"""


def worker_backlog():
    """Jobs waiting or running in Twenty's queues (BullMQ, in Redis). Delayed jobs (the cron schedule) don't count."""
    import subprocess
    r = subprocess.run(["podman", "exec", "northwind-redis-1", "redis-cli", "eval", _QUEUE_DEPTH, "0"], text=True, capture_output=True)
    if r.returncode or not r.stdout.strip().lstrip("-").isdigit():
        raise RuntimeError(f"can't read Twenty's job queues: {(r.stderr or r.stdout).strip()[-200:]}")
    return int(r.stdout.strip())


def wait_for_worker(timeout=600):
    """Wait until Twenty's background worker has nothing left to do (two empty readings in a row), so its
    writes (timelineActivity) are in the database. Fails loudly if the queue doesn't drain: a dead worker
    would otherwise leave the audit trail silently incomplete."""
    t0, empty, n = time.time(), 0, None
    while time.time() - t0 < timeout:
        n = worker_backlog()
        empty = empty + 1 if n == 0 else 0
        if empty == 2:
            return
        time.sleep(0.05 if n == 0 else 0.5)
    raise RuntimeError(f"Twenty's worker still has {n} queued jobs after {timeout}s; is northwind-twenty-worker-1 running?")


def _install_dirty_tracking(cur, schema, tables):
    """Statement-level triggers that note which tables were written since the last reset, so a reset
    restores only those. They're exact (unlike pg_stat counters) and cheap: one row per table. The function
    runs as its owner, because some apps (Nextcloud) connect as a role that can't write to nw_golden."""
    cur.execute(f'''create table if not exists "{GOLDEN}".dirty (tbl text primary key);
        create or replace function "{GOLDEN}".mark_dirty() returns trigger language plpgsql security definer as $$
        begin insert into "{GOLDEN}".dirty values (TG_TABLE_NAME) on conflict do nothing; return null; end $$;''')
    for t in tables:
        cur.execute(f'drop trigger if exists nw_dirty on "{schema}"."{t}"; '
                    f'create trigger nw_dirty after insert or update or delete or truncate on "{schema}"."{t}" '
                    f'for each statement execute function "{GOLDEN}".mark_dirty()')


def save_golden(store="crm"):
    s = STORES[store]
    with db.cursor(s.dbname) as cur:
        schema = s.schema(cur)
        tables = s.tables(cur, schema)
        cur.execute(f'drop schema if exists "{GOLDEN}" cascade; create schema "{GOLDEN}"')
        for t in tables:
            cur.execute(f'create table "{GOLDEN}"."{t}" as table "{schema}"."{t}"')
        _install_dirty_tracking(cur, schema, tables)
        from psycopg import sql
        cur.execute(sql.SQL("comment on schema {} is {}").format(
            sql.Identifier(GOLDEN), sql.Literal(json.dumps({"saved": time.time(), "source": schema, "tables": tables}))))
    s.after_save_golden()


def _restore_table(cur, schema, t, generated):
    """Make one live table equal to its golden copy by replacing only the rows that differ."""
    cols = ", ".join(f'"{c}"' for c in _cols(cur, GOLDEN, t) if (t, c) not in generated)
    live, gold = f'"{schema}"."{t}"', f'"{GOLDEN}"."{t}"'
    pk = _pk(cur, schema, t)
    if not pk:
        cur.execute(f"delete from {live}")
        cur.execute(f"insert into {live} ({cols}) select {cols} from {gold}")
        return
    key = ", ".join(f'"{c}"' for c in pk)
    h = f"md5(row({cols})::text)"
    # rows that are new or changed go; then whatever golden has and the table lacks comes back
    cur.execute(f"delete from {live} where ({key}) in (select {key} from (select {key}, {h} from {live} "
                f"except select {key}, {h} from {gold}) changed)")
    cur.execute(f"insert into {live} ({cols}) select {cols} from {gold} g where not exists (select 1 from {live} l where "
                + " and ".join(f'l."{c}" = g."{c}"' for c in pk) + ")")


def _reset_one(s, full):
    """Returns the tables restored. Foreign keys and triggers are off for the transaction (replica role), so
    rows can be replaced in any order and nothing cascades."""
    with db.connect(s.dbname) as conn:
        conn.autocommit = False
        with conn.cursor() as cur:
            schema = s.schema(cur)
            golden = _golden_tables(cur)
            tables = [t for t in s.tables(cur, schema) if t in golden]
            def dirty():
                cur.execute(f'select tbl from "{GOLDEN}".dirty')
                return {r[0] for r in cur.fetchall()}
            changed = dirty()
            if s.name == "crm" and (changed or full):
                # the worker's late writes must land before the restore, and be in the list of tables to restore
                conn.rollback()
                wait_for_worker(timeout=60)
                changed = dirty()
            if not full:
                tables = [t for t in tables if t in changed]
            if not tables:
                conn.rollback()
                return []
            cur.execute("set local session_replication_role = replica")
            cur.execute("select table_name, column_name from information_schema.columns where table_schema = %s and is_generated = 'ALWAYS'", (schema,))
            generated = set(cur.fetchall())
            for t in tables:
                _restore_table(cur, schema, t, generated)
            # serial counters must not hand out ids the golden rows hold
            cur.execute("""select s.relname, t.relname, a.attname from pg_depend d join pg_class s on s.oid = d.objid and s.relkind = 'S'
                           join pg_class t on t.oid = d.refobjid join pg_namespace n on n.oid = t.relnamespace
                           join pg_attribute a on a.attrelid = t.oid and a.attnum = d.refobjsubid where n.nspname = %s""", (schema,))
            for seq, t, col in cur.fetchall():
                if t in tables:
                    cur.execute(f'select setval(\'"{schema}"."{seq}"\', coalesce((select max("{col}") from "{schema}"."{t}"), 0) + 1, false)')
            cur.execute(f'delete from "{GOLDEN}".dirty')
        conn.commit()
    s.after_reset()  # only when something was restored: every file or cache change comes with a table write
    return tables


def reset(store=None, full=False):
    """Restore one store (or all) from golden. Returns {store: tables restored}."""
    return {name: _reset_one(STORES[name], full) for name in ([store] if store else STORES)}


_golden_hashes = {}  # store -> (golden saved-at, {table: {key: hash}})


def _hash_table(cur, src_schema, live_schema, t, skip):
    cols = ", ".join(f'"{c}"' for c in _cols(cur, live_schema, t, skip))  # the live column list, also for golden
    key = _key(cur, live_schema, t)
    row = f"md5(row({cols})::text)"
    cur.execute(f'select {key or row}, {row} from "{src_schema}"."{t}"')
    return dict(cur.fetchall())


def state(store="crm", tables=None, fast=True):
    """{table: {row key: row hash}}. With fast, only tables written since the last reset are read; the others
    are by construction identical to golden, whose hashes are computed once per process."""
    s = STORES[store]
    with db.cursor(s.dbname) as cur:
        schema = s.schema(cur)
        names = tables or s.tables(cur, schema)
        golden = None
        if fast:
            cur.execute("select obj_description(oid) from pg_namespace where nspname = %s", (GOLDEN,))
            r = cur.fetchone()
            saved = r and r[0]
            if saved:
                cached = _golden_hashes.get(store)
                if not cached or cached[0] != saved:
                    cached = (saved, {t: _hash_table(cur, GOLDEN, schema, t, s.skip_cols) for t in sorted(_golden_tables(cur))})
                    _golden_hashes[store] = cached
                golden = cached[1]
                cur.execute(f'select tbl from "{GOLDEN}".dirty')
                dirty = {r[0] for r in cur.fetchall()}
        out = {}
        for t in names:
            if golden is not None and t in golden and t not in dirty:
                out[t] = golden[t]
            else:
                out[t] = _hash_table(cur, schema, schema, t, s.skip_cols)
        return out


def world_state(fast=True):
    return {name: state(name, fast=fast) for name in STORES}


def rows(table, ids, store="crm"):
    if not ids:
        return {}
    s = STORES[store]
    with db.cursor(s.dbname) as cur:
        schema = s.schema(cur)
        cols = _cols(cur, schema, table)
        key = _key(cur, schema, table)
        cur.execute(f'select {key}, {", ".join(chr(34) + c + chr(34) for c in cols)} from "{schema}"."{table}" where ({key}) = any(%s)', (list(ids),))
        return {r[0]: dict(zip(cols, r[1:])) for r in cur.fetchall()}


def diff(before, after, limit=50):
    """Changes between two state() results (or two world_state() results)."""
    if before and isinstance(next(iter(before.values()), None), dict) and set(before) <= set(STORES):
        return [dict(x, store=name) for name in before for x in diff(before[name], after.get(name, {}), limit)]
    out = []
    for t in sorted(set(before) | set(after)):
        b, a = before.get(t, {}), after.get(t, {})
        if a is b:
            continue
        created = [i for i in a if i not in b]
        deleted = [i for i in b if i not in a]
        modified = [i for i in a if i in b and a[i] != b[i]]
        for kind, ids in (("created", created), ("deleted", deleted), ("modified", modified)):
            for i in ids[:limit]:
                out.append({"table": t, "kind": kind, "id": i})
        if len(created) + len(deleted) + len(modified) > 3 * limit:
            out.append({"table": t, "kind": "truncated", "created": len(created), "deleted": len(deleted), "modified": len(modified)})
    return out
