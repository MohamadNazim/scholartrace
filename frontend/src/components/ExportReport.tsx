"use client";

import React, { useState } from "react";
import { Download, FileText, Loader2, Printer } from "lucide-react";
import type { AuditReport } from "@/types/audit";

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000";

interface ExportReportProps {
  report: AuditReport;
}

export default function ExportReport({ report }: ExportReportProps) {
  const [isExportingPdf, setIsExportingPdf] = useState(false);

  const handleDownloadJson = () => {
    const blob = new Blob([JSON.stringify(report, null, 2)], {
      type: "application/json",
    });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `authentin-audit-${report.job_id.slice(0, 8)}.json`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const handlePrint = () => {
    window.print();
  };

  const handleExportPdf = async () => {
    setIsExportingPdf(true);
    try {
      const resp = await fetch(`${API_BASE}/api/export-report`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ job_id: report.job_id }),
      });
      if (!resp.ok) {
        throw new Error(`Export failed (${resp.status})`);
      }
      const blob = await resp.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `Authentin_Integrity_Report_${report.job_id.slice(0, 8)}.pdf`;
      a.click();
      URL.revokeObjectURL(url);
    } catch {
      window.print();
    } finally {
      setIsExportingPdf(false);
    }
  };

  return (
    <>
      <div className="no-print flex flex-wrap items-center gap-2">
        <button
          type="button"
          onClick={handleDownloadJson}
          className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-[#0F172A] shadow-sm transition hover:bg-slate-50"
        >
          <Download className="h-3.5 w-3.5 text-[#1D4ED8]" />
          Export JSON
        </button>
        <button
          type="button"
          onClick={handlePrint}
          className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-[#0F172A] shadow-sm transition hover:bg-slate-50"
        >
          <Printer className="h-3.5 w-3.5 text-[#475569]" />
          Print
        </button>
        <button
          type="button"
          onClick={handleExportPdf}
          disabled={isExportingPdf}
          className="inline-flex items-center gap-1.5 rounded-lg bg-[#1D4ED8] px-3 py-1.5 text-xs font-medium text-white shadow-sm transition hover:bg-blue-700 disabled:opacity-60"
        >
          {isExportingPdf ? (
            <Loader2 className="h-3.5 w-3.5 animate-spin" />
          ) : (
            <FileText className="h-3.5 w-3.5" />
          )}
          {isExportingPdf ? "Exporting..." : "Export Report (PDF)"}
        </button>
      </div>

      {/* Print-only Formatting & Missing Elements Summary */}
      <div className="hidden print:block mt-4 border-t border-slate-300 pt-3 text-xs text-slate-900">
        <h3 className="font-bold uppercase tracking-wider text-slate-700">
          Formatting &amp; Manuscript Completeness ({report.readiness_score ?? "N/A"}%)
        </h3>
        {(report.missing_elements ?? []).filter((m) => m.status !== "present").length > 0 && (
          <div className="mt-2">
            <div className="font-semibold">Missing / Optional Elements:</div>
            <ul className="ml-4 list-disc">
              {(report.missing_elements ?? [])
                .filter((m) => m.status !== "present")
                .map((m, idx) => (
                  <li key={`print-me-${idx}`}>
                    [{m.status === "missing" ? "MISSING" : "OPTIONAL"}] {m.element}: {m.detail}
                  </li>
                ))}
            </ul>
          </div>
        )}
        {(report.layout_issues ?? []).length > 0 && (
          <div className="mt-2">
            <div className="font-semibold">Formatting &amp; Layout Issues ({report.layout_issues?.length}):</div>
            <ul className="ml-4 list-disc">
              {(report.layout_issues ?? []).map((iss, idx) => (
                <li key={`print-li-${idx}`}>
                  [{iss.severity.toUpperCase()}] {iss.page ? `Page ${iss.page} — ` : ""}{iss.title}: {iss.fix}
                </li>
              ))}
            </ul>
          </div>
        )}
      </div>
    </>
  );
}
