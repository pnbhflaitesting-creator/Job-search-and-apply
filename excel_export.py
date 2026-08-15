"""Build the downloadable Excel sheet of job postings.

Produces an .xlsx with one row per posting: rank, relevancy score, title,
company, company type, location, salary, matched skills, posted date, source,
and a clickable Apply link. The score breakdown columns make the match
transparent. Uses openpyxl so the file opens cleanly in Excel / Google Sheets.
"""

import io

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

HEADERS = [
    ("Rank", 6), ("Match %", 9), ("Job Title", 34), ("Company", 22),
    ("Type", 14), ("Location", 22), ("Salary", 20), ("Matched Skills", 34),
    ("Posted", 14), ("Source", 12), ("Apply Link", 46),
]

_HEADER_FILL = PatternFill("solid", fgColor="1F2630")
_HEADER_FONT = Font(bold=True, color="FFFFFF")
_LINK_FONT = Font(color="0563C1", underline="single")


def _score_fill(score):
    """Green-ish for strong matches, amber for medium, muted for weak."""
    if score >= 75:
        return PatternFill("solid", fgColor="D5F2E3")
    if score >= 50:
        return PatternFill("solid", fgColor="FBF3D5")
    return PatternFill("solid", fgColor="F2D5D5")


def build_workbook(results, query_text=""):
    """Return the .xlsx as bytes for the given scored results."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Job Matches"

    # Header row.
    for col, (label, width) in enumerate(HEADERS, start=1):
        cell = ws.cell(row=1, column=col, value=label)
        cell.fill = _HEADER_FILL
        cell.font = _HEADER_FONT
        cell.alignment = Alignment(vertical="center", horizontal="left")
        ws.column_dimensions[get_column_letter(col)].width = width
    ws.freeze_panes = "A2"
    ws.row_dimensions[1].height = 20

    for i, r in enumerate(results, start=1):
        row = i + 1
        skills = ", ".join(r.get("matched_skills", []))
        ws.cell(row=row, column=1, value=i)
        score_cell = ws.cell(row=row, column=2, value=r.get("score"))
        score_cell.fill = _score_fill(r.get("score", 0))
        score_cell.font = Font(bold=True)
        ws.cell(row=row, column=3, value=r.get("title"))
        ws.cell(row=row, column=4, value=r.get("company"))
        ws.cell(row=row, column=5, value=r.get("company_type_label",
                                               r.get("company_type", "")))
        ws.cell(row=row, column=6, value=r.get("location"))
        ws.cell(row=row, column=7, value=r.get("salary") or "Not disclosed")
        ws.cell(row=row, column=8, value=skills)
        ws.cell(row=row, column=9, value=r.get("posted") or "")
        ws.cell(row=row, column=10, value=r.get("source"))

        url = r.get("apply_url") or ""
        link_cell = ws.cell(row=row, column=11, value=url or "—")
        if url:
            link_cell.hyperlink = url
            link_cell.font = _LINK_FONT

        for col in (3, 6, 8):
            ws.cell(row=row, column=col).alignment = Alignment(wrap_text=True,
                                                               vertical="top")

    # A small note row under the table for context.
    note_row = len(results) + 3
    note = ws.cell(row=note_row, column=1,
                   value=(f'Search: "{query_text}"  ·  {len(results)} matches  ·  '
                          "Ranked by relevancy. Verify openings on each company's "
                          "site before applying."))
    note.font = Font(italic=True, color="808080")

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf.getvalue()
