"use client";

import React, { useRef, useState } from "react";
import { AlertTriangle, CheckCircle2, ChevronDown } from "lucide-react";
import type { AuditReport, ParsedSection, PlagiarismMatch } from "@/types/audit";

interface ManuscriptViewerProps {
  report: AuditReport;
  maskingEnabled: boolean;
  selectedSpanId: string | null;
  onSelectSpan: (spanId: string) => void;
  resolvedIds: Set<string>;
  excludedSources: Set<string>;
}

function renderMaskedChips(text: string) {
  const parts = text.split(/(\[MASKED_(?:EQ|TOKEN|QUOTE)\])/g);
  return parts.map((part, idx) => {
    if (part === "[MASKED_EQ]") {
      return (
        <span
          key={idx}
          className="mx-0.5 inline-flex items-center rounded border border-slate-200 bg-slate-100 px-1.5 py-0.5 font-mono text-[11px] text-[#475569]"
          title="Equation masked from plagiarism/AI penalties"
        >
          ∑ Equation
        </span>
      );
    }
    if (part === "[MASKED_TOKEN]") {
      return (
        <span
          key={idx}
          className="mx-0.5 inline-flex items-center rounded border border-blue-100 bg-blue-50/60 px-1.5 py-0.5 font-mono text-[11px] text-[#1D4ED8]"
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
          className="mx-0.5 inline-flex items-center rounded border border-emerald-200 bg-emerald-50 px-1.5 py-0.5 font-mono text-[11px] text-[#16A34A]"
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
}: ManuscriptViewerProps) {
  const [sectionsOpen, setSectionsOpen] = useState(false);
  const [currentSectionIdx, setCurrentSectionIdx] = useState(0);
  const scrollContainerRef = useRef<HTMLDivElement | null>(null);

  const driftSections = new Set(
    report.ai_stylometry.section_metrics
      .filter((s) => s.flagged_drift)
      .map((s) => s.section.toLowerCase())
  );

  const plagSections = new Set(
    report.plagiarism_matches
      .filter((m) => !excludedSources.has((m.source_doi || m.source_title).toLowerCase()))
      .map((m) => m.section.toLowerCase())
  );

  const scrollToSection = (secName: string, idx?: number) => {
    const el = document.getElementById(`sec-${secName.replace(/\s+/g, "-").toLowerCase()}`);
    if (el) {
      el.scrollIntoView({ behavior: "smooth", block: "start" });
    }
    if (typeof idx === "number") {
      setCurrentSectionIdx(idx);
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
      const dist = Math.abs(el.getBoundingClientRect().top - containerTop - 16);
      if (dist < bestDist) {
        bestDist = dist;
        bestIdx = idx;
      }
    });
    setCurrentSectionIdx(bestIdx);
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
        // Extend cleanly to word boundary so words never split mid-word
        while (endIdx < displaySource.length && /[A-Za-z0-9.,;:)\]]/.test(displaySource[endIdx])) {
          endIdx += 1;
        }
        located.push({ kind: "plag", match: m, idx, len: endIdx - idx });
      }
    }

    for (const a of secAiSpans) {
      const cleanSpan = a.span_text.replace(/\[MASKED_(?:EQ|TOKEN|QUOTE)\]/g, "").trim();
      const probe = cleanSpan.slice(0, 40).toLowerCase();
      const idx = probe ? lowerText.indexOf(probe, 0) : -1;
      if (idx >= 0 && !located.some((e) => Math.abs(e.idx - idx) < 20)) {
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
        located.push({ kind: "ai", id: a.id, reason: a.reason, idx, len: endIdx - idx });
      }
    }

    located.sort((a, b) => a.idx - b.idx);

    const segments: React.ReactNode[] = [];
    let cursor = 0;

    located.forEach((entry, i) => {
      if (entry.idx < cursor) return;
      if (entry.idx > cursor) {
        const plain = displaySource.slice(cursor, entry.idx);
        segments.push(
          <React.Fragment key={`plain-${i}`}>
            {maskingEnabled ? renderMaskedChips(plain) : plain}
          </React.Fragment>
        );
      }
      const highlightedText = displaySource.slice(entry.idx, entry.idx + entry.len);
      if (entry.kind === "plag") {
        const { match } = entry;
        const isResolved = resolvedIds.has(match.id) || match.resolved;
        const isSelected = selectedSpanId === match.id;
        const colorClasses = isResolved
          ? "bg-emerald-50 border-b-2 border-[#16A34A] text-[#0F172A]"
          : match.match_type === "verbatim"
          ? "bg-red-50 border-b-2 border-[#DC2626] text-[#0F172A]"
          : "bg-amber-50 border-b-2 border-[#D97706] text-[#0F172A]";

        segments.push(
          <button
            key={`hl-${match.id}`}
            type="button"
            onClick={() => onSelectSpan(match.id)}
            className={`inline cursor-pointer rounded px-0.5 leading-7 text-left transition ${colorClasses} ${
              isSelected ? "ring-2 ring-[#1D4ED8] ring-offset-1" : "hover:brightness-95"
            }`}
            title={`Click to inspect ${match.match_type} match (${Math.round(
              Math.max(match.lexical_score, match.semantic_score) * 100
            )}%)`}
          >
            {maskingEnabled ? renderMaskedChips(highlightedText) : highlightedText}
          </button>
        );
      } else {
        segments.push(
          <button
            key={`ai-${entry.id}`}
            type="button"
            onClick={() => onSelectSpan(entry.id)}
            className="inline cursor-pointer rounded border-b-2 border-[#7C3AED] bg-purple-50 px-0.5 text-left leading-7 text-[#0F172A] transition hover:bg-purple-100"
            title={entry.reason}
          >
            {maskingEnabled ? renderMaskedChips(highlightedText) : highlightedText}
          </button>
        );
      }
      cursor = entry.idx + entry.len;
    });

    if (cursor < displaySource.length) {
      const tail = displaySource.slice(cursor);
      segments.push(
        <React.Fragment key="tail">
          {maskingEnabled ? renderMaskedChips(tail) : tail}
        </React.Fragment>
      );
    }

    return <div className="whitespace-pre-wrap text-[15.5px] font-medium leading-7 text-[#111827]">{segments}</div>;
  };

  const totalSections = report.sections.length;
  const activeSec = report.sections[currentSectionIdx] || report.sections[0];
  const styleBadgeText = [
    report.detected_style,
    report.two_column_detected ? "2-Col" : null,
    report.ocr_applied ? "OCR" : null,
  ]
    .filter(Boolean)
    .join(" · ");

  return (
    <div className="flex h-full flex-col overflow-hidden rounded-2xl border border-[#DCE3EE] bg-white font-jakarta shadow-[0_1px_3px_rgba(9,13,22,0.05)]">
      {/* Clean White Toolbar */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#DCE3EE] bg-white px-4 py-3">
        <div className="relative">
          <button
            type="button"
            onClick={() => setSectionsOpen((v) => !v)}
            className="inline-flex items-center gap-1.5 rounded-lg border border-[#CBD5E1] bg-white px-3 py-1.5 text-[13px] font-bold text-[#090D16] transition hover:bg-[#F8FAFC]"
          >
            <span>Sections ({totalSections})</span>
            <ChevronDown className="h-4 w-4 text-[#090D16]" />
          </button>
          {sectionsOpen && (
            <div className="absolute left-0 z-20 mt-1.5 max-h-72 w-72 overflow-y-auto rounded-xl border border-[#DCE3EE] bg-white p-1.5 shadow-md">
              {report.sections.map((sec, idx) => {
                const key = sec.name.toLowerCase();
                const hasDrift = driftSections.has(key);
                const hasPlag = plagSections.has(key);
                return (
                  <button
                    key={`${sec.name}-${idx}`}
                    type="button"
                    onClick={() => {
                      scrollToSection(sec.name, idx);
                      setSectionsOpen(false);
                    }}
                    className="flex w-full items-center justify-between rounded-lg px-2.5 py-2 text-left text-[13px] font-semibold text-[#090D16] transition hover:bg-[#F3F6FA]"
                  >
                    <span className="truncate pr-2">
                      {idx + 1}. {sec.name}
                    </span>
                    <span className="flex shrink-0 items-center gap-1.5">
                      {hasPlag && (
                        <span
                          className="h-2 w-2 rounded-full bg-[#DC2626]"
                          title="Similarity match"
                        />
                      )}
                      {hasDrift && (
                        <span
                          className="h-2 w-2 rounded-full bg-[#7C3AED]"
                          title="AI voice drift"
                        />
                      )}
                      {!hasPlag && !hasDrift && (
                        <span className="h-2 w-2 rounded-full bg-[#10B981]" />
                      )}
                    </span>
                  </button>
                );
              })}
            </div>
          )}
        </div>

        <span className="rounded-lg bg-[#EFF6FF] px-3 py-1 text-[12.5px] font-bold text-[#1D4ED8]">
          {styleBadgeText}
        </span>
      </div>

      {/* Scanned PDF Warning Banner */}
      {report.scanned_pdf_detected && (
        <div className="mx-4 mt-3 flex items-center gap-2 rounded-lg border border-amber-300 bg-amber-50 px-3 py-2 text-[13px] font-semibold text-[#090D16]">
          <AlertTriangle className="h-4 w-4 shrink-0 text-[#D97706]" />
          <span>
            Low extractable text (&lt;100 chars/page). This PDF appears scanned or image-only.
          </span>
        </div>
      )}

      {/* Scrollable Manuscript Body */}
      <div
        ref={scrollContainerRef}
        onScroll={handleScroll}
        className="max-h-[680px] flex-1 space-y-5 overflow-y-auto p-5"
      >
        {report.sections.map((sec, idx) => {
          const isDrifted = driftSections.has(sec.name.toLowerCase());
          const secMatches = report.plagiarism_matches.filter(
            (m) => m.section.toLowerCase() === sec.name.toLowerCase()
          );
          const allResolved =
            secMatches.length > 0 && secMatches.every((m) => resolvedIds.has(m.id) || m.resolved);

          return (
            <section
              key={`sec-card-${sec.name}-${idx}`}
              id={`sec-${sec.name.replace(/\s+/g, "-").toLowerCase()}`}
              className={`rounded-xl border p-5 transition ${
                isDrifted
                  ? "border-purple-200 bg-purple-50/40"
                  : "border-[#DCE3EE] bg-white"
              }`}
            >
              <div className="mb-3 flex flex-wrap items-center justify-between gap-2 border-b border-[#F1F5F9] pb-2.5">
                <h3 className="text-[13px] font-extrabold uppercase tracking-wider text-[#090D16]">
                  SECTION {idx + 1} &middot; {sec.name}
                </h3>
                <div className="flex items-center gap-2">
                  <span className="rounded-md bg-[#F1F5F9] px-2.5 py-0.5 font-jmono text-[12px] font-semibold tabular-nums text-[#1E293B]">
                    {sec.word_count.toLocaleString()} words
                  </span>
                  {isDrifted && (
                    <span className="rounded-md bg-purple-100 px-2.5 py-0.5 text-[11.5px] font-bold text-[#6D28D9]">
                      Voice Drift
                    </span>
                  )}
                  {allResolved && (
                    <span className="inline-flex items-center gap-1 rounded-md bg-emerald-100 px-2.5 py-0.5 text-[11.5px] font-bold text-[#047857]">
                      <CheckCircle2 className="h-3.5 w-3.5" /> Resolved
                    </span>
                  )}
                </div>
              </div>
              {renderSectionBody(sec)}
            </section>
          );
        })}
      </div>

      {/* Crisp Sticky Section Indicator */}
      {activeSec && (
        <div className="border-t border-[#DCE3EE] bg-[#F8FAFC] px-4 py-2.5 text-[12.5px] font-bold text-[#090D16]">
          Section {currentSectionIdx + 1} of {totalSections} &middot; {activeSec.name}
        </div>
      )}
    </div>
  );
}
