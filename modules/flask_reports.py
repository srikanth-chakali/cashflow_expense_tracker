from collections import defaultdict
from decimal import Decimal
from html import escape
from io import BytesIO
from pathlib import Path


def _report_totals(transactions):
    income = Decimal("0.00")
    expenses = Decimal("0.00")
    by_category = defaultdict(lambda: Decimal("0.00"))
    for item in transactions:
        amount = Decimal(str(item["amount"])).quantize(Decimal("0.01"))
        if item["transaction_type"] == "income":
            income += amount
        else:
            expenses += amount
            by_category[item["category"] or "Uncategorized"] += amount
    savings = income - expenses
    savings_rate = (savings * 100 / income) if income else None
    return income, expenses, savings, savings_rate, by_category


def _safe_excel_text(value):
    text = str(value or "")
    if text.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + text
    return text


def safe_export_text(value):
    return _safe_excel_text(value)


def build_excel_report(transactions):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    income, expenses, savings, savings_rate, by_category = _report_totals(transactions)
    workbook = Workbook()
    summary = workbook.active
    summary.title = "Summary"
    summary.append(["CASHFLOW - Financial Summary"])
    summary.append(["Income", float(income)])
    summary.append(["Expenses", float(expenses)])
    summary.append(["Net savings", float(savings)])
    summary.append(["Savings rate (%)", float(savings_rate) if savings_rate is not None else None])
    summary.append([])
    summary.append(["Category", "Expenses"])
    for category, amount in sorted(by_category.items(), key=lambda item: item[1], reverse=True):
        summary.append([category, float(amount)])

    transactions_sheet = workbook.create_sheet("Transactions")
    transactions_sheet.append(
        ["Type", "Date", "Category", "Payment", "Amount", "Description"]
    )
    for item in transactions:
        transactions_sheet.append([
            item["transaction_type"].title(),
            _safe_excel_text(item["transaction_date"]),
            _safe_excel_text(item["category"]),
            _safe_excel_text(item["payment"]),
            float(Decimal(str(item["amount"]))),
            _safe_excel_text(item["description"]),
        ])

    for sheet in workbook.worksheets:
        sheet.freeze_panes = "A2"
        sheet.auto_filter.ref = sheet.dimensions
        for cell in sheet[1]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="173B35")
            cell.alignment = Alignment(vertical="center")
        for row in sheet.iter_rows():
            for cell in row:
                if cell.column == 2 and isinstance(cell.value, (int, float)):
                    cell.number_format = '#,##0.00'
                cell.alignment = Alignment(vertical="top")
        for column_cells in sheet.columns:
            width = max(
                (len(str(cell.value)) for cell in column_cells if cell.value is not None),
                default=10,
            )
            sheet.column_dimensions[get_column_letter(column_cells[0].column)].width = min(
                max(width + 2, 12), 48
            )

    output = BytesIO()
    workbook.save(output)
    output.seek(0)
    return output


def build_pdf_report(transactions, period, logo_path):
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_LEFT
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import inch
    from reportlab.platypus import (
        Image,
        Paragraph,
        SimpleDocTemplate,
        Spacer,
        Table,
        TableStyle,
    )

    income, expenses, savings, savings_rate, by_category = _report_totals(transactions)
    output = BytesIO()
    document = SimpleDocTemplate(
        output,
        pagesize=letter,
        rightMargin=0.55 * inch,
        leftMargin=0.55 * inch,
        topMargin=0.62 * inch,
        bottomMargin=0.62 * inch,
        title="CASHFLOW Financial Report",
        author="CASHFLOW",
    )
    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(
        name="CashflowTitle",
        parent=styles["Title"],
        alignment=TA_LEFT,
        textColor=colors.HexColor("#173B35"),
        fontSize=20,
        spaceAfter=4,
    ))
    styles.add(ParagraphStyle(
        name="CashflowSmall",
        parent=styles["Normal"],
        fontSize=8,
        leading=10,
        textColor=colors.HexColor("#475569"),
    ))
    styles.add(ParagraphStyle(
        name="CashflowCell",
        parent=styles["Normal"],
        fontSize=7.5,
        leading=9,
        wordWrap="CJK",
    ))
    story = []
    logo = Path(logo_path)
    if logo.is_file():
        mark = Image(str(logo), width=0.38 * inch, height=0.38 * inch)
        mark.hAlign = "LEFT"
        story.append(mark)
    story.append(Paragraph("CASHFLOW - Track Smarter", styles["CashflowTitle"]))
    story.append(Paragraph(f"Financial report | Period: {period}", styles["CashflowSmall"]))
    story.append(Spacer(1, 12))

    summary_rows = [
        ["Income", "Expenses", "Net savings", "Savings rate"],
        [
            f"INR {income:,.2f}",
            f"INR {expenses:,.2f}",
            f"INR {savings:,.2f}",
            f"{savings_rate:.1f}%" if savings_rate is not None else "N/A",
        ],
    ]
    summary_table = Table(summary_rows, colWidths=[1.75 * inch] * 4)
    summary_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#173B35")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTNAME", (0, 1), (-1, -1), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("BACKGROUND", (0, 1), (-1, -1), colors.HexColor("#F1F5F9")),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 7),
        ("RIGHTPADDING", (0, 0), (-1, -1), 7),
        ("TOPPADDING", (0, 0), (-1, -1), 7),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
    ]))
    story.extend([summary_table, Spacer(1, 16)])

    story.append(Paragraph("Expense by category", styles["Heading2"]))
    category_rows = [["Category", "Expenses (INR)"]]
    category_rows.extend(
        [[category, f"{amount:,.2f}"] for category, amount
         in sorted(by_category.items(), key=lambda item: item[1], reverse=True)]
    )
    if len(category_rows) == 1:
        category_rows.append(["No expense records", "0.00"])
    category_table = Table(category_rows, colWidths=[4.7 * inch, 2.3 * inch], repeatRows=1)
    category_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E2E8F0")),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("ALIGN", (1, 0), (1, -1), "RIGHT"),
        ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#CBD5E1")),
        ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
    ]))
    story.extend([category_table, Spacer(1, 16)])

    story.append(Paragraph("Transactions", styles["Heading2"]))
    transaction_rows = [[
        "Date", "Type", "Category", "Payment", "Amount (INR)", "Description"
    ]]
    for item in transactions:
        transaction_rows.append([
            Paragraph(escape(str(item["transaction_date"])), styles["CashflowCell"]),
            Paragraph(item["transaction_type"].title(), styles["CashflowCell"]),
            Paragraph(escape(str(item["category"] or "-")), styles["CashflowCell"]),
            Paragraph(escape(str(item["payment"] or "-")), styles["CashflowCell"]),
            Paragraph(f"{Decimal(str(item['amount'])):,.2f}", styles["CashflowCell"]),
            Paragraph(escape(str(item["description"] or "-")), styles["CashflowCell"]),
        ])
    if len(transaction_rows) == 1:
        transaction_rows.append(["-", "No transactions", "-", "-", "0.00", "-"])
    transactions_table = Table(
        transaction_rows,
        colWidths=[0.8 * inch, 0.7 * inch, 1.0 * inch, 0.85 * inch, 0.9 * inch, 2.75 * inch],
        repeatRows=1,
        splitByRow=1,
    )
    transactions_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#173B35")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 7.5),
        ("ALIGN", (4, 1), (4, -1), "RIGHT"),
        ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#CBD5E1")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    story.append(transactions_table)

    def add_page_footer(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(colors.HexColor("#64748B"))
        canvas.drawString(0.55 * inch, 0.34 * inch, "CASHFLOW - Personal Finance Report")
        canvas.drawRightString(7.95 * inch, 0.34 * inch, f"Page {doc.page}")
        canvas.restoreState()

    document.build(story, onFirstPage=add_page_footer, onLaterPages=add_page_footer)
    output.seek(0)
    return output
