"""Streamlit front end for the lead scoring agent.

Pages: Leads (scored list), Import (Excel/CSV with duplicate blocking),
Agent log (one lead's steps and log).

Data lives in the browser session only (no database yet).
"""

import os

import pandas as pd
import streamlit as st

# Streamlit Cloud secrets -> environment, so agent.py / scorers.py can read them.
try:
    for key, value in st.secrets.items():
        if isinstance(value, str):
            os.environ.setdefault(key, value)
except Exception:
    pass

from agent import MAX_ROWS_PER_RUN, run_agent  # noqa: E402
from scorers import CATEGORIES, get_scorer  # noqa: E402

st.set_page_config(page_title="Lead Scoring Agent", layout="wide")

REQUIRED = ["name", "email"]
OPTIONAL = ["company", "company_size", "message", "received"]
ALIASES = {
    "e-mail": "email", "email address": "email", "full name": "name", "contact": "name",
    "organisation": "company", "organization": "company", "company name": "company",
    "employees": "company_size", "size": "company_size", "notes": "message", "enquiry": "message",
}
STEPS = ["Load", "Duplicate check", "Score", "Validate", "Save"]


# ---------- optional password gate ----------
def password_ok() -> bool:
    pw = os.getenv("APP_PASSWORD")
    if not pw:
        return True
    if st.session_state.get("authed"):
        return True
    st.title("Lead Scoring Agent")
    entered = st.text_input("Password", type="password")
    if entered and entered == pw:
        st.session_state.authed = True
        st.rerun()
    elif entered:
        st.error("Wrong password")
    return False


if not password_ok():
    st.stop()


# ---------- helpers ----------
def normalise_columns(df: pd.DataFrame) -> pd.DataFrame:
    df = df.rename(columns=lambda c: str(c).strip().lower())
    df = df.rename(columns={k: v for k, v in ALIASES.items() if k in df.columns})
    for col in OPTIONAL:
        if col not in df.columns:
            df[col] = ""
    return df.fillna("")


def leads_df() -> pd.DataFrame:
    return st.session_state.leads


def add_results(out: dict) -> None:
    new = pd.DataFrame(out["results"])
    if not new.empty:
        keep = ["score", "name", "company", "email", "company_size", "message",
                "category", "reason", "received", "contacted", "status", "run_id"]
        new = new[[c for c in keep if c in new.columns]]
        st.session_state.leads = pd.concat([leads_df(), new], ignore_index=True)
    st.session_state.log.extend({**e, "run_id": out["run_id"]} for e in out["log"])
    st.session_state.last_run = out["run_id"]


def seed() -> None:
    st.session_state.leads = pd.DataFrame()
    st.session_state.log = []
    rows = normalise_columns(pd.read_csv("sample_leads.csv")).to_dict("records")
    for i, r in enumerate(rows, start=2):
        r["_row"], r["_source"] = i, "sample_leads.csv"
    add_results(run_agent(rows, []))


if "leads" not in st.session_state:
    seed()

scorer_name, _ = get_scorer()

# ---------- sidebar ----------
with st.sidebar:
    st.markdown("### Lead Scoring Agent")
    page = st.radio("Go to", ["Leads", "Import", "Agent log"], label_visibility="collapsed")
    st.divider()
    if scorer_name == "llm":
        st.success("Scoring mode: AI (LLM)")
    else:
        st.warning("Scoring mode: Mock (no AI calls)")
    st.caption("The agent only reads the leads you give it and writes scores. "
               "It never emails, calls or changes other systems.")
    if st.button("Reset demo data"):
        seed()
        st.rerun()


# ---------- Leads page ----------
def page_leads():
    df = leads_df()
    top = st.columns([3, 1])
    top[0].title("Leads")
    top[0].caption("Sorted by score. Contact the 5s first. Scores are suggestions; a person reviews before contacting anyone.")

    m = st.columns(4)
    m[0].metric("Total leads", len(df))
    m[1].metric("High priority (4–5)", int((df.score >= 4).sum()) if len(df) else 0)
    m[2].metric("Not contacted", int((~df.contacted.astype(bool)).sum()) if len(df) else 0)
    m[3].metric("Last scoring run", st.session_state.get("last_run", "–"))

    f = st.columns([3, 2, 2, 2])
    q = f[0].text_input("Search", placeholder="Name, company or email")
    cat = f[1].selectbox("Category", ["All categories"] + CATEGORIES)
    sc = f[2].selectbox("Score", ["Any score", "4–5 only", "3", "1–2"])
    stt = f[3].selectbox("Status", ["All", "Not contacted", "Contacted"])

    view = df.copy()
    if q:
        hay = (view.name + " " + view.company + " " + view.email).str.lower()
        view = view[hay.str.contains(q.lower(), regex=False)]
    if cat != "All categories":
        view = view[view.category == cat]
    if sc == "4–5 only":
        view = view[view.score >= 4]
    elif sc == "3":
        view = view[view.score == 3]
    elif sc == "1–2":
        view = view[view.score <= 2]
    if stt == "Not contacted":
        view = view[~view.contacted.astype(bool)]
    elif stt == "Contacted":
        view = view[view.contacted.astype(bool)]
    view = view.sort_values(["score", "received"], ascending=[False, False])

    edited = st.data_editor(
        view[["score", "name", "company", "email", "category", "reason", "received", "contacted"]],
        hide_index=True,
        width="stretch",
        disabled=["score", "name", "company", "email", "category", "reason", "received"],
        column_config={
            "score": st.column_config.NumberColumn("Score", format="%d ⭐", width="small"),
            "reason": st.column_config.TextColumn("Why this score", width="large"),
            "contacted": st.column_config.CheckboxColumn("Contacted"),
        },
        key="leads_editor",
    )
    # write the contacted ticks back
    if not edited.contacted.astype(bool).equals(view.contacted.astype(bool)):
        st.session_state.leads.loc[edited.index, "contacted"] = edited.contacted
        st.rerun()

    st.download_button("Download results (CSV)", df.to_csv(index=False).encode("utf-8"),
                       "scored_leads.csv", "text/csv")


# ---------- Import page ----------
def page_import():
    st.title("Import leads")
    st.caption("Upload an Excel or CSV export. Rows whose email is already in your list are blocked automatically. "
               f"Up to {MAX_ROWS_PER_RUN} rows per run.")

    up = st.file_uploader("Excel or CSV file", type=["csv", "xlsx"])
    use_sample = st.button("Or use the sample import file")
    if use_sample:
        st.session_state.import_name = "sample_import.csv"
        st.session_state.import_df = pd.read_csv("sample_import.csv")
    elif up is not None:
        st.session_state.import_name = up.name
        st.session_state.import_df = pd.read_excel(up) if up.name.endswith(".xlsx") else pd.read_csv(up)

    if "import_df" not in st.session_state:
        return

    raw = normalise_columns(st.session_state.import_df)
    missing = [c for c in REQUIRED if c not in raw.columns]
    if missing:
        st.error(f"Missing column(s): {', '.join(missing)}. Rename them in the file and upload again.")
        return

    existing = set(leads_df().email.str.lower()) if len(leads_df()) else set()
    seen, statuses = set(existing), []
    for e in raw.email.astype(str).str.strip().str.lower():
        if not e or "@" not in e:
            statuses.append("Blocked – missing email")
        elif e in seen:
            statuses.append("Blocked – email already exists")
        else:
            seen.add(e)
            statuses.append("New")
    preview = raw.assign(status=statuses)
    n_new = statuses.count("New")

    c = st.columns(3)
    c[0].metric("Rows found", len(raw))
    c[1].metric("New leads", n_new)
    c[2].metric("Blocked", len(raw) - n_new)

    st.subheader(f"Preview · {st.session_state.import_name}")
    st.dataframe(preview[["name", "company", "email", "status"]], hide_index=True, width="stretch")

    if n_new == 0:
        st.info("Nothing new to import.")
        return
    to_run = min(n_new, MAX_ROWS_PER_RUN)
    if st.button(f"Import & score {to_run} new leads", type="primary"):
        rows = raw.to_dict("records")
        for i, r in enumerate(rows, start=2):
            r["_row"], r["_source"] = i, st.session_state.import_name
        with st.spinner("Agent running…"):
            out = run_agent(rows, list(existing))
        add_results(out)
        del st.session_state["import_df"]
        st.success(f"Scored {len(out['results'])} new leads, skipped {len(out['blocked'])}. See the Leads page.")


# ---------- Agent log page ----------
def page_log():
    st.title("Agent log")
    df = leads_df().sort_values("score", ascending=False)
    if df.empty:
        st.info("No leads yet.")
        return
    labels = [f"{r.score} · {r.name} ({r.email})" for r in df.itertuples()]
    choice = st.selectbox("Lead", labels)
    lead = df.iloc[labels.index(choice)]

    left, right = st.columns([2, 1])
    with left:
        st.subheader(f"{lead['name']} · score {lead['score']}")
        st.caption(f"{lead['company'] or 'No company'} · {lead['email']} · {lead['category']}")
        st.markdown(f"**Why this score:** {lead['reason']}")
        if lead.get("status") == "needs review":
            st.warning("The agent could not score this lead reliably. Check it by hand.")

        st.markdown("**Agent steps**")
        st.markdown(" → ".join(f"`{s}`" for s in STEPS))

        entries = [e for e in st.session_state.log if e["email"] == lead["email"]]
        st.markdown(f"**Run log** · run {lead.get('run_id', '–')} · scorer {scorer_name}")
        st.dataframe(pd.DataFrame(entries)[["time", "step", "detail"]] if entries else pd.DataFrame(),
                     hide_index=True, width="stretch")
    with right:
        st.markdown("**Original lead data**")
        for field in ["company_size", "message", "received"]:
            st.markdown(f"<small>{field.replace('_', ' ').title()}</small><br>{lead.get(field, '') or '–'}",
                        unsafe_allow_html=True)


{"Leads": page_leads, "Import": page_import, "Agent log": page_log}[page]()
