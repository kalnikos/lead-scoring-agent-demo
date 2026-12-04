"""The lead scoring agent, built as a LangGraph flow.

    load -> dedupe -> score -> validate -> save

Safeguards:
  - The graph only reads the leads it is given and returns results.
    It has no access to email, CRMs or the internet (the optional LLM call
    sends only company, size, message and email domain).
  - Every score is checked against a schema; bad output is retried once,
    then flagged for a person instead of guessed.
  - Every step writes to a log, per lead.
"""

from __future__ import annotations

import json
import os
from datetime import datetime
from typing import Literal, TypedDict

from dotenv import load_dotenv
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field, ValidationError

from scorers import CATEGORIES, get_scorer

load_dotenv()  # reads .env locally; does nothing if there is no .env

MAX_ROWS_PER_RUN = int(os.getenv("MAX_ROWS_PER_RUN", "25"))
LOG_DIR = os.getenv("LOG_DIR", "logs")


class ScoreResult(BaseModel):
    category: Literal["Enterprise", "SMB", "Partner", "Individual", "Spam / unclear"]
    score: int = Field(ge=1, le=5)
    reason: str = Field(min_length=3, max_length=200)


class AgentState(TypedDict, total=False):
    incoming: list[dict]        # rows from the import
    existing_emails: list[str]  # emails already in the list
    new_leads: list[dict]
    blocked: list[dict]
    scored: list[dict]
    results: list[dict]
    log: list[dict]
    run_id: str
    scorer_name: str


def _now() -> str:
    return datetime.now().strftime("%H:%M:%S")


def _log(state: AgentState, step: str, detail: str, email: str = "") -> None:
    state["log"].append({"time": _now(), "step": step, "detail": detail, "email": email})


def _clean_email(value) -> str:
    return str(value or "").strip().lower()


# ---- nodes ----

def load(state: AgentState) -> AgentState:
    state.setdefault("log", [])
    rows = state.get("incoming", [])
    if len(rows) > MAX_ROWS_PER_RUN:
        _log(state, "Load", f"{len(rows)} rows received, only the first {MAX_ROWS_PER_RUN} are processed")
        rows = rows[:MAX_ROWS_PER_RUN]
    for r in rows:
        _log(state, "Load", f"Read row {r.get('_row', '?')} from {r.get('_source', 'import')}", _clean_email(r.get("email")))
    state["incoming"] = rows
    return state


def dedupe(state: AgentState) -> AgentState:
    seen = set(_clean_email(e) for e in state.get("existing_emails", []))
    new, blocked = [], []
    for r in state["incoming"]:
        email = _clean_email(r.get("email"))
        if not email or "@" not in email:
            blocked.append({**r, "blocked_reason": "missing or invalid email"})
            _log(state, "Duplicate check", "Blocked: missing or invalid email", email)
        elif email in seen:
            blocked.append({**r, "blocked_reason": "email already exists"})
            _log(state, "Duplicate check", "Blocked: email already in the list", email)
        else:
            seen.add(email)  # also catches duplicates inside the same file
            new.append({**r, "email": email})
            _log(state, "Duplicate check", "Email not in existing list → new lead", email)
    state["new_leads"], state["blocked"] = new, blocked
    return state


def score(state: AgentState) -> AgentState:
    name, scorer = get_scorer()
    state["scorer_name"] = name
    scored = []
    for lead in state["new_leads"]:
        try:
            raw = scorer(lead)
        except Exception as exc:  # network or API problems never crash the run
            raw = {"error": str(exc)}
        scored.append({**lead, "_raw": raw})
        _log(state, "Score", f"{name} → {json.dumps(raw, ensure_ascii=False)}", lead["email"])
    state["scored"] = scored
    return state


def validate(state: AgentState) -> AgentState:
    _, scorer = get_scorer()
    results = []
    for lead in state["scored"]:
        raw = lead.pop("_raw")
        result, status = None, "ok"
        for attempt in (1, 2):
            try:
                result = ScoreResult(**raw).model_dump()
                break
            except (ValidationError, TypeError):
                if attempt == 1:
                    _log(state, "Validate", "Output did not match schema, retrying once", lead["email"])
                    try:
                        raw = scorer(lead)
                    except Exception as exc:
                        raw = {"error": str(exc)}
        if result is None:
            status = "needs review"
            result = {"category": "Spam / unclear", "score": 1, "reason": "Could not score automatically, check by hand"}
            _log(state, "Validate", "Flagged for human review", lead["email"])
        else:
            _log(state, "Validate", "Output matches schema (category, score 1–5, reason)", lead["email"])
        results.append({**lead, **result, "status": status})
    state["results"] = results
    return state


def save(state: AgentState) -> AgentState:
    stamp = datetime.now()
    for r in state["results"]:
        r["received"] = r.get("received") or stamp.strftime("%d %b %H:%M")
        r["contacted"] = bool(r.get("contacted", False))
        r["run_id"] = state["run_id"]
        _log(state, "Save", "Written to results", r["email"])
    try:  # local log file; ignored by git and wiped on free hosting restarts
        os.makedirs(LOG_DIR, exist_ok=True)
        with open(os.path.join(LOG_DIR, f"run_{state['run_id']}.jsonl"), "w", encoding="utf-8") as f:
            for entry in state["log"]:
                f.write(json.dumps({**entry, "run_id": state["run_id"]}, ensure_ascii=False) + "\n")
    except OSError:
        pass
    return state


def build_graph():
    g = StateGraph(AgentState)
    g.add_node("load", load)
    g.add_node("dedupe", dedupe)
    g.add_node("score", score)
    g.add_node("validate", validate)
    g.add_node("save", save)
    g.add_edge(START, "load")
    g.add_edge("load", "dedupe")
    g.add_edge("dedupe", "score")
    g.add_edge("score", "validate")
    g.add_edge("validate", "save")
    g.add_edge("save", END)
    return g.compile()


GRAPH = build_graph()


def run_agent(incoming: list[dict], existing_emails: list[str]) -> AgentState:
    run_id = datetime.now().strftime("%Y%m%d-%H%M%S-%f")  # unique per run
    return GRAPH.invoke({
        "incoming": incoming,
        "existing_emails": existing_emails,
        "log": [],
        "run_id": run_id,
    })


if __name__ == "__main__":
    import pandas as pd

    rows = pd.read_csv("sample_leads.csv").fillna("").to_dict("records")
    out = run_agent(rows, [])
    for r in sorted(out["results"], key=lambda x: -x["score"]):
        print(r["score"], r["category"].ljust(15), r["name"].ljust(18), r["reason"])
    print(f"\nBlocked: {len(out['blocked'])} · Log entries: {len(out['log'])}")
