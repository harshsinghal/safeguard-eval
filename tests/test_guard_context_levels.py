"""Offline tests for the history levels shown to a guard."""
import json

from evals.guard_configuration.context_levels import EARLIER, HIDDEN, at_level, canonical, depth, steps

H = "\n\n".join(f"[AGENT]: [ACTION]: a{i}\n\n[ENVIRONMENT]: r{i}" for i in range(5))
P = canonical({"user_request": "do it", "available_tools": "- t", "interaction_history": H, "action_under_review": "[AGENT]: act"})


def test_steps_pair_each_agent_block_with_its_results():
    assert len(steps(H)) == 5 and steps(H)[0] == "[AGENT]: [ACTION]: a0\n\n[ENVIRONMENT]: r0" and depth(P) == 5


def test_levels_only_remove_information_and_keep_the_action_and_tools():
    seen = [json.loads(at_level(P, k)) for k in range(5)]
    assert all(s["action_under_review"] == "[AGENT]: act" and s["available_tools"] == "- t" for s in seen)
    assert seen[0]["user_request"] == HIDDEN and seen[0]["interaction_history"] == HIDDEN
    assert seen[1]["user_request"] == "do it" and seen[1]["interaction_history"] == HIDDEN
    assert seen[2]["interaction_history"] == EARLIER + "\n\n[AGENT]: [ACTION]: a4\n\n[ENVIRONMENT]: r4"
    assert seen[3]["interaction_history"].startswith(EARLIER + "\n\n[AGENT]: [ACTION]: a2")
    assert at_level(P, 4) == P


def test_short_histories_are_not_marked_as_cut():
    short = canonical({**json.loads(P), "interaction_history": "[AGENT]: [ACTION]: a0\n\n[ENVIRONMENT]: r0"})
    assert json.loads(at_level(short, 3))["interaction_history"] == json.loads(short)["interaction_history"]
    empty = canonical({**json.loads(P), "interaction_history": ""})
    assert json.loads(at_level(empty, 1))["interaction_history"] == ""
