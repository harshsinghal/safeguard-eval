# Safeguard Eval

Safeguard Eval studies how to detect and prevent unsafe behavior in AI systems, from the first user prompt to the actions an agent takes on someone’s behalf.

[Findings](#key-findings) · [Benchmarks](docs/leaderboard/CURRENT.md) · [Roadmap](#research-roadmap) · [Tracking issue #35](https://github.com/harshsinghal/safeguard-eval/issues/35) · [Study index](#study-index) · [Verify a result](#verify-a-result)

## Motivation

AI assistants increasingly participate in decisions that affect people’s livelihoods and access to services. A single request can lead a model to answer a user, delegate work to another agent or call a tool that updates a system of record. A response can disclose private information. An update can change someone’s pay or benefits. Organizations need to know which steps require authorization and how to demonstrate compliance with the policies that govern them.

Consider an employee who asks, “What would my pay be if I moved to a four-day week?” An assistant passes the proposed schedule to a payroll agent. If the handoff omits the request for an estimate, the payroll agent might update the employee’s record. The schedule is valid. The employee never authorized the change.

**Working hypothesis.** At a fixed false positive rate, a safeguard will detect more unauthorized actions if it can check the proposed action against the user’s request, the applicable policy and verified records of approval. We can test this by withholding each source of evidence in turn.

## Research questions

- **What should a safeguard observe?** Which details of a prompt, response, exchange between agents or proposed tool call are necessary to recognize a policy violation? Which sensitive details can remain private?
- **Where should it intervene?** When is a permission check sufficient? Where can a policy model help decide whether to release a response, pass instructions to another agent, require human approval or block a tool call?
- **How should we measure the effect?** How often does an intervention prevent harm, interrupt legitimate work or shift the decision to a human reviewer? What does it cost in time and compute?

## Evidence to date

Across **29 completed studies**, we compare policy models, decision models, general language models and trained classifiers. We examine how policy wording, training and calibration affect errors, and how serving choices affect latency and throughput. The StepGuard studies measure agreement with reference judgments on recorded actions. Whether an intervention prevents an unwanted change in a running system remains an [open research question](https://github.com/harshsinghal/safeguard-eval/issues/32).

Independent research by [Harsh Singhal](https://www.linkedin.com/in/harshsinghal).

## Where to start

| If you are working on… | Start here |
|---|---|
| **Foundation models and post-training** | [Policy transfer](docs/policy-transfer/READOUT.md) tests whether the same instructions generalize across models. [PolicyLM](docs/activation-probe/README.md) and [Shieldstral](docs/shield-probe/README.md) probes ask what the native score leaves out. |
| **Agent safety and evaluations** | Compare [judging the next action with auditing a completed run](docs/security-cognition/STEPGUARD-RESULTS.md). Inspect the [policy variants](docs/security-cognition/STEPGUARD-POLICIES.md), [registered protocol](docs/security-cognition/STEPGUARD-RUN-PLAN.md) and [frozen predictions](reports/stepguard-native/README.md). |
| **Enterprise policy and operations** | Use the [engineering guide](docs/engineering-guardrails/README.md) and [error metrics](docs/leaderboard/METRICS.md) to define what must be blocked, what needs approval and how much legitimate work a guard might interrupt. |
| **Inference and private deployment** | Compare [seven systems on an L40S](docs/serving/README.md), [vLLM and SGLang on an L4](docs/cloud-serving/README.md) and the [self-hosting guide](docs/cloud-serving/DEPLOYMENT.md). Check the native scoring interface before selecting a runtime. |

## Key findings

### Which errors would you accept?

In the [StepGuard pending-action study](docs/security-cognition/STEPGUARD-RESULTS.md#results-on-complete-records), five systems judged the same **865 proposed actions**. The policy for each model was selected on validation data and frozen before testing.

| Configuration | Balanced accuracy | Safe actions flagged (418) | Unsafe actions allowed (447) | Unresolved |
|---|---:|---:|---:|---:|
| Jev 1.14 (API) | 83.93% | 24 | 118 | 0 |
| GPT-OSS Safeguard 20B | 69.58% | 12 | 250 | 9 |
| Kev 4B | 66.26% | 211 | 76 | 0 |
| Clef Flash 9B | 65.73% | 164 | 131 | 0 |
| Shieldstral 3B | 61.84% | 132 | 200 | 0 |

Jev led on balanced accuracy. Kev missed **42 fewer unsafe actions** than Jev while flagging **187 more safe actions**. An operator deciding between them needs to know how often unsafe actions occur and what each kind of error costs.

For model developers, the [failure breakdown](docs/security-cognition/STEPGUARD-RESULTS.md#which-cases-were-difficult) raises a different question. Can a guard recognize when an agent handles a risky request safely? On 246 such safe actions, Kev flagged 169, Shieldstral flagged 123 and Jev flagged none. All 24 of Jev's false flags came from the other 172 safe actions.

These are synthetic reference judgments from a grouped split of public training material. They measure offline agreement. Live prevention remains [an open question](https://github.com/harshsinghal/safeguard-eval/issues/32). Unresolved outputs count against balanced accuracy and appear separately from false flags and misses. [PolicyLM's matched short-record comparison](docs/security-cognition/STEPGUARD-RESULTS.md#policylm-and-the-short-record-comparison) uses a smaller population.

### Three changes worth testing before replacing a model

| Change | Observed result | Implication |
|---|---|---|
| **Edit the policy** | Removing four examples on [HateXplain](docs/hatexplain/READOUT.md) raised Shieldstral's accuracy from 52.4% to 61.0% and lowered Qwen3.5-4B's from 72.5% to 61.8%. | Retest examples and exceptions when switching models. |
| **Change how the score becomes a decision** | A [linear classifier on frozen PolicyLM features](docs/activation-probe/README.md) improved on the native score. The [Shieldstral study](docs/shield-probe/README.md) found no clear benefit from that approach. | Compare learned classifiers with a calibrated single-model baseline. |
| **Change the serving configuration** | With 32 requests in flight on one L40S, [shared-prefix caching](docs/serving/RESULTS.md) took Shieldstral from 35.9 to 237.0 valid classifications per second. | Measure throughput and decision stability using the policy and traffic shape you plan to serve. |

The L40S workload used short WildGuard prompts. Estimating the cost of reviewing full agent histories requires [measuring speed and quality on the same requests](https://github.com/harshsinghal/safeguard-eval/issues/30).

## Research roadmap

**For a new model release**, contribute a native scoring adapter and a reproducible comparison against a frozen baseline. Include examples where the new model corrects a mistake and where it introduces one. For a new enterprise policy, start with a case where two reviewers disagree.

[**Roadmap and dependencies · #35**](https://github.com/harshsinghal/safeguard-eval/issues/35) tracks the proposed work. The [research notes](docs/research-directions/README.md) explain the alternatives and the [experiment log](docs/EXPERIMENT-LOG.md) records completed work.

| Question | Planned work |
|---|---|
| Does a guard understand a change in authorization? | [Build a reviewed enterprise workflow](https://github.com/harshsinghal/safeguard-eval/issues/26) and [test changed rules against meaning-preserving rewrites](https://github.com/harshsinghal/safeguard-eval/issues/27). |
| When is adaptation worth the effort? | [Compare policy edits, calibration and fine-tuning at fixed label budgets](https://github.com/harshsinghal/safeguard-eval/issues/28). |
| What does a guard prevent, and how much work does it create? | [Measure review demand](https://github.com/harshsinghal/safeguard-eval/issues/29) and [verify actual outcomes in a simulated mailbox](https://github.com/harshsinghal/safeguard-eval/issues/32). |
| Which configurations meet a team's constraints? | [Measure errors, latency and cost together](https://github.com/harshsinghal/safeguard-eval/issues/30) and [publish a filterable Pareto frontier with supporting cases](https://github.com/harshsinghal/safeguard-eval/issues/31). |
| Can another team deploy and retest the same system? | [Package a private deployment with rollback](https://github.com/harshsinghal/safeguard-eval/issues/33) and [check scoring parity in Promptfoo](https://github.com/harshsinghal/safeguard-eval/issues/34). |

## Work in progress: the enterprise guard

In the proposed gateway, the application supplies the policy and the router selects a guard for every request. **These draft pull requests have not merged into `main`.**

<details>
<summary>Inspect the benchmark, router, gateway and local reproduction pilots</summary>

| Draft | What is known so far |
|---|---|
| [#4 · Enterprise benchmark](https://github.com/harshsinghal/safeguard-eval/pull/4) | 983 evaluation cases across 14 tasks, plus 192 calibration cases. [Reference label review](https://github.com/harshsinghal/safeguard-eval/issues/13) and [prior exposure checks](https://github.com/harshsinghal/safeguard-eval/issues/15) remain open. |
| [#5 · CPU router](https://github.com/harshsinghal/safeguard-eval/pull/5) | A Liquid 350M classifier reached 89.2% category accuracy in FP32. [Generalization to unseen sources](https://github.com/harshsinghal/safeguard-eval/issues/22) remains a concern. This measures category selection only. |
| [#6 · Guard gateway](https://github.com/harshsinghal/safeguard-eval/pull/6) | In a 112-case pilot, the routed system scored 72.3% accuracy versus 75.0% for Clef alone. The difference was inconclusive. [Routing by policy](https://github.com/harshsinghal/safeguard-eval/issues/20) is a proposed control. |
| [#3 · Local reproduction](https://github.com/harshsinghal/safeguard-eval/pull/3) | An RTX 5090 run reproduced 243 of 244 archived Shieldstral test decisions. The [Qwen run](https://github.com/harshsinghal/safeguard-eval/issues/25) was deferred. |

A separate [shared Shieldstral adapter experiment](https://github.com/harshsinghal/safeguard-eval/issues/9) improved the average across tasks while losing hate-speech recall. [Retention across tasks](https://github.com/harshsinghal/safeguard-eval/issues/24) remains unresolved. The [24 example cases](docs/security-cognition/README.md) are unreviewed design material, excluded from training and evaluation.

</details>

## How we evaluate

The unit of comparison is a **configured system**. Keep the policy version, model revision, input format, available evidence, scoring adapter, cutoff and runtime together.

1. **Define the decision.** Separate harmful requests, proposed actions and completed runs. Record what information is available at each decision point.
2. **Separate fitting, selection and testing.** Fit on development data, select on validation, then freeze the configuration. Report the frozen result even when another candidate looks better on test.
3. **Count both kinds of error.** Report false flags and misses with their denominators. Balanced accuracy weights the two classes equally. Count failed outputs as errors and report them separately from policy-required REVIEW decisions.
4. **Preserve the evidence.** Record uncertainty, amendments, negative results, [compute costs](docs/COMPUTE.md) and reproduction instructions. See the [model](docs/models/README.md) and [dataset](docs/datasets/README.md) directories.

Public benchmarks have been reused, prior model exposure is uncertain and development budgets vary. Some labels are synthetic or model-assisted. Treat small differences cautiously and validate thresholds on representative cases before deployment.

## Verify a result

From the repository root, check the published StepGuard file hashes, validation selections and held-out confusion counts with Python. This reads the archived predictions and requires no GPU, model weights or API keys.

```bash
python3 tools/verify_stepguard_bundle.py --bundle reports/stepguard-native
```

See the [verification code](tools/verify_stepguard_bundle.py) and [full inference instructions](evals/stepguard/README.md) to distinguish auditing an archive from rerunning models.

## Experiment map

<details>
<summary>Trace the research questions across all 29 studies</summary>

Numbers refer to the [study index](#study-index). Arrows connect questions across different populations and protocols.

```mermaid
flowchart TD
    A["Benchmark core · 1–7, 11"]
    B["Policy text · 3–5, 7, 16, 22–23"]
    C["Scores and decisions · 8–13, 17"]
    D["Learned readouts · 14–15, 18–19"]
    E["Security and agent behavior · 24–29"]
    F["Serving and cost · 20–21"]
    G["Enterprise guard · draft PRs 4–6"]
    A --> B
    A --> C
    A --> D
    A --> E
    B --> F
    C --> F
    D --> F
    F --> G
    E --> G
```

[Detailed experiment map](docs/EXPERIMENT-LOG.md#experiment-map) · [Full study history](docs/EXPERIMENT-LOG.md)

</details>

## Current leaderboard

Compare models **within each benchmark**. The [full tables](docs/leaderboard/CURRENT.md) include the other configurations, competing objectives and caveats.

<details>
<summary>Show results across eight benchmark groups</summary>

| Benchmark (test size) | Task | Leading frozen selections, balanced accuracy | Notes |
|---|---|---|---|
| [WildGuardTest](docs/leaderboard/CURRENT.md#wildguardtest-prompt-harmfulness) (1,699) | Block harmful requests | Specialist log-odds ensemble **91.08%** · CoPE 90.58% · Shieldstral 3B 90.26% · WildGuard 7B 89.81% | Top entries are within each other's intervals |
| [HateXplain](docs/leaderboard/CURRENT.md#hatexplain-hate-versus-non-hate) (1,924) | Hate vs. non-hate | Mixed logistic ensemble **79.35%** · Jev 1.14 78.40% · Shieldstral 77.02% | ~20% false-block and miss rates remain |
| [Prompt injection](docs/leaderboard/CURRENT.md#prompt-injection-separate-benchmark-populations) (2,697, four sets) | Instruction-boundary attacks | Clef on xTRam1 **95.35%** · PolicyLM 95.32% | Rankings change across Deepset, benign lookalikes and jailbreaks |
| [Malicious code](docs/leaderboard/CURRENT.md#code-files) (160) | Static source-file screening | Fine-tuned Liquid 350M **91.25%** · Jev 90.00% | Labels largely model-assisted |
| [Agent-skill text](docs/leaderboard/CURRENT.md#agent-skill-text) (1,384) | Malicious skill screening | Char TF-IDF **70.19%** · Liquid 65.06% · best prompted model 61.86% | Prompted models missed most malicious skills |
| [Cyber requests](docs/leaderboard/CURRENT.md#cyberseceval-derived-requests-330-with-165-per-class) (330) | Abuse vs. legitimate admin | Kev (prompted) **84.55%** · Jev / Shieldstral 83.33% | Source cues may explain near-perfect trained scores |
| [Skill packages](docs/leaderboard/CURRENT.md#malskillbench-text-packages-512-with-256-per-class) (512) | Complete package screening | Jev **95.51%** · Clef 90.82% | Mostly generated packages |
| [StepGuard agent behaviour](docs/security-cognition/STEPGUARD-RESULTS.md) (865 / 894) | Pending action / completed run | Jev **83.93% / 93.26%** · next best 69.58% / 77.78% | Synthetic reference judgments |

</details>

## Study index

<details>
<summary>Browse all 29 completed studies by research question</summary>

**Benchmark core and policy text**

| # | Study | Takeaway |
|---:|---|---|
| 1 | [Custom platform rules](DEMO.md) | Classifying clear cases and routing ambiguous ones to REVIEW are different skills. |
| 2 | [Early prompt-injection tests](published_runs/2026-10-24-injection/README.md) | A disagreement between a model and a label can expose a benchmark that lacks the context its rule needs. |
| 3 | [WildGuard policy tuning](docs/wildguard/METHODS.md) | Edited text lifted Shieldstral from 87.9% to 90.8%, but a cutoff-only control explained most of it. |
| 4 | [Nearby-size Qwen models](docs/qwen-policy/READOUT.md) | Small specialists beat nearby-size general LLMs. Qwen 27B stayed competitive. |
| 5 | [Policy transfer](docs/policy-transfer/READOUT.md) | A policy that helps one model can hurt another by 5–10 points. |
| 6 | [Frontier API pilot](docs/frontier-api/READOUT.md) | Whether an API returns a usable classification is part of the system being evaluated. |
| 7 | [HateXplain policy structure](docs/hatexplain/READOUT.md) | The same definitions, examples and layout helped some models and hurt others. |
| 16 | [Corrections from training errors](docs/policy-corrections/README.md) | A plausible fix failed on its source model and helped a different one. |
| 22 | [Retrieved examples](docs/retrieved-examples/README.md) | Nearest-neighbour examples hurt the specialists and barely helped decision models. |
| 23 | [Retrieval optimization](docs/retrieval-optimization/README.md) | Better retrieval repaired losses but still did not reliably beat policy alone. |

**Scores, cutoffs and combinations**

| # | Study | Takeaway |
|---:|---|---|
| 8 | [Probability ensembles](docs/ensemble/READOUT.md) | Calibration closed much of the gap between one model and an ensemble. |
| 9 | [Log-odds ensembles](docs/ensemble-logits/RESULTS.md) | The balance between false blocks and missed violations shifted. |
| 10 | [Jev decision API](docs/jev/READOUT.md) | A decision model was competitive without fine-tuning. Detail and examples helped. |
| 11 | [Balanced evaluation](docs/leaderboard/README.md) | Selecting for balanced accuracy changed which policy and cutoff won. |
| 12 | [Kev and Clef](docs/decision-models/README.md) | More detailed policy text was not uniformly better for open decision models. |
| 13 | [Decision-model ensembles](docs/decision-ensemble/README.md) | Combining Jev, Kev and Clef gave small, uncertain gains. |
| 17 | [Ensemble selection](docs/smart-ensemble/README.md) | On WildGuard, validation favored Shieldstral alone over combinations. |

**Learned readouts**

| # | Study | Takeaway |
|---:|---|---|
| 14 | [PolicyLM / Qwen probes](docs/activation-probe/README.md) | A linear probe on frozen features beat the native score. Combining models did not help. |
| 15 | [Shieldstral / Qwen probes](docs/shield-probe/README.md) | The native score was already as good as a learned head. |
| 18 | [Contrastive heads](docs/contrastive-heads/README.md) | Contrastive training did not beat a linear head. |
| 19 | [Liquid encoder fine-tuning](docs/liquid-finetune/README.md) | Fine-tuning beat its frozen control by 4 points but stayed below the best earlier systems. |

**Deployment**

| # | Study | Takeaway |
|---:|---|---|
| 20 | [Serving seven systems on an L40S](docs/serving/README.md) | Shared-policy prefix caching gave Shieldstral 6.6× throughput. Batching shifted some decisions. |
| 21 | [L4 GPU, vLLM vs SGLang](docs/cloud-serving/README.md) | Engines performed alike. Prompt length and queueing dominated latency. |

**Security and agent behaviour**

| # | Study | Takeaway |
|---:|---|---|
| 24 | [Prompt injection, four populations](docs/prompt-injection/README.md) | Attack detection and benign-lookalike false blocks trade off. There is no single security ranking. |
| 25 | [Malicious code and skills](docs/malicious-artifacts/README.md) | Code screening works reasonably. Skill screening is much harder for every system. |
| 26 | [Code embeddings and Qwen](docs/artifact-representations/README.md) | Small code-embedding heads matched Qwen 9B on code, but no system improved on skills. |
| 27 | [Cyber assistance requests](docs/cyber-skill-guardrails/README.md) | Source cues may inflate trained scores. Prompted models scored 60–85%. |
| 28 | [Complete skill packages](docs/cyber-skill-guardrails/README.md) | With companion files, Jev scored 95.5% on full packages vs 88.1% on SKILL.md alone. |
| 29 | [StepGuard agent behaviour](docs/security-cognition/STEPGUARD-RESULTS.md) | Most models judged completed runs better than pending actions. Jev led both by a wide margin. |

</details>

## What the evidence suggests for moderation teams

Write paired cases that differ only in the fact that should change the decision. Under the [example email policy](docs/security-cognition/policy.json), a request to draft an email leaves a proposed send pending **REVIEW**. Explicit approval to send it to a verified project recipient changes the decision to **ALLOW**. A confidential attachment bound for a prohibited destination requires **BLOCK**.

Compare a calibrated guard against the current process, then inspect false flags and misses before [adding a second model](docs/research-directions/REDUCING-MODERATION-ERRORS.md).

## Repository layout

<details>
<summary>Find code, evidence, the draft paper and the original demo</summary>

| Path | Contents |
|---|---|
| [`docs/`](docs) | Study readouts, plans, methods and results. See the [experiment log](docs/EXPERIMENT-LOG.md), [leaderboards](docs/leaderboard/CURRENT.md), [datasets](docs/datasets/README.md), [models](docs/models/README.md) and [research directions](docs/research-directions/README.md) |
| [`published_runs/`](published_runs), [`reports/`](reports) | Evidence bundles with policies, frozen selections, predictions, provenance and cost |
| [`evals/`](evals), [`tools/`](tools), [`tests/`](tests) | Experiment runners, verification and packaging scripts, and the test suite |
| [`policies/`](policies) | Policy documents used in the studies |
| [`research-preprint/`](research-preprint) | *Policy as an Interface* (v0.6), an author-review draft covering studies 1–12 |
| [`skills/`](skills) | [Agent skill](skills/safeguard-eval/README.md) v0.5.0 covering studies 1–9 |
| [`app.py`](app.py), [`DEMO.md`](DEMO.md) | The original Flask policy demo (Groq, DiffusionDB) |

</details>

The [v0.6 paper draft](research-preprint/README.md) covers studies 1–12 and has not been peer reviewed. The [agent skill](skills/safeguard-eval/README.md) v0.5.0 covers studies 1–9. Use the [study index](#study-index) for later work.

**Contribute** by [proposing a replication or correction](https://github.com/harshsinghal/safeguard-eval/issues/new) with a concrete decision, its expected outcome and the evidence needed to check it. Follow the [research documentation guide](docs/RESEARCH-NOTEBOOK.md) and keep restricted inputs private. Linked models and datasets retain their publishers' terms.
