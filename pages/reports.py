"""Reports page – PDF reports and CSV/Excel exports."""
import streamlit as st
import pandas as pd
import io
from datetime import datetime, date
from modules.db import fetchall_dict


def show_reports():
    uid = st.session_state.user_id
    uname = st.session_state.get("username", "User")

    st.markdown("""
    <div class="cf-section-title">📄 Reports & Exports</div>
    <div class="cf-section-sub">Generate branded PDF reports and export data to CSV or Excel</div>
    """, unsafe_allow_html=True)

    expenses = fetchall_dict("SELECT * FROM expenses WHERE user_id=%s ORDER BY expense_date DESC", (uid,))
    incomes  = fetchall_dict("SELECT * FROM income WHERE user_id=%s ORDER BY date DESC", (uid,))

    df_exp = pd.DataFrame(expenses) if expenses else pd.DataFrame(columns=["expense_date","category","payment","amount","description"])
    df_inc = pd.DataFrame(incomes)  if incomes  else pd.DataFrame(columns=["date","source","amount","note"])

    if not df_exp.empty:
        df_exp["amount"] = pd.to_numeric(df_exp["amount"], errors="coerce")
        df_exp["expense_date"] = pd.to_datetime(df_exp["expense_date"], errors="coerce")
    if not df_inc.empty:
        df_inc["amount"] = pd.to_numeric(df_inc["amount"], errors="coerce")

    # ── Period filter ─────────────────────────────────────────────────
    st.markdown("### 📅 Select Report Period")
    pc1, pc2 = st.columns(2)
    with pc1:
        start_date = st.date_input("From", value=date(date.today().year, 1, 1))
    with pc2:
        end_date = st.date_input("To", value=date.today())

    if not df_exp.empty:
        df_exp_f = df_exp[(df_exp["expense_date"].dt.date >= start_date) &
                          (df_exp["expense_date"].dt.date <= end_date)]
    else:
        df_exp_f = df_exp

    if not df_inc.empty:
        df_inc["date"] = pd.to_datetime(df_inc["date"], errors="coerce")
        df_inc_f = df_inc[(df_inc["date"].dt.date >= start_date) &
                          (df_inc["date"].dt.date <= end_date)]
    else:
        df_inc_f = df_inc

    total_exp = df_exp_f["amount"].sum() if not df_exp_f.empty else 0
    total_inc = df_inc_f["amount"].sum() if not df_inc_f.empty else 0
    net = total_inc - total_exp

    # ── Summary metrics ───────────────────────────────────────────────
    mc1, mc2, mc3, mc4 = st.columns(4)
    with mc1: st.metric("Income", f"₹{total_inc:,.0f}")
    with mc2: st.metric("Expenses", f"₹{total_exp:,.0f}")
    with mc3: st.metric("Net Savings", f"₹{net:,.0f}")
    with mc4: st.metric("Transactions", len(df_exp_f) + len(df_inc_f))

    st.markdown("<div style='margin:16px 0;'></div>", unsafe_allow_html=True)

    # ── Export Section ────────────────────────────────────────────────
    st.markdown("### ⬇ Export Data")
    ec1, ec2, ec3 = st.columns(3)

    # CSV
    with ec1:
        if not df_exp_f.empty:
            csv_data = df_exp_f.drop(columns=["user_id","id"], errors="ignore").to_csv(index=False)
            st.download_button("📥 Expenses CSV", csv_data, f"cashflow_expenses_{start_date}_{end_date}.csv",
                               "text/csv", use_container_width=True)
        else:
            st.button("📥 Expenses CSV", disabled=True, use_container_width=True)

    with ec2:
        if not df_inc_f.empty:
            inc_csv = df_inc_f.drop(columns=["user_id","id"], errors="ignore").to_csv(index=False)
            st.download_button("📥 Income CSV", inc_csv, f"cashflow_income_{start_date}_{end_date}.csv",
                               "text/csv", use_container_width=True)
        else:
            st.button("📥 Income CSV", disabled=True, use_container_width=True)

    # Excel
    with ec3:
        if not df_exp_f.empty or not df_inc_f.empty:
            excel_buf = io.BytesIO()
            with pd.ExcelWriter(excel_buf, engine="openpyxl") as writer:
                if not df_exp_f.empty:
                    df_exp_f.drop(columns=["user_id","id"], errors="ignore").to_excel(writer, sheet_name="Expenses", index=False)
                if not df_inc_f.empty:
                    df_inc_f.drop(columns=["user_id","id"], errors="ignore").to_excel(writer, sheet_name="Income", index=False)
                # Summary sheet
                summary_df = pd.DataFrame({
                    "Metric": ["Total Income","Total Expenses","Net Savings","Savings Rate (%)"],
                    "Value": [f"₹{total_inc:,.2f}", f"₹{total_exp:,.2f}", f"₹{net:,.2f}",
                              f"{(net/total_inc*100):.1f}%" if total_inc > 0 else "N/A"]
                })
                summary_df.to_excel(writer, sheet_name="Summary", index=False)
            excel_buf.seek(0)
            st.download_button("📊 Full Excel Report", excel_buf,
                               f"cashflow_report_{start_date}_{end_date}.xlsx",
                               "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                               use_container_width=True)
        else:
            st.button("📊 Full Excel Report", disabled=True, use_container_width=True)

    # ── PDF Report ────────────────────────────────────────────────────
    st.markdown("### 📄 Generate PDF Report")
    if st.button("🖨 Generate Branded PDF Report", type="primary", use_container_width=False):
        pdf_bytes = _generate_pdf(uname, start_date, end_date, df_exp_f, df_inc_f,
                                   total_inc, total_exp, net)
        st.download_button("⬇ Download PDF", pdf_bytes,
                           f"cashflow_report_{start_date}_{end_date}.pdf",
                           "application/pdf", use_container_width=False)

    # ── Data Tables ───────────────────────────────────────────────────
    st.markdown("### 📋 Data Preview")
    t1, t2 = st.tabs(["💸 Expenses", "💵 Income"])
    with t1:
        if not df_exp_f.empty:
            st.dataframe(df_exp_f.drop(columns=["user_id","id","is_recurring"], errors="ignore"),
                         use_container_width=True, height=320)
        else:
            st.info("No expenses in this period.")
    with t2:
        if not df_inc_f.empty:
            st.dataframe(df_inc_f.drop(columns=["user_id","id","is_recurring"], errors="ignore"),
                         use_container_width=True, height=320)
        else:
            st.info("No income in this period.")


def _generate_pdf(uname, start_date, end_date, df_exp, df_inc,
                  total_inc, total_exp, net):
    """Generate a branded PDF report using reportlab."""
    try:
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.units import cm
        from reportlab.lib import colors
        from reportlab.platypus import (SimpleDocTemplate, Paragraph, Spacer,
                                         Table, TableStyle, HRFlowable)
        from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
        from reportlab.lib.enums import TA_CENTER, TA_LEFT

        buf = io.BytesIO()
        doc = SimpleDocTemplate(buf, pagesize=A4,
                                topMargin=2*cm, bottomMargin=2*cm,
                                leftMargin=2*cm, rightMargin=2*cm)

        styles = getSampleStyleSheet()
        bg_dark = colors.HexColor("#05070f")
        green   = colors.HexColor("#00ffa3")
        purple  = colors.HexColor("#8b5cf6")
        text    = colors.HexColor("#f1f5f9")
        text2   = colors.HexColor("#94a3b8")
        red     = colors.HexColor("#f43f5e")

        def h1(txt):
            return Paragraph(txt, ParagraphStyle("h1", parent=styles["Heading1"],
                             fontSize=22, textColor=text, fontName="Helvetica-Bold",
                             spaceAfter=4, alignment=TA_LEFT))
        def h2(txt):
            return Paragraph(txt, ParagraphStyle("h2", parent=styles["Heading2"],
                             fontSize=13, textColor=green, fontName="Helvetica-Bold",
                             spaceAfter=4, alignment=TA_LEFT))
        def body(txt, color=None):
            return Paragraph(txt, ParagraphStyle("body", parent=styles["Normal"],
                             fontSize=10, textColor=color or text2, fontName="Helvetica",
                             spaceAfter=4))

        story = []

        # Header
        story.append(h1("₹  CASHFLOW"))
        story.append(body("FINANCIAL REPORT — TRACK SMARTER", text2))
        story.append(HRFlowable(width="100%", color=green, thickness=1.5))
        story.append(Spacer(1, 0.3*cm))
        story.append(body(f"<b>Report for:</b> {uname}  |  "
                          f"<b>Period:</b> {start_date} to {end_date}  |  "
                          f"<b>Generated:</b> {datetime.now().strftime('%d %b %Y, %H:%M')}"))
        story.append(Spacer(1, 0.5*cm))

        # Summary table
        story.append(h2("Financial Summary"))
        savings_rate = (net / total_inc * 100) if total_inc > 0 else 0
        summary_data = [
            ["Metric", "Amount"],
            ["Total Income", f"₹{total_inc:,.2f}"],
            ["Total Expenses", f"₹{total_exp:,.2f}"],
            ["Net Savings", f"₹{net:,.2f}"],
            ["Savings Rate", f"{savings_rate:.1f}%"],
        ]
        t = Table(summary_data, colWidths=[8*cm, 8*cm])
        t.setStyle(TableStyle([
            ("BACKGROUND", (0,0), (-1,0), purple),
            ("TEXTCOLOR", (0,0), (-1,0), text),
            ("FONTNAME", (0,0), (-1,0), "Helvetica-Bold"),
            ("FONTSIZE", (0,0), (-1,-1), 10),
            ("ROWBACKGROUNDS", (0,1), (-1,-1), [colors.HexColor("#080d1a"), colors.HexColor("#0c1122")]),
            ("TEXTCOLOR", (0,1), (-1,-1), text2),
            ("TEXTCOLOR", (1,3), (1,3), green if net >= 0 else red),
            ("ALIGN", (1,0), (1,-1), "RIGHT"),
            ("GRID", (0,0), (-1,-1), 0.5, colors.HexColor("#1e293b")),
            ("TOPPADDING", (0,0), (-1,-1), 8),
            ("BOTTOMPADDING", (0,0), (-1,-1), 8),
        ]))
        story.append(t)
        story.append(Spacer(1, 0.5*cm))

        # Category breakdown
        if not df_exp.empty:
            story.append(h2("Spending by Category"))
            df_exp2 = df_exp.copy()
            df_exp2["amount"] = pd.to_numeric(df_exp2["amount"], errors="coerce")
            cat_totals = df_exp2.groupby("category")["amount"].sum().sort_values(ascending=False)
            cat_data = [["Category", "Amount", "% of Total"]]
            for cat, amt in cat_totals.items():
                pct = amt / total_exp * 100 if total_exp > 0 else 0
                cat_data.append([cat, f"₹{amt:,.2f}", f"{pct:.1f}%"])
            t2 = Table(cat_data, colWidths=[7*cm, 5*cm, 4*cm])
            t2.setStyle(TableStyle([
                ("BACKGROUND", (0,0), (-1,0), purple),
                ("TEXTCOLOR", (0,0), (-1,0), text),
                ("FONTNAME", (0,0), (-1,0), "Helvetica-Bold"),
                ("FONTSIZE", (0,0), (-1,-1), 9),
                ("ROWBACKGROUNDS", (0,1), (-1,-1), [colors.HexColor("#080d1a"), colors.HexColor("#0c1122")]),
                ("TEXTCOLOR", (0,1), (-1,-1), text2),
                ("ALIGN", (1,0), (-1,-1), "RIGHT"),
                ("GRID", (0,0), (-1,-1), 0.5, colors.HexColor("#1e293b")),
                ("TOPPADDING", (0,0), (-1,-1), 6),
                ("BOTTOMPADDING", (0,0), (-1,-1), 6),
            ]))
            story.append(t2)
            story.append(Spacer(1, 0.5*cm))

        # Recent transactions (top 20)
        if not df_exp.empty:
            story.append(h2("Recent Expenses (Top 20)"))
            txn_data = [["Date", "Category", "Payment", "Description", "Amount"]]
            for _, row in df_exp.head(20).iterrows():
                txn_data.append([
                    str(row.get("expense_date",""))[:10],
                    str(row.get("category","")),
                    str(row.get("payment","")),
                    str(row.get("description",""))[:30],
                    f"₹{float(row.get('amount',0)):,.2f}",
                ])
            t3 = Table(txn_data, colWidths=[2.8*cm, 3.5*cm, 3*cm, 5*cm, 3*cm])
            t3.setStyle(TableStyle([
                ("BACKGROUND", (0,0), (-1,0), purple),
                ("TEXTCOLOR", (0,0), (-1,0), text),
                ("FONTNAME", (0,0), (-1,0), "Helvetica-Bold"),
                ("FONTSIZE", (0,0), (-1,-1), 8),
                ("ROWBACKGROUNDS", (0,1), (-1,-1), [colors.HexColor("#080d1a"), colors.HexColor("#0c1122")]),
                ("TEXTCOLOR", (0,1), (-1,-1), text2),
                ("ALIGN", (-1,0), (-1,-1), "RIGHT"),
                ("GRID", (0,0), (-1,-1), 0.3, colors.HexColor("#1e293b")),
                ("TOPPADDING", (0,0), (-1,-1), 5),
                ("BOTTOMPADDING", (0,0), (-1,-1), 5),
            ]))
            story.append(t3)

        # Footer
        story.append(Spacer(1, 1*cm))
        story.append(HRFlowable(width="100%", color=colors.HexColor("#1e293b"), thickness=0.5))
        story.append(body(f"CASHFLOW — Your financial clarity engine | Generated on {datetime.now().strftime('%d %b %Y')}", text2))

        doc.build(story)
        buf.seek(0)
        return buf.read()

    except ImportError:
        return b"reportlab not installed. Run: pip install reportlab"
    except Exception as e:
        return f"PDF generation error: {e}".encode()

