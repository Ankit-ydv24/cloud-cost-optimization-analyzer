"""Design tokens and the global stylesheet.

The categorical palette is the validated dark-mode set: it clears the lightness
band, chroma floor, adjacent-pair CVD separation (worst ΔE 8.4), normal-vision
floor (worst ΔE 19.3) and 3:1 contrast against the ``SURFACE`` value below.
Changing a hex here means re-running the palette validator against ``SURFACE``.

Slots are assigned to services by *identity*, never by rank, so filtering the
service list never repaints the survivors.
"""

from __future__ import annotations

# -- Surfaces & ink ---------------------------------------------------------
PAGE = "#0e131d"
SURFACE = "#141a26"
SURFACE_RAISED = "#1a2130"
BORDER = "#222c3d"
BORDER_STRONG = "#2e3a4f"
GRID = "#222c3d"

INK = "#f2f5f9"
INK_SOFT = "#9dabc2"
INK_MUTED = "#64748b"
INK_FAINT = "#4a5772"

# -- Categorical series (validated dark steps) ------------------------------
SERIES = (
    "#3987e5",  # blue
    "#d95926",  # orange
    "#199e70",  # aqua
    "#c98500",  # yellow
    "#d55181",  # magenta
    "#008300",  # green
    "#9085e9",  # violet
    "#e66767",  # red
)

# Fixed service -> slot map. Colour follows the entity, not its position.
SERVICE_COLORS = {
    "EC2": SERIES[0],
    "EBS": SERIES[1],
    "S3": SERIES[2],
    "LAMBDA": SERIES[3],
    "RDS": SERIES[4],
    "ELB": SERIES[5],
    "CLOUDFRONT": SERIES[6],
    "GLOBAL": SERIES[7],
}

CATEGORY_COLORS = {
    "Purchasing": SERIES[0],
    "Rightsizing": SERIES[1],
    "Storage tiering": SERIES[2],
    "Waste elimination": SERIES[3],
    "Architecture": SERIES[4],
    "Scheduling": SERIES[5],
    "Networking": SERIES[6],
    "Reliability": SERIES[7],
}

# -- Status (reserved; never reused as a series colour) ---------------------
STATUS = {
    "good": "#0ca30c",
    "warning": "#fab219",
    "serious": "#ec835a",
    "critical": "#d03b3b",
}

# Sequential ramp (one hue, light -> dark) for magnitude encoding.
SEQUENTIAL = ("#cde2fb", "#9ec5f4", "#6da7ec", "#3987e5", "#256abf", "#184f95", "#0d366b")

FONT_STACK = "'Inter', system-ui, -apple-system, 'Segoe UI', sans-serif"


def service_color(service: str) -> str:
    return SERVICE_COLORS.get(service, SERIES[0])


def category_color(category: str) -> str:
    return CATEGORY_COLORS.get(category, SERIES[0])


def score_status(score: float) -> str:
    """Efficiency score -> status token."""
    if score >= 85:
        return "good"
    if score >= 70:
        return "warning"
    if score >= 50:
        return "serious"
    return "critical"


CSS = f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap');

html, body, [class*="css"], .stApp {{ font-family: {FONT_STACK} !important; }}
.stApp {{ background: {PAGE} !important; }}
#MainMenu, footer, header {{ visibility: hidden; }}
.block-container {{ padding-top: 1.4rem !important; padding-bottom: 3rem !important; max-width: 1500px; }}

/* ---------- Sidebar ---------- */
section[data-testid="stSidebar"] {{
  background: {SURFACE} !important;
  border-right: 1px solid {BORDER} !important;
}}
section[data-testid="stSidebar"] .block-container {{ padding-top: 1rem !important; }}
section[data-testid="stSidebar"] label,
section[data-testid="stSidebar"] .stMarkdown p {{
  color: {INK_SOFT} !important; font-size: 12.5px !important;
}}
section[data-testid="stSidebar"] details {{
  background: {SURFACE_RAISED} !important;
  border: 1px solid {BORDER} !important;
  border-radius: 10px !important;
  margin-bottom: 8px !important;
}}
section[data-testid="stSidebar"] details summary {{ font-size: 13px !important; font-weight: 600 !important; }}

/* ---------- Buttons ---------- */
.stButton > button, .stDownloadButton > button {{
  background: {SERIES[0]} !important;
  color: #ffffff !important;
  border: 1px solid {SERIES[0]} !important;
  border-radius: 9px !important;
  font-weight: 600 !important;
  font-size: 13.5px !important;
  padding: 9px 16px !important;
  transition: filter .15s ease, transform .05s ease !important;
  box-shadow: none !important;
}}
.stButton > button:hover, .stDownloadButton > button:hover {{ filter: brightness(1.12) !important; }}
.stButton > button:active {{ transform: translateY(1px) !important; }}
.stButton > button[kind="secondary"] {{
  background: transparent !important;
  color: {INK_SOFT} !important;
  border: 1px solid {BORDER_STRONG} !important;
}}
.stButton > button[kind="secondary"]:hover {{ color: {INK} !important; border-color: {SERIES[0]} !important; }}

/* ---------- Tabs ---------- */
.stTabs [data-baseweb="tab-list"] {{
  gap: 2px; background: {SURFACE}; padding: 5px; border-radius: 11px;
  border: 1px solid {BORDER}; margin-bottom: 18px; flex-wrap: wrap;
}}
.stTabs [data-baseweb="tab"] {{
  height: 36px; padding: 0 15px; border-radius: 8px;
  color: {INK_MUTED}; font-size: 13.5px; font-weight: 600; background: transparent;
}}
.stTabs [data-baseweb="tab"]:hover {{ color: {INK_SOFT}; background: {SURFACE_RAISED}; }}
.stTabs [aria-selected="true"] {{ background: {SURFACE_RAISED} !important; color: {INK} !important; }}
.stTabs [data-baseweb="tab-highlight"], .stTabs [data-baseweb="tab-border"] {{ display: none; }}

/* ---------- Bordered containers become cards ---------- */
div[data-testid="stVerticalBlockBorderWrapper"] {{
  background: {SURFACE};
  border: 1px solid {BORDER} !important;
  border-radius: 13px !important;
}}

/* ---------- Typography ---------- */
h1, h2, h3, h4 {{ color: {INK} !important; letter-spacing: -0.015em; }}
p, .stMarkdown p, li {{ color: {INK_SOFT} !important; font-size: 14px; line-height: 1.65; }}
.stMarkdown strong {{ color: {INK} !important; }}
code {{ background: {SURFACE_RAISED} !important; color: {SERIES[0]} !important;
        padding: 1px 6px !important; border-radius: 5px !important; font-size: 12.5px !important; }}
hr {{ border-color: {BORDER} !important; margin: 1.5rem 0 !important; }}

/* ---------- Inputs ---------- */
.stSelectbox div[data-baseweb="select"] > div,
.stTextInput input, .stNumberInput input {{
  background: {SURFACE_RAISED} !important;
  border-color: {BORDER_STRONG} !important;
  color: {INK} !important;
  font-size: 13.5px !important;
}}
div[data-baseweb="popover"] li {{ font-size: 13.5px !important; }}
.stSlider [data-baseweb="slider"] div[role="slider"] {{ background: {SERIES[0]} !important; }}
div[data-testid="stMetricValue"] {{ color: {INK} !important; }}

/* ---------- Dataframes ---------- */
div[data-testid="stDataFrame"] {{ border: 1px solid {BORDER} !important; border-radius: 10px !important; }}

/* ---------- Custom primitives ---------- */
.cl-kpi {{
  background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 13px;
  padding: 15px 17px 16px; position: relative; overflow: hidden; height: 100%;
}}
.cl-kpi::before {{ content:''; position:absolute; top:0; left:0; right:0; height:2px; background: var(--accent); }}
.cl-kpi-label {{
  font-size: 10px; font-weight: 700; color: {INK_FAINT};
  text-transform: uppercase; letter-spacing: .1em; margin-bottom: 7px;
}}
.cl-kpi-value {{ font-size: 27px; font-weight: 700; color: {INK}; line-height: 1.12; }}
.cl-kpi-sub {{ font-size: 11.5px; color: {INK_MUTED}; margin-top: 5px; line-height: 1.4; }}

.cl-eyebrow {{
  font-size: 10px; font-weight: 700; color: {INK_FAINT};
  text-transform: uppercase; letter-spacing: .1em; margin-bottom: 4px;
}}
.cl-section-title {{
  font-size: 14.5px; font-weight: 700; color: {INK};
  display: flex; align-items: center; gap: 8px; margin: 0 0 3px;
}}
.cl-section-sub {{ font-size: 12px; color: {INK_MUTED}; margin: 0 0 12px; line-height: 1.5; }}
.cl-dot {{ width: 7px; height: 7px; border-radius: 50%; display: inline-block; flex: none; }}

.cl-chip {{
  display: inline-flex; align-items: center; gap: 5px;
  padding: 3px 9px; border-radius: 20px; font-size: 11px; font-weight: 600;
  border: 1px solid transparent; white-space: nowrap;
}}

.cl-bar-track {{ height: 8px; background: {BORDER}; border-radius: 4px; overflow: hidden; }}
.cl-bar-fill {{ height: 8px; border-radius: 4px; transition: width .35s ease; }}

.cl-rec {{
  border: 1px solid {BORDER}; border-left: 3px solid var(--accent);
  border-radius: 0 11px 11px 0; background: {SURFACE};
  padding: 13px 16px; margin-bottom: 9px;
}}
.cl-rec-head {{ display:flex; justify-content:space-between; align-items:flex-start; gap:14px; margin-bottom:6px; }}
.cl-rec-title {{ font-size: 14px; font-weight: 650; color: {INK}; line-height: 1.35; }}
.cl-rec-amount {{ font-size: 15px; font-weight: 700; color: {STATUS['good']}; white-space: nowrap; }}
.cl-rec-body {{ font-size: 12.5px; color: {INK_SOFT}; line-height: 1.6; margin-bottom: 8px; }}
.cl-rec-meta {{ display:flex; gap:6px; flex-wrap: wrap; }}

.cl-empty {{
  border: 1px dashed {BORDER_STRONG}; border-radius: 13px;
  padding: 40px 28px; text-align: center; background: {SURFACE};
}}
.cl-empty-title {{ font-size: 16px; font-weight: 650; color: {INK}; margin-bottom: 6px; }}
.cl-empty-body {{ font-size: 13px; color: {INK_MUTED}; max-width: 460px; margin: 0 auto; line-height: 1.6; }}

.cl-note {{
  border: 1px solid {BORDER}; border-left: 3px solid var(--accent);
  border-radius: 0 9px 9px 0; background: {SURFACE_RAISED};
  padding: 11px 14px; font-size: 12.5px; color: {INK_SOFT}; line-height: 1.6;
}}

.cl-report {{ font-size: 14px; color: {INK_SOFT}; line-height: 1.75; }}
.cl-report h3 {{ font-size: 15px !important; margin: 20px 0 8px !important; }}
.cl-report strong {{ color: {INK}; font-weight: 650; }}

.cl-kv {{ display:flex; justify-content:space-between; gap:12px;
          padding: 6px 0; border-bottom: 1px solid {BORDER}; font-size: 12.5px; }}
.cl-kv:last-child {{ border-bottom: none; }}
.cl-kv-k {{ color: {INK_MUTED}; }}
.cl-kv-v {{ color: {INK}; font-weight: 600; font-variant-numeric: tabular-nums; }}
</style>
"""


def chip(text: str, color: str, subtle: bool = True) -> str:
    """An inline status/label pill."""
    if subtle:
        return (
            f'<span class="cl-chip" style="background:{color}1f;color:{color};'
            f'border-color:{color}3d">{text}</span>'
        )
    return f'<span class="cl-chip" style="background:{color};color:#fff">{text}</span>'


EFFORT_COLORS = {"Low": STATUS["good"], "Medium": STATUS["warning"], "High": STATUS["critical"]}
RISK_COLORS = {"Low": STATUS["good"], "Medium": STATUS["warning"], "High": STATUS["critical"]}
