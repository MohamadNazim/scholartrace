from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, Field


class MaskingItem(BaseModel):
    id: str
    section: str
    category: Literal["equation", "dataset_token", "quoted_span"]
    text: str
    start_char: int
    end_char: int


class MaskingStats(BaseModel):
    total_masked_count: int = 0
    equation_count: int = 0
    dataset_token_count: int = 0
    quoted_span_count: int = 0
    unmasked_penalty_delta: float = 0.0
    masked_items: List[MaskingItem] = Field(default_factory=list)


ElementType = Literal["PROSE", "HEADING", "TABLE", "FIGURE", "EQUATION", "REFERENCE"]


class DocumentElement(BaseModel):
    element_type: ElementType
    section: str
    text: str
    start_char: int = 0
    end_char: int = 0


class StructureSummary(BaseModel):
    prose_sections: int = 0
    tables_masked: int = 0
    figures_masked: int = 0
    equations_masked: int = 0
    quotes_masked: int = 0


class ParsedSection(BaseModel):
    name: str
    text: str
    masked_text: str
    word_count: int
    start_char: int
    end_char: int


class ParsedDocument(BaseModel):
    title: str = "Untitled Manuscript"
    raw_text: str
    masked_text: str
    page_count: int = 1
    avg_chars_per_page: float = 0.0
    scanned_pdf_detected: bool = False
    ocr_applied: bool = False
    two_column_detected: bool = False
    total_words: int = 0
    sections: List[ParsedSection] = Field(default_factory=list)
    elements: List[DocumentElement] = Field(default_factory=list)
    structure_summary: StructureSummary = Field(default_factory=StructureSummary)
    masking_stats: MaskingStats = Field(default_factory=MaskingStats)
    grobid_linked_refs: List[str] = Field(default_factory=list)
    grobid_citations: List[Dict[str, Any]] = Field(default_factory=list)


class PlagiarismMatch(BaseModel):
    id: str
    section: str
    span_text: str
    start_char: int
    end_char: int
    match_type: Literal["verbatim", "paraphrase"]
    lexical_score: float = Field(ge=0.0, le=1.0)
    semantic_score: float = Field(ge=0.0, le=1.0)
    source_title: str
    source_authors: List[str] = Field(default_factory=list)
    source_year: Optional[int] = None
    source_doi: Optional[str] = None
    source_url: Optional[str] = None
    is_masked_boilerplate: bool = False
    possible_self_match: bool = False
    agent_note: Optional[str] = None
    agent_verdict: Optional[str] = None
    remediation_suggestion: Optional[str] = None
    resolved: bool = False


class ReplacementSuggestion(BaseModel):
    title: str
    authors: List[str] = Field(default_factory=list)
    year: Optional[int] = None
    doi: Optional[str] = None
    url: Optional[str] = None
    relevance_note: str = ""


class ReferenceEntry(BaseModel):
    ref_id: str
    raw_text: str
    doi: Optional[str] = None
    extracted_title: Optional[str] = None
    extracted_authors: List[str] = Field(default_factory=list)
    extracted_year: Optional[int] = None
    source_category: Literal["scholarly", "non_doi_source", "book_or_chapter", "software_or_dataset"] = "scholarly"
    status: Literal["verified", "mismatch", "ghost", "non_doi_source", "book_or_chapter", "software_or_dataset", "unverified_rate_limited", "unverified_timeout"]
    status_reason: str = ""
    style_errors: List[str] = Field(default_factory=list)
    verified_title: Optional[str] = None
    verified_authors: List[str] = Field(default_factory=list)
    verified_year: Optional[int] = None
    verified_url: Optional[str] = None
    corrected_apa: Optional[str] = None
    corrected_ieee: Optional[str] = None
    bibtex: Optional[str] = None
    replacement_suggestions: List[ReplacementSuggestion] = Field(default_factory=list)
    replaced_with_doi: Optional[str] = None


class CitationIssue(BaseModel):
    id: str
    issue_type: Literal[
        "ghost",
        "mismatch",
        "orphan_in_text",
        "unused_reference",
        "style_error",
    ]
    severity: Literal["high", "medium", "low"]
    citation_marker: str
    section: str = "References"
    message: str
    ref_id: Optional[str] = None
    start_char: Optional[int] = None
    end_char: Optional[int] = None
    suggestions: List[ReplacementSuggestion] = Field(default_factory=list)


class SectionStyleMetric(BaseModel):
    section: str
    word_count: int
    perplexity: float
    burstiness: float
    lexical_diversity: float
    z_perplexity: float = 0.0
    z_burstiness: float = 0.0
    neural_prob: Optional[float] = None
    flagged_drift: bool = False
    reason: Optional[str] = None


class AIHighlightSpan(BaseModel):
    id: str
    section: str
    span_text: str
    reason: str


class AIStylometryResult(BaseModel):
    ai_status: Literal[
        "analyzed",
        "short_text_low_confidence",
        "insufficient_text",
        "skipped_short_text",
        "fallback_heuristic",
    ]
    ai_risk_score: Optional[float] = Field(default=None, ge=0.0, le=100.0)
    verdict_label: str = "Consistent Voice"
    peak_section_ai: Optional[float] = None
    intra_document_voice_drift: bool = False
    trigger_reason: str = "Normal human-like variance"
    paper_wide_ai_risk: bool = False
    drift_detected: bool = False
    cliche_count: int = 0
    cliche_hits: List[str] = Field(default_factory=list)
    ai_highlight_spans: List[AIHighlightSpan] = Field(default_factory=list)
    mean_perplexity: float = 0.0
    std_perplexity: float = 0.0
    mean_burstiness: float = 0.0
    std_burstiness: float = 0.0
    section_metrics: List[SectionStyleMetric] = Field(default_factory=list)


class AgentSpanAnalysis(BaseModel):
    span_id: str
    paraphrase_assessment: str
    claim_alignment: str
    remediation_advice: str
    confidence: float = Field(ge=0.0, le=1.0)


class AgentLayerResult(BaseModel):
    agent_mode: Literal["langgraph_ollama", "langgraph_gemini", "deterministic_fallback"]
    model_used: Optional[str] = None
    fallback_reason: Optional[str] = None
    analyses: List[AgentSpanAnalysis] = Field(default_factory=list)


class MissingElementItem(BaseModel):
    element: str
    status: Literal["present", "missing", "optional_missing"]
    severity: Literal["critical", "warning", "info"] = "info"
    detail: str


class LayoutIssueItem(BaseModel):
    id: str
    severity: Literal["critical", "warning", "info"]
    category: str
    page: Optional[int] = None
    title: str
    detail: str
    snippet: Optional[str] = None
    fix: str


class AuditReport(BaseModel):
    job_id: str
    filename: str
    citation_style: Literal["ieee", "apa7"]
    detected_style: Literal["IEEE", "APA 7th", "Author-Year (Conference)", "Harvard (Author-Year)"] = "IEEE"
    originality_score: Optional[float] = Field(default=None, ge=0.0, le=100.0)
    raw_originality_score: Optional[float] = Field(default=None, ge=0.0, le=100.0)
    unmasked_originality_score: Optional[float] = Field(default=None, ge=0.0, le=100.0)
    ai_risk_score: Optional[float] = Field(default=None, ge=0.0, le=100.0)
    citation_health_score: Optional[float] = Field(default=None, ge=0.0, le=100.0)
    readiness_score: Optional[float] = Field(default=None, ge=0.0, le=100.0)
    scanned_pdf_detected: bool = False
    ocr_applied: bool = False
    two_column_detected: bool = False
    total_words: int = 0
    sections: List[ParsedSection] = Field(default_factory=list)
    structure_summary: StructureSummary = Field(default_factory=StructureSummary)
    masking_stats: MaskingStats = Field(default_factory=MaskingStats)
    grobid_linked_refs: List[str] = Field(default_factory=list)
    plagiarism_matches: List[PlagiarismMatch] = Field(default_factory=list)
    references: List[ReferenceEntry] = Field(default_factory=list)
    citation_issues: List[CitationIssue] = Field(default_factory=list)
    missing_elements: List[MissingElementItem] = Field(default_factory=list)
    layout_issues: List[LayoutIssueItem] = Field(default_factory=list)
    ai_stylometry: AIStylometryResult
    agent_layer: AgentLayerResult
    raw_text: str = ""
    warnings: List[str] = Field(default_factory=list)
    stage_timings: Optional[Dict[str, float]] = None


class JobStatusResponse(BaseModel):
    job_id: str
    status: Literal["running", "completed", "failed"]
    progress: int = Field(ge=0, le=100)
    stage: str
    queue_position: Optional[int] = None
    estimated_wait_seconds: Optional[int] = None
    error: Optional[str] = None
    result: Optional[AuditReport] = None


class FormatCitationRequest(BaseModel):
    doi: str
    style: Literal["apa", "ieee"] = "ieee"


class FormatCitationResponse(BaseModel):
    doi: str
    style: Literal["apa", "ieee"]
    formatted: str
    cached: bool = False
    source: str = "crossref"
