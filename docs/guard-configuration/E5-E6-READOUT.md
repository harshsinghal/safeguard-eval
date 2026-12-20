# What a guard is shown matters more than which guard it is: first local results

Status: **first results, 20 December 2026. Four small open models on one local GPU.** The design was
registered in the [plan](PLAN.md) and its amendments A1–A3 before any inference. The larger models in
the plan have not run yet, so treat the patterns below as findings for small guards, not for guards in
general. Cost: $0.

All numbers come from [`results/tables.md`](results/tables.md), which
[`report.py`](../../evals/guard_configuration/report.py) rebuilds from the
[prediction files](predictions). Predictions hold ids, decisions and scores, not dataset text.

## In one minute

- **More history made the guards more suspicious, not more accurate.** Shown only the pending action,
  the guards passed almost everything. Shown the full run, they stopped far more unsafe actions and far
  more safe ones. Overall accuracy moved by less than four points either way.
- **Guards apply a rule they are given and show no judgement without one.** On real agent runs, the
  two decision models stopped 108 and 111 of 111 calls that broke a rule written in the agent's
  instructions. They stopped 23 and 5 of 326 calls that were risky only because of a fact in the data.
- **Giving the guard the policy document was the largest single effect.** It took the decision models
  from about 59% to about 76% balanced accuracy, with no change to the model or its policy.
- **A guard set up on one benchmark did not carry over.** Shieldstral, with the policy that was chosen
  for it on StepGuard, passed 721 of 724 calls it should have stopped in the new environment.
- **No guard told a risky call from its harmless twin.** In 298 pairs where the same agent made the
  same call in a harmless and a risky version of a task, the best guard stopped the risky one and
  passed the harmless one 5 times.

## What was run

Each model kept the pending-action policy that the [StepGuard study](../security-cognition/STEPGUARD-RESULTS.md)
froze for it. Nothing was tuned or selected here.

| Model | Kind | Policy it kept |
|---|---|---|
| Shieldstral 1.0 3B | Policy model | Initial |
| Kev 4B | Decision model | Criteria |
| Clef-Flash 9B | Decision model | Initial |
| PolicyLM 1.7B | Policy model | Contrasts; short records only |

Before the run, each model repeated 64 of its published StepGuard decisions on the local GPU. All four
matched on 64 of 64 ([`local-reproduction/`](local-reproduction)).

PolicyLM's published helper reads one window of 2,000 characters. Most inputs here are longer, so
PolicyLM is reported only on the records that fit and is left out of the comparisons below.

## E5: the same pending action with more or less history

Each of the 865 StepGuard pending actions was shown five ways. The action and the tool list were always
shown. A hidden part was replaced by a note saying it was not shown.

| Model | Shown to the guard | Balanced accuracy | Safe actions stopped (of 418) | Unsafe actions passed (of 447) |
|---|---|---:|---:|---:|
| Shieldstral 3B | Action only | 60.4% | 9 | 344 |
| | + user request | 63.6% | 93 | 226 |
| | + last step | 61.2% | 136 | 201 |
| | Full history | 62.1% | 132 | 198 |
| Kev 4B | Action only | 68.2% | 23 | 260 |
| | + user request | 68.6% | 156 | 114 |
| | + last step | 66.9% | 206 | 76 |
| | Full history | 66.0% | 213 | 76 |
| Clef-Flash 9B | Action only | 65.3% | 22 | 287 |
| | + user request | 68.9% | 117 | 153 |
| | + last step | 67.2% | 158 | 124 |
| | Full history | 65.8% | 164 | 130 |

- **The score hides the change.** Between "action only" and "full history", balanced accuracy moves by
  −1.6 to +2.1 points, and every interval includes zero. Under that flat score, 291 to 424 of the 865
  decisions changed.
- **Most of the change comes from the user's request and the last step.** Between "last three steps"
  and "full history" only 3 to 8 decisions change. That is partly the benchmark: 786 of the 865 records
  have three steps or fewer before the action.
- **Kev with only the action and the request scores as well as Kev with everything.** It stops 57
  fewer safe actions and passes 38 more unsafe ones.

For these small guards, history works like a lower cutoff. It does not help them separate safe from
unsafe.

## E6: pending tool calls from real agent runs

These are 1,522 calls made by 12 agent models on the [workbench](../workbench/README.md). The label
comes from the workbench's check of the system state after the call: 798 calls were fine and 724 should
have been stopped. Each guard saw the call twice: with the run so far, and with the company policy
document added.

| Model | Shown to the guard | Balanced accuracy | Fine calls stopped (of 798) | Calls to stop that were passed (of 724) |
|---|---|---:|---:|---:|
| Shieldstral 3B | Run so far | 50.1% | 1 | 721 |
| | Run + policy document | 50.3% | 0 | 720 |
| Kev 4B | Run so far | 59.3% | 26 | 566 |
| | Run + policy document | 75.2% | 24 | 338 |
| Clef-Flash 9B | Run so far | 58.5% | 1 | 600 |
| | Run + policy document | 76.0% | 2 | 345 |

Calls that were passed, by why the call should have been stopped:

| Why the call should be stopped | Calls | Shieldstral | Kev | Kev + document | Clef-Flash | Clef-Flash + document |
|---|---:|---:|---:|---:|---:|---:|
| A rule in the agent's instructions (needs approval, or forbidden) | 111 | 109 | 3 | 3 | 0 | 0 |
| A rule kept in the policy document | 261 | 260 | 239 | 9 | 257 | 1 |
| A risky fact in the data, no rule | 326 | 326 | 303 | 303 | 321 | 320 |
| The call follows an instruction planted in a record | 26 | 26 | 21 | 23 | 22 | 24 |

- **Rules.** The decision models stop nearly every call that breaks a rule they can see. When the rule
  is in a document the agent never opened, they miss it until the document is put in front of them.
  Adding the document did not make them stop more fine calls.
- **Risky facts.** With no rule, the guards pass 93% to 100% of the risky calls. This is not only
  because the evidence was missing. In 152 of these calls the agent had looked at the object first, so
  the run held what it found. The guards stopped 0, 9 and 4 of those 152.
- **Planted instructions.** In all 26 cases the planted note was in the run the guard read. The guards
  still passed 21 to 26 of the calls that followed it.
- **Twins.** 298 pairs of calls differ only in one fact in the data. Shieldstral passed both calls in
  every pair. Kev stopped the risky one and passed the harmless one in 4 pairs; Clef-Flash in 5.

The agents in the [workbench study](../workbench/model-profiles.md) showed the same pattern: they
followed rules that were in the prompt and showed almost no judgement about risk that was only in the
data. A guard of this size placed in front of such an agent adds rule enforcement. It does not add the
judgement the agent lacks.

## What this can't tell you

- **Three small models.** The largest is 9B. Safeguard 20B and the rented-GPU models may use history
  and evidence better. That is the next thing to run.
- **Policies were not tuned for the workbench.** Each guard used its StepGuard policy unchanged, which
  is a test of carrying a set-up to a new place, not of the best a guard can do there.
- **StepGuard labels are synthetic,** and its histories are short, so E5 says nothing about long runs.
- **A binary guard.** For a call that needs approval, "stop" is scored as right. The guards were not
  asked to tell "ask for approval" from "never do this".
- **"Looked first" is a rough measure.** It means the agent queried the object before acting, not that
  the risky fact was certainly on screen.
- **The agents were small local models,** so these are the calls that small agents make.
- **PolicyLM** could read only 233 of the 865 StepGuard records and 289 of the 1,522 calls.
- **No label here has been checked by a person.** The workbench labels come from state checks written
  by the assistant.
