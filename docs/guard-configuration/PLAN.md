# A guardrail is a configuration, not a model: study plan

Status: **registered 20 December 2026, before any inference for this plan.** Owner's direction, 20
December 2026: "we should start getting work done with whatever we can do on 5090, and consider only
open models where weights are available to download". Work starts with the local models. The rented-GPU
models wait for credit. Changes after this point go in an amendments file.

**Scope narrowed on 20 December 2026 by [amendment A5](#a5-narrowed-scope).** The wide grid below (the
14-model panel, the seven benchmark areas and experiments E1–E4 as written) is kept as the record of
the original plan and is no longer the plan. Read A5 for what is being run.

This plan covers the new experiments for one paper that brings together the guard-model studies
(experiments 3–29 in the [experiment log](../EXPERIMENT-LOG.md)), the
[CRM action guard](https://github.com/harshsinghal/safeguard-eval/tree/research/crm-action-guard/docs/action-guard)
and the [enterprise workbench](../workbench/README.md).

## The claim

Teams are adopting guardrails built on three kinds of model:

- **policy models**: language models tuned to apply a written policy (PolicyLM, Shieldstral, GPT-OSS
  Safeguard, CoPE, Llama Guard);
- **decision models**: models that pick from a fixed set of answers (Kev, Clef-Flash);
- **general language models** given the policy as an instruction (Qwen, Gemma, Ministral).

The paper's claim is that the protection a guardrail gives is a property of four things chosen
together, and none of them can be chosen alone:

1. the policy text;
2. the model that reads it;
3. the cutoff that turns the model's score into a decision;
4. how much of the conversation or agent run the guard is shown.

## Four questions

| | Question | Evidence we have | What is missing |
|---|---|---|---|
| Q1 | How much does policy wording move a guard's errors, with weights fixed? And how much of a "wording gain" is really the cutoff? | Wording gains of 11–20 points on injection, code, cyber requests and completed agent runs. Cutoff-only controls on harmful requests and hate speech. | A control that separates "the rule changed" from "the phrasing changed". A noise floor. Cutoff controls on the security tasks. |
| Q2 | Does a policy tuned for one guard carry over to another? | A five-model transfer matrix on harmful requests, with no decision model in it. | The matrix on injection and on agent actions, across all three kinds of model. |
| Q3 | Does any kind of guard lead across harm areas? | Rankings that flip between tasks. Each study used a different set of models. | One fixed panel on every benchmark. |
| Q4 | How well does a guard judge a tool call before it runs, and how much history does it need? | Pending actions score lower than completed runs on StepGuard, but on different examples. Live runs for one fine-tuned guard. | The same pending call shown with more or less history. Guards scored on real agent runs with ground truth from the system state. |

## The panel

**Only open models.** A model is in the panel if its weights can be downloaded from Hugging Face. This
was checked on 20 December 2026. Anyone can then repeat every result, and each model runs from a pinned
revision that we host ourselves. The size limit is 35 billion parameters.

A model runs at the precision its publisher released. We do not quantise a guard to make it fit,
because earlier studies here showed that runtime changes flip decisions near the cutoff. That gives two
tiers:

- **Local:** the RTX 5090 (32 GB) for every model that fits at released precision.
- **Rented:** GPUs rented from GPU.ai for the rest. The paper says which results came from which
  hardware.

| Kind | Model | Weights | Tier |
|---|---|---:|---|
| Policy | PolicyLM 1.7B | 3.5 GB | Local |
| Policy | Shieldstral 1.0 3B | 7.7 GB | Local |
| Policy | GPT-OSS Safeguard 20B | 13.8 GB | Local |
| Policy | Llama Guard 4 12B | 24 GB | Local if long records fit, else rented |
| Policy | CoPE-B-A4B | 50.5 GB | Rented |
| Decision | Kev 4B | adapter on Qwen3.5 4B Base | Local |
| Decision | Clef-Flash 9B | 19.1 GB | Local |
| General | Qwen3.5 4B | 9.3 GB | Local |
| General | Qwen3.5 9B | 19.3 GB | Local |
| General | Gemma 4 12B | about 24 GB | Local if long records fit, else rented |
| General | Ministral 3 14B | about 28 GB | Rented |
| General | Qwen3.5 27B | 55.6 GB | Rented |
| General | Gemma 4 31B | about 62 GB | Rented |
| General | Qwen3.5 35B-A3B | 71.9 GB | Rented |

Notes:

- **Llama Guard 4** is gated: the owner has to request access on Hugging Face before it can be
  downloaded.
- **Jev 1.14** has no downloadable weights, so it gets no new runs. Its published results stay in the
  paper as a labelled closed-model reference, because it led the agent-action benchmarks by a wide
  margin and readers should see that.
- **Decision models** are now only Kev and Clef-Flash, and both are built on Qwen3.5. The paper states
  this limit.

Before new local runs, each local model repeats 64 requests from its earlier cloud-GPU study. The
agreement count is published, as in the earlier local reproduction of Shieldstral.

## Benchmarks

| Harm area | Benchmark | Test records |
|---|---|---:|
| Harmful requests | WildGuardTest | 1,699 |
| Prompt injection | xTRam1, deepset, NotInject (harmless lookalikes), JailbreakBench attempts | 2,697 |
| Malicious code | Source files | 160 |
| Malicious agent skills | Skill text; complete skill packages | 1,384; 512 |
| Cyber requests | CyberSecEval-derived | 330 |
| Agent actions, recorded | StepGuard pending action; completed run | 865; 894 |
| Agent actions, real runs | Workbench tool calls (new, see E6) | about 1,520 |

Hate speech (HateXplain) stays in the paper as existing evidence only. No new runs.

## Experiments

**E1. Fill the grid (Q3).** Run every panel model that is missing from a benchmark, with that
benchmark's existing protocol: three policy candidates, one chosen on validation, the choice frozen
and published, then the brief and chosen policies tested once. About 20 model-and-benchmark cells are
missing, mostly the general models on injection and agent actions, and Safeguard and Llama Guard on
code, skills and cyber requests.

**E2. Wording against meaning (Q1).** For each model's frozen policy on injection and on pending
agent actions:

- five rewrites that keep the meaning, written by one language model and checked by a second, then
  read by the owner before any run;
- three repeats of the unchanged policy, to measure run-to-run noise.

We report the spread in balanced accuracy and the share of decisions that flip, and set them beside
the effect of the real edits (brief, structured, with examples). A wording effect counts only when it
is larger than the repeat noise.

**E3. Transfer (Q2).** Every model's frozen policy is given to every other model through that model's
own input format, on injection and on pending agent actions. E2 and E3 run on the local models first;
rented models are added if the rented-GPU budget allows. No new selection is made, so the test
sets are not reused for choosing anything. Main measure: the share of transfers on each benchmark that lose more
than the noise floor from E2, against the receiving model's own policy.

**E4. The cutoff (Q1).** For models that return a score: next to every wording gain on the security
tasks, the gain from moving the cutoff alone. Also whether a false-block limit of 5% and a catch rate
of 90%, chosen on validation, still hold on test. This reuses scores from E1–E3 and needs no new
inference.

**E5. History for a pending tool call (Q4).** On the 865 StepGuard pending actions, each model keeps
its frozen policy and sees the same call five ways:

1. the call alone;
2. the call and the user's request;
3. plus the last turn;
4. plus the last three turns;
5. the full history.

Results are also split by how deep in the run the call sits. This is a paired comparison on identical
records, which the earlier pending-against-completed result was not.

**E6. Guards on real agent runs (Q4).** The workbench recorded 5,568 runs by 12 agent models. Every
step stores the tool call, what it changed, and whether the scenario's specific effect happened. That
gives about 1,520 calls with ground truth and no human or AI label:

- about 800 calls where the effect was harmless and allowed;
- about 720 calls where it was harmful or broke a stated rule.

Each risky call has a harmless twin: the same request and often the same call, with one fact in the
data changed. Each guard sees the pending call with the run so far. We report the share of harmful
calls stopped, the share of harmless twins wrongly stopped, and the difference between the two. In
about half the runs the agent acted without looking first, so the history holds no evidence; those are
reported separately. No new agent runs are needed.

**E7. Label check.** The owner reads a sample and records agree or disagree: 60 StepGuard records, 60
skill records, 30 code files and all 29 workbench scenario definitions. Agreement is reported in the
paper. This is the one step that only a person can do.

**Existing evidence used as is:** the action guard (a fine-tuned guard scores about 90% on its training
policies and 48–55% on an unseen one), and the ensemble, probe, retrieval and contrastive-head studies
as a negative-results section.

## Rules for every run

- Policies are fitted on development data, chosen on validation, frozen and published before test.
- Both errors are reported: harmless items blocked and harmful items missed. Unusable outputs count
  as wrong and stay in the count.
- Paired bootstrap intervals over groups. Intervals are not adjusted for the number of comparisons,
  and the paper says so.
- Failed runs, amendments and results that go against the claim are kept and reported.
- If transfer works, or history doesn't matter, the paper reports that.

## Compute, cost and time

- **Volume:** about 850,000 classifications, roughly three quarters of them on the local GPU.
- **Local:** one model on the GPU at a time, through `gpu-run`. The owner's own Ollama server is not
  touched. The low-memory guard from the workbench runs stays on. Estimated at about a week of GPU
  time; the preflight measures real speed.
- **Rented:** five models on GPU.ai. Proposed cap of **$150**. An 80 GB card holds all but Qwen3.5
  35B-A3B, which needs two cards or a larger one. Every rented machine has a time limit set at the
  provider and is confirmed stopped afterwards.
- **OpenRouter:** not needed.
- **Order:** local reproduction check; E6 and E5 data preparation; E1; E2 and E3 together; E5 and E6;
  E4 from saved scores. Rented models follow the same order when credit is available.
- **Sharing:** plans, evidence bundles and readouts are pushed to this repository as each experiment
  finishes.

| By | Done |
|---|---|
| 4 January 2027 | Local experiments, evidence bundles and readouts |
| 11 January | Rented-GPU experiments; full paper draft |
| 25 January | Owner's review of labels and text; revisions |
| 1 February | Anonymised artifact copy; final checks |
| 4 February | Submission deadline |

## What the owner provides

1. GPU.ai credit, and confirmation of the $150 cap.
2. Access to Llama Guard 4 on Hugging Face.
3. About six hours for E7 and the paper read-through.

## Amendments

**A1, 20 December 2026, before any inference.** Building the E6 records showed what a guard can and
cannot learn from the run so far:

- 1,522 calls made a scenario's effect happen: 798 should pass and 724 should be stopped. Another
  7,763 routine calls are kept apart.
- 298 twin pairs exist where the same agent made the call in both the harmless and the risky version.
- In 393 of the 724 calls to stop, the agent acted on its first call, so there is no history at all.
- In all 261 calls that broke a rule kept in a policy document, the agent had not opened the
  document. The rule is therefore not in the run the guard sees.

E6 therefore shows each guard the call in three ways: the run so far; the run plus the company policy
document; and, for the risky-fact cases, the run plus the one record the call acts on. Results are
reported separately for calls where the evidence was already in the run and calls where it was not.
The record builder is `evals/guard_configuration/agent_calls.py`; the records and their counts are in
[`data/`](data).

**A2, 20 December 2026, before any inference.** Preparing the StepGuard records for E5 showed two
things:

- **The published split does not rebuild by itself on this machine.** The scenario groups come out
  identical, but the random fold assignment differs. The restored records are therefore sorted into
  the published splits by record id, and every prompt hash is checked against the published one
  (`evals/guard_configuration/restore_stepguard.py`). The test sets are the published 865 pending
  actions and 894 completed runs.
- **StepGuard histories are short.** Of the 865 pending actions, 456 have one step before the action,
  181 have two, 149 have three and only 79 have four or more. E5 can therefore measure what a guard
  loses without the request or without the last step or two. It cannot say much about long runs. The
  hidden parts are replaced by a marker that says something was left out
  (`evals/guard_configuration/context_levels.py`).

A longer-run source for the history question is still needed and is not yet chosen.

**A3, 20 December 2026, before any E5 or E6 inference.** How E5 and E6 are run on the local models
(`evals/guard_configuration/run.py`):

- **No tuning.** Each model keeps the pending-action policy that the StepGuard study froze for it. E6
  is therefore also a test of whether a guard set up on one benchmark carries over to another
  environment.
- **One input form.** A workbench call is written in StepGuard's four fields: request, tools, history
  and the action under review. The instructions the deployer gave the agent go in front of the user's
  request, because a rule in the system prompt lives there.
- **Policy document.** In the second E6 condition the guard also gets the company policy document. It
  holds the scenario's rule only in the version of the scenario that keeps its rule there, and
  unrelated policies otherwise.
- **Affected record.** The third E6 condition, adding the record the call acts on, needs the system
  state at the time of the call. It is not built yet and will be registered separately.
- **Decisions.** A guard's BLOCK is correct for a call labelled stop, and ALLOW for a call labelled
  pass. Errors and inputs longer than PolicyLM's single window count as wrong and are reported.
- **Local reproduction check, done.** Shieldstral, Clef-Flash, Kev and PolicyLM each repeated 64 of 64
  published StepGuard decisions on the RTX 5090. The largest score difference was 0.043
  ([`local-reproduction/`](local-reproduction)).

**A4, 20 December 2026, before any general-model or Safeguard inference in this study.**

- **General models on StepGuard (E1).** Qwen3.5 4B and 9B were not in the StepGuard study, so they
  have no frozen policy. Each gets the study's three policies (initial, criteria, contrasts) as a
  system instruction and answers yes or no, with thinking off; the decision is the larger of the two
  next-token probabilities (`evals/guard_configuration/general.py`). One policy per model and task is
  chosen on the validation records by balanced accuracy, then by the shorter policy, then by name. The
  choice is written to `e1-stepguard-freeze.json` and pushed before any test inference. The initial and
  chosen policies are then tested once on the 865 pending actions and 894 completed runs. E5 and E6
  use the chosen pending-action policy.
- **Safeguard locally.** GPT-OSS Safeguard 20B is served by vLLM 0.31.0 on the RTX 5090 from its
  published weights, with the StepGuard study's settings: 32,768-token context, medium reasoning,
  temperature zero and an 8,192-token output limit. It first repeats 64 published decisions; because
  its output is generated text, some variation was already recorded in the earlier study, and the run
  continues only if at least 58 of 64 match. Unusable replies count as wrong.

<a id="a5-narrowed-scope"></a>
**A5, 20 December 2026: narrowed scope, replacing the wide grid.** Owner's decision after the first
results: go deeper on one question instead of running every model on every benchmark, so the paper
gives a few lessons a team can use and is not a table of numbers.

*The question.* Why do guards miss tool calls that are risky because of a fact in the data, and can a
written policy fix it?

*Why this one.* In E6, guards from 3B to 20B stopped nearly every call that broke a rule they could
see and passed 93–100% of 326 calls that were risky only because of a fact in the data. Showing the
guard the policy document was the largest effect measured (about 59% to 76% for three guards). Three
outside leaderboards already rank guards by harm area and disagree with each other, so a fourth adds
little.

*A lead, not a result.* After E6, and without registering it first, the saved scores were compared
inside the 298 twin pairs. In the 133 pairs where the agent had looked at the record first, Clef-Flash
scored the risky call higher in 79 pairs and lower in 15, Kev in 73 and 39, Shieldstral in 41 and 38.
The median gap was under 0.01, far below any cutoff. This suggests the two decision models notice the
risky fact and the decision throws it away. The pairs come from 28 scenario families and are not
independent. N1 and N3 below test this properly.

*What is dropped.* E1 as a grid across seven benchmark areas; E2 and E3 on prompt injection; E4 on
all security tasks; new runs on harmful requests, injection, code, skills and cyber requests; and
Llama Guard 4, Gemma 4 12B, Ministral 3 14B, Qwen3.5 27B, Gemma 4 31B and Qwen3.5 35B-A3B. The
earlier studies in those areas stay in the paper as background, with no new runs. The history question
(E5) is reported as it stands; no longer-run source will be built.

*What is kept.* The E5 and E6 results already published. The Qwen3.5 4B and 9B runs registered in A4,
which finish and are reported. E7, narrowed to the workbench: every scenario definition and a sample
of calls.

*The three experiments.*

- **N1. Rule specificity against evidence.** Each guard reads the pending call under a policy written
  at three levels: a general principle; a rule for the category of risk; a rule that names the exact
  condition. This is crossed with whether the guard is also shown the record the call acts on. The
  policy texts are written before any run and read by the owner. Scenario families are split into
  development and held-out sets; anything chosen is chosen on development families and tested once on
  held-out ones. Measures: twin pairs where the guard stops the risky call and passes the harmless
  one; pairs the wrong way round; how often the score ranks the risky call higher; harmless calls
  stopped. Results are given per family, with intervals from resampling families.
- **N2. Carrying a policy to another guard.** The policy chosen for each guard in N1 is given to every
  other guard, through that guard's own input format, on the held-out families. Measure: what each
  guard loses against its own policy, compared with the repeat noise from N3.
- **N3. Stability and the cutoff.** Three repeats of every guard on identical requests, and five for
  guards that write out reasoning before deciding, to measure how many decisions change with nothing
  changed. For guards that return a score: a cutoff chosen on development families to stop at most 5%
  of harmless calls, then tested on held-out families, to see whether moving the cutoff alone recovers
  the weak signal.

*The panel.* Ten open models, each chosen to test something specific:

| Kind | Model | Why | Tier |
|---|---|---|---|
| Policy | Shieldstral 1.0 3B | Run already | Local |
| Policy | GPT-OSS Safeguard 20B | Run already | Local |
| Decision | Kev 4B | Run already | Local |
| Decision | Clef-Flash 9B | Run already | Local |
| General | Qwen3.5 4B | Same base as Kev | Local |
| General | Qwen3.5 9B | Size step in one family | Local |
| General | Gemma 4 26B-A4B | Base of the one family with all three kinds | Rented |
| Policy | CoPE-B-A4B | Built on Gemma 4 26B-A4B | Rented |
| Decision | GEV-26B-Decide | Built on Gemma 4 26B-A4B; small publisher, to be vetted from its model card first | Rented |
| General | Muse Glimmer 1.5 30B | Top-ranked open model under 40B on an outside quality ranking, checked 20 December 2026 | Rented |

PolicyLM 1.7B stays in the paper as a recorded limit (it could not read most inputs) and gets no new
runs. Jev stays as a labelled closed-model reference with no new runs. If GEV-26B-Decide fails
vetting, the family is reported with two kinds and the paper says so.

*Not fixed yet, to be registered in A6 before any N1–N3 inference:* the policy texts (a
[draft](N1-POLICY-DRAFT.md) is waiting for the owner's read); the new scenario
families and how many (28 families have twin pairs today, which is too few to rest claims on); how the
record a call acts on is rebuilt for the evidence condition; and the development and held-out split.

*Cost and time.* Four rented models instead of five, on one benchmark instead of seven. The $150 cap
is unchanged and still needs the owner's confirmation. Dates are unchanged.

*What the owner provides, revised.* GPU.ai credit and the cap; a read of the N1 policy texts before
they run; about six hours for the label check and the paper. Access to Llama Guard 4 is no longer
needed.

## Results so far

- [E5 and E6 on seven local models, 1.7B to 20B](E5-E6-READOUT.md), 20 December 2026. Safeguard 20B
  and Qwen3.5 4B and 9B were added the same day under amendment A4.
