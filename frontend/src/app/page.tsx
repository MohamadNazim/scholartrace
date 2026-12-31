"use client";

import React, { useEffect, useState } from "react";
import {
  CheckCircle2,
  FileUp,
  FileText,
  Play,
  RotateCcw,
  Shield,
  Sparkles,
  Loader2,
} from "lucide-react";
import KpiStrip from "@/components/KpiStrip";
import ManuscriptViewer from "@/components/ManuscriptViewer";
import EvidenceInspector from "@/components/EvidenceInspector";
import ExportReport from "@/components/ExportReport";
import type {
  AuditReport,
  JobStatusResponse,
  ReplacementSuggestion,
} from "@/types/audit";

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000";

const SCAN_STEPS = [
  { threshold: 15, label: "Parsing manuscript structure & equations" },
  { threshold: 42, label: "Scanning global scholarly literature" },
  { threshold: 68, label: "Evaluating writing stylometry & voice consistency" },
  { threshold: 86, label: "Auditing references & compiling integrity report" },
];

export default function HomePage() {
  const [inputMode, setInputMode] = useState<"pdf" | "text">("pdf");
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [rawText, setRawText] = useState("");
  const [enableAgents, setEnableAgents] = useState(true);

  const [jobId, setJobId] = useState<string | null>(null);
  const [jobStatus, setJobStatus] = useState<JobStatusResponse | null>(null);
  const [report, setReport] = useState<AuditReport | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);

  // Workspace interactive state
  const [maskingEnabled, setMaskingEnabled] = useState(true);
  const [selectedSpanId, setSelectedSpanId] = useState<string | null>(null);
  const [resolvedIds, setResolvedIds] = useState<Set<string>>(new Set());
  const [excludedSources, setExcludedSources] = useState<Set<string>>(new Set());
  const [replacedRefs, setReplacedRefs] = useState<Record<string, ReplacementSuggestion>>({});

  useEffect(() => {
    if (!jobId) return;
    let cancelled = false;
    const interval = setInterval(async () => {
      try {
        const res = await fetch(`${API_BASE}/api/jobs/${jobId}`);
        if (!res.ok) {
          setErrorMsg(`Audit status check returned HTTP ${res.status}.`);
          setJobStatus(null);
          setJobId(null);
          clearInterval(interval);
          return;
        }
        const data: JobStatusResponse = await res.json();
        if (cancelled) return;
        setJobStatus(data);
        if (data.status === "completed" && data.result) {
          const autoExcluded = new Set<string>(
            data.result.plagiarism_matches
              .filter((m) => m.possible_self_match)
              .map((m) => (m.source_doi || m.source_title).toLowerCase())
          );
          setExcludedSources(autoExcluded);
          setReport(data.result);
          setSelectedSpanId(data.result.plagiarism_matches[0]?.id || null);
          setJobId(null);
          clearInterval(interval);
        } else if (data.status === "failed") {
          setErrorMsg(data.error || "Audit pipeline failed.");
          setJobId(null);
          clearInterval(interval);
        }
      } catch (e: unknown) {
        if (!cancelled) {
          setErrorMsg(e instanceof Error ? e.message : "Network polling error");
          setJobStatus(null);
          setJobId(null);
          clearInterval(interval);
        }
      }
    }, 800);

    return () => {
      cancelled = true;
      clearInterval(interval);
    };
  }, [jobId]);

  const startAudit = async (fileOverride?: File) => {
    setErrorMsg(null);
    setReport(null);
    setJobStatus(null);
    setResolvedIds(new Set());
    setExcludedSources(new Set());
    setReplacedRefs({});
    setMaskingEnabled(true);

    const fileToSend = fileOverride || selectedFile;
    if (inputMode === "pdf" && !fileToSend) {
      setErrorMsg("Please select a PDF file or load the built-in demo PDF.");
      return;
    }
    if (inputMode === "text" && !fileOverride && !rawText.trim()) {
      setErrorMsg("Please paste manuscript text to analyze.");
      return;
    }

    setIsSubmitting(true);
    try {
      const formData = new FormData();
      if (fileToSend) {
        formData.append("file", fileToSend);
      } else {
        formData.append("raw_text", rawText);
      }
      formData.append("enable_agents", String(enableAgents));

      const res = await fetch(`${API_BASE}/api/analyze`, {
        method: "POST",
        body: formData,
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        setErrorMsg(err.detail || `Server returned ${res.status}`);
        return;
      }
      const data = await res.json();
      setJobId(data.job_id);
      setJobStatus({
        job_id: data.job_id,
        status: "running",
        progress: 8,
        stage: "Parsing manuscript structure & equations",
        result: null,
      });
    } catch (e: unknown) {
      setErrorMsg(e instanceof Error ? e.message : "Failed to start analysis.");
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleLoadDemoPdf = async () => {
    setErrorMsg(null);
    setIsSubmitting(true);
    try {
      const res = await fetch(`${API_BASE}/api/demo-pdf`);
      if (!res.ok) {
        setErrorMsg("Built-in demo PDF unavailable on server.");
        setIsSubmitting(false);
        return;
      }
      const blob = await res.blob();
      const demoFile = new File([blob], "test_2col_ieee.pdf", {
        type: "application/pdf",
      });
      setInputMode("pdf");
      setSelectedFile(demoFile);
      await startAudit(demoFile);
    } catch (e: unknown) {
      setErrorMsg(e instanceof Error ? e.message : "Could not load demo PDF.");
      setIsSubmitting(false);
    }
  };

  const handleReset = () => {
    setJobId(null);
    setJobStatus(null);
    setReport(null);
    setErrorMsg(null);
  };

  const isScanning = jobStatus?.status === "running";

  return (
    <div className="min-h-screen overflow-x-hidden bg-[#F8FAFC] text-[#0F172A]">
      {/* Top Navbar */}
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-[1440px] flex-wrap items-center justify-between gap-2 px-4 py-3 sm:flex-nowrap sm:px-6 sm:py-3.5">
          <div className="flex min-w-0 items-center gap-2.5">
            <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-[#1D4ED8] text-white">
              <Shield className="h-4 w-4" />
            </div>
            <div className="min-w-0">
              <h1 className="text-base font-bold tracking-tight text-[#0F172A]">
                ScholarTrace
              </h1>
              <p className="truncate text-[11px] text-[#475569]">
                Research Paper Integrity &amp; Citation Auditor
              </p>
            </div>
          </div>

          {report && (
            <div className="flex flex-wrap items-center gap-2 sm:flex-nowrap sm:gap-3">
              <span className="hidden font-mono text-xs text-[#475569] sm:inline">
                {report.filename} &middot; {report.total_words} words
              </span>
              <ExportReport report={report} />
              <button
                type="button"
                onClick={handleReset}
                className="no-print inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-medium text-[#475569] hover:bg-slate-50 hover:text-[#0F172A] sm:px-3"
              >
                <RotateCcw className="h-3.5 w-3.5" />
                New Scan
              </button>
            </div>
          )}
        </div>
      </header>

      <main className="mx-auto max-w-[1440px] px-4 py-4 sm:px-6 sm:py-6">
        {/* Upload / Start View */}
        {!report && !isScanning && (
          <div className="mx-auto max-w-3xl space-y-6 py-6">
            <div className="text-center">
              <h2 className="text-2xl font-bold tracking-tight text-[#0F172A]">
                Audit Manuscript Integrity Before Submission
              </h2>
              <p className="mt-2 text-sm text-[#475569]">
                2-column academic layout parsing, lexical &amp; semantic similarity checks,
                scholarly DOI verification, and writing stylometry analysis.
              </p>
            </div>

            <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
              {/* Mode Tabs */}
              <div className="mb-4 flex items-center justify-between border-b border-slate-200 pb-3">
                <div className="flex gap-2">
                  <button
                    type="button"
                    onClick={() => setInputMode("pdf")}
                    className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold transition ${
                      inputMode === "pdf"
                        ? "bg-[#1D4ED8] text-white"
                        : "bg-slate-100 text-[#475569] hover:text-[#0F172A]"
                    }`}
                  >
                    <FileUp className="h-3.5 w-3.5" />
                    Upload PDF
                  </button>
                  <button
                    type="button"
                    onClick={() => setInputMode("text")}
                    className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold transition ${
                      inputMode === "text"
                        ? "bg-[#1D4ED8] text-white"
                        : "bg-slate-100 text-[#475569] hover:text-[#0F172A]"
                    }`}
                  >
                    <FileText className="h-3.5 w-3.5" />
                    Paste Raw Text
                  </button>
                </div>

                <button
                  type="button"
                  onClick={handleLoadDemoPdf}
                  disabled={isSubmitting}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-blue-200 bg-blue-50 px-3 py-1.5 text-xs font-semibold text-[#1D4ED8] transition hover:bg-blue-100 disabled:opacity-50"
                >
                  <Sparkles className="h-3.5 w-3.5" />
                  Load Built-in 2-Column IEEE Demo PDF
                </button>
              </div>

              {inputMode === "pdf" ? (
                <div>
                  <label className="flex cursor-pointer flex-col items-center justify-center rounded-xl border-2 border-dashed border-slate-300 bg-[#F8FAFC] p-10 text-center transition hover:border-[#1D4ED8]">
                    <FileUp className="h-8 w-8 text-[#1D4ED8]" />
                    <span className="mt-2 text-sm font-semibold text-[#0F172A]">
                      {selectedFile ? selectedFile.name : "Drop your PDF or DOCX here or click to browse"}
                    </span>
                    <span className="mt-1 text-xs text-[#475569]">
                      Supports PDF &amp; DOCX (up to 15 MB, 65 pages) · Auto-detects IEEE &amp; APA 7th formatting
                    </span>
                    <input
                      type="file"
                      accept=".pdf,.docx,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
                      className="hidden"
                      onChange={(e) => setSelectedFile(e.target.files?.[0] || null)}
                    />
                  </label>
                  <p className="mt-2 text-center text-[11px] text-[#64748B]">
                    Processed in memory · Manuscripts are never stored, shared, or indexed. Checks open-access scholarly literature &amp; metadata.
                  </p>
                </div>
              ) : (
                <div>
                  <textarea
                    rows={9}
                    value={rawText}
                    onChange={(e) => setRawText(e.target.value)}
                    placeholder="Paste manuscript sections including Abstract, Introduction, Discussion, and References..."
                    className="w-full rounded-xl border border-slate-300 bg-[#F8FAFC] p-3 text-sm text-[#0F172A] focus:border-[#1D4ED8] focus:outline-none"
                  />
                  {(() => {
                    const pastedWords = rawText.trim() ? rawText.trim().split(/\s+/).length : 0;
                    return (
                      <div className="mt-1.5 flex items-center justify-between text-xs">
                        <span className="font-mono font-medium text-[#475569]">
                          {pastedWords} {pastedWords === 1 ? "word" : "words"}
                        </span>
                        {pastedWords < 50 ? (
                          <span className="font-medium text-[#D97706]">
                            Add {50 - pastedWords} more {50 - pastedWords === 1 ? "word" : "words"} for full Originality &amp; AI scoring
                          </span>
                        ) : (
                          <span className="font-medium text-[#16A34A]">
                            Ready for full audit
                          </span>
                        )}
                      </div>
                    );
                  })()}
                </div>
              )}

              {/* Options Row */}
              <div className="mt-5 flex flex-wrap items-center justify-between gap-4 border-t border-slate-100 pt-4">
                <label className="flex cursor-pointer items-center gap-2 text-xs font-medium text-[#0F172A]">
                  <input
                    type="checkbox"
                    checked={enableAgents}
                    onChange={(e) => setEnableAgents(e.target.checked)}
                    className="h-4 w-4 rounded border-slate-300 text-[#1D4ED8] focus:ring-[#1D4ED8]"
                  />
                  Enable Multi-Agent Reasoning
                </label>

                <button
                  type="button"
                  onClick={() => startAudit()}
                  disabled={isSubmitting}
                  className="inline-flex items-center gap-2 rounded-xl bg-[#1D4ED8] px-5 py-2.5 text-sm font-semibold text-white shadow-sm transition hover:bg-blue-700 disabled:opacity-50"
                >
                  {isSubmitting ? (
                    <Loader2 className="h-4 w-4 animate-spin" />
                  ) : (
                    <Play className="h-4 w-4" />
                  )}
                  Run Integrity Audit
                </button>
              </div>

              {errorMsg && (
                <div className="mt-4 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-xs font-medium text-[#DC2626]">
                  <span>{errorMsg}</span>
                  <button
                    type="button"
                    onClick={handleReset}
                    className="rounded-lg border border-red-300 bg-white px-3 py-1 font-semibold text-[#DC2626] transition hover:bg-red-100"
                  >
                    Try Again
                  </button>
                </div>
              )}
            </div>
          </div>
        )}

        {/* Polished Document Scanning Loader */}
        {!report && isScanning && jobStatus && (
          <div className="mx-auto max-w-xl py-12">
            <div className="rounded-2xl border border-slate-200 bg-white p-8 shadow-sm">
              <div className="flex flex-col items-center text-center">
                {/* Minimalist Document Skeleton + Animated Scanning Beam */}
                <div className="relative h-28 w-24 overflow-hidden rounded-xl border border-slate-200 bg-[#F8FAFC] p-3 shadow-inner">
                  <div className="space-y-2">
                    <div className="h-2 w-12 rounded bg-slate-300" />
                    <div className="h-1.5 w-full rounded bg-slate-200" />
                    <div className="h-1.5 w-5/6 rounded bg-slate-200" />
                    <div className="h-1.5 w-full rounded bg-slate-200" />
                    <div className="h-1.5 w-4/5 rounded bg-slate-200" />
                    <div className="h-1.5 w-full rounded bg-slate-200" />
                    <div className="h-1.5 w-3/4 rounded bg-slate-200" />
                  </div>
                  <div className="animate-scan-beam absolute left-0 right-0 h-1 bg-gradient-to-r from-transparent via-[#1D4ED8] to-transparent shadow-[0_0_12px_#1D4ED8]" />
                </div>

                <h3 className="mt-5 text-base font-bold text-[#0F172A]">
                  Auditing Manuscript Integrity
                </h3>
                {jobStatus.queue_position && jobStatus.queue_position > 0 ? (
                  <div className="mt-2 inline-flex items-center gap-2 rounded-full border border-amber-200 bg-amber-50 px-3 py-1 text-xs font-semibold text-[#B45309]">
                    <span>
                      Queued (#{jobStatus.queue_position}) — starting shortly
                      {jobStatus.estimated_wait_seconds
                        ? ` (~${jobStatus.estimated_wait_seconds}s)`
                        : ""}
                    </span>
                  </div>
                ) : null}
                <p className="mt-1 text-xs text-[#475569]">{jobStatus.stage}</p>
              </div>

              {/* Smooth Progress Bar */}
              <div className="mt-6">
                <div className="mb-1.5 flex items-center justify-between text-xs font-semibold">
                  <span className="text-[#475569]">Analysis Progress</span>
                  <span className="font-mono text-[#1D4ED8]">{jobStatus.progress}%</span>
                </div>
                <div className="h-2 w-full overflow-hidden rounded-full bg-slate-100">
                  <div
                    className="h-full rounded-full bg-[#1D4ED8] transition-all duration-500 ease-out"
                    style={{ width: `${jobStatus.progress}%` }}
                  />
                </div>
              </div>

              {/* 4 Clean Step Indicators */}
              <div className="mt-6 space-y-2.5">
                {SCAN_STEPS.map((step, idx) => {
                  const done = jobStatus.progress > step.threshold;
                  const active =
                    !done &&
                    jobStatus.progress >= step.threshold - 10 &&
                    (idx === 0 || jobStatus.progress > SCAN_STEPS[idx - 1].threshold);
                  return (
                    <div
                      key={`${step.threshold}-${idx}`}
                      className={`flex items-center gap-3 rounded-lg border px-3 py-2 text-xs transition ${
                        done
                          ? "border-emerald-200 bg-emerald-50/50 text-[#0F172A]"
                          : active
                          ? "border-blue-200 bg-blue-50/60 font-semibold text-[#1D4ED8]"
                          : "border-slate-100 bg-[#F8FAFC] text-[#475569]"
                      }`}
                    >
                      {done ? (
                        <CheckCircle2 className="h-4 w-4 shrink-0 text-[#16A34A]" />
                      ) : active ? (
                        <Loader2 className="h-4 w-4 shrink-0 animate-spin text-[#1D4ED8]" />
                      ) : (
                        <span className="flex h-4 w-4 shrink-0 items-center justify-center rounded-full border border-slate-300 font-mono text-[10px]">
                          {idx + 1}
                        </span>
                      )}
                      <span>{step.label}</span>
                    </div>
                  );
                })}
              </div>
            </div>
          </div>
        )}

        {/* Split-Screen Audit Dashboard */}
        {report && (
          <div className="space-y-5">
            <KpiStrip
              report={report}
              maskingEnabled={maskingEnabled}
              onToggleMasking={() => setMaskingEnabled((v) => !v)}
              resolvedCount={resolvedIds.size}
              resolvedIds={resolvedIds}
              excludedSources={excludedSources}
              onRetry={() => startAudit()}
              onToggleExcludeSource={(sourceKey) =>
                setExcludedSources((prev) => {
                  const next = new Set(prev);
                  if (next.has(sourceKey)) {
                    next.delete(sourceKey);
                  } else {
                    next.add(sourceKey);
                  }
                  return next;
                })
              }
            />

            <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
              <div className="lg:col-span-7">
                <ManuscriptViewer
                  report={report}
                  maskingEnabled={maskingEnabled}
                  selectedSpanId={selectedSpanId}
                  onSelectSpan={(id) => setSelectedSpanId(id)}
                  resolvedIds={resolvedIds}
                  excludedSources={excludedSources}
                />
              </div>
              <div className="lg:col-span-5">
                <EvidenceInspector
                  report={report}
                  selectedSpanId={selectedSpanId}
                  onSelectSpan={(id) => setSelectedSpanId(id)}
                  resolvedIds={resolvedIds}
                  onMarkFixed={(id) =>
                    setResolvedIds((prev) => {
                      const next = new Set(prev);
                      next.add(id);
                      return next;
                    })
                  }
                  excludedSources={excludedSources}
                  onToggleExcludeSource={(sourceKey) =>
                    setExcludedSources((prev) => {
                      const next = new Set(prev);
                      if (next.has(sourceKey)) {
                        next.delete(sourceKey);
                      } else {
                        next.add(sourceKey);
                      }
                      return next;
                    })
                  }
                  replacedRefs={replacedRefs}
                  onReplaceGhost={(refId, sug) =>
                    setReplacedRefs((prev) => ({ ...prev, [refId]: sug }))
                  }
                />
              </div>
            </div>
          </div>
        )}
      </main>
    </div>
  );
}
