"use client";

import React, { useEffect, useState } from "react";
import {
  ArrowLeft,
  Check,
  CheckCircle2,
  Copy,
  ExternalLink,
  Sparkles,
  Wand2,
} from "lucide-react";
import { AuthentinMark } from "@/components/AuthentinLogo";
import { downloadVerifiedPdfReport } from "@/components/ExportReport";
import type { AuditReport, ReplacementSuggestion } from "@/types/audit";

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000";

interface EvidenceInspectorProps {
  report: AuditReport;
  selectedSpanId: string | null;
  onSelectSpan: (id: string | null) => void;
  resolvedIds: Set<string>;
  onMarkFixed: (id: string) => void;
  excludedSources: Set<string>;
  onToggleExcludeSource: (sourceKey: string) => void;
  replacedRefs: Record<string, ReplacementSuggestion>;
  onReplaceGhost: (refId: string, suggestion: ReplacementSuggestion) => void;
  onJumpToSection?: (sectionName: string) => void;
}

export default function EvidenceInspector({
  report,
  selectedSpanId,
  onSelectSpan,
  resolvedIds,
  onMarkFixed,
  excludedSources,
  onToggleExcludeSource,
  replacedRefs,
  onReplaceGhost,
  onJumpToSection,
}: EvidenceInspectorProps) {
  const [viewMode, setViewMode] = useState<
    "overview" | "evidence" | "drift" | "citations" | "formatting"
  >("overview");
  const [formattedRefs, setFormattedRefs] = useState<
    Record<string, { text: string; cached: boolean }>
  >({});
  const [formattingId, setFormattingId] = useState<string | null>(null);
  const [formatError, setFormatError] = useState<string | null>(null);
  const [copiedRefKey, setCopiedRefKey] = useState<string | null>(null);

  useEffect(() => {
    if (selectedSpanId) {
      setViewMode("evidence");
    }
  }, [selectedSpanId]);

  const handleCopyRef = async (key: string, text: string) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedRefKey(key);
      setTimeout(() => {
        setCopiedRefKey((prev) => (prev === key ? null : prev));
      }, 1800);
    } catch {
      // Fallback for restricted clipboard contexts
    }
  };

  const totalProseWords = Math.max(
    1,
    report.sections
      .filter((s) => !["references", "preamble"].includes(s.name.toLowerCase()))
      .reduce(
        (acc, s) =>
          acc +
          (s.masked_text || s.text)
            .replace(/\[MASKED_(?:EQ|TOKEN|QUOTE)\]/g, "")
            .split(/\s+/)
            .filter(Boolean).length,
        0
      ) || report.total_words
  );

  const activePlagWords = report.plagiarism_matches
    .filter(
      (m) =>
        !resolvedIds.has(m.id) &&
        !excludedSources.has((m.source_doi || m.source_title).toLowerCase())
    )
    .reduce(
      (acc, m) =>
        acc +
        m.span_text
          .replace(/\[MASKED_(?:EQ|TOKEN|QUOTE)\]/g, "")
          .split(/\s+/)
          .filter(Boolean).length,
      0
    );

  const computedOriginality =
    report.originality_score === null || report.originality_score === undefined
      ? null
      : Math.max(
          0,
          Math.min(100, Math.round((1 - activePlagWords / totalProseWords) * 1000) / 10)
        );
  const plagPct =
    computedOriginality !== null
      ? Math.max(0, Math.round((100 - computedOriginality) * 10) / 10)
      : null;

  const activeMatches = report.plagiarism_matches.filter(
    (m) =>
      !resolvedIds.has(m.id) &&
      !excludedSources.has((m.source_doi || m.source_title).toLowerCase())
  );

  const groupedSources = Object.values(
    report.plagiarism_matches.reduce<
      Record<
        string,
        {
          key: string;
          title: string;
          spans: number;
          words: number;
          selfMatch: boolean;
          firstSpanId: string;
        }
      >
    >((acc, m) => {
      const key = (m.source_doi || m.source_title).toLowerCase();
      const w = m.span_text
        .replace(/\[MASKED_(?:EQ|TOKEN|QUOTE)\]/g, "")
        .split(/\s+/)
        .filter(Boolean).length;
      if (!acc[key]) {
        acc[key] = {
          key,
          title: m.source_title,
          spans: 0,
          words: 0,
          selfMatch: Boolean(m.possible_self_match),
          firstSpanId: m.id,
        };
      }
      acc[key].spans += 1;
      acc[key].words += w;
      return acc;
    }, {})
  ).sort((a, b) => b.words - a.words);

  const selectedMatch =
    report.plagiarism_matches.find((m) => m.id === selectedSpanId) ||
    report.plagiarism_matches[0] ||
    null;

  const aiScore = report.ai_stylometry.ai_risk_score;
  const aiPct = aiScore !== null && aiScore !== undefined ? Math.round(aiScore) : null;
  const driftedSections = report.ai_stylometry.section_metrics.filter((s) => s.flagged_drift);
  const driftedCount = driftedSections.length;

  const scholarlyRefs = report.references.filter(
    (r) => (r.source_category || "scholarly") === "scholarly"
  );
  const checkedScholarly = scholarlyRefs.filter(
    (r) => r.status !== "unverified_rate_limited" && r.status !== "unverified_timeout"
  ).length;
  const verifiedScholarly = scholarlyRefs.filter((r) => r.status === "verified").length;
  const citTotal = checkedScholarly || scholarlyRefs.length;
  const citNeedAttn = Math.max(0, citTotal - verifiedScholarly);

  const layoutIssuesCount = (report.layout_issues ?? []).length;
  const layoutLabel = report.two_column_detected ? "2-Col" : "1-Col";

  const handleAutoFormat = async (rawRef: string, refId: string) => {
    setFormattingId(refId);
    setFormatError(null);
    const targetStyle = report.detected_style === "IEEE" ? "ieee" : "apa7";
    try {
      const res = await fetch(`${API_BASE}/api/format-citation`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ raw_reference: rawRef, target_style: targetStyle }),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        setFormatError(err.detail || `Formatting request failed (${res.status})`);
        return;
      }
      const data = await res.json();
      setFormattedRefs((prev) => ({
        ...prev,
        [refId]: { text: data.formatted, cached: data.cached },
      }));
    } catch {
      setFormatError("Could not format reference cleanly right now.");
    } finally {
      setFormattingId(null);
    }
  };

  // Ring geometry for top smoked-obsidian header
  const ringR = 28;
  const ringCirc = 2 * Math.PI * ringR;
  const ringOffset = ringCirc * (1 - (computedOriginality ?? 100) / 100);

  const ringColor =
    computedOriginality === null || computedOriginality >= 95
      ? "#10B981"
      : computedOriginality >= 80
      ? "#F59E0B"
      : "#EF4444";

  const isHealthyVerdict =
    computedOriginality === null || (computedOriginality >= 95 && citNeedAttn === 0);

  const heroTitle =
    computedOriginality === null
      ? "Audit Completed"
      : computedOriginality >= 95
      ? "Originality Verified"
      : "Originality Review Needed";

  const heroSummary = `${plagPct !== null ? `${plagPct}% plagiarism` : "Originality checked"} · ${verifiedScholarly}/${citTotal} references verified`;

  const aiSubtitle =
    aiPct === null
      ? "Writing style checked"
      : aiPct < 20 && driftedCount === 0
      ? "Consistent voice"
      : driftedCount > 0
      ? `Mixed in ${driftedCount} ${driftedCount === 1 ? "section" : "sections"}`
      : aiPct >= 65
      ? "High AI likelihood"
      : "Mixed writing signals";

  const plagAccent: "emerald" | "amber" | "crimson" =
    plagPct === null || plagPct < 5 ? "emerald" : "crimson";
  const plagStatusWord = plagAccent === "emerald" ? "Safe" : "Alert";

  const aiAccent: "emerald" | "amber" | "crimson" =
    aiPct === null || (aiPct < 20 && driftedCount === 0)
      ? "emerald"
      : aiPct >= 65
      ? "crimson"
      : "amber";
  const aiStatusWord =
    aiAccent === "emerald"
      ? "Safe"
      : aiAccent === "crimson"
      ? "Alert"
      : "Mixed";

  const refAccent: "cobalt" | "crimson" = citNeedAttn === 0 ? "cobalt" : "crimson";
  const refStatusWord = refAccent === "cobalt" ? "Valid" : "Check";

  const fmtAccent: "emerald" | "amber" = layoutIssuesCount === 0 ? "emerald" : "amber";
  const fmtStatusWord = fmtAccent === "emerald" ? "Clean" : "Check";

  type PlateSpec = {
    id: "evidence" | "drift" | "citations" | "formatting";
    title: string;
    statusWord: string;
    value: string;
    subtitle: string;
    accent: "emerald" | "amber" | "crimson" | "cobalt";
  };

  const ceramicPlates: PlateSpec[] = [
    {
      id: "evidence",
      title: "Plagiarism",
      statusWord: plagStatusWord,
      value: plagPct !== null ? `${plagPct}%` : "N/A",
      subtitle:
        activeMatches.length === 0
          ? "No copied text"
          : `${activeMatches.length} matched ${activeMatches.length === 1 ? "span" : "spans"}`,
      accent: plagAccent,
    },
    {
      id: "drift",
      title: "AI Detection",
      statusWord: aiStatusWord,
      value: aiPct !== null ? `${aiPct}%` : "N/A",
      subtitle: aiSubtitle,
      accent: aiAccent,
    },
    {
      id: "citations",
      title: "Referencing",
      statusWord: refStatusWord,
      value: citTotal > 0 ? `${verifiedScholarly}/${citTotal}` : "0/0",
      subtitle:
        citTotal === 0
          ? `${report.detected_style} · None`
          : citNeedAttn === 0
          ? `${report.detected_style} · Verified`
          : `${citNeedAttn} need review`,
      accent: refAccent,
    },
    {
      id: "formatting",
      title: "Formatting",
      statusWord: fmtStatusWord,
      value: layoutIssuesCount === 0 ? "Clean" : `${layoutIssuesCount} ${layoutIssuesCount === 1 ? "Issue" : "Issues"}`,
      subtitle: `${layoutLabel} · ${layoutIssuesCount} ${layoutIssuesCount === 1 ? "error" : "errors"}`,
      accent: fmtAccent,
    },
  ];

  const accentStyles = {
    emerald: {
      slit: "bg-[#10B981]",
      status: "text-[#047857]",
      value: "text-[#047857]",
      glow: "radial-gradient(circle at 100% 100%, rgba(16,185,129,0.22), transparent 68%)",
    },
    amber: {
      slit: "bg-[#F59E0B]",
      status: "text-[#B45309]",
      value: "text-[#B45309]",
      glow: "radial-gradient(circle at 100% 100%, rgba(245,158,11,0.24), transparent 68%)",
    },
    crimson: {
      slit: "bg-[#EF4444]",
      status: "text-[#DC2626]",
      value: "text-[#B91C1C]",
      glow: "radial-gradient(circle at 100% 100%, rgba(239,68,68,0.22), transparent 68%)",
    },
    cobalt: {
      slit: "bg-[#2563EB]",
      status: "text-[#1D4ED8]",
      value: "text-[#1D4ED8]",
      glow: "radial-gradient(circle at 100% 100%, rgba(37,99,235,0.22), transparent 68%)",
    },
  };

  // Inline sections to review for mobile Audit Summary tab
  const reviewItems: { key: string; title: string; reason: string; section: string }[] = [];
  for (const m of activeMatches) {
    reviewItems.push({
      key: `m-${m.id}`,
      title: m.section,
      reason: "Matched passage",
      section: m.section,
    });
  }
  for (const s of driftedSections) {
    reviewItems.push({
      key: `d-${s.section}`,
      title: s.section,
      reason: "Mixed writing style",
      section: s.section,
    });
  }
  for (const c of report.citation_issues) {
    if (c.issue_type === "ghost" || c.issue_type === "mismatch" || c.issue_type === "orphan_in_text") {
      reviewItems.push({
        key: `c-${c.ref_id || c.citation_marker}-${c.section}`,
        title: c.citation_marker || c.section,
        reason: "Citation check",
        section: c.section || "References",
      });
    }
  }

  const viewTitle: Record<Exclude<typeof viewMode, "overview">, string> = {
    evidence: `Plagiarism (${report.plagiarism_matches.length})`,
    drift: "Writing Style Summary",
    citations: `Referencing (${report.references.length})`,
    formatting: `Formatting (${layoutIssuesCount})`,
  };

  return (
    <div className="flex h-full flex-col bg-[#F8FAFC] font-jakarta">
      {viewMode === "overview" ? (
        <div className="flex flex-1 flex-col">
          {/* A) Smoked-Obsidian Verdict Header */}
          <div className="border-t border-white/15 bg-[#0B1120] px-5 py-5 text-white">
            <div className="flex items-center gap-4">
              <div className="relative h-16 w-16 shrink-0">
                <svg viewBox="0 0 68 68" className="h-16 w-16 -rotate-90">
                  <circle
                    cx="34"
                    cy="34"
                    r={ringR}
                    fill="none"
                    stroke="rgba(255,255,255,0.20)"
                    strokeWidth="6"
                  />
                  <circle
                    cx="34"
                    cy="34"
                    r={ringR}
                    fill="none"
                    stroke={ringColor}
                    strokeWidth="6"
                    strokeLinecap="round"
                    strokeDasharray={ringCirc}
                    strokeDashoffset={ringOffset}
                  />
                </svg>
                <div className="absolute inset-0 flex items-center justify-center text-[15px] font-extrabold tracking-tight text-white">
                  {computedOriginality !== null ? `${Math.round(computedOriginality)}%` : "—"}
                </div>
              </div>
              <div className="min-w-0">
                <h2 className="text-[17px] font-extrabold tracking-tight text-white">
                  {heroTitle}
                </h2>
                <p className="mt-1 text-[13px] font-semibold text-white">
                  {heroSummary}
                </p>
              </div>
            </div>
          </div>

          {/* B) Recessed 3D Tray with 4 Collision-Proof 3-Tier Ceramic Plates */}
          <div className="mx-4 my-4 grid grid-cols-2 gap-3.5 rounded-2xl bg-[#E9EEF5] p-3.5 shadow-[inset_0_2px_6px_rgba(15,23,42,0.10)]">
            {ceramicPlates.map((plate) => {
              const sty = accentStyles[plate.accent];
              return (
                <button
                  key={plate.id}
                  type="button"
                  onClick={() => setViewMode(plate.id)}
                  className="relative cursor-pointer overflow-hidden rounded-xl border border-white/90 border-b-[4px] border-b-[#CBD5E1] bg-white p-3.5 text-left shadow-[0_6px_14px_-4px_rgba(15,23,42,0.10),inset_0_1px_0_rgba(255,255,255,0.95)] transition-transform active:translate-y-[2px]"
                >
                  {/* 3px top inlaid light-slit channel */}
                  <span
                    className={`absolute left-0 right-0 top-0 h-[3px] ${sty.slit}`}
                    aria-hidden="true"
                  />
                  {/* Subtle radial internal corner backlight */}
                  <span
                    className="pointer-events-none absolute inset-0"
                    style={{ background: sty.glow }}
                    aria-hidden="true"
                  />
                  <div className="relative">
                    {/* Row 1: Full-width Category Title */}
                    <div className="whitespace-nowrap text-[13px] font-bold text-[#0B1120]">
                      {plate.title}
                    </div>
                    {/* Row 2: Score Left + Single Short Uppercase Status Word Right */}
                    <div className="mt-2 flex items-baseline justify-between gap-2">
                      <span
                        className={`text-[22px] font-extrabold leading-tight tracking-tight ${sty.value}`}
                      >
                        {plate.value}
                      </span>
                      <span
                        className={`whitespace-nowrap text-[11px] font-extrabold uppercase tracking-wider ${sty.status}`}
                      >
                        {plate.statusWord}
                      </span>
                    </div>
                    {/* Row 3: Crisp 1-line Subtitle */}
                    <div className="mt-1.5 text-[12px] font-semibold text-[#334155]">
                      {plate.subtitle}
                    </div>
                  </div>
                </button>
              );
            })}
          </div>

          {/* Mobile-only inline SECTIONS TO REVIEW jump rows */}
          {reviewItems.length > 0 && (
            <div className="mx-4 mb-4 rounded-xl border border-[#E5E7EB] bg-white p-4 lg:hidden">
              <div className="text-[11.5px] font-extrabold uppercase tracking-wider text-[#0B1120]">
                Sections to Review ({reviewItems.length})
              </div>
              <div className="mt-2.5 divide-y divide-[#F1F5F9]">
                {reviewItems.slice(0, 6).map((item) => (
                  <div
                    key={item.key}
                    className="flex items-center justify-between gap-2 py-2.5 first:pt-0 last:pb-0"
                  >
                    <div className="min-w-0">
                      <div className="truncate text-[13px] font-bold text-[#0B1120]">
                        {item.title}
                      </div>
                      <div className="text-[12px] font-semibold text-[#334155]">
                        {item.reason}
                      </div>
                    </div>
                    <button
                      type="button"
                      onClick={() => onJumpToSection?.(item.section)}
                      className="shrink-0 text-[12.5px] font-bold text-[#2563EB]"
                    >
                      Jump &rarr;
                    </button>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* D) Pinned Bottom Hook: Export Verified PDF Report (Desktop) */}
          <div className="mt-auto hidden border-t border-[#E5E7EB] bg-[#F8FAFF] p-4 lg:block">
            <div className="mb-3 flex items-center gap-3">
              {/* Mini visual Authentin PDF certificate thumbnail */}
              <div className="flex h-12 w-10 shrink-0 flex-col items-center justify-between rounded-md border border-[#CBD5E1] bg-white p-1.5 shadow-[0_4px_10px_rgba(15,23,42,0.12)]">
                <AuthentinMark className="h-4 w-4 shrink-0" />
                <div className="w-full space-y-1">
                  <div className="h-[2px] w-full rounded bg-[#0B1120]" />
                  <div className="h-[2px] w-3/4 rounded bg-[#94A3B8]" />
                </div>
              </div>
              <div className="min-w-0">
                <div className="text-[13.5px] font-extrabold text-[#0B1120]">
                  {isHealthyVerdict ? "Ready for Journal Submission" : "Audit Report Ready for Review"}
                </div>
                <div className="text-[12px] font-semibold text-[#334155]">
                  Download your aligned, cited 6-part Authentin PDF report
                </div>
              </div>
            </div>
            <button
              type="button"
              onClick={() => downloadVerifiedPdfReport(report)}
              className="w-full rounded-xl bg-[#2563EB] px-4 py-2.5 text-[13.5px] font-bold text-white shadow-sm transition hover:bg-[#1D4ED8]"
            >
              Export Verified PDF Report &rarr;
            </button>
          </div>
        </div>
      ) : (
        /* C) Plain-English Drill-Down Views */
        <div className="flex flex-1 flex-col bg-white">
          <div className="flex items-center justify-between border-b border-[#E5E7EB] bg-[#F8FAFC] px-4 py-3">
            <button
              type="button"
              onClick={() => setViewMode("overview")}
              className="inline-flex items-center gap-1.5 text-[13px] font-bold text-[#0B1120] transition hover:text-[#2563EB]"
            >
              <ArrowLeft className="h-4 w-4" />
              Back to Summary
            </button>
            <span className="text-[12.5px] font-extrabold text-[#0B1120]">
              {viewTitle[viewMode]}
            </span>
          </div>

          <div className="flex-1 overflow-y-auto p-4">
            {viewMode === "evidence" && (
              <div className="space-y-4">
                {groupedSources.length > 0 && (
                  <div className="rounded-xl border border-[#E5E7EB] bg-[#F8FAFC] p-3">
                    <div className="mb-2 text-[11.5px] font-extrabold uppercase tracking-wider text-[#0B1120]">
                      Matched Sources ({groupedSources.length})
                    </div>
                    <div className="space-y-1.5">
                      {groupedSources.map((src, idx) => {
                        const isExcl = excludedSources.has(src.key);
                        const pct = Math.min(100, Math.round((src.words / totalProseWords) * 1000) / 10);
                        return (
                          <div
                            key={src.key}
                            className="flex items-center justify-between gap-2 rounded-lg border border-[#E5E7EB] bg-white px-2.5 py-2 text-xs"
                          >
                            <button
                              type="button"
                              onClick={() => onSelectSpan(src.firstSpanId)}
                              className="min-w-0 flex-1 text-left"
                            >
                              <div className="truncate font-bold text-[#0B1120] hover:text-[#2563EB]">
                                {idx + 1}. {src.title}
                              </div>
                              {src.selfMatch && (
                                <span className="inline-block text-[11px] font-bold text-[#1D4ED8]">
                                  Possible Self-Match
                                </span>
                              )}
                            </button>
                            <div className="flex shrink-0 items-center gap-2">
                              <span className="text-[11.5px] font-bold text-[#334155]">
                                {pct}% ({src.spans})
                              </span>
                              <button
                                type="button"
                                onClick={() => onToggleExcludeSource(src.key)}
                                className={`rounded border px-2 py-0.5 text-[11px] font-bold transition ${
                                  isExcl
                                    ? "border-[#2563EB] bg-[#EFF6FF] text-[#1D4ED8]"
                                    : "border-[#CBD5E1] bg-white text-[#0B1120]"
                                }`}
                              >
                                {isExcl ? "Include" : "Exclude"}
                              </button>
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  </div>
                )}

                {selectedMatch ? (
                  <div className="rounded-xl border border-[#E5E7EB] bg-white p-4">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="rounded-md bg-[#F1F5F9] px-2 py-0.5 text-[11px] font-bold uppercase text-[#0B1120]">
                        {selectedMatch.match_type}
                      </span>
                      <span className="text-[12px] font-bold text-[#334155]">
                        {selectedMatch.section}
                      </span>
                    </div>

                    <div className="mt-3 rounded-lg border border-[#E5E7EB] bg-[#F8FAFC] p-3">
                      <div className="text-[11px] font-extrabold uppercase tracking-wider text-[#334155]">
                        Manuscript Passage
                      </div>
                      <p className="mt-1 text-[13px] font-medium leading-relaxed text-[#111827]">
                        &ldquo;{selectedMatch.span_text}&rdquo;
                      </p>
                    </div>

                    <div className="mt-3 rounded-lg border border-[#DCE3EE] bg-[#EFF6FF] p-3">
                      <div className="flex items-start justify-between gap-2">
                        <div>
                          <div className="text-[11px] font-extrabold uppercase tracking-wider text-[#1D4ED8]">
                            Matched Source
                          </div>
                          <p className="mt-0.5 text-[13px] font-bold text-[#0B1120]">
                            {selectedMatch.source_title}
                          </p>
                          <p className="mt-0.5 text-[12px] font-semibold text-[#334155]">
                            {selectedMatch.source_authors.join(", ")}{" "}
                            {selectedMatch.source_year ? `(${selectedMatch.source_year})` : ""}
                          </p>
                        </div>
                        {selectedMatch.source_url && (
                          <a
                            href={selectedMatch.source_url}
                            target="_blank"
                            rel="noreferrer"
                            className="inline-flex shrink-0 items-center gap-1 rounded-md border border-[#CBD5E1] bg-white px-2 py-1 text-[11px] font-bold text-[#1D4ED8]"
                          >
                            Source <ExternalLink className="h-3 w-3" />
                          </a>
                        )}
                      </div>
                      {(selectedMatch.remediation_suggestion || selectedMatch.source_doi) && (
                        <p className="mt-2 text-[12.5px] font-medium leading-relaxed text-[#1E293B]">
                          {selectedMatch.remediation_suggestion || `DOI: ${selectedMatch.source_doi}`}
                        </p>
                      )}
                    </div>

                    {!resolvedIds.has(selectedMatch.id) && (
                      <button
                        type="button"
                        onClick={() => onMarkFixed(selectedMatch.id)}
                        className="mt-3 inline-flex w-full items-center justify-center gap-1.5 rounded-lg bg-[#047857] px-3 py-2 text-xs font-bold text-white transition hover:bg-[#065F46]"
                      >
                        <CheckCircle2 className="h-4 w-4" />
                        Mark Passage Resolved
                      </button>
                    )}
                  </div>
                ) : (
                  <div className="rounded-xl border border-emerald-200 bg-emerald-50 p-4 text-[13.5px] font-bold text-[#047857]">
                    No plagiarized passages detected across unmasked body prose.
                  </div>
                )}

                {report.plagiarism_matches.length > 1 && (
                  <div className="space-y-1.5">
                    <div className="text-[11.5px] font-extrabold uppercase tracking-wider text-[#0B1120]">
                      All Flagged Passages ({report.plagiarism_matches.length})
                    </div>
                    {report.plagiarism_matches.map((m) => (
                      <button
                        key={m.id}
                        type="button"
                        onClick={() => onSelectSpan(m.id)}
                        className={`flex w-full items-center justify-between rounded-lg border px-3 py-2 text-left text-xs transition ${
                          selectedMatch?.id === m.id
                            ? "border-[#2563EB] bg-[#EFF6FF]"
                            : "border-[#E5E7EB] bg-white hover:bg-[#F8FAFC]"
                        }`}
                      >
                        <span className="truncate pr-2 font-bold text-[#0B1120]">
                          {m.section}: {m.span_text.slice(0, 48)}...
                        </span>
                        <span className="shrink-0 font-bold text-[#1D4ED8]">
                          {Math.round(m.semantic_score * 100)}%
                        </span>
                      </button>
                    ))}
                  </div>
                )}
              </div>
            )}

            {viewMode === "drift" && (
              <div className="space-y-4">
                <div className="rounded-xl border border-[#E5E7EB] bg-[#F8FAFC] p-4">
                  <div className="flex items-center justify-between">
                    <span className="text-[13px] font-extrabold text-[#0B1120]">
                      Writing Style Summary
                    </span>
                    <span className="text-[13px] font-extrabold text-[#0B1120]">
                      {aiPct !== null ? `${aiPct}%` : "N/A"} &middot; {aiSubtitle}
                    </span>
                  </div>
                  <p className="mt-2 text-[13px] font-semibold leading-relaxed text-[#334155]">
                    {driftedCount > 0
                      ? `${driftedCount} ${driftedCount === 1 ? "section shows" : "sections show"} a noticeable shift in phrasing compared to the rest of your manuscript. Review those sections below.`
                      : "Your manuscript maintains a consistent human academic voice across all analyzed sections."}
                  </p>
                </div>

                <div className="space-y-2">
                  <div className="text-[11.5px] font-extrabold uppercase tracking-wider text-[#0B1120]">
                    Sections Analyzed ({report.ai_stylometry.section_metrics.length})
                  </div>
                  {report.ai_stylometry.section_metrics.map((sec, idx) => {
                    const plainLabel = sec.flagged_drift
                      ? "Needs review"
                      : aiPct !== null && aiPct >= 20
                      ? "Mixed style"
                      : "Human-Written";
                    const badgeCls =
                      plainLabel === "Human-Written"
                        ? "bg-emerald-100 text-[#047857]"
                        : "bg-amber-100 text-[#B45309]";

                    return (
                      <button
                        key={`${sec.section}-${idx}`}
                        type="button"
                        onClick={() => onJumpToSection?.(sec.section)}
                        className="flex w-full items-center justify-between rounded-xl border border-[#E5E7EB] bg-white px-3.5 py-3 text-left transition hover:border-[#2563EB]"
                      >
                        <div className="min-w-0 pr-3">
                          <div className="truncate text-[13px] font-bold text-[#0B1120]">
                            {sec.section}
                          </div>
                          <div className="text-[12px] font-semibold text-[#334155]">
                            {sec.word_count} words
                          </div>
                        </div>
                        <span
                          className={`shrink-0 rounded-md px-2.5 py-1 text-[11.5px] font-bold ${badgeCls}`}
                        >
                          {plainLabel}
                        </span>
                      </button>
                    );
                  })}
                </div>
              </div>
            )}

            {viewMode === "citations" && (
              <div className="space-y-4">
                <div className="rounded-xl border border-[#E5E7EB] bg-[#F8FAFC] p-3 text-[13px] font-bold text-[#0B1120]">
                  Detected Style: {report.detected_style} &middot; {verifiedScholarly}/
                  {citTotal} Scholarly References Verified
                </div>

                {formatError && (
                  <div className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs font-bold text-[#B91C1C]">
                    {formatError}
                  </div>
                )}

                {report.references.map((ref) => {
                  const replaced = replacedRefs[ref.ref_id];
                  const isVerified = ref.status === "verified" || Boolean(replaced);
                  const badgeLabel = isVerified
                    ? ref.doi
                      ? "DOI Verified"
                      : "Scholarly Record Verified"
                    : ref.status === "unverified_rate_limited" ||
                      ref.status === "unverified_timeout"
                    ? "Check Pending"
                    : "Needs Review";
                  const badgeCls = isVerified
                    ? "bg-emerald-100 text-[#047857]"
                    : "bg-amber-100 text-[#B45309]";

                  return (
                    <div
                      key={ref.ref_id}
                      className="rounded-xl border border-[#E5E7EB] bg-white p-3.5"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span
                          className={`rounded-md px-2 py-0.5 text-[11px] font-bold ${badgeCls}`}
                        >
                          {badgeLabel}
                        </span>
                        {ref.doi && (
                          <span className="text-[11.5px] font-bold text-[#1D4ED8]">
                            DOI: {ref.doi}
                          </span>
                        )}
                      </div>
                      <p className="mt-2 text-[12.5px] font-medium leading-relaxed text-[#111827]">
                        {ref.raw_text}
                      </p>

                      {ref.status === "ghost" && !replaced && ref.replacement_suggestions.length > 0 && (
                        <div className="mt-2.5 space-y-1.5 rounded-lg border border-[#DCE3EE] bg-[#EFF6FF] p-2.5">
                          <div className="flex items-center gap-1 text-[11px] font-extrabold text-[#1D4ED8]">
                            <Sparkles className="h-3.5 w-3.5" />
                            Suggested Verified Source
                          </div>
                          {ref.replacement_suggestions.slice(0, 1).map((sug, sIdx) => (
                            <div key={sIdx} className="text-xs">
                              <div className="font-bold text-[#0B1120]">{sug.title}</div>
                              {sug.doi && (
                                <button
                                  type="button"
                                  onClick={() => onReplaceGhost(ref.ref_id, sug)}
                                  className="mt-1.5 rounded bg-[#2563EB] px-2.5 py-1 text-[11px] font-bold text-white"
                                >
                                  Apply DOI ({sug.doi})
                                </button>
                              )}
                            </div>
                          ))}
                        </div>
                      )}

                      <div className="mt-2.5 flex items-center gap-2">
                        <button
                          type="button"
                          onClick={() => handleAutoFormat(ref.raw_text, ref.ref_id)}
                          disabled={formattingId === ref.ref_id}
                          className="inline-flex items-center gap-1 rounded-md border border-[#CBD5E1] bg-white px-2.5 py-1 text-[11px] font-bold text-[#0B1120] hover:bg-[#F8FAFC]"
                        >
                          <Wand2 className="h-3 w-3 text-[#2563EB]" />
                          {formattingId === ref.ref_id
                            ? "Formatting..."
                            : `Format ${report.detected_style}`}
                        </button>
                        {formattedRefs[ref.ref_id] && (
                          <button
                            type="button"
                            onClick={() =>
                              handleCopyRef(ref.ref_id, formattedRefs[ref.ref_id].text)
                            }
                            className="inline-flex items-center gap-1 rounded-md border border-[#CBD5E1] bg-white px-2 py-1 text-[11px] font-bold text-[#0B1120]"
                          >
                            {copiedRefKey === ref.ref_id ? (
                              <>
                                <Check className="h-3 w-3 text-[#047857]" /> Copied
                              </>
                            ) : (
                              <>
                                <Copy className="h-3 w-3" /> Copy
                              </>
                            )}
                          </button>
                        )}
                      </div>
                      {formattedRefs[ref.ref_id] && (
                        <div className="mt-2 rounded-lg border border-emerald-200 bg-emerald-50 p-2.5 text-[12px] font-semibold text-[#0B1120]">
                          {formattedRefs[ref.ref_id].text}
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            )}

            {viewMode === "formatting" && (
              <div className="space-y-4">
                <div className="rounded-xl border border-[#E5E7EB] bg-[#F8FAFC] p-3.5">
                  <div className="text-[13px] font-extrabold text-[#0B1120]">
                    Structure &amp; Element Masking
                  </div>
                  <p className="mt-1 text-[12.5px] font-semibold text-[#334155]">
                    {report.structure_summary
                      ? `${report.structure_summary.prose_sections} prose sections · ${report.structure_summary.tables_masked} tables · ${report.structure_summary.figures_masked} figures · ${report.structure_summary.equations_masked} equations masked`
                      : `${report.sections.length} sections parsed · ${layoutLabel} layout`}
                  </p>
                </div>

                {layoutIssuesCount === 0 ? (
                  <div className="rounded-xl border border-emerald-200 bg-emerald-50 p-4 text-[13.5px] font-bold text-[#047857]">
                    Clean layout — 0 formatting errors detected.
                  </div>
                ) : (
                  (report.layout_issues ?? []).map((issue, idx) => (
                    <div
                      key={`${issue.title}-${idx}`}
                      className="rounded-xl border border-[#E5E7EB] bg-white p-3.5"
                    >
                      <div className="text-[13px] font-extrabold text-[#0B1120]">
                        {issue.title}
                      </div>
                      <p className="mt-1 text-[12.5px] font-medium text-[#334155]">
                        {issue.detail}
                      </p>
                      <p className="mt-1.5 text-[12px] font-bold text-[#1D4ED8]">
                        Fix: {issue.fix}
                      </p>
                    </div>
                  ))
                )}
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
