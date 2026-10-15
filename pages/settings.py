"""Settings page – account management and preferences."""
import streamlit as st
import bcrypt
from modules.db import fetchall_dict, execute


def show_settings():
    uid = st.session_state.user_id
    uname = st.session_state.get("username", "")

    st.markdown("""
    <div class="cf-section-title">⚙️ Settings</div>
    <div class="cf-section-sub">Manage your account, preferences and data</div>
    """, unsafe_allow_html=True)

    tab_acc, tab_data, tab_db = st.tabs(["👤 Account", "🗄 Data Management", "🔧 Database"])

    with tab_acc:
        _account_settings(uid, uname)

    with tab_data:
        _data_management(uid)

    with tab_db:
        _db_settings()


def _account_settings(uid, uname):
    st.markdown("### 👤 Account Information")
    st.markdown(f"""
    <div style="background:rgba(255,255,255,0.03);border:1px solid rgba(255,255,255,0.08);
                border-radius:14px;padding:18px 22px;margin-bottom:18px;">
      <div style="font-size:0.75rem;color:#475569;text-transform:uppercase;letter-spacing:0.08em;margin-bottom:4px;">Username</div>
      <div style="font-size:1.1rem;font-weight:700;color:#f1f5f9;">{uname}</div>
    </div>
    """, unsafe_allow_html=True)

    st.markdown("### 🔑 Change Password")
    with st.form("change_pwd"):
        current_pwd = st.text_input("Current Password", type="password")
        new_pwd = st.text_input("New Password", type="password")
        confirm_pwd = st.text_input("Confirm New Password", type="password")
        submitted = st.form_submit_button("Update Password", type="primary")

    if submitted:
        if len(new_pwd) < 6:
            st.error("New password must be at least 6 characters.")
            return
        if new_pwd != confirm_pwd:
            st.error("Passwords do not match.")
            return
        user = fetchall_dict("SELECT password FROM users WHERE id=%s", (uid,))
        if not user:
            st.error("User not found.")
            return
        if bcrypt.checkpw(current_pwd.encode(), user[0]["password"].encode()):
            hashed = bcrypt.hashpw(new_pwd.encode(), bcrypt.gensalt()).decode()
            execute("UPDATE users SET password=%s WHERE id=%s", (hashed, uid))
            st.success("Password updated successfully! ✅")
        else:
            st.error("Current password is incorrect.")


def _data_management(uid):
    st.markdown("### 🗄 Your Data Statistics")

    exp_count = fetchall_dict("SELECT COUNT(*) as c FROM expenses WHERE user_id=%s", (uid,))
    inc_count = fetchall_dict("SELECT COUNT(*) as c FROM income WHERE user_id=%s", (uid,))
    bud_count = fetchall_dict("SELECT COUNT(*) as c FROM budgets WHERE user_id=%s", (uid,))
    goal_count = fetchall_dict("SELECT COUNT(*) as c FROM savings_goals WHERE user_id=%s", (uid,))

    mc1, mc2, mc3, mc4 = st.columns(4)
    with mc1: st.metric("Expenses", exp_count[0]["c"] if exp_count else 0)
    with mc2: st.metric("Income Records", inc_count[0]["c"] if inc_count else 0)
    with mc3: st.metric("Budgets", bud_count[0]["c"] if bud_count else 0)
    with mc4: st.metric("Savings Goals", goal_count[0]["c"] if goal_count else 0)

    st.markdown("---")
    st.markdown("### ⚠️ Danger Zone")

    with st.expander("🗑 Delete All My Data", expanded=False):
        st.error("This will permanently delete ALL your expenses, income, budgets and goals. This cannot be undone!")
        confirm = st.text_input("Type **DELETE** to confirm", key="delete_confirm")
        if st.button("🗑 Permanently Delete All Data", type="primary"):
            if confirm == "DELETE":
                execute("DELETE FROM expenses WHERE user_id=%s", (uid,))
                execute("DELETE FROM income WHERE user_id=%s", (uid,))
                execute("DELETE FROM budgets WHERE user_id=%s", (uid,))
                execute("DELETE FROM savings_goals WHERE user_id=%s", (uid,))
                execute("DELETE FROM recurring_transactions WHERE user_id=%s", (uid,))
                st.success("All data deleted.")
                st.rerun()
            else:
                st.error("Type DELETE (all caps) to confirm.")


def _db_settings():
    st.markdown("### 🔧 Database Configuration")

    import os
    db_mode = "MySQL" if os.getenv("MYSQL_HOST") else "SQLite (local)"
    st.markdown(f"""
    <div style="background:rgba(255,255,255,0.03);border:1px solid rgba(255,255,255,0.08);
                border-radius:14px;padding:18px 22px;margin-bottom:14px;">
      <div style="font-size:0.75rem;color:#475569;text-transform:uppercase;margin-bottom:4px;">Current Database</div>
      <div style="font-size:1rem;font-weight:700;color:#00ffa3;">{db_mode}</div>
    </div>
    """, unsafe_allow_html=True)

    st.markdown("""
    **To use MySQL, add these to your `.env` file:**
    ```
    MYSQL_HOST=localhost
    MYSQL_PORT=3306
    MYSQL_DB=cashflow
    MYSQL_USER=root
    MYSQL_PASSWORD=your_password
    ```
    **To use Gemini AI (for smarter responses), add:**
    ```
    GEMINI_API_KEY=your_gemini_api_key
    ```
    Then restart the app.
    """)

    from pathlib import Path
    db_path = Path(__file__).resolve().parent.parent / "cashflow.db"
    if db_path.exists():
        size_kb = db_path.stat().st_size / 1024
        st.info(f"📦 SQLite database size: **{size_kb:.1f} KB** at `{db_path}`")

