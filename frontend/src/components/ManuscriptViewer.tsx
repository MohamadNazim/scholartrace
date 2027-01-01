"use client";

import React, { useRef } from "react";
import { AlertTriangle, ArrowLeft, ArrowRight } from "lucide-react";
import type { AuditReport, ParsedSection, PlagiarismMatch } from "@/types/audit";

interface ManuscriptViewerProps {
  report: AuditReport;
  maskingEnabled: boolean;
  selectedSpanId: string | null;
  onSelectSpan: (spanId: string) => void;
  resolvedIds: Set<string>;
  excludedSources: Set<string>;
  activeSectionIdx: number;
  onSectionChange: (idx: number) => void;
}

function renderMaskedChips(text: string) {
  const parts = text.split(/(\[MASKED_(?:EQ|TOKEN|QUOTE)\])/g);
  return parts.map((part, idx) => {
    if (part === "[MASKED_EQ]") {
      return (
        <span
          key={idx}
          className="mx-0.5 inline-flex items-center rounded border border-[#E5E7EB] bg-[#F8FAFC] px-1.5 py-0.5 text-[11px] font-semibold text-[#334155]"
          title="Equation masked from plagiarism/AI penalties"
        >
          &sum; Equation
        </span>
      );
    }
    if (part === "[MASKED_TOKEN]") {
      return (
        <span
          key={idx}
          className="mx-0.5 inline-flex items-center rounded border border-[#DCE3EE] bg-[#EFF6FF] px-1.5 py-0.5 text-[11px] font-semibold text-[#1D4ED8]"
          title="Standard dataset/benchmark token masked"
        >
          # Benchmark
        </span>
      );
    }
    if (part === "[MASKED_QUOTE]") {
      return (
        <span
          key={idx}
          className="mx-0.5 inline-flex items-center rounded border border-emerald-200 bg-emerald-50 px-1.5 py-0.5 text-[11px] font-semibold text-[#047857]"
          title="Properly quoted span masked"
        >
          &ldquo;Quote&rdquo;
        </span>
      );
    }
    return <React.Fragment key={idx}>{part}</React.Fragment>;
  });
}

export default function ManuscriptViewer({
  report,
  maskingEnabled,
  selectedSpanId,
  onSelectSpan,
  resolvedIds,
  excludedSources,
  activeSectionIdx,
  onSectionChange,
}: ManuscriptViewerProps) {
  const scrollContainerRef = useRef<HTMLDivElement | null>(null);

  const driftSections = new Set(
    report.ai_stylometry.section_metrics
      .filter((s) => s.flagged_drift)
      .map((s) => s.section.toLowerCase())
  );

  const scrollToSectionIdx = (idx: number) => {
    const clamped = Math.max(0, Math.min(report.sections.length - 1, idx));
    const sec = report.sections[clamped];
    if (!sec) return;
    onSectionChange(clamped);
    const el = document.getElementById(`sec-${sec.name.replace(/\s+/g, "-").toLowerCase()}`);
    if (el) {
      el.scrollIntoView({ behavior: "smooth", block: "start" });
    }
  };

  const handleScroll = () => {
    const container = scrollContainerRef.current;
    if (!container || report.sections.length === 0) return;
    const containerTop = container.getBoundingClientRect().top;
    let bestIdx = 0;
    let bestDist = Infinity;
    report.sections.forEach((sec, idx) => {
      const el = document.getElementById(`sec-${sec.name.replace(/\s+/g, "-").toLowerCase()}`);
      if (!el) return;
      const dist = Math.abs(el.getBoundingClientRect().top - containerTop - 24);
      if (dist < bestDist) {
        bestDist = dist;
        bestIdx = idx;
      }
    });
    if (bestIdx !== activeSectionIdx) {
      onSectionChange(bestIdx);
    }
  };

  const renderSectionBody = (sec: ParsedSection) => {
    const secMatches: PlagiarismMatch[] = report.plagiarism_matches.filter(
      (m) =>
        m.section.toLowerCase() === sec.name.toLowerCase() &&
        !excludedSources.has((m.source_doi || m.source_title).toLowerCase())
    );
    const secAiSpans = (report.ai_stylometry.ai_highlight_spans || []).filter(
      (a) => a.section.toLowerCase() === sec.name.toLowerCase()
    );
    const rawDisplay = maskingEnabled ? sec.masked_text : sec.text;
    const displaySource = rawDisplay.replace(/\n{3,}/g, "\n\n");

    if (secMatches.length === 0 && secAiSpans.length === 0) {
      return (
        <p className="whitespace-pre-wrap text-[15.5px] font-medium leading-7 text-[#111827]">
          {maskingEnabled ? renderMaskedChips(displaySource) : displaySource}
        </p>
      );
    }

    type HighlightEntry =
      | { kind: "plag"; match: PlagiarismMatch; idx: number; len: number }
      | { kind: "ai"; id: string; reason: string; idx: number; len: number };

    const lowerText = displaySource.toLowerCase();
    const located: HighlightEntry[] = [];

    for (const m of secMatches) {
      const cleanSpan = m.span_text.replace(/\[MASKED_(?:EQ|TOKEN|QUOTE)\]/g, "").trim();
      const probe = cleanSpan.slice(0, 40).toLowerCase();
      const idx = probe ? lowerText.indexOf(probe, 0) : -1;
      if (idx >= 0) {
        let endIdx = Math.min(displaySource.length, idx + cleanSpan.length);
        const tailProbe = cleanSpan.slice(-24).toLowerCase();
        if (tailProbe.length >= 8) {
          const tailIdx = lowerText.indexOf(tailProbe, idx);
          if (tailIdx >= idx) {
            endIdx = tailIdx + tailProbe.length;
          }
        }
        while (endIdx < displaySource.length && /[A-Za-z0-9.,;:)\]]/.test(displaySource[endIdx])) {
          endIdx += 1;
        }
        located.push({ kind: "plag", match: m, idx, len: Math.max(1, endIdx - idx) });
      }
    }

    for (const a of secAiSpans) {
      const cleanSpan = a.span_text.replace(/\[MASKED_(?:EQ|TOKEN|QUOTE)\]/g, "").trim();
      const probe = cleanSpan.slice(0, 38).toLowerCase();
      const idx = probe ? lowerText.indexOf(probe, 0) : -1;
      if (idx >= 0) {
        let endIdx = Math.min(displaySource.length, idx + cleanSpan.length);
        while (endIdx < displaySource.length && /[A-Za-z0-9.,;:)\]]/.test(displaySource[endIdx])) {
          endIdx += 1;
        }
        const overlaps = located.some((l) => idx < l.idx + l.len && endIdx > l.idx);
        if (!overlaps) {
          located.push({ kind: "ai", id: a.id, reason: a.reason, idx, len: Math.max(1, endIdx - idx) });
        }
      }
    }

    located.sort((a, b) => a.idx - b.idx);
    const segments: React.ReactNode[] = [];
    let cursor = 0;

    located.forEach((item, i) => {
      if (item.idx < cursor) return;
      if (item.idx > cursor) {
        const plain = displaySource.slice(cursor, item.idx);
        segments.push(
          <React.Fragment key={`plain-${i}`}>
            {maskingEnabled ? renderMaskedChips(plain) : plain}
          </React.Fragment>
        );
      }

      const sliceText = displaySource.slice(item.idx, item.idx + item.len);
      if (item.kind === "plag") {
        const m = item.match;
        const isResolved = resolvedIds.has(m.id) || m.resolved;
        const isSelected = selectedSpanId === m.id;
        const colorCls = isResolved
          ? "bg-emerald-50 border-b-2 border-[#10B981] text-[#047857]"
          : m.match_type === "verbatim"
          ? "bg-red-50 border-b-2 border-[#DC2626] text-[#991B1B]"
          : "bg-amber-50 border-b-2 border-[#F59E0B] text-[#92400E]";

        segments.push(
          <button
            key={`hl-${m.id}-${i}`}
            type="button"
            onClick={() => onSelectSpan(m.id)}
            className={`inline cursor-pointer rounded-sm px-0.5 text-left transition ${colorCls} ${
              isSelected ? "ring-2 ring-[#2563EB] ring-offset-1" : "hover:brightness-95"
            }`}
            title={`${m.match_type.toUpperCase()} match (${m.source_title})`}
          >
            {sliceText}
          </button>
        );
      } else {
        segments.push(
          <span
            key={`ai-${item.id}-${i}`}
            className="inline rounded-sm border-b-2 border-[#F59E0B] bg-amber-50/70 px-0.5 text-[#0B1120]"
            title={item.reason}
          >
            {sliceText}
          </span>
        );
      }

      cursor = item.idx + item.len;
    });

    if (cursor < displaySource.length) {
      const tail = displaySource.slice(cursor);
      segments.push(
        <React.Fragment key="tail">
          {maskingEnabled ? renderMaskedChips(tail) : tail}
        </React.Fragment>
      );
    }

    return (
      <div className="whitespace-pre-wrap text-[15.5px] font-medium leading-7 text-[#111827]">
        {segments}
      </div>
    );
  };

  const totalSections = report.sections.length;
  const clampedIdx = Math.max(0, Math.min(totalSections - 1, activeSectionIdx));

  return (
    <div className="flex h-full flex-col bg-white font-jakarta">
      {/* Scanned PDF Warning Banner */}
      {report.scanned_pdf_detected && (
        <div className="mx-6 mt-4 flex items-center gap-2 rounded-lg border border-amber-300 bg-amber-50 px-3.5 py-2.5 text-[13px] font-semibold text-[#0B1120] sm:mx-10">
          <AlertTriangle className="h-4 w-4 shrink-0 text-[#D97706]" />
          <span>
            Low extractable text (&lt;100 chars/page). This PDF appears scanned or image-only.
          </span>
        </div>
      )}

      {/* Box-Free Pure-White Editorial Reading Surface */}
      <div
        ref={scrollContainerRef}
        onScroll={handleScroll}
        className="flex-1 space-y-9 overflow-y-auto px-5 py-6 sm:px-10 sm:py-8"
      >
        {report.sections.map((sec, idx) => {
          const isDrifted = driftSections.has(sec.name.toLowerCase());
          return (
            <section
              key={`sec-canvas-${sec.name}-${idx}`}
              id={`sec-${sec.name.replace(/\s+/g, "-").toLowerCase()}`}
              className="scroll-mt-6 border-b border-[#F1F5F9] pb-8 last:border-b-0"
            >
              <div className="mb-3 flex flex-wrap items-baseline justify-between gap-2">
                <h2 className="text-[17px] font-extrabold tracking-tight text-[#0B1120]">
                  {sec.name}
                </h2>
                <div className="flex items-center gap-2">
                  {isDrifted && (
                    <span className="rounded bg-amber-100 px-2 py-0.5 text-[11.5px] font-bold text-[#B45309]">
                      Review
                    </span>
                  )}
                  <span className="text-[12.5px] font-semibold text-[#334155]">
                    {sec.word_count.toLocaleString()} words
                  </span>
                </div>
              </div>
              {renderSectionBody(sec)}
            </section>
          );
        })}
      </div>

      {/* Bottom Section Switcher (Section X of N) */}
      {totalSections > 0 && (
        <div className="flex items-center justify-between border-t border-[#E5E7EB] bg-white px-5 py-3 sm:px-10">
          <span className="text-[13px] font-bold text-[#0B1120]">
            Section {clampedIdx + 1} of {totalSections}
          </span>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => scrollToSectionIdx(clampedIdx - 1)}
              disabled={clampedIdx <= 0}
              aria-label="Previous section"
              className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-[#E5E7EB] bg-white text-[#0B1120] transition hover:bg-[#F8FAFC] disabled:cursor-not-allowed disabled:text-[#CBD5E1]"
            >
              <ArrowLeft className="h-4 w-4" />
            </button>
            <button
              type="button"
              onClick={() => scrollToSectionIdx(clampedIdx + 1)}
              disabled={clampedIdx >= totalSections - 1}
              aria-label="Next section"
              className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-[#E5E7EB] bg-white text-[#0B1120] transition hover:bg-[#F8FAFC] disabled:cursor-not-allowed disabled:text-[#CBD5E1]"
            >
              <ArrowRight className="h-4 w-4" />
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
