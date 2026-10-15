"""Budget management – category limits, spending alerts, visual tracking."""
import streamlit as st
import pandas as pd
import plotly.graph_objects as go
from datetime import datetime
from modules.db import fetchall_dict, execute

CATEGORIES = ["Food","Transport","Shopping","Bills","Utilities","Entertainment","Healthcare","Education","Investment","Other"]


def show_budget():
    uid = st.session_state.user_id

    st.markdown("""
    <div class="cf-section-title">🎯 Budget Management</div>
    <div class="cf-section-sub">Set category spending limits and track your budget in real time</div>
    """, unsafe_allow_html=True)

    budgets = fetchall_dict("SELECT * FROM budgets WHERE user_id=%s", (uid,))
    expenses = fetchall_dict("SELECT * FROM expenses WHERE user_id=%s", (uid,))

    df_exp = pd.DataFrame(expenses) if expenses else pd.DataFrame(columns=["category","amount","expense_date"])
    if not df_exp.empty:
        df_exp["amount"] = pd.to_numeric(df_exp["amount"], errors="coerce")
        df_exp["expense_date"] = pd.to_datetime(df_exp["expense_date"], errors="coerce")

    now = datetime.now()

    # ── Add / Edit Budget ─────────────────────────────────────────────
    with st.expander("➕ Set / Update Budget Limit", expanded=not budgets):
        with st.form("budget_form"):
            c1, c2, c3 = st.columns(3)
            with c1:
                bcat = st.selectbox("Category", CATEGORIES)
            with c2:
                blimit = st.number_input("Monthly Limit (₹)", min_value=1.0, step=100.0, value=5000.0)
            with c3:
                balert = st.slider("Alert at (%)", 50, 95, 80)
            submitted = st.form_submit_button("💾 Save Budget", type="primary")

        if submitted:
            existing = fetchall_dict("SELECT id FROM budgets WHERE user_id=%s AND category=%s", (uid, bcat))
            if existing:
                execute("UPDATE budgets SET monthly_limit=%s, alert_pct=%s WHERE user_id=%s AND category=%s",
                        (blimit, balert, uid, bcat))
                st.success(f"Budget for **{bcat}** updated to ₹{blimit:,.0f}/mo")
            else:
                execute("INSERT INTO budgets (user_id,category,monthly_limit,alert_pct) VALUES (%s,%s,%s,%s)",
                        (uid, bcat, blimit, balert))
                st.success(f"Budget for **{bcat}** set to ₹{blimit:,.0f}/mo")
            st.rerun()

    if not budgets:
        st.info("No budgets configured yet. Create your first budget above!")
        return

    # ── Current month spending vs budget ──────────────────────────────
    st.markdown("### 📅 This Month's Budget Status")

    this_month_exp: dict = {}
    if not df_exp.empty:
        this_m = df_exp[df_exp["expense_date"].dt.month == now.month]
        this_month_exp = this_m.groupby("category")["amount"].sum().to_dict()

    total_budget = sum(float(b["monthly_limit"]) for b in budgets)
    total_spent = sum(this_month_exp.get(b["category"], 0) for b in budgets)
    total_remaining = total_budget - total_spent

    km1, km2, km3 = st.columns(3)
    with km1:
        st.metric("Total Budgeted", f"₹{total_budget:,.0f}")
    with km2:
        st.metric("Total Spent", f"₹{total_spent:,.0f}")
    with km3:
        st.metric("Remaining", f"₹{total_remaining:,.0f}",
                  delta=f"{'on track ✅' if total_remaining >= 0 else 'over budget ⚠️'}",
                  delta_color="normal" if total_remaining >= 0 else "inverse")

    st.markdown("<div style='margin:16px 0;'></div>", unsafe_allow_html=True)

    # ── Budget cards ──────────────────────────────────────────────────
    n_cols = 2
    rows = [budgets[i:i+n_cols] for i in range(0, len(budgets), n_cols)]
    for row in rows:
        cols = st.columns(n_cols)
        for col, b in zip(cols, row):
            with col:
                cat = b["category"]
                limit = float(b["monthly_limit"])
                alert_pct = int(b.get("alert_pct", 80))
                spent = this_month_exp.get(cat, 0)
                remaining = limit - spent
                pct = min(spent / limit, 1.0) if limit > 0 else 0

                if pct >= 1.0:
                    color = "#f43f5e"; status = "🚨 Over Budget"
                elif pct >= alert_pct / 100:
                    color = "#fbbf24"; status = f"⚠️ {pct*100:.0f}% used"
                else:
                    color = "#00ffa3"; status = f"✅ {pct*100:.0f}% used"

                st.markdown(f"""
                <div style="background:rgba(255,255,255,0.03);border:1px solid rgba(255,255,255,0.08);
                            border-radius:16px;padding:18px 20px;margin-bottom:14px;">
                  <div style="display:flex;justify-content:space-between;align-items:flex-start;margin-bottom:12px;">
                    <div>
                      <div style="font-size:0.85rem;font-weight:700;color:#f1f5f9;">{cat}</div>
                      <div style="font-size:0.7rem;color:{color};margin-top:2px;">{status}</div>
                    </div>
                    <div style="text-align:right;">
                      <div style="font-family:'JetBrains Mono',monospace;font-size:1rem;font-weight:700;color:{color};">₹{spent:,.0f}</div>
                      <div style="font-size:0.7rem;color:#475569;">of ₹{limit:,.0f}</div>
                    </div>
                  </div>
                  <div style="background:rgba(255,255,255,0.06);border-radius:999px;height:7px;">
                    <div style="background:{color};width:{pct*100:.1f}%;height:7px;border-radius:999px;"></div>
                  </div>
                  <div style="display:flex;justify-content:space-between;margin-top:8px;font-size:0.7rem;color:#475569;">
                    <span>Remaining: <b style="color:{color};">₹{remaining:,.0f}</b></span>
                    <span>Alert at {alert_pct}%</span>
                  </div>
                </div>
                """, unsafe_allow_html=True)

                # Delete budget button
                if st.button(f"🗑 Remove {cat} Budget", key=f"del_bud_{b['id']}", use_container_width=True):
                    execute("DELETE FROM budgets WHERE id=%s AND user_id=%s", (int(b["id"]), uid))
                    st.rerun()

    # ── Budget vs Actual Bar Chart ─────────────────────────────────────
    st.markdown("### 📊 Budget vs Actual Spending")
    cats = [b["category"] for b in budgets]
    limits = [float(b["monthly_limit"]) for b in budgets]
    spents = [this_month_exp.get(c, 0) for c in cats]

    fig = go.Figure()
    fig.add_trace(go.Bar(name="Budget", x=cats, y=limits,
                         marker_color="rgba(139,92,246,0.55)",
                         marker_line=dict(color="rgba(139,92,246,0.85)", width=1)))
    fig.add_trace(go.Bar(name="Spent", x=cats, y=spents,
                         marker_color="rgba(244,63,94,0.6)",
                         marker_line=dict(color="rgba(244,63,94,0.85)", width=1)))
    fig.update_layout(
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family="Inter, sans-serif", color="#94a3b8"),
        barmode="group", height=320,
        margin=dict(l=10, r=10, t=30, b=10),
        legend=dict(orientation="h", x=0, y=1.1),
    )
    st.plotly_chart(fig, use_container_width=True)

