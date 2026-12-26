from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = ROOT / "backend"
SAMPLE_DIR = ROOT / "sample_papers"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
if str(SAMPLE_DIR) not in sys.path:
    sys.path.insert(0, str(SAMPLE_DIR))

from generate_test_pdf import (
    generate_full_plagiarism_benchmark_pdf,
    generate_high_plagiarism_ai_pdf,
    generate_low_plagiarism_clean_pdf,
    generate_pdf,
    generate_scanned_ocr_pdf,
)
from models.schemas import ParsedSection
from services.agent_layer import run_agent_verification
from services.ai_detector import analyze_ai_stylometry
from services.cache_db import CacheDB
from services.citation_audit import audit_citations, detect_citation_style, normalize_author
from services.parser import _clean_unicode_hygiene, _repair_url_doi_wraps, parse_document
from services.plagiarism import detect_plagiarism, reconstruct_openalex_abstract


def test_two_column_reading_order_and_masking(tmp_path: Path):
    pdf_path = tmp_path / "test_2col.pdf"
    generate_pdf(pdf_path)
    parsed = parse_document(pdf_bytes=pdf_path.read_bytes())

    assert parsed.two_column_detected is True
    assert parsed.scanned_pdf_detected is False
    assert parsed.masking_stats.equation_count >= 1
    assert parsed.masking_stats.dataset_token_count >= 2
    assert parsed.masking_stats.unmasked_penalty_delta > 0

    # Verify reading order: Abstract -> Introduction -> Related Work -> Methodology -> Discussion -> Conclusion -> References
    sec_names = [s.name for s in parsed.sections]
    assert "Abstract" in sec_names
    assert "Introduction" in sec_names
    assert "Discussion" in sec_names
    assert "References" in sec_names
    assert sec_names.index("Abstract") < sec_names.index("Introduction") < sec_names.index("Discussion") < sec_names.index("References")


def test_sqlite_cache_hits_on_second_lookup(tmp_path: Path):
    db = CacheDB(db_path=tmp_path / "test_cache.db")
    doi = "10.48550/arXiv.1602.05629"
    payload = {"title": "Communication-Efficient Learning", "year": 2017}

    assert db.get_doi(doi) is None
    db.set_doi(doi, payload)
    hit = db.get_doi(doi)
    assert hit is not None
    assert hit["title"] == "Communication-Efficient Learning"

    # CSL cache check
    db.set_csl(doi, "ieee", {"formatted": "McMahan et al., 2017", "source": "crossref"})
    csl_hit = db.get_csl(doi, "ieee")
    assert csl_hit is not None
    assert csl_hit["formatted"] == "McMahan et al., 2017"


def test_short_text_skips_ai_scoring():
    short_sec = ParsedSection(
        name="Abstract",
        text="This is a brief draft with only twenty words for testing short text skipping behavior.",
        masked_text="This is a brief draft with only twenty words for testing short text skipping behavior.",
        word_count=15,
        start_char=0,
        end_char=85,
    )
    res = analyze_ai_stylometry([short_sec])
    assert res.ai_status == "insufficient_text"
    assert res.ai_risk_score is None


def test_global_ai_floor_catches_uniform_low_perplexity_and_burstiness():
    sections = [
        ParsedSection(name="Introduction", text="x " * 140, masked_text="x " * 140, word_count=140, start_char=0, end_char=280),
        ParsedSection(name="Methodology", text="x " * 140, masked_text="x " * 140, word_count=140, start_char=280, end_char=560),
        ParsedSection(name="Discussion", text="x " * 140, masked_text="x " * 140, word_count=140, start_char=560, end_char=840),
    ]
    uniform_ai_metrics = [
        {"section": "Introduction", "word_count": 140, "perplexity": 18.2, "burstiness": 2.1, "lexical_diversity": 0.42},
        {"section": "Methodology", "word_count": 140, "perplexity": 19.0, "burstiness": 2.4, "lexical_diversity": 0.44},
        {"section": "Discussion", "word_count": 140, "perplexity": 18.5, "burstiness": 2.2, "lexical_diversity": 0.43},
    ]
    res = analyze_ai_stylometry(sections, override_metrics=uniform_ai_metrics)
    assert res.paper_wide_ai_risk is True
    assert res.ai_risk_score >= 65.0
    assert "Global stylometric floor" in res.trigger_reason


def test_ieee_and_apa7_orphan_and_style_audit(tmp_path: Path):
    db = CacheDB(db_path=tmp_path / "cite_cache.db")
    db.set_doi("10.48550/arXiv.1602.05629", {
        "title": "Communication-Efficient Learning",
        "year": 2017,
        "authors": ["H. Brendan McMahan"],
        "url": "https://doi.org/10.48550/arXiv.1602.05629",
    })
    db.set_doi("10.1109/JBHI.2025.9948211", {"_not_found": True})

    # IEEE test with orphan [3] and ghost [2]
    ieee_sections = [
        ParsedSection(
            name="Introduction",
            text="Federated learning is effective [1]. Some methods fail [2]. Another claim [3].",
            masked_text="Federated learning is effective [1]. Some methods fail [2]. Another claim [3].",
            word_count=12,
            start_char=0,
            end_char=80,
        ),
        ParsedSection(
            name="References",
            text=(
                "[1] H. B. McMahan, 2017, doi: 10.48550/arXiv.1602.05629.\n"
                "[2] J. Doe, 2025, doi: 10.1109/JBHI.2025.9948211."
            ),
            masked_text="",
            word_count=20,
            start_char=80,
            end_char=200,
        ),
    ]
    refs, issues, _ = audit_citations(ieee_sections, citation_style="ieee", db=db, use_network=False)
    issue_types = {i.issue_type for i in issues}
    assert "ghost" in issue_types
    assert "orphan_in_text" in issue_types
    assert any(r.status == "ghost" and len(r.replacement_suggestions) > 0 for r in refs)

    # APA 7th test with orphan (Smith, 2022) and unused reference
    apa_sections = [
        ParsedSection(
            name="Introduction",
            text="Prior work (McMahan, 2017) and missing work (Smith, 2022) show this.",
            masked_text="Prior work (McMahan, 2017) and missing work (Smith, 2022) show this.",
            word_count=12,
            start_char=0,
            end_char=70,
        ),
        ParsedSection(
            name="References",
            text=(
                "Zimmerman, A. (2020). Unused paper. https://doi.org/10.48550/arXiv.1602.05629\n"
                "McMahan, H. B. (2017). Federated learning. doi: 10.48550/arXiv.1602.05629"
            ),
            masked_text="",
            word_count=25,
            start_char=70,
            end_char=200,
        ),
    ]
    _, apa_issues, _ = audit_citations(apa_sections, citation_style="apa7", db=db, use_network=False)
    apa_types = {i.issue_type for i in apa_issues}
    assert "orphan_in_text" in apa_types
    assert "unused_reference" in apa_types
    assert "style_error" in apa_types


def test_plagiarism_offline_and_langgraph_fallback(monkeypatch, tmp_path: Path):
    monkeypatch.delenv("OLLAMA_MODEL", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    sec = ParsedSection(
        name="Related Work",
        text=(
            "Federated averaging enables decentralized training across distributed clients by aggregating "
            "local stochastic gradient updates on a central coordinator without transmitting raw private datasets. "
            "Modern mobile devices have access to a wealth of data suitable for learning models, which in turn "
            "can greatly improve the user experience on the device while preserving local privacy."
        ),
        masked_text=(
            "Federated averaging enables decentralized training across distributed clients by aggregating "
            "local stochastic gradient updates on a central coordinator without transmitting raw private datasets. "
            "Modern mobile devices have access to a wealth of data suitable for learning models, which in turn "
            "can greatly improve the user experience on the device while preserving local privacy."
        ),
        word_count=55,
        start_char=0,
        end_char=360,
    )
    matches, score, _ = detect_plagiarism([sec], db=CacheDB(tmp_path / "plag.db"), use_network=False)
    assert len(matches) >= 1
    assert matches[0].match_type == "verbatim"
    assert score is not None and score < 100.0

    agent_res = run_agent_verification(matches, enable_agents=True)
    assert agent_res.agent_mode == "deterministic_fallback"
    assert len(agent_res.analyses) == len(matches[:6])


def test_auto_detect_style_and_reconstruct_abstract():
    assert detect_citation_style("We use federated learning [1], [2] and LoRa [3].") == "ieee"
    assert detect_citation_style("Prior work (Vaswani et al., 2017) and (He et al., 2016) shows...") == "apa7"

    inv = {"Federated": [0], "learning": [1], "scales": [2], "well": [3]}
    assert reconstruct_openalex_abstract(inv) == "Federated learning scales well"


def test_high_plagiarism_ai_and_clean_pdfs(tmp_path: Path):
    high_pdf = tmp_path / "high.pdf"
    generate_high_plagiarism_ai_pdf(high_pdf)
    parsed_high = parse_document(pdf_bytes=high_pdf.read_bytes())

    sec_names = [s.name for s in parsed_high.sections]
    assert any("Sensor Calibration And Power Budget" in n for n in sec_names)
    assert "Results" in sec_names
    assert parsed_high.masking_stats.equation_count >= 1

    matches_high, orig_high, _ = detect_plagiarism(parsed_high.sections, db=CacheDB(tmp_path / "h.db"), use_network=False)
    assert orig_high is not None and orig_high < 95.0
    assert len(matches_high) >= 1

    ai_high = analyze_ai_stylometry(parsed_high.sections, use_neural=False)
    assert ai_high.paper_wide_ai_risk is True
    assert ai_high.ai_risk_score is not None and ai_high.ai_risk_score >= 65.0
    assert ai_high.cliche_count >= 4

    clean_pdf = tmp_path / "clean.pdf"
    generate_low_plagiarism_clean_pdf(clean_pdf)
    parsed_clean = parse_document(pdf_bytes=clean_pdf.read_bytes())
    _, orig_clean, _ = detect_plagiarism(parsed_clean.sections, db=CacheDB(tmp_path / "c.db"), use_network=False)
    assert orig_clean >= 85.0
    ai_clean = analyze_ai_stylometry(parsed_clean.sections, use_neural=False)
    assert ai_clean.ai_risk_score is not None and ai_clean.ai_risk_score < 20.0


def test_full_plagiarism_benchmark_and_citation_health(tmp_path: Path):
    bench_pdf = tmp_path / "bench.pdf"
    generate_full_plagiarism_benchmark_pdf(bench_pdf)
    parsed = parse_document(pdf_bytes=bench_pdf.read_bytes())

    matches, orig, _ = detect_plagiarism(parsed.sections, db=CacheDB(tmp_path / "b.db"), use_network=False)
    assert orig is not None and orig < 92.0
    assert len(matches) >= 1

    db = CacheDB(tmp_path / "bcite.db")
    db.set_doi("10.1109/JBHI.2025.9948211", {"_not_found": True})
    _, _, health = audit_citations(parsed.sections, citation_style="ieee", db=db, use_network=False)
    assert health is not None and health <= 25.0


def test_scanned_ocr_and_honest_na_states(tmp_path: Path):
    ocr_pdf = tmp_path / "scanned.pdf"
    generate_scanned_ocr_pdf(ocr_pdf)
    parsed = parse_document(pdf_bytes=ocr_pdf.read_bytes())
    assert parsed.ocr_applied is True
    assert "coastal" in parsed.raw_text.lower() or "scanned" in parsed.raw_text.lower()
    # < 50 words and 0 citations -> honest None (N/A)
    _, orig, _ = detect_plagiarism(parsed.sections, db=CacheDB(tmp_path / "na.db"), use_network=False)
    assert orig is None
    _, _, cite_health = audit_citations(parsed.sections, citation_style="ieee", db=CacheDB(tmp_path / "nacite.db"), use_network=False)
    assert cite_health is None


def test_apa7_pdf_hanging_indent_headers_and_level1_headings(tmp_path: Path):
    import fitz

    pdf_path = tmp_path / "apa7_test.pdf"
    doc2 = fitz.open()
    for pno in range(1, 3):
        page = doc2.new_page(width=612, height=792)
        page.insert_text((72, 30), "RUNNING HEADER: AGENT SECURITY", fontsize=9)
        page.insert_text((300, 760), str(pno), fontsize=9)
        if pno == 1:
            page.insert_text((280, 110), "Abstract", fontname="hebo", fontsize=12)
            page.insert_text((72, 135), "This manuscript examines agentic security controls in enterprise clouds.", fontsize=10)
            page.insert_text((225, 190), "Threat Modeling Overview", fontname="hebo", fontsize=12)
            page.insert_text((72, 215), "We evaluate telemetry pipelines and identity boundaries.", fontsize=10)
        else:
            page.insert_text((230, 100), "1. Threat Landscape", fontname="hebo", fontsize=12)
            page.insert_text((72, 130), "Organizations such as the National Vulnerability Database (NVD, 2025) and", fontsize=10)
            page.insert_text((72, 145), "the U.S. Securities and Exchange Commission (SEC, 2024) track incidents.", fontsize=10)
            page.insert_text((72, 160), "Guidance from (OWASP, 2026a) and (García-Molina, 2013) is cited.", fontsize=10)
            page.insert_text((265, 210), "References", fontname="hebo", fontsize=12)
            page.insert_text((72, 240), "García-Molina, H. (2013, October 16). Data provenance in distributed", fontsize=10)
            page.insert_text((108, 255), "systems. https://doi.org/10.6028/NIST.SP.800-84 24", fontsize=10)
            page.insert_text((72, 280), "National Vulnerability Database. (2025). Annual CVE summary.", fontsize=10)
            page.insert_text((108, 295), "https://nvd.nist.gov/vuln/replite-ai-agent-", fontsize=10)
            page.insert_text((108, 310), "goes-rogue", fontsize=10)
            page.insert_text((72, 335), "OWASP Foundation. (2026a). Agentic AI top 10 risks.", fontsize=10)
            page.insert_text((72, 360), "U.S. Securities and Exchange Commission. (2024). Cyber disclosure rule.", fontsize=10)
    doc2.save(str(pdf_path))
    doc2.close()

    parsed = parse_document(pdf_bytes=pdf_path.read_bytes())
    assert "RUNNING HEADER" not in parsed.raw_text
    sec_names = [s.name for s in parsed.sections]
    assert "Abstract" in sec_names
    assert "Threat Modeling Overview" in sec_names
    assert "1. Threat Landscape" in sec_names
    assert "References" in sec_names

    ref_sec = next(s for s in parsed.sections if s.name == "References")
    ref_lines = [ln for ln in ref_sec.text.splitlines() if ln.strip()]
    assert len(ref_lines) == 4
    assert "replite-ai-agent-goes-rogue" in ref_lines[1]
    assert ref_lines[0].endswith("10.6028/NIST.SP.800-84")

    # Test URL wrap helper directly
    assert "https://example.com/a-b" == _repair_url_doi_wraps("https://example.com/a- b")

    # Test acronym, full-date (2013, October 16), (2026a), and Unicode García-Molina orphan matching
    assert normalize_author("Héctor García-Molina") == "hector garcia-molina"
    db = CacheDB(tmp_path / "apa_cite.db")
    db.set_doi("10.6028/NIST.SP.800-84", {
        "title": "Data provenance",
        "year": 2013,
        "authors": ["Héctor García-Molina"],
        "url": "https://doi.org/10.6028/NIST.SP.800-84",
    })
    refs, issues, _ = audit_citations(parsed.sections, citation_style="apa7", db=db, use_network=False)
    assert len(refs) == 4
    assert refs[0].status == "verified"
    orphan_issues = [i for i in issues if i.issue_type == "orphan_in_text"]
    assert len(orphan_issues) == 0


def test_multi_author_healthy_burstiness_not_flagged_as_ai_drift():
    sections = [
        ParsedSection(name="Introduction", text="x " * 120, masked_text="x " * 120, word_count=120, start_char=0, end_char=240),
        ParsedSection(name="Methodology", text="x " * 120, masked_text="x " * 120, word_count=120, start_char=240, end_char=480),
        ParsedSection(name="Discussion", text="x " * 120, masked_text="x " * 120, word_count=120, start_char=480, end_char=720),
    ]
    # Discussion has low perplexity Z-score (< -1.5 SD) relative to the others,
    # BUT healthy human burstiness (>= 8.0) and TTR (>= 0.55) -> must NOT be flagged!
    metrics = [
        {"section": "Introduction", "word_count": 120, "perplexity": 72.0, "burstiness": 9.2, "lexical_diversity": 0.65},
        {"section": "Methodology", "word_count": 120, "perplexity": 70.0, "burstiness": 8.8, "lexical_diversity": 0.62},
        {"section": "Discussion", "word_count": 120, "perplexity": 45.0, "burstiness": 8.5, "lexical_diversity": 0.58},
    ]
    res = analyze_ai_stylometry(sections, override_metrics=metrics, use_neural=False)
    assert res.drift_detected is False
    assert all(not m.flagged_drift for m in res.section_metrics)
    assert res.ai_risk_score is not None and res.ai_risk_score < 20.0


def test_universal_hygiene_headings_footnotes_and_admin_exclusions(tmp_path: Path):
    import fitz

    pdf_path = tmp_path / "hygiene.pdf"
    doc = fitz.open()
    page = doc.new_page(width=612, height=792)
    # Rotated vertical arXiv stamp (rotate=90 -> dir[1] != 0)
    page.insert_text((20, 400), "arXiv:2501.00001v1 [cs.LG]", fontsize=9, rotate=90)
    # Multi-line title before Abstract -> must stay inside Preamble
    page.insert_text((72, 90), "Multi-Line Research Title", fontname="hebo", fontsize=14)
    page.insert_text((72, 110), "Across Two Lines", fontname="hebo", fontsize=14)
    page.insert_text((72, 140), "Abstract", fontname="hebo", fontsize=12)
    page.insert_text((72, 160), "E\ufb03cient \ufb01ltering avoids \ufffd artifacts in telemetry.", fontsize=10)
    page.insert_text((72, 190), "1. Introduction", fontname="hebo", fontsize=12)
    page.insert_text((72, 210), "150 MPa tensile strength was measured across V1 and PPO nodes.", fontsize=10)
    page.insert_text((72, 230), "3-Lead ECG traces were recorded.", fontsize=10)
    # Small-font numbered footnote at bottom -> must NOT become a section heading
    page.insert_text((72, 690), "1 This footnote explains experimental ethics approval and supplementary data.", fontsize=7)
    page.insert_text((72, 710), "Acknowledgements", fontname="hebo", fontsize=12)
    page.insert_text((72, 730), "We thank the lab staff for hardware support. " * 15, fontsize=10)
    doc.save(str(pdf_path))
    doc.close()

    parsed = parse_document(pdf_bytes=pdf_path.read_bytes())
    assert "arXiv:2501.00001v1" not in parsed.raw_text
    assert _clean_unicode_hygiene("E\ufb03cient \ufb01ltering avoids \ufffd artifacts.") == "Efficient filtering avoids  artifacts."
    assert "\ufffd" not in parsed.raw_text
    sec_names = [s.name for s in parsed.sections]
    assert "150 MPa" not in " ".join(sec_names)
    assert "V1" not in sec_names
    assert not any(n.startswith("1 This footnote") for n in sec_names)
    assert "Acknowledgements" in sec_names

    # Acknowledgements must be excluded from AI Style-Drift scoring
    ai_res = analyze_ai_stylometry(parsed.sections, use_neural=False)
    scored_secs = {m.section for m in ai_res.section_metrics}
    assert "Acknowledgements" not in scored_secs


def test_semicolon_narrative_apa_and_ieee_range_citations(tmp_path: Path):
    db = CacheDB(tmp_path / "adv_cite.db")
    apa_secs = [
        ParsedSection(
            name="Introduction",
            text=(
                "Prior studies (e.g., Kane & Engle, 2003; MacLeod, 1991; Bugg, 2014a, 2014b) "
                "and Welhaf et al. (2025) examined Stroop interference."
            ),
            masked_text="",
            word_count=22,
            start_char=0,
            end_char=130,
        ),
        ParsedSection(
            name="References",
            text=(
                "Bugg, J. M. (2014a). Conflict-triggered top-down control.\n"
                "Bugg, J. M. (2014b). Evidence for item-specific control.\n"
                "Kane, M. J., & Engle, R. W. (2003). Working-memory capacity.\n"
                "MacLeod, C. M. (1991). Half a century of research on the Stroop effect.\n"
                "Welhaf, M. S. (2025). Stroop effect in adults."
            ),
            masked_text="",
            word_count=45,
            start_char=130,
            end_char=400,
        ),
    ]
    refs, issues, _ = audit_citations(apa_secs, citation_style="apa7", db=db, use_network=False)
    assert len(refs) == 5
    assert [i for i in issues if i.issue_type in {"orphan_in_text", "unused_reference"}] == []

    # IEEE range [1]–[3]
    ieee_secs = [
        ParsedSection(name="Introduction", text="Methods [1]–[3] are standard.", masked_text="", word_count=5, start_char=0, end_char=30),
        ParsedSection(name="References", text='[1] A. One, "P1," 2020.\n[2] B. Two, "P2," 2021.\n[3] C. Three, "P3," 2022.', masked_text="", word_count=15, start_char=30, end_char=110),
    ]
    _, ieee_issues, _ = audit_citations(ieee_secs, citation_style="ieee", db=db, use_network=False)
    assert [i for i in ieee_issues if i.issue_type in {"orphan_in_text", "unused_reference"}] == []


def test_adaptive_ref_splitter_locked_numbered_sections_and_quote_extraction(tmp_path: Path):
    import fitz
    from services.citation_audit import _extract_title_from_ref

    # 1. Dehyphenation + straight/curly/LaTeX quotes
    assert _extract_title_from_ref('[1] A. Smith, “Federated manage- ment at scale,” 2022.') == "Federated management at scale"
    assert _extract_title_from_ref("[2] B. Lee, ``Attention Is All You Need,'' 2017.") == "Attention Is All You Need"

    # 2. Numbered paper with Index Terms, bold diagram labels (Stage 1, Policy),
    #    non-hanging author-year References, and a post-bibliography Tables section
    pdf_path = tmp_path / "numbered_adaptive.pdf"
    doc = fitz.open()
    p = doc.new_page(width=612, height=792)
    p.insert_text((72, 80), "Abstract", fontname="hebo", fontsize=12)
    p.insert_text((72, 100), "We propose a scalable control framework for distributed sensors.", fontsize=10)
    p.insert_text((72, 118), "Index Terms—Sensor networks, telemetry, edge inference.", fontname="hebo", fontsize=10)
    p.insert_text((72, 150), "I. Introduction", fontname="hebo", fontsize=12)
    p.insert_text((72, 170), "Prior systems (Alpha, 2020; Beta, 2021; Gamma, 2022) used static thresholds.", fontsize=10)
    p.insert_text((72, 195), "Stage 1", fontname="hebo", fontsize=10)
    p.insert_text((180, 195), "Policy", fontname="hebo", fontsize=10)
    p.insert_text((72, 220), "II. Methodology", fontname="hebo", fontsize=12)
    p.insert_text((72, 240), "We evaluate multi-node convergence across 50 trials.", fontsize=10)
    p.insert_text((72, 275), "References", fontname="hebo", fontsize=12)
    # Flush-left non-hanging references (same x0=72 on all lines)
    p.insert_text((72, 300), "Alpha, A. (2020). Distributed sensing baselines.", fontsize=10)
    p.insert_text((72, 314), "Journal of Sensors, 12(3), 10-20.", fontsize=10)
    p.insert_text((72, 336), "Beta, B. (2021). Adaptive telemetry pipelines.", fontsize=10)
    p.insert_text((72, 350), "IEEE Access, 9, 100-112.", fontsize=10)
    p.insert_text((72, 372), "Gamma, C. (2022). Edge inference benchmarks.", fontsize=10)
    p.insert_text((72, 405), "Tables", fontname="hebo", fontsize=12)
    p.insert_text((72, 425), "Table I. Summary of hyper-parameters.", fontsize=10)
    doc.save(str(pdf_path))
    doc.close()

    parsed = parse_document(pdf_bytes=pdf_path.read_bytes())
    sec_names = [s.name for s in parsed.sections]
    assert "Abstract" in sec_names
    assert "Index Terms" not in " ".join(sec_names)
    assert "Stage 1" not in sec_names
    assert "Policy" not in sec_names
    assert "Introduction" in sec_names
    assert "Methodology" in sec_names
    assert "Tables" in sec_names

    abs_sec = next(s for s in parsed.sections if s.name == "Abstract")
    assert "Index Terms" in abs_sec.text

    ref_sec = next(s for s in parsed.sections if s.name == "References")
    ref_lines = [ln for ln in ref_sec.text.splitlines() if ln.strip()]
    assert len(ref_lines) == 3
    assert "Table I" not in ref_sec.text


def test_ieee_surname_early_access_asce_ranges_and_small_caps(tmp_path: Path):
    import fitz
    from services.citation_audit import _extract_surname_from_ref, _parse_numeric_markers, normalize_author

    # 1. IEEE surname parsing & detached LaTeX diacritics
    assert _extract_surname_from_ref("[1] X. Chen, G. Qu, and L. Li, \"Grid Control,\" 2021.") == "chen"
    assert _extract_surname_from_ref("[2] J. R. V´azquez-Canteli and Z. Nagy, \"RL HVAC,\" 2019.") == "vazquez-canteli"
    assert normalize_author("K¨ampf") == "kampf"

    # 2. [0] ignored & unicode minus \u2212 ranges expanded
    assert _parse_numeric_markers("0") == []
    assert _parse_numeric_markers("1\u22123") == ["1", "2", "3"]

    # 3. ±1 year early-access tolerance via SQLite cache + Tier-2
    db = CacheDB(tmp_path / "early_access.db")
    db.set_doi(
        "10.1109/EA.2021.1",
        {
            "title": "Deep Grid Control",
            "year": 2021,
            "authors": ["Xiang Chen", "Gang Qu"],
            "url": "https://doi.org/10.1109/EA.2021.1",
        },
    )
    db.set_doi(
        "10.1109/OLD.2019.2",
        {
            "title": "Legacy Voltage Control",
            "year": 2019,
            "authors": ["Xiang Chen"],
            "url": "https://doi.org/10.1109/OLD.2019.2",
        },
    )
    ieee_secs = [
        ParsedSection(
            name="Introduction",
            text="Array x[0] is zero-indexed; see prior work [1]\u2212[2].",
            masked_text="",
            word_count=9,
            start_char=0,
            end_char=55,
        ),
        ParsedSection(
            name="References",
            text=(
                '[1] X. Chen, "Deep Grid Control," 2020, doi: 10.1109/EA.2021.1.\n'
                '[2] X. Chen, "Legacy Voltage Control," 2022, doi: 10.1109/OLD.2019.2.'
            ),
            masked_text="",
            word_count=20,
            start_char=55,
            end_char=200,
        ),
    ]
    refs, issues, _ = audit_citations(ieee_secs, citation_style="ieee", db=db, use_network=False)
    assert refs[0].status == "verified"  # 2020 vs 2021 (±1 yr) + author 'chen' in 'Xiang Chen'
    assert refs[1].status == "mismatch"  # 2022 vs 2019 (>= 2 yrs)
    assert not any(i.issue_type == "orphan_in_text" and i.citation_marker == "[0]" for i in issues)

    # 4. ASCE comma-less (Graybeal 2006, 2008) and technical standard (ACI 2019)
    asce_secs = [
        ParsedSection(
            name="Introduction",
            text="UHPC tests (Graybeal 2006, 2008; ACI 2019) confirmed durability.",
            masked_text="",
            word_count=10,
            start_char=0,
            end_char=65,
        ),
        ParsedSection(
            name="References",
            text=(
                "ACI (American Concrete Institute). (2019). Building code requirements.\n"
                "Graybeal, B. (2006). Material property characterization of UHPC.\n"
                "Graybeal, B. (2008). Flexural behavior of UHPC girders."
            ),
            masked_text="",
            word_count=28,
            start_char=65,
            end_char=260,
        ),
    ]
    _, asce_issues, _ = audit_citations(asce_secs, citation_style="apa7", db=db, use_network=False)
    assert [i for i in asce_issues if i.issue_type in {"orphan_in_text", "unused_reference"}] == []

    # 5. IEEE Small-Caps headings + vector drawing overlap filtering
    pdf_path = tmp_path / "small_caps_drawings.pdf"
    doc = fitz.open()
    p = doc.new_page(width=612, height=792)
    p.insert_text((72, 80), "Abstract", fontname="hebo", fontsize=12)
    p.insert_text((72, 100), "We analyze smart grid telemetry.", fontsize=10)
    p.insert_text((72, 130), "I. I NTRODUCTION", fontname="hebo", fontsize=11)
    p.insert_text((72, 150), "Grid stability is critical.", fontsize=10)
    # Vector diagram box overlapping bold "Stage 1"
    for dy in (180, 185, 190, 195):
        p.draw_rect(fitz.Rect(70, dy, 140, dy + 20))
    p.insert_text((80, 192), "Stage 1", fontname="hebo", fontsize=10)
    p.insert_text((72, 240), "II. M ETHODOLOGY", fontname="hebo", fontsize=11)
    p.insert_text((72, 260), "We train a distributed controller.", fontsize=10)
    doc.save(str(pdf_path))
    doc.close()

    parsed = parse_document(pdf_bytes=pdf_path.read_bytes())
    sec_names = [s.name for s in parsed.sections]
    assert "Introduction" in sec_names
    assert "Methodology" in sec_names
    assert "Stage 1" not in sec_names


def test_apa7_dedup_legal_acronyms_sort_and_non_doi(tmp_path: Path):
    from services.citation_audit import _apa_sort_key

    # (e) Accent-normalized APA 7th Section 9.44 sort keys
    assert _apa_sort_key("The Alpha Group. (2020).") == "alphagroup"
    assert _apa_sort_key("García-Molina, H. (2013).") == "garciamolinah"
    assert _apa_sort_key("O'Connor, T. (2021).") == "oconnort"
    assert _apa_sort_key("U.S. Securities and Exchange Commission. (2013, October 16).") == "ussecuritiesandexchangecommission"

    db = CacheDB(tmp_path / "apa7_universal.db")
    secs = [
        ParsedSection(
            name="Introduction",
            text=(
                "Regulatory guidance (SEC, 2013) and repeated (SEC, 2013) alongside "
                "legal precedent (Moffatt v. Air Canada, 2024) and Moffatt v. Air Canada (2024) "
                "were analyzed. Tools like Copilot (2024), ASI08 (2026b), and GPT4 (2024) "
                "were discussed, while (Missing, 2024) and (Missing, 2024) were uncited."
            ),
            masked_text="",
            word_count=42,
            start_char=0,
            end_char=260,
        ),
        ParsedSection(
            name="References",
            text=(
                "García-Molina, H. (2013, October 16). Provenance notes. https://example.org/notes\n"
                "Moffatt v. Air Canada, 2024 BCCRT 149 (2024). https://canlii.ca/t/k2vn6\n"
                "U.S. Securities and Exchange Commission. (2013, October 16). Enforcement release. https://www.sec.gov/news/2013"
            ),
            masked_text="",
            word_count=34,
            start_char=260,
            end_char=520,
        ),
    ]
    refs, issues, health = audit_citations(secs, citation_style="apa7", db=db, use_network=False)

    # (f) All 3 are non-DOI web/legal sources -> status non_doi_source, excluded from DOI failure penalty
    assert len(refs) == 3
    assert all(r.source_category == "non_doi_source" and r.status == "non_doi_source" for r in refs)
    assert health is not None and health > 65.0

    # (a) Orphan alerts deduplicated & (b) ASI08/GPT4/Copilot rejected & (c) SEC + (d) Moffatt v. Air Canada matched
    orphan_markers = [i.citation_marker for i in issues if i.issue_type == "orphan_in_text"]
    assert orphan_markers == ["(Missing, 2024)"]
    assert not any(i.issue_type == "style_error" and "alphabetical" in i.message.lower() for i in issues)


def test_grobid_tei_parsing_and_pymupdf_fallback(tmp_path: Path, monkeypatch):
    import fitz
    import httpx
    from services import grobid_parser

    mock_tei = """<?xml version="1.0" encoding="UTF-8"?>
    <TEI xmlns="http://www.tei-c.org/ns/1.0">
      <teiHeader>
        <fileDesc>
          <titleStmt><title>Agentic Security Controls</title></titleStmt>
          <sourceDesc><biblStruct><analytic>
            <author><persName>Alice Researcher</persName></author>
          </analytic></biblStruct></sourceDesc>
        </fileDesc>
        <profileDesc><abstract><p>We study autonomous agent safety.</p></abstract></profileDesc>
      </teiHeader>
      <text>
        <body>
          <div><head n="1.">Introduction</head>
            <p>Prior work <ref type="bibl" target="#b0">(Staufer et al., 2026)</ref> noted risks.</p>
          </div>
        </body>
        <back><div type="references"><listBibl>
          <biblStruct xml:id="b0">
            <analytic><title level="a">Autonomous Agents</title>
              <author><persName><forename>J.</forename><surname>Staufer</surname></persName></author>
            </analytic>
            <monogr><imprint><date type="published" when="2026">2026</date></imprint></monogr>
            <idno type="DOI">10.1145/12345.67890</idno>
            <note type="raw_reference">Staufer, J. (2026). Autonomous Agents. https://doi.org/10.1145/12345.67890</note>
          </biblStruct>
        </listBibl></div></back>
      </text>
    </TEI>"""

    res = grobid_parser.parse_grobid_tei_xml(mock_tei)
    assert res is not None
    assert res.title == "Agentic Security Controls"
    assert "b0" in res.linked_targets
    assert len(res.bib_entries) == 1
    assert res.bib_entries[0].doi == "10.1145/12345.67890"
    assert any(name == "1. Introduction" for name, _ in res.sections_raw)

    # Fallback to PyMuPDF when GROBID times out
    pdf_path = tmp_path / "fallback.pdf"
    doc = fitz.open()
    p = doc.new_page(width=612, height=792)
    p.insert_text((72, 90), "Abstract", fontname="hebo", fontsize=12)
    p.insert_text((72, 115), "Fallback parser handles timeouts seamlessly without crashing.", fontsize=10)
    doc.save(str(pdf_path))
    doc.close()

    def _timeout_post(*args, **kwargs):
        raise httpx.TimeoutException("GROBID timed out")

    monkeypatch.setattr(httpx.Client, "post", _timeout_post)
    parsed = parse_document(pdf_bytes=pdf_path.read_bytes(), use_grobid=True)
    assert "Fallback parser handles timeouts seamlessly" in parsed.raw_text


def test_llm_edge_case_citation_judge(tmp_path: Path, monkeypatch):
    from models.schemas import CitationIssue, ReferenceEntry
    from services import citation_judge

    db = CacheDB(tmp_path / "judge.db")
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")

    def _mock_gemini(payload_json: str, api_key: str):
        return {
            "decisions": [
                {"id": "c-1", "verdict": "false_positive", "explanation": "Event mention."},
                {"id": "c-2", "verdict": "false_positive", "explanation": "APA 7th legal case."},
                {"id": "c-3", "verdict": "false_positive", "explanation": "Statute reprinted in 2026 book."},
                {"id": "c-4", "verdict": "confirmed_issue", "explanation": "Missing from References."},
            ]
        }

    monkeypatch.setattr(citation_judge, "_call_gemini_judge", _mock_gemini)

    secs = [ParsedSection(name="Introduction", text="Knight Capital Group (2012) and Moffatt v. Air Canada (2024) and (Missing, 2024).", masked_text="", word_count=12, start_char=0, end_char=90)]
    refs = [
        ReferenceEntry(ref_id="ref-1", raw_text="EU AI Act (2026). Book reprint.", status="mismatch", status_reason="Year mismatch"),
        ReferenceEntry(ref_id="ref-2", raw_text="Fake Ref (2025).", doi="10.1109/GHOST.1", status="ghost", status_reason="Not found"),
    ]
    issues = [
        CitationIssue(id="c-1", issue_type="orphan_in_text", severity="high", citation_marker="Knight Capital Group (2012)", message="Orphan"),
        CitationIssue(id="c-2", issue_type="orphan_in_text", severity="high", citation_marker="Moffatt v. Air Canada (2024)", message="Orphan"),
        CitationIssue(id="c-3", issue_type="mismatch", severity="medium", citation_marker="ref-1", ref_id="ref-1", message="Year mismatch"),
        CitationIssue(id="c-4", issue_type="orphan_in_text", severity="high", citation_marker="(Missing, 2024)", message="Orphan"),
        CitationIssue(id="c-5", issue_type="ghost", severity="high", citation_marker="ref-2", ref_id="ref-2", message="Ghost citation"),
    ]

    new_refs, new_issues = citation_judge.judge_citation_edge_cases(secs, refs, issues, db=db)
    remaining_ids = [i.id for i in new_issues]
    assert remaining_ids == ["c-4", "c-5"]
    assert new_refs[0].status == "verified"
    assert new_refs[1].status == "ghost"


def test_plagiarism_determinism_identical_runs(tmp_path: Path):
    db = CacheDB(tmp_path / "det_plag.db")
    secs = [
        ParsedSection(
            name="Abstract",
            text=(
                "The dominant sequence transduction models are based on complex recurrent or "
                "convolutional neural networks that include an encoder and a decoder. "
                "Deep residual networks learn residual functions with reference to the layer inputs."
            ),
            masked_text=(
                "The dominant sequence transduction models are based on complex recurrent or "
                "convolutional neural networks that include an encoder and a decoder. "
                "Deep residual networks learn residual functions with reference to the layer inputs."
            ),
            word_count=36,
            start_char=0,
            end_char=230,
        ),
        ParsedSection(
            name="Introduction",
            text=(
                "Federated learning leaves the training data distributed on the mobile devices "
                "and learns a shared model by aggregating locally-computed updates. "
                "We evaluate convergence across heterogeneous clients in realistic edge deployments."
            ),
            masked_text=(
                "Federated learning leaves the training data distributed on the mobile devices "
                "and learns a shared model by aggregating locally-computed updates. "
                "We evaluate convergence across heterogeneous clients in realistic edge deployments."
            ),
            word_count=33,
            start_char=232,
            end_char=460,
        ),
    ]

    m1, s1, _ = detect_plagiarism(secs, db=db, use_network=False)
    m2, s2, _ = detect_plagiarism(secs, db=db, use_network=False)
    assert len(m1) == len(m2)
    assert s1 == s2
    assert [(m.span_text, m.source_title, m.lexical_score) for m in m1] == [
        (m.span_text, m.source_title, m.lexical_score) for m in m2
    ]


def test_element_segmentation_and_apa7_legal_statute_isolation(tmp_path: Path):
    import fitz

    pdf_path = tmp_path / "segmented_apa7.pdf"
    doc = fitz.open()
    p = doc.new_page(width=612, height=792)
    p.insert_text((280, 70), "Abstract", fontname="hebo", fontsize=12)
    p.insert_text((72, 95), "We analyze governance risks in enterprise AI deployments.", fontsize=10)
    p.insert_text((240, 130), "1. Case Analysis", fontname="hebo", fontsize=12)
    p.insert_text((72, 155), "Case 1: Knight Capital Group (2012)", fontname="hebo", fontsize=10)
    p.insert_text((72, 175), "Case 2: Air Canada Chatbot (2024)", fontname="hebo", fontsize=10)
    p.insert_text(
        (72, 195),
        "Recent advisories (National Vulnerability Database [NVD], 2025) and EU rules (European Union, 2024) apply.",
        fontsize=10,
    )
    p.insert_text(
        (72, 212),
        "In Moffatt v. Air Canada (2024), the tribunal established liability.",
        fontsize=10,
    )
    # Table caption + Figure caption
    p.insert_text((72, 235), "Table 1: Incident Summary (2024)", fontsize=10)
    p.insert_text((72, 255), "Figure 1: System Architecture (2025)", fontsize=10)
    p.insert_text((265, 300), "References", fontname="hebo", fontsize=12)
    p.insert_text(
        (72, 325),
        "European Union. (2024). Regulation (EU) 2024/1689 of the European Parliament. https://eur-lex.europa.eu/eli/reg/2024/1689/oj",
        fontsize=10,
    )
    p.insert_text(
        (72, 355),
        "Moffatt v. Air Canada, 2024 BCCRT 149 (B.C. Civ. Resol. Trib. 2024). https://canlii.ca/t/k2vn6",
        fontsize=10,
    )
    p.insert_text(
        (72, 385),
        "National Vulnerability Database. (2025). Vulnerability telemetry report. https://nvd.nist.gov/report",
        fontsize=10,
    )
    doc.save(str(pdf_path))
    doc.close()

    parsed = parse_document(pdf_bytes=pdf_path.read_bytes(), use_grobid=False)
    el_types = {el.element_type for el in parsed.elements}
    assert "HEADING" in el_types
    assert "TABLE" in el_types
    assert "FIGURE" in el_types
    assert "PROSE" in el_types
    assert parsed.structure_summary.tables_masked >= 1
    assert parsed.structure_summary.figures_masked >= 1

    db = CacheDB(tmp_path / "seg_cite.db")
    refs, issues, health = audit_citations(
        parsed.sections,
        citation_style="apa7",
        db=db,
        use_network=False,
        elements=parsed.elements,
    )
    assert len(refs) == 3
    assert all(r.source_category == "non_doi_source" and r.status == "non_doi_source" for r in refs)
    assert not any(i.issue_type == "orphan_in_text" for i in issues)
    assert not any(i.issue_type == "style_error" for i in issues)
    assert health == 100.0

    # Repeat full pipeline checks for 100% determinism
    parsed2 = parse_document(pdf_bytes=pdf_path.read_bytes(), use_grobid=False)
    m1, o1, _ = detect_plagiarism(parsed.sections, db=db, use_network=False)
    m2, o2, _ = detect_plagiarism(parsed2.sections, db=db, use_network=False)
    ai1 = analyze_ai_stylometry(parsed.sections, use_neural=False)
    ai2 = analyze_ai_stylometry(parsed2.sections, use_neural=False)
    _, _, h2 = audit_citations(parsed2.sections, citation_style="apa7", db=db, use_network=False, elements=parsed2.elements)
    assert o1 == o2 and len(m1) == len(m2)
    assert ai1.ai_risk_score == ai2.ai_risk_score
    assert health == h2


def test_proportional_ai_drift_and_citation_health_calibration():
    from models.schemas import CitationIssue, ReferenceEntry
    from services.citation_audit import compute_citation_health

    # 1. Word-weighted AI drift: 1 short 6% subsection (100w out of 1600w) must NOT jump AI Risk to 50%
    override = [
        {"section": "Introduction", "word_count": 400, "perplexity": 52.0, "burstiness": 7.5, "lexical_diversity": 0.62},
        {"section": "Method", "word_count": 400, "perplexity": 54.0, "burstiness": 8.0, "lexical_diversity": 0.61},
        {"section": "Results", "word_count": 400, "perplexity": 50.0, "burstiness": 7.2, "lexical_diversity": 0.60},
        {"section": "Discussion", "word_count": 300, "perplexity": 55.0, "burstiness": 8.1, "lexical_diversity": 0.63},
        {"section": "Statistical Analyses", "word_count": 100, "perplexity": 18.0, "burstiness": 2.1, "lexical_diversity": 0.45},
    ]
    dummy_secs = [
        ParsedSection(name=m["section"], text="Valid academic prose. " * 20, masked_text="Valid academic prose. " * 20, word_count=m["word_count"], start_char=0, end_char=100)
        for m in override
    ]
    ai_res = analyze_ai_stylometry(dummy_secs, override_metrics=override, use_neural=False)
    assert ai_res.ai_risk_score is not None and ai_res.ai_risk_score < 12.0
    assert ai_res.drift_detected is False

    # 2. Proportional Citation Health: 40/43 scholarly verified + 1 non-DOI + 5 minor alerts -> >= 85%
    refs_44 = [
        ReferenceEntry(ref_id=f"r{i}", raw_text=f"Ref {i}", source_category="scholarly", status="verified")
        for i in range(40)
    ] + [
        ReferenceEntry(ref_id=f"m{i}", raw_text=f"Mis {i}", source_category="scholarly", status="mismatch")
        for i in range(3)
    ] + [
        ReferenceEntry(ref_id="w1", raw_text="Web", source_category="non_doi_source", status="non_doi_source")
    ]
    minor_5 = [
        CitationIssue(id=f"i{k}", issue_type="orphan_in_text", severity="high", citation_marker=f"(X, 202{k})", message="Orphan")
        for k in range(5)
    ]
    health_clean = compute_citation_health(refs_44, minor_5)
    assert health_clean is not None and health_clean >= 85.0

    # 3. Broken paper: 0/1 ghost DOI + 2 orphans -> <= 20%
    refs_bad = [ReferenceEntry(ref_id="1", raw_text="Ghost", doi="10.1109/BAD.1", source_category="scholarly", status="ghost")]
    issues_bad = [
        CitationIssue(id="g1", issue_type="ghost", severity="high", citation_marker="[1]", message="Ghost"),
        CitationIssue(id="o1", issue_type="orphan_in_text", severity="high", citation_marker="[2]", message="Orphan"),
        CitationIssue(id="o2", issue_type="orphan_in_text", severity="high", citation_marker="[3]", message="Orphan"),
    ]
    health_bad = compute_citation_health(refs_bad, issues_bad)
    assert health_bad is not None and health_bad <= 20.0


def test_turnitin_word_ratio_and_two_agent_citation_system(tmp_path: Path, monkeypatch):
    from services import citation_agent, citation_audit

    # 1. Turnitin word-ratio math: ~60-80 flagged words out of ~4000 prose words => ~98.0-98.5% originality
    #    Plus 5-word generic overlap is NOT flagged (>= 8 contiguous words or >= 12w lex+sem)
    db = CacheDB(tmp_path / "turnitin_2agent.db")
    seed_s1 = "Sequence transduction models commonly rely on recurrent or convolutional architectures with attention mechanisms. "
    seed_s2 = "A pure multi-head self-attention transformer architecture eliminates recurrence and enables parallel sequence modeling across long contexts. "
    seed_s3 = "Masked self-attentional layers operating on graph-structured data assign learnable importance weights to neighboring nodes without requiring costly matrix inversions or prior knowledge of the graph structure. "
    short_5w = "In recent years we evaluate. "
    filler = " ".join(f"originalword{i}" for i in range(950))
    body1 = seed_s1 + seed_s2 + seed_s3 + short_5w + filler + "."
    secs = [
        ParsedSection(
            name="Abstract",
            text=body1,
            masked_text=body1,
            word_count=len(body1.split()),
            start_char=0,
            end_char=len(body1),
        ),
        ParsedSection(
            name="Introduction",
            text=" ".join(f"introtoken{i}" for i in range(2950)) + ".",
            masked_text=" ".join(f"introtoken{i}" for i in range(2950)) + ".",
            word_count=2950,
            start_char=len(body1) + 2,
            end_char=len(body1) + 35000,
        ),
    ]
    matches, orig, _ = detect_plagiarism(secs, db=db, use_network=False)
    assert orig is not None and 97.5 <= orig <= 99.0
    assert not any(m.span_text.strip().startswith("In recent years") for m in matches)

    # 2. Agent 1 JSON mapper ignores (p < .001), (2012), (RL) while catching (FakeAuthor, 2099)
    # 3. Agent 2 classifies software (R Core Team), books, legal statutes without false ghost, flags fake DOI as ghost
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")

    def _mock_agent1(payload_json: str, api_key: str):
        return {
            "mapped_ref_ids": ["ref-1", "ref-2", "ref-3", "ref-4"],
            "true_orphans": [
                {
                    "citation": "(FakeAuthor, 2099)",
                    "context": "Unsupported claim (FakeAuthor, 2099).",
                    "reason": "Citation not found in bibliography.",
                }
            ],
            "truly_unused_refs": [],
            "citation_style": "APA 7th",
        }

    monkeypatch.setattr(citation_agent, "_call_agent1_gemini", _mock_agent1)
    monkeypatch.setattr(citation_audit, "_batch_lookup_dois", lambda dois, db, use_network=True: {d: None for d in dois})
    monkeypatch.setattr(citation_audit, "_run_tier2_batch", lambda targets, db, use_network=True: {})

    agent_secs = [
        ParsedSection(
            name="Introduction",
            text=(
                "Results were significant (p < .001) using RL (RL) after Knight Capital Group (2012). "
                "We used R (R Core Team, 2024), textbooks (Bishop, 2006), EU law (European Union, 2024), "
                "and prior work (Ghost, 2026), plus an unsupported claim (FakeAuthor, 2099)."
            ),
            masked_text="",
            word_count=38,
            start_char=0,
            end_char=260,
        ),
        ParsedSection(
            name="References",
            text=(
                "Bishop, C. M. (2006). Pattern recognition and machine learning. Springer.\n"
                "European Union. (2024). Regulation (EU) 2024/1689. https://eur-lex.europa.eu/eli/reg/2024/1689/oj\n"
                "Ghost, A. (2026). Fabricated journal article. Journal of Testing, 1(1), 1-5. https://doi.org/10.1109/FAKE.2026.000001\n"
                "R Core Team. (2024). R: A language and environment for statistical computing. https://cran.r-project.org/"
            ),
            masked_text="",
            word_count=55,
            start_char=260,
            end_char=620,
        ),
    ]
    # Note: Bishop book without press keyword -> add 'Cambridge University Press' or test 'Cambridge University Press'
    agent_secs[1].text = agent_secs[1].text.replace("Springer.", "Cambridge University Press.")

    refs, issues, _ = citation_audit.audit_citations(agent_secs, citation_style="apa7", db=db, use_network=True)
    status_by_id = {r.ref_id: r.status for r in refs}
    assert status_by_id["ref-1"] == "book_or_chapter"
    assert status_by_id["ref-2"] == "non_doi_source"
    assert status_by_id["ref-3"] == "ghost"
    assert status_by_id["ref-4"] == "software_or_dataset"

    orphan_markers = [i.citation_marker for i in issues if i.issue_type == "orphan_in_text"]
    assert orphan_markers == ["(FakeAuthor, 2099)"]


def test_purple_noise_suppressed_below_12_and_broken_space_doi_verified(tmp_path: Path):
    from services import citation_audit

    # 1. When AI Risk < 12% and Global Floor is False, drift_detected & flagged_drift must be cleared
    override = [
        {"section": "Introduction", "word_count": 500, "perplexity": 52.0, "burstiness": 7.5, "lexical_diversity": 0.62},
        {"section": "Method", "word_count": 500, "perplexity": 54.0, "burstiness": 8.0, "lexical_diversity": 0.61},
        {"section": "Results", "word_count": 500, "perplexity": 50.0, "burstiness": 7.2, "lexical_diversity": 0.60},
        {"section": "Statistical Analyses", "word_count": 90, "perplexity": 18.0, "burstiness": 2.1, "lexical_diversity": 0.45},
    ]
    secs = [
        ParsedSection(name=m["section"], text="Valid academic prose. " * 20, masked_text="Valid academic prose. " * 20, word_count=m["word_count"], start_char=0, end_char=100)
        for m in override
    ]
    ai_res = analyze_ai_stylometry(secs, override_metrics=override, use_neural=False)
    assert ai_res.ai_risk_score is not None and ai_res.ai_risk_score < 12.0
    assert ai_res.drift_detected is False
    assert all(not m.flagged_drift for m in ai_res.section_metrics)
    assert ai_res.ai_highlight_spans == []
    assert ai_res.trigger_reason == "No significant AI writing patterns detected"

    # 2. Broken-space DOI (10.1037/0096 3445.132.1.47) tries hyphenated form 10.1037/0096-3445.132.1.47
    db = CacheDB(tmp_path / "broken_doi.db")
    db.set_doi(
        "10.1037/0096-3445.132.1.47",
        {
            "title": "Working Memory Capacity and Stroop Interference",
            "year": 2003,
            "authors": ["Michael J. Kane", "Randall W. Engle"],
            "url": "https://doi.org/10.1037/0096-3445.132.1.47",
        },
    )
    cite_secs = [
        ParsedSection(name="Introduction", text="Prior work (Kane & Engle, 2003) found this.", masked_text="Prior work (Kane & Engle, 2003) found this.", word_count=8, start_char=0, end_char=45),
        ParsedSection(name="References", text="Kane, M. J., & Engle, R. W. (2003). Working-memory capacity. https://doi.org/10.1037/0096 3445.132.1.47", masked_text="", word_count=15, start_char=45, end_char=160),
    ]
    refs, _, _ = citation_audit.audit_citations(cite_secs, citation_style="apa7", db=db, use_network=False)
    assert len(refs) == 1
    assert refs[0].status == "verified"
    assert refs[0].doi == "10.1037/0096-3445.132.1.47"


def test_dblp_and_official_venue_url_verification(tmp_path: Path, monkeypatch):
    import httpx
    from services import citation_agent, citation_audit

    monkeypatch.setattr(citation_agent, "run_citation_mapping_agent", lambda prose, refs, db=None: None)

    class _FakeResp:
        def __init__(self, status_code: int, json_data=None, text: str = "", headers=None):
            self.status_code = status_code
            self._json = json_data
            self.text = text
            self.headers = headers or {"content-type": "text/html"}

        def json(self):
            return self._json

    async def _fake_get(self, url, **kwargs):
        u = str(url)
        if "api.openalex.org" in u or "api.crossref.org" in u:
            return _FakeResp(200, {"results": [], "message": {"items": []}})
        if "dblp.org/search/publ/api" in u:
            q = (kwargs.get("params") or {}).get("q", "").lower()
            if "interruptibility" in q or "orseau" in q:
                return _FakeResp(
                    200,
                    {
                        "result": {
                            "hits": {
                                "hit": [
                                    {
                                        "info": {
                                            "title": "Safely Interruptible Agents.",
                                            "year": "2016",
                                            "ee": "https://auai.org/uai2016/proceedings/papers/68.pdf",
                                            "authors": {"author": [{"text": "Laurent Orseau"}, {"text": "Stuart Armstrong"}]},
                                        }
                                    }
                                ]
                            }
                        }
                    },
                )
            return _FakeResp(200, {"result": {"hits": {"hit": []}}})
        if "openreview.net" in u:
            return _FakeResp(200, text="<html><title>Shutdown Resistance in Reasoning Models</title><body>Schlatter et al. TMLR 2026</body></html>")
        if "usenix.org" in u:
            return _FakeResp(200, text="<html><title>USENIX OSDI 2022</title><body>Sethi et al. system isolation paper</body></html>")
        return _FakeResp(404, {})

    async def _fake_head(self, url, **kwargs):
        return _FakeResp(200, headers={"content-type": "application/pdf"})

    monkeypatch.setattr(httpx.AsyncClient, "get", _fake_get)
    monkeypatch.setattr(httpx.AsyncClient, "head", _fake_head)

    db = CacheDB(tmp_path / "dblp_venue.db")
    secs = [
        ParsedSection(
            name="Introduction",
            text=(
                "Prior work (Orseau & Armstrong, 2016; Schlatter et al., 2026; Sethi et al., 2022) "
                "studied agent safety and isolation."
            ),
            masked_text="",
            word_count=18,
            start_char=0,
            end_char=120,
        ),
        ParsedSection(
            name="References",
            text=(
                "Orseau, L., & Armstrong, S. (2016). Safely interruptible agents. UAI.\n"
                "Schlatter, M., et al. (2026). Shutdown resistance in reasoning models. https://openreview.net/forum?id=abc123\n"
                "Sethi, R., et al. (2022). Fine-grained isolation in cloud runtimes. https://www.usenix.org/conference/osdi22/presentation/sethi"
            ),
            masked_text="",
            word_count=40,
            start_char=120,
            end_char=420,
        ),
    ]
    refs, _, _ = citation_audit.audit_citations(secs, citation_style="apa7", db=db, use_network=True)
    assert len(refs) == 3
    assert all(r.status == "verified" for r in refs)
    assert refs[1].status_reason == "Verified via official venue URL"
    assert refs[2].status_reason == "Verified via official venue URL"


def test_openreview_api_v2_and_v1_verification(tmp_path: Path, monkeypatch):
    import httpx
    from services import citation_agent, citation_audit

    monkeypatch.setattr(citation_agent, "run_citation_mapping_agent", lambda prose, refs, db=None: None)

    class _FakeResp:
        def __init__(self, status_code: int, json_data=None, text: str = "", headers=None):
            self.status_code = status_code
            self._json = json_data
            self.text = text
            self.headers = headers or {"content-type": "application/json"}

        def json(self):
            return self._json

    async def _fake_get(self, url, **kwargs):
        u = str(url)
        if "api2.openreview.net/notes" in u:
            return _FakeResp(
                200,
                {
                    "notes": [
                        {
                            "content": {
                                "title": {"value": "Shutdown Resistance in Reasoning Models"},
                                "authors": {"value": ["J. Schlatter", "A. Coauthor"]},
                            }
                        }
                    ]
                },
            )
        if "api.openreview.net/notes" in u:
            return _FakeResp(
                200,
                {
                    "notes": [
                        {
                            "content": {
                                "title": "Legacy OpenReview v1 Paper",
                                "authors": ["B. Researcher"],
                            }
                        }
                    ]
                },
            )
        return _FakeResp(200, {"results": [], "message": {"items": []}, "result": {"hits": {"hit": []}}})

    monkeypatch.setattr(httpx.AsyncClient, "get", _fake_get)

    db = CacheDB(tmp_path / "openreview_api.db")
    secs = [
        ParsedSection(
            name="Introduction",
            text="Prior work (Schlatter et al., 2026) evaluated shutdown resistance.",
            masked_text="",
            word_count=9,
            start_char=0,
            end_char=65,
        ),
        ParsedSection(
            name="References",
            text="Schlatter, J., & Coauthor, A. (2026). Shutdown resistance in reasoning models. https://openreview.net/forum?id=e4bTTqUnJH",
            masked_text="",
            word_count=16,
            start_char=65,
            end_char=190,
        ),
    ]
    refs, _, _ = citation_audit.audit_citations(secs, citation_style="apa7", db=db, use_network=True)
    assert len(refs) == 1
    assert refs[0].status == "verified"
    assert refs[0].status_reason == "Verified via OpenReview API"
    assert citation_audit._title_similarity("Alzheimer\u2019s Disease Biomarkers", "Alzheimer's Disease Biomarkers") == 1.0
