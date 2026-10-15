"""Session state initialisation."""
import streamlit as st


def init_session():
    defaults = {
        "authenticated": False,
        "user_id": None,
        "username": None,
        "page": "Dashboard",
        "theme": "dark",
        "edit_expense_id": None,
        "edit_income_id": None,
    }
    for k, v in defaults.items():
        if k not in st.session_state:
            st.session_state[k] = v

