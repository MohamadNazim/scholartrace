from __future__ import annotations

import io
from typing import List

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from models.schemas import AuditReport


def _esc(val: object) -> str:
    return (
        str(val or "")
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def generate_audit_pdf_bytes(report: AuditReport) -> bytes:
    """
    Generate a clean, publication-grade PDF audit summary from an AuditReport.
    Never exposes internal engine, model, or external provider names.
    """
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=letter,
        leftMargin=0.6 * inch,
        rightMargin=0.6 * inch,
        topMargin=0.6 * inch,
        bottomMargin=0.6 * inch,
    )
    styles = getSampleStyleSheet()
    title_s = ParagraphStyle("T", parent=styles["Title"], fontSize=18, leading=22, textColor=colors.HexColor("#0F172A"), spaceAfter=4)
    h1 = ParagraphStyle("H1", parent=styles["Heading2"], fontSize=12, leading=15, textColor=colors.HexColor("#1D4ED8"), spaceBefore=10, spaceAfter=4)
    body = ParagraphStyle("B", parent=styles["Normal"], fontSize=9, leading=12.5, textColor=colors.HexColor("#1E293B"), spaceAfter=4)
    cell = ParagraphStyle("C", parent=styles["Normal"], fontSize=8, leading=10.5, textColor=colors.HexColor("#0F172A"))

    story: List[object] = []
    story.append(Paragraph("ScholarTrace — Manuscript Integrity Audit Report", title_s))
    story.append(
        Paragraph(
            f"<b>Manuscript:</b> {_esc(report.filename)} &nbsp;|&nbsp; "
            f"<b>Words:</b> {report.total_words} &nbsp;|&nbsp; "
            f"<b>Detected Style:</b> {_esc(report.detected_style)}",
            body,
        )
    )
    story.append(Spacer(1, 6))

    orig_str = f"{report.originality_score}%" if report.originality_score is not None else "N/A"
    ai_str = f"{report.ai_risk_score}%" if report.ai_risk_score is not None else "N/A"
    cit_str = f"{report.citation_health_score}%" if report.citation_health_score is not None else "N/A"
    ready_str = f"{report.readiness_score}%" if report.readiness_score is not None else "N/A"

    kpi_tbl = Table(
        [
            ["Originality Score", "AI Style-Drift Risk", "Citation & Style Health", "Submission Readiness"],
            [orig_str, ai_str, cit_str, ready_str],
        ],
        colWidths=[1.8 * inch, 1.8 * inch, 1.8 * inch, 1.8 * inch],
    )
    kpi_tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F172A")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, 0), 8.5),
        ("FONTNAME", (0, 1), (-1, 1), "Helvetica-Bold"),
        ("FONTSIZE", (0, 1), (-1, 1), 13),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("BACKGROUND", (0, 1), (-1, 1), colors.HexColor("#F8FAFC")),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))
    story.append(kpi_tbl)
    story.append(Spacer(1, 6))

    # 1. Matched Sources (Originality)
    story.append(Paragraph(f"1. Originality &amp; Matched Sources ({len(report.plagiarism_matches)} spans)", h1))
    if not report.plagiarism_matches:
        story.append(Paragraph("No significant lexical or semantic overlaps detected.", body))
    else:
        seen_sources: dict[str, dict] = {}
        for m in report.plagiarism_matches:
            key = m.source_doi or m.source_title
            if key not in seen_sources:
                seen_sources[key] = {
                    "title": m.source_title,
                    "doi": m.source_doi or "—",
                    "year": m.source_year or "—",
                    "count": 0,
                    "self": m.possible_self_match,
                }
            seen_sources[key]["count"] += 1
        src_rows = [["Matched Source", "Year", "DOI / Identifier", "Spans"]]
        for s in list(seen_sources.values())[:15]:
            tag = " [Possible Self-Match]" if s["self"] else ""
            src_rows.append([
                Paragraph(_esc(s["title"][:90] + tag), cell),
                Paragraph(_esc(s["year"]), cell),
                Paragraph(_esc(s["doi"]), cell),
                Paragraph(str(s["count"]), cell),
            ])
        stbl = Table(src_rows, colWidths=[3.8 * inch, 0.7 * inch, 2.0 * inch, 0.7 * inch])
        stbl.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1E293B")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, 0), 8),
            ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ]))
        story.append(stbl)

    # 2. AI Style-Drift Summary
    story.append(Paragraph("2. Writing Stylometry &amp; Voice Consistency", h1))
    story.append(Paragraph(_esc(report.ai_stylometry.trigger_reason), body))

    # 3. Flagged Citations
    story.append(Paragraph(f"3. Citation &amp; Reference Audit ({len(report.citation_issues)} alerts)", h1))
    if not report.citation_issues:
        story.append(Paragraph("All parsed references and in-text citations passed integrity checks.", body))
    else:
        for iss in report.citation_issues[:20]:
            story.append(
                Paragraph(
                    f"<b>[{_esc(iss.issue_type.upper())} · {_esc(iss.severity.upper())}]</b> "
                    f"{_esc(iss.citation_marker)} ({_esc(iss.section)}): {_esc(iss.message)}",
                    body,
                )
            )

    # 4. Formatting & Submission Readiness
    story.append(Paragraph(f"4. Formatting &amp; Submission Readiness ({len(report.layout_issues)} issues)", h1))
    miss = [m for m in report.missing_elements if m.status != "present"]
    if miss:
        story.append(Paragraph("<b>Missing / Optional Elements:</b>", body))
        for m in miss[:12]:
            story.append(Paragraph(f"• [{_esc(m.status.upper())}] <b>{_esc(m.element)}:</b> {_esc(m.detail)}", body))
    if not report.layout_issues:
        story.append(Paragraph("No formatting or layout defects detected.", body))
    else:
        for li in report.layout_issues[:15]:
            pg = f"Page {li.page} — " if li.page else ""
            story.append(
                Paragraph(
                    f"<b>[{_esc(li.severity.upper())}]</b> {pg}{_esc(li.title)}: {_esc(li.detail)} "
                    f"<i>Fix: {_esc(li.fix)}</i>",
                    body,
                )
            )

    doc.build(story)
    return buf.getvalue()
