"use client";

import { jsPDF } from "jspdf";
import autoTable from "jspdf-autotable";
import type { AuditReport } from "@/types/audit";

export function downloadVerifiedPdfReport(report: AuditReport): void {
  const doc = new jsPDF({ unit: "mm", format: "a4" });
  const pageW = doc.internal.pageSize.getWidth(); // 210mm
  const pageH = doc.internal.pageSize.getHeight(); // 297mm
  const margin = 18;
  const contentW = pageW - margin * 2; // 174mm

  const scanDate = new Date().toISOString().slice(0, 10);
  const compactDate = scanDate.replace(/-/g, "");
  const auditId = `AU-${compactDate}-${report.job_id.slice(0, 4).toUpperCase()}`;

  const origScore = report.originality_score;
  const plagPct =
    origScore !== null && origScore !== undefined
      ? Math.max(0, Math.round((100 - origScore) * 10) / 10)
      : null;
  const isHealthyVerdict = origScore === null || origScore === undefined || origScore >= 95;
  const headlineVerdict =
    origScore === null || origScore === undefined
      ? "Audit Completed"
      : isHealthyVerdict
      ? "Originality Verified"
      : "Originality Review Needed";
  const layoutLabel = report.two_column_detected ? "2-Column Academic" : "Single-Column";

  const scholarlyRefs = report.references.filter(
    (r) => (r.source_category || "scholarly") === "scholarly"
  );
  const checkedRefs = scholarlyRefs.filter(
    (r) => r.status !== "unverified_rate_limited" && r.status !== "unverified_timeout"
  );
  const verifiedCount = scholarlyRefs.filter((r) => r.status === "verified").length;
  const citTotal = checkedRefs.length || scholarlyRefs.length;

  const aiScore = report.ai_stylometry.ai_risk_score;
  const aiPct = aiScore !== null && aiScore !== undefined ? Math.round(aiScore) : null;
  const driftedCount = report.ai_stylometry.section_metrics.filter((s) => s.flagged_drift).length;
  const layoutIssuesCount = (report.layout_issues ?? []).length;

  // =========================================================================
  // PAGE 1 OFFICIAL LETTERHEAD
  // =========================================================================
  // Drawn vector Row A ribbon-A emblem (11x11mm at margin, 16mm)
  const ex = margin;
  const ey = 16;
  const sc = 11 / 64;
  // Left primary leg (#0B1120)
  doc.setFillColor(11, 17, 32);
  doc.triangle(ex + 32 * sc, ey + 6 * sc, ex + 10 * sc, ey + 56 * sc, ex + 21.5 * sc, ey + 56 * sc, "F");
  doc.triangle(ex + 32 * sc, ey + 6 * sc, ex + 21.5 * sc, ey + 56 * sc, ex + 32 * sc, ey + 30.5 * sc, "F");
  // Right leg (#2563EB)
  doc.setFillColor(37, 99, 235);
  doc.triangle(ex + 32 * sc, ey + 6 * sc, ex + 54 * sc, ey + 56 * sc, ex + 42.5 * sc, ey + 56 * sc, "F");
  doc.triangle(ex + 32 * sc, ey + 6 * sc, ex + 42.5 * sc, ey + 56 * sc, ex + 32 * sc, ey + 30.5 * sc, "F");
  // Fountain-pen nib slit + breather hole (#FFFFFF)
  doc.setFillColor(255, 255, 255);
  doc.rect(ex + 30.6 * sc, ey + 10 * sc, 2.8 * sc, 13 * sc, "F");
  doc.circle(ex + 32 * sc, ey + 24.5 * sc, 2.6 * sc, "F");
  // White separation + Mint Emerald checkmark (#10B981)
  doc.setDrawColor(255, 255, 255);
  doc.setLineWidth(1.5);
  doc.line(ex + 31 * sc, ey + 44.5 * sc, ex + 39.5 * sc, ey + 53 * sc);
  doc.line(ex + 39.5 * sc, ey + 53 * sc, ex + 57 * sc, ey + 32.5 * sc);
  doc.setDrawColor(16, 185, 129);
  doc.setLineWidth(0.95);
  doc.line(ex + 31 * sc, ey + 44.5 * sc, ex + 39.5 * sc, ey + 53 * sc);
  doc.line(ex + 39.5 * sc, ey + 53 * sc, ex + 57 * sc, ey + 32.5 * sc);

  // Dual-tone wordmark: Authen (#0B1120) + tin (#2563EB)
  const wx = margin + 14;
  doc.setFont("helvetica", "bold");
  doc.setFontSize(17);
  doc.setTextColor(11, 17, 32);
  doc.text("Authen", wx, 22.8);
  const authenW = doc.getTextWidth("Authen");
  doc.setTextColor(37, 99, 235);
  doc.text("tin", wx + authenW, 22.8);

  doc.setFontSize(7.5);
  doc.setTextColor(51, 65, 85);
  doc.text("MULTI-AGENT AI RESEARCH VERIFICATION", wx, 27.5);

  // Right-aligned Scan Date, Audit ID, and Verdict Badge
  doc.setFont("helvetica", "bold");
  doc.setFontSize(8.5);
  doc.setTextColor(11, 17, 32);
  doc.text(`Scan Date: ${scanDate}`, pageW - margin, 19.5, { align: "right" });
  doc.setFont("helvetica", "normal");
  doc.setTextColor(51, 65, 85);
  doc.text(`Audit ID: ${auditId}`, pageW - margin, 24, { align: "right" });

  // Verdict Badge pill
  const badgeW = 44;
  const badgeH = 6.5;
  const badgeX = pageW - margin - badgeW;
  const badgeY = 26.2;
  if (isHealthyVerdict) {
    doc.setFillColor(236, 253, 245);
    doc.setDrawColor(16, 185, 129);
    doc.roundedRect(badgeX, badgeY, badgeW, badgeH, 1.5, 1.5, "FD");
    doc.setTextColor(4, 120, 87);
  } else {
    doc.setFillColor(254, 243, 199);
    doc.setDrawColor(245, 158, 11);
    doc.roundedRect(badgeX, badgeY, badgeW, badgeH, 1.5, 1.5, "FD");
    doc.setTextColor(180, 83, 9);
  }
  doc.setFont("helvetica", "bold");
  doc.setFontSize(8);
  doc.text(headlineVerdict, badgeX + badgeW / 2, badgeY + 4.4, { align: "center" });

  // Header divider
  doc.setDrawColor(220, 227, 238);
  doc.setLineWidth(0.4);
  doc.line(margin, 36, pageW - margin, 36);

  let cursorY = 43;

  const drawSectionHeading = (title: string) => {
    if (cursorY > pageH - 40) {
      doc.addPage();
      cursorY = 20;
    }
    doc.setFont("helvetica", "bold");
    doc.setFontSize(11.5);
    doc.setTextColor(11, 17, 32);
    doc.text(title, margin, cursorY);
    cursorY += 2.5;
    doc.setDrawColor(37, 99, 235);
    doc.setLineWidth(0.5);
    doc.line(margin, cursorY, margin + 28, cursorY);
    cursorY += 4.5;
  };

  // =========================================================================
  // SECTION 1: PAPER OVERVIEW & EXECUTIVE SUMMARY
  // =========================================================================
  drawSectionHeading("1. Paper Overview & Executive Summary");

  autoTable(doc, {
    startY: cursorY,
    margin: { left: margin, right: margin },
    theme: "grid",
    styles: {
      font: "helvetica",
      fontSize: 8.5,
      cellPadding: 2.8,
      textColor: [11, 17, 32],
      lineColor: [220, 227, 238],
      lineWidth: 0.25,
    },
    headStyles: {
      fillColor: [11, 17, 32],
      textColor: [255, 255, 255],
      fontStyle: "bold",
    },
    columnStyles: {
      0: { cellWidth: 42, fontStyle: "bold", fillColor: [248, 250, 252] },
      1: { cellWidth: contentW / 2 - 42 },
      2: { cellWidth: 42, fontStyle: "bold", fillColor: [248, 250, 252] },
      3: { cellWidth: contentW / 2 - 42 },
    },
    body: [
      ["Manuscript", report.filename, "Word Count", report.total_words.toLocaleString()],
      ["Citation Style", report.detected_style || "Auto-Detected", "Layout", layoutLabel],
      [
        "Plagiarism",
        plagPct !== null ? `${plagPct}% (${report.plagiarism_matches.length} spans)` : "N/A",
        "AI Detection",
        aiPct !== null ? `${aiPct}% (${driftedCount} flagged)` : "N/A",
      ],
      [
        "Referencing",
        `${verifiedCount}/${citTotal} Verified`,
        "Formatting",
        layoutIssuesCount === 0 ? "Clean (0 errors)" : `${layoutIssuesCount} ${layoutIssuesCount === 1 ? "error" : "errors"}`,
      ],
    ],
  });

  cursorY = (doc as unknown as { lastAutoTable: { finalY: number } }).lastAutoTable.finalY + 5;

  const execSummary = `Executive Summary: This ${report.total_words.toLocaleString()}-word ${layoutLabel.toLowerCase()} manuscript (${report.detected_style}) recorded ${
    plagPct !== null ? `${plagPct}% similarity` : "completed similarity screening"
  }, ${verifiedCount} of ${citTotal} scholarly references verified, ${
    driftedCount === 0
      ? "consistent human writing style across all sections"
      : `${driftedCount} ${driftedCount === 1 ? "section" : "sections"} flagged for mixed writing style`
  }, and ${layoutIssuesCount} formatting ${layoutIssuesCount === 1 ? "issue" : "issues"}.`;

  doc.setFont("helvetica", "normal");
  doc.setFontSize(9);
  doc.setTextColor(30, 41, 59);
  const sumLines = doc.splitTextToSize(execSummary, contentW);
  doc.text(sumLines, margin, cursorY);
  cursorY += sumLines.length * 4.2 + 6;

  // =========================================================================
  // SECTION 2: PLAGIARISM & MATCHED PASSAGES
  // =========================================================================
  drawSectionHeading("2. Plagiarism & Matched Passages");

  if (report.plagiarism_matches.length === 0) {
    doc.setFillColor(236, 253, 245);
    doc.setDrawColor(16, 185, 129);
    doc.roundedRect(margin, cursorY, contentW, 9, 1.5, 1.5, "FD");
    doc.setFont("helvetica", "bold");
    doc.setFontSize(9);
    doc.setTextColor(4, 120, 87);
    doc.text("0% Plagiarism — No copied or paraphrased passages detected across body prose.", margin + 4, cursorY + 5.8);
    cursorY += 15;
  } else {
    autoTable(doc, {
      startY: cursorY,
      margin: { left: margin, right: margin },
      theme: "striped",
      styles: {
        font: "helvetica",
        fontSize: 8,
        cellPadding: 2.5,
        textColor: [17, 24, 39],
        overflow: "linebreak",
      },
      headStyles: { fillColor: [11, 17, 32], textColor: [255, 255, 255], fontStyle: "bold" },
      columnStyles: {
        0: { cellWidth: 9 },
        1: { cellWidth: 28 },
        2: { cellWidth: 65 },
        3: { cellWidth: 20 },
        4: { cellWidth: 52 },
      },
      head: [["#", "Section", "Matched Excerpt", "Type", "Source / Citation"]],
      body: report.plagiarism_matches.slice(0, 25).map((m, i) => [
        String(i + 1),
        m.section,
        m.span_text.slice(0, 180),
        m.match_type.toUpperCase(),
        `${m.source_title.slice(0, 80)}${m.source_doi ? ` (${m.source_doi})` : ""}`,
      ]),
    });
    cursorY = (doc as unknown as { lastAutoTable: { finalY: number } }).lastAutoTable.finalY + 7;
  }

  // =========================================================================
  // SECTION 3: WRITING STYLE & AI DETECTION BY SECTION
  // =========================================================================
  drawSectionHeading("3. Writing Style & AI Detection by Section");

  if (report.ai_stylometry.section_metrics.length === 0) {
    doc.setFont("helvetica", "normal");
    doc.setFontSize(9);
    doc.setTextColor(51, 65, 85);
    doc.text("No section-level writing style metrics available.", margin, cursorY);
    cursorY += 8;
  } else {
    autoTable(doc, {
      startY: cursorY,
      margin: { left: margin, right: margin },
      theme: "striped",
      styles: {
        font: "helvetica",
        fontSize: 8.5,
        cellPadding: 2.5,
        textColor: [17, 24, 39],
        overflow: "linebreak",
      },
      headStyles: { fillColor: [11, 17, 32], textColor: [255, 255, 255], fontStyle: "bold" },
      columnStyles: {
        0: { cellWidth: 58, fontStyle: "bold" },
        1: { cellWidth: 22 },
        2: { cellWidth: 34 },
        3: { cellWidth: 60 },
      },
      head: [["Section", "Words", "Style Assessment", "Notes"]],
      body: report.ai_stylometry.section_metrics.map((s) => {
        const status = s.flagged_drift
          ? "Needs Review"
          : aiPct !== null && aiPct >= 20
          ? "Mixed Style"
          : "Human-Written";
        const note = s.flagged_drift
          ? "Noticeable phrasing shift compared to manuscript baseline"
          : "Consistent with primary authorial voice";
        return [s.section, String(s.word_count), status, note];
      }),
    });
    cursorY = (doc as unknown as { lastAutoTable: { finalY: number } }).lastAutoTable.finalY + 7;
  }

  // =========================================================================
  // SECTION 4: CITATIONS & REFERENCES VERIFICATION LEDGER
  // =========================================================================
  drawSectionHeading("4. Citations & References Verification Ledger");

  if (report.references.length === 0) {
    doc.setFont("helvetica", "normal");
    doc.setFontSize(9);
    doc.setTextColor(51, 65, 85);
    doc.text("No bibliography references detected in this manuscript.", margin, cursorY);
    cursorY += 8;
  } else {
    autoTable(doc, {
      startY: cursorY,
      margin: { left: margin, right: margin },
      theme: "striped",
      styles: {
        font: "helvetica",
        fontSize: 7.8,
        cellPadding: 2.3,
        textColor: [17, 24, 39],
        overflow: "linebreak",
      },
      headStyles: { fillColor: [11, 17, 32], textColor: [255, 255, 255], fontStyle: "bold" },
      columnStyles: {
        0: { cellWidth: 9 },
        1: { cellWidth: 88 },
        2: { cellWidth: 45 },
        3: { cellWidth: 32, fontStyle: "bold" },
      },
      head: [["#", "Reference", "DOI / Scholarly Record", "Status"]],
      body: report.references.slice(0, 80).map((r, i) => {
        const statusLabel =
          r.status === "verified"
            ? r.doi
              ? "DOI Verified"
              : "Scholarly Record Verified"
            : r.status === "unverified_rate_limited" || r.status === "unverified_timeout"
            ? "Check Pending"
            : "Needs Review";
        const refText = (r.verified_title || r.extracted_title || r.raw_text).slice(0, 140);
        const recText = r.doi || r.verified_url || "Indexed Record";
        return [String(i + 1), refText, recText.slice(0, 60), statusLabel];
      }),
    });
    cursorY = (doc as unknown as { lastAutoTable: { finalY: number } }).lastAutoTable.finalY + 7;
  }

  // =========================================================================
  // SECTION 5: FORMATTING & LAYOUT COMPLIANCE AUDIT
  // =========================================================================
  drawSectionHeading("5. Formatting & Layout Compliance Audit");

  if (layoutIssuesCount === 0) {
    doc.setFillColor(236, 253, 245);
    doc.setDrawColor(16, 185, 129);
    doc.roundedRect(margin, cursorY, contentW, 9, 1.5, 1.5, "FD");
    doc.setFont("helvetica", "bold");
    doc.setFontSize(9);
    doc.setTextColor(4, 120, 87);
    doc.text(
      `Clean Layout — ${report.detected_style} (${layoutLabel}) passed with 0 formatting errors.`,
      margin + 4,
      cursorY + 5.8
    );
  } else {
    autoTable(doc, {
      startY: cursorY,
      margin: { left: margin, right: margin },
      theme: "striped",
      styles: {
        font: "helvetica",
        fontSize: 8.2,
        cellPadding: 2.5,
        textColor: [17, 24, 39],
        overflow: "linebreak",
      },
      headStyles: { fillColor: [11, 17, 32], textColor: [255, 255, 255], fontStyle: "bold" },
      columnStyles: {
        0: { cellWidth: 22, fontStyle: "bold" },
        1: { cellWidth: 48, fontStyle: "bold" },
        2: { cellWidth: 104 },
      },
      head: [["Severity", "Issue", "Details & Recommended Fix"]],
      body: (report.layout_issues ?? []).slice(0, 25).map((li) => [
        li.severity.toUpperCase(),
        li.title,
        `${li.detail} Fix: ${li.fix}`,
      ]),
    });
  }

  // =========================================================================
  // REPEATING FOOTER ON EVERY PAGE
  // =========================================================================
  const totalPages = doc.getNumberOfPages();
  for (let p = 1; p <= totalPages; p++) {
    doc.setPage(p);
    doc.setDrawColor(220, 227, 238);
    doc.setLineWidth(0.3);
    doc.line(margin, pageH - 14, pageW - margin, pageH - 14);
    doc.setFont("helvetica", "normal");
    doc.setFontSize(8);
    doc.setTextColor(51, 65, 85);
    doc.text("Authentin — Multi-Agent AI Research Verification", margin, pageH - 9);
    doc.text(`Page ${p} of ${totalPages}`, pageW - margin, pageH - 9, { align: "right" });
  }

  doc.save(`Authentin_Integrity_Report_${report.job_id.slice(0, 8)}.pdf`);
}
