# Lead Scoring Agent (demo)

An AI agent that sorts and scores new sales leads so a team contacts the best ones first.
Built with **LangGraph** (Python) and a **Streamlit** front end.

Each lead gets:
- a **category** (Enterprise, SMB, Partner, Individual, Spam / unclear)
- a **score from 1 to 5**
- a **one-line reason** for the score

All leads in this repo are made up.

![Lead Scoring Agent – LangGraph flow](docs/agent-graph.png)

## How it works

The graph exactly as LangGraph compiles it (generated with `GRAPH.get_graph().draw_mermaid()`):

```mermaid
graph LR
    START([start]) --> load[Load]
    load --> dedupe[Duplicate check]
    dedupe --> score[Score]
    score --> validate[Validate]
    validate --> save[Save]
    save --> END([end])
```

| Step | What it does |
|---|---|
| Load | Reads the rows from the import (max 25 per run) |
| Duplicate check | Blocks rows whose email is already in the list, or appears twice in the file |
| Score | Mock rules (default) or Claude / OpenAI via a forced tool call |
| Validate | Checks every result against a schema; retries once, then flags it for a person |
| Save | Saves results and a per-lead log to the database |

### Safeguards
- **Read and write only.** The agent can read the leads it is given and return scores. It has no access to email, CRMs or the internet, so it can't act outside its job.
- **Minimal data to the AI.** In AI mode only company, company size, message and email domain are sent. No names or phone numbers.
- **Structured output.** The model must answer through one tool with a fixed schema (category from a fixed list, integer 1–5, short reason). Anything else is retried once, then flagged.
- **Everything is logged** per lead: input, decision, reason, time.
- **A person decides.** Scores are suggestions; nobody is contacted automatically.

## Scoring modes

| `SCORER_MODE` | What happens | Cost |
|---|---|---|
| `mock` (default) | Simple keyword rules (business email, buying words, referral, company size) | Free |
| `llm` | Claude or OpenAI scores against your written criteria (`SCORING_CRITERIA`) | API usage |

Switching modes changes nothing else in the flow.

## Run it locally

```bash
git clone https://github.com/kalnikos/lead-scoring-agent-demo.git
cd lead-scoring-agent-demo
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env        # optional: only needed for AI mode or a password
streamlit run app.py
```

Command line only (no UI):

```bash
python agent.py
```

## Using the app

Three buttons across the top:

1. **Leads**
   - **Call these next**: the top 3 uncontacted leads as cards, with the signals behind each score and a one-click "Mark contacted".
   - **All leads**: colour-coded scores, filters, and tick boxes. Tick several rows to mark them contacted (or back to "to contact") in one go.
   - Tick **one** lead to see *why* it got its score: the signals (`+2 buying intent`, `+1 80+ staff`…) and the original message with the trigger words highlighted.
2. **Import**: upload a `.csv` or `.xlsx` (needs `name` and `email`; `company`, `company_size`, `message` help scoring), or click **Use sample file** (14 made-up leads with duplicates, a missing email and spam). Press **Run the agent** and watch each node light up as it works, with every lead's score appearing live.
3. **Activity**: the agent graph with the numbers from the last run, then one table of every lead processed, with a progress bar (5/5 = saved, 2/5 = stopped at the duplicate check) and the result. Click a row for its step-by-step log.

Scoring mode, what the agent can and can't do, and "Reset demo data" are under **Settings**.

## Where the data is saved (demo)

The demo keeps everything in one small **SQLite file** on the server (`data/demo.db`, see `storage.py`):

| | |
|---|---|
| Survives page refresh / new tab | Yes |
| Shared between visitors | Yes, everyone sees the same list |
| Resets | Automatically once a day, on "Reset demo data", and whenever the host restarts the app |
| In Git | No, `data/` is ignored |

Tables: `leads` (one row per email, which is unique), `agent_log` (every step for every lead), `meta` (last run, last reset).
The Import page asks visitors to use test data only, because the list is visible to everyone.

## Deploy (Streamlit Community Cloud, free)

1. Go to share.streamlit.io and sign in with GitHub
2. New app → this repo → branch `main` → file `app.py` → Deploy
3. For AI mode or a password, add these under **App settings → Secrets**:

```toml
SCORER_MODE = "llm"
LLM_PROVIDER = "anthropic"
ANTHROPIC_API_KEY = "..."
APP_PASSWORD = "..."
```

Set a monthly spend limit in your AI provider's console before turning AI mode on in a public app.

## Current security status

This is a **demo**. It is fine for made-up leads and **not ready for real customer data**:

| Area | Today |
|---|---|
| Login | None by default. Optional single shared password (`APP_PASSWORD`) |
| Who did what | Not recorded |
| Data | Shared by every visitor, stored unencrypted in a local SQLite file |
| Uploads | Type limited to CSV/XLSX and 25 rows per run; no size or content checks beyond that |
| Abuse limits | None (no rate limiting) |
| AI mode | Off by default; if switched on, anyone with the link can trigger paid API calls |

What it already does right: secrets live outside the code (`.env` / Streamlit Secrets), lead data and logs are kept out of Git, the agent has no access to email, CRMs or the web, and in AI mode only the minimum fields are sent.

## Going to production

The demo is built to show the flow. Before real leads go through it, this needs to change:

### 1. Data storage
- **Replace SQLite with a managed Postgres** (e.g. Supabase, Neon, AWS RDS, Azure Database), in a UK/EU region. `storage.py` is the only file that talks to the database, so this is a contained change.
- **Remove the daily reset** and the "Reset demo data" button.
- Turn on **automatic backups** and test a restore once.
- Keep `leads.email` unique (that is what blocks duplicates) and add indexes on `score` and `contacted`.

### 2. Access and accounts
- Real user accounts instead of the shared demo (details in **Security** below).
- Record **who** marked a lead as contacted, and **when**.
- Separate data per client or team if more than one company uses it, so one team can never see another's leads.

### 3. Security
- **Authentication**: company sign-in (Microsoft Entra ID / Google Workspace, SSO) with MFA; no shared passwords. Sessions time out.
- **Roles**: e.g. *viewer* (see leads), *sales* (mark contacted), *admin* (import, settings, delete data). Check the role on the server for every action, not just by hiding buttons.
- **Audit log**: who imported, viewed, changed or exported what, and when. Kept separately and not editable by normal users.
- **Upload hardening**: file size limit, strict column checks, reject macros and odd encodings, scan uploads, and treat every cell as text.
- **Export safety (CSV injection)**: cells starting with `=`, `+`, `-` or `@` can run as formulas when opened in Excel. Prefix them with `'` on export.
- **Prompt injection**: a lead's message is untrusted text. It is already wrapped as data and the model can only answer through one fixed tool. Keep it that way, never give the agent tools that act (send email, update CRM), and add a check for messages that try to give instructions.
- **Rate limiting and cost caps**: limit runs per user per hour, plus a hard monthly spend limit at the AI provider. Alert on unusual usage.
- **Encryption**: HTTPS only (the host provides it); database encrypted at rest; backups encrypted.
- **Secrets**: keys in the host's secret store or a vault, separate keys for test and production, rotated regularly, never logged.
- **Network**: database not reachable from the public internet; only the app can connect to it.
- **Dependencies**: pin versions, turn on GitHub Dependabot and secret scanning, update monthly.
- **Logs without personal data**: log IDs and decisions, not full messages or contact details.
- **Before go-live**: a short security review or penetration test, and a written incident plan (who to tell, and how fast, if data leaks).

### 4. Personal data (UK GDPR)
- Leads are personal data. Agree the **lawful basis** and a **retention period** with the client (e.g. delete or anonymise unconverted leads after 12 months) and automate it.
- Sign the AI provider's **data processing agreement** and use an account where API data is **not used for training**.
- Keep the current rule of sending the AI **only what it needs** (company, size, message, email domain), never names or phone numbers.
- Logs should not hold more personal data than needed; give them their own retention period.
- Support **deleting one person's data** on request (all tables).

### 5. Hosting
- Move off the free tier to an **always-on host** (Streamlit in Snowflake, Render paid, Azure App Service, AWS, etc.) so there is no sleep and no data wiped on restart.
- Keep API keys in the host's **secret store**, never in code or Git.
- Put the database and app in the **same region**.

### 6. Getting leads in automatically
- Replace manual Excel uploads with a **scheduled or event-driven pull** from where leads arrive (CRM, web form, inbox), read-only.
- Keep the import page for one-off files.
- Optional: alert the team (email / Slack / Teams) when a **5** comes in.

### 7. AI scoring
- Switch `SCORER_MODE=llm` and write the client's real **scoring criteria** into `SCORING_CRITERIA` (or a settings page).
- **Test before trusting it**: score 50–100 past leads whose outcome is known and compare with what actually converted. Adjust the criteria until the ranking matches reality.
- **Cost controls**: monthly spend limit in the provider console, `MAX_ROWS_PER_RUN`, a small/fast model by default.
- Keep the **schema check, single retry and human-review flag** exactly as they are.
- Record the **model name and criteria version** with every score, so changes can be traced.

### 8. Reliability
- **Automated tests** for the duplicate check, the validator and the mock scorer, run on every push (GitHub Actions).
- **Error monitoring** (e.g. Sentry) and an alert if a run fails or the AI provider is down. Leads should still be saved and marked "needs review" in that case.
- Process large imports in the background instead of in the web request.

## Ideas for version 2

- Learn from outcomes: compare scores with which leads actually converted, and suggest better criteria
- Dashboard of lead quality by source and week
- Assign leads to team members
- Two-way CRM sync (write the score back, only after the client approves)
