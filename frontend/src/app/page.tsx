"use client";

import React, { useEffect, useRef, useState } from "react";
import Link from "next/link";
import {
  BookOpenCheck,
  Check,
  FileCheck2,
  FileText,
  FileUp,
  Plus,
  RotateCcw,
  ShieldCheck,
  Sparkles,
  X,
} from "lucide-react";
import {
  AuthentinBrand,
  AuthentinLoadingMark,
  AuthentinMark,
  AuthentinWordmark,
} from "@/components/AuthentinLogo";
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

const TRUST_ITEMS = [
  "100% Free Forever",
  "2-Column & Scanned PDFs",
  "APA 7th, IEEE & Harvard",
  "ESL-Safe Voice Analysis",
  "Private — Zero Storage",
];

export default function HomePage() {
  const [inputMode, setInputMode] = useState<"pdf" | "text">("pdf");
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [rawText, setRawText] = useState("");
  const [scanLabel, setScanLabel] = useState("Manuscript.pdf");

  // Scan Settings panel state (all free, wired to safe defaults)
  const [maskEquationsTables, setMaskEquationsTables] = useState(true);
  const [excludeRefsQuotes, setExcludeRefsQuotes] = useState(true);
  const [checkOriginality, setCheckOriginality] = useState(true);
  const [checkCitations, setCheckCitations] = useState(true);
  const [checkAiVoice, setCheckAiVoice] = useState(true);

  const [jobId, setJobId] = useState<string | null>(null);
  const [jobStatus, setJobStatus] = useState<JobStatusResponse | null>(null);
  const [report, setReport] = useState<AuditReport | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);

  // First-visit command-scale brand intro (1.4s once per session)
  const [introPhase, setIntroPhase] = useState<"hidden" | "showing" | "fading">("hidden");
  const [homeRevealed, setHomeRevealed] = useState(true);

  // Ephemeral stage transition & ref-safe scan-complete -> results transition
  const [displayedStage, setDisplayedStage] = useState(0);
  const [stagePhase, setStagePhase] = useState<"active" | "checked" | "fading">("active");
  const [scanTransition, setScanTransition] = useState<"idle" | "completing" | "exiting">("idle");
  const stageTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const pendingResultRef = useRef<AuditReport | null>(null);

  // Screen 3 workspace interactive state
  const [maskingEnabled, setMaskingEnabled] = useState(true);
  const [selectedSpanId, setSelectedSpanId] = useState<string | null>(null);
  const [resolvedIds, setResolvedIds] = useState<Set<string>>(new Set());
  const [excludedSources, setExcludedSources] = useState<Set<string>>(new Set());
  const [replacedRefs, setReplacedRefs] = useState<Record<string, ReplacementSuggestion>>({});

  useEffect(() => {
    try {
      if (typeof window !== "undefined" && !sessionStorage.getItem("authentin_intro_seen")) {
        sessionStorage.setItem("authentin_intro_seen", "1");
        setIntroPhase("showing");
        setHomeRevealed(false);
        const tFade = setTimeout(() => {
          setIntroPhase("fading");
          setHomeRevealed(true);
        }, 1000);
        const tDone = setTimeout(() => {
          setIntroPhase("hidden");
        }, 1400);
        return () => {
          clearTimeout(tFade);
          clearTimeout(tDone);
        };
      }
    } catch {
      // Ignore storage access errors
    }
  }, []);

  useEffect(() => {
    if (scanTransition !== "idle") return;
    const targetStage = progressToStageIndex(jobStatus?.progress ?? 0);
    if (targetStage > displayedStage && stagePhase === "active") {
      setStagePhase("checked");
      if (stageTimerRef.current) clearTimeout(stageTimerRef.current);
      stageTimerRef.current = setTimeout(() => {
        setStagePhase("fading");
        stageTimerRef.current = setTimeout(() => {
          setDisplayedStage(targetStage);
          setStagePhase("active");
        }, 200);
      }, 400);
    }
  }, [jobStatus?.progress, displayedStage, stagePhase, scanTransition]);

  useEffect(() => {
    return () => {
      if (stageTimerRef.current) clearTimeout(stageTimerRef.current);
    };
  }, []);

  // Ref-safe completion state machine (never cancelled by setJobId(null))
  useEffect(() => {
    if (scanTransition !== "completing") return;
    const t = setTimeout(() => {
      setScanTransition("exiting");
    }, 350);
    return () => clearTimeout(t);
  }, [scanTransition]);

  useEffect(() => {
    if (scanTransition !== "exiting") return;
    const t = setTimeout(() => {
      const completedResult = pendingResultRef.current;
      if (completedResult) {
        const autoExcluded = new Set<string>(
          completedResult.plagiarism_matches
            .filter((m) => m.possible_self_match)
            .map((m) => (m.source_doi || m.source_title).toLowerCase())
        );
        setExcludedSources(autoExcluded);
        setSelectedSpanId(null);
        setReport(completedResult);
        pendingResultRef.current = null;
      }
      setJobStatus(null);
      setJobId(null);
      setScanTransition("idle");
    }, 250);
    return () => clearTimeout(t);
  }, [scanTransition]);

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
          clearInterval(interval);
          pendingResultRef.current = data.result;
          setScanTransition("completing");
        } else if (data.status === "failed") {
          setErrorMsg(data.error || "Verification pipeline failed.");
          setJobStatus(null);
          setJobId(null);
          setScanTransition("idle");
          clearInterval(interval);
        }
      } catch (e: unknown) {
        if (!cancelled) {
          setErrorMsg(e instanceof Error ? e.message : "Network polling error");
          setJobStatus(null);
          setJobId(null);
          setScanTransition("idle");
          clearInterval(interval);
        }
      }
    }, 800);

    return () => {
      cancelled = true;
      clearInterval(interval);
    };
  }, [jobId]);

  const resetSettings = () => {
    setMaskEquationsTables(true);
    setExcludeRefsQuotes(true);
    setCheckOriginality(true);
    setCheckCitations(true);
    setCheckAiVoice(true);
  };

  const startAudit = async (fileOverride?: File) => {
    setErrorMsg(null);
    setReport(null);
    setJobStatus(null);
    pendingResultRef.current = null;
    setResolvedIds(new Set());
    setExcludedSources(new Set());
    setReplacedRefs({});
    setMaskingEnabled(maskEquationsTables || excludeRefsQuotes);
    setSelectedSpanId(null);
    setDisplayedStage(0);
    setStagePhase("active");
    setScanTransition("idle");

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
    pendingResultRef.current = null;
    setJobId(null);
    setJobStatus(null);
    setReport(null);
    setErrorMsg(null);
    setDisplayedStage(0);
    setStagePhase("active");
    setScanTransition("idle");
  };

  // Failsafe: if report is present, NEVER stay on loader
  const isScanning =
    !report && (jobStatus?.status === "running" || scanTransition !== "idle");
  const pastedWordCount = rawText.trim() ? rawText.trim().split(/\s+/).length : 0;
  const canSubmit =
    !isSubmitting && (inputMode === "pdf" ? Boolean(selectedFile) : pastedWordCount > 0);

  // =========================================================================
  // SCREEN 3: Turnitin-Style Click-to-Inspect Results (Failsafe first check)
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
              <span className="hidden truncate font-mono text-xs font-medium text-[#334155] md:inline">
                {report.filename} &middot; {report.total_words.toLocaleString()} words
              </span>
            </div>

            <div className="flex shrink-0 items-center gap-2">
              <button
                type="button"
                onClick={handleReset}
                className="no-print inline-flex items-center gap-1 rounded-lg border border-[#CBD5E1] bg-white px-3 py-1.5 text-xs font-semibold text-[#0F172A] transition hover:bg-[#FAF9F6]"
              >
                <Plus className="h-3.5 w-3.5 text-[#334155]" />
                New Scan
              </button>
              <ExportReport report={report} />
            </div>
          </div>
        </header>

        <main className="mx-auto max-w-[1440px] px-4 py-5 sm:px-6">
          <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
            <div className="authentin-results-enter lg:col-span-8">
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
            <div className="authentin-results-enter-delayed lg:col-span-4">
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
  // SCREEN 2: Ultra-Minimalist Live Scan (Pure White Canvas)
  // =========================================================================
  if (isScanning) {
    const pct =
      scanTransition !== "idle"
        ? 100
        : Math.max(4, Math.min(96, jobStatus?.progress ?? 8));
    const isCompletePhase = scanTransition !== "idle";

    return (
      <div className="flex min-h-screen flex-col bg-white text-[#0F172A]">
        <header className="h-14 border-b border-[#E5E5E0] bg-white">
          <div className="mx-auto flex h-full max-w-[1440px] items-center justify-between px-4 sm:px-6">
            <AuthentinBrand />
            <button
              type="button"
              onClick={handleReset}
              className="text-xs font-semibold text-[#334155] transition hover:text-[#0F172A]"
            >
              Cancel
            </button>
          </div>
        </header>

        <main
          className={`flex flex-1 flex-col items-center justify-center px-6 py-16 transition-all duration-250 ease-in ${
            scanTransition === "exiting"
              ? "-translate-y-2 opacity-0"
              : "translate-y-0 opacity-100"
          }`}
        >
          <div className="flex w-full max-w-md flex-col items-center text-center">
            <AuthentinLoadingMark className="h-16 w-16" />

            <h1 className="mt-7 font-serif text-3xl font-bold tracking-[-0.02em] text-[#0F172A]">
              Verifying your manuscript
            </h1>
            <p className="mt-2 font-sans text-[16px] font-medium text-[#334155]">
              Better things take time. Please wait.
            </p>

            {/* Razor-thin 2px flat hairline progress bar */}
            <div className="mt-8 h-[2px] w-full overflow-hidden bg-[#E5E7EB]">
              <div
                className={`h-full transition-all duration-300 ease-out ${
                  isCompletePhase ? "bg-[#10B981]" : "bg-[#2563EB]"
                }`}
                style={{ width: `${pct}%` }}
              />
            </div>

            <p className="mt-3 max-w-full truncate font-mono text-xs font-medium text-[#334155]">
              {scanLabel}
            </p>

            {/* Single ephemeral stage transition line */}
            <div className="mt-6 flex h-6 items-center justify-center">
              {isCompletePhase ? (
                <span className="inline-flex items-center gap-1.5 text-[14px] font-semibold text-[#10B981]">
                  <span>Verification complete</span>
                  <Check className="h-4 w-4" strokeWidth={2.5} />
                </span>
              ) : (
                <span
                  className={`inline-flex items-center gap-1.5 text-[14px] font-medium text-[#334155] transition-all duration-200 ${
                    stagePhase === "fading"
                      ? "-translate-y-1 opacity-0"
                      : "translate-y-0 opacity-100"
                  }`}
                >
                  <span>{EPHEMERAL_STAGES[displayedStage]}</span>
                  {stagePhase === "checked" && (
                    <Check className="h-4 w-4 text-[#10B981]" strokeWidth={2.5} />
                  )}
                </span>
              )}
            </div>
          </div>
        </main>
      </div>
    );
  }

  // =========================================================================
  // SCREEN 1: DupliChecker-Inspired Academic Workspace + Command Intro
  // =========================================================================
  return (
    <div className="relative min-h-screen bg-[#FAF9F6] text-[#0F172A]">
      {introPhase !== "hidden" && (
        <div
          className={`fixed inset-0 z-50 flex items-center justify-center bg-white px-6 transition-all duration-[400ms] ease-[cubic-bezier(0.22,1,0.36,1)] ${
            introPhase === "fading"
              ? "pointer-events-none -translate-y-3 opacity-0"
              : "translate-y-0 opacity-100"
          }`}
          aria-hidden="true"
        >
          <div className="authentin-intro-command flex max-w-[65vw] flex-col items-center text-center">
            <div className="flex flex-col items-center gap-4 sm:flex-row sm:gap-6">
              <AuthentinMark className="h-20 w-20 sm:h-24 sm:w-24 md:h-28 md:w-28" />
              <AuthentinWordmark className="text-6xl font-bold tracking-[-0.03em] sm:text-7xl md:text-8xl" />
            </div>
            <p className="mt-5 font-sans text-lg font-semibold tracking-[-0.01em] text-[#334155] md:text-2xl">
              Originality, Proven. Citations, Verified.
            </p>
          </div>
        </div>
      )}

      <div
        className={`transition-opacity duration-[400ms] ease-[cubic-bezier(0.22,1,0.36,1)] ${
          homeRevealed ? "opacity-100" : "opacity-0"
        }`}
      >
        {/* Top Navigation Bar */}
        <header className="h-14 border-b border-[#E5E5E0] bg-white">
          <div className="mx-auto flex h-full max-w-[1440px] items-center justify-between gap-4 px-4 sm:px-6">
            <AuthentinBrand />
            <nav
              aria-label="Scholarly tools"
              className="hidden items-center gap-6 md:flex"
            >
              <Link
                href="/apa-7-citation-checker"
                className="text-[14px] font-semibold text-[#1E293B] transition-colors hover:text-[#2563EB]"
              >
                APA 7th Checker
              </Link>
              <Link
                href="/ieee-paper-plagiarism-checker"
                className="text-[14px] font-semibold text-[#1E293B] transition-colors hover:text-[#2563EB]"
              >
                IEEE Checker
              </Link>
              <Link
                href="/free-pdf-plagiarism-checker"
                className="text-[14px] font-semibold text-[#1E293B] transition-colors hover:text-[#2563EB]"
              >
                PDF Originality
              </Link>
              <Link
                href="/esl-safe-ai-detector"
                className="text-[14px] font-semibold text-[#1E293B] transition-colors hover:text-[#2563EB]"
              >
                ESL-Safe AI Check
              </Link>
            </nav>
          </div>
        </header>

        <main className="mx-auto max-w-5xl px-4 py-10 sm:px-6 sm:py-14">
          {/* Hero Header */}
          <div className="text-center">
            <h1 className="font-serif text-4xl font-bold tracking-[-0.025em] text-[#0F172A] md:text-5xl">
              Research Paper Integrity Checker
            </h1>
            <p className="mx-auto mt-3 max-w-2xl text-[16px] font-medium text-[#334155]">
              Verify originality, citations, and consistent academic voice before peer review.
            </p>
          </div>

          {/* Structured Full-Width Workspace Card */}
          <div className="mx-auto mt-8 max-w-5xl overflow-hidden rounded-2xl border border-[#CBD5E1] bg-white shadow-sm">
            {/* Top Trust Strip */}
            <div className="flex flex-wrap items-center justify-center gap-x-6 gap-y-2 border-b border-[#E2E8F0] bg-[#F8FAFC] px-5 py-3">
              {TRUST_ITEMS.map((item) => (
                <span
                  key={item}
                  className="inline-flex items-center gap-1.5 text-[13.5px] font-semibold text-[#0F172A]"
                >
                  <Check className="h-4 w-4 text-[#10B981]" strokeWidth={2.5} />
                  <span>{item}</span>
                </span>
              ))}
            </div>

            {/* Two-Column Split Inside Card */}
            <div className="grid grid-cols-1 lg:grid-cols-12">
              {/* Left Column (~68%): Direct Input & Upload Zone */}
              <div className="flex flex-col justify-between p-6 lg:col-span-8">
                {inputMode === "pdf" ? (
                  selectedFile ? (
                    <div className="flex min-h-[250px] flex-col items-center justify-center rounded-xl border border-[#CBD5E1] bg-[#F8FAFC] p-6 text-center">
                      <div className="inline-flex max-w-full items-center gap-3 rounded-xl border border-[#CBD5E1] bg-white px-4 py-3 shadow-sm">
                        <FileText className="h-5 w-5 shrink-0 text-[#2563EB]" />
                        <div className="min-w-0 text-left">
                          <div className="truncate text-[14px] font-bold text-[#0F172A]">
                            {selectedFile.name}
                          </div>
                          <div className="font-mono text-xs font-medium text-[#334155]">
                            {(selectedFile.size / 1024).toFixed(0)} KB &middot; Ready for audit
                          </div>
                        </div>
                        <button
                          type="button"
                          onClick={() => {
                            setSelectedFile(null);
                            setErrorMsg(null);
                          }}
                          className="ml-2 inline-flex items-center gap-1 rounded-lg border border-[#CBD5E1] px-2.5 py-1 text-xs font-semibold text-[#334155] transition hover:bg-slate-100 hover:text-[#0F172A]"
                        >
                          <X className="h-3.5 w-3.5" />
                          Remove
                        </button>
                      </div>
                    </div>
                  ) : (
                    <label className="flex min-h-[250px] cursor-pointer flex-col items-center justify-center rounded-xl border-2 border-dashed border-[#CBD5E1] bg-[#FAF9F6]/60 px-6 py-10 text-center transition-colors hover:border-[#2563EB]">
                      <FileUp className="h-8 w-8 text-[#2563EB]" strokeWidth={1.8} />
                      <span className="mt-3 text-[16px] font-bold text-[#0F172A]">
                        Drop your research paper PDF here
                      </span>
                      <span className="mt-1 text-[14px] font-medium text-[#334155]">
                        Supports 2-column IEEE, APA 7th, Harvard &amp; scanned PDFs
                      </span>
                      <div className="mt-5 flex flex-wrap items-center justify-center gap-3">
                        <span className="inline-flex items-center gap-1.5 rounded-lg border border-[#2563EB] bg-white px-4 py-2 text-[13.5px] font-bold text-[#2563EB] transition hover:bg-blue-50">
                          <FileUp className="h-4 w-4" />
                          Upload PDF
                        </span>
                        <button
                          type="button"
                          onClick={(e) => {
                            e.preventDefault();
                            setInputMode("text");
                            setErrorMsg(null);
                          }}
                          className="inline-flex items-center gap-1.5 rounded-lg border border-[#CBD5E1] bg-white px-4 py-2 text-[13.5px] font-bold text-[#0F172A] transition hover:bg-slate-50"
                        >
                          <FileText className="h-4 w-4 text-[#334155]" />
                          Paste Text
                        </button>
                      </div>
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
                  )
                ) : (
                  <div>
                    <div className="mb-2 flex items-center justify-between">
                      <span className="text-[14px] font-bold text-[#0F172A]">
                        Paste Manuscript Text
                      </span>
                      <button
                        type="button"
                        onClick={() => {
                          setInputMode("pdf");
                          setErrorMsg(null);
                        }}
                        className="text-[13px] font-semibold text-[#2563EB] hover:underline"
                      >
                        Switch to Upload PDF
                      </button>
                    </div>
                    <textarea
                      rows={9}
                      value={rawText}
                      onChange={(e) => setRawText(e.target.value)}
                      placeholder="Paste your manuscript prose and references here (at least 50 words)..."
                      className="w-full rounded-xl border border-[#CBD5E1] bg-[#FAF9F6]/40 p-3.5 text-[14.5px] leading-relaxed text-[#0F172A] placeholder:text-[#64748B] focus:border-[#2563EB] focus:bg-white focus:outline-none"
                    />
                    <div className="mt-2 flex items-center justify-between font-mono text-xs font-medium text-[#334155]">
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
                  <div className="mt-4 rounded-lg border border-red-200 bg-red-50 px-3.5 py-2.5 text-[13px] font-semibold text-[#DC2626]">
                    {errorMsg}
                  </div>
                )}

                <div className="mt-5 flex flex-col gap-3 border-t border-[#E2E8F0] pt-4 sm:flex-row sm:items-center sm:justify-between">
                  <button
                    type="button"
                    onClick={handleLoadDemoPdf}
                    disabled={isSubmitting}
                    className="text-left text-[13.5px] font-semibold text-[#334155] transition hover:text-[#2563EB] disabled:opacity-50"
                  >
                    Try sample paper &rarr;
                  </button>

                  <button
                    type="button"
                    onClick={() => startAudit()}
                    disabled={!canSubmit}
                    className={`inline-flex items-center justify-center rounded-xl px-7 py-3 text-[15px] font-bold shadow-sm transition-all ${
                      canSubmit
                        ? "bg-[#2563EB] text-white hover:bg-[#1D4ED8]"
                        : "cursor-not-allowed bg-[#E2E8F0] text-[#64748B]"
                    }`}
                  >
                    {isSubmitting ? "Starting..." : "Verify Manuscript \u2192"}
                  </button>
                </div>
              </div>

              {/* Right Column (~32%): Scan Settings */}
              <aside className="flex flex-col justify-between border-t border-[#E2E8F0] bg-[#F8FAFC] p-6 lg:col-span-4 lg:border-l lg:border-t-0">
                <div>
                  <div className="flex items-center justify-between border-b border-[#E2E8F0] pb-3">
                    <h2 className="text-[15px] font-bold text-[#0F172A]">Scan Settings</h2>
                    <button
                      type="button"
                      onClick={resetSettings}
                      className="inline-flex items-center gap-1 text-xs font-semibold text-[#334155] transition hover:text-[#2563EB]"
                    >
                      <RotateCcw className="h-3 w-3" />
                      Reset
                    </button>
                  </div>

                  <div className="mt-4 space-y-4">
                    <div>
                      <div className="text-xs font-bold uppercase tracking-wider text-[#334155]">
                        Manuscript Masking
                      </div>
                      <div className="mt-2 space-y-2">
                        <label className="flex cursor-pointer items-center justify-between text-[13.5px] font-semibold text-[#0F172A]">
                          <span>Mask Equations &amp; Tables</span>
                          <input
                            type="checkbox"
                            checked={maskEquationsTables}
                            onChange={(e) => setMaskEquationsTables(e.target.checked)}
                            className="h-4 w-4 accent-[#2563EB]"
                          />
                        </label>
                        <label className="flex cursor-pointer items-center justify-between text-[13.5px] font-semibold text-[#0F172A]">
                          <span>Exclude References &amp; Quotes</span>
                          <input
                            type="checkbox"
                            checked={excludeRefsQuotes}
                            onChange={(e) => setExcludeRefsQuotes(e.target.checked)}
                            className="h-4 w-4 accent-[#2563EB]"
                          />
                        </label>
                      </div>
                    </div>

                    <div className="border-t border-[#E2E8F0] pt-4">
                      <div className="text-xs font-bold uppercase tracking-wider text-[#334155]">
                        Integrity Checks
                      </div>
                      <div className="mt-2 space-y-2">
                        <label className="flex cursor-pointer items-center justify-between text-[13.5px] font-semibold text-[#0F172A]">
                          <span>Originality &amp; Paraphrase</span>
                          <input
                            type="checkbox"
                            checked={checkOriginality}
                            onChange={(e) => setCheckOriginality(e.target.checked)}
                            className="h-4 w-4 accent-[#2563EB]"
                          />
                        </label>
                        <label className="flex cursor-pointer items-center justify-between text-[13.5px] font-semibold text-[#0F172A]">
                          <span>Citation &amp; DOI Audit</span>
                          <input
                            type="checkbox"
                            checked={checkCitations}
                            onChange={(e) => setCheckCitations(e.target.checked)}
                            className="h-4 w-4 accent-[#2563EB]"
                          />
                        </label>
                        <label className="flex cursor-pointer items-center justify-between text-[13.5px] font-semibold text-[#0F172A]">
                          <span>ESL-Safe AI Voice Drift</span>
                          <input
                            type="checkbox"
                            checked={checkAiVoice}
                            onChange={(e) => setCheckAiVoice(e.target.checked)}
                            className="h-4 w-4 accent-[#2563EB]"
                          />
                        </label>
                      </div>
                    </div>

                    <div className="border-t border-[#E2E8F0] pt-4">
                      <div className="text-xs font-bold uppercase tracking-wider text-[#334155]">
                        Citation Style
                      </div>
                      <div className="mt-1.5 rounded-lg border border-[#CBD5E1] bg-white px-3 py-2 text-[13px] font-semibold text-[#0F172A]">
                        Auto-Detect (APA / IEEE / Harvard)
                      </div>
                    </div>
                  </div>
                </div>
              </aside>
            </div>
          </div>

          {/* Below-the-Fold 2x2 Feature Grid */}
          <section className="mt-14">
            <h2 className="text-center font-serif text-3xl font-bold tracking-[-0.02em] text-[#0F172A]">
              Built for Serious Scholarship
            </h2>
            <div className="mt-8 grid grid-cols-1 gap-5 md:grid-cols-2">
              {[
                {
                  icon: FileCheck2,
                  title: "2-Column & Scanned PDF Ready",
                  bullets: [
                    "2-column reading-order extraction",
                    "Automatic OCR fallback for scanned PDFs",
                    "Equation, table & diagram masking",
                  ],
                },
                {
                  icon: Sparkles,
                  title: "Transparent Originality & Evidence",
                  bullets: [
                    "Body-prose word-ratio originality score",
                    "Verbatim & paraphrase span highlights",
                    "Instant PDF & JSON integrity reports",
                  ],
                },
                {
                  icon: BookOpenCheck,
                  title: "Universal Citation & DOI Audit",
                  bullets: [
                    "Auto-detects APA 7th, IEEE & Harvard",
                    "Verifies DOIs against scholarly records",
                    "Catches ghost citations & year mismatches",
                  ],
                },
                {
                  icon: ShieldCheck,
                  title: "ESL-Safe Voice & Zero Storage",
                  bullets: [
                    "Fair intra-paper voice consistency analysis",
                    "Built for non-native English researchers",
                    "Manuscripts are never stored or shared",
                  ],
                },
              ].map((card) => {
                const Icon = card.icon;
                return (
                  <div
                    key={card.title}
                    className="rounded-2xl border border-[#CBD5E1] bg-white p-6"
                  >
                    <div className="flex items-center gap-3">
                      <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-blue-50 text-[#2563EB]">
                        <Icon className="h-5 w-5" />
                      </div>
                      <h3 className="text-[18px] font-bold text-[#0F172A]">
                        {card.title}
                      </h3>
                    </div>
                    <ul className="mt-4 space-y-2">
                      {card.bullets.map((b) => (
                        <li
                          key={b}
                          className="flex items-start gap-2 text-[14.5px] font-medium text-[#334155]"
                        >
                          <Check
                            className="mt-0.5 h-4 w-4 shrink-0 text-[#10B981]"
                            strokeWidth={2.5}
                          />
                          <span>{b}</span>
                        </li>
                      ))}
                    </ul>
                  </div>
                );
              })}
            </div>
          </section>
        </main>
      </div>
    </div>
  );
}
