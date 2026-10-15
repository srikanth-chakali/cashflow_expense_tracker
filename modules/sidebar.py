"""Sidebar navigation."""
import streamlit as st

PAGES = [
    ("📊", "Dashboard"),
    ("💸", "Transactions"),
    ("🎯", "Budget"),
    ("🏆", "Savings Goals"),
    ("🔁", "Recurring"),
    ("🤖", "AI Insights"),
    ("📄", "Reports"),
    ("⚙️", "Settings"),
]


def show_sidebar() -> str:
    with st.sidebar:
        # Logo
        st.markdown("""
        <div class="cf-logo-bar">
          <div class="cf-logo-mark">₹</div>
          <div>
            <div class="cf-logo-title">CASHFLOW</div>
            <div class="cf-logo-sub">Track Smarter</div>
          </div>
        </div>
        """, unsafe_allow_html=True)

        # User greeting
        uname = st.session_state.get("username", "Friend")
        st.markdown(f"""
        <div style="background:rgba(255,255,255,0.04);border:1px solid rgba(255,255,255,0.08);
                    border-radius:10px;padding:10px 14px;margin-bottom:18px;font-size:0.82rem;color:#94a3b8;">
          Welcome back, <strong style="color:#f1f5f9;">{uname}</strong> 👋
        </div>
        """, unsafe_allow_html=True)

        # Navigation
        st.markdown("<div style='font-size:0.65rem;font-weight:700;letter-spacing:0.1em;color:#475569;text-transform:uppercase;margin-bottom:8px;'>Navigation</div>", unsafe_allow_html=True)

        current = st.session_state.get("page", "Dashboard")
        for icon, label in PAGES:
            is_active = current == label
            btn_style = "nav-active" if is_active else ""
            col = st.container()
            with col:
                if is_active:
                    st.markdown(f"""
                    <div style="background:rgba(0,255,163,0.07);border:1px solid rgba(0,255,163,0.18);
                                border-radius:10px;padding:9px 14px;margin-bottom:4px;display:flex;
                                align-items:center;gap:10px;font-size:0.88rem;font-weight:600;color:#00ffa3;">
                      {icon} {label}
                    </div>
                    """, unsafe_allow_html=True)
                else:
                    if st.button(f"{icon}  {label}", key=f"nav_{label}", use_container_width=True):
                        st.session_state.page = label
                        st.rerun()

        # Divider
        st.markdown("<hr style='border:none;border-top:1px solid rgba(255,255,255,0.07);margin:14px 0;'>", unsafe_allow_html=True)

        # Logout
        if st.button("⏻  Logout", use_container_width=True, key="sidebar_logout"):
            for k in ["authenticated", "user_id", "username", "page"]:
                st.session_state[k] = None if k != "authenticated" else False
            st.session_state.page = "Dashboard"
            st.rerun()

        # Footer
        st.markdown("""
        <div style="font-family:'JetBrains Mono',monospace;font-size:0.58rem;color:#334155;
                    text-align:center;margin-top:24px;letter-spacing:0.08em;">
          CASHFLOW v2.0 · TRACK SMARTER
        </div>
        """, unsafe_allow_html=True)

    return st.session_state.get("page", "Dashboard")

