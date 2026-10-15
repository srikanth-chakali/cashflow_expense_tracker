"""
CashFlow – Track Smarter | Streamlit App
Main entry point
"""
import streamlit as st

# MUST be first Streamlit command
st.set_page_config(
    page_title="CashFlow – Track Smarter",
    page_icon="₹",
    layout="wide",
    initial_sidebar_state="expanded",
    menu_items={
        "Get Help": None,
        "Report a bug": None,
        "About": "CashFlow – Track Smarter | Personal Finance Platform",
    },
)

# Internal imports (after set_page_config)
from modules.auth import show_auth_page
from modules.styles import inject_global_styles
from modules.session_state import init_session

# Initialize session state defaults
init_session()

# Inject global CSS
inject_global_styles()

# ─── ROUTING ──────────────────────────────────────
if not st.session_state.get("authenticated"):
    show_auth_page()
else:
    # Import pages only after login (avoids heavy imports at startup)
    from modules.sidebar import show_sidebar
    from modules.router import route_page

    page = show_sidebar()
    route_page(page)

