"""Session state and cached computation.

The old app recomputed the entire pipeline on every widget interaction and
crashed if you touched a control below the fold before pressing Calculate. Here
the analysis is derived from the profile through a cached function keyed on the
profile's own contents, so moving a slider recomputes exactly once and every
view can ask for the current analysis without guarding for its absence.
"""

from __future__ import annotations

import json
from dataclasses import replace

import streamlit as st

from cloud_cost_analyzer.ai.models import AIReport
from cloud_cost_analyzer.core.engine import Analysis, AnalysisEngine
from cloud_cost_analyzer.core.profiles import PRESETS, preset_profile
from cloud_cost_analyzer.core.settings import Settings, get_settings
from cloud_cost_analyzer.core.usage import UsageProfile

# Re-exported so views can keep importing them from the UI state module.
__all__ = ["PRESETS", "preset_profile", "profile", "set_profile", "get_analysis"]

PROFILE_KEY = "usage_profile"
LIVE_PRICING_KEY = "live_pricing"
AI_REPORT_KEY = "ai_report"
AI_CACHE_KEY = "ai_cache"
DIRTY_KEY = "profile_dirty"


# --- Cached analysis -------------------------------------------------------


@st.cache_data(show_spinner=False, max_entries=64)
def _analyze_cached(profile_json: str, live_pricing: bool) -> Analysis:
    """Keyed on the serialised profile, so identical inputs never recompute.

    ``live_pricing`` participates in the key so toggling pricing mode
    invalidates cleanly rather than serving a stale offline result.
    """
    profile = UsageProfile.from_dict(json.loads(profile_json))
    settings = replace(get_settings(), live_pricing=live_pricing)
    return AnalysisEngine(settings).analyze(profile)


def session_settings() -> Settings:
    """Base settings with this session's pricing-mode choice applied."""
    base = get_settings()
    live = st.session_state.get(LIVE_PRICING_KEY, base.live_pricing)
    return base if live == base.live_pricing else replace(base, live_pricing=live)


def get_analysis(profile: UsageProfile, settings: Settings | None = None) -> Analysis:
    settings = settings or session_settings()
    payload = json.dumps(profile.to_dict(), sort_keys=True, default=str)
    return _analyze_cached(payload, settings.live_pricing)


# --- Session helpers -------------------------------------------------------


def init_state(default_preset: str = "Growth-stage SaaS") -> None:
    if PROFILE_KEY not in st.session_state:
        st.session_state[PROFILE_KEY] = preset_profile(default_preset)
    if AI_CACHE_KEY not in st.session_state:
        st.session_state[AI_CACHE_KEY] = {}


def profile() -> UsageProfile:
    init_state()
    return st.session_state[PROFILE_KEY]


def set_profile(new_profile: UsageProfile) -> None:
    st.session_state[PROFILE_KEY] = new_profile
    st.session_state.pop(AI_REPORT_KEY, None)


def ai_report() -> AIReport | None:
    return st.session_state.get(AI_REPORT_KEY)


def set_ai_report(report: AIReport | None) -> None:
    if report is None:
        st.session_state.pop(AI_REPORT_KEY, None)
    else:
        st.session_state[AI_REPORT_KEY] = report


def ai_cache() -> dict[str, AIReport]:
    init_state()
    return st.session_state[AI_CACHE_KEY]


def import_profile(raw: bytes | str) -> UsageProfile:
    """Load a usage profile from an uploaded JSON file."""
    text = raw.decode("utf-8") if isinstance(raw, bytes) else raw
    return UsageProfile.from_dict(json.loads(text))


def export_profile(current: UsageProfile) -> str:
    return json.dumps(current.to_dict(), indent=2, default=str)
