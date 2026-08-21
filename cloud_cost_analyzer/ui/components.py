"""Reusable UI primitives.

Cards use ``st.container(border=True)`` rather than hand-rolled ``<div>``
wrappers around ``st.markdown`` calls. Streamlit renders each markdown call into
its own DOM container, so an opening ``<div>`` in one call and its closing tag
in another never actually wrap the widgets between them - which is why the
previous version's "cards" showed as stray borders.
"""

from __future__ import annotations

import html
import re
from collections.abc import Iterable, Sequence
from contextlib import contextmanager
from typing import Any

import pandas as pd
import streamlit as st

from cloud_cost_analyzer.optimizer.models import Recommendation
from cloud_cost_analyzer.ui import charts, theme


def inject_css() -> None:
    st.markdown(theme.CSS, unsafe_allow_html=True)


def section_header(title: str, subtitle: str = "", dot_color: str | None = None) -> None:
    dot = (
        f'<span class="cl-dot" style="background:{dot_color}"></span>' if dot_color else ""
    )
    sub = f'<p class="cl-section-sub">{subtitle}</p>' if subtitle else ""
    st.markdown(
        f'<div class="cl-section-title">{dot}{title}</div>{sub}', unsafe_allow_html=True
    )


@contextmanager
def card(title: str = "", subtitle: str = "", dot_color: str | None = None):
    """A bordered panel that genuinely wraps whatever is yielded into it."""
    with st.container(border=True):
        if title:
            section_header(title, subtitle, dot_color)
        yield


def kpi(label: str, value: str, sub: str = "", accent: str = theme.SERIES[0]) -> None:
    st.markdown(
        f'<div class="cl-kpi" style="--accent:{accent}">'
        f'<div class="cl-kpi-label">{label}</div>'
        f'<div class="cl-kpi-value">{value}</div>'
        f'<div class="cl-kpi-sub">{sub}</div>'
        f"</div>",
        unsafe_allow_html=True,
    )


def kpi_row(items: Sequence[tuple[str, str, str, str]]) -> None:
    """Each item is ``(label, value, sub, accent)``."""
    for column, item in zip(st.columns(len(items)), items):
        with column:
            kpi(*item)


def inline_markdown(text: str) -> str:
    """Render **bold**, *italic* and `code` as HTML.

    Streamlit only runs its markdown parser over plain markdown; text placed
    inside a raw HTML block reaches the browser verbatim, which is how literal
    asterisks end up on screen. Anything written into one of these primitives
    goes through here first.
    """
    escaped = html.escape(str(text))
    escaped = re.sub(r"`([^`]+?)`", r"<code>\1</code>", escaped)
    escaped = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", escaped)
    escaped = re.sub(r"(?<![*\w])\*([^*]+?)\*(?![*\w])", r"<em>\1</em>", escaped)
    return escaped.replace("\n\n", "<br><br>")


def md(text: str) -> str:
    """Escape ``$`` so Streamlit does not read a money figure as LaTeX math.

    Streamlit's markdown treats ``$...$`` as an inline equation. Any string with
    two dollar amounts in it - "saves $470/mo of the $6,036 bill" - silently
    renders as italic maths. Every ``st.markdown``/``st.caption`` call carrying a
    generated figure goes through here.
    """
    return str(text).replace("$", r"\$")


def note(text: str, status: str = "good") -> None:
    color = theme.STATUS.get(status, theme.SERIES[0])
    st.markdown(
        f'<div class="cl-note" style="--accent:{color}">{inline_markdown(text)}</div>',
        unsafe_allow_html=True,
    )


def empty_state(title: str, body: str, icon: str = "") -> None:
    st.markdown(
        f'<div class="cl-empty">'
        f'<div style="font-size:30px;margin-bottom:10px;opacity:.55">{icon}</div>'
        f'<div class="cl-empty-title">{title}</div>'
        f'<div class="cl-empty-body">{body}</div>'
        f"</div>",
        unsafe_allow_html=True,
    )


def progress_bar(pct: float, color: str, caption: str = "") -> None:
    fill = max(0.0, min(100.0, pct))
    cap = (
        f'<div style="font-size:11.5px;color:{theme.INK_MUTED};margin-top:7px">'
        f"{inline_markdown(caption)}</div>"
        if caption
        else ""
    )
    st.markdown(
        f'<div class="cl-bar-track"><div class="cl-bar-fill" '
        f'style="width:{fill}%;background:{color}"></div></div>{cap}',
        unsafe_allow_html=True,
    )


def key_values(pairs: Iterable[tuple[str, Any]]) -> None:
    rows = "".join(
        f'<div class="cl-kv"><span class="cl-kv-k">{k}</span>'
        f'<span class="cl-kv-v">{v}</span></div>'
        for k, v in pairs
    )
    st.markdown(f"<div>{rows}</div>", unsafe_allow_html=True)


def recommendation_card(rec: Recommendation, expanded: bool = False) -> None:
    """One recommendation, with its evidence and steps behind a disclosure."""
    accent = theme.category_color(rec.category.value)
    amount = (
        f"${rec.monthly_savings:,.2f}/mo"
        if rec.monthly_savings > 0
        else f'<span style="color:{theme.INK_MUTED}">Advisory</span>'
    )
    chips = "".join([
        theme.chip(rec.category.value, accent),
        theme.chip(f"{rec.effort.value} effort", theme.EFFORT_COLORS[rec.effort.value]),
        theme.chip(f"{rec.risk.value} risk", theme.RISK_COLORS[rec.risk.value]),
        theme.chip(f"{rec.confidence:.0%} confidence", theme.INK_MUTED),
    ])
    annual = (
        f'<div style="font-size:11px;color:{theme.INK_MUTED};text-align:right;margin-top:2px">'
        f"${rec.annual_savings:,.0f}/yr</div>"
        if rec.monthly_savings > 0
        else ""
    )

    st.markdown(
        f'<div class="cl-rec" style="--accent:{accent}">'
        f'<div class="cl-rec-head">'
        f'<div class="cl-rec-title">'
        f'<span style="color:{theme.INK_FAINT};font-weight:700;margin-right:7px">'
        f"{rec.priority:02d}</span>{inline_markdown(rec.title)}</div>"
        f'<div><div class="cl-rec-amount">{amount}</div>{annual}</div>'
        f"</div>"
        f'<div class="cl-rec-body">{inline_markdown(rec.rationale)}</div>'
        f'<div class="cl-rec-meta">{chips}</div>'
        f"</div>",
        unsafe_allow_html=True,
    )

    if rec.steps or rec.evidence:
        with st.expander("Implementation steps and evidence", expanded=expanded):
            if rec.steps:
                for i, step in enumerate(rec.steps, 1):
                    st.markdown(f"**{i}.** {step}")
            if rec.evidence:
                st.markdown(
                    f'<div style="font-size:10px;font-weight:700;color:{theme.INK_FAINT};'
                    f'text-transform:uppercase;letter-spacing:.1em;margin:12px 0 4px">'
                    f"Evidence</div>",
                    unsafe_allow_html=True,
                )
                key_values(
                    (k.replace("_", " ").capitalize(), _fmt(v)) for k, v in rec.evidence.items()
                )
            if rec.exclusive_group:
                st.caption(
                    f"Alternative to other options in the *{rec.exclusive_group}* group - "
                    "only the strongest option counts toward the savings total."
                )


def _fmt(value: Any) -> str:
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, float):
        return f"{value:,.2f}".rstrip("0").rstrip(".")
    if isinstance(value, int):
        return f"{value:,}"
    return str(value)


def chart(figure, table: pd.DataFrame | None = None, table_label: str = "View as table") -> None:
    """Render a chart with its accessible table twin.

    Every chart gets a table view - it is the WCAG-clean equivalent for anyone
    who cannot read the encoding, and doubles as the copy/paste path.
    """
    st.plotly_chart(figure, width="stretch", config=charts.CHART_CONFIG)
    if table is not None and not table.empty:
        with st.expander(table_label):
            st.dataframe(table, width="stretch", hide_index=True)


def money(value: float, decimals: int = 2) -> str:
    return f"${value:,.{decimals}f}"


def delta_text(value: float, good_when_negative: bool = True) -> str:
    """A signed figure with an arrow and a status colour, plus the word - never colour alone."""
    if abs(value) < 0.005:
        return f'<span style="color:{theme.INK_MUTED}">no change</span>'
    is_good = (value < 0) if good_when_negative else (value > 0)
    color = theme.STATUS["good"] if is_good else theme.STATUS["critical"]
    arrow = "↓" if value < 0 else "↑"
    return f'<span style="color:{color};font-weight:600">{arrow} ${abs(value):,.2f}</span>'


def spacer(height: int = 12) -> None:
    st.markdown(f'<div style="height:{height}px"></div>', unsafe_allow_html=True)
