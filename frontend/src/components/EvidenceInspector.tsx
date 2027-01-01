"use client";

import React, { useEffect, useState } from "react";
import {
  Chart as ChartJS,
  BarController,
  BarElement,
  LineController,
  LineElement,
  PointElement,
  CategoryScale,
  LinearScale,
  Tooltip,
  Legend,
} from "chart.js";
import { Chart } from "react-chartjs-2";
import {
  AlertCircle,
  ArrowLeft,
  Check,
  CheckCircle2,
  ChevronRight,
  Copy,
  ExternalLink,
  Sparkles,
  Wand2,
} from "lucide-react";
import type { AuditReport, ReplacementSuggestion } from "@/types/audit";

ChartJS.register(
  BarController,
  BarElement,
  LineController,
  LineElement,
  PointElement,
  CategoryScale,
  LinearScale,
  Tooltip,
  Legend
);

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
  const [viewMode, setViewMode] = useState<"overview" | "evidence" | "drift" | "citations" | "formatting">("overview");
  const [showAllAttention, setShowAllAttention] = useState(false);
  const [formattedRefs, setFormattedRefs] = useState<Record<string, { text: string; cached: boolean }>>({});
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
          acc + (s.masked_text || s.text).replace(/\[MASKED_(?:EQ|TOKEN|QUOTE)\]/g, "").split(/\s+/).filter(Boolean).length,
        0
      ) || report.total_words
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
      const w = m.span_text.replace(/\[MASKED_(?:EQ|TOKEN|QUOTE)\]/g, "").split(/\s+/).filter(Boolean).length;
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
      if (m.possible_self_match) acc[key].selfMatch = true;
      return acc;
    }, {})
  ).sort((a, b) => b.words - a.words);

  const selectedMatch =
    report.plagiarism_matches.find((m) => m.id === selectedSpanId) ||
    report.plagiarism_matches[0] ||
    null;

  const ghostRefs = report.references.filter(
    (r) => r.status === "ghost" && !replacedRefs[r.ref_id]
  );

  const handleAutoFormat = async (refId: string, doi: string) => {
    setFormattingId(refId);
    setFormatError(null);
    try {
      const styleParam = report.citation_style === "apa7" ? "apa" : "ieee";
      const res = await fetch(`${API_BASE}/api/format-citation`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ doi, style: styleParam }),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || `Failed (${res.status})`);
      }
      const data = await res.json();
      setFormattedRefs((prev) => ({
        ...prev,
        [refId]: { text: data.formatted, cached: Boolean(data.cached) },
      }));
    } catch (e: unknown) {
      setFormatError(e instanceof Error ? e.message : "Auto-format failed");
    } finally {
      setFormattingId(null);
    }
  };

  const sectionMetrics = report.ai_stylometry.section_metrics;
  const chartData = {
    labels: sectionMetrics.map((s) => s.section),
    datasets: [
      {
        type: "bar" as const,
        label: "Token Perplexity",
        data: sectionMetrics.map((s) => s.perplexity),
        backgroundColor: sectionMetrics.map((s) =>
          s.flagged_drift ? "rgba(124, 58, 237, 0.75)" : "rgba(29, 78, 216, 0.65)"
        ),
        borderRadius: 6,
        barPercentage: 0.55,
        categoryPercentage: 0.7,
        yAxisID: "y",
      },
      {
        type: "line" as const,
        label: "Burstiness (SD)",
        data: sectionMetrics.map((s) => s.burstiness),
        borderColor: "#D97706",
        backgroundColor: "#D97706",
        borderWidth: 2,
        tension: 0.25,
        pointRadius: 4,
        yAxisID: "y1",
      },
    ],
  };

  const chartOptions = {
    responsive: true,
    maintainAspectRatio: false,
    interaction: { mode: "index" as const, intersect: false },
    plugins: {
      legend: { position: "top" as const, labels: { boxWidth: 12, font: { size: 11 } } },
    },
    scales: {
      x: {
        type: "category" as const,
        offset: true,
        ticks: { autoSkip: false, maxRotation: 25, font: { size: 10 } },
        grid: { display: false },
      },
      y: {
        type: "linear" as const,
        position: "left" as const,
        title: { display: true, text: "Perplexity", font: { size: 11 } },
      },
      y1: {
        type: "linear" as const,
        position: "right" as const,
        grid: { drawOnChartArea: false },
        title: { display: true, text: "Burstiness", font: { size: 11 } },
      },
    },
  };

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
      : Math.max(0, Math.min(100, Math.round((1 - activePlagWords / totalProseWords) * 1000) / 10));

  const aiScore = report.ai_stylometry.ai_risk_score;
  const aiBand =
    aiScore === null || aiScore === undefined
      ? null
      : aiScore >= 65
      ? "High"
      : aiScore >= 20 || report.ai_stylometry.drift_detected
      ? "Mixed"
      : "Consistent";

  const scholarlyRefs = report.references.filter((r) => (r.source_category || "scholarly") === "scholarly");
  const checkedScholarly = scholarlyRefs.filter(
    (r) => r.status !== "unverified_rate_limited" && r.status !== "unverified_timeout"
  ).length;
  const verifiedScholarly = scholarlyRefs.filter((r) => r.status === "verified").length;

  const overviewRows: {
    id: "evidence" | "drift" | "citations" | "formatting";
    label: string;
    value: string;
    tone: "emerald" | "amber" | "red" | "purple" | "neutral";
  }[] = [
    {
      id: "evidence",
      label: "Originality",
      value:
        computedOriginality !== null
          ? `${computedOriginality}%`
          : report.total_words < 50
          ? "Needs 50+ Words"
          : "Scan Incomplete",
      tone:
        computedOriginality === null
          ? "neutral"
          : computedOriginality >= 85
          ? "emerald"
          : computedOriginality >= 65
          ? "amber"
          : "red",
    },
    {
      id: "drift",
      label: "AI Voice Drift",
      value:
        aiScore !== null && aiScore !== undefined
          ? `${Math.round(aiScore)}% · ${aiBand}`
          : report.total_words < 50
          ? "Needs 50+ Words"
          : "Scan Incomplete",
      tone:
        aiScore === null || aiScore === undefined
          ? "neutral"
          : aiScore < 20 && !report.ai_stylometry.drift_detected
          ? "emerald"
          : aiScore < 65
          ? "amber"
          : "purple",
    },
    {
      id: "citations",
      label: "Citations",
      value:
        scholarlyRefs.length > 0 && checkedScholarly > 0
          ? `${verifiedScholarly}/${checkedScholarly} Verified`
          : report.references.length === 0
          ? "No References"
          : scholarlyRefs.length === 0
          ? "Web Links Only"
          : "Check Delayed",
      tone:
        scholarlyRefs.length === 0 || checkedScholarly === 0
          ? "neutral"
          : verifiedScholarly === checkedScholarly
          ? "emerald"
          : verifiedScholarly / checkedScholarly >= 0.75
          ? "amber"
          : "red",
    },
    {
      id: "formatting",
      label: "Formatting",
      value: `${report.detected_style} · ${(report.layout_issues ?? []).length} ${(report.layout_issues ?? []).length === 1 ? "Issue" : "Issues"}`,
      tone: (report.layout_issues ?? []).length === 0 ? "emerald" : "amber",
    },
  ];

  const toneClass = (tone: "emerald" | "amber" | "red" | "purple" | "neutral") => {
    if (tone === "emerald") return "text-[#10B981]";
    if (tone === "amber") return "text-[#D97706]";
    if (tone === "red") return "text-[#DC2626]";
    if (tone === "purple") return "text-[#7C3AED]";
    return "text-[#475569]";
  };

  const viewTitle: Record<Exclude<typeof viewMode, "overview">, string> = {
    evidence: `Originality (${report.plagiarism_matches.length})`,
    drift: "AI Voice Consistency",
    citations: `Citations & DOIs (${report.references.length})`,
    formatting: `Manuscript Structure (${(report.layout_issues ?? []).length})`,
  };

  const activeMatchesCount = report.plagiarism_matches.filter(
    (m) =>
      !resolvedIds.has(m.id) &&
      !excludedSources.has((m.source_doi || m.source_title).toLowerCase())
  ).length;
  const driftedSectionsList = report.ai_stylometry.section_metrics.filter((s) => s.flagged_drift);
  const driftedCount = driftedSectionsList.length;
  const layoutIssuesCount = (report.layout_issues ?? []).length;
  const citTotal = checkedScholarly || scholarlyRefs.length;
  const citNeedAttn = Math.max(0, citTotal - verifiedScholarly);
  const citPct = citTotal > 0 ? Math.round((verifiedScholarly / citTotal) * 100) : 100;
  const origPct = computedOriginality !== null ? Math.round(computedOriginality) : 100;
  const aiPct = aiScore !== null && aiScore !== undefined ? Math.round(aiScore) : 0;
  const aiConsistencyPct = Math.max(0, Math.min(100, 100 - aiPct));

  // Ring geometry (radius 32, circumference 201.06)
  const ringR = 32;
  const ringCirc = 2 * Math.PI * ringR;
  const ringOffset = ringCirc * (1 - (computedOriginality ?? 100) / 100);

  const heroTitle =
    computedOriginality === null
      ? "Audit Summary"
      : computedOriginality >= 95
      ? "Originality Verified"
      : "Originality Review Needed";

  const heroSummary = [
    citTotal > 0 ? `${verifiedScholarly} of ${citTotal} citations verified` : "No scholarly DOIs to verify",
    driftedCount > 0
      ? `${driftedCount} ${driftedCount === 1 ? "section" : "sections"} flagged for voice review`
      : "consistent voice across all sections",
  ].join(" · ");

  const layoutPrefix = report.two_column_detected ? "2-column" : "Manuscript";

  const metricCards: {
    id: "evidence" | "drift" | "citations" | "formatting";
    title: string;
    pill: string;
    pillClass: string;
    desc: string;
    barPct: number;
    barColor: string;
  }[] = [
    {
      id: "evidence",
      title: "Originality",
      pill: computedOriginality !== null ? `${computedOriginality}%` : "Review",
      pillClass:
        computedOriginality === null || computedOriginality >= 85
          ? "bg-emerald-100 text-[#047857]"
          : computedOriginality >= 65
          ? "bg-amber-100 text-[#B45309]"
          : "bg-red-100 text-[#B91C1C]",
      desc:
        activeMatchesCount === 0
          ? "No plagiarized passages detected"
          : `${activeMatchesCount} matched ${activeMatchesCount === 1 ? "passage needs" : "passages need"} review`,
      barPct: origPct,
      barColor:
        origPct >= 85 ? "bg-[#10B981]" : origPct >= 65 ? "bg-[#D97706]" : "bg-[#DC2626]",
    },
    {
      id: "drift",
      title: "AI Voice Consistency",
      pill: aiScore !== null && aiScore !== undefined ? `${aiPct}% ${aiBand}` : "Review",
      pillClass:
        aiScore === null || aiScore === undefined || (aiPct < 20 && driftedCount === 0)
          ? "bg-emerald-100 text-[#047857]"
          : aiPct < 65
          ? "bg-amber-100 text-[#B45309]"
          : "bg-purple-100 text-[#6D28D9]",
      desc:
        driftedCount > 0
          ? `${driftedCount} ${driftedCount === 1 ? "section shows" : "sections show"} tonal shift — review recommended`
          : "Consistent scholarly voice across all sections",
      barPct: aiConsistencyPct,
      barColor:
        aiPct < 20 && driftedCount === 0
          ? "bg-[#10B981]"
          : aiPct < 65
          ? "bg-[#D97706]"
          : "bg-[#7C3AED]",
    },
    {
      id: "citations",
      title: "Citations & DOIs",
      pill: citTotal > 0 ? `${verifiedScholarly} / ${citTotal}` : "0 / 0",
      pillClass: "bg-[#EFF6FF] text-[#1D4ED8]",
      desc:
        citTotal === 0
          ? `No scholarly references found · ${report.detected_style}`
          : citNeedAttn === 0
          ? `All references verified · ${report.detected_style}`
          : `${verifiedScholarly} of ${citTotal} verified · ${citNeedAttn} need attention`,
      barPct: citPct,
      barColor: citPct >= 90 ? "bg-[#2563EB]" : citPct >= 70 ? "bg-[#D97706]" : "bg-[#DC2626]",
    },
    {
      id: "formatting",
      title: "Manuscript Structure",
      pill: layoutIssuesCount === 0 ? "Verified" : "Review",
      pillClass:
        layoutIssuesCount === 0
          ? "bg-emerald-100 text-[#047857]"
          : "bg-amber-100 text-[#B45309]",
      desc:
        layoutIssuesCount === 0
          ? `${layoutPrefix} layout clean · 0 formatting errors`
          : `${layoutIssuesCount} formatting ${layoutIssuesCount === 1 ? "item" : "items"} to fix`,
      barPct: report.readiness_score ?? (layoutIssuesCount === 0 ? 100 : 70),
      barColor: layoutIssuesCount === 0 ? "bg-[#10B981]" : "bg-[#D97706]",
    },
  ];

  // Build "Needs Your Attention" items from real backend flags
  type AttentionItem = {
    key: string;
    title: string;
    tag: string;
    targetSection: string;
    view: "evidence" | "drift" | "citations";
  };
  const attentionItems: AttentionItem[] = [];
  for (const m of report.plagiarism_matches) {
    if (
      !resolvedIds.has(m.id) &&
      !excludedSources.has((m.source_doi || m.source_title).toLowerCase())
    ) {
      attentionItems.push({
        key: `plag-${m.id}`,
        title: m.section,
        tag: "Matched span",
        targetSection: m.section,
        view: "evidence",
      });
    }
  }
  for (const s of driftedSectionsList) {
    attentionItems.push({
      key: `drift-${s.section}`,
      title: s.section,
      tag: "Voice shift",
      targetSection: s.section,
      view: "drift",
    });
  }
  for (const c of report.citation_issues) {
    if (c.issue_type === "ghost" || c.issue_type === "mismatch" || c.issue_type === "orphan_in_text") {
      attentionItems.push({
        key: `cit-${c.ref_id || c.citation_marker}-${c.section}`,
        title: c.citation_marker || c.section,
        tag: "Citation check",
        targetSection: c.section || "References",
        view: "citations",
      });
    }
  }
  const visibleAttention = showAllAttention ? attentionItems : attentionItems.slice(0, 4);

  return (
    <div className="flex h-full flex-col font-jakarta">
      {viewMode === "overview" ? (
        <div className="space-y-3">
          {/* 1) Top Hero Verdict Card */}
          <div
            className="flex items-center gap-4 rounded-2xl p-5 text-white shadow-sm"
            style={{ background: "linear-gradient(135deg, #0F172A 0%, #1D4ED8 100%)" }}
          >
            <div className="relative h-20 w-20 shrink-0">
              <svg viewBox="0 0 80 80" className="h-20 w-20 -rotate-90">
                <circle
                  cx="40"
                  cy="40"
                  r={ringR}
                  fill="none"
                  stroke="rgba(255,255,255,0.22)"
                  strokeWidth="7"
                />
                <circle
                  cx="40"
                  cy="40"
                  r={ringR}
                  fill="none"
                  stroke="#10B981"
                  strokeWidth="7"
                  strokeLinecap="round"
                  strokeDasharray={ringCirc}
                  strokeDashoffset={ringOffset}
                />
              </svg>
              <div className="absolute inset-0 flex items-center justify-center font-jmono text-[17px] font-bold tabular-nums text-white">
                {computedOriginality !== null ? `${Math.round(computedOriginality)}%` : "—"}
              </div>
            </div>
            <div className="min-w-0">
              <h2 className="text-[18px] font-extrabold tracking-tight text-white">
                {heroTitle}
              </h2>
              <p className="mt-1 text-[13px] font-semibold leading-snug text-white">
                {heroSummary}
              </p>
            </div>
          </div>

          {/* 2) Four Elevated Clickable White Metric Cards */}
          <div className="space-y-3">
            {metricCards.map((card) => (
              <button
                key={card.id}
                type="button"
                onClick={() => setViewMode(card.id)}
                className="w-full rounded-2xl border border-[#DCE3EE] bg-white p-4 text-left shadow-[0_1px_3px_rgba(9,13,22,0.04)] transition hover:border-[#2563EB]"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="text-[14.5px] font-extrabold text-[#090D16]">
                    {card.title}
                  </span>
                  <div className="flex items-center gap-1.5">
                    <span
                      className={`rounded-lg px-2.5 py-0.5 font-jmono text-[12px] font-bold tabular-nums ${card.pillClass}`}
                    >
                      {card.pill}
                    </span>
                    <ChevronRight className="h-4 w-4 text-[#1E293B]" />
                  </div>
                </div>
                <p className="mt-1.5 text-[13px] font-semibold text-[#1E293B]">
                  {card.desc}
                </p>
                <div className="mt-3 h-[6px] w-full overflow-hidden rounded-full bg-[#E2E8F0]">
                  <div
                    className={`h-full rounded-full ${card.barColor}`}
                    style={{ width: `${Math.max(4, Math.min(100, card.barPct))}%` }}
                  />
                </div>
              </button>
            ))}
          </div>

          {/* 3) Bottom Card: Needs Your Attention / Submission Ready */}
          {attentionItems.length === 0 ? (
            <div className="rounded-2xl border border-emerald-200 bg-white p-4 shadow-[0_1px_3px_rgba(9,13,22,0.04)]">
              <div className="flex items-center gap-2 text-[14px] font-extrabold text-[#047857]">
                <CheckCircle2 className="h-4 w-4 text-[#10B981]" />
                <span>Submission Ready</span>
              </div>
              <p className="mt-1 text-[13px] font-semibold text-[#1E293B]">
                No action required across all {report.sections.length} sections.
              </p>
            </div>
          ) : (
            <div className="rounded-2xl border border-[#DCE3EE] bg-white p-4 shadow-[0_1px_3px_rgba(9,13,22,0.04)]">
              <div className="flex items-center justify-between">
                <h3 className="text-[14px] font-extrabold text-[#090D16]">
                  Needs Your Attention ({attentionItems.length})
                </h3>
                {attentionItems.length > 4 && (
                  <button
                    type="button"
                    onClick={() => setShowAllAttention((v) => !v)}
                    className="text-[12px] font-bold text-[#2563EB] hover:underline"
                  >
                    {showAllAttention ? "Show less" : "View all"}
                  </button>
                )}
              </div>
              <div className="mt-3 divide-y divide-[#F1F5F9]">
                {visibleAttention.map((item) => (
                  <div
                    key={item.key}
                    className="flex items-center justify-between gap-2 py-2.5 first:pt-0 last:pb-0"
                  >
                    <div className="min-w-0">
                      <div className="truncate text-[13px] font-bold text-[#090D16]">
                        {item.title}
                      </div>
                      <div className="text-[12px] font-semibold text-[#1E293B]">
                        {item.tag}
                      </div>
                    </div>
                    <button
                      type="button"
                      onClick={() => {
                        if (onJumpToSection) {
                          onJumpToSection(item.targetSection);
                        } else {
                          const el = document.getElementById(
                            `sec-${item.targetSection.replace(/\s+/g, "-").toLowerCase()}`
                          );
                          el?.scrollIntoView({ behavior: "smooth", block: "start" });
                        }
                      }}
                      className="shrink-0 text-[12.5px] font-bold text-[#2563EB] hover:underline"
                    >
                      Jump &rarr;
                    </button>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      ) : (
        <div className="flex h-full flex-col overflow-hidden rounded-2xl border border-[#DCE3EE] bg-white shadow-[0_1px_3px_rgba(9,13,22,0.05)]">
          <div className="flex items-center justify-between border-b border-[#DCE3EE] px-4 py-3">
            <button
              type="button"
              onClick={() => setViewMode("overview")}
              className="inline-flex items-center gap-1.5 text-[13px] font-bold text-[#090D16] transition hover:text-[#2563EB]"
            >
              <ArrowLeft className="h-4 w-4" />
              Back to Overview
            </button>
            <span className="font-jmono text-[12px] font-bold text-[#1E293B]">
              {viewTitle[viewMode]}
            </span>
          </div>

          <div className="max-h-[680px] flex-1 overflow-y-auto p-4">
            {viewMode === "evidence" && (
              <div className="space-y-4">

            {/* Turnitin-Style Grouped Matched Sources */}
            {groupedSources.length > 0 && (
              <div className="rounded-xl border border-slate-200 bg-[#F8FAFC]/70 p-3">
                <div className="mb-2 text-[11px] font-bold uppercase tracking-wider text-[#475569]">
                  Matched Sources ({groupedSources.length})
                </div>
                <div className="space-y-1.5">
                  {groupedSources.map((src, idx) => {
                    const isExcl = excludedSources.has(src.key);
                    const pct = ((src.words / totalProseWords) * 100).toFixed(1);
                    return (
                      <div
                        key={`${src.key}-${idx}`}
                        className="flex items-center justify-between gap-2 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs"
                      >
                        <button
                          type="button"
                          onClick={() => onSelectSpan(src.firstSpanId)}
                          className={`flex min-w-0 flex-1 items-center gap-1.5 text-left ${
                            isExcl ? "line-through opacity-55" : ""
                          }`}
                        >
                          <span className="font-mono text-[11px] font-semibold text-[#475569]">
                            {idx + 1}.
                          </span>
                          <span className="truncate font-medium text-[#0F172A] hover:text-[#1D4ED8]">
                            {src.title}
                          </span>
                          {src.selfMatch && (
                            <span className="shrink-0 rounded-full border border-blue-200 bg-blue-50 px-1.5 py-0.5 text-[9px] font-semibold text-[#1D4ED8]">
                              Self-Match
                            </span>
                          )}
                        </button>
                        <div className="flex shrink-0 items-center gap-2">
                          <span className="font-mono text-[11px] text-[#475569]">
                            {pct}% ({src.spans} {src.spans === 1 ? "span" : "spans"})
                          </span>
                          <button
                            type="button"
                            onClick={() => onToggleExcludeSource(src.key)}
                            className={`rounded border px-2 py-0.5 text-[10px] font-semibold transition ${
                              isExcl
                                ? "border-blue-200 bg-blue-50 text-[#1D4ED8]"
                                : "border-slate-200 bg-slate-50 text-[#475569] hover:text-[#0F172A]"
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
              <div className="rounded-xl border border-slate-200 p-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <span
                      className={`rounded-full px-2 py-0.5 text-[11px] font-semibold uppercase ${
                        excludedSources.has(
                          (selectedMatch.source_doi || selectedMatch.source_title).toLowerCase()
                        )
                          ? "bg-slate-200 text-[#475569]"
                          : resolvedIds.has(selectedMatch.id)
                          ? "bg-emerald-100 text-[#16A34A]"
                          : selectedMatch.match_type === "verbatim"
                          ? "bg-red-100 text-[#DC2626]"
                          : "bg-amber-100 text-[#D97706]"
                      }`}
                    >
                      {excludedSources.has(
                        (selectedMatch.source_doi || selectedMatch.source_title).toLowerCase()
                      )
                        ? "Excluded"
                        : resolvedIds.has(selectedMatch.id)
                        ? "Resolved"
                        : selectedMatch.match_type}
                    </span>
                    {selectedMatch.possible_self_match && (
                      <span className="rounded-full border border-blue-200 bg-blue-50 px-2 py-0.5 text-[10px] font-semibold text-[#1D4ED8]">
                        Possible Self-Match
                      </span>
                    )}
                    <span className="font-mono text-xs text-[#475569]">
                      {selectedMatch.section}
                    </span>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <div className="font-mono text-xs text-[#475569]">
                      Lex: {Math.round(selectedMatch.lexical_score * 100)}% &middot; Sem:{" "}
                      {Math.round(selectedMatch.semantic_score * 100)}%
                    </div>
                    <button
                      type="button"
                      onClick={() =>
                        onToggleExcludeSource(
                          (selectedMatch.source_doi || selectedMatch.source_title).toLowerCase()
                        )
                      }
                      className={`inline-flex items-center gap-1 rounded-md border px-2.5 py-1 text-[11px] font-semibold transition ${
                        excludedSources.has(
                          (selectedMatch.source_doi || selectedMatch.source_title).toLowerCase()
                        )
                          ? "border-blue-200 bg-blue-50 text-[#1D4ED8] hover:bg-blue-100"
                          : "border-slate-200 bg-white text-[#475569] hover:bg-slate-50 hover:text-[#0F172A]"
                      }`}
                    >
                      {excludedSources.has(
                        (selectedMatch.source_doi || selectedMatch.source_title).toLowerCase()
                      )
                        ? "Include Source"
                        : "Exclude Source"}
                    </button>
                  </div>
                </div>

                <blockquote className="mt-3 rounded-lg border-l-4 border-slate-300 bg-[#F8FAFC] p-3 text-xs leading-relaxed text-[#0F172A]">
                  {selectedMatch.span_text}
                </blockquote>

                <div className="mt-3 space-y-1 text-xs">
                  <div className="font-semibold text-[#0F172A]">
                    Matched Source: {selectedMatch.source_title}
                  </div>
                  <div className="text-[#475569]">
                    {selectedMatch.source_authors.slice(0, 3).join(", ")}
                    {selectedMatch.source_year ? ` (${selectedMatch.source_year})` : ""}
                  </div>
                  {selectedMatch.source_doi ? (
                    <a
                      href={
                        selectedMatch.source_url ||
                        `https://doi.org/${selectedMatch.source_doi}`
                      }
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex items-center gap-1 font-mono text-xs text-[#1D4ED8] hover:underline"
                    >
                      doi:{selectedMatch.source_doi}
                      <ExternalLink className="h-3 w-3" />
                    </a>
                  ) : (
                    selectedMatch.source_url && (
                      <a
                        href={selectedMatch.source_url}
                        target="_blank"
                        rel="noreferrer"
                        className="inline-flex items-center gap-1 font-mono text-xs text-[#1D4ED8] hover:underline"
                      >
                        {selectedMatch.source_url}
                        <ExternalLink className="h-3 w-3" />
                      </a>
                    )
                  )}
                </div>

                {selectedMatch.agent_note && (
                  <div className="mt-3 rounded-lg border border-blue-100 bg-blue-50/50 p-3 text-xs text-[#0F172A]">
                    <div className="font-semibold text-[#1D4ED8]">
                      Reasoning &amp; Remediation
                    </div>
                    <p className="mt-1 text-[#475569]">{selectedMatch.agent_note}</p>
                    {selectedMatch.remediation_suggestion && (
                      <p className="mt-1 font-medium text-[#0F172A]">
                        Action: {selectedMatch.remediation_suggestion}
                      </p>
                    )}
                  </div>
                )}

                <div className="mt-4 flex flex-wrap items-center justify-between gap-2">
                  <button
                    type="button"
                    onClick={() => onMarkFixed(selectedMatch.id)}
                    disabled={resolvedIds.has(selectedMatch.id)}
                    className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold transition ${
                      resolvedIds.has(selectedMatch.id)
                        ? "bg-emerald-50 text-[#16A34A]"
                        : "bg-[#16A34A] text-white hover:bg-green-700"
                    }`}
                  >
                    <CheckCircle2 className="h-3.5 w-3.5" />
                    {resolvedIds.has(selectedMatch.id) ? "Marked Fixed" : "1-Click Mark Fixed"}
                  </button>

                  {report.plagiarism_matches.length > 1 && (
                    <div className="flex flex-wrap gap-1">
                      {report.plagiarism_matches.map((m, idx) => (
                        <button
                          key={`${m.id}-${idx}`}
                          type="button"
                          onClick={() => onSelectSpan(m.id)}
                          className={`h-6 w-6 rounded font-mono text-[11px] font-semibold ${
                            selectedMatch.id === m.id
                              ? "bg-[#1D4ED8] text-white"
                              : "bg-slate-100 text-[#475569] hover:bg-slate-200"
                          }`}
                        >
                          {idx + 1}
                        </button>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            ) : (
              <div className="rounded-xl border border-emerald-200 bg-emerald-50/50 p-4 text-xs text-[#16A34A]">
                No verbatim or semantic paraphrase matches flagged.
              </div>
            )}

            {/* Ghost Citation 1-Click Replacement */}
            {ghostRefs.length > 0 && (
              <div className="space-y-2">
                <h3 className="text-xs font-bold uppercase tracking-wider text-[#DC2626]">
                  Ghost Citations — 1-Click Replacement
                </h3>
                {ghostRefs.map((ref, refIdx) => (
                  <div
                    key={`ghost-${ref.ref_id}-${refIdx}`}
                    className="rounded-xl border border-red-200 bg-red-50/30 p-3 text-xs"
                  >
                    <div className="font-semibold text-[#0F172A]">
                      [{ref.ref_id}] {ref.status_reason}
                    </div>
                    <p className="mt-1 text-[#475569]">{ref.raw_text}</p>
                    {ref.replacement_suggestions.length > 0 && (
                      <div className="mt-2 space-y-1.5">
                        <div className="text-[11px] font-semibold text-[#475569]">
                          Verified Replacement Sources:
                        </div>
                        {ref.replacement_suggestions.map((sug, i) => (
                          <div
                            key={`sug-${ref.ref_id}-${i}`}
                            className="flex items-center justify-between gap-2 rounded-lg border border-slate-200 bg-white p-2"
                          >
                            <div className="min-w-0 flex-1">
                              <div className="truncate font-medium text-[#0F172A]">
                                {sug.title}
                              </div>
                              <div className="font-mono text-[11px] text-[#475569]">
                                {sug.year || "n.d."} &middot; {sug.doi}
                              </div>
                            </div>
                            <button
                              type="button"
                              onClick={() => onReplaceGhost(ref.ref_id, sug)}
                              className="shrink-0 rounded-md bg-[#1D4ED8] px-2.5 py-1 text-[11px] font-semibold text-white hover:bg-blue-700"
                            >
                              Replace
                            </button>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}
          </div>
        )}

        {viewMode === "drift" && (
          <div className="space-y-4">
            <div className="rounded-lg border border-purple-200 bg-purple-50/40 p-3 text-xs">
              <div className="flex items-center gap-1.5 font-semibold text-[#7C3AED]">
                <Sparkles className="h-4 w-4" />
                {report.ai_stylometry.ai_status === "insufficient_text" ||
                report.ai_stylometry.ai_status === "skipped_short_text"
                  ? "AI Stylometry Unavailable (<80 words)"
                  : report.ai_stylometry.trigger_reason}
              </div>
              {report.ai_stylometry.ai_status !== "insufficient_text" &&
                report.ai_stylometry.ai_status !== "skipped_short_text" && (
                <div className="mt-1 font-mono text-[11px] text-[#475569]">
                  Baseline Mean PPL: {report.ai_stylometry.mean_perplexity} (SD{" "}
                  {report.ai_stylometry.std_perplexity}) &middot; Mean Burstiness:{" "}
                  {report.ai_stylometry.mean_burstiness}
                </div>
              )}
            </div>

            {sectionMetrics.length > 0 ? (
              <>
                <div className="h-64 w-full rounded-xl border border-slate-200 bg-white p-3">
                  <Chart type="bar" data={chartData} options={chartOptions} />
                </div>

                {(report.ai_stylometry.ai_highlight_spans?.length ?? 0) > 0 && (
                  <div className="space-y-2">
                    <h4 className="text-[11px] font-bold uppercase tracking-wider text-[#7C3AED]">
                      Paragraph &amp; Excerpt Explanations ({report.ai_stylometry.ai_highlight_spans?.length})
                    </h4>
                    {report.ai_stylometry.ai_highlight_spans?.map((sp) => (
                      <div
                        key={sp.id}
                        className="rounded-lg border border-purple-200 bg-purple-50/50 p-3 text-xs"
                      >
                        <div className="mb-1 flex items-center justify-between gap-2">
                          <span className="rounded bg-purple-100 px-2 py-0.5 font-mono text-[10px] font-semibold text-[#7C3AED]">
                            {sp.section}
                          </span>
                          <span className="text-[11px] font-medium text-[#7C3AED]">
                            {sp.reason}
                          </span>
                        </div>
                        <p className="line-clamp-3 text-[11px] leading-relaxed text-[#0F172A]">
                          &ldquo;{sp.span_text}&rdquo;
                        </p>
                      </div>
                    ))}
                  </div>
                )}

                <div className="space-y-2">
                  {sectionMetrics.map((m, idx) => (
                    <div
                      key={`${m.section}-${idx}`}
                      className={`flex items-center justify-between rounded-lg border p-3 text-xs ${
                        m.flagged_drift
                          ? "border-purple-200 bg-purple-50/40"
                          : "border-slate-200 bg-[#F8FAFC]"
                      }`}
                    >
                      <div>
                        <div className="font-semibold text-[#0F172A]">{m.section}</div>
                        <div className="text-[11px] text-[#475569]">
                          {m.reason || "Within normal authorial variance"}
                        </div>
                      </div>
                      <div className="text-right font-mono text-[11px] text-[#0F172A]">
                        <div>PPL: {m.perplexity}</div>
                        <div className="text-[#475569]">
                          Burst: {m.burstiness} &middot; TTR: {m.lexical_diversity}
                        </div>
                      </div>
                    </div>
                  ))}
                </div>
              </>
            ) : (
              <p className="text-xs text-[#475569]">
                Provide at least 250 prose words across sections to plot perplexity and burstiness drift.
              </p>
            )}
          </div>
        )}

        {viewMode === "citations" && (
          <div className="space-y-4">
            {formatError && (
              <div className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-[#DC2626]">
                {formatError}
              </div>
            )}

            {/* Orphan & Style Issues */}
            {report.citation_issues.length > 0 && (
              <div className="space-y-2">
                <h3 className="text-xs font-bold uppercase tracking-wider text-[#0F172A]">
                  Orphan &amp; Style Alerts ({report.citation_issues.length})
                </h3>
                {report.citation_issues.map((issue, idx) => (
                  <div
                    key={`${issue.id}-${idx}`}
                    className="flex items-start gap-2 rounded-lg border border-amber-200 bg-amber-50/50 p-2.5 text-xs"
                  >
                    <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[#D97706]" />
                    <div>
                      <span className="font-mono font-semibold text-[#0F172A]">
                        {issue.citation_marker}
                      </span>{" "}
                      <span className="text-[#475569]">({issue.issue_type})</span> —{" "}
                      <span className="text-[#0F172A]">{issue.message}</span>
                    </div>
                  </div>
                ))}
              </div>
            )}

            {/* References List */}
            <div className="space-y-2.5">
              <h3 className="text-xs font-bold uppercase tracking-wider text-[#0F172A]">
                References ({report.references.length})
              </h3>
              {report.references.map((ref, idx) => {
                const replaced = replacedRefs[ref.ref_id];
                const effectiveDoi = replaced?.doi || ref.doi;
                const badgeClass =
                  replaced || ref.status === "verified"
                    ? "bg-emerald-100 text-[#16A34A]"
                    : ref.status === "non_doi_source" ||
                      ref.status === "book_or_chapter" ||
                      ref.status === "software_or_dataset"
                    ? "bg-slate-100 text-[#475569]"
                    : ref.status === "mismatch"
                    ? "bg-amber-100 text-[#D97706]"
                    : "bg-red-100 text-[#DC2626]";

                return (
                  <div
                    key={`${ref.ref_id}-${idx}`}
                    className="rounded-xl border border-slate-200 bg-[#F8FAFC]/60 p-3 text-xs"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-mono font-bold text-[#0F172A]">
                        [{ref.ref_id}]
                      </span>
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span
                          className={`rounded-full px-2 py-0.5 text-[10px] font-bold uppercase ${badgeClass}`}
                        >
                          {replaced
                            ? "Replaced & Verified"
                            : ref.status === "non_doi_source"
                            ? "Web / Legal / Standard"
                            : ref.status === "book_or_chapter"
                            ? "Book / Chapter"
                            : ref.status === "software_or_dataset"
                            ? "Software / Dataset"
                            : ref.status}
                        </span>
                        {ref.corrected_apa && (
                          <button
                            type="button"
                            onClick={() => handleCopyRef(`${ref.ref_id}-apa`, ref.corrected_apa!)}
                            className="inline-flex items-center gap-1 rounded border border-slate-200 bg-white px-2 py-0.5 text-[11px] font-medium text-[#0F172A] hover:bg-slate-50"
                          >
                            {copiedRefKey === `${ref.ref_id}-apa` ? (
                              <Check className="h-3 w-3 text-[#059669]" />
                            ) : (
                              <Copy className="h-3 w-3 text-[#475569]" />
                            )}
                            {copiedRefKey === `${ref.ref_id}-apa` ? "Copied" : "Copy APA"}
                          </button>
                        )}
                        {ref.corrected_ieee && (
                          <button
                            type="button"
                            onClick={() => handleCopyRef(`${ref.ref_id}-ieee`, ref.corrected_ieee!)}
                            className="inline-flex items-center gap-1 rounded border border-slate-200 bg-white px-2 py-0.5 text-[11px] font-medium text-[#0F172A] hover:bg-slate-50"
                          >
                            {copiedRefKey === `${ref.ref_id}-ieee` ? (
                              <Check className="h-3 w-3 text-[#059669]" />
                            ) : (
                              <Copy className="h-3 w-3 text-[#475569]" />
                            )}
                            {copiedRefKey === `${ref.ref_id}-ieee` ? "Copied" : "Copy IEEE"}
                          </button>
                        )}
                        {ref.bibtex && (
                          <button
                            type="button"
                            onClick={() => handleCopyRef(`${ref.ref_id}-bib`, ref.bibtex!)}
                            className="inline-flex items-center gap-1 rounded border border-slate-200 bg-white px-2 py-0.5 text-[11px] font-medium text-[#0F172A] hover:bg-slate-50"
                          >
                            {copiedRefKey === `${ref.ref_id}-bib` ? (
                              <Check className="h-3 w-3 text-[#059669]" />
                            ) : (
                              <Copy className="h-3 w-3 text-[#475569]" />
                            )}
                            {copiedRefKey === `${ref.ref_id}-bib` ? "Copied" : "Copy BibTeX"}
                          </button>
                        )}
                        {effectiveDoi && (
                          <button
                            type="button"
                            onClick={() => handleAutoFormat(ref.ref_id, effectiveDoi)}
                            disabled={formattingId === ref.ref_id}
                            className="inline-flex items-center gap-1 rounded border border-blue-200 bg-white px-2 py-0.5 text-[11px] font-medium text-[#1D4ED8] hover:bg-blue-50 disabled:opacity-50"
                          >
                            <Wand2 className="h-3 w-3" />
                            {formattingId === ref.ref_id
                              ? "Formatting..."
                              : `Auto-Format (${report.citation_style.toUpperCase()})`}
                          </button>
                        )}
                      </div>
                    </div>

                    <p className="mt-1.5 text-[#475569]">
                      {replaced
                        ? `${replaced.authors.join(", ")} (${replaced.year}). ${replaced.title}. https://doi.org/${replaced.doi}`
                        : ref.raw_text}
                    </p>

                    {!replaced && ref.status === "mismatch" && ref.status_reason && (
                      <p className="mt-1 text-[11px] font-medium text-[#D97706]">
                        {ref.status_reason}
                      </p>
                    )}

                    {formattedRefs[ref.ref_id] && (
                      <div className="mt-2 rounded-lg border border-emerald-200 bg-emerald-50/70 p-2 font-mono text-[11px] text-[#0F172A]">
                        <div className="mb-0.5 font-sans text-[10px] font-semibold uppercase text-[#16A34A]">
                          Formatted ({report.citation_style.toUpperCase()})
                          {formattedRefs[ref.ref_id].cached ? " · Cache Hit" : " · Standard CSL"}
                        </div>
                        {formattedRefs[ref.ref_id].text}
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          </div>
        )}

        {viewMode === "formatting" && (
          <div className="space-y-5">
            {/* Section 1: Manuscript Completeness Checklist */}
            <div className="rounded-lg border border-slate-200 bg-[#F8FAFC] p-3">
              <div className="flex items-center justify-between">
                <h4 className="text-xs font-bold uppercase tracking-wider text-[#0F172A]">
                  Manuscript Completeness Checklist
                </h4>
                {report.readiness_score !== null && report.readiness_score !== undefined && (
                  <span className="rounded-full border border-slate-200 bg-white px-2.5 py-0.5 font-mono text-[11px] font-semibold text-[#0F172A]">
                    Readiness: {report.readiness_score}%
                  </span>
                )}
              </div>

              {(report.missing_elements ?? []).length === 0 ? (
                <p className="mt-2 text-xs text-[#475569]">
                  Insufficient prose to evaluate manuscript completeness.
                </p>
              ) : (
                <div className="mt-3 grid grid-cols-1 gap-1.5">
                  {(report.missing_elements ?? []).map((item, idx) => {
                    const isPresent = item.status === "present";
                    const isOptional = item.status === "optional_missing";
                    return (
                      <div
                        key={`me-${item.element}-${idx}`}
                        className={`flex items-start justify-between gap-2 rounded-lg border px-2.5 py-2 text-xs ${
                          isPresent
                            ? "border-emerald-200 bg-emerald-50/50 text-[#0F172A]"
                            : isOptional
                              ? "border-blue-200 bg-blue-50/50 text-[#0F172A]"
                              : "border-amber-200 bg-amber-50/60 text-[#0F172A]"
                        }`}
                      >
                        <div className="min-w-0">
                          <div className="flex items-center gap-1.5 font-semibold">
                            <span
                              className={`inline-block h-2 w-2 shrink-0 rounded-full ${
                                isPresent
                                  ? "bg-[#16A34A]"
                                  : isOptional
                                    ? "bg-[#1D4ED8]"
                                    : "bg-[#D97706]"
                              }`}
                            />
                            <span>{item.element}</span>
                          </div>
                          <p className="mt-0.5 text-[11px] text-[#475569]">{item.detail}</p>
                        </div>
                        <span
                          className={`shrink-0 rounded-full px-2 py-0.5 text-[10px] font-semibold uppercase ${
                            isPresent
                              ? "bg-emerald-100 text-[#16A34A]"
                              : isOptional
                                ? "bg-blue-100 text-[#1D4ED8]"
                                : "bg-amber-100 text-[#D97706]"
                          }`}
                        >
                          {isPresent ? "Present" : isOptional ? "Optional" : "Missing"}
                        </span>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>

            {/* Section 2: Detected Formatting & Layout Issues */}
            <div className="space-y-2.5">
              <h4 className="text-xs font-bold uppercase tracking-wider text-[#0F172A]">
                Detected Formatting &amp; Layout Issues ({(report.layout_issues ?? []).length})
              </h4>

              {(report.layout_issues ?? []).length === 0 ? (
                <div className="rounded-xl border border-emerald-200 bg-emerald-50/60 p-4 text-center">
                  <p className="text-xs font-semibold text-[#16A34A]">
                    No formatting or layout defects detected
                  </p>
                  <p className="mt-1 text-[11px] text-[#475569]">
                    Citation consistency, figure/table numbering, headings, and page numbering look clean.
                  </p>
                </div>
              ) : (
                (report.layout_issues ?? []).map((issue, idx) => {
                  const badgeCls =
                    issue.severity === "critical"
                      ? "bg-rose-100 text-[#DC2626] border-rose-200"
                      : issue.severity === "warning"
                        ? "bg-amber-100 text-[#D97706] border-amber-200"
                        : "bg-blue-100 text-[#1D4ED8] border-blue-200";
                  return (
                    <div
                      key={`${issue.id}-${idx}`}
                      className="rounded-xl border border-slate-200 bg-white p-3 text-xs shadow-sm"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-1.5">
                          <span
                            className={`rounded-full border px-2 py-0.5 text-[10px] font-bold uppercase ${badgeCls}`}
                          >
                            {issue.severity}
                          </span>
                          <span className="font-semibold text-[#0F172A]">{issue.title}</span>
                        </div>
                        <div className="flex items-center gap-1.5">
                          {issue.page && (
                            <span className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[10px] text-[#475569]">
                              Page {issue.page}
                            </span>
                          )}
                          <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[10px] font-medium text-[#475569]">
                            {issue.category}
                          </span>
                        </div>
                      </div>

                      <p className="mt-1.5 text-[11px] text-[#475569]">{issue.detail}</p>

                      {issue.snippet && (
                        <div className="mt-2 rounded border border-slate-200 bg-slate-50 px-2.5 py-1.5 font-mono text-[11px] text-[#0F172A]">
                          {issue.snippet}
                        </div>
                      )}

                      <p className="mt-2 text-[11px] text-[#1D4ED8]">
                        <span className="font-semibold">How to Fix:</span> {issue.fix}
                      </p>
                    </div>
                  );
                })
              )}
            </div>
          </div>
        )}
          </div>
        </div>
      )}
    </div>
  );
}
