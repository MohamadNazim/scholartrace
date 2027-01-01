"use client";

import React, { useState } from "react";
import { FileText, Loader2 } from "lucide-react";
import { jsPDF } from "jspdf";
import type { AuditReport } from "@/types/audit";

interface ExportReportProps {
  report: AuditReport;
}

export default function ExportReport({ report }: ExportReportProps) {
  const [isExportingPdf, setIsExportingPdf] = useState(false);

  const handleExportPdf = async () => {
    setIsExportingPdf(true);
    try {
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
        doc.setTextColor(9, 13, 22);
        doc.text(`${num}. ${title}`, margin, y);
        y += 6;
        doc.setDrawColor(220, 227, 238);
        doc.setLineWidth(1);
        doc.line(margin, y, pageW - margin, y);
        y += 14;
      };

      const writeWrapped = (text: string, fontSize = 9.5, bold = false, color: [number, number, number] = [30, 41, 59]) => {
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

      // 1. Authentin Executive Verdict
      doc.setFont("helvetica", "bold");
      doc.setFontSize(18);
      doc.setTextColor(9, 13, 22);
      doc.text("Authentin — Manuscript Integrity Report", margin, y);
      y += 18;

      const origScore = report.originality_score;
      const headlineVerdict =
        origScore === null || origScore === undefined
          ? "Audit Completed"
          : origScore >= 95
          ? "Originality Verified"
          : "Originality Review Needed";
      const scanDate = new Date().toISOString().slice(0, 10);
      const layoutLabel = report.two_column_detected ? "2-Column Academic" : "Single-Column";

      drawSectionHeader("1", "Authentin Executive Verdict");
      writeWrapped(`Headline Verdict: ${headlineVerdict}`, 10.5, true, [9, 13, 22]);
      writeWrapped(
        `Manuscript: ${report.filename}  |  Scan Date: ${scanDate}  |  Word Count: ${report.total_words.toLocaleString()}  |  Style: ${report.detected_style}  |  Layout: ${layoutLabel}`,
        9.5,
        false,
        [30, 41, 59]
      );

      // 2. Integrity Scorecard
      drawSectionHeader("2", "Integrity Scorecard");
      const scholarlyRefs = report.references.filter((r) => (r.source_category || "scholarly") === "scholarly");
      const checkedRefs = scholarlyRefs.filter(
        (r) => r.status !== "unverified_rate_limited" && r.status !== "unverified_timeout"
      );
      const verifiedCount = scholarlyRefs.filter((r) => r.status === "verified").length;
      const aiScore = report.ai_stylometry.ai_risk_score;
      const aiLabel =
        aiScore !== null && aiScore !== undefined
          ? `${Math.round(aiScore)}% (${report.ai_stylometry.verdict_label || "Consistent Voice"})`
          : "N/A";
      const origLabel = origScore !== null && origScore !== undefined ? `${origScore}%` : "N/A";
      const citLabel = `${verifiedCount} / ${checkedRefs.length || scholarlyRefs.length} Verified`;
      const structLabel =
        (report.layout_issues ?? []).length === 0
          ? "Verified (0 issues)"
          : `${(report.layout_issues ?? []).length} issues to fix`;

      const scoreRows = [
        ["Originality", origLabel],
        ["AI Voice Consistency", aiLabel],
        ["Citations & DOIs", citLabel],
        ["Manuscript Structure", structLabel],
      ];
      for (const [metric, val] of scoreRows) {
        ensureSpace(18);
        doc.setFont("helvetica", "bold");
        doc.setFontSize(9.5);
        doc.setTextColor(9, 13, 22);
        doc.text(metric, margin, y);
        doc.setFont("helvetica", "bold");
        doc.setTextColor(29, 78, 216);
        doc.text(val, margin + 180, y);
        y += 16;
      }

      // 3. Originality & Matched Passages
      drawSectionHeader("3", "Originality & Matched Passages");
      if (report.plagiarism_matches.length === 0) {
        writeWrapped("0 plagiarized passages detected across unmasked body prose.", 9.5, true, [4, 120, 87]);
      } else {
        for (const m of report.plagiarism_matches.slice(0, 20)) {
          const srcRef = m.source_doi ? `DOI: ${m.source_doi}` : m.source_url || "Scholarly record";
          writeWrapped(
            `[${m.match_type.toUpperCase()}] ${m.section} — ${m.source_title} (${srcRef}) | Lex ${Math.round(m.lexical_score * 100)}% / Sem ${Math.round(m.semantic_score * 100)}%`,
            9,
            true,
            [9, 13, 22]
          );
          writeWrapped(`"${m.span_text.slice(0, 240)}"`, 8.5, false, [30, 41, 59]);
          y += 2;
        }
      }

      // 4. Section-by-Section Voice Consistency
      drawSectionHeader("4", "Section-by-Section Voice Consistency");
      if (report.ai_stylometry.section_metrics.length === 0) {
        writeWrapped("No section-level voice metrics available.", 9.5, false);
      } else {
        for (const s of report.ai_stylometry.section_metrics) {
          const status = s.flagged_drift ? "Flagged (Voice Shift)" : "Consistent";
          const note = s.reason || "Within manuscript baseline";
          writeWrapped(
            `${s.section}  |  ${s.word_count} words  |  ${status}  |  ${note}`,
            9,
            s.flagged_drift,
            s.flagged_drift ? [109, 40, 217] : [30, 41, 59]
          );
        }
      }

      // 5. Verified Citations & DOI Ledger
      drawSectionHeader("5", "Verified Citations & DOI Ledger");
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
      writeWrapped(`Detected Citation Style: ${report.detected_style}`, 9.5, true, [9, 13, 22]);
      if ((report.layout_issues ?? []).length === 0) {
        writeWrapped("0 formatting issues detected. Manuscript structure is clean.", 9.5, true, [4, 120, 87]);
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

      // Footer on last page
      ensureSpace(24);
      y += 10;
      doc.setFont("helvetica", "normal");
      doc.setFontSize(8);
      doc.setTextColor(71, 85, 105);
      doc.text("Generated by Authentin — Research Paper Integrity & Citation Auditor", margin, y);

      doc.save(`Authentin_Integrity_Report_${report.job_id.slice(0, 8)}.pdf`);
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
        className="inline-flex items-center gap-1.5 rounded-lg bg-[#2563EB] px-3.5 py-2 text-xs font-bold text-white shadow-sm transition hover:bg-[#1D4ED8] disabled:opacity-60"
      >
        {isExportingPdf ? (
          <Loader2 className="h-3.5 w-3.5 animate-spin" />
        ) : (
          <FileText className="h-3.5 w-3.5" />
        )}
        {isExportingPdf ? (
          "Exporting..."
        ) : (
          <>
            <span className="sm:hidden">Export PDF</span>
            <span className="hidden sm:inline">Export PDF Report</span>
          </>
        )}
      </button>
    </div>
  );
}
