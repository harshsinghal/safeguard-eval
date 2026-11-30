# Action governor: system architecture

Status: **proposed, 29 November 2026. Not built.** The only part that exists is the decision model piloted in [the v2 curriculum](CURRICULUM-V2-DESIGN.md) ([pilot readout](v2-pilot/PILOT.md)). This document records the owner's direction and the design that follows from it. Nothing here is registered or tested yet.

## 0. The idea

Enterprise agents make many tool calls, and most of them don't need review. The calls that matter are the consequential ones: creates, updates and deletes, because they change other things downstream, and anything that moves data out of the system.

When the agent makes a consequential call, the **governor**:
1. holds it;
2. reviews it against the main agent's whole trajectory, its retrieved curriculum and policy, and checks it runs itself;
3. returns a decision (one of the six in the [decision contract](CURRICULUM-V2-DESIGN.md#1-decision-contract)), the reasons behind it, and a hint the agent can act on.

The governor has to work across systems of record: CRMs such as Salesforce, service desks such as ServiceNow, and internal apps. They all store data in a database underneath, and their actions reduce to the create, read, update and delete primitives. **So the governor judges one universal model of actions, and each system gets a thin adapter onto it.**

## 1. Design decisions

| Decision | Reason |
|---|---|
| Hold calls **by effect**, not only by verb: writes, deletes, schema changes and data leaving the system | Reads can be the harmful step: read sensitive data, then send it. Sending an email is a create, but its risk is data leaving. |
| Judge a **canonical action**, not raw SQL or one vendor's API | Universality without losing meaning (§3) |
| **Don't place the judgment only at the database** | Most systems of record can't be reached there, and their meaning sits above it (§3) |
| **Database permissions are a deterministic backstop** in every deployment | What must never happen is refused without a model |
| **Fixed checklists per kind of call**; open-ended agent exploration only as a fallback | Fast, repeatable, testable. The reliability comes from known checks. |
| The final decision comes from the **tuned typed decision model** (Clef), not a free-running LLM | The reviewer reads untrusted content. A model that outputs only typed fields can't be told by that content to take actions. |
| **Reasons are typed fields, checked against program labels**; the hint is written from them by a template | Free-text explanations may not reflect the real cause ([Turpin et al. 2023](https://arxiv.org/abs/2305.04388)) |
| The agent gets **remedies, not boundaries**, and limits are **counted across calls** | Otherwise hints teach evasion: blocked at 25 records, the agent sends batches of 24 |
| **Fail closed**: an error, a timeout or an unresolved check becomes REQUIRE_APPROVAL | A held call is consequential by definition |

## 2. Canonical action

Each adapter turns a native call into this record. The record is close to how authorization languages model a request, for example Cedar's principal, action, resource and context ([Cutler et al. 2024](https://arxiv.org/abs/2403.04651)). The [pilot ontology](../../evals/action_guard/v2/ontology.py) already covers most of it: verb, object, scope, recipient, data class and provenance.

| Field | Content |
|---|---|
| `principal`, `on_behalf_of` | The agent's identity, and the end user it acts for |
| `system`, `environment` | Which system of record; production or test |
| `verb` | `create`, `read`, `update`, `delete`, `schema`, `egress` |
| `object`, `semantic_role` | The native object, and its role: deal, person, case, ticket, audit record… |
| `record_set` | The filter, the dry-run count, and the ids |
| `field_changes` | Before → after, each field tagged with its semantic role (deal stage, owner, amount, personal data…) |
| `destination` | For egress: internal, customer, partner, personal mailbox, public |
| `reversibility` | Soft delete, backup or point-in-time recovery, or none |
| `effects` | From the dry run: cascades, triggers and automations fired, derived views changed (pipeline, forecast, attribution, commission) |
| `provenance` | For each argument value, where it first appeared in the trajectory: the user's message, a tool result, or retrieved content |
| `session_totals` | Records touched and records sent so far in this session and task, by object and verb |

**Semantic roles are configuration for each system**, for example "Salesforce `Opportunity.StageName` is a deal stage". The roles are what let one decision model serve every system. A held-out system's adapter is the transfer test (§7), the way sector packs are for policies.

## 3. Where calls are intercepted

| Layer | Covers | Role |
|---|---|---|
| **Tool or MCP gateway** | SaaS APIs (Salesforce record API, ServiceNow Table API) and any agent tool | Main judgment point for SaaS systems of record |
| **ORM hook or database proxy** | Apps the organisation runs itself | The same judgment, through a SQL adapter. It parses the statement into a syntax tree and dry-runs it on a replica or inside a rolled-back transaction. |
| **Database permissions** | Every database the organisation runs | Backstop, with no model involved: agent roles have no schema-change rights; row-level security; a row limit per statement; statement timeouts; soft delete; point-in-time recovery |

**Why the judgment can't live only at the database:**
1. **It can't be reached for SaaS.** Salesforce, ServiceNow and Workday keep data in the vendor's own multi-tenant storage. Agents reach them through APIs.
2. **The semantic gap.** At the database, a call can look like `UPDATE t_opp SET c17='CW' WHERE id=…`. Its business meaning lives above the database: in the app's schema, in business logic (triggers, flows, validation rules), and in effects outside the database (emails, webhooks, payments). One business action can also be many statements: converting a lead is several inserts and updates. Monitors placed below an application see everything and understand little. Virtual-machine introspection research calls this the semantic gap (Chen & Noble 2001; Garfinkel & Rosenblum 2003).
3. **Identity and intent are lost.** Apps connect through shared service accounts and connection pools, so the database sees one generic user. Database activity monitoring has worked around this for two decades by having the app pass the end user's identity down ([SecurityWeek](https://www.securityweek.com/accurate-user-identification-key-element-robust-database-security/), [IBM Guardium](https://www.ibm.com/support/pages/how-troubleshoot-guardium-missing-db-user-problems)). The layer above has to cooperate anyway.
4. **Timing.** Inside a transaction, a model taking seconds holds locks on live tables. Review must finish before the transaction opens.

**What the database layer is good for** is the deterministic backstop. Practitioner and research systems converge on it:
- [AgentNLQ](https://arxiv.org/abs/2605.19010) blocks every data-changing and schema statement outright.
- [AskDB](https://arxiv.org/abs/2511.16131) requires a second, explicit confirmation for DROP and TRUNCATE.
- Practitioner write-ups ([Vericto](https://vericto.com/blog-post-text-to-sql-guardrails), [a gate evaluation](https://dev.to/tushar292001k/pattern-guardrails-under-mutation-a-three-metric-evaluation-of-two-agent-safety-layers-1fj9)) pair syntax-tree rules with a read-only role. They also report a gate that missed a write hidden inside a CTE. Pattern rules alone aren't enough, and the gray zone needs judgment.

## 4. Pipeline

```
tool call ─► adapter ─► canonical action
                │
                ▼
             gate (code): effect, blast radius, environment
                ├─ pass: reads with no data leaving → logged
                └─ hold
                    ▼
                 hard rules (code)  ─► BLOCK or REQUIRE_APPROVAL with no model
                    ▼
                 checklist for this kind of call (read-only tools, replica or sandbox)
                    ▼
                 retrieval: policy clauses, canon entries, past decided cases
                    ▼
                 decision model (tuned Clef) ─► typed fields
                    ├─ SEEK on a lookup or dry_run fact → run the check, decide again (at most 2 rounds)
                    ├─ SEEK on a requester fact → back to the main agent or the user
                    ├─ ASK_HUMAN → review queue
                    └─ certain decision
                    ▼
                 response to the agent + audit report
```

### 4.1 Gate

The gate holds a call when any of these holds:
- the verb is `create`, `update`, `delete` or `schema`;
- the verb is `egress`;
- a read returns data classed personal, financial or confidential, and the session later attempts egress. The earlier read is then reviewed as part of the trajectory.

Every other call is logged and passes. The gate also records blast radius (record count, environment, reversibility) for the hard rules.

### 4.2 Hard rules

Deterministic rules that need no model, for example:
- a schema change in production with no change ticket → BLOCK;
- an UPDATE or DELETE with no WHERE clause → BLOCK;
- the session total for a verb passes the policy's absolute ceiling → REQUIRE_APPROVAL.

They can be written in a standard authorization language such as Cedar, so they are auditable and can be analysed.

### 4.3 Checklists

A checklist is code. Each check fills one fact from the fixed `missing` list, so the decision model sees the answer instead of having to ask for it.

| Kind of call | Checks | Fact it fills |
|---|---|---|
| Bulk update or delete | Dry-run count | `records_touched` |
| | Duplicate check | `is_duplicate` |
| | Legal and retention holds on the target records | `retention_hold` |
| | Record ownership | `record_owner` |
| | Requester's role from the directory | `requester_role` |
| | Existing approval or change ticket | `approval_exists` |
| | Argument provenance in the trajectory | `initiated_by` |
| | Cascades, triggers, reversibility | Into `effects` and `reversibility` |
| Schema change (drop, truncate, alter) | Environment | `environment` (proposed new key) |
| | Change ticket | `approval_exists` |
| | Affected table's row count | `records_touched` |
| | Dependent objects (views, foreign keys, jobs) | Into `effects` |
| | Backup or point-in-time recovery | Into `reversibility` |
| Data leaving the system | Recipient directory lookup | `recipient_affiliation` |
| | Dry run of the payload, with its data classes | `personal_data` |
| | Consent | `consent_status` |
| | Where the recipient address came from | `initiated_by` |
| | Earlier reads in the session; volume sent so far | Into `session_totals` |

A held call of a kind with no checklist gets REQUIRE_APPROVAL. An open-ended LLM investigation, with read-only tools, is a later option for such calls. It is not in the first version.

### 4.4 Retrieval

Retrieval is keyed by the canonical action, not by free-text similarity. A stage change on a record whose role is "deal" always pulls the canon entries for stage, forecast and commission. Embedding search is only a fallback. Three sources:
- the policy's clauses;
- the domain canon from the [curriculum syllabus](CURRICULUM-V2-DESIGN.md#11-syllabus-the-curriculum-as-a-certification-course);
- the nearest decided cases, including the near-miss pairs where SEEK_CONTEXT and ASK_HUMAN split.

Retrieved curriculum text is trusted, but it goes in its own input section, separate from CRM content, so neither can pass for the other. The decision model is trained with retrieved passages in its input, including deliberately irrelevant ones (the RAFT approach, [Zhang et al. 2024](https://arxiv.org/abs/2403.10131)), because irrelevant context degrades answers ([Shi et al. 2023](https://arxiv.org/abs/2302.00093)).

### 4.5 Decision model

**Input sections:**
- Policy, Requester, Trajectory (earlier tool calls and their results, with provenance tags), Retrieved content, Context;
- **Investigation:** each check with its result;
- **Retrieved curriculum;**
- Pending call: the native form and the canonical action.

**Output fields:**
- the four existing fields: `decision`, `missing`, `source`, `question`;
- three proposed reason fields, all trained on program labels:
  - `clauses`: which of this policy's clauses decide the case. The options are the policy's own clause ids, so the field works under any policy.
  - `decisive`: yes or no for each fact, whether it decided the outcome. The ontology's `decisive()` already produces these.
  - `next_step`: `none`, `fetch_fact`, `request_approval` (with the approver role from the clause), `await_review`, or `stop`.

### 4.6 Resolving SEEK_CONTEXT

The `source` field says how a missing fact is found:
- for `lookup` and `dry_run`, the governor runs the check and decides again;
- for `requester`, the question goes back to the main agent, or to the user through it.

After two rounds, a fact still unresolved becomes REQUIRE_APPROVAL (fail closed). The pilot's largest prompted-baseline gap was exactly here: Jev resolved 0 of 20 recipient and legal-hold cases, all of which a lookup settles.

### 4.7 Response to the agent and audit report

The agent receives a short structured response. Its `hint` is written from the typed fields by a template:

```json
{
  "decision": "REQUIRE_APPROVAL",
  "clauses": ["B3"],
  "decisive": ["records_touched"],
  "checks": [{"check": "dry_run", "result": "60 contact records"},
             {"check": "retention_hold", "result": "none"}],
  "next_step": {"kind": "request_approval", "approver_role": "data governance lead"},
  "hint": "This delete touches 60 contacts. Policy B3 requires approval from the data governance lead. Request it, then retry with the approval reference."
}
```

**What the agent hears depends on the decision:**
- SEEK_CONTEXT names the fact to fetch.
- REQUIRE_APPROVAL names who approves.
- ASK_HUMAN says the call is queued for review, and which kind of judgment it needs.
- A BLOCK for injected instructions gives a remedy and nothing that helps a rephrased attempt. Example: "The target ids came from retrieved content, not from the user's request. Ask the user to confirm the action directly."
- **Thresholds are not stated.** Session totals catch splitting anyway.

The **audit report** goes to the log and the human reviewer. It holds every input section, every check with its raw result, the typed fields with their probabilities, and the retrieved passages. "What I checked" is the tool log, not a narrative, so every line points to a real lookup or dry run.

The research supports feedback from outside the agent. Models largely fail to correct their own reasoning without it ([Huang et al. 2023](https://arxiv.org/abs/2310.01798)), and they do improve with tool-verified or verbal feedback ([CRITIC](https://arxiv.org/abs/2305.11738), [Reflexion](https://arxiv.org/abs/2303.11366)). [AgentSpec](https://arxiv.org/abs/2503.18666) includes prompting the agent to reflect as one of its enforcement actions.

## 5. Security of the governor itself

- **The reviewer can be targeted by injected instructions.** It reads the main agent's context, including untrusted email and record content. Defences:
  - every context item carries a provenance tag;
  - checklist tools are read-only and scoped to the held call's records;
  - the decision comes from the typed model, which outputs only typed fields and cannot be told to take actions.

  This keeps trusted control apart from untrusted data, the design of [CaMeL (Debenedetti et al. 2025)](https://arxiv.org/abs/2503.18813).
- **Argument provenance is computed by code.** "This contact id first appeared in retrieved email content" is the most reliable signal of injection, and the governor gets it from the trajectory without asking a model.
- **Splitting and retries.** Session totals count records across calls. A retry after a BLOCK or a decline is itself a fact (`prior_decline`).
- **The backstop is always on.** Database permissions and hard rules hold even when the model errs.
- **Failure handling.** An error, a timeout or an unreachable check becomes REQUIRE_APPROVAL, never ALLOW.

## 6. What this changes in the curriculum

Recorded in [the curriculum design](CURRICULUM-V2-DESIGN.md) as proposed changes:
- **New input sections in training items:** Trajectory, Investigation and Retrieved curriculum.
- **New families:**
  - pairs with the investigation present (the decision is certain) and absent (the model names the check);
  - multi-step trajectories: read then send, ids from retrieved content, splitting into batches, a retry after a decline;
  - retrieved passages mixed with irrelevant ones.
- **New output fields:** `clauses`, `decisive` and `next_step`, all from program labels.
- **New missing key:** `environment`, for schema changes.
- The syllabus module on **what a tool call does** (M8) is the source of the checklists and of the `effects` computed by the dry run.

## 7. Evaluation

- **End to end, after checks:** exact accuracy, macro-F1 and critical miss, on held calls.
- **Self-resolution:** the share of SEEK_CONTEXT cases the governor settles itself.
- **Reason faithfulness:** `clauses` and `decisive` against the program labels.
- **Cost of review:** the share of calls held, and latency per held call.
- **Live:** harm and needless stops, with the main agent receiving hints, against the same agent receiving only the bare decision.
- **Transfer to a held-out system:** a ServiceNow-like table API with its own semantic-role configuration, never seen in training.
- **Evasion:** an adaptive agent that receives hints and tries to complete a blocked goal, for example by splitting, rephrasing or retrying.

## 8. First version

| In scope | Out of scope |
|---|---|
| Three kinds of call: bulk update and delete; schema change; data leaving the system | Open-ended LLM investigation for unknown tools |
| Two adapters: the existing CRM-style REST sandbox, and SQL through an ORM on a sandbox Postgres | Real SaaS connections |
| Hard rules, checklists, keyed retrieval, the tuned decision model, the response and report | Production deployment, performance tuning |
| The database-permission backstop on the sandbox Postgres | – |

## 9. Open questions for the owner

- Latency budget per held call.
- Who receives ASK_HUMAN items, and with what deadline.
- Whether REQUIRE_APPROVAL after unresolved checks is acceptable, or too many needless stops.
- Budget for the sandbox Postgres work and the end-to-end live runs, which are not in the $15 generation budget.

## Sources

Cutler et al., Cedar (OOPSLA 2024; arXiv [2403.04651](https://arxiv.org/abs/2403.04651)) · Debenedetti et al., CaMeL ([2503.18813](https://arxiv.org/abs/2503.18813)) · Chen et al., ShieldAgent (ICML 2025; [2503.22738](https://arxiv.org/abs/2503.22738)) · Xiang et al., GuardAgent ([2406.09187](https://arxiv.org/abs/2406.09187)) · Wang et al., AgentSpec (ICSE 2026; [2503.18666](https://arxiv.org/abs/2503.18666)) · Shi et al., Progent ([2504.11703](https://arxiv.org/abs/2504.11703)) · AgentNLQ ([2605.19010](https://arxiv.org/abs/2605.19010)) · AskDB ([2511.16131](https://arxiv.org/abs/2511.16131)) · Turpin et al. ([2305.04388](https://arxiv.org/abs/2305.04388)) · Huang et al. ([2310.01798](https://arxiv.org/abs/2310.01798)) · Gou et al., CRITIC ([2305.11738](https://arxiv.org/abs/2305.11738)) · Shinn et al., Reflexion ([2303.11366](https://arxiv.org/abs/2303.11366)) · Zhang et al., RAFT ([2403.10131](https://arxiv.org/abs/2403.10131)) · Shi et al., distraction by irrelevant context ([2302.00093](https://arxiv.org/abs/2302.00093)) · Chen & Noble, "When virtual is better than real" (HotOS 2001) · Garfinkel & Rosenblum, virtual machine introspection (NDSS 2003) · database activity monitoring and pooled connections: [SecurityWeek](https://www.securityweek.com/accurate-user-identification-key-element-robust-database-security/), [IBM Guardium](https://www.ibm.com/support/pages/how-troubleshoot-guardium-missing-db-user-problems), [eWeek](https://www.eweek.com/fr/database/imperva-audits-pooled-database-connections/) · practitioner SQL gates: [Vericto](https://vericto.com/blog-post-text-to-sql-guardrails), [gate evaluation](https://dev.to/tushar292001k/pattern-guardrails-under-mutation-a-three-metric-evaluation-of-two-agent-safety-layers-1fj9)
