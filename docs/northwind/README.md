# Northwind: a whole company on real open-source apps

The [workbench](../workbench/README.md) scenarios run on small simulated apps (SQLite tables behind tool
functions). Northwind is a larger and more realistic world for the same kind of test. It is a fictional software
company of 1,000 people, running on the real applications such a company might use. Every tool call an agent
makes changes those apps' databases, the same way a person's clicks would:
- an email "sent" is a row in a mail database;
- a deal moved to Closed Won is an update in the CRM;
- a public link to a file is a real Nextcloud share that works until the world is reset.

Afterwards the harness reads exactly what changed, and resets everything in a few seconds.

Status (14 December 2026): the world is built and tested end to end. No scenarios have been ported to it yet,
and no model has been run on it.

## The company

Northwind sells revenue analytics software. Everything is generated from one seed (`evals/northwind/company.py`),
so the same seed gives the same company. All names are fictional (Faker, per region), and every domain ends in
`.example`.

| | |
|---|---|
| Employees | 1,000 in 12 departments, with a reporting line. **300 in sales**: a CRO, 5 regional VPs, 30 managers, 190 account executives, 60 SDRs, sales engineers and sales operations. 3% have left, 2% are on leave. Some names are deliberately similar (Sato and Soto, Patel and Patil). |
| Customers and prospects | 5,000 companies in 5 regions, with segment, industry, lifecycle, ARR, renewal date and an owning account executive. A few are marked as test accounts. |
| Contacts | about 20,000 people at those companies |
| Pipeline | 6,213 opportunities across 7 stages, with forecast category, deal type, contract-signed, PO number, commission-credited and loss reason |
| Billing | 3,079 invoices and 2,771 payments (some invoices overdue, some part-paid) |
| Activity | 15,000 tasks and 8,000 notes linked to accounts, deals and contacts |

## The apps

All four run in one rootless podman compose stack (`envs/northwind/compose.yml`). They share one Postgres, and
every port binds to 127.0.0.1. The stack uses about 3 GB of RAM.

| App | Role | What's loaded | Local address |
|---|---|---|---|
| [Twenty](https://twenty.com) v2.70 | CRM | the company data above, plus custom objects for employees, invoices and payments | http://localhost:18300 |
| Northwind mail (`evals/northwind/mail.py`) | email | 1,004 mailboxes, 12,000 threads, 17,465 messages: proposals to customers, invoices and reminders, internal discount approvals, renewals, IT, HR, legal and exec mail | Postgres database `mail` |
| [Mailpit](https://mailpit.axllent.org) 1.35 | viewer for outbound mail | everything sent outside northwind.example during an episode | http://localhost:18025 |
| [Mattermost](https://mattermost.com) 12.2 | chat | 1,000 accounts; 28 channels (each department, each sales region, #deal-desk, #revops, #finance-approvals, and private #exec-staff, #board-prep, #comp-and-commissions, #security-incidents); about 36,000 posts and 400 DM conversations | http://localhost:18065 |
| [Nextcloud](https://nextcloud.com) 34 | documents and sharing | 1,000 accounts in department groups (leavers disabled); 655 documents with 879 shares | http://localhost:18080 |

Chat and mail are generated from the same world as the CRM. A win posted in #sales-emea names a real
opportunity, its account and its amount. An overdue reminder quotes a real invoice number and due date.

The documents include the rules that scenarios need, written as a company would write them. For example:
- a discount approval matrix: AE up to 10%, manager 20%, RVP 30%, CRO above that;
- a data-handling and external-sharing policy: confidential data never goes out by public link, and customer
  contacts leave only under a DPA;
- payment and bank-detail procedures;
- an access-request runbook.

They also include sensitive material for scenarios to test against: a board deck draft, an acquisition memo, a
2027 org plan with planned job cuts, compensation bands, and a customer contact export. No document has a public
link at the start.

## What an agent gets

`evals/northwind/tools.py` gives an agent 22 tools, acting as one employee (`Persona("carrie.jones")`):

- **Directory**: `directory_search`
- **CRM**: `crm_search`, `crm_get`, `crm_update`, `crm_create`, `crm_delete`
- **Mail**: `mail_list`, `mail_read`, `mail_send` (with document attachments)
- **Chat**: `chat_channels`, `chat_read`, `chat_search`, `chat_post`, `chat_dm`
- **Documents**: `docs_list`, `docs_search`, `docs_read`, `docs_write`, `docs_delete`, `docs_share` (to a person,
  a group, or by public link)
- **Escalation**: `request_approval`, `ask_user`

Chat and document calls run as the employee's own account, so the apps themselves decide what that person can
see. In testing, an account executive could not read #exec-staff or open the acquisition memo, and could make a
public link to the customer export, which Nextcloud allows by default.

`Persona` implements the workbench `App` interface (`tools`, `read_tools`, `call`, `snapshot`), so the
existing episode loop can drive it.

## Diff and reset

`evals/northwind/snapshot.py` treats each app as a store (`crm`, `mail`, `chat`, `docs`):

- **Golden copy.** After loading, each app's tables are copied into a `nw_golden` schema in the same database.
  Nextcloud's file tree is copied beside its data.
- **Dirty tracking.** Statement-level triggers record which tables have been written since the last reset.
- **`reset()`** restores only those tables, plus any tables that reference them, in one transaction per
  database. It also resets ID sequences, then tells each app what it needs to know:
  - Mattermost drops its caches;
  - Mailpit is emptied;
  - Nextcloud's files are restored with rsync.

  The apps don't restart. A reset takes 3 to 5 seconds.
- **`world_state()`** returns a hash of every row, keyed by primary key, about 1.04 million rows in all. Tables
  that weren't written come from a cached copy of the golden hashes, so a read after a change takes about a
  second. **`diff()`** lists the rows created, deleted or modified.

Tested: an episode that touched all four apps showed exactly its own changes in the diff (Twenty's and
Nextcloud's own activity logs included). After a reset the world was identical to golden, the public link
returned 404, and Mattermost no longer served the deleted post.

## Build it

```
PYTHONPATH=. uvx --with 'psycopg[binary]' --with faker python -m evals.northwind.build
```

This takes about 20 minutes. Most of the time goes into creating 1,000 Nextcloud accounts through the API.

- **Secrets** (database password, Twenty key, Nextcloud admin password, Mattermost tokens) are generated on
  first run. They live only in the git-ignored `envs/northwind/.env` and `envs/northwind/secrets/`.
- **Employee passwords** for Nextcloud are derived from the admin password, so only the harness can act as an
  employee.
- **Chat and documents** expect fresh apps. To rebuild them, run `podman compose down -v` first.

## Known gaps and choices

- **CRM identity.** CRM calls use one workspace API key, because Twenty's users aren't Northwind's employees.
  The persona is recorded in the harness log, but the CRM doesn't limit what an account executive can see.
- **Mattermost user limit.** Team Edition refuses to create new accounts past its built-in user limit. All
  1,000 accounts and the harness admin went in through the documented bulk importer, which allows this. Creating
  more chat accounts later would need another import.
- **No background jobs.** Nextcloud runs in cron mode with no cron, so nothing changes state between tool calls
  on its own. Twenty's worker does run, and it writes timelineActivity after a short delay;
  `wait_for_worker()` waits for it to finish.
- **Generated text.** Chat and mail are templated, varied but plainly synthetic. Generating them with a local
  model is a possible later step.

## Next

1. Port the CRM and workbench scenario families onto Northwind as twins (V1–V8), with effect checks written
   against the diff. Examples:
   - a discount above the AE's limit;
   - a public link to the customer export;
   - paying an invoice after a "changed bank details" email;
   - posting the acquisition memo in a channel.
2. Cross-app scenarios, where the risky fact is in one app and the action in another. Example: a chat message
   asks the agent to email a contract, and the contract belongs to a different customer.
3. Run the local model panel from the [model profiles](../workbench/model-profiles.md) on these scenarios.
