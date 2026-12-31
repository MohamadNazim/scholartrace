export interface MaskingItem {
  id: string;
  section: string;
  category: "equation" | "dataset_token" | "quoted_span";
  text: string;
  start_char: number;
  end_char: number;
}

export interface MaskingStats {
  total_masked_count: number;
  equation_count: number;
  dataset_token_count: number;
  quoted_span_count: number;
  unmasked_penalty_delta: number;
  masked_items: MaskingItem[];
}

export interface StructureSummary {
  prose_sections: number;
  tables_masked: number;
  figures_masked: number;
  equations_masked: number;
  quotes_masked: number;
}

export interface ParsedSection {
  name: string;
  text: string;
  masked_text: string;
  word_count: number;
  start_char: number;
  end_char: number;
}

export interface PlagiarismMatch {
  id: string;
  section: string;
  span_text: string;
  start_char: number;
  end_char: number;
  match_type: "verbatim" | "paraphrase";
  lexical_score: number;
  semantic_score: number;
  source_title: string;
  source_authors: string[];
  source_year?: number | null;
  source_doi?: string | null;
  source_url?: string | null;
  is_masked_boilerplate: boolean;
  possible_self_match?: boolean;
  agent_note?: string | null;
  agent_verdict?: string | null;
  remediation_suggestion?: string | null;
  resolved: boolean;
}

export interface ReplacementSuggestion {
  title: string;
  authors: string[];
  year?: number | null;
  doi?: string | null;
  url?: string | null;
  relevance_note: string;
}

export interface ReferenceEntry {
  ref_id: string;
  raw_text: string;
  doi?: string | null;
  extracted_title?: string | null;
  extracted_authors: string[];
  extracted_year?: number | null;
  source_category?: "scholarly" | "non_doi_source" | "book_or_chapter" | "software_or_dataset";
  status: "verified" | "mismatch" | "ghost" | "non_doi_source" | "book_or_chapter" | "software_or_dataset" | "unverified_rate_limited" | "unverified_timeout";
  status_reason: string;
  style_errors: string[];
  verified_title?: string | null;
  verified_authors: string[];
  verified_year?: number | null;
  verified_url?: string | null;
  corrected_apa?: string | null;
  corrected_ieee?: string | null;
  bibtex?: string | null;
  replacement_suggestions: ReplacementSuggestion[];
  replaced_with_doi?: string | null;
}

export interface CitationIssue {
  id: string;
  issue_type: "ghost" | "mismatch" | "orphan_in_text" | "unused_reference" | "style_error";
  severity: "high" | "medium" | "low";
  citation_marker: string;
  section: string;
  message: string;
  ref_id?: string | null;
  start_char?: number | null;
  end_char?: number | null;
  suggestions: ReplacementSuggestion[];
}

export interface SectionStyleMetric {
  section: string;
  word_count: number;
  perplexity: number;
  burstiness: number;
  lexical_diversity: number;
  z_perplexity: number;
  z_burstiness: number;
  flagged_drift: boolean;
  reason?: string | null;
}

export interface AIHighlightSpan {
  id: string;
  section: string;
  span_text: string;
  reason: string;
}

export interface AIStylometryResult {
  ai_status:
    | "analyzed"
    | "short_text_low_confidence"
    | "insufficient_text"
    | "skipped_short_text"
    | "fallback_heuristic";
  ai_risk_score: number | null;
  verdict_label?: string;
  peak_section_ai?: number | null;
  intra_document_voice_drift?: boolean;
  trigger_reason: string;
  paper_wide_ai_risk: boolean;
  drift_detected: boolean;
  cliche_count?: number;
  cliche_hits?: string[];
  ai_highlight_spans?: AIHighlightSpan[];
  mean_perplexity: number;
  std_perplexity: number;
  mean_burstiness: number;
  std_burstiness: number;
  section_metrics: SectionStyleMetric[];
}

export interface AgentSpanAnalysis {
  span_id: string;
  paraphrase_assessment: string;
  claim_alignment: string;
  remediation_advice: string;
  confidence: number;
}

export interface AgentLayerResult {
  agent_mode: "langgraph_ollama" | "langgraph_gemini" | "deterministic_fallback";
  model_used?: string | null;
  fallback_reason?: string | null;
  analyses: AgentSpanAnalysis[];
}

export interface MissingElementItem {
  element: string;
  status: "present" | "missing" | "optional_missing";
  severity: "critical" | "warning" | "info";
  detail: string;
}

export interface LayoutIssueItem {
  id: string;
  severity: "critical" | "warning" | "info";
  category: string;
  page?: number | null;
  title: string;
  detail: string;
  snippet?: string | null;
  fix: string;
}

export interface AuditReport {
  job_id: string;
  filename: string;
  citation_style: "ieee" | "apa7";
  detected_style?: "IEEE" | "APA 7th" | "Author-Year (Conference)" | "Harvard (Author-Year)";
  originality_score: number | null;
  raw_originality_score?: number | null;
  unmasked_originality_score: number | null;
  ai_risk_score: number | null;
  citation_health_score: number | null;
  readiness_score?: number | null;
  scanned_pdf_detected: boolean;
  ocr_applied?: boolean;
  two_column_detected: boolean;
  total_words: number;
  sections: ParsedSection[];
  structure_summary?: StructureSummary;
  masking_stats: MaskingStats;
  plagiarism_matches: PlagiarismMatch[];
  references: ReferenceEntry[];
  citation_issues: CitationIssue[];
  missing_elements?: MissingElementItem[];
  layout_issues?: LayoutIssueItem[];
  ai_stylometry: AIStylometryResult;
  agent_layer: AgentLayerResult;
  raw_text: string;
  warnings: string[];
}

export interface JobStatusResponse {
  job_id: string;
  status: "running" | "completed" | "failed";
  progress: number;
  stage: string;
  queue_position?: number | null;
  estimated_wait_seconds?: number | null;
  error?: string | null;
  result?: AuditReport | null;
}
