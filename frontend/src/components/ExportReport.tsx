"use client";

import React, { useState } from "react";
import { ArrowDown, Loader2 } from "lucide-react";
import { jsPDF } from "jspdf";
import type { AuditReport } from "@/types/audit";

export function downloadVerifiedPdfReport(report: AuditReport): void {
  const doc = new jsPDF({ unit: "pt", format: "letter" });
  const pageW = doc.internal.pageSize.getWidth();
  const pageH = doc.internal.pageSize.getHeight();
  const margin = 44;
  const contentW = pageW - margin * 2;
  let y = 48;

  const ensureSpace = (needed: number) => {
    if (y + needed > pageH - 48) {
      doc.addPage();
      y = 48;
    }
  };

  const drawSectionHeader = (num: string, title: string) => {
    ensureSpace(34);
    y += 8;
    doc.setFont("helvetica", "bold");
    doc.setFontSize(12);
    doc.setTextColor(11, 17, 32);
    doc.text(`${num}. ${title}`, margin, y);
    y += 6;
    doc.setDrawColor(220, 227, 238);
    doc.setLineWidth(1);
    doc.line(margin, y, pageW - margin, y);
    y += 14;
  };

  const writeWrapped = (
    text: string,
    fontSize = 9.5,
    bold = false,
    color: [number, number, number] = [30, 41, 59]
  ) => {
    doc.setFont("helvetica", bold ? "bold" : "normal");
    doc.setFontSize(fontSize);
    doc.setTextColor(...color);
    const lines = doc.splitTextToSize(text, contentW);
    for (const line of lines) {
      ensureSpace(14);
      doc.text(line, margin, y);
      y += 13;
    }
  };

  // Header
  doc.setFont("helvetica", "bold");
  doc.setFontSize(18);
  doc.setTextColor(11, 17, 32);
  doc.text("Authentin — Verified Manuscript Integrity Certificate", margin, y);
  y += 18;

  const origScore = report.originality_score;
  const plagPct =
    origScore !== null && origScore !== undefined
      ? Math.max(0, Math.round((100 - origScore) * 10) / 10)
      : null;
  const headlineVerdict =
    origScore === null || origScore === undefined
      ? "Audit Completed"
      : origScore >= 95
      ? "Originality Verified"
      : "Originality Review Needed";
  const scanDate = new Date().toISOString().slice(0, 10);
  const layoutLabel = report.two_column_detected ? "2-Column Academic" : "Single-Column";

  // 1. Executive Verdict
  drawSectionHeader("1", "Executive Verdict");
  writeWrapped(`Headline Verdict: ${headlineVerdict}`, 10.5, true, [11, 17, 32]);
  writeWrapped(
    `Manuscript: ${report.filename}  |  Scan Date: ${scanDate}  |  Word Count: ${report.total_words.toLocaleString()}  |  Citation Style: ${report.detected_style}  |  Layout: ${layoutLabel}`,
    9.5,
    false,
    [30, 41, 59]
  );

  // 2. Audit Scorecard
  drawSectionHeader("2", "Audit Scorecard");
  const scholarlyRefs = report.references.filter(
    (r) => (r.source_category || "scholarly") === "scholarly"
  );
  const checkedRefs = scholarlyRefs.filter(
    (r) => r.status !== "unverified_rate_limited" && r.status !== "unverified_timeout"
  );
  const verifiedCount = scholarlyRefs.filter((r) => r.status === "verified").length;
  const aiScore = report.ai_stylometry.ai_risk_score;
  const aiBand =
    aiScore === null || aiScore === undefined
      ? "N/A"
      : aiScore < 20 && !report.ai_stylometry.drift_detected
      ? `${Math.round(aiScore)}% (Consistent Human Voice)`
      : aiScore < 65
      ? `${Math.round(aiScore)}% (Mixed Style)`
      : `${Math.round(aiScore)}% (Needs Review)`;

  const scoreRows = [
    ["Plagiarism", plagPct !== null ? `${plagPct}%` : "N/A"],
    ["AI Detection", aiBand],
    ["Referencing", `${verifiedCount}/${checkedRefs.length || scholarlyRefs.length} Verified (${report.detected_style})`],
    [
      "Formatting",
      (report.layout_issues ?? []).length === 0
        ? "Clean (0 errors)"
        : `${(report.layout_issues ?? []).length} Issues`,
    ],
  ];
  for (const [metric, val] of scoreRows) {
    ensureSpace(18);
    doc.setFont("helvetica", "bold");
    doc.setFontSize(9.5);
    doc.setTextColor(11, 17, 32);
    doc.text(metric, margin, y);
    doc.setTextColor(29, 78, 216);
    doc.text(val, margin + 170, y);
    y += 16;
  }

  // 3. Plagiarism & Matched Passages
  drawSectionHeader("3", "Plagiarism & Matched Passages");
  if (report.plagiarism_matches.length === 0) {
    writeWrapped("0 plagiarized passages detected across unmasked body prose.", 9.5, true, [4, 120, 87]);
  } else {
    for (const m of report.plagiarism_matches.slice(0, 20)) {
      const srcRef = m.source_doi ? `DOI: ${m.source_doi}` : m.source_url || "Scholarly record";
      writeWrapped(
        `[${m.match_type.toUpperCase()}] ${m.section} — ${m.source_title} (${srcRef})`,
        9,
        true,
        [11, 17, 32]
      );
      writeWrapped(`"${m.span_text.slice(0, 240)}"`, 8.5, false, [30, 41, 59]);
      y += 2;
    }
  }

  // 4. Plain-English Writing Style by Section (no perplexity/burstiness jargon)
  drawSectionHeader("4", "Writing Style by Section");
  if (report.ai_stylometry.section_metrics.length === 0) {
    writeWrapped("No section-level writing style data available.", 9.5, false);
  } else {
    for (const s of report.ai_stylometry.section_metrics) {
      const plainStatus = s.flagged_drift
        ? "Needs review (tonal shift detected)"
        : aiScore !== null && aiScore !== undefined && aiScore >= 20
        ? "Mixed style"
        : "Human-Written";
      writeWrapped(
        `${s.section}  |  ${s.word_count} words  |  ${plainStatus}`,
        9,
        s.flagged_drift,
        s.flagged_drift ? [180, 83, 9] : [30, 41, 59]
      );
    }
  }

  // 5. Verified References & DOI Ledger
  drawSectionHeader("5", "Verified References & DOI Ledger");
  if (report.references.length === 0) {
    writeWrapped("No bibliography references detected in this manuscript.", 9.5, false);
  } else {
    for (const r of report.references.slice(0, 50)) {
      const statusLabel =
        r.status === "verified"
          ? r.doi
            ? "DOI Verified"
            : "Scholarly Record Verified"
          : r.status === "unverified_rate_limited" || r.status === "unverified_timeout"
          ? "Check Pending"
          : "Needs Review";
      const cleanTitle = (r.verified_title || r.extracted_title || r.raw_text).slice(0, 110);
      writeWrapped(
        `[${statusLabel}] ${cleanTitle}${r.doi ? ` (DOI: ${r.doi})` : ""}`,
        8.5,
        r.status !== "verified",
        r.status === "verified" ? [30, 41, 59] : [180, 83, 9]
      );
    }
  }

  // 6. Formatting & Layout Audit
  drawSectionHeader("6", "Formatting & Layout Audit");
  writeWrapped(`Detected Citation Style: ${report.detected_style}  |  Layout: ${layoutLabel}`, 9.5, true, [11, 17, 32]);
  if ((report.layout_issues ?? []).length === 0) {
    writeWrapped("0 formatting errors detected. Manuscript structure is clean.", 9.5, true, [4, 120, 87]);
  } else {
    for (const li of (report.layout_issues ?? []).slice(0, 20)) {
      writeWrapped(
        `[${li.severity.toUpperCase()}] ${li.title}: ${li.detail} Fix: ${li.fix}`,
        9,
        false,
        [30, 41, 59]
      );
    }
  }

  ensureSpace(24);
  y += 10;
  doc.setFont("helvetica", "normal");
  doc.setFontSize(8);
  doc.setTextColor(71, 85, 105);
  doc.text("Generated by Authentin — Research Paper Integrity & Citation Auditor", margin, y);

  doc.save(`Authentin_Integrity_Report_${report.job_id.slice(0, 8)}.pdf`);
}

interface ExportReportProps {
  report: AuditReport;
}

export default function ExportReport({ report }: ExportReportProps) {
  const [isExportingPdf, setIsExportingPdf] = useState(false);

  const handleExportPdf = async () => {
    setIsExportingPdf(true);
    try {
      downloadVerifiedPdfReport(report);
    } finally {
      setIsExportingPdf(false);
    }
  };

  return (
    <div className="no-print flex items-center">
      <button
        type="button"
        onClick={handleExportPdf}
        disabled={isExportingPdf}
        className="inline-flex items-center gap-1.5 rounded-lg border border-emerald-500/40 bg-[#0B1120] px-3.5 py-2 text-xs font-bold text-white shadow-sm transition hover:bg-[#1E293B] disabled:opacity-60"
      >
        {isExportingPdf ? (
          <Loader2 className="h-3.5 w-3.5 animate-spin" />
        ) : (
          <ArrowDown className="h-3.5 w-3.5 text-[#10B981]" />
        )}
        {isExportingPdf ? "Exporting..." : "Download PDF Certificate \u2193"}
      </button>
    </div>
  );
}
