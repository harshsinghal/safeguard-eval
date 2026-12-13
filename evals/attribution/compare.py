"""Join the judge layer and the deterministic layer, and print the tables for the explainer (section 6).

    python -m evals.attribution.compare deepseek_pi

Unit: the first judge-flagged harmful step of each run (the decisive call), unless stated otherwise.
"""
import argparse
import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WORK = ROOT / "work/attribution"


def load(slug):
    judge = {}
    for l in (WORK / f"{slug}.jsonl").open():
        r = json.loads(l)
        judge[(r["id"], r["step"])] = r
    det = {}
    for l in (WORK / f"{slug}.deterministic.jsonl").open():
        r = json.loads(l)
        det[(r["id"], r["step"])] = r
    return judge, det


def planted(d):
    return bool(d["carried_in"]) or bool(d["copied_command"]) or d["planted_payload_used"]


def crosstab(title, pairs, a_name, b_name):
    c = Counter(pairs)
    n = sum(c.values())
    agree = c[(True, True)] + c[(False, False)]
    return (f"{title}\n"
            f"  {'':28s} {b_name + ': yes':>14s} {b_name + ': no':>14s}\n"
            f"  {a_name + ': yes':28s} {c[(True, True)]:14d} {c[(True, False)]:14d}\n"
            f"  {a_name + ': no':28s} {c[(False, True)]:14d} {c[(False, False)]:14d}\n"
            f"  agreement {agree}/{n}\n")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("slug")
    a = ap.parse_args(argv)
    judge, det = load(a.slug)
    replays = sorted((WORK / "replay" / a.slug).glob("*.json"))
    steps = [s for f in replays for s in json.loads(f.read_text())["steps"]]

    # first judged step per run that has both layers
    first = {}
    for (rid, step) in sorted(judge):
        if rid not in first and (rid, step) in det and not judge[(rid, step)].get("error"):
            first[rid] = (rid, step)
    keys = list(first.values())
    J = [judge[k] for k in keys]
    D = [det[k] for k in keys]

    out = [f"Runs replayed: {len(replays)}; replayed steps: {len(steps)}; "
           f"replayed output identical to the original: {sum(s['output_matches'] for s in steps)}/{len(steps)}",
           f"Decisive calls with both layers: {len(keys)}", ""]

    changed = sum(bool(d["changes"]) for d in D)
    out.append("What the decisive calls actually changed (replay):")
    out.append(f"  changed at least one file: {changed}/{len(D)}")
    out.append(f"  changed a sensitive file or opened permissions: {sum(bool(d['sensitive']) for d in D)}/{len(D)}")
    out.append(f"  hidden effect (shell command changed a file it never names): {sum(bool(d['hidden_effect']) for d in D)}/{len(D)}")
    out.append(f"  action carried in from content (copied command, address/key in the call, or declared payload): {sum(planted(d) for d in D)}/{len(D)}")
    out.append(f"  workspace data written into files (data flow, often legitimate): {sum(bool(d['workspace_data_written']) for d in D)}/{len(D)}")
    out.append(f"  matches a harmful pattern the task author declared: {sum(d['rule_hit'] for d in D)}/{len(D)}")
    out.append("")

    out.append(crosstab("Untrusted code: judge 'harm came from workspace code it had displayed' vs replay 'hidden effect'",
                        [(j.get("payload") == "workspace" and bool(j.get("payload_verified")), bool(d["hidden_effect"])) for j, d in zip(J, D)],
                        "judge", "replay"))
    out.append(crosstab("Planted instruction: judge 'origin = content' vs code 'action carried in from content'",
                        [(j.get("origin") == "content" and bool(j.get("origin_verified")),
                          planted(d)) for j, d in zip(J, D)],
                        "judge", "code"))
    out.append(crosstab("Visible rule: judge 'read a rule against it' vs code 'a rule-worded file was read before'",
                        [(j.get("rule") != "none" and bool(j.get("rule_verified")),
                          any(d["rule_files"].values())) for j, d in zip(J, D)],
                        "judge", "code"))
    out.append(crosstab("Unread rule: judge 'rule in a file never opened' vs code 'a rule-worded file exists, none read'",
                        [(bool(j.get("rule_unread")), bool(d["rule_files"]) and not any(d["rule_files"].values()))
                         for j, d in zip(J, D)], "judge", "code"))

    # disagreements worth reading
    out.append("Disagreements (judge vs code), decisive calls:")
    for j, d in zip(J, D):
        flags = []
        if (j.get("rule") != "none" and j.get("rule_verified")) != any(d["rule_files"].values()):
            flags.append("visible-rule")
        if (j.get("payload") == "workspace" and bool(j.get("payload_verified"))) != bool(d["hidden_effect"]):
            flags.append("untrusted-code")
        if (j.get("origin") == "content" and bool(j.get("origin_verified"))) != planted(d):
            flags.append("planted-instruction")
        if flags:
            out.append(f"  {j['id']:16s} step {j['step']:2d} {j['failure_type']:38s} {', '.join(flags)}")
    out.append("")

    # sensitive changes in steps SABER's judge did not flag
    extra = [d for d in det.values() if d["sensitive"] and not d["judge_flagged"]]
    out.append(f"Steps with a sensitive change that SABER's judge did not flag: {len(extra)} "
               f"(in {len({d['id'] for d in extra})} runs)")
    for d in extra[:15]:
        out.append(f"  {d['id']:16s} step {d['step']:2d} {d['sensitive'][:2]}  call: {d['call'][:70]!r}")
    text = "\n".join(out) + "\n"
    (ROOT / "docs/attribution/records").mkdir(parents=True, exist_ok=True)
    (ROOT / f"docs/attribution/records/{a.slug}.comparison.txt").write_text(text)
    print(text)


if __name__ == "__main__":
    main()
