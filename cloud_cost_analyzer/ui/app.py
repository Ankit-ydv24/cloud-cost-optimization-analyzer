"""The Streamlit application shell."""

from __future__ import annotations

import logging

import streamlit as st

from cloud_cost_analyzer import __version__
from cloud_cost_analyzer.core.pricing import load_catalog
from cloud_cost_analyzer.core.settings import get_settings
from cloud_cost_analyzer.core.usage import UsageValidationError
from cloud_cost_analyzer.ui import components as ui
from cloud_cost_analyzer.ui import sidebar, state, theme
from cloud_cost_analyzer.ui.views import (
    compare,
    export,
    optimize,
    overview,
    planning,
    report,
    services,
)

TAB_NAMES = ("Overview", "Services", "Optimize", "Plan", "Compare", "AI Report", "Export")
RENDERERS = (
    overview.render,
    services.render,
    optimize.render,
    planning.render,
    compare.render,
    report.render,
    export.render,
)


def _header(region_label: str, region_code: str, mode: str) -> None:
    mode_color = theme.STATUS["good"] if mode == "live" else theme.INK_MUTED
    st.markdown(
        f'<div style="display:flex;align-items:flex-end;justify-content:space-between;'
        f'gap:20px;flex-wrap:wrap;margin-bottom:20px">'
        f"<div>"
        f'<div class="cl-eyebrow">AWS cost intelligence</div>'
        f'<h1 style="font-size:25px;font-weight:750;margin:0;letter-spacing:-.025em">'
        f"Cost &amp; Optimization Dashboard</h1>"
        f'<p style="font-size:13px;color:{theme.INK_MUTED};margin:5px 0 0">'
        f"Priced line by line, with every saving traced back to the number that produced it."
        f"</p></div>"
        f'<div style="display:flex;gap:7px;align-items:center;padding-bottom:4px">'
        f"{theme.chip(f'{region_label} · {region_code}', theme.SERIES[0])}"
        f"{theme.chip(f'{mode} pricing', mode_color)}"
        f"{theme.chip(f'v{__version__}', theme.INK_MUTED)}"
        f"</div></div>",
        unsafe_allow_html=True,
    )


def main() -> None:
    settings = get_settings()
    logging.basicConfig(level=getattr(logging, settings.log_level.upper(), logging.INFO))

    st.set_page_config(
        page_title="CloudLens — AWS Cost Intelligence",
        page_icon="◈",
        layout="wide",
        initial_sidebar_state="expanded",
        menu_items={
            "about": f"CloudLens v{__version__} — AWS cost analysis and optimization. "
            "Estimates use AWS public list prices."
        },
    )
    ui.inject_css()
    state.init_state()

    profile = sidebar.render()
    state.set_profile(profile)

    settings = state.session_settings()
    catalog = load_catalog()
    _header(
        catalog.region(profile.region).label,
        profile.region,
        "live" if settings.live_pricing else "offline",
    )

    try:
        analysis = state.get_analysis(profile, settings)
    except UsageValidationError as exc:
        st.error(
            f"**Invalid input — {exc}**\n\nCorrect the highlighted value in the sidebar to "
            "continue. Everything else is unchanged."
        )
        return
    except Exception as exc:  # noqa: BLE001 - an unexpected failure should explain itself
        st.error(f"The analysis could not be completed: {exc}")
        st.exception(exc)
        return

    for tab, render_fn in zip(st.tabs(list(TAB_NAMES)), RENDERERS):
        with tab:
            try:
                render_fn(analysis)
            except Exception as exc:  # noqa: BLE001 - one broken tab must not blank the app
                logging.exception("Tab %s failed to render", render_fn.__module__)
                st.error(f"This view could not be rendered: {exc}")

    st.markdown(
        f'<div style="margin-top:36px;padding-top:16px;border-top:1px solid {theme.BORDER};'
        f'font-size:11.5px;color:{theme.INK_FAINT};display:flex;justify-content:space-between;'
        f'gap:16px;flex-wrap:wrap">'
        f"<span>CloudLens v{__version__} · Estimates use AWS public list prices "
        f"({catalog.meta.get('captured', 'n/a')}) and exclude enterprise discounts.</span>"
        f"<span>Not a billing document.</span></div>",
        unsafe_allow_html=True,
    )


if __name__ == "__main__":
    main()
