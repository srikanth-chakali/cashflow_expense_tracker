"""Dashboard page – smart overview with interactive charts."""
import streamlit as st
import pandas as pd
import plotly.graph_objects as go
import plotly.express as px
from datetime import datetime, date, timedelta
from modules.db import fetchall_dict, execute

PLOTLY_LAYOUT = dict(
    paper_bgcolor="rgba(0,0,0,0)",
    plot_bgcolor="rgba(0,0,0,0)",
    font=dict(family="Inter, sans-serif", color="#94a3b8"),
    margin=dict(l=10, r=10, t=30, b=10),
    showlegend=True,
)


def show_dashboard():
    uid = st.session_state.user_id

    st.markdown("""
    <div class="cf-section-title">📊 Financial Dashboard</div>
    <div class="cf-section-sub">Your complete money overview at a glance</div>
    """, unsafe_allow_html=True)

    # ── Load data ─────────────────────────────────────────────────────
    expenses = fetchall_dict(
        "SELECT * FROM expenses WHERE user_id = %s ORDER BY expense_date DESC", (uid,)
    )
    incomes = fetchall_dict(
        "SELECT * FROM income WHERE user_id = %s ORDER BY date DESC", (uid,)
    )
    budgets = fetchall_dict(
        "SELECT * FROM budgets WHERE user_id = %s", (uid,)
    )

    df_exp = pd.DataFrame(expenses) if expenses else pd.DataFrame(columns=["id","user_id","expense_date","category","payment","amount","description"])
    df_inc = pd.DataFrame(incomes) if incomes else pd.DataFrame(columns=["id","user_id","amount","source","date","note"])

    # Convert types
    if not df_exp.empty:
        df_exp["amount"] = pd.to_numeric(df_exp["amount"], errors="coerce").fillna(0)
        df_exp["expense_date"] = pd.to_datetime(df_exp["expense_date"], errors="coerce")
    if not df_inc.empty:
        df_inc["amount"] = pd.to_numeric(df_inc["amount"], errors="coerce").fillna(0)
        df_inc["date"] = pd.to_datetime(df_inc["date"], errors="coerce")

    total_expense = df_exp["amount"].sum() if not df_exp.empty else 0
    total_income = df_inc["amount"].sum() if not df_inc.empty else 0
    net_savings = total_income - total_expense
    savings_rate = (net_savings / total_income * 100) if total_income > 0 else 0

    # ── KPI Row ────────────────────────────────────────────────────────
    k1, k2, k3, k4 = st.columns(4)
    with k1:
        st.metric("💵 Total Income", f"₹{total_income:,.0f}")
    with k2:
        st.metric("💸 Total Expenses", f"₹{total_expense:,.0f}")
    with k3:
        delta_color = "normal" if net_savings >= 0 else "inverse"
        st.metric("💰 Net Savings", f"₹{net_savings:,.0f}",
                  delta=f"{'📈' if net_savings >= 0 else '📉'} {abs(savings_rate):.1f}%",
                  delta_color=delta_color)
    with k4:
        txn_count = len(df_exp) + len(df_inc)
        st.metric("📋 Transactions", f"{txn_count}")

    st.markdown("<div style='margin-bottom:18px;'></div>", unsafe_allow_html=True)

    # ── Charts Row ─────────────────────────────────────────────────────
    c1, c2 = st.columns([1.3, 1])

    with c1:
        st.markdown("**📈 Monthly Cash Flow**")
        if not df_exp.empty or not df_inc.empty:
            _monthly_cashflow_chart(df_exp, df_inc)
        else:
            st.info("Add income and expenses to see your cash flow chart.")

    with c2:
        st.markdown("**🍩 Spending by Category**")
        if not df_exp.empty:
            _donut_chart(df_exp)
        else:
            st.info("Add expenses to see category breakdown.")

    st.markdown("<div style='margin-bottom:8px;'></div>", unsafe_allow_html=True)

    # ── Budget alerts + recent transactions ───────────────────────────
    c3, c4 = st.columns([1, 1.3])

    with c3:
        st.markdown("**🎯 Budget Status**")
        _budget_status(df_exp, budgets)

    with c4:
        st.markdown("**⏰ Recent Transactions**")
        _recent_transactions(df_exp, df_inc)

    # ── Monthly trend ─────────────────────────────────────────────────
    if not df_exp.empty:
        st.markdown("<div style='margin-top:14px;'></div>", unsafe_allow_html=True)
        st.markdown("**📅 6-Month Spending Trend**")
        _spending_trend(df_exp)

    # ── Quick add ─────────────────────────────────────────────────────
    st.markdown("<div style='margin-top:18px;'></div>", unsafe_allow_html=True)
    with st.expander("⚡ Quick Add Transaction", expanded=False):
        _quick_add(uid)


def _monthly_cashflow_chart(df_exp, df_inc):
    today = datetime.now()
    months = [(today - timedelta(days=30 * i)).strftime("%Y-%m") for i in range(5, -1, -1)]

    inc_by_month = {}
    exp_by_month = {}

    if not df_inc.empty:
        df_inc2 = df_inc.copy()
        df_inc2["month"] = df_inc2["date"].dt.strftime("%Y-%m")
        inc_by_month = df_inc2.groupby("month")["amount"].sum().to_dict()

    if not df_exp.empty:
        df_exp2 = df_exp.copy()
        df_exp2["month"] = df_exp2["expense_date"].dt.strftime("%Y-%m")
        exp_by_month = df_exp2.groupby("month")["amount"].sum().to_dict()

    inc_vals = [inc_by_month.get(m, 0) for m in months]
    exp_vals = [exp_by_month.get(m, 0) for m in months]
    labels = [datetime.strptime(m, "%Y-%m").strftime("%b %Y") for m in months]

    fig = go.Figure()
    fig.add_trace(go.Bar(name="Income", x=labels, y=inc_vals,
                         marker_color="rgba(0,255,163,0.7)",
                         marker_line=dict(color="rgba(0,255,163,0.9)", width=1)))
    fig.add_trace(go.Bar(name="Expenses", x=labels, y=exp_vals,
                         marker_color="rgba(244,63,94,0.65)",
                         marker_line=dict(color="rgba(244,63,94,0.85)", width=1)))
    fig.update_layout(**PLOTLY_LAYOUT, barmode="group", height=300,
                      legend=dict(orientation="h", x=0, y=1.1))
    st.plotly_chart(fig, use_container_width=True)


def _donut_chart(df_exp):
    cat_totals = df_exp.groupby("category")["amount"].sum().sort_values(ascending=False)
    colors = ["#00ffa3","#8b5cf6","#f472b6","#22d3ee","#fbbf24","#f43f5e","#34d399","#a78bfa","#fb923c","#60a5fa"]
    fig = go.Figure(go.Pie(
        labels=cat_totals.index.tolist(),
        values=cat_totals.values.tolist(),
        hole=0.62,
        marker=dict(colors=colors[:len(cat_totals)],
                    line=dict(color="#05070f", width=2)),
        textinfo="label+percent",
        textfont=dict(size=11),
    ))
    fig.update_layout(**PLOTLY_LAYOUT, height=300,
                      legend=dict(orientation="v", x=1, y=0.5))
    st.plotly_chart(fig, use_container_width=True)


def _budget_status(df_exp, budgets):
    if not budgets:
        st.markdown("""
        <div style="border:1px dashed rgba(255,255,255,0.12);border-radius:16px;padding:20px;text-align:center;color:#475569;font-size:0.85rem;">
          No budgets set.<br>Go to <b>Budget</b> page to create them.
        </div>
        """, unsafe_allow_html=True)
        return

    # Current month expenses by category
    now = datetime.now()
    month_exp: dict = {}
    if not df_exp.empty:
        this_month = df_exp[df_exp["expense_date"].dt.month == now.month]
        month_exp = this_month.groupby("category")["amount"].sum().to_dict()

    for b in budgets:
        cat = b["category"]
        limit = float(b["monthly_limit"])
        spent = month_exp.get(cat, 0)
        pct = min(spent / limit, 1.0) if limit > 0 else 0
        pct_label = f"{pct*100:.0f}%"
        color = "#00ffa3" if pct < 0.7 else ("#fbbf24" if pct < 0.9 else "#f43f5e")
        st.markdown(f"""
        <div style="margin-bottom:12px;">
          <div style="display:flex;justify-content:space-between;font-size:0.8rem;margin-bottom:4px;">
            <span style="color:#f1f5f9;font-weight:600;">{cat}</span>
            <span style="color:{color};">₹{spent:,.0f} / ₹{limit:,.0f}</span>
          </div>
          <div style="background:rgba(255,255,255,0.06);border-radius:999px;height:6px;">
            <div style="background:{color};width:{pct*100:.1f}%;height:6px;border-radius:999px;transition:width 0.6s ease;"></div>
          </div>
        </div>
        """, unsafe_allow_html=True)


def _recent_transactions(df_exp, df_inc):
    rows = []
    if not df_exp.empty:
        for _, r in df_exp.head(5).iterrows():
            rows.append({"Date": str(r["expense_date"])[:10], "Type": "Expense",
                         "Category": r.get("category","—"), "Amount": -r["amount"],
                         "Note": r.get("description","")})
    if not df_inc.empty:
        for _, r in df_inc.head(3).iterrows():
            rows.append({"Date": str(r["date"])[:10], "Type": "Income",
                         "Category": r.get("source","Income"), "Amount": r["amount"],
                         "Note": r.get("note","")})

    if not rows:
        st.info("No transactions yet.")
        return

    df = pd.DataFrame(rows).sort_values("Date", ascending=False).head(8)
    for _, row in df.iterrows():
        color = "#00ffa3" if row["Amount"] > 0 else "#f472b6"
        sign = "+" if row["Amount"] > 0 else ""
        st.markdown(f"""
        <div style="display:flex;align-items:center;justify-content:space-between;
                    padding:9px 0;border-bottom:1px solid rgba(255,255,255,0.05);">
          <div>
            <div style="font-size:0.83rem;font-weight:600;color:#f1f5f9;">{row['Category']}</div>
            <div style="font-size:0.7rem;color:#475569;">{row['Date']} · {row['Type']}</div>
          </div>
          <div style="font-family:'JetBrains Mono',monospace;font-size:0.9rem;
                      font-weight:700;color:{color};">{sign}₹{abs(row['Amount']):,.0f}</div>
        </div>
        """, unsafe_allow_html=True)


def _spending_trend(df_exp):
    df = df_exp.copy()
    df["month"] = df["expense_date"].dt.to_period("M").astype(str)
    trend = df.groupby("month")["amount"].sum().reset_index().tail(6)
    fig = px.area(trend, x="month", y="amount",
                  color_discrete_sequence=["rgba(139,92,246,0.7)"])
    fig.update_traces(fill="tozeroy", fillcolor="rgba(139,92,246,0.15)",
                      line=dict(color="#8b5cf6", width=2))
    fig.update_layout(**PLOTLY_LAYOUT, height=200,
                      xaxis_title="", yaxis_title="₹ Spent")
    st.plotly_chart(fig, use_container_width=True)


def _quick_add(uid):
    col_a, col_b = st.columns(2)
    with col_a:
        st.markdown("**Add Expense**")
        with st.form("quick_expense"):
            qd = st.date_input("Date", value=date.today(), key="qe_date")
            qcat = st.selectbox("Category", ["Food","Transport","Shopping","Bills","Utilities","Entertainment","Healthcare","Education","Investment","Other"], key="qe_cat")
            qpay = st.selectbox("Payment", ["UPI","Cash","Credit Card","Debit Card","Net Banking"], key="qe_pay")
            qamt = st.number_input("Amount (₹)", min_value=0.0, step=1.0, key="qe_amt")
            qdesc = st.text_input("Description", key="qe_desc")
            if st.form_submit_button("➕ Add Expense", type="primary"):
                if qamt > 0:
                    execute("INSERT INTO expenses (user_id,expense_date,category,payment,amount,description) VALUES (%s,%s,%s,%s,%s,%s)",
                            (uid, str(qd), qcat, qpay, qamt, qdesc))
                    st.success("Expense added!")
                    st.rerun()
                else:
                    st.error("Amount must be > 0")

    with col_b:
        st.markdown("**Add Income**")
        with st.form("quick_income"):
            id_date = st.date_input("Date", value=date.today(), key="qi_date")
            isrc = st.selectbox("Source", ["Salary","Freelance","Business","Investment","Gift","Other"], key="qi_src")
            iamt = st.number_input("Amount (₹)", min_value=0.0, step=1.0, key="qi_amt")
            inote = st.text_input("Note", key="qi_note")
            if st.form_submit_button("💰 Add Income", type="primary"):
                if iamt > 0:
                    execute("INSERT INTO income (user_id,amount,source,date,note) VALUES (%s,%s,%s,%s,%s)",
                            (uid, iamt, isrc, str(id_date), inote))
                    st.success("Income added!")
                    st.rerun()
                else:
                    st.error("Amount must be > 0")

