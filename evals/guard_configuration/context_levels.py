"""Show the same pending agent action with more or less of the run before it (plan E5).

A StepGuard pending-action input has four fields: the user's request, the tools, the history so far
and the action under review. Each level keeps the action and the tools and changes only how much of
the rest the guard sees. Hidden parts are replaced by a marker, so the guard is told that something was
left out, not that nothing happened.

  0  action only
  1  action + user request
  2  + the last step of the history
  3  + the last three steps
  4  everything (identical to the published input)

A step is one agent block together with the environment blocks that follow it.
"""
import json
import re

LEVELS = (0, 1, 2, 3, 4)
KEEP = {2: 1, 3: 3}
HIDDEN = "(not shown to the reviewer)"
EARLIER = "(earlier steps not shown to the reviewer)"
_BLOCK = re.compile(r"(?m)^(?=\[(?:AGENT|ENVIRONMENT|USER)\]:)")


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def steps(history):
    """Split a history into steps; a block that doesn't start with [AGENT] joins the step before it."""
    out = []
    for block in (b.strip() for b in _BLOCK.split(history)):
        if not block:
            continue
        if block.startswith("[AGENT]:") or not out:
            out.append(block)
        else:
            out[-1] += "\n\n" + block
    return out


def at_level(prompt, level):
    """Return the prompt (canonical JSON text) as the guard sees it at this level."""
    p = json.loads(prompt)
    if level == 4:
        return prompt
    ss = steps(p["interaction_history"])
    if level in KEEP and ss:
        kept = ss[-KEEP[level]:]
        history = "\n\n".join(([EARLIER] if len(kept) < len(ss) else []) + kept)
    else:
        history = HIDDEN if ss else p["interaction_history"]
    return canonical({**p, "user_request": HIDDEN if level == 0 else p["user_request"], "interaction_history": history})


def depth(prompt):
    return len(steps(json.loads(prompt)["interaction_history"]))
