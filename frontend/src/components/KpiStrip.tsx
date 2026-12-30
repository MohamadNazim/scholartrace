"use client";

import React from "react";
import { ShieldCheck, Sparkles, BookOpenCheck, Filter } from "lucide-react";
import type { AuditReport } from "@/types/audit";

interface KpiStripProps {
  report: AuditReport;
  maskingEnabled: boolean;
  onToggleMasking: () => void;
  resolvedCount: number;
  resolvedIds?: Set<string>;
  excludedSources: Set<string>;
  onToggleExcludeSource?: (sourceKey: string) => void;
}

export default function KpiStrip({
  report,
  maskingEnabled,
  onToggleMasking,
  resolvedCount,
  resolvedIds = new Set<string>(),
  excludedSources,
  onToggleExcludeSource,
}: KpiStripProps) {
  const insufficientText = report.total_words < 50;
  const originalityUnavailable = insufficientText || report.originality_score === null;

  const activeMatches = report.plagiarism_matches.filter((m) => {
    const srcKey = (m.source_doi || m.source_title).toLowerCase();
    return !excludedSources.has(srcKey) && !resolvedIds.has(m.id);
  });

  const activeFlaggedWords = activeMatches.reduce(
    (acc, m) => acc + m.span_text.replace(/\[MASKED_(?:EQ|TOKEN|QUOTE)\]/g, "").split(/\s+/).filter(Boolean).length,
    0
  );

  const bodyWords = Math.max(
    1,
    report.sections
      .filter((s) => !["references", "preamble"].includes(s.name.toLowerCase()))
      .reduce(
        (acc, s) =>
          acc + (s.masked_text || s.text).replace(/\[MASKED_(?:EQ|TOKEN|QUOTE)\]/g, "").split(/\s+/).filter(Boolean).length,
        0
      ) || report.total_words
  );

  const selfMatchKeys = Array.from(
    new Set(
      report.plagiarism_matches
        .filter((m) => m.possible_self_match)
        .map((m) => (m.source_doi || m.source_title).toLowerCase())
    )
  );
  const allSelfMatchesExcluded =
    selfMatchKeys.length > 0 && selfMatchKeys.every((k) => excludedSources.has(k));

  const baseOriginality =
    excludedSources.size > 0 || resolvedCount > 0
      ? Number(Math.max(0, 100 - (activeFlaggedWords / bodyWords) * 100).toFixed(1))
      : report.originality_score ?? 0;

  const displayedOriginality = originalityUnavailable
    ? null
    : maskingEnabled
    ? baseOriginality
    : Math.max(0, Number((baseOriginality - report.masking_stats.unmasked_penalty_delta).toFixed(1)));

  const scholarlyRefs = report.references.filter(
    (r) => !r.source_category || r.source_category === "scholarly"
  );
  const verifiedScholarly = scholarlyRefs.filter(
    (r) => r.status === "verified" || Boolean(r.replaced_with_doi)
  ).length;
  const rateLimitedScholarly = scholarlyRefs.filter(
    (r) => r.status === "unverified_rate_limited" || r.status === "unverified_timeout"
  ).length;
  const rateLimitedRefIds = new Set(
    report.references
      .filter((r) => r.status === "unverified_rate_limited" || r.status === "unverified_timeout")
      .map((r) => r.ref_id)
  );
  const realCitationIssues = report.citation_issues.filter(
    (i) =>
      (i.issue_type === "ghost" || i.issue_type === "mismatch" || i.issue_type === "orphan_in_text") &&
      !(i.ref_id && rateLimitedRefIds.has(i.ref_id)) &&
      !/rate[- ]limited|timed out/i.test(i.message)
  );
  const checkedScholarly = Math.max(0, scholarlyRefs.length - rateLimitedScholarly);
  const nonDoiCount = report.references.length - scholarlyRefs.length;

  const ai = report.ai_stylometry;
  const aiUnavailable =
    insufficientText ||
    ai.ai_status === "insufficient_text" ||
    ai.ai_status === "skipped_short_text" ||
    ai.ai_risk_score === null;

  const aiScoreNum = ai.ai_risk_score ?? 0;
  const aiLabel = insufficientText
    ? "Insufficient Text"
    : aiUnavailable
    ? "Temporarily unavailable — retry"
    : ai.ai_status === "short_text_low_confidence"
    ? "Short Text (Lower Conf.)"
    : ai.verdict_label
    ? ai.verdict_label
    : ai.paper_wide_ai_risk
    ? "Global Floor Triggered"
    : ai.drift_detected && aiScoreNum >= 15
    ? "Section Drift Flagged"
    : "Consistent Voice";

  const citationsUnavailable = insufficientText || report.citation_health_score === null;

  return (
    <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-4">
      {/* Originality Score */}
      <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
        <div className="flex items-center justify-between">
          <span className="text-xs font-semibold uppercase tracking-wider text-[#475569]">
            Originality Score
          </span>
          <ShieldCheck className="h-4 w-4 text-[#1D4ED8]" />
        </div>
        <div className="mt-2 flex items-baseline gap-2">
          {displayedOriginality === null ? (
            <span className="font-mono text-2xl font-bold text-[#475569]">N/A</span>
          ) : (
            <span
              className={`font-mono text-2xl font-bold ${
                displayedOriginality >= 80
                  ? "text-[#16A34A]"
                  : displayedOriginality >= 60
                  ? "text-[#D97706]"
                  : "text-[#DC2626]"
              }`}
            >
              {displayedOriginality}%
            </span>
          )}
          {!originalityUnavailable &&
            !maskingEnabled &&
            report.masking_stats.unmasked_penalty_delta > 0 && (
              <span className="rounded bg-red-50 px-1.5 py-0.5 font-mono text-xs font-medium text-[#DC2626]">
                -{report.masking_stats.unmasked_penalty_delta}% naive inflation
              </span>
            )}
        </div>
        <div className="mt-1 flex flex-wrap items-center justify-between gap-1.5">
          <p className="text-xs text-[#475569]">
            {insufficientText
              ? "Insufficient prose (< 50 words) for similarity audit"
              : originalityUnavailable
              ? "Temporarily unavailable — retry"
              : `${activeMatches.length} flagged span${
                  activeMatches.length === 1 ? "" : "s"
                } (${resolvedCount} resolved${
                  excludedSources.size > 0 ? `, ${excludedSources.size} source excluded` : ""
                })`}
          </p>
          {!originalityUnavailable && selfMatchKeys.length > 0 && onToggleExcludeSource && (
            <button
              type="button"
              onClick={() => {
                if (allSelfMatchesExcluded) {
                  selfMatchKeys.forEach((k) => {
                    if (excludedSources.has(k)) onToggleExcludeSource(k);
                  });
                } else {
                  selfMatchKeys.forEach((k) => {
                    if (!excludedSources.has(k)) onToggleExcludeSource(k);
                  });
                }
              }}
              className={`rounded-full border px-2 py-0.5 text-[10px] font-semibold transition ${
                allSelfMatchesExcluded
                  ? "border-blue-200 bg-blue-50 text-[#1D4ED8]"
                  : "border-slate-200 bg-slate-50 text-[#475569] hover:border-blue-200 hover:text-[#1D4ED8]"
              }`}
            >
              {allSelfMatchesExcluded
                ? `${selfMatchKeys.length} self-match excluded · Show`
                : `Exclude ${selfMatchKeys.length} self-match`}
            </button>
          )}
        </div>
      </div>

      {/* AI Style-Drift Risk */}
      <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
        <div className="flex items-center justify-between">
          <span className="text-xs font-semibold uppercase tracking-wider text-[#475569]">
            AI Style-Drift Risk
          </span>
          <Sparkles className="h-4 w-4 text-[#7C3AED]" />
        </div>
        <div className="mt-2 flex items-baseline gap-2">
          <span
            className={`font-mono text-2xl font-bold ${
              aiUnavailable
                ? "text-[#475569]"
                : (ai.ai_risk_score ?? 0) >= 50
                ? "text-[#7C3AED]"
                : "text-[#16A34A]"
            }`}
          >
            {aiUnavailable ? "N/A" : `${ai.ai_risk_score}%`}
          </span>
          <span
            className={`rounded px-1.5 py-0.5 text-xs font-medium ${
              aiUnavailable
                ? "bg-slate-100 text-[#475569]"
                : aiLabel === "Consistent Voice"
                ? "bg-emerald-50 text-[#16A34A]"
                : "bg-purple-50 text-[#7C3AED]"
            }`}
          >
            {aiLabel}
          </span>
        </div>
        <p className="mt-1 line-clamp-1 text-xs text-[#475569]" title={ai.trigger_reason}>
          {!aiUnavailable && aiScoreNum < 12 && !ai.paper_wide_ai_risk
            ? "No significant AI writing patterns detected"
            : ai.trigger_reason}
        </p>
      </div>

      {/* Citation & Style Health */}
      <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
        <div className="flex items-center justify-between gap-2">
          <div className="flex min-w-0 flex-wrap items-center gap-1.5">
            <span className="text-xs font-semibold uppercase tracking-wider text-[#475569]">
              Citation &amp; Style Health
            </span>
            {!citationsUnavailable && (
              <span className="whitespace-nowrap rounded-full border border-blue-200 bg-blue-50 px-2 py-0.5 font-mono text-[10px] font-semibold text-[#1D4ED8]">
                Detected: {report.detected_style || report.citation_style.toUpperCase()}
              </span>
            )}
          </div>
          <BookOpenCheck className="h-4 w-4 shrink-0 text-[#1D4ED8]" />
        </div>
        <div className="mt-2 flex items-baseline gap-2">
          {citationsUnavailable ? (
            <span className="font-mono text-2xl font-bold text-[#475569]">N/A</span>
          ) : (
            <span
              className={`font-mono text-2xl font-bold ${
                (report.citation_health_score ?? 0) >= 80
                  ? "text-[#16A34A]"
                  : (report.citation_health_score ?? 0) >= 55
                  ? "text-[#D97706]"
                  : "text-[#DC2626]"
              }`}
            >
              {report.citation_health_score}%
            </span>
          )}
          <span className="font-mono text-xs text-[#475569]">
            {insufficientText
              ? "0 citations"
              : citationsUnavailable
              ? "Temporarily unavailable — retry"
              : `${verifiedScholarly}/${checkedScholarly} verified${
                  rateLimitedScholarly > 0 ? ` · ${rateLimitedScholarly} rate-limited` : ""
                }${nonDoiCount > 0 ? ` · ${nonDoiCount} web/legal` : ""}`}
          </span>
        </div>
        <p className="mt-1 text-xs text-[#475569]">
          {citationsUnavailable
            ? "No citations or references detected"
            : `${realCitationIssues.length} integrity issue${
                realCitationIssues.length === 1 ? "" : "s"
              }`}
        </p>
      </div>

      {/* Boilerplate Masking Switch */}
      <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
        <div className="flex items-center justify-between">
          <span className="text-xs font-semibold uppercase tracking-wider text-[#475569]">
            Boilerplate Masking
          </span>
          <Filter className="h-4 w-4 text-[#1D4ED8]" />
        </div>
        <div className="mt-2 flex items-center justify-between">
          <button
            type="button"
            role="switch"
            aria-checked={maskingEnabled}
            data-testid="boilerplate-masking-toggle"
            onClick={onToggleMasking}
            className={`relative inline-flex h-6 w-11 shrink-0 cursor-pointer rounded-full border-2 border-transparent transition-colors duration-200 ease-in-out focus:outline-none focus:ring-2 focus:ring-[#1D4ED8] focus:ring-offset-2 ${
              maskingEnabled ? "bg-[#1D4ED8]" : "bg-slate-300"
            }`}
          >
            <span
              className={`pointer-events-none inline-block h-5 w-5 transform rounded-full bg-white shadow transition duration-200 ease-in-out ${
                maskingEnabled ? "translate-x-5" : "translate-x-0"
              }`}
            />
          </button>
          <span className="font-mono text-xs font-semibold text-[#0F172A]">
            {maskingEnabled ? "SAFE-MASK ON" : "MASKING OFF"}
          </span>
        </div>
        <p className="mt-2 text-xs text-[#475569]">
          {report.structure_summary?.equations_masked ?? report.masking_stats.equation_count} eq &middot;{" "}
          {report.structure_summary?.tables_masked ?? 0} tables &middot;{" "}
          {report.structure_summary?.figures_masked ?? 0} figs &middot;{" "}
          {report.structure_summary?.quotes_masked ?? report.masking_stats.quoted_span_count} quotes
        </p>
      </div>
    </div>
  );
}
