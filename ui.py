"""Small HTML/CSS building blocks for the Streamlit app (badges, chips, cards, the agent graph)."""

from __future__ import annotations

import html
import re

SCORE_COLORS = {
    5: ("#1D4ED8", "#FFFFFF"),
    4: ("#DBEAFE", "#1E3A8A"),
    3: ("#F3F4F6", "#374151"),
    2: ("#FEF3C7", "#92400E"),
    1: ("#FEE2E2", "#991B1B"),
}

CSS = """
<style>
[data-testid='stSidebar'],[data-testid='stSidebarCollapsedControl']{display:none}
.block-container{padding-top:4.5rem;max-width:1200px}
.brand{display:flex;align-items:center;gap:10px;font-weight:700;font-size:1.15rem;color:#111827}
.brand-mark{width:34px;height:34px;border-radius:9px;background:#1D4ED8;display:flex;align-items:center;justify-content:center}
.pill{display:inline-block;padding:3px 10px;border-radius:999px;font-size:.75rem;font-weight:600;margin-left:6px}
.pill-mock{background:#FFFBEB;color:#92400E;border:1px solid #FCD34D}
.pill-ai{background:#ECFDF5;color:#065F46;border:1px solid #6EE7B7}
.stats{display:flex;gap:12px;flex-wrap:wrap;margin:.2rem 0 1rem}
.stat{flex:1 1 160px;border:1px solid #E5E7EB;border-radius:12px;padding:12px 16px;background:#fff}
.stat .k{font-size:.8rem;color:#4B5563;font-weight:500}.stat .v{font-size:1.7rem;font-weight:700;color:#111827;line-height:1.3}
.stat .v.blue{color:#1D4ED8}
.section{font-size:1.05rem;font-weight:700;margin:.6rem 0 .4rem;color:#111827}
.badge{display:inline-flex;align-items:center;justify-content:center;border-radius:10px;font-weight:700}
.lead-name{font-weight:700;font-size:1.05rem;color:#111827;margin-top:8px}
.lead-co{color:#4B5563;font-size:.85rem;margin-bottom:6px}
.lead-why{color:#374151;font-size:.88rem;min-height:2.6em}
.chips{display:flex;flex-wrap:wrap;gap:6px;margin:6px 0}
.chip{font-size:.75rem;font-weight:600;padding:3px 9px;border-radius:999px;background:#F3F4F6;color:#374151;border:1px solid #E5E7EB}
.chip.plus{background:#EFF6FF;color:#1E40AF;border-color:#BFDBFE}
.chip.minus{background:#FEF2F2;color:#991B1B;border-color:#FECACA}
.msg{background:#F9FAFB;border:1px solid #E5E7EB;border-radius:10px;padding:12px 14px;line-height:1.6;color:#111827}
.msg mark{background:#FDE68A;padding:0 3px;border-radius:4px}
.empty{border:2px dashed #BFDBFE;border-radius:14px;padding:26px;text-align:center;color:#374151;background:#F8FAFF}
.empty b{display:block;font-size:1.1rem;color:#111827;margin-bottom:4px}
.graph{display:flex;align-items:flex-start;gap:0;flex-wrap:wrap;margin:6px 0 4px}
.gnode{width:150px;border-radius:12px;padding:10px 12px;border:1.5px solid #E5E7EB;background:#fff;transition:all .2s}
.gnode .n{font-size:.7rem;font-weight:700;color:#6B7280;letter-spacing:.05em}
.gnode .t{font-weight:700;color:#111827;font-size:.95rem}
.gnode .c{font-size:.8rem;color:#4B5563;margin-top:2px;min-height:1.2em}
.gnode.done{border-color:#6EE7B7;background:#ECFDF5}.gnode.done .n{color:#047857}
.gnode.active{border-color:#2563EB;background:#EFF6FF;box-shadow:0 0 0 4px rgba(37,99,235,.15)}.gnode.active .n{color:#1D4ED8}
.garrow{width:34px;display:flex;align-items:center;justify-content:center;height:62px;color:#9CA3AF;font-size:1.2rem}
.gcol{display:flex;flex-direction:column;gap:6px;align-items:flex-start}
.gside{font-size:.75rem;font-weight:600;padding:3px 9px;border-radius:999px;margin-left:10px}
.gside.skip{background:#FEF3C7;color:#92400E}.gside.review{background:#FEE2E2;color:#991B1B}
.gend{width:12px;height:12px;border-radius:50%;background:#111827;margin-top:25px}
.gcap{font-size:.78rem;color:#6B7280;margin-top:4px}
.graph.compact .gnode{width:118px;padding:8px 10px}.graph.compact .t{font-size:.85rem}
.graph.compact .c{font-size:.72rem}.graph.compact .garrow{width:20px;height:56px}
</style>
"""

LOGO = (
    '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="2.4" '
    'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 6h18"/><path d="M6 12h12"/>'
    '<path d="M10 18h4"/></svg>'
)


def brand(mode: str) -> str:
    pill = ('<span class="pill pill-ai">AI scoring</span>' if mode == "llm"
            else '<span class="pill pill-mock">Mock mode</span>')
    return f'<div class="brand"><div class="brand-mark">{LOGO}</div>Lead Scoring Agent{pill}</div>'


def badge(score: int, size: int = 30) -> str:
    bg, fg = SCORE_COLORS.get(int(score), SCORE_COLORS[3])
    return (f'<span class="badge" style="width:{size}px;height:{size}px;font-size:{size * 0.5:.0f}px;'
            f'background:{bg};color:{fg}" aria-label="Score {score} out of 5">{score}</span>')


def score_cell_css(score) -> str:
    bg, fg = SCORE_COLORS.get(int(score), SCORE_COLORS[3])
    return f"background-color:{bg};color:{fg};font-weight:700;text-align:center"


def stats(items: list[tuple[str, int | str, bool]]) -> str:
    tiles = "".join(f'<div class="stat"><div class="k">{html.escape(k)}</div>'
                    f'<div class="v{" blue" if hi else ""}">{v}</div></div>' for k, v, hi in items)
    return f'<div class="stats">{tiles}</div>'


def chips(signals: list[dict]) -> str:
    out = []
    for s in signals or []:
        p = int(s.get("points", 0))
        cls = "plus" if p > 0 else "minus" if p < 0 else ""
        sign = f"+{p} " if p > 0 else f"{p} " if p < 0 else ""
        out.append(f'<span class="chip {cls}">{sign}{html.escape(s.get("label", ""))}</span>')
    return f'<div class="chips">{"".join(out)}</div>' if out else ""


def highlight(message: str, signals: list[dict]) -> str:
    text = html.escape(str(message or "–"))
    words = sorted({w for s in signals or [] for w in s.get("words", []) if w}, key=len, reverse=True)
    for w in words:
        text = re.sub(f"({re.escape(html.escape(w))})", r"<mark>\1</mark>", text, flags=re.IGNORECASE)
    return f'<div class="msg">{text}</div>'


def lead_card(score: int, name: str, company: str, reason: str, signals: list[dict]) -> str:
    return (f'{badge(score, 38)}<div class="lead-name">{html.escape(name)}</div>'
            f'<div class="lead-co">{html.escape(company or "No company")}</div>'
            f'<div style="min-height:66px">{chips([s for s in signals if s.get("points", 0) > 0][:3])}</div>')


GRAPH_STEPS = [("load", "Load"), ("dedupe", "Duplicate check"), ("score", "Score"),
               ("validate", "Validate"), ("save", "Save")]


def graph(status: dict[str, str], text: dict[str, str], skipped: int | None = None,
          review: int | None = None, caption: str = "", compact: bool = False) -> str:
    """The LangGraph flow as boxes. status[node] is 'pending' | 'active' | 'done'."""
    if compact:  # narrower version for the pop-up, without start/end dots
        parts = ['<div class="graph compact">']
    else:
        parts = ['<div class="graph"><div class="gend" title="start"></div><div class="garrow">→</div>']
    for i, (key, label) in enumerate(GRAPH_STEPS, start=1):
        st = status.get(key, "pending")
        node = (f'<div class="gnode {st}"><div class="n">STEP {i}</div><div class="t">{label}</div>'
                f'<div class="c">{html.escape(text.get(key, ""))}</div></div>')
        side = ""
        if key == "dedupe" and skipped:
            side = f'<span class="gside skip">↳ {skipped} skipped</span>'
        if key == "validate" and review:
            side = f'<span class="gside review">↳ {review} to review</span>'
        parts.append(f'<div class="gcol">{node}{side}</div>')
        if not (compact and i == len(GRAPH_STEPS)):
            parts.append('<div class="garrow">→</div>')
    parts.append('</div>' if compact else '<div class="gend" title="end"></div></div>')
    if caption:
        parts.append(f'<div class="gcap">{html.escape(caption)}</div>')
    return "".join(parts)
