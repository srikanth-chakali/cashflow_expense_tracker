"""Savings Goals page – set financial targets and track progress."""
import streamlit as st
import pandas as pd
import plotly.graph_objects as go
from datetime import date, datetime
from modules.db import fetchall_dict, execute

GOAL_COLORS = ["#00ffa3","#8b5cf6","#f472b6","#22d3ee","#fbbf24","#f43f5e","#34d399","#a78bfa"]


def show_savings_goals():
    uid = st.session_state.user_id

    st.markdown("""
    <div class="cf-section-title">🏆 Savings Goals</div>
    <div class="cf-section-sub">Set financial goals and watch your progress grow</div>
    """, unsafe_allow_html=True)

    goals = fetchall_dict("SELECT * FROM savings_goals WHERE user_id=%s ORDER BY created_at DESC", (uid,))

    # ── Add Goal ──────────────────────────────────────────────────────
    with st.expander("🎯 Create New Savings Goal", expanded=not goals):
        with st.form("goal_form"):
            c1, c2 = st.columns(2)
            with c1:
                gname = st.text_input("Goal Name", placeholder="e.g. Emergency Fund, New Laptop, Trip to Goa")
            with c2:
                gtarget = st.number_input("Target Amount (₹)", min_value=100.0, step=500.0, value=50000.0)
            c3, c4, c5 = st.columns(3)
            with c3:
                gsaved = st.number_input("Already Saved (₹)", min_value=0.0, step=100.0)
            with c4:
                gdeadline = st.date_input("Deadline (optional)", value=None)
            with c5:
                gcolor = st.selectbox("Color", GOAL_COLORS, index=0)
            submitted = st.form_submit_button("🚀 Create Goal", type="primary")

        if submitted:
            if not gname:
                st.error("Please enter a goal name.")
            else:
                execute(
                    "INSERT INTO savings_goals (user_id,name,target_amount,saved_amount,deadline,color) VALUES (%s,%s,%s,%s,%s,%s)",
                    (uid, gname, gtarget, gsaved, str(gdeadline) if gdeadline else None, gcolor)
                )
                st.success(f"Goal **{gname}** created! 🎉")
                st.rerun()

    if not goals:
        st.info("No savings goals yet. Create your first goal above!")
        return

    # ── Goals Grid ────────────────────────────────────────────────────
    st.markdown(f"### 🏅 {len(goals)} Active Goal{'s' if len(goals)!=1 else ''}")

    n_cols = 2
    for i in range(0, len(goals), n_cols):
        cols = st.columns(n_cols)
        for col, goal in zip(cols, goals[i:i+n_cols]):
            with col:
                target = float(goal["target_amount"])
                saved = float(goal.get("saved_amount") or 0)
                pct = min(saved / target, 1.0) if target > 0 else 0
                remaining = max(target - saved, 0)
                color = goal.get("color", "#00ffa3")

                # Deadline countdown
                deadline_str = ""
                if goal.get("deadline"):
                    try:
                        dl = datetime.strptime(str(goal["deadline"])[:10], "%Y-%m-%d").date()
                        days_left = (dl - date.today()).days
                        deadline_str = f"⏳ {days_left} days left" if days_left > 0 else "⌛ Deadline passed"
                    except Exception:
                        deadline_str = str(goal["deadline"])[:10]

                st.markdown(f"""
                <div style="background:rgba(255,255,255,0.03);border:1px solid rgba(255,255,255,0.08);
                            border-top:3px solid {color};border-radius:16px;padding:20px;margin-bottom:14px;">
                  <div style="display:flex;justify-content:space-between;align-items:flex-start;margin-bottom:14px;">
                    <div>
                      <div style="font-size:0.95rem;font-weight:700;color:#f8fafc;">{goal['name']}</div>
                      <div style="font-size:0.7rem;color:#475569;margin-top:3px;">{deadline_str}</div>
                    </div>
                    <div style="text-align:right;">
                      <div style="font-size:1.4rem;font-weight:800;color:{color};">{pct*100:.0f}%</div>
                      <div style="font-size:0.65rem;color:#475569;">complete</div>
                    </div>
                  </div>
                  <div style="background:rgba(255,255,255,0.06);border-radius:999px;height:8px;margin-bottom:12px;">
                    <div style="background:{color};width:{pct*100:.1f}%;height:8px;border-radius:999px;"></div>
                  </div>
                  <div style="display:flex;justify-content:space-between;font-size:0.78rem;">
                    <span style="color:{color};font-weight:600;">Saved: ₹{saved:,.0f}</span>
                    <span style="color:#475569;">Target: ₹{target:,.0f}</span>
                  </div>
                  <div style="font-size:0.75rem;color:#64748b;margin-top:4px;">Remaining: ₹{remaining:,.0f}</div>
                </div>
                """, unsafe_allow_html=True)

                # Add money to goal
                add_key = f"add_goal_{goal['id']}"
                with st.expander(f"💸 Add to {goal['name'][:20]}", expanded=False):
                    new_saved = st.number_input("Add amount (₹)", min_value=0.0, step=100.0,
                                                key=f"add_amt_{goal['id']}")
                    if st.button("Add Savings", key=f"btn_add_{goal['id']}", type="primary"):
                        execute("UPDATE savings_goals SET saved_amount=saved_amount+%s WHERE id=%s AND user_id=%s",
                                (new_saved, int(goal["id"]), uid))
                        st.rerun()

                if st.button(f"🗑 Delete Goal", key=f"del_goal_{goal['id']}", use_container_width=True):
                    execute("DELETE FROM savings_goals WHERE id=%s AND user_id=%s", (int(goal["id"]), uid))
                    st.rerun()

    # ── Summary gauge ─────────────────────────────────────────────────
    if goals:
        total_target = sum(float(g["target_amount"]) for g in goals)
        total_saved = sum(float(g.get("saved_amount") or 0) for g in goals)
        st.markdown("### 📊 Overall Savings Progress")
        col_g1, col_g2 = st.columns([1, 2])
        with col_g1:
            overall_pct = total_saved / total_target if total_target > 0 else 0
            fig = go.Figure(go.Pie(
                values=[total_saved, max(total_target - total_saved, 0)],
                labels=["Saved","Remaining"],
                hole=0.7,
                marker=dict(colors=["#00ffa3","rgba(255,255,255,0.06)"]),
            ))
            fig.add_annotation(text=f"{overall_pct*100:.0f}%", x=0.5, y=0.5,
                               font=dict(size=28, color="#f8fafc", family="JetBrains Mono"),
                               showarrow=False)
            fig.update_layout(paper_bgcolor="rgba(0,0,0,0)", showlegend=False,
                               margin=dict(l=0, r=0, t=0, b=0), height=200)
            st.plotly_chart(fig, use_container_width=True)
        with col_g2:
            st.metric("Total Targeted", f"₹{total_target:,.0f}")
            st.metric("Total Saved", f"₹{total_saved:,.0f}")
            st.metric("Still Needed", f"₹{max(total_target-total_saved,0):,.0f}")

