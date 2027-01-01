"use client";

import React, { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { Check, FileUp, Plus } from "lucide-react";
import { AuthentinBrand, AuthentinLoadingMark } from "@/components/AuthentinLogo";
import ManuscriptViewer from "@/components/ManuscriptViewer";
import EvidenceInspector from "@/components/EvidenceInspector";
import ExportReport from "@/components/ExportReport";
import type {
  AuditReport,
  JobStatusResponse,
  ReplacementSuggestion,
} from "@/types/audit";

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000";

const EPHEMERAL_STAGES = [
  "Reading manuscript layout",
  "Checking originality",
  "Verifying citations",
  "Checking writing voice",
];

function progressToStageIndex(progress: number): number {
  if (progress >= 82) return 3;
  if (progress >= 58) return 2;
  if (progress >= 32) return 1;
  return 0;
}

export default function HomePage() {
  const [inputMode, setInputMode] = useState<"pdf" | "text">("pdf");
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [rawText, setRawText] = useState("");
  const [scanLabel, setScanLabel] = useState("Manuscript.pdf");

  const [jobId, setJobId] = useState<string | null>(null);
  const [jobStatus, setJobStatus] = useState<JobStatusResponse | null>(null);
  const [report, setReport] = useState<AuditReport | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);

  // Ephemeral stage transition state for Screen 2
  const [displayedStage, setDisplayedStage] = useState(0);
  const [stagePhase, setStagePhase] = useState<"active" | "checked" | "fading">("active");
  const stageTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  // Screen 3 workspace interactive state
  const [maskingEnabled, setMaskingEnabled] = useState(true);
  const [selectedSpanId, setSelectedSpanId] = useState<string | null>(null);
  const [resolvedIds, setResolvedIds] = useState<Set<string>>(new Set());
  const [excludedSources, setExcludedSources] = useState<Set<string>>(new Set());
  const [replacedRefs, setReplacedRefs] = useState<Record<string, ReplacementSuggestion>>({});

  useEffect(() => {
    const targetStage = progressToStageIndex(jobStatus?.progress ?? 0);
    if (targetStage > displayedStage && stagePhase === "active") {
      setStagePhase("checked");
      if (stageTimerRef.current) clearTimeout(stageTimerRef.current);
      stageTimerRef.current = setTimeout(() => {
        setStagePhase("fading");
        stageTimerRef.current = setTimeout(() => {
          setDisplayedStage(targetStage);
          setStagePhase("active");
        }, 220);
      }, 450);
    }
  }, [jobStatus?.progress, displayedStage, stagePhase]);

  useEffect(() => {
    return () => {
      if (stageTimerRef.current) clearTimeout(stageTimerRef.current);
    };
  }, []);

  useEffect(() => {
    if (!jobId) return;
    let cancelled = false;
    const interval = setInterval(async () => {
      try {
        const res = await fetch(`${API_BASE}/api/jobs/${jobId}`);
        if (!res.ok) {
          setErrorMsg(`Verification status returned HTTP ${res.status}.`);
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
          setSelectedSpanId(null);
          setJobId(null);
          clearInterval(interval);
        } else if (data.status === "failed") {
          setErrorMsg(data.error || "Verification pipeline failed.");
          setJobStatus(null);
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
    setSelectedSpanId(null);
    setDisplayedStage(0);
    setStagePhase("active");

    const fileToSend = fileOverride || selectedFile;
    if (inputMode === "pdf" && !fileToSend) {
      setErrorMsg("Please select a PDF file or try the sample paper.");
      return;
    }
    if (inputMode === "text" && !fileOverride && !rawText.trim()) {
      setErrorMsg("Please paste manuscript text to verify.");
      return;
    }

    setScanLabel(fileToSend ? fileToSend.name : "Pasted manuscript");
    setIsSubmitting(true);
    try {
      const formData = new FormData();
      if (fileToSend) {
        formData.append("file", fileToSend);
      } else {
        formData.append("raw_text", rawText);
      }
      formData.append("enable_agents", "true");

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
        stage: "Reading manuscript layout",
        result: null,
      });
    } catch (e: unknown) {
      setErrorMsg(e instanceof Error ? e.message : "Failed to start verification.");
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
        setErrorMsg("Sample paper unavailable on server.");
        setIsSubmitting(false);
        return;
      }
      const blob = await res.blob();
      const demoFile = new File([blob], "sample_ieee_manuscript.pdf", {
        type: "application/pdf",
      });
      setInputMode("pdf");
      setSelectedFile(demoFile);
      await startAudit(demoFile);
    } catch (e: unknown) {
      setErrorMsg(e instanceof Error ? e.message : "Could not load sample paper.");
      setIsSubmitting(false);
    }
  };

  const handleReset = () => {
    if (stageTimerRef.current) clearTimeout(stageTimerRef.current);
    setJobId(null);
    setJobStatus(null);
    setReport(null);
    setErrorMsg(null);
    setDisplayedStage(0);
    setStagePhase("active");
  };

  const isScanning = jobStatus?.status === "running";
  const pastedWordCount = rawText.trim() ? rawText.trim().split(/\s+/).length : 0;

  // =========================================================================
  // SCREEN 2: Ultra-Minimalist Live Scan (Pure White Canvas)
  // =========================================================================
  if (isScanning) {
    const pct = Math.max(4, Math.min(98, jobStatus?.progress ?? 8));
    return (
      <div className="flex min-h-screen flex-col bg-white text-[#0F172A]">
        <header className="h-14 border-b border-[#E5E5E0] bg-white">
          <div className="mx-auto flex h-full max-w-[1440px] items-center justify-between px-4 sm:px-6">
            <AuthentinBrand />
            <button
              type="button"
              onClick={handleReset}
              className="text-xs font-medium text-[#64748B] transition hover:text-[#0F172A]"
            >
              Cancel
            </button>
          </div>
        </header>

        <main className="flex flex-1 flex-col items-center justify-center px-6 py-16">
          <div className="flex w-full max-w-md flex-col items-center text-center">
            <AuthentinLoadingMark className="h-16 w-16" />

            <h1 className="mt-7 font-serif text-2xl font-semibold tracking-tight text-[#0F172A]">
              Verifying your manuscript
            </h1>
            <p className="mt-2 text-sm text-[#475569]">
              Better things take time. Please wait.
            </p>

            {/* Razor-thin 2px flat hairline progress bar */}
            <div className="mt-8 h-[2px] w-full overflow-hidden bg-[#E2E8F0]">
              <div
                className="h-full bg-[#2563EB] transition-all duration-500 ease-out"
                style={{ width: `${pct}%` }}
              />
            </div>

            <p className="mt-3 max-w-full truncate font-mono text-xs text-[#64748B]">
              {scanLabel}
            </p>

            {/* Single ephemeral stage transition line */}
            <div className="mt-6 flex h-6 items-center justify-center">
              <span
                className={`inline-flex items-center gap-1.5 text-xs text-[#475569] transition-all duration-200 ${
                  stagePhase === "fading"
                    ? "-translate-y-1 opacity-0"
                    : "translate-y-0 opacity-100"
                }`}
              >
                <span>{EPHEMERAL_STAGES[displayedStage]}</span>
                {stagePhase === "checked" && (
                  <Check className="h-3.5 w-3.5 text-[#10B981]" strokeWidth={2.5} />
                )}
              </span>
            </div>
          </div>
        </main>
      </div>
    );
  }

  // =========================================================================
  // SCREEN 3: Turnitin-Style Click-to-Inspect Results
  // =========================================================================
  if (report) {
    return (
      <div className="min-h-screen bg-[#FAF9F6] text-[#0F172A]">
        <header className="h-14 border-b border-[#E5E5E0] bg-white">
          <div className="mx-auto flex h-full max-w-[1440px] items-center justify-between gap-3 px-4 sm:px-6">
            <div className="flex min-w-0 items-center gap-4">
              <button
                type="button"
                onClick={handleReset}
                className="shrink-0 transition hover:opacity-90"
              >
                <AuthentinBrand />
              </button>
              <span className="hidden h-4 w-px bg-[#E5E5E0] sm:inline-block" />
              <span className="hidden truncate font-mono text-xs text-[#475569] md:inline">
                {report.filename} &middot; {report.total_words.toLocaleString()} words
              </span>
            </div>

            <div className="flex shrink-0 items-center gap-2">
              <button
                type="button"
                onClick={handleReset}
                className="no-print inline-flex items-center gap-1 rounded-lg border border-[#E5E5E0] bg-white px-2.5 py-1.5 text-xs font-medium text-[#0F172A] transition hover:bg-[#FAF9F6]"
              >
                <Plus className="h-3.5 w-3.5 text-[#475569]" />
                New Scan
              </button>
              <ExportReport report={report} />
            </div>
          </div>
        </header>

        <main className="mx-auto max-w-[1440px] px-4 py-5 sm:px-6">
          <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
            <div className="lg:col-span-8">
              <ManuscriptViewer
                report={report}
                maskingEnabled={maskingEnabled}
                onToggleMasking={() => setMaskingEnabled((v) => !v)}
                selectedSpanId={selectedSpanId}
                onSelectSpan={(id) => setSelectedSpanId(id)}
                resolvedIds={resolvedIds}
                excludedSources={excludedSources}
              />
            </div>
            <div className="lg:col-span-4">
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
        </main>
      </div>
    );
  }

  // =========================================================================
  // SCREEN 1: Calm Editorial Upload Home
  // =========================================================================
  return (
    <div className="min-h-screen bg-[#FAF9F6] text-[#0F172A]">
      <header className="h-14 border-b border-[#E5E5E0] bg-white">
        <div className="mx-auto flex h-full max-w-[1440px] items-center justify-between gap-4 px-4 sm:px-6">
          <AuthentinBrand />
          <nav
            aria-label="Scholarly tools"
            className="hidden items-center gap-5 text-xs font-medium text-[#475569] md:flex"
          >
            <Link href="/apa-7-citation-checker" className="transition hover:text-[#0F172A]">
              APA 7th Checker
            </Link>
            <Link href="/ieee-paper-plagiarism-checker" className="transition hover:text-[#0F172A]">
              IEEE Checker
            </Link>
            <Link href="/free-pdf-plagiarism-checker" className="transition hover:text-[#0F172A]">
              PDF Originality
            </Link>
            <Link href="/esl-safe-ai-detector" className="transition hover:text-[#0F172A]">
              ESL-Safe AI Check
            </Link>
          </nav>
        </div>
      </header>

      <main className="mx-auto max-w-xl px-4 py-14 sm:px-6 sm:py-20">
        <div className="text-center">
          <h1 className="font-serif text-3xl font-semibold tracking-tight text-[#0F172A] sm:text-4xl">
            Know before your reviewer does.
          </h1>
          <p className="mt-3 text-sm text-[#475569] sm:text-base">
            Verify originality, citations, and consistent voice before submission.
          </p>
        </div>

        <div className="mt-8 rounded-xl border border-[#E5E5E0] bg-white p-6">
          {inputMode === "pdf" ? (
            <label className="flex cursor-pointer flex-col items-center justify-center rounded-lg border border-dashed border-[#CBD5E1] bg-[#FAF9F6]/60 px-6 py-12 text-center transition hover:border-[#2563EB]">
              <FileUp className="h-7 w-7 text-[#2563EB]" strokeWidth={1.75} />
              <span className="mt-3 text-sm font-medium text-[#0F172A]">
                {selectedFile ? selectedFile.name : "Drop your research paper PDF here"}
              </span>
              <span className="mt-1 font-mono text-xs text-[#64748B]">
                {selectedFile
                  ? `${(selectedFile.size / 1024).toFixed(0)} KB · Ready to verify`
                  : "or click to browse · 2-column & scanned PDFs supported"}
              </span>
              <input
                type="file"
                accept=".pdf,application/pdf"
                className="hidden"
                onChange={(e) => {
                  const f = e.target.files?.[0] || null;
                  setSelectedFile(f);
                  setErrorMsg(null);
                }}
              />
            </label>
          ) : (
            <div>
              <textarea
                rows={9}
                value={rawText}
                onChange={(e) => setRawText(e.target.value)}
                placeholder="Paste your manuscript prose and references here (at least 50 words)..."
                className="w-full rounded-lg border border-[#E5E5E0] bg-[#FAF9F6]/40 p-3.5 text-sm leading-relaxed text-[#0F172A] placeholder:text-[#94A3B8] focus:border-[#2563EB] focus:bg-white focus:outline-none"
              />
              <div className="mt-2 flex items-center justify-between font-mono text-[11px] text-[#64748B]">
                <span>{pastedWordCount} words</span>
                {pastedWordCount > 0 && pastedWordCount < 50 && (
                  <span className="text-[#D97706]">
                    Add {50 - pastedWordCount} more words for full analysis
                  </span>
                )}
              </div>
            </div>
          )}

          {errorMsg && (
            <div className="mt-4 rounded-lg border border-red-200 bg-red-50 px-3.5 py-2.5 text-xs text-[#DC2626]">
              {errorMsg}
            </div>
          )}

          <div className="mt-5 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <div className="flex items-center gap-4 text-xs text-[#475569]">
              <button
                type="button"
                onClick={() => {
                  setInputMode(inputMode === "pdf" ? "text" : "pdf");
                  setErrorMsg(null);
                }}
                className="font-medium underline decoration-[#CBD5E1] underline-offset-4 transition hover:text-[#0F172A]"
              >
                {inputMode === "pdf" ? "Paste text instead" : "Upload PDF instead"}
              </button>
              <button
                type="button"
                onClick={handleLoadDemoPdf}
                disabled={isSubmitting}
                className="font-medium underline decoration-[#CBD5E1] underline-offset-4 transition hover:text-[#0F172A] disabled:opacity-50"
              >
                Try sample paper
              </button>
            </div>

            <button
              type="button"
              onClick={() => startAudit()}
              disabled={isSubmitting}
              className="inline-flex items-center justify-center rounded-lg bg-[#2563EB] px-5 py-2.5 text-sm font-semibold text-white transition hover:bg-[#1D4ED8] disabled:opacity-60"
            >
              {isSubmitting ? "Starting..." : "Verify Manuscript \u2192"}
            </button>
          </div>
        </div>
      </main>
    </div>
  );
}
