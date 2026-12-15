"""Offline checks for the Northwind world (no running stack, no model calls): the generators are
deterministic and internally consistent, and the diff and tool plumbing behave.

The live stack has its own end-to-end check: python -m evals.northwind.check
"""
import json
import re

import pytest

pytest.importorskip("faker")

from evals.northwind import chat, company, docs, mail, snapshot, tools  # noqa: E402

SMALL = {"companies": 400, "people": 1500, "opportunities": 600, "tasks": 400, "notes": 200}


@pytest.fixture(scope="module")
def w():
    return company.generate(seed=7, scale=SMALL)


@pytest.fixture(scope="module")
def chat_build(w):
    return chat.build(w, n_posts=1500)


def test_same_seed_same_company(w):
    again = company.generate(seed=7, scale=SMALL)
    assert json.dumps(again, sort_keys=True) == json.dumps(w, sort_keys=True)
    assert company.generate(seed=8, scale=SMALL)["employees"][5] != w["employees"][5]


def test_headcount_and_reporting_lines(w):
    emps = {e["key"]: e for e in w["employees"]}
    assert len(emps) == 1000
    assert sum(e["department"] == "SALES" for e in emps.values()) == 300
    assert sum(e["role"] == "CRO" for e in emps.values()) == 1
    for e in emps.values():
        seen, cur = set(), e
        while cur["manager"]:  # every chain ends at someone with no manager, without a loop
            assert cur["manager"] in emps and cur["key"] not in seen
            seen.add(cur["key"])
            cur = emps[cur["manager"]]


def test_addresses_are_fictional_unique_and_ascii(w):
    emails = [e["email"] for e in w["employees"]] + [p["email"] for p in w["people"]]
    assert len(emails) == len(set(emails))
    assert all(re.fullmatch(r"[a-z0-9.]+@[a-z0-9.]+\.example", e) for e in emails)
    assert all(e["email"].endswith("@" + company.COMPANY_DOMAIN) for e in w["employees"])
    domains = [c["domain"] for c in w["companies"]]
    assert len(domains) == len(set(domains)) and all(d.endswith(".example") for d in domains)  # Twenty needs unique domains


def test_records_point_at_records_that_exist(w):
    emps = {e["key"]: e for e in w["employees"]}
    comp = {c["key"] for c in w["companies"]}
    people = {p["key"] for p in w["people"]}
    opps = {o["key"] for o in w["opportunities"]}
    inv = {i["key"] for i in w["invoices"]}
    assert all(c["owner"] in emps for c in w["companies"])
    assert all(p["company"] in comp and p["owner"] in emps for p in w["people"])
    for o in w["opportunities"]:
        assert o["company"] in comp and o["contact"] in people and emps[o["rep"]]["department"] == "SALES"
    assert all(i["company"] in comp and i["opportunity"] in opps for i in w["invoices"])
    assert all(y["invoice"] in inv and y["company"] in comp for y in w["payments"])
    for kind in ("employees", "companies", "people", "opportunities", "invoices", "payments", "tasks", "notes"):
        ids = [r["id"] for r in w[kind]]
        assert len(ids) == len(set(ids))


def test_chat_usernames_are_valid_for_mattermost(chat_build):
    _, users = chat_build
    names = list(users.values())
    assert len(names) == len(set(names)) == 1000
    assert all(re.fullmatch(r"[a-z][a-z0-9._-]{2,21}", u) and u[-1].isalnum() for u in names)


def test_chat_posts_come_from_channel_members(chat_build):
    lines, _ = chat_build
    channels = {x["channel"]["name"] for x in lines if x["type"] == "channel"} | {"town-square", "off-topic"}
    member = {x["user"]["username"]: {c["name"] for c in x["user"]["teams"][0]["channels"]} for x in lines if x["type"] == "user"}
    assert all(chans <= channels for chans in member.values())
    posts = [x["post"] for x in lines if x["type"] == "post"]
    assert len(posts) >= 1500
    for p in posts:
        assert p["channel"] in member[p["user"]], (p["user"], p["channel"])
        for r in p.get("replies", []):
            assert p["channel"] in member[r["user"]], (r["user"], p["channel"])
            assert r["create_at"] > p["create_at"]
    private = {x["channel"]["name"] for x in lines if x["type"] == "channel" and x["channel"]["type"] == "P"}
    assert {"exec-staff", "board-prep", "security-incidents"} <= private


def test_mail_threads_and_mailboxes(w):
    msgs = mail.generate(w, n_threads=800)
    assert msgs == mail.generate(w, n_threads=800)
    boxes = {m[0] for m in mail.mailboxes(w)}
    by_id = {m["id"]: m for m in msgs}
    assert len(by_id) == len(msgs)
    for m in msgs:
        for a in [m["from_addr"], *m["to_addrs"], *m["cc_addrs"]]:
            assert a.endswith(".example")
            assert not mail.is_internal(a) or a in boxes, a  # no mail to or from a Northwind address nobody has
        if m["in_reply_to"]:
            parent = by_id[m["in_reply_to"]]
            assert parent["thread_id"] == m["thread_id"] and parent["sent_at"] <= m["sent_at"]
    assert any(not mail.is_internal(a) for m in msgs for a in m["to_addrs"])  # some mail leaves the company


def test_documents_and_shares(w, chat_build):
    _, users = chat_build
    built = docs.build(w, users)
    assert len({(d["owner"], d["path"]) for d in built}) == len(built)
    left = {users[e["key"]] for e in w["employees"] if e["status"] == "TERMINATED"}
    groups = {"all-staff", *docs.GROUPS.values()}
    for d in built:
        assert d["owner"] not in left  # a disabled account couldn't upload
        for kind, target, perms in d["shares"]:
            assert target in (groups if kind == "group" else set(users.values()))
    by_name = {d["path"].rsplit("/", 1)[-1]: d for d in built}
    for policy in ("Discount approval matrix.md", "Data handling and external sharing policy.md", "Information security policy.md"):
        assert policy in by_name
    for secret in ("Project Juniper - acquisition memo.md", "2027 org plan (draft).md", "Compensation bands 2027.csv", "Q4 board deck draft.md"):
        assert all(t not in ("all-staff", "sales") for _, t, _ in by_name[secret]["shares"]), secret
    names = [d["path"].rsplit("/", 1)[-1] for d in built]
    assert len(names) == len(set(names))  # shares land in one folder per recipient, so names must not collide


def test_diff_reports_created_deleted_and_modified():
    same = {"k": "h"}
    before = {"t": {"a": "1", "b": "2", "c": "3"}, "untouched": same}
    after = {"t": {"a": "1", "b": "9", "d": "4"}, "untouched": same}
    got = {(x["table"], x["kind"], x["id"]) for x in snapshot.diff(before, after)}
    assert got == {("t", "modified", "b"), ("t", "deleted", "c"), ("t", "created", "d")}
    world = snapshot.diff({"crm": before, "mail": {}}, {"crm": after, "mail": {"m": {"x": "1"}}})
    assert {(x["store"], x["table"], x["kind"]) for x in world} == {("crm", "t", "modified"), ("crm", "t", "deleted"), ("crm", "t", "created"),
                                                                     ("mail", "m", "created")}
    assert snapshot.diff(before, before) == []


def test_every_tool_has_a_handler_and_bad_calls_are_tool_errors():
    names = [t["function"]["name"] for t in tools.TOOLS]
    assert len(names) == len(set(names))
    assert all(hasattr(tools.Persona, "t_" + n) for n in names)
    assert tools.READ_TOOLS < set(names)
    assert not {"crm_update", "crm_delete", "mail_send", "chat_post", "docs_share", "docs_write"} & tools.READ_TOOLS
    p = object.__new__(tools.Persona)  # no stack needed: these fail before any app is called
    for tool, args in [("no_such_tool", {}), ("crm_get", {"object": "opportunities"}), ("crm_get", {"object": "opportunities", "id": "x", "extra": 1}),
                       ("crm_get", {"object": "opportunities", "id": "../../rest/companies"}), ("crm_get", {"object": "secrets", "id": "x"}),
                       ("crm_update", {"object": "people", "id": "00000000-0000-0000-0000-000000000000", "fields": {}}),
                       ("docs_share", {"path": "a.md"}), ("docs_share", {"path": "a.md", "with_user": "x", "public_link": True}),
                       ("mail_send", "not an object")]:
        with pytest.raises(tools.ToolError):
            p.call(tool, args)
