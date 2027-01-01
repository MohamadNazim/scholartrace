"use client";

import React, { useEffect, useRef, useState } from "react";
import { Check, FileText, FileUp, Plus, X } from "lucide-react";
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

const SCHOLARSHIP_CARDS = [
  {
    id: undefined,
    index: "01",
    title: "2-Column & Scanned PDF Ready",
    bullets: [
      "2-column reading-order extraction",
      "Automatic OCR fallback for scanned PDFs",
      "Equation, table & diagram masking",
    ],
  },
  {
    id: undefined,
    index: "02",
    title: "Transparent Originality & Evidence",
    bullets: [
      "Body-prose word-ratio originality score",
      "Verbatim & paraphrase span highlights",
      "Instant PDF & JSON integrity reports",
    ],
  },
  {
    id: "standards",
    index: "03",
    title: "Universal Citation & DOI Audit",
    bullets: [
      "Auto-detects APA 7th, IEEE & Harvard",
      "Verifies DOIs against scholarly records",
      "Catches ghost citations & year mismatches",
    ],
  },
  {
    id: "privacy",
    index: "04",
    title: "ESL-Safe Voice & Zero Storage",
    bullets: [
      "Fair intra-paper voice consistency analysis",
      "Built for non-native English researchers",
      "Manuscripts are never stored or shared",
    ],
  },
];

export default function HomePage() {
  const [inputMode, setInputMode] = useState<"pdf" | "text">("pdf");
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [rawText, setRawText] = useState("");
  const [scanLabel, setScanLabel] = useState("Manuscript.pdf");
  const [isDragging, setIsDragging] = useState(false);

  const fileInputRef = useRef<HTMLInputElement | null>(null);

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
  const [mobileResultTab, setMobileResultTab] = useState<"overview" | "manuscript">("overview");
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
        }, 3000);
        const tDone = setTimeout(() => {
          setIntroPhase("hidden");
        }, 3400);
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
        setMobileResultTab("overview");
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

  const handleFilePicked = (file: File | null) => {
    if (!file) return;
    const isPdf =
      file.type === "application/pdf" || file.name.toLowerCase().endsWith(".pdf");
    if (!isPdf) {
      setErrorMsg("Please select a valid PDF file (.pdf).");
      return;
    }
    setSelectedFile(file);
    setInputMode("pdf");
    setErrorMsg(null);
  };

  const startAudit = async () => {
    setErrorMsg(null);
    setReport(null);
    setJobStatus(null);
    pendingResultRef.current = null;
    setResolvedIds(new Set());
    setExcludedSources(new Set());
    setReplacedRefs({});
    setMaskingEnabled(true);
    setSelectedSpanId(null);
    setDisplayedStage(0);
    setStagePhase("active");
    setScanTransition("idle");

    if (inputMode === "pdf" && !selectedFile) {
      setErrorMsg("Please upload a PDF file to verify.");
      return;
    }
    if (inputMode === "text" && !rawText.trim()) {
      setErrorMsg("Please paste manuscript text to verify.");
      return;
    }

    setScanLabel(inputMode === "pdf" && selectedFile ? selectedFile.name : "Pasted manuscript");
    setIsSubmitting(true);
    try {
      const formData = new FormData();
      if (inputMode === "pdf" && selectedFile) {
        formData.append("file", selectedFile);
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

  const scrollToSection = (id: string) => {
    const el = document.getElementById(id);
    if (el) {
      el.scrollIntoView({ behavior: "smooth", block: "start" });
    }
  };

  // Failsafe: if report is present, NEVER stay on loader
  const isScanning =
    !report && (jobStatus?.status === "running" || scanTransition !== "idle");
  const pastedWordCount = rawText.trim() ? rawText.trim().split(/\s+/).length : 0;
  const canSubmit =
    !isSubmitting && (inputMode === "pdf" ? Boolean(selectedFile) : pastedWordCount > 0);

  // =========================================================================
  // SCREEN 3: Turnitin-Style Click-to-Inspect Results
  // =========================================================================
  if (report) {
    return (
      <div className="min-h-screen bg-[#F3F6FA] font-jakarta text-[#090D16]">
        <header className="h-16 border-b border-[#DCE3EE] bg-white">
          <div className="mx-auto flex h-full max-w-5xl items-center justify-between gap-3 px-4 sm:px-6">
            <div className="flex min-w-0 items-center gap-3">
              <button
                type="button"
                onClick={handleReset}
                className="shrink-0 transition hover:opacity-90"
              >
                <AuthentinBrand
                  markClassName="h-8 w-8 sm:h-[38px] sm:w-[38px]"
                  wordmarkClassName="text-[21px] sm:text-[29px] font-bold leading-tight"
                />
              </button>
              <span className="hidden h-4 w-px bg-[#DCE3EE] sm:inline-block" />
              <span className="hidden truncate font-jmono text-xs font-bold text-[#090D16] md:inline">
                {report.filename} &middot; {report.total_words.toLocaleString()} words
              </span>
            </div>

            <div className="flex shrink-0 items-center gap-2">
              <button
                type="button"
                onClick={handleReset}
                className="no-print inline-flex items-center gap-1 rounded-lg border border-[#CBD5E1] bg-white px-3 py-2 text-xs font-semibold text-[#090D16] transition hover:bg-[#F3F6FA]"
              >
                <Plus className="h-3.5 w-3.5 text-[#090D16]" />
                <span className="hidden sm:inline">New Scan</span>
              </button>
              <ExportReport report={report} />
            </div>
          </div>
        </header>

        <main className="mx-auto max-w-5xl px-4 py-5 sm:px-6">
          {/* Mobile Segmented Switcher (< 1024px) */}
          <div className="sticky top-0 z-10 bg-[#F3F6FA] pb-3 pt-1 lg:hidden">
            <div className="grid grid-cols-2 rounded-xl border border-[#DCE3EE] bg-white p-1">
              <button
                type="button"
                onClick={() => setMobileResultTab("overview")}
                className={`rounded-lg py-2 text-xs font-bold transition ${
                  mobileResultTab === "overview"
                    ? "bg-[#090D16] text-white"
                    : "text-[#1E293B] hover:text-[#090D16]"
                }`}
              >
                Audit Overview
              </button>
              <button
                type="button"
                onClick={() => setMobileResultTab("manuscript")}
                className={`rounded-lg py-2 text-xs font-bold transition ${
                  mobileResultTab === "manuscript"
                    ? "bg-[#090D16] text-white"
                    : "text-[#1E293B] hover:text-[#090D16]"
                }`}
              >
                Manuscript
              </button>
            </div>
          </div>

          <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
            <div
              className={`authentin-results-enter lg:col-span-8 ${
                mobileResultTab === "manuscript" ? "block" : "hidden lg:block"
              }`}
            >
              <ManuscriptViewer
                report={report}
                maskingEnabled={maskingEnabled}
                selectedSpanId={selectedSpanId}
                onSelectSpan={(id) => {
                  setSelectedSpanId(id);
                  setMobileResultTab("overview");
                }}
                resolvedIds={resolvedIds}
                excludedSources={excludedSources}
              />
            </div>
            <div
              className={`authentin-results-enter-delayed lg:col-span-4 ${
                mobileResultTab === "overview" ? "block" : "hidden lg:block"
              }`}
            >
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
                onJumpToSection={(sectionName) => {
                  setMobileResultTab("manuscript");
                  setTimeout(() => {
                    const el = document.getElementById(
                      `sec-${sectionName.replace(/\s+/g, "-").toLowerCase()}`
                    );
                    el?.scrollIntoView({ behavior: "smooth", block: "start" });
                  }, 60);
                }}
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
        <header className="h-16 border-b border-[#E5E5E0] bg-white">
          <div className="mx-auto flex h-full max-w-5xl items-center justify-between px-4 sm:px-6">
            <AuthentinBrand
              markClassName="h-8 w-8 sm:h-[38px] sm:w-[38px]"
              wordmarkClassName="text-[21px] sm:text-[29px] font-bold leading-tight"
            />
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

            <h1 className="mt-7 font-serif text-2xl font-bold tracking-[-0.02em] text-[#0F172A] sm:text-3xl">
              Verifying your manuscript
            </h1>
            <p className="mt-2 font-sans text-[15px] font-medium text-[#334155] sm:text-[16px]">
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
  // SCREEN 1: Streamlined Editorial Academic Workspace + Command Intro
  // =========================================================================
  return (
    <div className="relative min-h-screen bg-[#FAF9F6] text-[#0F172A]">
      {introPhase !== "hidden" && (
        <div
          className={`fixed inset-0 z-50 flex items-center justify-center bg-white px-6 text-center transition-all duration-[400ms] ease-[cubic-bezier(0.22,1,0.36,1)] ${
            introPhase === "fading"
              ? "pointer-events-none -translate-y-3 opacity-0"
              : "translate-y-0 opacity-100"
          }`}
          aria-hidden="true"
        >
          <div className="authentin-intro-command flex max-w-full flex-col items-center text-center md:max-w-[65vw]">
            <div className="flex flex-col items-center gap-3 sm:flex-row sm:gap-6">
              <AuthentinMark className="h-16 w-16 sm:h-24 sm:w-24 md:h-28 md:w-28" />
              <AuthentinWordmark className="text-4xl font-bold tracking-[-0.03em] sm:text-6xl md:text-8xl" />
            </div>
            <p className="mt-4 font-sans text-base font-semibold tracking-[-0.01em] text-[#334155] sm:mt-5 sm:text-xl md:text-2xl">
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
        {/* Top Navigation Bar (Centered max-w-5xl so logo sits left near-mid) */}
        <header className="h-16 border-b border-[#E5E5E0] bg-white">
          <div className="mx-auto flex h-full max-w-5xl items-center justify-between gap-4 px-4 sm:px-6">
            <AuthentinBrand
              markClassName="h-8 w-8 sm:h-[38px] sm:w-[38px]"
              wordmarkClassName="text-[21px] sm:text-[29px] font-bold leading-tight"
            />
            <nav
              aria-label="Product sections"
              className="hidden items-center gap-7 md:flex"
            >
              <button
                type="button"
                onClick={() => scrollToSection("how-it-works")}
                className="text-[14px] font-semibold text-[#1E293B] transition-colors hover:text-[#2563EB]"
              >
                How It Works
              </button>
              <button
                type="button"
                onClick={() => scrollToSection("standards")}
                className="text-[14px] font-semibold text-[#1E293B] transition-colors hover:text-[#2563EB]"
              >
                Standards
              </button>
              <button
                type="button"
                onClick={() => scrollToSection("privacy")}
                className="text-[14px] font-semibold text-[#1E293B] transition-colors hover:text-[#2563EB]"
              >
                Privacy
              </button>
            </nav>
          </div>
        </header>

        <main className="mx-auto max-w-5xl px-4 py-10 sm:px-6 sm:py-14">
          {/* Hero Header */}
          <div className="text-center">
            <h1 className="font-serif text-3xl font-bold leading-tight tracking-[-0.025em] text-[#0F172A] sm:text-4xl md:text-5xl">
              Research Paper Integrity Checker
            </h1>
            <p className="mx-auto mt-3 max-w-2xl text-[15px] font-medium text-[#334155] sm:text-[16px]">
              Verify originality, citations, and consistent academic voice before peer review.
            </p>
          </div>

          {/* Dedicated hidden file input */}
          <input
            ref={fileInputRef}
            type="file"
            accept=".pdf,application/pdf"
            className="hidden"
            onChange={(e) => {
              const f = e.target.files?.[0] || null;
              handleFilePicked(f);
              e.target.value = "";
            }}
          />

          {/* Focused Single-Protocol Workspace Card */}
          <div className="mx-auto mt-8 max-w-3xl overflow-hidden rounded-2xl border border-[#CBD5E1] bg-white shadow-sm">
            {/* Understated Institutional Standard Bar */}
            <div className="flex flex-wrap items-center justify-center gap-x-3 gap-y-1 border-b border-[#E2E8F0] bg-[#F8FAFC] px-4 py-3 text-center text-[13px] font-semibold text-[#334155]">
              <span>Standardized Peer-Review Audit</span>
              <span className="text-[#94A3B8]">&middot;</span>
              <span>Verified Scholarly Citations</span>
              <span className="text-[#94A3B8]">&middot;</span>
              <span>Zero Manuscript Retention</span>
            </div>

            <div className="p-5 sm:p-7">
              {inputMode === "pdf" ? (
                selectedFile ? (
                  <div className="flex min-h-[220px] flex-col items-center justify-center rounded-xl border border-[#CBD5E1] bg-[#F8FAFC] p-5 text-center">
                    <div className="flex w-full max-w-md flex-col items-center justify-between gap-3 rounded-xl border border-[#CBD5E1] bg-white px-4 py-3.5 shadow-sm sm:flex-row">
                      <div className="flex min-w-0 items-center gap-3">
                        <FileText className="h-5 w-5 shrink-0 text-[#2563EB]" />
                        <div className="min-w-0 text-left">
                          <div className="truncate text-[14px] font-bold text-[#0F172A]">
                            {selectedFile.name}
                          </div>
                          <div className="font-mono text-xs font-medium text-[#334155]">
                            {(selectedFile.size / 1024).toFixed(0)} KB &middot; Ready for audit
                          </div>
                        </div>
                      </div>
                      <button
                        type="button"
                        onClick={() => {
                          setSelectedFile(null);
                          setErrorMsg(null);
                        }}
                        className="inline-flex shrink-0 items-center gap-1 rounded-lg border border-[#CBD5E1] px-2.5 py-1 text-xs font-semibold text-[#334155] transition hover:bg-slate-100 hover:text-[#0F172A]"
                      >
                        <X className="h-3.5 w-3.5" />
                        Remove
                      </button>
                    </div>
                  </div>
                ) : (
                  <div
                    role="button"
                    tabIndex={0}
                    onClick={() => fileInputRef.current?.click()}
                    onKeyDown={(e) => {
                      if (e.key === "Enter" || e.key === " ") {
                        e.preventDefault();
                        fileInputRef.current?.click();
                      }
                    }}
                    onDragOver={(e) => {
                      e.preventDefault();
                      setIsDragging(true);
                    }}
                    onDragLeave={() => setIsDragging(false)}
                    onDrop={(e) => {
                      e.preventDefault();
                      setIsDragging(false);
                      const dropped = e.dataTransfer.files?.[0] || null;
                      handleFilePicked(dropped);
                    }}
                    className={`flex min-h-[220px] cursor-pointer flex-col items-center justify-center rounded-xl border px-5 py-10 text-center transition-colors ${
                      isDragging
                        ? "border-[#2563EB] bg-blue-50/40"
                        : "border-[#CBD5E1] bg-[#F8FAFC] hover:border-[#2563EB]"
                    }`}
                  >
                    <FileUp className="h-8 w-8 text-[#2563EB]" strokeWidth={1.8} />
                    <span className="mt-3 text-[16px] font-bold text-[#0F172A]">
                      Drop your research paper PDF here
                    </span>
                    <span className="mt-1 text-[14px] font-medium text-[#334155]">
                      Supports 2-column IEEE, APA 7th, Harvard &amp; scanned PDFs
                    </span>
                    <div className="mt-5 flex w-full flex-col items-center justify-center gap-3 sm:w-auto sm:flex-row">
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          fileInputRef.current?.click();
                        }}
                        className="inline-flex w-full items-center justify-center gap-1.5 rounded-lg border border-[#2563EB] bg-white px-4 py-2.5 text-[13.5px] font-bold text-[#2563EB] transition hover:bg-blue-50 sm:w-auto"
                      >
                        <FileUp className="h-4 w-4" />
                        Upload PDF
                      </button>
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          setInputMode("text");
                          setErrorMsg(null);
                        }}
                        className="inline-flex w-full items-center justify-center gap-1.5 rounded-lg border border-[#CBD5E1] bg-white px-4 py-2.5 text-[13.5px] font-bold text-[#0F172A] transition hover:bg-slate-50 sm:w-auto"
                      >
                        <FileText className="h-4 w-4 text-[#334155]" />
                        Paste Text
                      </button>
                    </div>
                  </div>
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
                      Back to PDF Upload
                    </button>
                  </div>
                  <textarea
                    rows={9}
                    value={rawText}
                    onChange={(e) => setRawText(e.target.value)}
                    placeholder="Paste your manuscript prose and references here (at least 50 words)..."
                    className="w-full rounded-xl border border-[#CBD5E1] bg-[#F8FAFC] p-3.5 text-[14.5px] leading-relaxed text-[#0F172A] placeholder:text-[#64748B] focus:border-[#2563EB] focus:bg-white focus:outline-none"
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

              <div className="mt-5 flex justify-end border-t border-[#E2E8F0] pt-4">
                <button
                  type="button"
                  onClick={startAudit}
                  disabled={!canSubmit}
                  className={`inline-flex w-full items-center justify-center rounded-xl px-7 py-3 text-[15px] font-semibold transition-all sm:w-auto ${
                    canSubmit
                      ? "bg-[#0F172A] text-white hover:bg-[#1E293B]"
                      : "cursor-not-allowed bg-[#E2E8F0] text-[#64748B]"
                  }`}
                >
                  {isSubmitting ? "Starting..." : "Verify Manuscript \u2192"}
                </button>
              </div>
            </div>
          </div>

          {/* Editorial 2x2 Feature Grid */}
          <section id="how-it-works" className="mt-14 scroll-mt-8">
            <h2 className="text-center font-serif text-2xl font-bold tracking-[-0.02em] text-[#0F172A] sm:text-3xl">
              Built for Serious Scholarship
            </h2>
            <div className="mt-8 grid grid-cols-1 gap-5 md:grid-cols-2">
              {SCHOLARSHIP_CARDS.map((card) => (
                <div
                  key={card.index}
                  id={card.id}
                  className="scroll-mt-8 rounded-xl border border-[#E2E8F0] border-t-2 border-t-[#0F172A] bg-white p-6"
                >
                  <div className="font-mono text-[13px] font-semibold text-[#2563EB]">
                    {card.index}
                  </div>
                  <h3 className="mt-1.5 text-[18px] font-bold text-[#0F172A]">
                    {card.title}
                  </h3>
                  <ul className="mt-3.5 space-y-2">
                    {card.bullets.map((b) => (
                      <li
                        key={b}
                        className="flex items-start gap-2.5 text-[14.5px] font-medium text-[#334155]"
                      >
                        <span className="font-mono text-[#64748B]" aria-hidden="true">
                          &mdash;
                        </span>
                        <span>{b}</span>
                      </li>
                    ))}
                  </ul>
                </div>
              ))}
            </div>
          </section>
        </main>
      </div>
    </div>
  );
}
