"""Streamlit front end for the lead scoring agent.

Pages (buttons across the top):
  Leads     - the scored list; tick rows to update many at once, tick one to see why it scored
  Import    - Excel/CSV upload, then watch the agent run step by step
  Activity  - the agent graph with the last run's numbers, and every lead it processed

Data is kept in a small SQLite file (storage.py): it survives refreshes,
is shared by all visitors and resets once a day.
"""

import json
import os
import time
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
from sample_generator import generate as generate_sample  # noqa: E402
import ui  # noqa: E402
from agent import MAX_ROWS_PER_RUN, run_agent  # noqa: E402
from scorers import get_scorer  # noqa: E402

st.set_page_config(page_title="Lead Scoring Agent", layout="wide", initial_sidebar_state="collapsed")
st.markdown(ui.CSS, unsafe_allow_html=True)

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
DEMO_PACE = float(os.getenv("DEMO_PACE", "1"))  # 0 = no pauses in the live view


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


def run_time(run_id: str) -> str:
    try:
        return datetime.strptime(run_id[:15], "%Y%m%d-%H%M%S").strftime("%d %b %H:%M")
    except (TypeError, ValueError):
        return run_id or "–"


def go(page: str) -> None:
    st.session_state.page = page


def bump_table() -> None:
    st.session_state.table_key += 1  # new key = ticks cleared


storage.ensure_fresh(seed)  # creates the tables; resets once a day
scorer_name, _ = get_scorer()
st.session_state.setdefault("page", "Leads")
if "goto" in st.session_state:  # page change requested from the pop-up
    st.session_state.page = st.session_state.pop("goto")
st.session_state.setdefault("table_key", 0)

# ---------- top bar ----------
bar = st.columns([3, 3, 1], vertical_alignment="center")
bar[0].markdown(ui.brand("llm" if scorer_name == "llm" else "mock"), unsafe_allow_html=True)
bar[1].segmented_control("Page", PAGES, key="page", label_visibility="collapsed")
with bar[2].popover("Settings", width="stretch"):
    st.markdown("**Scoring:** " + ("AI (LLM)" if scorer_name == "llm" else "Mock rules, no AI calls"))
    st.caption("The agent only reads the leads you give it and writes scores. "
               "It never emails, calls or changes other systems.")
    st.caption(f"Demo data is shared and resets daily. Last reset: {storage.get_meta('reset_at', '–')}")
    if st.button("Reset demo data", width="stretch"):
        storage.reset(seed)
        st.session_state.last_import = None
        bump_table()
        st.rerun()
st.write("")


# ---------- Leads ----------
def page_leads():
    df = storage.get_leads()
    todo = df[~df.contacted].sort_values(["score", "name"], ascending=[False, True])

    st.markdown(ui.stats([
        ("Total leads", len(df), False),
        ("High priority (4–5)", int((df.score >= 4).sum()), True),
        ("To contact", len(todo), False),
    ]), unsafe_allow_html=True)

    # Full list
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
        "Score": view.score,
        "Name": view.name,
        "Company": view.company.replace("", "–"),
        "Status": view.contacted.map({True: "✓ Contacted", False: "To contact"}),
        "Why": view.reason,
        "Email": view.email,
    })
    styled = table.style.map(
        lambda v: "color:#047857;font-weight:600" if v.startswith("✓") else "color:#374151", subset=["Status"])

    event = st.dataframe(
        styled, hide_index=True, width="stretch", on_select="rerun", selection_mode="multi-row",
        key=f"leads_table_{st.session_state.table_key}",
        column_config={
            "Score": st.column_config.ProgressColumn("Score", min_value=0, max_value=5, format="%d", width=120),
            "Status": st.column_config.TextColumn("Status", width=110),
            "Why": st.column_config.TextColumn("Why this score", width=320),
        },
    )
    sel = event.selection.rows
    picked = view.iloc[sel].email.tolist() if sel else []

    a = st.columns([2, 2, 2, 2], vertical_alignment="center")
    a[0].markdown(f"**{len(picked)} selected**" if picked else "Tick rows to update them")
    if a[1].button("Mark as contacted", type="primary", disabled=not picked, width="stretch"):
        storage.set_contacted_many(picked, True)
        bump_table()
        st.rerun()
    if a[2].button("Mark as to contact", disabled=not picked, width="stretch"):
        storage.set_contacted_many(picked, False)
        bump_table()
        st.rerun()
    a[3].download_button("Download CSV", df.drop(columns=["signals"]).to_csv(index=False).encode("utf-8"),
                         "scored_leads.csv", "text/csv", width="stretch")

    # One lead ticked -> explain its score
    if len(sel) == 1:
        lead = view.iloc[sel[0]]
        with st.container(border=True):
            st.markdown(f'{ui.badge(lead.score, 34)} &nbsp;<b style="font-size:1.1rem">Why {lead["name"]} '
                        f'scored {lead.score}</b>', unsafe_allow_html=True)
            st.markdown(ui.chips(lead.signals), unsafe_allow_html=True)
            st.markdown(ui.highlight(lead.message, lead.signals), unsafe_allow_html=True)
            st.caption(f"{lead.category} · {lead.company or 'No company'} · "
                       f"{lead.company_size or 'size unknown'} staff · received {lead.received}. "
                       "Highlighted words are what the scorer reacted to.")
    elif not sel:
        st.caption("Tip: tick one lead to see exactly why it got its score.")


# ---------- Import ----------
def live_run(rows: list[dict], existing: set[str]) -> dict:
    """Run the agent and show each step lighting up as it happens."""
    status = {k: "pending" for k, _ in ui.GRAPH_STEPS}
    text, extra = {}, {"skipped": None, "review": None}
    graph_box = st.empty()

    def draw():
        graph_box.markdown(ui.graph(status, text, extra["skipped"], extra["review"], compact=True),
                           unsafe_allow_html=True)

    draw()
    with st.status("Agent running…", expanded=True) as box:
        def on_event(event: str, d: dict):
            if event == "node_start":
                status[d["node"]] = "active"
                text[d["node"]] = "working…"
                draw()
                time.sleep(0.35 * DEMO_PACE)
            elif event == "lead_scored":
                box.write(f"Scored **{d['name']}** → {d['score']} · {d['category']}")
                time.sleep(0.15 * DEMO_PACE)
            elif event == "node_done":
                status[d["node"]] = "done"
                text[d["node"]] = d["text"]
                extra["skipped"] = d.get("skipped", extra["skipped"])
                extra["review"] = d.get("review", extra["review"])
                draw()
                if d["node"] != "score":
                    box.write(f"✓ {d['text']}")

        out = run_agent(rows, list(existing), on_event=on_event)
        box.update(label=f"Done: {len(out['results'])} new leads scored, {len(out['blocked'])} skipped",
                   state="complete", expanded=False)
    return out


@st.dialog("AI agent", width="large")
def agent_dialog():
    """Pop-up that runs the agent once and shows each step live, then a summary."""
    res = st.session_state.get("dialog_result")
    if res is None:
        raw = normalise_columns(st.session_state.import_df)
        rows = raw.to_dict("records")
        for i, r in enumerate(rows, start=2):
            r["_row"], r["_source"] = i, st.session_state.import_name
        out = live_run(rows, set(e.lower() for e in storage.existing_emails()))
        storage.save_run(out)
        bump_table()
        res = {"scored": len(out["results"]), "skipped": len(out["blocked"]), "counts": out["counts"],
               "top": sorted(({"name": str(r.get("name", "")), "score": r["score"], "reason": r["reason"]}
                              for r in out["results"]), key=lambda x: -x["score"])[:3]}
        st.session_state.dialog_result = res
        st.session_state.last_import = res
        st.session_state.import_df = None
    else:  # the pop-up reruns when a button inside it is clicked: show the result, don't run again
        st.markdown(ui.graph({k: "done" for k, _ in ui.GRAPH_STEPS}, summary_text(res["counts"]),
                             res["counts"].get("skipped"), res["counts"].get("review"), compact=True),
                    unsafe_allow_html=True)
        st.success(f"Scored {res['scored']} new leads, skipped {res['skipped']}.")

    if res["top"]:
        st.markdown("**Best new leads**")
        for t in res["top"]:
            st.markdown(f'{ui.badge(t["score"], 26)} &nbsp;<b>{t["name"]}</b> '
                        f'<span style="color:#4B5563">· {t["reason"]}</span>', unsafe_allow_html=True)
    b = st.columns(2)
    if b[0].button("See your leads →", type="primary", width="stretch"):
        st.session_state.goto = "Leads"
        st.rerun()
    if b[1].button("Close", width="stretch"):
        st.rerun()


def summary_text(counts: dict) -> dict:
    return {"load": f"{counts.get('load', 0)} rows", "dedupe": f"{counts.get('dedupe', 0)} new",
            "score": f"{counts.get('score', 0)} scored", "validate": f"{counts.get('validate', 0)} passed",
            "save": f"{counts.get('save', 0)} saved"}


def page_import():
    st.markdown("### Import leads")
    st.caption(f"Excel or CSV, up to {MAX_ROWS_PER_RUN} rows. Needs a name and email column. "
               "Emails already in your list are skipped.")

    if st.session_state.get("import_df") is None and not st.session_state.get("last_import"):
        st.markdown('<div class="empty"><b>Drop a file below, or generate sample leads</b>'
                    'Every click makes a fresh batch of about 12 made-up leads, including a duplicate, '
                    'a missing email and spam, so you can watch the agent sort them in a few seconds.</div>',
                    unsafe_allow_html=True)
        st.write("")

    c = st.columns([3, 1], vertical_alignment="bottom")
    up = c[0].file_uploader("File", type=["csv", "xlsx"], label_visibility="collapsed")
    if c[1].button("Generate sample leads", type="primary", width="stretch"):
        st.session_state.import_name = f"sample_{datetime.now().strftime('%H%M%S')}.csv"
        st.session_state.import_df = generate_sample(storage.get_leads())
        st.session_state.last_import = None
    elif up is not None and st.session_state.get("import_name") != up.name:
        st.session_state.import_name = up.name
        st.session_state.import_df = pd.read_excel(up) if up.name.endswith(".xlsx") else pd.read_csv(up)
        st.session_state.last_import = None
    st.caption("Demo only: please use test data. Everything here is visible to other visitors and deleted daily.")

    if st.session_state.get("last_import"):
        res = st.session_state.last_import
        st.markdown(ui.graph({k: "done" for k, _ in ui.GRAPH_STEPS}, summary_text(res["counts"]),
                             res["counts"].get("skipped"), res["counts"].get("review")),
                    unsafe_allow_html=True)
        st.success(f"Scored {res['scored']} new leads, skipped {res['skipped']}.")
        st.button("See your leads →", type="primary", on_click=go, args=("Leads",))
        return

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
            statuses.append("Will skip: no email")
        elif e in seen:
            statuses.append("Will skip: already in list")
        else:
            seen.add(e)
            statuses.append("New")
    n_new = statuses.count("New")

    h = st.columns([4, 1], vertical_alignment="center")
    h[0].markdown(f"**{st.session_state.import_name}** · {len(raw)} rows · "
                  f"**{n_new} new** · {len(raw) - n_new} will be skipped")
    h[1].download_button("Download this file", st.session_state.import_df.to_csv(index=False).encode("utf-8"),
                         st.session_state.import_name, "text/csv", width="stretch")
    preview = raw.assign(Status=statuses)[["name", "company", "email", "Status"]].rename(columns=str.capitalize)
    st.dataframe(preview.style.map(lambda v: "color:#047857;font-weight:600" if v == "New" else "color:#92400E",
                                   subset=["Status"]),
                 hide_index=True, width="stretch")

    if n_new == 0:
        st.info("Nothing new to import.")
        return
    if st.button(f"Run the agent on {min(n_new, MAX_ROWS_PER_RUN)} new leads", type="primary"):
        st.session_state.dialog_result = None
        agent_dialog()


# ---------- Activity ----------
def build_activity() -> pd.DataFrame:
    log = storage.get_all_log()
    if log.empty:
        return pd.DataFrame()
    names = storage.get_leads().set_index("email").name
    rows = []
    for (run_id, email), g in log.groupby(["run_id", "email"], sort=False):
        reached = max(STEP_ORDER.get(s, 0) for s in g.step)
        details = " ".join(g.detail)
        if "Flagged for human review" in details:
            outcome = "⚠ Needs review"
        elif reached == 5:
            score = ""
            for d in g[g.step == "Score"].detail:
                try:
                    score = json.loads(d.split("→", 1)[1]).get("score", "")
                except (IndexError, ValueError, AttributeError):
                    pass
            outcome = f"Scored {score}" if score != "" else "Scored"
            if "Blocked: email already" in details:  # same email twice in one file
                outcome += " (repeat row skipped)"
        elif "Blocked: email already" in details:
            outcome, reached = "Skipped – already in list", 2
        elif "Blocked: missing" in details:
            outcome, reached = "Skipped – no email", 2
        else:
            outcome = "In progress"
        no_email = str(email).startswith("no-email:")
        rows.append({
            "When": run_time(run_id),
            "Lead": email.split(":", 1)[1] if no_email else (names.get(email, "") or email),
            "Email": "–" if no_email else email,
            "_key": email,
            "Progress": reached,
            "Stage": STEP_LABEL.get(reached, "–"),
            "Result": outcome,
            "_run": run_id,
            "_first": g.id.min(),
        })
    return pd.DataFrame(rows).sort_values(["_run", "_first"], ascending=[False, True]).reset_index(drop=True)


def page_activity():
    st.markdown("### How the agent works")
    counts = json.loads(storage.get_meta("last_counts", "{}") or "{}")
    st.markdown(ui.graph({k: "done" for k, _ in ui.GRAPH_STEPS}, summary_text(counts) if counts else {},
                         counts.get("skipped"), counts.get("review"),
                         caption="Numbers are from the last run. Built with LangGraph: each box is a node, "
                                 "and every lead passes through all five unless it is skipped at the duplicate check."),
                unsafe_allow_html=True)

    act = build_activity()
    if act.empty:
        st.info("Nothing processed yet.")
        return

    st.markdown('<div class="section">Every lead the agent processed</div>', unsafe_allow_html=True)
    st.markdown(ui.stats([
        ("Processed", len(act), False),
        ("Scored", int(act.Result.str.startswith("Scored").sum()), True),
        ("Skipped", int(act.Result.str.startswith("Skipped").sum()), False),
        ("Need review", int(act.Result.str.contains("review").sum()), False),
    ]), unsafe_allow_html=True)

    event = st.dataframe(
        act.drop(columns=["_run", "_first", "_key"]),
        hide_index=True, width="stretch", on_select="rerun", selection_mode="single-row",
        key="activity_table",
        column_config={
            "Progress": st.column_config.ProgressColumn("Progress", min_value=0, max_value=5, format="%d / 5"),
        },
    )

    if event.selection.rows:
        row = act.iloc[event.selection.rows[0]]
        steps = storage.get_log(row._key)
        steps = steps[steps.run_id == row._run]
        st.markdown(f"**Step log · {row.Lead} · {row.When}**")
        st.dataframe(steps[["time", "step", "detail"]].rename(columns=str.capitalize),
                     hide_index=True, width="stretch")
    else:
        st.caption("Click a row to see its step-by-step log.")


{"Leads": page_leads, "Import": page_import, "Activity": page_activity}[st.session_state.page or "Leads"]()
