# Lead Scoring Agent (demo)

An AI agent that sorts and scores new sales leads so a team contacts the best ones first.
Built with **LangGraph** (Python) and a **Streamlit** front end.

Each lead gets:
- a **category** (Enterprise, SMB, Partner, Individual, Spam / unclear)
- a **score from 1 to 5**
- a **one-line reason** for the score

All leads in this repo are made up.

## How it works

```
load → duplicate check → score → validate → save
```

| Step | What it does |
|---|---|
| Load | Reads the rows from the import (max 25 per run) |
| Duplicate check | Blocks rows whose email is already in the list, or appears twice in the file |
| Score | Mock rules (default) or Claude / OpenAI via a forced tool call |
| Validate | Checks every result against a schema; retries once, then flags it for a person |
| Save | Adds results to the list and writes a per-lead log |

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

1. **Leads**: scored list, sorted by score, with filters and a "Contacted" tick box. Download as CSV.
2. **Import**: upload a `.csv` or `.xlsx` (needs at least `name` and `email` columns; `company`, `company_size`, `message` help scoring). Try `sample_import.csv`: 2 of its rows are duplicates and get blocked.
3. **Agent log**: pick a lead to see its steps, reason and full log.

Data lives in your browser session only. Refreshing or "Reset demo data" starts over.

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

## Ideas for version 2

- Real persistence (Postgres) instead of the browser session
- Pull leads straight from the CRM or web form, on a schedule
- Learn from outcomes: compare scores with which leads actually converted
- Per-user accounts and an audit trail of who contacted whom
- Email or Slack alert when a 5 comes in
