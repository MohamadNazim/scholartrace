"use client";

import React from "react";
import { Download, Printer } from "lucide-react";
import type { AuditReport } from "@/types/audit";

interface ExportReportProps {
  report: AuditReport;
}

export default function ExportReport({ report }: ExportReportProps) {
  const handleDownloadJson = () => {
    const blob = new Blob([JSON.stringify(report, null, 2)], {
      type: "application/json",
    });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `scholartrace-audit-${report.job_id.slice(0, 8)}.json`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const handlePrint = () => {
    window.print();
  };

  return (
    <div className="no-print flex items-center gap-2">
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
        className="inline-flex items-center gap-1.5 rounded-lg bg-[#1D4ED8] px-3 py-1.5 text-xs font-medium text-white shadow-sm transition hover:bg-blue-700"
      >
        <Printer className="h-3.5 w-3.5" />
        Print PDF Summary
      </button>
    </div>
  );
}
