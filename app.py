"""Streamlit front end for the lead scoring agent.

Pages (buttons across the top):
  Leads     - scored list; tick rows and update their status in one go
  Import    - Excel/CSV upload with duplicate blocking
  Activity  - one table showing every lead the agent processed and how far it got

Data is kept in a small SQLite file (storage.py): it survives refreshes,
is shared by all visitors and resets once a day.
"""

import json
import os
from datetime import datetime

import pandas as pd
import streamlit as st

# Streamlit Cloud secrets -> environment, so agent.py / scorers.py can read them.
try:
    for key, value in st.secrets.items():
        if isinstance(value, str):
            os.environ.setdefault(key, value)
except Exception:
    pass

import storage  # noqa: E402
from agent import MAX_ROWS_PER_RUN, run_agent  # noqa: E402
from scorers import get_scorer  # noqa: E402

st.set_page_config(page_title="Lead Scoring Agent", layout="wide", initial_sidebar_state="collapsed")
st.markdown(
    "<style>[data-testid='stSidebar'],[data-testid='stSidebarCollapsedControl']{display:none}"
    ".block-container{padding-top:1.5rem;max-width:1200px}</style>",
    unsafe_allow_html=True,
)

PAGES = ["Leads", "Import", "Activity"]
REQUIRED = ["name", "email"]
OPTIONAL = ["company", "company_size", "message", "received"]
ALIASES = {
    "e-mail": "email", "email address": "email", "full name": "name", "contact": "name",
    "organisation": "company", "organization": "company", "company name": "company",
    "employees": "company_size", "size": "company_size", "notes": "message", "enquiry": "message",
}
STEP_ORDER = {"Load": 1, "Duplicate check": 2, "Score": 3, "Validate": 4, "Save": 5}
STEP_LABEL = {1: "Loaded", 2: "Dup. check", 3: "Scored", 4: "Validated", 5: "Saved"}


# ---------- optional password gate ----------
def password_ok() -> bool:
    pw = os.getenv("APP_PASSWORD")
    if not pw or st.session_state.get("authed"):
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


def seed() -> None:
    """Load the sample leads through the agent, so they have scores and logs."""
    rows = normalise_columns(pd.read_csv("sample_leads.csv")).to_dict("records")
    for i, r in enumerate(rows, start=2):
        r["_row"], r["_source"] = i, "sample_leads.csv"
    storage.save_run(run_agent(rows, []))


def stars(n: int) -> str:
    n = int(n)
    return "★" * n + "☆" * (5 - n)


def run_time(run_id: str) -> str:
    try:
        return datetime.strptime(run_id[:15], "%Y%m%d-%H%M%S").strftime("%d %b %H:%M")
    except (TypeError, ValueError):
        return run_id or "–"


storage.ensure_fresh(seed)  # creates the tables; resets once a day
scorer_name, _ = get_scorer()

if "page" not in st.session_state:
    st.session_state.page = "Leads"
if "goto" in st.session_state:  # page change requested by an action (e.g. after import)
    st.session_state.page = st.session_state.pop("goto")
if "table_key" not in st.session_state:
    st.session_state.table_key = 0

# ---------- top bar ----------
bar = st.columns([3, 4, 1], vertical_alignment="center")
bar[0].markdown("#### Lead Scoring Agent")
bar[1].segmented_control("Page", PAGES, key="page", label_visibility="collapsed")
with bar[2].popover("Settings", use_container_width=True):
    if scorer_name == "llm":
        st.success("Scoring: AI")
    else:
        st.warning("Scoring: Mock rules (no AI calls)")
    st.caption("The agent only reads the leads you give it and writes scores. "
               "It never emails, calls or changes other systems.")
    st.caption(f"Demo data is shared and resets daily. Last reset: {storage.get_meta('reset_at', '–')}")
    if st.button("Reset demo data", use_container_width=True):
        storage.reset(seed)
        st.session_state.table_key += 1
        st.rerun()

if st.session_state.get("flash"):
    st.success(st.session_state.pop("flash"))


# ---------- Leads ----------
def page_leads():
    df = storage.get_leads()

    st.markdown("## Leads")
    st.caption("Highest scores first. Tick leads, then mark them as contacted.")

    m = st.columns(3)
    m[0].metric("Total leads", len(df))
    m[1].metric("High priority (4–5)", int((df.score >= 4).sum()))
    m[2].metric("To contact", int((~df.contacted).sum()))

    f = st.columns([3, 2, 2], vertical_alignment="bottom")
    q = f[0].text_input("Search", placeholder="Search name, company or email", label_visibility="collapsed")
    show = f[1].segmented_control("Show", ["All", "To contact", "Contacted"], default="All",
                                  label_visibility="collapsed") or "All"
    score_f = f[2].segmented_control("Score", ["All", "4–5", "3", "1–2"], default="All",
                                     label_visibility="collapsed") or "All"

    view = df
    if q:
        hay = (view.name + " " + view.company + " " + view.email).str.lower()
        view = view[hay.str.contains(q.lower(), regex=False)]
    if show == "To contact":
        view = view[~view.contacted]
    elif show == "Contacted":
        view = view[view.contacted]
    if score_f == "4–5":
        view = view[view.score >= 4]
    elif score_f == "3":
        view = view[view.score == 3]
    elif score_f == "1–2":
        view = view[view.score <= 2]
    view = view.sort_values(["score", "name"], ascending=[False, True]).reset_index(drop=True)

    table = pd.DataFrame({
        "Score": view.score.map(stars),
        "Name": view.name,
        "Company": view.company.replace("", "–"),
        "Status": view.contacted.map({True: "✅ Contacted", False: "To contact"}),
        "Why": view.reason,
        "Type": view.category,
        "Email": view.email,
    })

    event = st.dataframe(
        table,
        hide_index=True,
        width="stretch",
        on_select="rerun",
        selection_mode="multi-row",
        key=f"leads_table_{st.session_state.table_key}",
        column_config={
            "Score": st.column_config.TextColumn("Score", width=96),
            "Status": st.column_config.TextColumn("Status", width=110),
            "Why": st.column_config.TextColumn("Why this score", width=300),
        },
    )
    picked = view.iloc[event.selection.rows].email.tolist() if event.selection.rows else []

    a = st.columns([2, 2, 2, 3], vertical_alignment="center")
    a[0].markdown(f"**{len(picked)} selected**" if picked else "Tick rows to update them")
    if a[1].button("Mark as contacted", type="primary", disabled=not picked, use_container_width=True):
        storage.set_contacted_many(picked, True)
        st.session_state.table_key += 1  # clears the ticks
        st.rerun()
    if a[2].button("Mark as to contact", disabled=not picked, use_container_width=True):
        storage.set_contacted_many(picked, False)
        st.session_state.table_key += 1
        st.rerun()
    a[3].download_button("Download CSV", df.to_csv(index=False).encode("utf-8"),
                         "scored_leads.csv", "text/csv", use_container_width=True)


# ---------- Import ----------
def page_import():
    st.markdown("## Import leads")
    st.caption(f"Excel or CSV, up to {MAX_ROWS_PER_RUN} rows. Emails already in your list are skipped.")
    st.info("Demo only: please use test data. Everything here is visible to other visitors and deleted daily.")

    c = st.columns([3, 1], vertical_alignment="bottom")
    up = c[0].file_uploader("File", type=["csv", "xlsx"], label_visibility="collapsed")
    if c[1].button("Use sample file", use_container_width=True):
        st.session_state.import_name = "sample_import.csv"
        st.session_state.import_df = pd.read_csv("sample_import.csv")
    elif up is not None and st.session_state.get("import_name") != up.name:
        st.session_state.import_name = up.name
        st.session_state.import_df = pd.read_excel(up) if up.name.endswith(".xlsx") else pd.read_csv(up)

    if st.session_state.get("import_df") is None:
        return

    raw = normalise_columns(st.session_state.import_df)
    missing = [col for col in REQUIRED if col not in raw.columns]
    if missing:
        st.error(f"Missing column(s): {', '.join(missing)}. Rename them in the file and upload again.")
        return

    existing = set(e.lower() for e in storage.existing_emails())
    seen, statuses = set(existing), []
    for e in raw.email.astype(str).str.strip().str.lower():
        if not e or "@" not in e:
            statuses.append("Skipped – no email")
        elif e in seen:
            statuses.append("Skipped – already in list")
        else:
            seen.add(e)
            statuses.append("New")
    n_new = statuses.count("New")

    st.markdown(f"**{st.session_state.import_name}** · {len(raw)} rows · "
                f"**{n_new} new** · {len(raw) - n_new} skipped")
    st.dataframe(raw.assign(Status=statuses)[["name", "company", "email", "Status"]]
                 .rename(columns=str.capitalize),
                 hide_index=True, width="stretch")

    if n_new == 0:
        st.info("Nothing new to import.")
        return
    if st.button(f"Score {min(n_new, MAX_ROWS_PER_RUN)} new leads", type="primary"):
        rows = raw.to_dict("records")
        for i, r in enumerate(rows, start=2):
            r["_row"], r["_source"] = i, st.session_state.import_name
        with st.spinner("Agent running…"):
            out = run_agent(rows, list(existing))
        storage.save_run(out)
        st.session_state.import_df = None
        st.session_state.flash = f"Scored {len(out['results'])} new leads, skipped {len(out['blocked'])}."
        st.session_state.goto = "Leads"
        st.session_state.table_key += 1
        st.rerun()


# ---------- Activity ----------
def build_activity() -> pd.DataFrame:
    log = storage.get_all_log()
    if log.empty:
        return pd.DataFrame()
    leads = storage.get_leads().set_index("email")
    rows = []
    for (run_id, email), g in log.groupby(["run_id", "email"], sort=False):
        reached = max(STEP_ORDER.get(s, 0) for s in g.step)
        details = " ".join(g.detail)
        if "Blocked: email already" in details:
            outcome, reached = "Skipped – already in list", 2
        elif "Blocked: missing" in details:
            outcome, reached = "Skipped – no email", 2
        elif "Flagged for human review" in details:
            outcome = "⚠️ Needs review"
        elif reached == 5:
            score = ""
            for d in g[g.step == "Score"].detail:
                try:
                    score = json.loads(d.split("→", 1)[1]).get("score", "")
                except (IndexError, ValueError, AttributeError):
                    pass
            outcome = f"Scored {score}" if score != "" else "Scored"
        else:
            outcome = "In progress"
        name = leads.name.get(email, "") if email else ""
        rows.append({
            "When": run_time(run_id),
            "Lead": name or (email or "(no email)"),
            "Email": email or "–",
            "Progress": reached,
            "Stage": STEP_LABEL.get(reached, "–"),
            "Result": outcome,
            "_run": run_id,
            "_first": g.id.min(),
        })
    return pd.DataFrame(rows).sort_values(["_run", "_first"], ascending=[False, True]).reset_index(drop=True)


def page_activity():
    st.markdown("## Agent activity")
    st.caption("Every lead the agent has processed, newest first. Each lead goes through "
               "5 steps: load → duplicate check → score → validate → save.")

    act = build_activity()
    if act.empty:
        st.info("Nothing processed yet.")
        return

    m = st.columns(4)
    m[0].metric("Processed", len(act))
    m[1].metric("Scored", int(act.Result.str.startswith("Scored").sum()))
    m[2].metric("Skipped", int(act.Result.str.startswith("Skipped").sum()))
    m[3].metric("Need review", int(act.Result.str.contains("review").sum()))

    event = st.dataframe(
        act.drop(columns=["_run", "_first"]),
        hide_index=True,
        width="stretch",
        on_select="rerun",
        selection_mode="single-row",
        key="activity_table",
        column_config={
            "Progress": st.column_config.ProgressColumn("Progress", min_value=0, max_value=5, format="%d / 5"),
        },
    )

    if event.selection.rows:
        row = act.iloc[event.selection.rows[0]]
        steps = storage.get_log(row.Email if row.Email != "–" else "")
        steps = steps[steps.run_id == row._run]
        st.markdown(f"**Step log · {row.Lead} · {row.When}**")
        st.dataframe(steps[["time", "step", "detail"]].rename(columns=str.capitalize),
                     hide_index=True, width="stretch")
    else:
        st.caption("Click a row to see its step-by-step log.")


{"Leads": page_leads, "Import": page_import, "Activity": page_activity}[st.session_state.page or "Leads"]()
