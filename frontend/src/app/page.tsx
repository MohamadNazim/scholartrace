"use client";

import React, { useEffect, useRef, useState } from "react";
import { Check, FileText, FileUp, Plus, X } from "lucide-react";
import {
  AuthentinBrand,
  AuthentinMark,
  AuthentinWordmark,
} from "@/components/AuthentinLogo";
import ManuscriptViewer from "@/components/ManuscriptViewer";
import EvidenceInspector from "@/components/EvidenceInspector";
import { downloadVerifiedPdfReport } from "@/components/ExportReport";
import type {
  AuditReport,
  JobStatusResponse,
  ReplacementSuggestion,
} from "@/types/audit";

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000";

const EPHEMERAL_STAGES = [
  "Reading manuscript structure",
  "Checking plagiarism & originality",
  "Verifying scholarly references",
  "Analyzing writing consistency",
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
      "Aligned 6-part PDF audit report",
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

  // Initialized VISIBLE ("showing") on SSR & first client frame to eliminate initial blink
  const [introPhase, setIntroPhase] = useState<"showing" | "fading" | "hidden">("showing");
  const [homeRevealed, setHomeRevealed] = useState(false);

  // Ephemeral stage transition & ref-safe scan-complete -> results transition
  const [displayedStage, setDisplayedStage] = useState(0);
  const [stagePhase, setStagePhase] = useState<"active" | "checked" | "fading">("active");
  const [scanTransition, setScanTransition] = useState<"idle" | "completing" | "exiting">("idle");
  const [displayPct, setDisplayPct] = useState(0);
  const stageTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const pendingResultRef = useRef<AuditReport | null>(null);

  // Screen 3 workspace interactive state
  const [mobileResultTab, setMobileResultTab] = useState<"overview" | "manuscript">("overview");
  const [activeSectionIdx, setActiveSectionIdx] = useState(0);
  const [maskingEnabled] = useState(true);
  const [selectedSpanId, setSelectedSpanId] = useState<string | null>(null);
  const [resolvedIds, setResolvedIds] = useState<Set<string>>(new Set());
  const [excludedSources, setExcludedSources] = useState<Set<string>>(new Set());
  const [replacedRefs, setReplacedRefs] = useState<Record<string, ReplacementSuggestion>>({});

  useEffect(() => {
    try {
      if (typeof window !== "undefined") {
        if (sessionStorage.getItem("authentin_intro_seen")) {
          setIntroPhase("hidden");
          setHomeRevealed(true);
          return;
        }
        sessionStorage.setItem("authentin_intro_seen", "1");
        const tFade = setTimeout(() => {
          setIntroPhase("fading");
          setHomeRevealed(true);
        }, 3250);
        const tDone = setTimeout(() => {
          setIntroPhase("hidden");
        }, 3700);
        return () => {
          clearTimeout(tFade);
          clearTimeout(tDone);
        };
      }
    } catch {
      setIntroPhase("hidden");
      setHomeRevealed(true);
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

  // Smooth live percentage counter (0 -> 94 across phases, snap to 100 on completion)
  useEffect(() => {
    if (report) return;
    if (scanTransition !== "idle") {
      setDisplayPct(100);
      return;
    }
    if (jobStatus?.status !== "running") {
      setDisplayPct(0);
      return;
    }
    const target = Math.max(8, Math.min(94, jobStatus.progress ?? 12));
    const timer = setInterval(() => {
      setDisplayPct((prev) => {
        if (prev >= target) {
          return prev < 94 ? Math.min(94, prev + 1) : prev;
        }
        const step = Math.max(1, Math.ceil((target - prev) / 4));
        return Math.min(target, prev + step);
      });
    }, 90);
    return () => clearInterval(timer);
  }, [report, jobStatus?.status, jobStatus?.progress, scanTransition]);

  // Ref-safe completion state machine (never cancelled by setJobId(null))
  useEffect(() => {
    if (scanTransition !== "completing") return;
    const t = setTimeout(() => {
      setScanTransition("exiting");
    }, 250);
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
        setActiveSectionIdx(0);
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
        stage: "Reading manuscript structure",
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

  const jumpToReportSection = (sectionName: string) => {
    if (!report) return;
    const idx = report.sections.findIndex(
      (s) => s.name.toLowerCase() === sectionName.toLowerCase()
    );
    if (idx >= 0) {
      setActiveSectionIdx(idx);
    }
    setMobileResultTab("manuscript");
    setTimeout(() => {
      const el = document.getElementById(
        `sec-${sectionName.replace(/\s+/g, "-").toLowerCase()}`
      );
      el?.scrollIntoView({ behavior: "smooth", block: "start" });
    }, 60);
  };

  // Failsafe: if report is present, NEVER stay on loader
  const isScanning =
    !report && (jobStatus?.status === "running" || scanTransition !== "idle");
  const pastedWordCount = rawText.trim() ? rawText.trim().split(/\s+/).length : 0;
  const canSubmit =
    !isSubmitting && (inputMode === "pdf" ? Boolean(selectedFile) : pastedWordCount > 0);

  // =========================================================================
  // SCREEN 3: Seamless 3-Pane PC & Tabbed Mobile Results Studio
  // =========================================================================
  if (report) {
    const driftedSet = new Set(
      report.ai_stylometry.section_metrics
        .filter((s) => s.flagged_drift)
        .map((s) => s.section.toLowerCase())
    );
    const plagSet = new Set(
      report.plagiarism_matches
        .filter((m) => !excludedSources.has((m.source_doi || m.source_title).toLowerCase()))
        .map((m) => m.section.toLowerCase())
    );

    return (
      <div className="flex min-h-screen flex-col bg-[#F7F9FC] font-sans text-[#0B1120] lg:h-screen lg:overflow-hidden">
        {/* Top Studio Header (ONLY + New Scan on right; left-near-mid Row A logo) */}
        <header className="sticky top-0 z-30 h-16 w-full shrink-0 border-b border-[#E5E7EB] bg-white pl-8 pr-4 sm:pr-6 lg:pl-16">
          <div className="flex h-full w-full items-center justify-between gap-3">
            <div className="flex min-w-0 items-center gap-3">
              <button
                type="button"
                onClick={handleReset}
                className="shrink-0 transition hover:opacity-90"
              >
                <AuthentinBrand
                  markClassName="h-8 w-8 sm:h-[36px] sm:w-[36px]"
                  wordmarkClassName="text-[22px] sm:text-[26px] font-extrabold leading-tight"
                />
              </button>
              <span className="hidden h-5 w-px bg-[#E5E7EB] md:inline-block" />
              <span className="hidden truncate text-[13.5px] font-bold text-[#0B1120] md:inline">
                {report.filename} &middot; {report.total_words.toLocaleString()} words &middot;{" "}
                {report.detected_style}
              </span>
            </div>

            <div className="flex shrink-0 items-center">
              <button
                type="button"
                onClick={handleReset}
                className="no-print inline-flex items-center gap-1.5 rounded-lg border border-[#CBD5E1] bg-white px-3.5 py-2 text-xs font-bold text-[#0B1120] transition hover:bg-[#F8FAFC]"
              >
                <Plus className="h-3.5 w-3.5" />
                <span>New Scan</span>
              </button>
            </div>
          </div>
        </header>

        {/* Mobile (< 1024px) Two-Tab Bar */}
        <div className="sticky top-16 z-20 border-b border-[#E5E7EB] bg-white px-4 lg:hidden">
          <div className="grid grid-cols-2">
            <button
              type="button"
              onClick={() => setMobileResultTab("overview")}
              className={`border-b-2 py-3 text-[13px] font-bold transition ${
                mobileResultTab === "overview"
                  ? "border-[#2563EB] text-[#2563EB]"
                  : "border-transparent text-[#334155]"
              }`}
            >
              Audit Summary
            </button>
            <button
              type="button"
              onClick={() => setMobileResultTab("manuscript")}
              className={`border-b-2 py-3 text-[13px] font-bold transition ${
                mobileResultTab === "manuscript"
                  ? "border-[#2563EB] text-[#2563EB]"
                  : "border-transparent text-[#334155]"
              }`}
            >
              Read Paper ({report.sections.length})
            </button>
          </div>
        </div>

        {/* Edge-to-Edge 3-Pane Desktop / Stacked Mobile Studio */}
        <div className="authentin-results-enter flex flex-1 flex-col lg:h-[calc(100vh-4rem)] lg:flex-row lg:overflow-hidden">
          {/* Pane 1 — Left Docked Outline (w-[220px] Desktop) */}
          <aside className="hidden shrink-0 flex-col border-r border-[#E5E7EB] bg-[#FAFAFB] lg:flex lg:w-[220px] lg:overflow-y-auto">
            <div className="border-b border-[#E5E7EB] px-4 py-3.5 text-[11.5px] font-extrabold uppercase tracking-wider text-[#0B1120]">
              MANUSCRIPT ({report.sections.length})
            </div>
            <nav className="flex-1 space-y-0.5 py-2">
              {report.sections.map((sec, idx) => {
                const isActive = idx === activeSectionIdx;
                const needsReview =
                  driftedSet.has(sec.name.toLowerCase()) ||
                  plagSet.has(sec.name.toLowerCase());
                return (
                  <button
                    key={`outline-${sec.name}-${idx}`}
                    type="button"
                    onClick={() => jumpToReportSection(sec.name)}
                    className={`flex w-full items-center justify-between gap-2 border-l-[3px] px-3.5 py-2.5 text-left text-[12.5px] transition ${
                      isActive
                        ? "border-l-[#2563EB] bg-[#EFF6FF] font-bold text-[#1D4ED8]"
                        : "border-l-transparent font-semibold text-[#1E293B] hover:bg-[#F1F5F9]"
                    }`}
                  >
                    <span className="truncate">{sec.name}</span>
                    {needsReview && (
                      <span className="shrink-0 rounded bg-amber-100 px-1.5 py-0.5 text-[10px] font-bold text-[#B45309]">
                        Review
                      </span>
                    )}
                  </button>
                );
              })}
            </nav>
          </aside>

          {/* Pane 2 — Center Manuscript Canvas */}
          <section
            className={`flex-1 bg-white lg:block lg:overflow-hidden ${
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
              activeSectionIdx={activeSectionIdx}
              onSectionChange={setActiveSectionIdx}
            />
          </section>

          {/* Pane 3 — Right Docked Audit Inspector (w-[420px] Desktop) */}
          <aside
            className={`shrink-0 border-l border-[#E5E7EB] bg-[#F8FAFC] lg:flex lg:w-[420px] lg:flex-col lg:overflow-y-auto ${
              mobileResultTab === "overview" ? "block" : "hidden lg:flex"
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
              onJumpToSection={jumpToReportSection}
            />
          </aside>
        </div>

        {/* Mobile Sticky Bottom PDF CTA */}
        <div className="sticky bottom-0 z-20 border-t border-[#E5E7EB] bg-white/95 px-4 py-3 backdrop-blur lg:hidden">
          <div className="mb-2 text-center text-[12px] font-semibold text-[#334155]">
            Ready for journal &amp; supervisor submission
          </div>
          <button
            type="button"
            onClick={() => downloadVerifiedPdfReport(report)}
            className="w-full rounded-xl bg-[#2563EB] px-4 py-3 text-[13.5px] font-bold text-white shadow-sm transition hover:bg-[#1D4ED8]"
          >
            Export Verified PDF Report &rarr;
          </button>
        </div>
      </div>
    );
  }

  // =========================================================================
  // SCREEN 2: Full-Screen Live Scan Loading Experience (No Box, Live %)
  // =========================================================================
  if (isScanning) {
    const pct = scanTransition !== "idle" ? 100 : displayPct;
    const isCompletePhase = scanTransition !== "idle";

    return (
      <div className="flex min-h-screen flex-col bg-[#F7F9FC] font-sans text-[#0B1120]">
        <header className="h-16 border-b border-[#E5E7EB] bg-white pl-8 pr-4 sm:pr-6 lg:pl-16">
          <div className="flex h-full w-full items-center justify-between">
            <AuthentinBrand
              markClassName="h-8 w-8 sm:h-[36px] sm:w-[36px]"
              wordmarkClassName="text-[22px] sm:text-[26px] font-extrabold leading-tight"
            />
            <button
              type="button"
              onClick={handleReset}
              className="text-xs font-bold text-[#334155] transition hover:text-[#0B1120]"
            >
              Cancel
            </button>
          </div>
        </header>

        <main
          className={`relative flex min-h-[calc(100vh-4rem)] w-full flex-col items-center justify-center overflow-hidden bg-[#F7F9FC] px-6 text-center transition-all duration-250 ease-out ${
            scanTransition === "exiting"
              ? "scale-[0.99] opacity-0"
              : "scale-100 opacity-100"
          }`}
        >
          {/* Ambient 60fps Radial Sapphire & Emerald Light Breath */}
          <div
            className="authentin-ambient-breath pointer-events-none absolute inset-0"
            style={{
              background:
                "radial-gradient(circle at 35% 35%, rgba(37, 99, 235, 0.11), transparent 52%), radial-gradient(circle at 65% 65%, rgba(16, 185, 129, 0.11), transparent 52%)",
            }}
            aria-hidden="true"
          />

          <div className="relative z-10 flex w-full max-w-2xl flex-col items-center">
            <p className="text-xs font-extrabold uppercase tracking-[0.22em] text-[#2563EB]">
              MULTI-AGENT VERIFICATION IN PROGRESS
            </p>

            <div className="mt-4 text-6xl font-extrabold tracking-tight text-[#0B1120] tabular-nums sm:text-7xl">
              {pct}%
            </div>

            <h1 className="mt-3 bg-gradient-to-r from-[#0B1120] via-[#2563EB] to-[#0B1120] bg-[length:200%_auto] bg-clip-text text-2xl font-extrabold tracking-tight text-transparent animate-shimmer sm:text-4xl">
              Better things take time. Please wait.
            </h1>

            {/* Wide Open Precision Scan Rail */}
            <div className="mt-8 h-1.5 w-full max-w-xl overflow-hidden rounded-full bg-[#E2E8F0]">
              <div
                className="h-full rounded-full bg-gradient-to-r from-[#2563EB] to-[#10B981] transition-all duration-200 ease-out"
                style={{ width: `${pct}%` }}
              />
            </div>

            <p className="mt-4 max-w-full truncate text-[13.5px] font-bold text-[#0B1120]">
              {scanLabel}
            </p>

            {/* Single Smooth Gliding Stage Line */}
            <div className="mt-2.5 flex h-6 items-center justify-center overflow-hidden">
              {isCompletePhase ? (
                <span className="inline-flex items-center gap-1.5 text-[14px] font-bold text-[#047857]">
                  <span>Verification complete</span>
                  <Check className="h-4 w-4 text-[#10B981]" strokeWidth={2.75} />
                </span>
              ) : (
                <span
                  className={`inline-flex items-center gap-1.5 text-[14px] font-semibold text-[#1E293B] transition-all duration-200 ${
                    stagePhase === "fading"
                      ? "-translate-y-2 opacity-0"
                      : "translate-y-0 opacity-100"
                  }`}
                >
                  <span>{EPHEMERAL_STAGES[displayedStage]}</span>
                  {stagePhase === "checked" && (
                    <Check className="h-4 w-4 text-[#10B981]" strokeWidth={2.75} />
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
  // SCREEN 1: 2027 Sculpted 3D Ceramic Upload Home + Command Intro
  // =========================================================================
  return (
    <div className="relative min-h-screen bg-[#F7F9FC] font-sans text-[#0B1120]">
      {introPhase !== "hidden" && (
        <div
          className={`fixed inset-0 z-[100] flex items-center justify-center px-6 text-center transition-colors duration-[450ms] ease-out ${
            introPhase === "fading" ? "pointer-events-none bg-white/0" : "bg-white"
          }`}
          aria-hidden="true"
        >
          <div className="authentin-intro-command flex max-w-full flex-col items-center text-center md:max-w-[65vw]">
            <div
              className={`flex flex-col items-center gap-3 transition-all duration-[450ms] ease-[cubic-bezier(0.22,1,0.36,1)] sm:flex-row sm:gap-6 ${
                introPhase === "fading"
                  ? "-translate-y-[36vh] scale-[0.36] opacity-0 sm:-translate-x-[16vw]"
                  : "translate-x-0 translate-y-0 scale-100 opacity-100"
              }`}
            >
              <AuthentinMark className="h-16 w-16 shrink-0 sm:h-24 sm:w-24 md:h-28 md:w-28" />
              <AuthentinWordmark className="text-4xl font-extrabold tracking-[-0.03em] sm:text-6xl md:text-8xl" />
            </div>
            <p
              className={`mt-5 text-[11px] font-extrabold uppercase tracking-[0.22em] text-[#2563EB] transition-opacity duration-300 ${
                introPhase === "fading" ? "opacity-0" : "opacity-100"
              }`}
            >
              MULTI-AGENT AI RESEARCH VERIFICATION
            </p>
            <p
              className={`mt-2 text-base font-bold tracking-[-0.01em] text-[#0B1120] transition-opacity duration-300 sm:text-xl md:text-2xl ${
                introPhase === "fading" ? "opacity-0" : "opacity-100"
              }`}
            >
              Autonomous AI Agents. Originality Proven. Citations Verified.
            </p>
          </div>
        </div>
      )}

      {/* Whisper-soft sapphire & emerald ambient top glow */}
      <div
        className="pointer-events-none fixed inset-x-0 top-0 h-[420px]"
        style={{
          background:
            "radial-gradient(ellipse 70% 55% at 50% 0%, rgba(37, 99, 235, 0.08), rgba(16, 185, 129, 0.05) 55%, transparent 100%)",
        }}
        aria-hidden="true"
      />

      <div
        className={`relative z-10 transition-opacity duration-[450ms] ease-out ${
          homeRevealed ? "opacity-100" : "opacity-0"
        }`}
      >
        <header className="h-16 border-b border-[#E5E7EB] bg-white/90 pl-8 pr-4 backdrop-blur-md sm:pr-6 lg:pl-16">
          <div className="flex h-full w-full items-center justify-between gap-4">
            <AuthentinBrand
              markClassName="h-8 w-8 sm:h-[36px] sm:w-[36px]"
              wordmarkClassName="text-[22px] sm:text-[26px] font-extrabold leading-tight"
            />
            <nav
              aria-label="Product sections"
              className="hidden items-center gap-7 md:flex"
            >
              <button
                type="button"
                onClick={() => scrollToSection("how-it-works")}
                className="text-[14px] font-bold text-[#1E293B] transition-colors hover:text-[#2563EB]"
              >
                How It Works
              </button>
              <button
                type="button"
                onClick={() => scrollToSection("standards")}
                className="text-[14px] font-bold text-[#1E293B] transition-colors hover:text-[#2563EB]"
              >
                Standards
              </button>
              <button
                type="button"
                onClick={() => scrollToSection("privacy")}
                className="text-[14px] font-bold text-[#1E293B] transition-colors hover:text-[#2563EB]"
              >
                Privacy
              </button>
            </nav>
          </div>
        </header>

        <main className="mx-auto max-w-5xl px-4 py-10 sm:px-6 sm:py-14">
          <div className="text-center">
            <p className="text-xs font-extrabold uppercase tracking-[0.18em] text-[#2563EB]">
              MULTI-AGENT AI VERIFICATION
            </p>
            <h1 className="mt-2.5 text-4xl font-extrabold tracking-tight text-[#0B1120] sm:text-5xl">
              Research Paper Integrity Checker
            </h1>
            <p className="mx-auto mt-3 max-w-2xl text-base font-semibold text-[#334155]">
              Powered by specialized AI verification agents &mdash; auditing plagiarism,
              writing style, references, and formatting in one pass.
            </p>
          </div>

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

          {/* Sculpted 3D Recessed Upload Dock */}
          <div className="mx-auto mt-8 max-w-3xl rounded-[26px] bg-[#E9EEF5] p-3 shadow-[inset_0_2px_8px_rgba(15,23,42,0.10)]">
            <div className="relative overflow-hidden rounded-[20px] border border-white/90 border-b-[4px] border-b-[#CBD5E1] bg-white shadow-[0_16px_34px_-12px_rgba(15,23,42,0.12)]">
              {/* Top inlaid 3px cobalt-to-emerald light-slit channel */}
              <div
                className="h-[3px] w-full bg-gradient-to-r from-[#2563EB] to-[#10B981]"
                aria-hidden="true"
              />

              {/* Clean capability header */}
              <div className="flex flex-wrap items-center justify-center gap-x-3 gap-y-1 border-b border-[#E5E7EB] bg-[#FAFBFD] px-6 py-3 text-center text-xs font-bold text-[#1E293B]">
                <span>Standardized Peer-Review Audit</span>
                <span className="text-[#94A3B8]">&middot;</span>
                <span>Verified Scholarly Citations</span>
                <span className="text-[#94A3B8]">&middot;</span>
                <span>Zero Manuscript Retention</span>
              </div>

              <div className="p-5 sm:p-7">
                {inputMode === "pdf" ? (
                  selectedFile ? (
                    <div className="flex min-h-[220px] flex-col items-center justify-center rounded-2xl border border-[#DCE3EE] bg-[#F8FAFC] p-5 text-center">
                      <div className="flex w-full max-w-md flex-col items-center justify-between gap-3 rounded-xl border border-[#CBD5E1] bg-white px-4 py-3.5 shadow-sm sm:flex-row">
                        <div className="flex min-w-0 items-center gap-3">
                          <FileText className="h-5 w-5 shrink-0 text-[#2563EB]" />
                          <div className="min-w-0 text-left">
                            <div className="truncate text-[14px] font-bold text-[#0B1120]">
                              {selectedFile.name}
                            </div>
                            <div className="text-xs font-semibold text-[#334155]">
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
                          className="inline-flex shrink-0 items-center gap-1 rounded-lg border border-[#CBD5E1] px-2.5 py-1 text-xs font-bold text-[#334155] transition hover:bg-slate-100 hover:text-[#0B1120]"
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
                      className={`flex min-h-[220px] cursor-pointer flex-col items-center justify-center rounded-2xl border p-8 text-center transition-colors ${
                        isDragging
                          ? "border-[#2563EB] bg-blue-50/40"
                          : "border-[#DCE3EE] bg-[#F8FAFC] hover:border-[#2563EB]"
                      }`}
                    >
                      <FileUp className="h-8 w-8 text-[#2563EB]" strokeWidth={1.8} />
                      <span className="mt-3 text-[16px] font-extrabold text-[#0B1120]">
                        Drop your research paper PDF here
                      </span>
                      <span className="mt-1 text-[14px] font-semibold text-[#334155]">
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
                          className="inline-flex w-full items-center justify-center gap-1.5 rounded-lg border border-[#CBD5E1] bg-white px-4 py-2.5 text-[13.5px] font-bold text-[#0B1120] transition hover:bg-slate-50 sm:w-auto"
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
                      <span className="text-[14px] font-bold text-[#0B1120]">
                        Paste Manuscript Text
                      </span>
                      <button
                        type="button"
                        onClick={() => {
                          setInputMode("pdf");
                          setErrorMsg(null);
                        }}
                        className="text-[13px] font-bold text-[#2563EB] hover:underline"
                      >
                        Back to PDF Upload
                      </button>
                    </div>
                    <textarea
                      rows={9}
                      value={rawText}
                      onChange={(e) => setRawText(e.target.value)}
                      placeholder="Paste your manuscript prose and references here (at least 50 words)..."
                      className="w-full rounded-xl border border-[#DCE3EE] bg-[#F8FAFC] p-3.5 text-[14.5px] font-medium leading-relaxed text-[#0B1120] placeholder:text-[#64748B] focus:border-[#2563EB] focus:bg-white focus:outline-none"
                    />
                    <div className="mt-2 flex items-center justify-between text-xs font-semibold text-[#334155]">
                      <span>{pastedWordCount} words</span>
                      {pastedWordCount > 0 && pastedWordCount < 50 && (
                        <span className="text-[#B45309]">
                          Add {50 - pastedWordCount} more words for full analysis
                        </span>
                      )}
                    </div>
                  </div>
                )}

                {errorMsg && (
                  <div className="mt-4 rounded-lg border border-red-200 bg-red-50 px-3.5 py-2.5 text-[13px] font-bold text-[#DC2626]">
                    {errorMsg}
                  </div>
                )}

                <div className="mt-5 flex justify-end border-t border-[#E5E7EB] pt-4">
                  <button
                    type="button"
                    onClick={startAudit}
                    disabled={!canSubmit}
                    className={`inline-flex w-full items-center justify-center rounded-xl px-7 py-3 text-[15px] font-bold transition-all active:translate-y-[1px] sm:w-auto ${
                      canSubmit
                        ? "bg-[#2563EB] text-white shadow-sm hover:bg-[#1D4ED8]"
                        : "cursor-not-allowed bg-[#E2E8F0] text-[#64748B]"
                    }`}
                  >
                    {isSubmitting ? "Starting..." : "Verify Manuscript \u2192"}
                  </button>
                </div>
              </div>
            </div>
          </div>

          {/* 4-item inline summary strip */}
          <p className="mt-5 text-center text-[13px] font-semibold text-[#334155]">
            Plagiarism &middot; AI Detection &middot; Referencing &middot; Formatting &mdash; Audited by Specialized AI Agents
          </p>

          <section id="how-it-works" className="mt-14 scroll-mt-8">
            <h2 className="text-center text-2xl font-extrabold tracking-tight text-[#0B1120] sm:text-3xl">
              Built for Serious Scholarship
            </h2>
            <div className="mt-8 grid grid-cols-1 gap-5 md:grid-cols-2">
              {SCHOLARSHIP_CARDS.map((card) => (
                <div
                  key={card.index}
                  id={card.id}
                  className="scroll-mt-8 rounded-xl border border-[#E2E8F0] border-t-2 border-t-[#0B1120] bg-white p-6"
                >
                  <div className="text-[13px] font-extrabold text-[#2563EB]">
                    {card.index}
                  </div>
                  <h3 className="mt-1.5 text-[18px] font-extrabold text-[#0B1120]">
                    {card.title}
                  </h3>
                  <ul className="mt-3.5 space-y-2">
                    {card.bullets.map((b) => (
                      <li
                        key={b}
                        className="flex items-start gap-2.5 text-[14.5px] font-medium text-[#334155]"
                      >
                        <span className="text-[#334155]" aria-hidden="true">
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
