"""Global CSS styles injected into Streamlit."""
import streamlit as st


DARK_CSS = """
<style>
/* ── Google Fonts ──────────────────────── */
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700;800&family=JetBrains+Mono:wght@400;500;600;700&family=Syne:wght@700;800&display=swap');

/* ── Root variables ─────────────────────── */
:root {
  --bg: #05070f;
  --bg2: #080d1a;
  --bg3: #0c1122;
  --surface: rgba(255,255,255,0.035);
  --surface2: rgba(255,255,255,0.06);
  --border: rgba(255,255,255,0.08);
  --border2: rgba(255,255,255,0.14);
  --green: #00ffa3;
  --purple: #8b5cf6;
  --pink: #f472b6;
  --cyan: #22d3ee;
  --amber: #fbbf24;
  --red: #f43f5e;
  --text: #f1f5f9;
  --text2: #94a3b8;
  --text3: #475569;
  --r: 12px;
  --rl: 16px;
  --rx: 20px;
  --ease: cubic-bezier(0.16,1,0.3,1);
}

/* ── Base ────────────────────────────────── */
html, body, [data-testid="stAppViewContainer"] {
  background: var(--bg) !important;
  font-family: 'Inter', sans-serif !important;
  color: var(--text) !important;
}
[data-testid="stApp"] {
  background: var(--bg) !important;
  background-image:
    radial-gradient(ellipse 90% 60% at 15% -5%, rgba(139,92,246,0.12) 0%, transparent 55%),
    radial-gradient(ellipse 70% 50% at 85% 105%, rgba(0,255,163,0.07) 0%, transparent 55%);
  background-attachment: fixed !important;
}

/* ── Sidebar ─────────────────────────────── */
[data-testid="stSidebar"] {
  background: var(--bg2) !important;
  border-right: 1px solid var(--border) !important;
}
[data-testid="stSidebar"] * { color: var(--text2) !important; }
[data-testid="stSidebar"] .stButton > button {
  width: 100%;
  text-align: left !important;
  background: transparent !important;
  border: 1px solid transparent !important;
  border-radius: var(--r) !important;
  color: var(--text2) !important;
  font-size: 0.88rem !important;
  font-weight: 500 !important;
  padding: 10px 14px !important;
  transition: all 0.2s var(--ease) !important;
}
[data-testid="stSidebar"] .stButton > button:hover {
  background: var(--surface) !important;
  border-color: var(--border) !important;
  color: var(--text) !important;
}

/* ── Metric cards ──────────────────────── */
[data-testid="metric-container"] {
  background: var(--surface) !important;
  border: 1px solid var(--border) !important;
  border-radius: var(--rx) !important;
  padding: 20px !important;
  transition: all 0.25s var(--ease) !important;
}
[data-testid="metric-container"]:hover {
  border-color: var(--border2) !important;
  transform: translateY(-3px) !important;
  box-shadow: 0 16px 40px rgba(0,0,0,0.4) !important;
}
[data-testid="metric-container"] label {
  font-size: 0.68rem !important; font-weight: 700 !important;
  letter-spacing: 0.08em !important; text-transform: uppercase !important;
  color: var(--text3) !important;
}
[data-testid="stMetricValue"] {
  font-family: 'JetBrains Mono', monospace !important;
  font-size: 1.9rem !important; font-weight: 700 !important;
}

/* ── Inputs ──────────────────────────────── */
.stTextInput input, .stNumberInput input, .stDateInput input,
.stSelectbox select, .stTextArea textarea {
  background: var(--bg2) !important;
  border: 1px solid var(--border) !important;
  border-radius: var(--r) !important;
  color: var(--text) !important;
  font-family: 'Inter', sans-serif !important;
  transition: all 0.2s !important;
}
.stTextInput input:focus, .stNumberInput input:focus,
.stTextArea textarea:focus {
  border-color: rgba(0,255,163,0.45) !important;
  box-shadow: 0 0 0 3px rgba(0,255,163,0.1) !important;
}

/* ── Primary button ──────────────────────── */
.stButton > button[kind="primary"], .stFormSubmitButton button {
  background: var(--green) !important;
  color: #05070f !important;
  font-weight: 700 !important;
  border: none !important;
  border-radius: var(--r) !important;
  box-shadow: 0 4px 16px rgba(0,255,163,0.25) !important;
  transition: all 0.2s var(--ease) !important;
}
.stButton > button[kind="primary"]:hover, .stFormSubmitButton button:hover {
  transform: translateY(-2px) !important;
  box-shadow: 0 8px 28px rgba(0,255,163,0.38) !important;
}

/* ── Dataframe ────────────────────────────── */
[data-testid="stDataFrame"] {
  border-radius: var(--rx) !important;
  overflow: hidden !important;
  border: 1px solid var(--border) !important;
}

/* ── Expander ─────────────────────────────── */
.streamlit-expanderHeader {
  background: var(--surface) !important;
  border-radius: var(--r) !important;
  border: 1px solid var(--border) !important;
  color: var(--text) !important;
  font-weight: 600 !important;
}

/* ── Tabs ─────────────────────────────────── */
.stTabs [data-baseweb="tab-list"] {
  background: var(--bg2) !important;
  border-radius: var(--r) !important;
  border: 1px solid var(--border) !important;
  gap: 4px !important;
  padding: 4px !important;
}
.stTabs [data-baseweb="tab"] {
  background: transparent !important;
  border-radius: 8px !important;
  color: var(--text3) !important;
  font-weight: 600 !important;
  font-size: 0.85rem !important;
}
.stTabs [aria-selected="true"] {
  background: var(--surface2) !important;
  color: var(--text) !important;
}

/* ── Progress bar ─────────────────────────── */
.stProgress > div > div {
  background: linear-gradient(90deg, var(--green), var(--purple)) !important;
  border-radius: 999px !important;
}

/* ── Alerts ───────────────────────────────── */
.stSuccess { background: rgba(0,255,163,0.08) !important; border-left: 4px solid var(--green) !important; border-radius: var(--r) !important; }
.stError   { background: rgba(244,63,94,0.08) !important; border-left: 4px solid var(--red) !important; border-radius: var(--r) !important; }
.stWarning { background: rgba(251,191,36,0.08) !important; border-left: 4px solid var(--amber) !important; border-radius: var(--r) !important; }
.stInfo    { background: rgba(34,211,238,0.08) !important; border-left: 4px solid var(--cyan) !important; border-radius: var(--r) !important; }

/* ── Scrollbar ────────────────────────────── */
::-webkit-scrollbar { width: 4px; height: 4px; }
::-webkit-scrollbar-track { background: transparent; }
::-webkit-scrollbar-thumb { background: var(--border2); border-radius: 4px; }

/* ── Hide Streamlit branding ──────────────── */
#MainMenu, footer, header { visibility: hidden; }
[data-testid="stToolbar"] { display: none; }

/* ── Cards ────────────────────────────────── */
.cf-card {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--rx);
  padding: 20px 22px;
  transition: all 0.25s var(--ease);
}
.cf-card:hover {
  border-color: var(--border2);
  box-shadow: 0 16px 40px rgba(0,0,0,0.35);
}

/* ── Section header ───────────────────────── */
.cf-section-title {
  font-family: 'Syne', sans-serif;
  font-size: 1.1rem; font-weight: 800;
  color: var(--text); letter-spacing: -0.02em;
  margin-bottom: 4px;
}
.cf-section-sub {
  font-size: 0.78rem; color: var(--text3);
  margin-bottom: 18px;
}

/* ── Logo bar ─────────────────────────────── */
.cf-logo-bar {
  display: flex; align-items: center; gap: 12px;
  padding: 18px 0 14px;
  border-bottom: 1px solid var(--border);
  margin-bottom: 18px;
}
.cf-logo-mark {
  width: 38px; height: 38px;
  background: linear-gradient(135deg, #00ffa3, #8b5cf6);
  border-radius: 10px;
  display: flex; align-items: center; justify-content: center;
  font-size: 1.1rem; font-weight: 800; color: #05070f;
  box-shadow: 0 0 0 1px rgba(0,255,163,0.3), 0 6px 18px rgba(0,255,163,0.18);
}
.cf-logo-title { font-family: 'Syne', sans-serif; font-size: 1.2rem; font-weight: 800; color: #f8fafc; line-height:1; }
.cf-logo-sub { font-family: 'JetBrains Mono', monospace; font-size: 0.55rem; color: #00ffa3; letter-spacing: 0.18em; text-transform: uppercase; margin-top: 2px; }

/* ── Badge ────────────────────────────────── */
.cf-badge {
  display: inline-flex; align-items: center;
  padding: 3px 10px; border-radius: 999px;
  font-size: 0.7rem; font-weight: 600;
}
.cf-badge-green { background: rgba(0,255,163,0.1); color: #00ffa3; border: 1px solid rgba(0,255,163,0.22); }
.cf-badge-red   { background: rgba(244,63,94,0.1); color: #f43f5e; border: 1px solid rgba(244,63,94,0.22); }
.cf-badge-purple{ background: rgba(139,92,246,0.1); color: #a78bfa; border: 1px solid rgba(139,92,246,0.22); }
.cf-badge-amber { background: rgba(251,191,36,0.1); color: #fbbf24; border: 1px solid rgba(251,191,36,0.22); }

/* ── AI Chat bubble ───────────────────────── */
.cf-bubble-ai   { background: var(--surface2); border: 1px solid var(--border); border-radius: 12px 12px 12px 3px; padding: 10px 14px; font-size: 0.86rem; color: var(--text2); max-width: 88%; }
.cf-bubble-user { background: linear-gradient(135deg,rgba(139,92,246,0.55),rgba(109,40,217,0.65)); border-radius: 12px 12px 3px 12px; padding: 10px 14px; font-size: 0.86rem; color:#fff; max-width:88%; margin-left: auto; }

/* ── Sidebar nav button active ────────────── */
.nav-active > button {
  background: var(--surface2) !important;
  border-color: var(--border2) !important;
  color: var(--green) !important;
}
</style>
"""


def inject_global_styles():
    st.markdown(DARK_CSS, unsafe_allow_html=True)

