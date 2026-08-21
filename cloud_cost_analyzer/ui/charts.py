"""Plotly chart builders.

House rules enforced here so no individual view has to remember them:
one y-axis per chart, thin marks, hairline grid, a 2px surface gap between
adjacent fills, direct labels used selectively, a legend whenever there are two
or more series, and a hover layer on everything that plots.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import plotly.graph_objects as go

from cloud_cost_analyzer.ui import theme

_HOVER = dict(
    bgcolor=theme.SURFACE_RAISED,
    bordercolor=theme.BORDER_STRONG,
    font=dict(color=theme.INK, size=12, family=theme.FONT_STACK),
)


def _base_layout(height: int, show_legend: bool = False, **kwargs: Any) -> dict[str, Any]:
    layout: dict[str, Any] = dict(
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        height=height,
        margin=dict(t=10, b=8, l=8, r=8),
        font=dict(family=theme.FONT_STACK, color=theme.INK_SOFT, size=12),
        hoverlabel=_HOVER,
        showlegend=show_legend,
        legend=dict(
            font=dict(color=theme.INK_SOFT, size=11.5),
            bgcolor="rgba(0,0,0,0)",
            orientation="h",
            yanchor="bottom",
            y=1.02,
            x=0,
        ),
        dragmode=False,
    )
    layout.update(kwargs)
    return layout


def _axis(title: str = "", money: bool = False, grid: bool = True) -> dict[str, Any]:
    return dict(
        title=dict(text=title, font=dict(size=11, color=theme.INK_MUTED)) if title else None,
        showgrid=grid,
        gridcolor=theme.GRID,
        gridwidth=1,
        zeroline=False,
        linecolor=theme.BORDER_STRONG,
        tickfont=dict(color=theme.INK_MUTED, size=11),
        tickprefix="$" if money else None,
    )


def donut(labels: Sequence[str], values: Sequence[float], colors: Sequence[str], height: int = 260) -> go.Figure:
    """Part-to-whole at a glance. Capped at 7 slices upstream."""
    fig = go.Figure(
        go.Pie(
            labels=list(labels),
            values=list(values),
            hole=0.66,
            sort=False,
            direction="clockwise",
            marker=dict(colors=list(colors), line=dict(color=theme.SURFACE, width=2)),
            textinfo="none",
            hovertemplate="<b>%{label}</b><br>$%{value:,.2f}/mo<br>%{percent}<extra></extra>",
        )
    )
    fig.update_layout(**_base_layout(height, show_legend=True, margin=dict(t=34, b=8, l=8, r=8)))
    return fig


def center_label(fig: go.Figure, value: str, caption: str) -> go.Figure:
    """The hero number inside a donut - proportional figures, not tabular."""
    fig.add_annotation(
        text=f"<span style='font-size:23px;color:{theme.INK};font-weight:700'>{value}</span>"
        f"<br><span style='font-size:10.5px;color:{theme.INK_MUTED}'>{caption}</span>",
        showarrow=False,
        x=0.5,
        y=0.5,
        xref="paper",
        yref="paper",
    )
    return fig


def hbar(
    labels: Sequence[str],
    values: Sequence[float],
    color: str | Sequence[str],
    height: int | None = None,
    money: bool = True,
    label_suffix: str = "/mo",
    hover_suffix: str = "/month",
) -> go.Figure:
    """Ranked magnitude. One series, one colour - length carries the value."""
    n = max(1, len(labels))
    fig = go.Figure(
        go.Bar(
            x=list(values),
            y=list(labels),
            orientation="h",
            marker=dict(
                color=color,
                line=dict(width=0),
                cornerradius=4,  # 4px rounded data-end, baseline stays square
            ),
            text=[f"${v:,.0f}{label_suffix}" if money else f"{v:,.1f}" for v in values],
            textposition="outside",
            textfont=dict(color=theme.INK, size=11.5),
            cliponaxis=False,
            hovertemplate="<b>%{y}</b><br>$%{x:,.2f}" + hover_suffix + "<extra></extra>"
            if money
            else "<b>%{y}</b><br>%{x:,.2f}<extra></extra>",
        )
    )
    fig.update_layout(
        # Right margin leaves room for the outside data labels; without it they clip.
        **_base_layout(height or max(150, 34 + n * 34), margin=dict(t=8, b=8, l=8, r=76)),
        xaxis=_axis(money=money),
        yaxis=_axis(grid=False) | dict(autorange="reversed"),
        bargap=0.42,
    )
    return fig


def forecast_lines(
    months: Sequence[str],
    series: Sequence[tuple[str, Sequence[float], str, bool]],
    height: int = 320,
) -> go.Figure:
    """Change over time. ``series`` items are (label, values, colour, dashed)."""
    fig = go.Figure()
    for label, values, color, dashed in series:
        fig.add_trace(
            go.Scatter(
                x=list(months),
                y=list(values),
                name=label,
                mode="lines",
                line=dict(color=color, width=2, dash="dot" if dashed else "solid"),
                hovertemplate=f"<b>{label}</b><br>%{{x}}<br>$%{{y:,.2f}}<extra></extra>",
            )
        )
    # Direct-label the endpoint of the first and last series only.
    for _, values, color, _dashed in (series[0], series[-1]) if len(series) > 1 else series[:1]:
        if values:
            fig.add_annotation(
                x=months[-1],
                y=values[-1],
                text=f"<b>${values[-1]:,.0f}</b>",
                showarrow=False,
                xanchor="left",
                xshift=8,
                font=dict(color=color, size=11.5),
            )
    fig.update_layout(
        **_base_layout(height, show_legend=True, margin=dict(t=34, b=8, l=8, r=74)),
        xaxis=_axis(grid=False),
        yaxis=_axis("Monthly cost", money=True),
        hovermode="x unified",
    )
    return fig


def area_cumulative(months: Sequence[str], values: Sequence[float], height: int = 200) -> go.Figure:
    """Cumulative savings - a single series, so no legend box."""
    fig = go.Figure(
        go.Scatter(
            x=list(months),
            y=list(values),
            mode="lines",
            line=dict(color=theme.STATUS["good"], width=2),
            fill="tozeroy",
            fillcolor="rgba(12,163,12,0.13)",
            hovertemplate="%{x}<br>Cumulative saved: $%{y:,.2f}<extra></extra>",
        )
    )
    if values:
        fig.add_annotation(
            x=months[-1],
            y=values[-1],
            text=f"<b>${values[-1]:,.0f}</b>",
            showarrow=False,
            xanchor="left",
            xshift=8,
            font=dict(color=theme.STATUS["good"], size=11.5),
        )
    fig.update_layout(
        **_base_layout(height, margin=dict(t=8, b=8, l=8, r=68)),
        xaxis=_axis(grid=False),
        yaxis=_axis(money=True),
    )
    return fig


def stacked_bars(
    categories: Sequence[str],
    series: Sequence[tuple[str, Sequence[float], str]],
    height: int = 300,
    money: bool = True,
) -> go.Figure:
    """Composition across categories. 2px surface gap between segments."""
    fig = go.Figure()
    for label, values, color in series:
        fig.add_trace(
            go.Bar(
                x=list(categories),
                y=list(values),
                name=label,
                marker=dict(color=color, line=dict(color=theme.SURFACE, width=2)),
                hovertemplate=f"<b>{label}</b><br>%{{x}}<br>$%{{y:,.2f}}<extra></extra>",
            )
        )
    fig.update_layout(
        **_base_layout(height, show_legend=len(series) > 1, margin=dict(t=34, b=8, l=8, r=8)),
        barmode="stack",
        bargap=0.45,
        xaxis=_axis(grid=False),
        yaxis=_axis(money=money),
    )
    return fig


def waterfall(
    labels: Sequence[str],
    values: Sequence[float],
    measures: Sequence[str],
    height: int = 300,
) -> go.Figure:
    """Baseline -> deductions -> optimised floor.

    Plotly computes a ``total`` bar's height itself and ignores the y value
    passed for it, so the label for a total has to be the running sum rather
    than the placeholder - otherwise the closing bar reads "$0".
    """
    labels, values, measures = list(labels), list(values), list(measures)

    text, running = [], 0.0
    for value, measure in zip(values, measures):
        if measure == "total":
            text.append(f"${running:,.0f}")
        else:
            running += value
            text.append(f"${abs(value):,.0f}")

    fig = go.Figure(
        go.Waterfall(
            x=labels,
            y=values,
            measure=measures,
            connector=dict(line=dict(color=theme.BORDER_STRONG, width=1)),
            decreasing=dict(marker=dict(color=theme.STATUS["good"])),
            increasing=dict(marker=dict(color=theme.STATUS["critical"])),
            totals=dict(marker=dict(color=theme.SERIES[0])),
            text=text,
            textposition="outside",
            textfont=dict(color=theme.INK, size=11),
            cliponaxis=False,
            hovertemplate="<b>%{x}</b><br>$%{y:,.2f}<extra></extra>",
        )
    )
    fig.update_layout(
        # Headroom so the tallest bar's outside label is not clipped by the plot area.
        **_base_layout(height, margin=dict(t=34, b=8, l=8, r=8)),
        xaxis=_axis(grid=False),
        yaxis=_axis(money=True) | dict(rangemode="tozero"),
        uniformtext=dict(mode="hide", minsize=9),
    )
    fig.update_yaxes(automargin=True)
    return fig


def gauge(score: float, height: int = 190) -> go.Figure:
    """Efficiency score. An ordinal ramp, not a rainbow."""
    color = theme.STATUS[theme.score_status(score)]
    fig = go.Figure(
        go.Indicator(
            mode="gauge+number",
            value=score,
            number=dict(font=dict(color=theme.INK, size=32, family=theme.FONT_STACK), suffix=""),
            gauge=dict(
                axis=dict(
                    range=[0, 100],
                    tickcolor=theme.BORDER_STRONG,
                    tickfont=dict(color=theme.INK_MUTED, size=10),
                    tickvals=[0, 25, 50, 75, 100],
                ),
                bar=dict(color=color, thickness=0.28),
                bgcolor=theme.BORDER,
                borderwidth=0,
                steps=[
                    dict(range=[0, 50], color="rgba(208,59,59,0.10)"),
                    dict(range=[50, 70], color="rgba(236,131,90,0.10)"),
                    dict(range=[70, 85], color="rgba(250,178,25,0.10)"),
                    dict(range=[85, 100], color="rgba(12,163,12,0.10)"),
                ],
            ),
        )
    )
    fig.update_layout(**_base_layout(height, margin=dict(t=18, b=8, l=22, r=22)))
    return fig


def grouped_bars(
    categories: Sequence[str],
    series: Sequence[tuple[str, Sequence[float], str]],
    height: int = 300,
) -> go.Figure:
    """Side-by-side comparison. 2px surface gap between adjacent bars."""
    fig = go.Figure()
    for label, values, color in series:
        fig.add_trace(
            go.Bar(
                x=list(categories),
                y=list(values),
                name=label,
                marker=dict(color=color, line=dict(color=theme.SURFACE, width=2), cornerradius=3),
                hovertemplate=f"<b>{label}</b><br>%{{x}}<br>$%{{y:,.2f}}<extra></extra>",
            )
        )
    fig.update_layout(
        **_base_layout(height, show_legend=len(series) > 1, margin=dict(t=34, b=8, l=8, r=8)),
        barmode="group",
        bargap=0.35,
        bargroupgap=0.12,
        xaxis=_axis(grid=False),
        yaxis=_axis("Monthly cost", money=True),
    )
    return fig


CHART_CONFIG = {
    "displayModeBar": False,
    "staticPlot": False,
    "scrollZoom": False,
    "doubleClick": False,
}
