"""AI Insights page – spending analysis, anomaly detection, predictions."""
import streamlit as st
import pandas as pd
import numpy as np
import plotly.graph_objects as go
import plotly.express as px
from datetime import datetime, timedelta
from modules.db import fetchall_dict


def show_ai_insights():
    uid = st.session_state.user_id

    st.markdown("""
    <div class="cf-section-title">🤖 AI-Powered Insights</div>
    <div class="cf-section-sub">Smart analysis of your spending patterns, anomalies and future predictions</div>
    """, unsafe_allow_html=True)

    expenses = fetchall_dict("SELECT * FROM expenses WHERE user_id=%s ORDER BY expense_date DESC", (uid,))
    incomes  = fetchall_dict("SELECT * FROM income WHERE user_id=%s ORDER BY date DESC", (uid,))

    if not expenses and not incomes:
        st.info("📭 Add some transactions first to see AI insights!")
        return

    df_exp = pd.DataFrame(expenses) if expenses else pd.DataFrame()
    df_inc = pd.DataFrame(incomes)  if incomes  else pd.DataFrame()

    if not df_exp.empty:
        df_exp["amount"] = pd.to_numeric(df_exp["amount"], errors="coerce").fillna(0)
        df_exp["expense_date"] = pd.to_datetime(df_exp["expense_date"], errors="coerce")
    if not df_inc.empty:
        df_inc["amount"] = pd.to_numeric(df_inc["amount"], errors="coerce").fillna(0)
        df_inc["date"] = pd.to_datetime(df_inc["date"], errors="coerce")

    # ── Financial Health Score ─────────────────────────────────────────
    score, grade, color, tips = _compute_health(df_exp, df_inc)

    st.markdown("### 🧠 Financial Health Score")
    score_col, detail_col = st.columns([1, 2])
    with score_col:
        fig = go.Figure(go.Indicator(
            mode="gauge+number",
            value=score,
            gauge=dict(
                axis=dict(range=[0, 100], tickcolor="#94a3b8"),
                bar=dict(color=color, thickness=0.28),
                bgcolor="rgba(255,255,255,0.04)",
                bordercolor="rgba(255,255,255,0.1)",
                steps=[
                    dict(range=[0,40], color="rgba(244,63,94,0.12)"),
                    dict(range=[40,70], color="rgba(251,191,36,0.12)"),
                    dict(range=[70,100], color="rgba(0,255,163,0.12)"),
                ],
                threshold=dict(line=dict(color=color, width=3), thickness=0.75, value=score)
            ),
            title=dict(text=f"<b>{grade}</b>", font=dict(color="#94a3b8", size=14)),
            number=dict(suffix="<br><span style='font-size:0.6em;color:#475569;'>/100</span>",
                        font=dict(color=color, size=52)),
        ))
        fig.update_layout(paper_bgcolor="rgba(0,0,0,0)", height=240,
                          margin=dict(l=10,r=10,t=10,b=10))
        st.plotly_chart(fig, use_container_width=True)

    with detail_col:
        st.markdown("**💡 Personalised Tips**")
        for tip in tips:
            st.markdown(f"""
            <div style="display:flex;gap:10px;align-items:flex-start;margin-bottom:10px;padding:10px 14px;
                        background:rgba(255,255,255,0.03);border-radius:10px;border:1px solid rgba(255,255,255,0.06);">
              <span style="color:#00ffa3;font-size:0.8rem;margin-top:2px;">✦</span>
              <span style="font-size:0.83rem;color:#94a3b8;line-height:1.5;">{tip}</span>
            </div>
            """, unsafe_allow_html=True)

    st.markdown("<div style='margin:10px 0;'></div>", unsafe_allow_html=True)

    # ── Tabs ───────────────────────────────────────────────────────────
    t1, t2, t3, t4 = st.tabs(["📊 Spending Analysis","🚨 Anomaly Detection","📈 Predictions","💬 AI Chat"])

    with t1:
        _spending_analysis(df_exp, df_inc)

    with t2:
        _anomaly_detection(df_exp)

    with t3:
        _predictions(df_exp, df_inc)

    with t4:
        _ai_chat(df_exp, df_inc)


# ═══ HEALTH SCORE ══════════════════════════════════════
def _compute_health(df_exp, df_inc):
    total_inc = df_inc["amount"].sum() if not df_inc.empty else 0
    total_exp = df_exp["amount"].sum() if not df_exp.empty else 0
    savings_rate = (total_inc - total_exp) / total_inc if total_inc > 0 else 0

    score = 50
    tips = []

    # Savings rate component (max 40 pts)
    if savings_rate >= 0.3:
        score += 40
    elif savings_rate >= 0.2:
        score += 30
        tips.append("Try to push your savings rate to **30%** — consider cutting one discretionary category.")
    elif savings_rate >= 0.1:
        score += 15
        tips.append("Your savings rate is below 20%. Review your top spending categories.")
    elif savings_rate >= 0:
        score += 5
        tips.append("Savings rate is very low. Try the **50/30/20 rule**: 50% needs, 30% wants, 20% savings.")
    else:
        score -= 10
        tips.append("⚠️ You are spending more than you earn. Immediate budget review recommended.")

    # Category diversification (max 10 pts)
    if not df_exp.empty:
        n_cats = df_exp["category"].nunique()
        if n_cats >= 4:
            score += 10
        elif n_cats >= 2:
            score += 5

    score = max(0, min(score, 100))

    if score >= 80:
        grade, color = "Excellent 🌟", "#00ffa3"
        tips.append("Great job! Keep maintaining your disciplined financial habits.")
    elif score >= 65:
        grade, color = "Good 👍", "#34d399"
        tips.append("Solid finances. Focus on growing your emergency fund to 6 months of expenses.")
    elif score >= 45:
        grade, color = "Fair ⚡", "#fbbf24"
        tips.append("Room for improvement. Identify and cut your top 1–2 spending categories.")
    else:
        grade, color = "Needs Work 🔧", "#f43f5e"
        tips.append("Urgent: reduce expenses or increase income immediately.")

    if not tips:
        tips.append("Keep tracking consistently for personalised recommendations!")

    return score, grade, color, tips[:4]


# ═══ SPENDING ANALYSIS ══════════════════════════════════
def _spending_analysis(df_exp, df_inc):
    if df_exp.empty:
        st.info("Add expenses to see spending analysis.")
        return

    col1, col2 = st.columns(2)
    with col1:
        st.markdown("**💳 Payment Mode Breakdown**")
        pay_totals = df_exp.groupby("payment")["amount"].sum().sort_values(ascending=False)
        fig = px.pie(values=pay_totals.values, names=pay_totals.index, hole=0.5,
                     color_discrete_sequence=["#00ffa3","#8b5cf6","#f472b6","#22d3ee","#fbbf24"])
        fig.update_layout(paper_bgcolor="rgba(0,0,0,0)", height=280,
                          font=dict(color="#94a3b8"), margin=dict(l=0,r=0,t=0,b=0))
        st.plotly_chart(fig, use_container_width=True)

    with col2:
        st.markdown("**📅 Day-of-Week Spending**")
        df_exp2 = df_exp.copy()
        df_exp2["weekday"] = df_exp2["expense_date"].dt.day_name()
        order = ["Monday","Tuesday","Wednesday","Thursday","Friday","Saturday","Sunday"]
        day_totals = df_exp2.groupby("weekday")["amount"].sum().reindex(order, fill_value=0)
        fig2 = go.Figure(go.Bar(
            x=day_totals.index, y=day_totals.values,
            marker_color=["rgba(0,255,163,0.7)" if v == day_totals.max() else "rgba(139,92,246,0.5)" for v in day_totals.values],
        ))
        fig2.update_layout(paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                           font=dict(color="#94a3b8"), height=280,
                           margin=dict(l=10,r=10,t=10,b=10))
        st.plotly_chart(fig2, use_container_width=True)

    # Category trend heatmap
    st.markdown("**🗓 Monthly Category Heatmap**")
    df_exp3 = df_exp.copy()
    df_exp3["month"] = df_exp3["expense_date"].dt.to_period("M").astype(str)
    pivot = df_exp3.pivot_table(index="category", columns="month", values="amount",
                                 aggfunc="sum", fill_value=0)
    if not pivot.empty:
        fig3 = px.imshow(pivot.values,
                         x=pivot.columns.tolist(),
                         y=pivot.index.tolist(),
                         color_continuous_scale=[[0,"rgba(255,255,255,0.04)"],
                                                  [0.5,"rgba(139,92,246,0.5)"],
                                                  [1,"rgba(0,255,163,0.8)"]],
                         text_auto=".0f")
        fig3.update_layout(paper_bgcolor="rgba(0,0,0,0)", height=280,
                            font=dict(color="#94a3b8"),
                            margin=dict(l=10,r=10,t=10,b=10))
        st.plotly_chart(fig3, use_container_width=True)

    # 50/30/20 rule analysis
    st.markdown("**📐 50/30/20 Budget Rule Analysis**")
    total_income = df_inc["amount"].sum() if not df_inc.empty else 0
    if total_income > 0:
        needs_cats = ["Bills","Utilities","Food","Healthcare","Transport"]
        wants_cats = ["Shopping","Entertainment","Other"]
        invest_cats = ["Investment","Education"]

        needs_spent = df_exp[df_exp["category"].isin(needs_cats)]["amount"].sum()
        wants_spent = df_exp[df_exp["category"].isin(wants_cats)]["amount"].sum()
        invest_spent = df_exp[df_exp["category"].isin(invest_cats)]["amount"].sum()

        for label, spent, ideal_pct, color in [
            ("Needs (50%)", needs_spent, 0.5, "#22d3ee"),
            ("Wants (30%)", wants_spent, 0.3, "#f472b6"),
            ("Savings/Invest (20%)", invest_spent, 0.2, "#00ffa3"),
        ]:
            actual_pct = spent / total_income
            status = "✅" if actual_pct <= ideal_pct else "⚠️"
            st.markdown(f"""
            <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;">
              <span style="font-size:0.82rem;color:#94a3b8;">{status} {label}</span>
              <span style="font-size:0.82rem;font-weight:600;color:{color};">
                ₹{spent:,.0f} ({actual_pct*100:.1f}% of income) · Ideal: {ideal_pct*100:.0f}%
              </span>
            </div>
            """, unsafe_allow_html=True)
    else:
        st.info("Add income records to see 50/30/20 analysis.")


# ═══ ANOMALY DETECTION ═══════════════════════════════════
def _anomaly_detection(df_exp):
    st.markdown("**🚨 Unusual Expense Detection**")
    if df_exp.empty or len(df_exp) < 5:
        st.info("Need at least 5 expenses for anomaly detection.")
        return

    df = df_exp.copy()

    # Z-score anomaly detection per category
    anomalies = []
    for cat, grp in df.groupby("category"):
        if len(grp) < 3:
            continue
        mean = grp["amount"].mean()
        std = grp["amount"].std()
        if std < 1:
            continue
        z_scores = (grp["amount"] - mean) / std
        flagged = grp[np.abs(z_scores) > 1.8]
        for _, row in flagged.iterrows():
            anomalies.append({
                "Date": str(row["expense_date"])[:10],
                "Category": cat,
                "Description": row.get("description",""),
                "Amount": row["amount"],
                "Avg in Category": round(mean, 2),
                "Z-Score": round(abs((row["amount"] - mean) / std), 2),
            })

    if not anomalies:
        st.success("✅ No unusual expenses detected! Your spending looks consistent.")
        return

    st.warning(f"⚠️ Found **{len(anomalies)}** unusually high expense(s):")
    df_anom = pd.DataFrame(anomalies).sort_values("Z-Score", ascending=False)

    for _, row in df_anom.iterrows():
        deviation = (row["Amount"] - row["Avg in Category"]) / row["Avg in Category"] * 100 if row["Avg in Category"] > 0 else 0
        st.markdown(f"""
        <div style="background:rgba(244,63,94,0.06);border:1px solid rgba(244,63,94,0.2);
                    border-radius:12px;padding:14px 18px;margin-bottom:10px;">
          <div style="display:flex;justify-content:space-between;align-items:center;">
            <div>
              <span style="font-weight:700;color:#f1f5f9;">{row['Description'] or row['Category']}</span>
              <span style="font-size:0.72rem;color:#64748b;margin-left:8px;">{row['Date']} · {row['Category']}</span>
            </div>
            <div style="text-align:right;">
              <div style="font-family:'JetBrains Mono',monospace;font-size:1rem;font-weight:700;color:#f43f5e;">₹{row['Amount']:,.0f}</div>
              <div style="font-size:0.7rem;color:#f43f5e;">+{deviation:.0f}% above avg (₹{row['Avg in Category']:,.0f})</div>
            </div>
          </div>
        </div>
        """, unsafe_allow_html=True)


# ═══ PREDICTIONS ═════════════════════════════════════════
def _predictions(df_exp, df_inc):
    st.markdown("**📈 Next Month Expense Prediction**")
    if df_exp.empty or len(df_exp) < 3:
        st.info("Need more data for predictions. Add at least 3 expense records.")
        return

    try:
        from sklearn.linear_model import LinearRegression

        df = df_exp.copy()
        df["month"] = df["expense_date"].dt.to_period("M")
        monthly = df.groupby("month")["amount"].sum().reset_index()
        monthly["month_num"] = range(len(monthly))

        if len(monthly) < 2:
            st.info("Need at least 2 months of data for trend prediction.")
            return

        X = monthly[["month_num"]].values
        y = monthly["amount"].values
        model = LinearRegression().fit(X, y)

        next_m = len(monthly)
        predicted = max(model.predict([[next_m]])[0], 0)
        current_avg = monthly["amount"].mean()
        trend = ((predicted - current_avg) / current_avg * 100) if current_avg > 0 else 0

        col1, col2 = st.columns([1, 2])
        with col1:
            st.metric("📅 Next Month Prediction", f"₹{predicted:,.0f}",
                      delta=f"{trend:+.1f}% vs avg",
                      delta_color="inverse" if trend > 0 else "normal")
            st.metric("📊 Current Monthly Avg", f"₹{current_avg:,.0f}")

        with col2:
            # Actual + predicted chart
            labels = [str(m) for m in monthly["month"]]
            labels_ext = labels + ["Next Month →"]
            vals = monthly["amount"].tolist() + [predicted]
            colors = ["rgba(139,92,246,0.6)"] * len(monthly) + ["rgba(0,255,163,0.8)"]

            fig = go.Figure(go.Bar(x=labels_ext, y=vals, marker_color=colors))
            fig.update_layout(paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                              font=dict(color="#94a3b8"), height=260,
                              margin=dict(l=10,r=10,t=10,b=10))
            st.plotly_chart(fig, use_container_width=True)

        # Category-wise breakdown prediction
        st.markdown("**Category-wise Next Month Estimate**")
        cat_avgs = df.groupby("category")["amount"].mean().sort_values(ascending=False)
        cols = st.columns(min(len(cat_avgs), 4))
        for i, (cat, avg) in enumerate(cat_avgs.items()):
            if i < 4:
                with cols[i % 4]:
                    st.metric(cat, f"₹{avg:,.0f}", help="Average monthly spend in this category")

    except ImportError:
        st.info("scikit-learn not installed. Run: `pip install scikit-learn`")
    except Exception as e:
        st.warning(f"Prediction model error: {e}")


# ═══ AI CHAT ════════════════════════════════════════════
def _ai_chat(df_exp, df_inc):
    st.markdown("**💬 CashFlow AI Advisor**")

    if "chat_history" not in st.session_state:
        st.session_state.chat_history = []

    # Quick prompts
    prompts = ["📊 Summarise my finances", "💸 Where am I overspending?",
               "🏆 How can I save more?", "📈 What's my savings rate?"]
    cols = st.columns(len(prompts))
    for i, p in enumerate(prompts):
        with cols[i]:
            if st.button(p, use_container_width=True):
                st.session_state.chat_history.append({"role": "user", "content": p})
                reply = _heuristic_response(p, df_exp, df_inc)
                st.session_state.chat_history.append({"role": "assistant", "content": reply})

    # Chat input
    with st.form("chat_form", clear_on_submit=True):
        user_msg = st.text_input("Ask anything about your finances...", placeholder="e.g. How much did I spend on food this month?")
        send = st.form_submit_button("Send →", type="primary")

    if send and user_msg:
        st.session_state.chat_history.append({"role": "user", "content": user_msg})
        reply = _heuristic_response(user_msg, df_exp, df_inc)
        st.session_state.chat_history.append({"role": "assistant", "content": reply})

    # Display history
    for msg in st.session_state.chat_history[-12:]:
        if msg["role"] == "user":
            st.markdown(f"""
            <div style="display:flex;justify-content:flex-end;margin:6px 0;">
              <div class="cf-bubble-user">{msg['content']}</div>
            </div>
            """, unsafe_allow_html=True)
        else:
            st.markdown(f"""
            <div style="display:flex;margin:6px 0;">
              <div class="cf-bubble-ai">{msg['content']}</div>
            </div>
            """, unsafe_allow_html=True)

    if st.session_state.chat_history:
        if st.button("🗑 Clear Chat", use_container_width=False):
            st.session_state.chat_history = []
            st.rerun()


def _heuristic_response(message: str, df_exp: pd.DataFrame, df_inc: pd.DataFrame) -> str:
    """Rule-based financial advisor responses."""
    msg = message.lower()
    total_exp = df_exp["amount"].sum() if not df_exp.empty else 0
    total_inc = df_inc["amount"].sum() if not df_inc.empty else 0
    savings = total_inc - total_exp
    savings_rate = savings / total_inc * 100 if total_inc > 0 else 0

    # Try Gemini if API key available
    import os
    gemini_key = os.getenv("GEMINI_API_KEY", "")
    if gemini_key:
        try:
            from google import genai
            client = genai.Client(api_key=gemini_key)
            context = (
                f"User's financial data — Total Income: ₹{total_inc:,.0f}, "
                f"Total Expenses: ₹{total_exp:,.0f}, Net Savings: ₹{savings:,.0f}, "
                f"Savings Rate: {savings_rate:.1f}%. "
            )
            if not df_exp.empty:
                top_cat = df_exp.groupby("category")["amount"].sum().idxmax()
                context += f"Top spending category: {top_cat}. "
            prompt = f"{context}\n\nUser asks: {message}\n\nProvide a helpful, concise financial advisory response in 3-5 sentences."
            resp = client.models.generate_content(model="gemini-2.0-flash", contents=prompt)
            return resp.text
        except Exception:
            pass  # Fall through to heuristic

    # Heuristic responses
    if any(w in msg for w in ["summarise","summary","overview","finances"]):
        top_cat = df_exp.groupby("category")["amount"].sum().idxmax() if not df_exp.empty else "N/A"
        return (f"📊 Here's your financial snapshot:\n\n"
                f"• **Total Income:** ₹{total_inc:,.0f}\n"
                f"• **Total Expenses:** ₹{total_exp:,.0f}\n"
                f"• **Net Savings:** ₹{savings:,.0f}\n"
                f"• **Savings Rate:** {savings_rate:.1f}%\n"
                f"• **Top Spending Category:** {top_cat}")

    if any(w in msg for w in ["overspend","most","highest","top category"]):
        if df_exp.empty:
            return "No expense data yet!"
        top = df_exp.groupby("category")["amount"].sum().sort_values(ascending=False).head(3)
        lines = "\n".join([f"• **{cat}:** ₹{amt:,.0f}" for cat, amt in top.items()])
        return f"🔴 Your top spending categories are:\n\n{lines}\n\nConsider setting a budget limit for these categories."

    if any(w in msg for w in ["save","saving","savings rate"]):
        if savings_rate >= 20:
            advice = "✅ Great! You're saving more than 20% — keep it up!"
        elif savings_rate > 0:
            advice = f"You're saving {savings_rate:.1f}%. Aim for 20%+ by reducing discretionary spending."
        else:
            advice = "⚠️ You are not saving right now. Try cutting one non-essential category this month."
        return advice

    if any(w in msg for w in ["food","dining","restaurant"]):
        food_exp = df_exp[df_exp["category"]=="Food"]["amount"].sum() if not df_exp.empty else 0
        return f"🍕 Your total food spending is ₹{food_exp:,.0f}. Cooking at home can save 40-60% on food costs."

    if any(w in msg for w in ["50/30/20","budget rule","rule"]):
        needs = total_inc * 0.5
        wants = total_inc * 0.3
        invest = total_inc * 0.2
        return (f"📐 **50/30/20 Rule** based on your income of ₹{total_inc:,.0f}:\n\n"
                f"• **Needs (50%):** ₹{needs:,.0f} — rent, food, transport, utilities\n"
                f"• **Wants (30%):** ₹{wants:,.0f} — entertainment, shopping, dining out\n"
                f"• **Savings (20%):** ₹{invest:,.0f} — emergency fund, investments, goals")

    return (f"I can help with your finances! Your current savings rate is **{savings_rate:.1f}%**. "
            f"Try asking me: 'Where am I overspending?', 'Summarise my finances', or 'How can I save more?'")

