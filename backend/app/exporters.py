"""CSV / Excel / PDF exports: parameters, assumptions, summary, full ledger."""
from __future__ import annotations

import csv
import io

LEDGER_COLUMNS = [
    "event_id", "date", "sequence", "event_name", "payment_amount",
    "principal_applied", "interest_applied", "fees_applied",
    "interest_accrued", "fee_accrued", "interest_capitalized",
    "principal_balance", "unpaid_interest", "unpaid_fees",
    "total_balance", "note",
]

MONEY_COLUMNS = {
    "payment_amount", "principal_applied", "interest_applied", "fees_applied",
    "interest_accrued", "fee_accrued", "interest_capitalized",
    "principal_balance", "unpaid_interest", "unpaid_fees", "total_balance",
}


def _fmt(value) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        return f"{value:.2f}"
    if isinstance(value, (list, dict)):
        return _fmt_compound(value)
    return str(value)


def _fmt_compound(value) -> str:
    if isinstance(value, list):
        if not value:
            return "(none)"
        return "; ".join(_fmt_compound(v) for v in value)
    if isinstance(value, dict):
        return ", ".join(f"{k}={_fmt(v)}" for k, v in value.items())
    return _fmt(value)


def export_csv(config: dict, result: dict) -> bytes:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["Loan Simulation Export"])
    writer.writerow([])
    writer.writerow(["Parameters"])
    writer.writerow(["parameter", "value"])
    for key, value in config.items():
        writer.writerow([key, _fmt(value)])
    writer.writerow([])
    writer.writerow(["Summary"])
    writer.writerow(["field", "value"])
    for key, value in result["summary"].items():
        writer.writerow([key, _fmt(value)])
    writer.writerow([])
    writer.writerow(["Assumptions"])
    for assumption in result["assumptions"]:
        writer.writerow([assumption])
    writer.writerow([])
    writer.writerow(["Warnings"])
    if result["warnings"]:
        for warning in result["warnings"]:
            writer.writerow([warning])
    else:
        writer.writerow(["(none)"])
    writer.writerow([])
    writer.writerow(["Ledger"])
    writer.writerow(LEDGER_COLUMNS)
    for row in result["ledger"]:
        writer.writerow([_fmt(row[col]) if col in MONEY_COLUMNS else row[col]
                         for col in LEDGER_COLUMNS])
    return buffer.getvalue().encode("utf-8")


def export_xlsx(config: dict, result: dict) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font
    from openpyxl.utils import get_column_letter

    bold = Font(bold=True)
    workbook = Workbook()

    sheet = workbook.active
    sheet.title = "Summary"
    sheet.append(["Loan Simulation Export"])
    sheet["A1"].font = Font(bold=True, size=14)
    sheet.append([])
    sheet.append(["Parameters"])
    sheet.cell(row=sheet.max_row, column=1).font = bold
    for key, value in config.items():
        sheet.append([key, _fmt(value)])
    sheet.append([])
    sheet.append(["Summary"])
    sheet.cell(row=sheet.max_row, column=1).font = bold
    for key, value in result["summary"].items():
        sheet.append([key, value if isinstance(value, (int, float)) and not isinstance(value, bool) else _fmt(value)])
    sheet.column_dimensions["A"].width = 34
    sheet.column_dimensions["B"].width = 90

    notes = workbook.create_sheet("Assumptions")
    notes.append(["Assumptions"])
    notes["A1"].font = bold
    for assumption in result["assumptions"]:
        notes.append([assumption])
    notes.append([])
    notes.append(["Warnings"])
    notes.cell(row=notes.max_row, column=1).font = bold
    for warning in result["warnings"] or ["(none)"]:
        notes.append([warning])
    notes.column_dimensions["A"].width = 140

    ledger = workbook.create_sheet("Ledger")
    ledger.append(LEDGER_COLUMNS)
    for cell in ledger[1]:
        cell.font = bold
    for row in result["ledger"]:
        ledger.append([row[col] for col in LEDGER_COLUMNS])
    ledger.freeze_panes = "A2"
    widths = [9, 12, 9, 24, 14, 15, 14, 12, 14, 11, 16, 16, 15, 12, 14, 70]
    for idx, width in enumerate(widths, start=1):
        ledger.column_dimensions[get_column_letter(idx)].width = width
    for col_idx, col in enumerate(LEDGER_COLUMNS, start=1):
        if col in MONEY_COLUMNS:
            letter = get_column_letter(col_idx)
            for cell in ledger[letter][1:]:
                cell.number_format = '#,##0.00'

    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def export_pdf(config: dict, result: dict) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import (
        Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle,
    )

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer, pagesize=landscape(A4),
        leftMargin=12 * mm, rightMargin=12 * mm,
        topMargin=12 * mm, bottomMargin=12 * mm,
        title="Loan Simulation Export",
    )
    styles = getSampleStyleSheet()
    story = [Paragraph("Loan Simulation Export", styles["Title"])]

    def kv_table(title: str, items: dict):
        story.append(Spacer(1, 4 * mm))
        story.append(Paragraph(title, styles["Heading2"]))
        rows = [[Paragraph(f"<b>{key}</b>", styles["BodyText"]),
                 Paragraph(_fmt(value), styles["BodyText"])]
                for key, value in items.items()]
        table = Table(rows, colWidths=[70 * mm, 190 * mm])
        table.setStyle(TableStyle([
            ("GRID", (0, 0), (-1, -1), 0.25, colors.grey),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ]))
        story.append(table)

    kv_table("Parameters", config)
    kv_table("Summary", result["summary"])

    story.append(Spacer(1, 4 * mm))
    story.append(Paragraph("Assumptions", styles["Heading2"]))
    for assumption in result["assumptions"]:
        story.append(Paragraph(f"- {assumption}", styles["BodyText"]))
    story.append(Spacer(1, 3 * mm))
    story.append(Paragraph("Warnings", styles["Heading2"]))
    for warning in result["warnings"] or ["(none)"]:
        story.append(Paragraph(f"- {warning}", styles["BodyText"]))

    story.append(Spacer(1, 4 * mm))
    story.append(Paragraph("Ledger", styles["Heading2"]))
    header = ["ID", "Date", "Seq", "Event", "Payment", "Principal\napplied",
              "Interest\napplied", "Fees\napplied", "Interest\naccrued",
              "Fee\naccrued", "Interest\ncapitalized", "Principal\nbalance",
              "Unpaid\ninterest", "Unpaid\nfees", "Total\nbalance", "Note"]
    rows = [header]
    for row in result["ledger"]:
        rows.append([
            str(row["event_id"]), row["date"], str(row["sequence"]),
            row["event_name"],
            *[_fmt(row[col]) for col in LEDGER_COLUMNS[4:15]],
            row["note"],
        ])
    col_widths = [10 * mm, 20 * mm, 9 * mm, 32 * mm] + [19 * mm] * 11 + [55 * mm]
    table = Table(rows, colWidths=col_widths, repeatRows=1)
    table.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.25, colors.grey),
        ("BACKGROUND", (0, 0), (-1, 0), colors.lightgrey),
        ("FONTSIZE", (0, 0), (-1, -1), 6),
        ("LEADING", (0, 0), (-1, -1), 7),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
    ]))
    story.append(table)
    doc.build(story)
    return buffer.getvalue()
