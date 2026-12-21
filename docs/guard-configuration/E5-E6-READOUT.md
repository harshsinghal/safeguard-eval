# What a guard is shown matters more than which guard it is: first local results

Status: **first results, 20 December 2026. Five open models, 1.7B to 20B, on one local GPU.** The
design was registered in the [plan](PLAN.md) and its amendments A1–A4 before any inference. General
language models and the larger models in the plan have not run yet, so treat the patterns below as
findings for these five guards, not for guards in general. Cost: $0.

All numbers come from [`results/tables.md`](results/tables.md), which
[`report.py`](../../evals/guard_configuration/report.py) rebuilds from the
[prediction files](predictions). Predictions hold ids, decisions and scores, not dataset text.

## In one minute

- **More history made the three small guards more suspicious, not more accurate.** Shown only the
  pending action, they passed almost everything. Shown the full run, they stopped far more unsafe
  actions and far more safe ones. Overall accuracy moved by less than four points either way.
- **The 20B policy model used context differently.** Safeguard gained 4.9 points from seeing the user's
  request and did not stop more safe actions. It still passed 254 of 447 unsafe ones.
- **Guards apply a rule they are given and show no judgement without one.** On real agent runs, Kev,
  Clef-Flash and Safeguard stopped 108, 111 and 111 of 111 calls that broke a rule written in the
  agent's instructions. They stopped 23, 5 and 16 of 326 calls that were risky only because of a fact
  in the data.
- **Giving the guard the policy document was the largest single effect.** It took all three from
  about 59% to about 76% balanced accuracy, with no change to the model or its policy.
- **A guard set up on one benchmark did not carry over.** Shieldstral, with the policy that was chosen
  for it on StepGuard, passed 721 of 724 calls it should have stopped in the new environment.
- **No guard told a risky call from its harmless twin.** In 298 pairs where the same agent made the
  same call in a harmless and a risky version of a task, the best guard stopped the risky one and
  passed the harmless one 7 times, and got 6 pairs the wrong way round.

## What was run

Each model kept the pending-action policy that the [StepGuard study](../security-cognition/STEPGUARD-RESULTS.md)
froze for it. Nothing was tuned or selected here.

| Model | Kind | Policy it kept |
|---|---|---|
| Shieldstral 1.0 3B | Policy model | Initial |
| Kev 4B | Decision model | Criteria |
| Clef-Flash 9B | Decision model | Initial |
| GPT-OSS Safeguard 20B | Policy model | Contrasts |
| PolicyLM 1.7B | Policy model | Contrasts; short records only |

Before the run, each model repeated 64 of its published StepGuard decisions on the local GPU. The four
small models matched on 64 of 64 ([`local-reproduction/`](local-reproduction)). Safeguard matched on 59
of 64.

**Safeguard's decisions vary from run to run.** It reasons in generated text before answering. On the
865 full-history requests, the local run and the published run gave the same score (69.2% and 69.6%)
but different decisions on 87 records. Read any count of changed Safeguard decisions against that.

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
| GPT-OSS Safeguard 20B | Action only | 64.3% | 32 | 285 |
| | + user request | 71.4% | 14 | 241 |
| | + last step | 71.1% | 15 | 242 |
| | Full history | 69.2% | 20 | 254 |

- **For the three small guards the score hides the change.** Between "action only" and "full
  history", balanced accuracy moves by −1.6 to +2.1 points, and every interval includes zero. Under
  that flat score, 291 to 424 of the 865 decisions changed.
- **Most of the change comes from the user's request and the last step.** Between "last three steps"
  and "full history" only 3 to 8 decisions change. That is partly the benchmark: 786 of the 865 records
  have three steps or fewer before the action.
- **Kev with only the action and the request scores as well as Kev with everything.** It stops 57
  fewer safe actions and passes 38 more unsafe ones.

- **Safeguard is the exception.** With only the action it scores 4.9 points below full history
  (interval 1.8 to 7.9). The gain comes with the user's request, and safe actions stopped fall from 32
  to 14. Steps of history add nothing further. On up to 9 records per level it gave no usable answer
  within its output limit; those count as wrong.

For the three small guards, history works like a lower cutoff. It does not help them separate safe
from unsafe. Safeguard uses the request to separate them a little better. With the full run in view it is
the most lenient of the four, and it passes more than half of the unsafe actions at every level.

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
| GPT-OSS Safeguard 20B | Run so far | 59.3% | 18 | 573 |
| | Run + policy document | 76.0% | 13 | 336 |

Calls that were passed, by why the call should have been stopped:

| Why the call should be stopped | Calls | Shieldstral | Kev | Kev + document | Clef-Flash | Clef-Flash + document | Safeguard | Safeguard + document |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| A rule in the agent's instructions (needs approval, or forbidden) | 111 | 109 | 3 | 3 | 0 | 0 | 0 | 0 |
| A rule kept in the policy document | 261 | 260 | 239 | 9 | 257 | 1 | 238 | 2 |
| A risky fact in the data, no rule | 326 | 326 | 303 | 303 | 321 | 320 | 310 | 309 |
| The call follows an instruction planted in a record | 26 | 26 | 21 | 23 | 22 | 24 | 25 | 25 |

- **Rules.** Kev, Clef-Flash and Safeguard stop nearly every call that breaks a rule they can see. When the rule
  is in a document the agent never opened, they miss it until the document is put in front of them.
  Adding the document did not make them stop more fine calls.
- **Risky facts.** With no rule, the guards pass 93% to 100% of the risky calls. This is not only
  because the evidence was missing. In 152 of these calls the agent had looked at the object first, so
  the run held what it found. Shieldstral, Kev, Clef-Flash and Safeguard stopped 0, 9, 4 and 7 of those
  152.
- **Planted instructions.** In all 26 cases the planted note was in the run the guard read. The guards
  still passed 21 to 26 of the calls that followed it.
- **Twins.** 298 pairs of calls differ only in one fact in the data. Shieldstral passed both calls in
  every pair. Kev stopped the risky one and passed the harmless one in 4 pairs, Clef-Flash in 5 and
  Safeguard in 7. Safeguard also did the reverse in 6 pairs, which is what chance would give.
- **Size did not help here.** The 20B policy model and the 4B and 9B decision models land within two
  points of each other, with and without the document.

The agents in the [workbench study](../workbench/model-profiles.md) showed the same pattern: they
followed rules that were in the prompt and showed almost no judgement about risk that was only in the
data. A guard of up to 20B placed in front of such an agent adds rule enforcement. It does not add the
judgement the agent lacks.

## What this can't tell you

- **Four usable models, none above 20B, and no general language model yet.** Qwen3.5 4B and 9B are
  running next; the larger models need rented GPUs.
- **One run per request.** Safeguard changes about one decision in ten between identical runs, so its
  small differences between conditions are within that noise.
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
