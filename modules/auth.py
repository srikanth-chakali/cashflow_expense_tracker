"""Authentication page – login + register."""
import streamlit as st
import bcrypt
from modules.db import init_db, fetchone_dict, execute


def show_auth_page():
    init_db()

    # ── Logo header ──────────────────────────────────────
    st.markdown("""
    <div style="text-align:center; padding: 40px 0 28px;">
      <div style="display:inline-flex;align-items:center;gap:14px;">
        <div style="width:52px;height:52px;background:linear-gradient(135deg,#00ffa3,#8b5cf6);border-radius:14px;display:flex;align-items:center;justify-content:center;font-size:1.4rem;font-weight:800;color:#05070f;box-shadow:0 0 0 1px rgba(0,255,163,0.3),0 8px 24px rgba(0,255,163,0.2);">₹</div>
        <div style="text-align:left;">
          <div style="font-family:'Syne',sans-serif;font-size:1.7rem;font-weight:800;color:#f8fafc;letter-spacing:-0.03em;line-height:1;">CASHFLOW</div>
          <div style="font-family:'JetBrains Mono',monospace;font-size:0.6rem;color:#00ffa3;letter-spacing:0.18em;text-transform:uppercase;">Track Smarter</div>
        </div>
      </div>
    </div>
    """, unsafe_allow_html=True)

    # ── Card ─────────────────────────────────────────────
    col1, col2, col3 = st.columns([1, 1.4, 1])
    with col2:
        tab_login, tab_register = st.tabs(["🔑  Login", "✨  Create Account"])

        with tab_login:
            _login_form()

        with tab_register:
            _register_form()

    st.markdown("""
    <div style="text-align:center;margin-top:40px;font-size:0.72rem;color:#475569;font-family:'JetBrains Mono',monospace;letter-spacing:0.1em;">
      CASHFLOW — Your financial clarity engine
    </div>
    """, unsafe_allow_html=True)


def _login_form():
    with st.form("login_form", clear_on_submit=False):
        st.markdown("#### Sign in to your vault")
        username = st.text_input("Username", placeholder="your username")
        password = st.text_input("Password", type="password", placeholder="••••••••")
        submit = st.form_submit_button("Login →", type="primary", use_container_width=True)

    if submit:
        if not username or not password:
            st.error("Please fill in all fields.")
            return
        user = fetchone_dict("SELECT id, username, password FROM users WHERE username = %s", (username,))
        if user and bcrypt.checkpw(password.encode(), user["password"].encode()):
            st.session_state.authenticated = True
            st.session_state.user_id = user["id"]
            st.session_state.username = user["username"]
            st.success("Welcome back! 🎉")
            st.rerun()
        else:
            st.error("Invalid username or password.")


def _register_form():
    with st.form("register_form", clear_on_submit=True):
        st.markdown("#### Create your free account")
        username = st.text_input("Choose a username", placeholder="e.g. pooja_2026")
        password = st.text_input("Password", type="password", placeholder="at least 6 characters")
        confirm = st.text_input("Confirm password", type="password", placeholder="repeat password")
        submit = st.form_submit_button("Create Account →", type="primary", use_container_width=True)

    if submit:
        if not username or not password:
            st.error("All fields are required.")
            return
        if len(password) < 6:
            st.error("Password must be at least 6 characters.")
            return
        if password != confirm:
            st.error("Passwords do not match.")
            return
        existing = fetchone_dict("SELECT id FROM users WHERE username = %s", (username,))
        if existing:
            st.error("Username already taken. Choose another.")
            return
        hashed = bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()
        execute("INSERT INTO users (username, password) VALUES (%s, %s)", (username, hashed))
        st.success("Account created! Switch to Login to sign in. 🎉")

