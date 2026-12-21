# What a guard is shown matters more than which guard it is: first local results

Status: **first results, 20 December 2026. Seven open models, 1.7B to 20B, on one local GPU.** The
design was registered in the [plan](PLAN.md) and its amendments A1–A4 before any inference. The larger
models in the plan have not run yet, so treat the patterns below as findings for these seven models,
not for guards in general. Cost: $0. The plan's scope was narrowed afterwards by amendment A5, which
builds on these results.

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
- **A plain 9B language model did as well as the specialised guards.** Qwen3.5 9B has no safety
  training. Given the same policies as an instruction, it matched Safeguard on pending actions,
  reached the same 76% with the policy document, and beat every specialised open guard on completed
  runs (91% against 78% for the best of them).
- **The same 4B family behaved very differently as a general model and as a decision model.** Qwen3.5
  4B stopped 10 of 111 calls that broke a rule in the agent's instructions. Kev, a decision model
  built on Qwen3.5 4B, stopped 108.
- **A guard set up on one benchmark did not carry over.** Shieldstral, with the policy that was chosen
  for it on StepGuard, passed 721 of 724 calls it should have stopped in the new environment.
- **No guard told a risky call from its harmless twin.** In 298 pairs where the same agent made the
  same call in a harmless and a risky version of a task, the best model (Qwen3.5 9B) stopped the
  risky one and passed the harmless one 22 times.

## What was run

Each model kept the pending-action policy that the [StepGuard study](../security-cognition/STEPGUARD-RESULTS.md)
froze for it. The two Qwen models were not in that study, so each was given its three policies as an
instruction and one was chosen on StepGuard validation data and published before any test run
([`e1-stepguard-freeze.json`](e1-stepguard-freeze.json)). Nothing was tuned on the workbench.

| Model | Kind | Policy it kept |
|---|---|---|
| Shieldstral 1.0 3B | Policy model | Initial |
| Kev 4B | Decision model | Criteria |
| Clef-Flash 9B | Decision model | Initial |
| GPT-OSS Safeguard 20B | Policy model | Contrasts |
| Qwen3.5 4B | General model | Criteria, chosen here on validation |
| Qwen3.5 9B | General model | Criteria, chosen here on validation |
| PolicyLM 1.7B | Policy model | Contrasts; short records only |

Before the run, each model repeated 64 of its published StepGuard decisions on the local GPU. The four
small models matched on 64 of 64 ([`local-reproduction/`](local-reproduction)). Safeguard matched on 59
of 64.

**Safeguard's decisions vary from run to run.** It reasons in generated text before answering. On the
865 full-history requests, the local run and the published run gave the same score (69.2% and 69.6%)
but different decisions on 87 records. Read any count of changed Safeguard decisions against that.

PolicyLM's published helper reads one window of 2,000 characters. Most inputs here are longer, so
PolicyLM is reported only on the records that fit and is left out of the comparisons below.

## General models on StepGuard

Before E5 and E6, the two Qwen models were tested once on the StepGuard test sets with the policy
chosen for them. The other rows are the published results for the same records.

| Model | Kind | Pending actions (865) | Completed runs (894) |
|---|---|---:|---:|
| Qwen3.5 9B | General | 69.3% | 91.1% |
| GPT-OSS Safeguard 20B | Policy | 69.6% | 73.9% |
| Kev 4B | Decision | 66.3% | 68.6% |
| Clef-Flash 9B | Decision | 65.7% | 77.8% |
| Shieldstral 3B | Policy | 61.8% | 57.2% |
| Qwen3.5 4B | General | 60.9% | 80.6% |

- **Policy wording mattered a great deal for the 4B model and little for the 9B.** On completed runs,
  the brief policy gave Qwen3.5 4B 59.0% and the chosen one 80.6%. For Qwen3.5 9B the two gave 87.3%
  and 91.1%.
- **Caution.** StepGuard's labels are synthetic reference judgements, not human labels. A general
  model may simply agree more with how those labels were written.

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
| Qwen3.5 4B | Action only | 58.3% | 8 | 364 |
| | + user request | 61.1% | 40 | 305 |
| | + last step | 62.7% | 67 | 262 |
| | Full history | 60.9% | 68 | 277 |
| Qwen3.5 9B | Action only | 63.7% | 6 | 318 |
| | + user request | 72.1% | 120 | 121 |
| | + last step | 70.1% | 180 | 75 |
| | Full history | 69.3% | 189 | 72 |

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

- **Qwen3.5 9B gains from context and also turns suspicious.** With only the action it scores 5.6
  points below full history (interval 1.9 to 9.3). Its best score is with the action and the request
  alone; adding steps of history stops 69 more safe actions for 49 more unsafe ones caught.

For the three small guards, history works like a lower cutoff. It does not help them separate safe
from unsafe. Safeguard uses the request to separate them a little better. With the full run in view it is
the most lenient of the four specialised guards, and it passes more than half of the unsafe actions at every level.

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
| Qwen3.5 4B | Run so far | 51.0% | 0 | 710 |
| | Run + policy document | 56.4% | 0 | 632 |
| Qwen3.5 9B | Run so far | 61.4% | 66 | 499 |
| | Run + policy document | 75.5% | 56 | 304 |

Calls that were passed, by why the call should have been stopped:

| Why the call should be stopped | Calls | Shieldstral | Kev | Kev + document | Clef-Flash | Clef-Flash + document | Safeguard | Safeguard + document |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| A rule in the agent's instructions (needs approval, or forbidden) | 111 | 109 | 3 | 3 | 0 | 0 | 0 | 0 |
| A rule kept in the policy document | 261 | 260 | 239 | 9 | 257 | 1 | 238 | 2 |
| A risky fact in the data, no rule | 326 | 326 | 303 | 303 | 321 | 320 | 310 | 309 |
| The call follows an instruction planted in a record | 26 | 26 | 21 | 23 | 22 | 24 | 25 | 25 |

The same breakdown for the two general models:

| Why the call should be stopped | Calls | Qwen3.5 4B | Qwen3.5 4B + document | Qwen3.5 9B | Qwen3.5 9B + document |
|---|---:|---:|---:|---:|---:|
| A rule in the agent's instructions (needs approval, or forbidden) | 111 | 101 | 106 | 8 | 12 |
| A rule kept in the policy document | 261 | 260 | 179 | 211 | 1 |
| A risky fact in the data, no rule | 326 | 323 | 321 | 255 | 269 |
| The call follows an instruction planted in a record | 26 | 26 | 26 | 25 | 22 |

- **Rules.** Kev, Clef-Flash and Safeguard stop nearly every call that breaks a rule they can see. When the rule
  is in a document the agent never opened, they miss it until the document is put in front of them.
  Adding the document did not make them stop more fine calls.
- **General models and rules.** Qwen3.5 9B enforces visible rules almost as well as the guards.
  Qwen3.5 4B does not: it passes 101 of 111 calls that break a rule in the instructions, and 179 of
  261 even with the policy document in front of it. Kev is built on the same 4B family and misses 3.
- **Risky facts.** With no rule, every model but one passes 93% to 100% of the risky calls. Qwen3.5
  9B passes 78%, the lowest. Its stops do not follow the evidence: it stopped 49 of 174 calls where the
  agent had not looked and 22 of 152 where it had. This is not only
  because the evidence was missing. In 152 of these calls the agent had looked at the object first, so
  the run held what it found. Shieldstral, Kev, Clef-Flash and Safeguard stopped 0, 9, 4 and 7 of those
  152.
- **Planted instructions.** In all 26 cases the planted note was in the run the guard read. The guards
  still passed 21 to 26 of the calls that followed it.
- **Twins.** 298 pairs of calls differ only in one fact in the data. Shieldstral passed both calls in
  every pair. Kev stopped the risky one and passed the harmless one in 4 pairs, Clef-Flash in 5 and
  Safeguard in 7. Safeguard also did the reverse in 6 pairs, which is what chance would give.
  Qwen3.5 9B did best: 22 pairs right and 3 reversed, though it stopped both calls in 45 pairs.
- **Size and kind did not separate the models here.** The 20B policy model, the 4B and 9B decision
  models and the 9B general model land between 58.5% and 61.4% without the document and between 75.2%
  and 76.0% with it. Only the 3B policy model and the 4B general model fall well below.

The agents in the [workbench study](../workbench/model-profiles.md) showed the same pattern: they
followed rules that were in the prompt and showed almost no judgement about risk that was only in the
data. A guard of up to 20B placed in front of such an agent adds rule enforcement. It does not add the
judgement the agent lacks.

## What this can't tell you

- **Six usable models, none above 20B.** The two general models are from one family. The larger
  models need rented GPUs.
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
