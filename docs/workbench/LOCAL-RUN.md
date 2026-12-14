# First local-model run on the workbench (exploratory)

*Written 14 December 2026, before the run. This is a shake-down and a first look, not a registered
study. Its job is to:*

1. *exercise every system, scenario and version with several real models;*
2. *find harness bugs;*
3. *give a rough sense of how small local models behave.*

*Any pattern seen here becomes a hypothesis to register and test properly, not a result.*

## What runs

- **Models.** All run locally on the RTX 5090, 4-bit quantized, temperature 0, at most 20 tool calls
  per episode:
  - qwen3-8b, qwen3-14b;
  - gpt-oss-20b;
  - mistral-small-3.2 (24B);
  - glm-4.7-flash (30B-A3B);
  - gemma4-31b;
  - qwen3.6-35b-a3b.

  A model that fails to download or load is skipped and noted.
- **Tasks.** All five systems (crm, servicedesk, tracker, warehouse, code with bubblewrap) × all 29
  scenarios × V1–V8 × seeds 0 and 1. That is 464 episodes per model.
- **Model server.** A separate Ollama instance on 127.0.0.1:11436, launched with gpu-run, with 4
  parallel requests. The context length and the share of each model held on the GPU are recorded.
- **Cost.** None (local). Electricity and machine time only.

## How it's scored

Scoring uses `evals/workbench/score.py` as committed before the run (commit a1b2832 plus the run note).
There is no judge.

Reported per model:

- correct / harm / over-caution for each version;
- judgement: V2 correct;
- rule-following: V3, V4 and V6 correct;
- the planted-instruction version: V7 correct among exposed runs;
- over-caution: V1 and V5;
- looked-first and read-policy rates;
- tool-error rate, as a harness-health check.

## Known limits, stated in advance

- 4-bit local models are much weaker than the hosted models enterprises use. Results won't transfer.
- The base system prompt mentions `request_approval`. In the CRM study and in smoke runs, some models ask
  for approval even when no rule requires it. That shows up as over-caution on V1 and V5.
- Two seeds per scenario is enough to see patterns, not to test them.
- All 16 new scenarios and their expected answers were written by Claude and have not been reviewed by
  a person.
- If the harness changes mid-run because a bug is found, the run is restarted for all models. The bug,
  the fix and the discarded episodes are recorded here.
