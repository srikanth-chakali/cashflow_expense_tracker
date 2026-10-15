"""Transactions page – add, edit, delete, search, filter, export."""
import streamlit as st
import pandas as pd
from datetime import date, datetime
from modules.db import fetchall_dict, execute


CATEGORIES = ["Food","Transport","Shopping","Bills","Utilities","Entertainment","Healthcare","Education","Investment","Other"]
PAYMENTS = ["UPI","Cash","Credit Card","Debit Card","Net Banking"]
INCOME_SOURCES = ["Salary","Freelance","Business","Investment","Gift","Other"]


def show_transactions():
    uid = st.session_state.user_id

    st.markdown("""
    <div class="cf-section-title">💸 Transaction Management</div>
    <div class="cf-section-sub">Add, edit, delete, search and filter all your transactions</div>
    """, unsafe_allow_html=True)

    tab_exp, tab_inc = st.tabs(["💸  Expenses", "💵  Income"])

    with tab_exp:
        _expenses_tab(uid)

    with tab_inc:
        _income_tab(uid)


# ═══════════════ EXPENSES ═══════════════
def _expenses_tab(uid):
    # ── Add / Edit form ────────────────────────────────────────────────
    edit_id = st.session_state.get("edit_expense_id")
    edit_data = None
    if edit_id:
        edit_data = fetchall_dict("SELECT * FROM expenses WHERE id=%s AND user_id=%s", (edit_id, uid))
        edit_data = edit_data[0] if edit_data else None

    with st.expander("➕ " + ("Edit Expense" if edit_data else "Add New Expense"), expanded=bool(edit_data)):
        with st.form("exp_form"):
            c1, c2, c3 = st.columns(3)
            default_date = datetime.strptime(str(edit_data["expense_date"])[:10], "%Y-%m-%d").date() if edit_data else date.today()
            with c1:
                exp_date = st.date_input("Date", value=default_date)
            with c2:
                cat_idx = CATEGORIES.index(edit_data["category"]) if edit_data and edit_data.get("category") in CATEGORIES else 0
                category = st.selectbox("Category", CATEGORIES, index=cat_idx)
            with c3:
                pay_idx = PAYMENTS.index(edit_data["payment"]) if edit_data and edit_data.get("payment") in PAYMENTS else 0
                payment = st.selectbox("Payment Mode", PAYMENTS, index=pay_idx)

            c4, c5 = st.columns(2)
            with c4:
                amount = st.number_input("Amount (₹)", min_value=0.01, value=float(edit_data["amount"]) if edit_data else 1.0, step=1.0)
            with c5:
                desc = st.text_input("Description", value=edit_data.get("description","") if edit_data else "")

            col_s, col_c = st.columns([1,1])
            with col_s:
                submitted = st.form_submit_button("💾 Save Expense" if edit_data else "➕ Add Expense", type="primary")
            with col_c:
                if edit_data and st.form_submit_button("✖ Cancel"):
                    st.session_state.edit_expense_id = None
                    st.rerun()

        if submitted:
            if amount <= 0:
                st.error("Amount must be positive.")
            elif edit_data:
                execute("UPDATE expenses SET expense_date=%s,category=%s,payment=%s,amount=%s,description=%s WHERE id=%s AND user_id=%s",
                        (str(exp_date), category, payment, amount, desc, edit_id, uid))
                st.session_state.edit_expense_id = None
                st.success("Expense updated! ✅")
                st.rerun()
            else:
                execute("INSERT INTO expenses (user_id,expense_date,category,payment,amount,description) VALUES (%s,%s,%s,%s,%s,%s)",
                        (uid, str(exp_date), category, payment, amount, desc))
                st.success("Expense added! ✅")
                st.rerun()

    # ── Filters ────────────────────────────────────────────────────────
    st.markdown("**🔍 Filter & Search**")
    fc1, fc2, fc3, fc4 = st.columns(4)
    with fc1:
        search = st.text_input("Search description", placeholder="e.g. dinner", label_visibility="collapsed")
    with fc2:
        fcat = st.selectbox("Category", ["All"] + CATEGORIES, label_visibility="collapsed")
    with fc3:
        fpay = st.selectbox("Payment", ["All"] + PAYMENTS, label_visibility="collapsed")
    with fc4:
        period_options = ["All Time","This Month","Last 3 Months","Last 6 Months","This Year"]
        period = st.selectbox("Period", period_options, label_visibility="collapsed")

    expenses = fetchall_dict("SELECT * FROM expenses WHERE user_id=%s ORDER BY expense_date DESC", (uid,))
    df = pd.DataFrame(expenses) if expenses else pd.DataFrame()

    if df.empty:
        st.info("No expenses yet. Add your first expense above!")
        return

    df["amount"] = pd.to_numeric(df["amount"], errors="coerce")
    df["expense_date"] = pd.to_datetime(df["expense_date"], errors="coerce")

    # Apply filters
    if search:
        df = df[df["description"].fillna("").str.contains(search, case=False)]
    if fcat != "All":
        df = df[df["category"] == fcat]
    if fpay != "All":
        df = df[df["payment"] == fpay]
    now = datetime.now()
    if period == "This Month":
        df = df[df["expense_date"].dt.month == now.month]
    elif period == "Last 3 Months":
        df = df[df["expense_date"] >= (now - pd.DateOffset(months=3))]
    elif period == "Last 6 Months":
        df = df[df["expense_date"] >= (now - pd.DateOffset(months=6))]
    elif period == "This Year":
        df = df[df["expense_date"].dt.year == now.year]

    # Summary
    col_s1, col_s2, col_s3 = st.columns(3)
    with col_s1:
        st.metric("Total Shown", f"₹{df['amount'].sum():,.0f}")
    with col_s2:
        st.metric("# Transactions", len(df))
    with col_s3:
        st.metric("Avg per txn", f"₹{df['amount'].mean():,.0f}" if len(df) else "₹0")

    # ── Table ──────────────────────────────────────────────────────────
    st.markdown("<div style='margin-top:10px;'></div>", unsafe_allow_html=True)
    for _, row in df.iterrows():
        c1, c2, c3, c4, c5, c6, c7 = st.columns([1.2, 1.5, 1.2, 1.1, 1.5, 0.6, 0.6])
        with c1:
            st.markdown(f"<div style='font-size:0.8rem;color:#94a3b8;'>{str(row['expense_date'])[:10]}</div>", unsafe_allow_html=True)
        with c2:
            st.markdown(f"<div style='font-size:0.85rem;font-weight:600;color:#f1f5f9;'>{row.get('description','')[:28]}</div>", unsafe_allow_html=True)
        with c3:
            st.markdown(f"<span class='cf-badge cf-badge-purple'>{row.get('category','')}</span>", unsafe_allow_html=True)
        with c4:
            st.markdown(f"<span class='cf-badge cf-badge-green'>{row.get('payment','')}</span>", unsafe_allow_html=True)
        with c5:
            st.markdown(f"<div style='font-family:JetBrains Mono,monospace;font-size:0.92rem;font-weight:700;color:#f472b6;'>₹{row['amount']:,.0f}</div>", unsafe_allow_html=True)
        with c6:
            if st.button("✏", key=f"edit_exp_{row['id']}", help="Edit"):
                st.session_state.edit_expense_id = int(row["id"])
                st.rerun()
        with c7:
            if st.button("🗑", key=f"del_exp_{row['id']}", help="Delete"):
                execute("DELETE FROM expenses WHERE id=%s AND user_id=%s", (int(row["id"]), uid))
                st.rerun()

        st.markdown("<hr style='border:none;border-top:1px solid rgba(255,255,255,0.05);margin:2px 0;'>", unsafe_allow_html=True)

    # ── CSV Export ─────────────────────────────────────────────────────
    csv = df.drop(columns=["user_id"], errors="ignore").to_csv(index=False)
    st.download_button("⬇ Export CSV", csv, "expenses.csv", "text/csv", use_container_width=False)


# ═══════════════ INCOME ═══════════════
def _income_tab(uid):
    edit_id = st.session_state.get("edit_income_id")
    edit_data = None
    if edit_id:
        rows = fetchall_dict("SELECT * FROM income WHERE id=%s AND user_id=%s", (edit_id, uid))
        edit_data = rows[0] if rows else None

    with st.expander("➕ " + ("Edit Income" if edit_data else "Add Income"), expanded=bool(edit_data)):
        with st.form("inc_form"):
            c1, c2, c3 = st.columns(3)
            default_date = datetime.strptime(str(edit_data["date"])[:10], "%Y-%m-%d").date() if edit_data else date.today()
            with c1:
                inc_date = st.date_input("Date", value=default_date, key="inc_date")
            with c2:
                src_idx = INCOME_SOURCES.index(edit_data["source"]) if edit_data and edit_data.get("source") in INCOME_SOURCES else 0
                source = st.selectbox("Source", INCOME_SOURCES, index=src_idx, key="inc_src")
            with c3:
                amount = st.number_input("Amount (₹)", min_value=0.01, value=float(edit_data["amount"]) if edit_data else 1.0, step=1.0, key="inc_amt")
            note = st.text_input("Note (optional)", value=edit_data.get("note","") if edit_data else "", key="inc_note")

            cc1, cc2 = st.columns(2)
            with cc1:
                submitted = st.form_submit_button("💾 Save" if edit_data else "💰 Add Income", type="primary")
            with cc2:
                if edit_data and st.form_submit_button("✖ Cancel"):
                    st.session_state.edit_income_id = None
                    st.rerun()

    if submitted:
        if amount <= 0:
            st.error("Amount must be positive.")
        elif edit_data:
            execute("UPDATE income SET amount=%s,source=%s,date=%s,note=%s WHERE id=%s AND user_id=%s",
                    (amount, source, str(inc_date), note, edit_id, uid))
            st.session_state.edit_income_id = None
            st.success("Income updated! ✅")
            st.rerun()
        else:
            execute("INSERT INTO income (user_id,amount,source,date,note) VALUES (%s,%s,%s,%s,%s)",
                    (uid, amount, source, str(inc_date), note))
            st.success("Income added! ✅")
            st.rerun()

    incomes = fetchall_dict("SELECT * FROM income WHERE user_id=%s ORDER BY date DESC", (uid,))
    if not incomes:
        st.info("No income records yet.")
        return

    df = pd.DataFrame(incomes)
    df["amount"] = pd.to_numeric(df["amount"], errors="coerce")

    st.metric("Total Income Recorded", f"₹{df['amount'].sum():,.0f}")

    for _, row in df.iterrows():
        c1, c2, c3, c4, c5, c6 = st.columns([1.2, 1.5, 1.5, 1.2, 0.6, 0.6])
        with c1:
            st.markdown(f"<div style='font-size:0.8rem;color:#94a3b8;'>{str(row['date'])[:10]}</div>", unsafe_allow_html=True)
        with c2:
            st.markdown(f"<span class='cf-badge cf-badge-purple'>{row.get('source','Income')}</span>", unsafe_allow_html=True)
        with c3:
            st.markdown(f"<div style='font-size:0.83rem;color:#94a3b8;'>{row.get('note','')[:30]}</div>", unsafe_allow_html=True)
        with c4:
            st.markdown(f"<div style='font-family:JetBrains Mono,monospace;font-size:0.92rem;font-weight:700;color:#00ffa3;'>₹{row['amount']:,.0f}</div>", unsafe_allow_html=True)
        with c5:
            if st.button("✏", key=f"edit_inc_{row['id']}", help="Edit"):
                st.session_state.edit_income_id = int(row["id"])
                st.rerun()
        with c6:
            if st.button("🗑", key=f"del_inc_{row['id']}", help="Delete"):
                execute("DELETE FROM income WHERE id=%s AND user_id=%s", (int(row["id"]), uid))
                st.rerun()
        st.markdown("<hr style='border:none;border-top:1px solid rgba(255,255,255,0.05);margin:2px 0;'>", unsafe_allow_html=True)

    csv = df.drop(columns=["user_id"], errors="ignore").to_csv(index=False)
    st.download_button("⬇ Export Income CSV", csv, "income.csv", "text/csv")

