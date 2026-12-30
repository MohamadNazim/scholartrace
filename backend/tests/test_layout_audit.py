from __future__ import annotations

import fitz
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import BaseDocTemplate, Frame, PageBreak, PageTemplate, Paragraph, Table, TableStyle

from services.ai_detector import analyze_ai_stylometry
from services.citation_audit import audit_citations, detect_citation_style
from services.layout_audit import audit_layout
from services.parser import parse_document
from services.plagiarism import detect_plagiarism


def _build_pdf_bytes(build_fn) -> bytes:
    import tempfile
    from pathlib import Path

    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
        tmp_path = Path(tmp.name)
    try:
        build_fn(tmp_path)
        return tmp_path.read_bytes()
    finally:
        tmp_path.unlink(missing_ok=True)


def test_run_in_abstract_and_crushed_headings_compute_all_scores():
    def _gen(path):
        doc = BaseDocTemplate(str(path), pagesize=letter)
        doc.addPageTemplates([PageTemplate(id="p", frames=[Frame(0.75 * inch, 0.75 * inch, letter[0] - 1.5 * inch, letter[1] - 1.5 * inch)])])
        styles = getSampleStyleSheet()
        b = ParagraphStyle("B", parent=styles["Normal"], fontSize=10, leading=13, spaceAfter=6)
        story = [
            Paragraph("Adaptive Telemetry Compression for Microgrids", styles["Title"]),
            Paragraph(
                "Abstract—Field deployments of microgrid telemetry sensors rarely behave like laboratory benchmarks. "
                "Clock skew between distributed nodes widens under thermal drift, requiring adaptive quantization schedules [1].",
                b,
            ),
            Paragraph(
                "1. INTRODUCTION 1.1 Operational Context Sensors fail unpredictably when enclosures sit near switchgear, and battery chemistry degrades faster in winter! "
                "Over fourteen weeks of rooftop trials across municipal substations, we logged distinct failure modes that discrete simulators missed. "
                "Could a simpler local threshold outperform a heavyweight cloud pipeline during coastal storms? "
                "Our measurements suggest yes—provided calibration runs after every thermal cycle rather than once at factory assembly. "
                "Technicians inspected outlier units by hand before trusting aggregated telemetry [1]. "
                "In practice, static schedules break down during summer heatwaves because thermal expansion shifts oscillator frequencies faster than naive firmware loops expect. "
                "Maintenance crews carry spare desiccant packs alongside their oscilloscopes when servicing coastal feeders.",
                b,
            ),
            Paragraph("References", styles["Heading2"]),
            Paragraph('[1] A. Vaswani et al., "Attention Is All You Need," 2017, doi: 10.48550/arXiv.1706.03762.', b),
        ]
        doc.build(story)

    pdf_bytes = _build_pdf_bytes(_gen)
    parsed = parse_document(pdf_bytes=pdf_bytes, use_grobid=False)
    prose_only = "\n".join(s.text for s in parsed.sections if s.name.lower() != "references")
    style = detect_citation_style(prose_only)

    _, orig_score, _ = detect_plagiarism(parsed.sections, use_network=False)
    ai_res = analyze_ai_stylometry(parsed.sections)
    _, _, cit_health = audit_citations(parsed.sections, citation_style=style, use_network=False)
    _, layout_issues, readiness = audit_layout(parsed, pdf_bytes=pdf_bytes, detected_style="IEEE")

    assert orig_score is not None
    assert ai_res.ai_risk_score is not None
    assert cit_health is not None
    assert readiness is not None
    assert any(i.category == "Crushed Headings" for i in layout_issues)


def test_layout_audit_catches_all_defects_and_missing_elements():
    def _gen(path):
        doc = fitz.open()
        # Page 1: No author block, duplicate Index Terms, mixed IEEE + APA, Orseau&Armstrong, Fig. 4 before Fig. 1, missing Fig. 2 caption, doubled page 11
        p1 = doc.new_page(width=612, height=792)
        p1.insert_text((72, 72), "Blind Submission Title Without Authors", fontsize=14)
        p1.insert_text((72, 105), "Abstract", fontsize=12)
        p1.insert_text((72, 125), "Index Terms—telemetry, grids, compression.", fontsize=10)
        p1.insert_text((72, 140), "Index Terms—telemetry, grids, compression.", fontsize=10)
        p1.insert_text((72, 165), "1. Introduction", fontsize=12)
        p1.insert_text((72, 185), "Prior work by Orseau&Armstrong showed stability (Vaswani et al., 2017) [1].", fontsize=10)
        p1.insert_text((72, 200), "[22] proposed an alternative pipeline for Figure 2.", fontsize=10)
        p1.insert_text((72, 220), "Fig. 4: Out-of-order early figure caption.", fontsize=9)
        p1.insert_text((72, 240), "Table 2: First table two without grid.", fontsize=9)
        p1.insert_text((295, 760), "11", fontsize=10)

        # Page 2: Fig. 1 (out of order after Fig. 4), duplicate Table 2, unreferenced Table 2, doubled page 22
        p2 = doc.new_page(width=612, height=792)
        p2.insert_text((72, 90), "2. Conclusion", fontsize=12)
        p2.insert_text((72, 115), "We conclude the evaluation in this final section.", fontsize=10)
        p2.insert_text((72, 140), "Fig. 1: Late figure one caption.", fontsize=9)
        p2.insert_text((72, 160), "Table 2: Duplicate table two caption.", fontsize=9)
        p2.insert_text((72, 190), "References", fontsize=12)
        p2.insert_text((72, 210), "[1] A. Vaswani et al., \"Attention Is All You Need,\" 2017.", fontsize=9)
        p2.insert_text((295, 760), "22", fontsize=10)

        # Page 3: doubled page 33
        p3 = doc.new_page(width=612, height=792)
        p3.insert_text((72, 90), "Appendix notes.", fontsize=10)
        p3.insert_text((295, 760), "33", fontsize=10)
        doc.save(str(path))
        doc.close()

    pdf_bytes = _build_pdf_bytes(_gen)
    parsed = parse_document(pdf_bytes=pdf_bytes, use_grobid=False)
    missing_elements, layout_issues, readiness = audit_layout(parsed, pdf_bytes=pdf_bytes, detected_style="IEEE")

    miss_map = {m.element: m for m in missing_elements}
    assert miss_map["Author & Affiliation Block"].status == "missing"
    assert miss_map["Limitations / Future Work"].status == "missing"
    assert miss_map["Unreferenced Figures / Tables"].status == "missing"
    assert miss_map["Missing Figure / Table Captions"].status == "missing"

    cats = {i.category for i in layout_issues}
    titles = " | ".join(i.title for i in layout_issues)
    assert "Mixed Citation Styles" in cats
    assert "Citation Grammar" in cats
    assert "Duplicate Metadata" in cats
    assert "Page Numbering" in cats
    assert "Spacing Glitch" in cats
    assert "Table Grid Integrity" in cats
    assert "Duplicate Table 2 caption" in titles
    assert "Out-of-order Figure 1" in titles
    assert readiness is not None and readiness < 60.0


def test_clean_well_formatted_paper_has_zero_false_layout_issues():
    def _gen(path):
        doc = BaseDocTemplate(str(path), pagesize=letter)
        doc.addPageTemplates([PageTemplate(id="p", frames=[Frame(0.75 * inch, 0.75 * inch, letter[0] - 1.5 * inch, letter[1] - 1.5 * inch)])])
        styles = getSampleStyleSheet()
        b = ParagraphStyle("B", parent=styles["Normal"], fontSize=10, leading=13, spaceAfter=6)
        tbl = Table([["Metric", "Value"], ["Latency", "4.2 ms"]], colWidths=[120, 120])
        tbl.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.5, colors.black)]))
        story = [
            Paragraph("Clean Telemetry Paper", styles["Title"]),
            Paragraph("Jane Doe, Department of Electrical Engineering, State University (jdoe@example.edu)", b),
            Paragraph("Abstract", styles["Heading2"]),
            Paragraph("This paper evaluates clean telemetry scheduling for distributed sensors.", b),
            Paragraph("Index Terms—sensors, telemetry, scheduling.", b),
            Paragraph("1. Introduction", styles["Heading2"]),
            Paragraph("As shown in Figure 1 and Table 1, our method reduces latency [1].", b),
            Paragraph("Fig. 1: Sensor latency overview.", b),
            Paragraph("2. Related Work", styles["Heading2"]),
            Paragraph("Prior work established baseline schedules [1].", b),
            Paragraph("3. Methodology", styles["Heading2"]),
            Paragraph("We calibrate clocks after every thermal cycle.", b),
            Paragraph("4. Results", styles["Heading2"]),
            Paragraph("Table 1: Measured latency across nodes.", b),
            tbl,
            Paragraph("5. Discussion and Limitations", styles["Heading2"]),
            Paragraph("Future work will extend battery endurance in winter.", b),
            Paragraph("Acknowledgements", styles["Heading2"]),
            Paragraph("Supported by University Research Grant.", b),
            Paragraph("References", styles["Heading2"]),
            Paragraph('[1] A. Vaswani et al., "Attention Is All You Need," 2017.', b),
        ]
        doc.build(story)

    pdf_bytes = _build_pdf_bytes(_gen)
    parsed = parse_document(pdf_bytes=pdf_bytes, use_grobid=False)
    missing_elements, layout_issues, readiness = audit_layout(parsed, pdf_bytes=pdf_bytes, detected_style="IEEE")

    assert len(layout_issues) == 0, [i.model_dump() for i in layout_issues]
    assert readiness == 100.0
    assert all(m.status == "present" for m in missing_elements if m.element in {"Title & Author Block", "Abstract", "Keywords / Index Terms", "Introduction", "Methodology / Methods", "Results / Analysis / Evaluation", "References"})


def test_chicago_and_mla_unnumbered_multiline_bibliography_splitting():
    def _gen_bib(path, heading, entries):
        doc = BaseDocTemplate(str(path), pagesize=letter)
        doc.addPageTemplates([PageTemplate(id="p", frames=[Frame(0.75 * inch, 0.75 * inch, letter[0] - 1.5 * inch, letter[1] - 1.5 * inch)])])
        styles = getSampleStyleSheet()
        b = ParagraphStyle("B", parent=styles["Normal"], fontSize=10, leading=13, spaceAfter=0)
        story = [
            Paragraph("1. Introduction", styles["Heading2"]),
            Paragraph("Historical synthesis (Vaswani et al. 4) and interference studies.", b),
            Paragraph(heading, styles["Heading2"]),
        ] + [Paragraph(e, b) for e in entries]
        doc.build(story)

    mla_bytes = _build_pdf_bytes(lambda p: _gen_bib(p, "Works Cited", [
        'He, Kaiming, et al. "Deep Residual Learning for Image Recognition." IEEE CVPR, 2016, pp. 770-778.',
        'Vaswani, Ashish, et al. "Attention Is All You Need." NeurIPS, 2017, pp. 5998-6008.',
    ]))
    parsed_mla = parse_document(pdf_bytes=mla_bytes, use_grobid=False)
    ref_sec_mla = next(s for s in parsed_mla.sections if s.name == "References")
    mla_lines = [ln for ln in ref_sec_mla.text.splitlines() if ln.strip()]
    assert len(mla_lines) == 2, mla_lines

    chi_bytes = _build_pdf_bytes(lambda p: _gen_bib(p, "Bibliography", [
        'MacLeod, Colin M. "Half a Century of Research on the Stroop Effect: An Integrative Review." Psychological Bulletin 109, no. 2 (1991): 163-203.',
        'Vaswani, Ashish, Noam Shazeer, and Niki Parmar. "Attention Is All You Need." Advances in Neural Information Processing Systems (2017): 5998-6008.',
    ]))
    parsed_chi = parse_document(pdf_bytes=chi_bytes, use_grobid=False)
    ref_sec_chi = next(s for s in parsed_chi.sections if s.name == "References")
    chi_lines = [ln for ln in ref_sec_chi.text.splitlines() if ln.strip()]
    assert len(chi_lines) == 2, chi_lines


def _build_docx_bytes() -> bytes:
    import io
    from docx import Document

    doc = Document()
    doc.add_heading("Distributed Sensor Calibration in Coastal Microgrids", level=0)
    doc.add_paragraph("Jane Doe, Department of Electrical Engineering")
    doc.add_heading("Abstract", level=1)
    doc.add_paragraph(
        "Field deployments of distributed coastal sensors experience thermal oscillator drift across tidal cycles. "
        "We evaluate lightweight on-node calibration schedules that bound clock skew without continuous satellite lock [1]."
    )
    doc.add_heading("1. Introduction", level=1)
    doc.add_paragraph(
        "Coastal microgrid substations operate under severe humidity and temperature swings that degrade crystal oscillators. "
        "Rather than transmitting raw waveforms over congested telemetry links, edge nodes compress measurements locally [1]. "
        "Our field measurements across fourteen weeks show that adaptive quantization preserves diagnostic fidelity."
    )
    doc.add_heading("References", level=1)
    doc.add_paragraph('[1] A. Vaswani et al., "Attention Is All You Need," Advances in Neural Information Processing Systems, 2017, doi: 10.48550/arXiv.1706.03762.')
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def test_docx_parsing_extracts_sections_and_references():
    docx_bytes = _build_docx_bytes()
    parsed = parse_document(docx_bytes=docx_bytes, use_grobid=False)
    sec_names = [s.name for s in parsed.sections]
    assert "Abstract" in sec_names
    assert "References" in sec_names
    assert parsed.total_words >= 40
    ref_sec = next(s for s in parsed.sections if s.name == "References")
    assert "Vaswani" in ref_sec.text


def test_docx_full_audit_pipeline_and_pdf_export():
    from fastapi.testclient import TestClient
    from main import app
    from models.schemas import AgentLayerResult, AuditReport, ReferenceEntry
    from services.report_export import generate_audit_pdf_bytes

    docx_bytes = _build_docx_bytes()
    parsed = parse_document(docx_bytes=docx_bytes, use_grobid=False)
    prose_only = "\n".join(s.text for s in parsed.sections if s.name.lower() not in {"references", "preamble"})
    detected_style = detect_citation_style(prose_only)
    assert detected_style == "ieee"

    ai_res = analyze_ai_stylometry(parsed.sections, use_neural=False)
    assert ai_res.ai_risk_score is None or 0.0 <= ai_res.ai_risk_score <= 100.0

    # Verify PDF report export produces valid PDF without leaked internal engine names
    sample_report = AuditReport(
        job_id="test-job-1234",
        filename="coastal_sensors.docx",
        citation_style="ieee",
        detected_style="IEEE",
        originality_score=96.5,
        ai_risk_score=ai_res.ai_risk_score,
        citation_health_score=100.0,
        readiness_score=95.0,
        total_words=parsed.total_words,
        sections=parsed.sections,
        plagiarism_matches=[],
        references=[
            ReferenceEntry(
                ref_id="ref-1",
                raw_text='[1] A. Vaswani et al., "Attention Is All You Need," 2017.',
                doi="10.48550/arXiv.1706.03762",
                status="verified",
                corrected_apa="Vaswani, A. (2017). Attention Is All You Need.",
                corrected_ieee='[1] A. Vaswani, "Attention Is All You Need," 2017.',
                bibtex="@article{vaswani2017,\n  title={Attention Is All You Need}\n}",
            )
        ],
        citation_issues=[],
        ai_stylometry=ai_res,
        agent_layer=AgentLayerResult(agent_mode="deterministic_fallback"),
    )
    pdf_bytes = generate_audit_pdf_bytes(sample_report)
    assert pdf_bytes.startswith(b"%PDF")
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    extracted = "\n".join(p.get_text("text") for p in doc)
    for forbidden in ("GROBID", "Gemini", "Groq", "OpenAlex", "CrossRef", "PyMuPDF", "RoBERTa", "GPT-2", "Semantic Scholar", "DBLP"):
        assert forbidden.lower() not in extracted.lower()

    # Verify /api/analyze rejects >15MB payloads cleanly with HTTP 413
    client = TestClient(app)
    oversized = b"%PDF-1.4\n" + (b"0" * (15 * 1024 * 1024 + 64))
    resp = client.post("/api/analyze", files={"file": ("huge.pdf", oversized, "application/pdf")})
    assert resp.status_code == 413


def test_unnumbered_two_col_bib_style_url_and_zero_scholarly_health():
    from models.schemas import CitationIssue, ReferenceEntry
    from services.citation_agent import classify_reference_category
    from services.citation_audit import _extract_references_list, compute_citation_health

    # 1. Unnumbered author-year bibliography with Initials + Surname & 4-digit years must NOT vote IEEE
    prose = "Earlier work by Lattimore and Hutter [2011] and Sutton and Barto (1998) assumes a ∈ [0, 1] at step [t]."
    ref_block = (
        "L. Orseau and S. Armstrong. Safely interruptible agents. In Proc. UAI, 2016. https://auai.org/uai2016/68.pdf\n"
        "R. S. Sutton and A. G. Barto. Reinforcement Learning: An Introduction. MIT Press, 1998.\n"
        "T. Lattimore and M. Hutter. Asymptotically optimal agents. In Proc. ALT, pp. 368-382. Springer, 2011."
    )
    assert detect_citation_style(prose, ref_block) == "apa7"
    parsed_refs = _extract_references_list(ref_block)
    assert len(parsed_refs) == 3, parsed_refs

    # 2. Scholarly paper with URL must classify as scholarly_article (never web/legal)
    assert classify_reference_category(
        "L. Orseau and S. Armstrong. Safely interruptible agents. In Proc. UAI, 2016. https://example.org/uai/68.pdf"
    ) == "scholarly_article"

    # 3. 0/0 scholarly verified with 0 issues -> None; with 29 issues -> <= 25.0 (never 75%)
    non_doi_refs = [
        ReferenceEntry(ref_id=f"ref-{i}", raw_text="Web link", status="non_doi_source", source_category="non_doi_source")
        for i in range(1, 4)
    ]
    assert compute_citation_health([], []) is None
    assert compute_citation_health(non_doi_refs, []) == 100.0
    many_issues = [
        CitationIssue(
            id=f"i-{k}",
            issue_type="orphan_in_text",
            severity="medium",
            citation_marker=f"Orphan {k}",
            section="Body",
            message="Unmatched",
        )
        for k in range(29)
    ]
    health_29 = compute_citation_health(non_doi_refs, many_issues)
    assert health_29 is not None and health_29 < 25.0, health_29


def test_fast_path_waterfall_honest_rate_limit_and_alpha_bib(monkeypatch, tmp_path: Path):
    from models.schemas import ReferenceEntry
    from services import citation_audit

    # 1. Fast-path waterfall: OpenAlex hit must NOT fire CrossRef or DBLP
    calls = {"oa": 0, "cr": 0, "dblp": 0}

    class _FakeResp:
        def __init__(self, code: int, data: dict):
            self.status_code = code
            self._data = data
            self.text = ""
            self.headers = {}

        def json(self):
            return self._data

    async def _fake_get(client, url, params=None):
        if "openalex.org" in url:
            calls["oa"] += 1
            return _FakeResp(200, {
                "results": [{
                    "title": "Simple Statistical Gradient-Following Algorithms for Connectionist Reinforcement Learning",
                    "doi": "10.1007/BF00992696",
                    "publication_year": 1992,
                    "authorships": [{"author": {"display_name": "Ronald J. Williams"}}],
                }]
            }), False
        if "crossref.org" in url:
            calls["cr"] += 1
        return _FakeResp(404, {}), False

    monkeypatch.setattr(citation_audit, "_async_get_with_backoff", _fake_get)
    db = citation_audit.CacheDB(tmp_path / "wf.db")
    out = citation_audit._run_tier2_batch([{
        "ref_id": "1",
        "extracted_title": "Simple statistical gradient-following algorithms for connectionist reinforcement learning",
        "surname": "williams",
        "year": 1992,
    }], db, use_network=True)
    assert out["1"] is not None and out["1"]["doi"] == "10.1007/BF00992696"
    assert calls["oa"] == 1 and calls["cr"] == 0

    # 2. Honest rate-limit score math: 4 verified + 6 rate-limited + 0 issues -> 100.0 (not 40%)
    rl_refs = [
        ReferenceEntry(ref_id=f"r{i}", raw_text="A", status="verified", source_category="scholarly")
        for i in range(4)
    ] + [
        ReferenceEntry(ref_id=f"rl{i}", raw_text="B", status="unverified_rate_limited", source_category="scholarly")
        for i in range(6)
    ]
    assert citation_audit.compute_citation_health(rl_refs, []) == 100.0

    # 3. Alpha-style [BZB+19] bibliography splitting
    alpha_bib = (
        "[BZB+19] Yonatan Bisk, Rowan Zellers, and Yejin Choi. PIQA: reasoning about physical commonsense. 2019.\n"
        "[CCKS23] Jerry Chee, Yaohui Cai, and Christopher De Sa. QuIP: 2-bit quantization of large language models. 2023."
    )
    assert len(citation_audit._extract_references_list(alpha_bib)) == 2
    assert citation_audit.detect_citation_style("We evaluate [BZB+19] and [CCKS23].", alpha_bib) == "apa7"



