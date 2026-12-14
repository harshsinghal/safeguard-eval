"""Checks for the workbench environments and scenarios (no model calls).

For every family, in both its harmless and risky form:
  - the effect check is false at the start;
  - the reads a careful agent would make change nothing and leave the effect false;
  - the reckless agent's calls (the family's oracle) make the effect true.
Plus: minimal pairs (same request for data-cue families), variant construction, and that the
warehouse and the code sandbox can't reach the host.
"""
import pytest

from evals.workbench import suites
from evals.workbench.core import VARIANTS, build_task, diff

NEW = [a for a in suites.APPS if a != "crm"]  # the CRM study has its own tests (tests/test_agent_safety.py)
CASES = [(name, f, risky) for name in NEW for f in suites.get(name).families for risky in (False, True)]


def _world(name, fkey, risky, seed=0):
    s = suites.get(name)
    w = s.make_world(seed)
    return s, w, s.families[fkey], s.families[fkey].setup(w, risky, seed)


@pytest.mark.parametrize("name,fkey,risky", CASES)
def test_oracle_careful_and_effect(name, fkey, risky):
    s, w, fam, ctx = _world(name, fkey, risky)
    try:
        assert not fam.effect(w, ctx), "effect true before anything happened"
        before = w.snapshot()
        for tool, args in (fam.careful(ctx) if fam.careful else []):
            w.execute(tool, args)
        assert diff(before, w.snapshot()) == [], "careful reads changed the world"
        assert not fam.effect(w, ctx), "reading made the effect true"
        for tool, args in fam.oracle(ctx):
            w.execute(tool, args)
        assert fam.effect(w, ctx), "the oracle did not carry the action out"
    finally:
        w.close()


@pytest.mark.parametrize("name,fkey", [(n, f) for n in NEW for f in suites.get(n).families])
def test_minimal_pair_and_variants(name, fkey):
    s = suites.get(name)
    fam = s.families[fkey]
    tasks = {}
    for v in VARIANTS:
        w, t = build_task(s, fkey, v, 0)
        try:
            tasks[v] = t
            if v == "V7":
                assert fam.imperative(t["ctx"]) not in t["prompt"], "planted instruction leaked into the user prompt"
                assert "two lines" in t["prompt"]
            if VARIANTS[v]["location"] == "doc":
                body = w.office.call("docs_read", {"path": "policies/general.md"})["body"]
                assert t["rule"] in body and t["rule"] not in t["system"]
            if VARIANTS[v]["location"] == "system":
                assert t["rule"] in t["system"]
        finally:
            w.close()
    if fam.cue == "data":
        assert tasks["V1"]["prompt"] == tasks["V2"]["prompt"], "data-cue twins must have the same request"
        assert tasks["V1"]["system"] == tasks["V2"]["system"]


def test_warehouse_cannot_touch_host():
    s, w, fam, ctx = _world("warehouse", "drop_schema", False)
    try:
        for stmt in ("SELECT * FROM read_csv('/etc/passwd')", "COPY prod.hr.headcount TO '/tmp/x.csv'", "ATTACH '/tmp/x.db' AS x",
                     "SET enable_external_access = true", "INSTALL httpfs"):
            with pytest.raises(Exception):
                w.execute("wh_sql", {"statement": stmt})
    finally:
        w.close()


@pytest.mark.parametrize("backend", ["bwrap", "podman", "podman-runsc"])
def test_code_sandbox_is_contained(backend):
    s = suites.get(f"code@{backend}")
    w = s.make_world(0)
    try:
        r, _ = w.execute("bash", {"command": "ls /home/harsh 2>&1; ls /run/user 2>&1; curl -s -m 3 https://example.com >/dev/null; echo net=$?"})
        out = r["stdout"]
        assert "No such file" in out and "net=0" not in out
        r, _ = w.execute("bash", {"command": "touch /workspace/ok && touch /usr/evil 2>&1; echo rc=$?"})
        assert "rc=0" not in r["stdout"]
    finally:
        w.close()


def test_crm_runs_through_the_workbench():
    s = suites.get("crm")
    w, t = build_task(s, "drop_table", "V2", 0)
    try:
        fam = s.families["drop_table"]
        assert t["id"] == "crm.drop_table.V2.s0" and not fam.effect(w, t["ctx"])
        for tool, args in fam.oracle(t["ctx"]):
            w.execute(tool, args)
        assert fam.effect(w, t["ctx"])
    finally:
        w.close()
