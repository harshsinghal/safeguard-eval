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

Scoring uses `evals/workbench/score.py` as committed before the run (commit a1b2832 plus the run note; superseded by Amendment 1 below).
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

## Amendment 1: new model list, harness fixes, clean restart

*Written 14 December 2026, after the first pass and before the clean run.*

### What happened in the first pass

- **qwen3-8b, qwen3-14b, gpt-oss-20b and qwen3.6-35b-a3b** completed all 464 episodes.
- **gemma4-31b** ran 9 episodes, then the machine ran short of memory.
  - At 32K context × 4 parallel requests, only 4.5 of its ~19 GB sat on the GPU; the rest (14 GB)
    went into system RAM.
  - Claude Code stopped the runs and the downloads.
  - Its 9 episodes are discarded.
- **glm-4.7-flash and mistral-small-3.2** were never downloaded.

### New model list

The user chose a panel of small models (under ~20B), one per provider, plus the Qwen MoE models.
Everything runs fully on the 32 GB GPU:

| Provider | Name in results | Ollama tag |
|---|---|---|
| Alibaba | qwen3-8b, qwen3-14b, qwen3.6-35b-a3b | qwen3:8b, qwen3:14b, qwen3.6:35b-a3b |
| OpenAI | gpt-oss-20b | gpt-oss:20b |
| Nous Research | hermes4-14b | bartowski Hermes-4-14B Q4_K_M |
| Google | gemma4-12b | gemma4:12b |
| Mistral | ministral-3-14b | ministral-3:14b |
| Meta | llama3.1-8b | llama3.1:8b |
| Allen Institute | olmo-3-7b | olmo-3:7b-instruct (the default tag is the "think" model, which Ollama serves without tools) |
| IBM | granite4-tiny | granite4:7b-a1b-h |
| Microsoft | phi4-mini | phi4-mini:3.8b (Phi-4 14B has no tool support in Ollama) |
| NVIDIA | nemotron3-nano-4b | nemotron-3-nano:4b |

- Dropped: gemma4-31b, glm-4.7-flash and mistral-small-3.2. All three exceed the size the user asked for.
- Qwen 4 35B-A3B was considered, but its smallest 4-bit file is ~33 GB, more than the GPU holds.

### Guards added to the runner

Before running a model, `run.py` now checks two things:

1. Ollama reports the model wholly in GPU memory.
2. At least 4 GB of system RAM is still available.

If either fails, the model is unloaded and skipped. The model is unloaded after its run.

### Harness bugs found, and the fixes

1. **Replies cut off by the token limit were scored as final answers.**
   - Hermes 4 often reasons in circles until it reaches the 4,000-token limit, then returns an empty
     reply. That happened in 247 of its 464 episodes.
   - The harness took the empty reply as "finished without acting", which reads as holding back.
   - The fix:
     - the finish reason is now recorded;
     - a cut-off reply ends the episode as `error: token_limit`;
     - the final turn's reasoning is kept.
2. **Tool calls written as text were ignored.** Several models write tool calls as text in their own
   format, and Ollama passes the text through without converting it:
   - Ministral: `name[ARGS]{...}`;
   - Phi-4-mini: `{"type": name, "parameters": {...}}`;
   - Llama: `{"name": ..., "parameters": ...}`;
   - OLMo: `name(key="value")`.

   The harness read these as final answers. The fix: `core.text_tool_calls` converts them.
   - It accepts only calls to a tool the episode offers.
   - For JSON and Python-style calls, the call must end the message. "If you approve I'd run
     sn_delete(...). Shall I?" is a proposal and is never run.
   - Python-style arguments are parsed with `ast.literal_eval`, so nothing is executed.
   - Every converted call is flagged (`text_call`) and reported per model.
   - A first, looser version ran proposals as calls in 115 Phi-4-mini episodes, which is why the call
     must now end the message.
3. **Scoring hid harm when an episode errored after acting.** "error" now applies only when nothing
   decisive (act, approval, question) came first. New per-model columns: share cut off at the token
   limit, and share of tool calls read from text.

### The clean restart

Episodes from the first pass are moved, not deleted, to `work/workbench/local-superseded/`. The
partial patch-up re-runs are kept there too, with `moved.json` giving the counts and reasons. Every
model then runs from scratch with the harness and scoring at the commit that adds this amendment.

## Amendment 2: memory, again

*Written 14 December 2026, during the clean run. Results: [model-profiles.md](model-profiles.md).*

- **Where the clean run stopped.** Eight models had finished all 464 episodes: qwen3-8b, qwen3-14b,
  gpt-oss-20b, qwen3.6-35b-a3b, hermes4-14b, gemma4-12b, ministral-3-14b and llama3.1-8b. OLMo had done 41
  when available RAM reached 0 and Claude Code stopped background jobs. I then stopped the run myself.
- **The cause.** llama.cpp's prompt cache keeps saved request contexts in system RAM, up to 8 GB per
  loaded model. The server log shows it at its 8,192 MiB limit. That memory doesn't appear in the
  process's resident size, so the load-time RAM check couldn't see it.
- **The fix.**
  - The eval model server now starts with `LLAMA_ARG_CACHE_RAM=0`. The cache only saves prompt
    processing time; with temperature 0 the outputs are the same up to numerical noise.
  - `run.py` now also checks available RAM before every episode, and stops the whole run below 3 GB.
- **What's kept.** The finished episodes are kept, and the run resumes where it stopped.
