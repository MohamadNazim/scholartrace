"use client";

import React from "react";
import { AlertTriangle, CheckCircle2, FileText } from "lucide-react";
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
  const driftSections = new Set(
    report.ai_stylometry.section_metrics
      .filter((s) => s.flagged_drift)
      .map((s) => s.section.toLowerCase())
  );

  const scrollToSection = (secName: string) => {
    const el = document.getElementById(`sec-${secName.replace(/\s+/g, "-").toLowerCase()}`);
    if (el) {
      el.scrollIntoView({ behavior: "smooth", block: "start" });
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
        <p className="whitespace-pre-wrap text-sm leading-7 text-[#0F172A]">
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

    return <div className="whitespace-pre-wrap text-sm leading-7 text-[#0F172A]">{segments}</div>;
  };

  return (
    <div className="flex h-full flex-col rounded-xl border border-slate-200 bg-white shadow-sm">
      {/* Header + Section Jump Pills */}
      <div className="border-b border-slate-200 p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <FileText className="h-4 w-4 text-[#1D4ED8]" />
            <h2 className="text-sm font-semibold text-[#0F172A]">Annotated Manuscript</h2>
            {report.two_column_detected && (
              <span className="rounded-full bg-blue-50 px-2 py-0.5 font-mono text-[11px] font-medium text-[#1D4ED8]">
                2-Col Sorted
              </span>
            )}
            {report.ocr_applied && (
              <span className="rounded-full bg-emerald-50 px-2 py-0.5 font-mono text-[11px] font-medium text-[#16A34A]">
                OCR Applied
              </span>
            )}
          </div>
          <div className="flex items-center gap-3 text-[11px] text-[#475569]">
            <span className="flex items-center gap-1">
              <span className="h-2.5 w-2.5 rounded-sm bg-[#DC2626]" /> Verbatim
            </span>
            <span className="flex items-center gap-1">
              <span className="h-2.5 w-2.5 rounded-sm bg-[#D97706]" /> Paraphrase
            </span>
            <span className="flex items-center gap-1">
              <span className="h-2.5 w-2.5 rounded-sm bg-[#7C3AED]" /> AI Drift
            </span>
            <span className="flex items-center gap-1">
              <span className="h-2.5 w-2.5 rounded-sm bg-[#16A34A]" /> Resolved
            </span>
          </div>
        </div>

        <div className="mt-3 flex flex-wrap gap-1.5">
          {report.sections.map((sec, idx) => {
            const hasDrift = driftSections.has(sec.name.toLowerCase());
            return (
              <button
                key={`${sec.name}-${idx}`}
                type="button"
                onClick={() => scrollToSection(sec.name)}
                className={`rounded-full border px-2.5 py-1 text-xs font-medium transition ${
                  hasDrift
                    ? "border-purple-200 bg-purple-50 text-[#7C3AED] hover:bg-purple-100"
                    : "border-slate-200 bg-slate-50 text-[#475569] hover:border-slate-300 hover:text-[#0F172A]"
                }`}
              >
                {sec.name}
              </button>
            );
          })}
        </div>
      </div>

      {/* Scanned PDF Warning Banner */}
      {report.scanned_pdf_detected && (
        <div className="mx-4 mt-3 flex items-center gap-2 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900">
          <AlertTriangle className="h-4 w-4 shrink-0 text-[#D97706]" />
          <span>
            Low extractable text (&lt;100 chars/page). This PDF appears scanned or image-only.
          </span>
        </div>
      )}

      {/* Scrollable Manuscript Body */}
      <div className="max-h-[680px] flex-1 space-y-6 overflow-y-auto p-5">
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
              className={`rounded-lg border p-4 transition ${
                isDrifted
                  ? "border-purple-200 bg-purple-50/30"
                  : "border-slate-100 bg-[#F8FAFC]/50"
              }`}
            >
              <div className="mb-2 flex items-center justify-between">
                <h3 className="text-xs font-bold uppercase tracking-wider text-[#0F172A]">
                  {sec.name}
                </h3>
                <div className="flex items-center gap-2">
                  <span className="font-mono text-[11px] text-[#475569]">
                    {sec.word_count} words
                  </span>
                  {isDrifted && (
                    <span className="rounded bg-purple-100 px-2 py-0.5 text-[11px] font-semibold text-[#7C3AED]">
                      AI Style Drift
                    </span>
                  )}
                  {allResolved && (
                    <span className="inline-flex items-center gap-1 rounded bg-emerald-100 px-2 py-0.5 text-[11px] font-semibold text-[#16A34A]">
                      <CheckCircle2 className="h-3 w-3" /> Resolved
                    </span>
                  )}
                </div>
              </div>
              {renderSectionBody(sec)}
            </section>
          );
        })}
      </div>
    </div>
  );
}
