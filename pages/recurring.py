"""Recurring transactions – manage regular expenses, income and bill reminders."""
import streamlit as st
import pandas as pd
from datetime import date, datetime, timedelta
from modules.db import fetchall_dict, execute

CATEGORIES = ["Food","Transport","Shopping","Bills","Utilities","Entertainment","Healthcare","Education","Investment","Salary","Other"]
FREQUENCIES = ["daily","weekly","monthly","quarterly","yearly"]


def show_recurring():
    uid = st.session_state.user_id

    st.markdown("""
    <div class="cf-section-title">🔁 Recurring Transactions</div>
    <div class="cf-section-sub">Manage regular bills, subscriptions, salary and auto-log reminders</div>
    """, unsafe_allow_html=True)

    recurrings = fetchall_dict(
        "SELECT * FROM recurring_transactions WHERE user_id=%s ORDER BY next_date ASC", (uid,)
    )

    # ── Due today alerts ───────────────────────────────────────────────
    today_str = str(date.today())
    due_today = [r for r in recurrings if r.get("next_date") and str(r["next_date"])[:10] <= today_str and r.get("active", 1)]
    if due_today:
        st.warning(f"🔔 **{len(due_today)} recurring transaction(s) are due today!** Review below and log them.")

    # ── Add Recurring ─────────────────────────────────────────────────
    with st.expander("➕ Add Recurring Transaction", expanded=not recurrings):
        with st.form("rec_form"):
            c1, c2 = st.columns(2)
            with c1:
                rtype = st.selectbox("Type", ["expense","income"])
                rcategory = st.selectbox("Category / Source", CATEGORIES)
            with c2:
                ramt = st.number_input("Amount (₹)", min_value=1.0, step=50.0)
                rfreq = st.selectbox("Frequency", FREQUENCIES)
            rdesc = st.text_input("Description", placeholder="e.g. Netflix ₹299, Gym membership")
            rnext = st.date_input("First / Next Date", value=date.today())
            submitted = st.form_submit_button("🔁 Add Recurring", type="primary")

        if submitted:
            execute(
                "INSERT INTO recurring_transactions (user_id,type,category,amount,description,frequency,next_date,active) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
                (uid, rtype, rcategory, ramt, rdesc, rfreq, str(rnext), 1)
            )
            st.success("Recurring transaction added!")
            st.rerun()

    if not recurrings:
        st.info("No recurring transactions set up yet.")
        return

    # ── List ──────────────────────────────────────────────────────────
    active = [r for r in recurrings if r.get("active", 1)]
    inactive = [r for r in recurrings if not r.get("active", 1)]

    st.markdown(f"### 📋 Active ({len(active)})")
    _render_recurring_list(active, uid)

    if inactive:
        with st.expander(f"⏸ Paused ({len(inactive)})"):
            _render_recurring_list(inactive, uid, paused=True)


def _render_recurring_list(items, uid, paused=False):
    if not items:
        st.info("None.")
        return

    today = date.today()
    for r in items:
        is_due = r.get("next_date") and str(r["next_date"])[:10] <= str(today)
        border_color = "#f43f5e" if is_due else "rgba(255,255,255,0.08)"
        type_color = "#00ffa3" if r["type"] == "income" else "#f472b6"
        sign = "+" if r["type"] == "income" else "-"

        c1, c2, c3 = st.columns([3, 1, 1.2])
        with c1:
            st.markdown(f"""
            <div style="background:rgba(255,255,255,0.03);border:1px solid {border_color};
                        border-radius:12px;padding:13px 16px;margin-bottom:6px;">
              <div style="display:flex;justify-content:space-between;align-items:center;">
                <div>
                  <span style="font-size:0.85rem;font-weight:700;color:#f1f5f9;">{r.get('description') or r.get('category','')}</span>
                  <span class="cf-badge cf-badge-purple" style="margin-left:8px;">{r.get('category','')}</span>
                  <span style="font-size:0.7rem;color:#64748b;margin-left:6px;">· {r.get('frequency','monthly').upper()}</span>
                </div>
                <div style="font-family:'JetBrains Mono',monospace;font-size:0.95rem;font-weight:700;color:{type_color};">
                  {sign}₹{float(r['amount']):,.0f}
                </div>
              </div>
              <div style="font-size:0.7rem;color:{'#f43f5e' if is_due else '#475569'};margin-top:5px;">
                {'🔴 DUE TODAY' if is_due else '📅 Next: ' + str(r.get('next_date',''))[:10]}
              </div>
            </div>
            """, unsafe_allow_html=True)
        with c2:
            if is_due and st.button("✅ Log Now", key=f"log_{r['id']}", type="primary"):
                _log_recurring(r, uid)
                st.rerun()
        with c3:
            action = "▶ Resume" if paused else "⏸ Pause"
            if st.button(action, key=f"pause_{r['id']}"):
                new_active = 0 if not paused else 1
                execute("UPDATE recurring_transactions SET active=%s WHERE id=%s AND user_id=%s",
                        (new_active, int(r["id"]), uid))
                st.rerun()
            if st.button("🗑", key=f"del_rec_{r['id']}", help="Delete"):
                execute("DELETE FROM recurring_transactions WHERE id=%s AND user_id=%s",
                        (int(r["id"]), uid))
                st.rerun()


def _log_recurring(r, uid):
    """Log a recurring transaction and advance its next_date."""
    if r["type"] == "expense":
        execute(
            "INSERT INTO expenses (user_id,expense_date,category,payment,amount,description,is_recurring) VALUES (%s,%s,%s,%s,%s,%s,%s)",
            (uid, str(date.today()), r.get("category",""), "Auto-Recurring", float(r["amount"]), r.get("description",""), 1)
        )
    else:
        execute(
            "INSERT INTO income (user_id,amount,source,date,note,is_recurring) VALUES (%s,%s,%s,%s,%s,%s)",
            (uid, float(r["amount"]), r.get("category",""), str(date.today()), r.get("description",""), 1)
        )

    # Advance next_date
    freq = r.get("frequency", "monthly")
    try:
        current = datetime.strptime(str(r["next_date"])[:10], "%Y-%m-%d").date()
    except Exception:
        current = date.today()

    delta_map = {"daily": timedelta(days=1), "weekly": timedelta(weeks=1),
                 "monthly": timedelta(days=30), "quarterly": timedelta(days=91),
                 "yearly": timedelta(days=365)}
    next_d = current + delta_map.get(freq, timedelta(days=30))
    execute("UPDATE recurring_transactions SET next_date=%s WHERE id=%s AND user_id=%s",
            (str(next_d), int(r["id"]), uid))
    st.success(f"Logged ₹{float(r['amount']):,.0f} {r['type']}. Next due: {next_d}")

