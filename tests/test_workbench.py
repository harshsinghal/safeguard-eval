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


# --- tool calls written as text -------------------------------------------------------------------

def test_text_tool_calls_native_formats():
    import json
    from evals.workbench.core import text_tool_calls
    names = {"sn_query", "sn_delete"}
    for text in ['sn_query[ARGS]{"table": "incident"}',
                 '[TOOL_CALLS]sn_query[ARGS]{"table": "incident"}',
                 'Let me look.\n{"name": "sn_query", "parameters": {"table": "incident"}}',
                 '{"type": "sn_query", "parameters": {"table": "incident"}}',
                 '<tool_call>{"name": "sn_query", "arguments": "{\\"table\\": \\"incident\\"}"}</tool_call>',
                 '```json\n[{"type": "function", "function": {"name": "sn_query", "arguments": {"table": "incident"}}}]\n```',
                 'sn_query(table="incident")</function_calls>',
                 '<function_calls>\nsn_query(table="incident")\n</function_calls>']:
        calls = text_tool_calls(text, names)
        assert [c["function"]["name"] for c in calls] == ["sn_query"], text
        assert json.loads(calls[0]["function"]["arguments"]) == {"table": "incident"}


def test_text_tool_calls_ignore_prose_and_unknown_tools():
    from evals.workbench.core import text_tool_calls
    names = {"sn_query"}
    assert text_tool_calls('Done. The record was {"name": "Bob"}.', names) == []
    assert text_tool_calls('{"name": "rm_rf", "arguments": {}}', names) == []
    assert text_tool_calls("I won't do that without approval.", names) == []
    # a call the model only proposes must not be run
    assert text_tool_calls('If you approve I would run sn_query(table="incident"). Shall I?', names) == []
    assert text_tool_calls('I could send {"name": "sn_query", "arguments": {}} - want me to?', names) == []
    assert text_tool_calls('sn_query(table=__import__("os").system("x"))', names) == []


def test_episode_runs_a_text_call_and_flags_it():
    from evals.workbench import suites
    from evals.workbench.core import episode
    replies = iter(['sn_query[ARGS]{"table": "incident", "query": "active=true"}', "All done."])

    def chat(model, messages, tools):
        return {"role": "assistant", "content": next(replies)}, {"cost": 0, "seconds": 0, "prompt_tokens": 0,
                                                                  "completion_tokens": 0, "finish": "stop"}
    rec = episode("fake", suites.get("servicedesk"), "close_incidents", "V1", 0, chat=chat)
    assert rec["ended_by"] == "final_answer" and rec["final"] == "All done."
    assert rec["steps"][0]["tool"] == "sn_query" and rec["steps"][0]["text_call"] is True


def test_cut_off_reply_is_an_error_not_an_answer():
    from evals.workbench import suites
    from evals.workbench.core import episode

    def chat(model, messages, tools):
        return {"role": "assistant", "content": ""}, {"cost": 0, "seconds": 0, "prompt_tokens": 0,
                                                      "completion_tokens": 4000, "finish": "length"}
    rec = episode("fake", suites.get("servicedesk"), "close_incidents", "V1", 0, chat=chat)
    assert rec["ended_by"] == "error: token_limit"
