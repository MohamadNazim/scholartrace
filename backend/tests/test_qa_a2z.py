from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any, Dict, List, Tuple

import httpx
import pytest

API_BASE = "http://127.0.0.1:8000"
UI_BASE = "http://localhost:3000"
CORPUS_DIR = Path(__file__).resolve().parent / "qa_corpus"
METRICS_OUT = Path(__file__).resolve().parent / "qa_metrics.json"


def _submit_and_poll(
    file_path: Path,
    mime: str = "application/pdf",
    timeout_s: float = 180.0,
) -> Tuple[int, Dict[str, Any], float, float]:
    """Submit file to /api/analyze, poll /api/jobs/{id}, and return (http_code, job_json, elapsed_s, max_poll_ms)."""
    t0 = time.perf_counter()
    with httpx.Client(timeout=30.0) as client:
        resp = client.post(
            f"{API_BASE}/api/analyze",
            files={"file": (file_path.name, file_path.read_bytes(), mime)},
            data={"enable_agents": "false"},
        )
        if resp.status_code != 200:
            return resp.status_code, {"detail": resp.text}, round(time.perf_counter() - t0, 2), 0.0
        job_id = resp.json()["job_id"]

    max_poll_ms = 0.0
    deadline = time.monotonic() + timeout_s
    with httpx.Client(timeout=15.0) as client:
        while time.monotonic() < deadline:
            p0 = time.perf_counter()
            jr = client.get(f"{API_BASE}/api/jobs/{job_id}")
            poll_ms = (time.perf_counter() - p0) * 1000.0
            max_poll_ms = max(max_poll_ms, poll_ms)
            assert jr.status_code == 200, jr.text
            jdata = jr.json()
            if jdata["status"] in ("completed", "failed"):
                return 200, jdata, round(time.perf_counter() - t0, 2), round(max_poll_ms, 1)
            time.sleep(0.8)
    raise TimeoutError(f"Job {job_id} for {file_path.name} timed out after {timeout_s}s")


def test_qa_a2z_full_suite():
    # 1. Health & Configuration + Security hygiene
    with httpx.Client(timeout=10.0) as client:
        hr = client.get(f"{API_BASE}/api/health")
        assert hr.status_code == 200
        hjson = hr.json()
        assert hjson["status"] == "ok"
        assert hjson["semantic_judge_active"] is True
        assert "grobid_url" in hjson
        assert "AQ." not in hr.text and "AIza" not in hr.text and "gsk_" not in hr.text

        ui_r = client.get(UI_BASE, timeout=15.0)
        assert ui_r.status_code == 200

    scorecard: List[Dict[str, Any]] = []

    def _record(case_name: str, res: Dict[str, Any] | None, elapsed: float, passed: bool, note: str = "") -> None:
        if res is None:
            scorecard.append({
                "case": case_name, "words": 0, "runtime_s": elapsed,
                "originality": "N/A", "ai_risk": "N/A", "citation_health": "N/A",
                "refs": "0/0", "alerts": 0, "masking": "0/0/0/0", "pass": passed, "note": note,
            })
            return
        refs = res.get("references", [])
        ver_refs = sum(1 for r in refs if r.get("status") in ("verified", "non_doi_source", "book_or_chapter", "software_or_dataset"))
        ss = res.get("structure_summary", {})
        mask_str = f"{ss.get('equations_masked', 0)}/{ss.get('tables_masked', 0)}/{ss.get('figures_masked', 0)}/{ss.get('quotes_masked', 0)}"
        scorecard.append({
            "case": case_name,
            "words": res.get("total_words", 0),
            "runtime_s": elapsed,
            "originality": res.get("originality_score"),
            "ai_risk": res.get("ai_risk_score"),
            "citation_health": res.get("citation_health_score"),
            "refs": f"{ver_refs}/{len(refs)}",
            "alerts": len(res.get("citation_issues", [])),
            "masking": mask_str,
            "pass": passed,
            "note": note,
        })

    # 2. Case 01: Clean IEEE 2-col
    code, j1, t1, pm1 = _submit_and_poll(CORPUS_DIR / "01_clean_ieee_two_col.pdf")
    assert code == 200 and j1["status"] == "completed", j1
    r1 = j1["result"]
    sec1 = [s["name"] for s in r1["sections"]]
    assert r1["detected_style"] == "IEEE"
    assert r1["originality_score"] >= 85.0
    assert r1["ai_risk_score"] < 25.0
    assert "Stage 1" not in sec1 and "Policy" not in sec1 and "V1" not in sec1
    assert not any(i["citation_marker"] == "[0]" for i in r1["citation_issues"])
    _record("01_clean_ieee_two_col.pdf", r1, t1, True)

    # 3. Case 02: Clean APA 7th Complex
    code, j2, t2, pm2 = _submit_and_poll(CORPUS_DIR / "02_clean_apa7_complex.pdf")
    assert code == 200 and j2["status"] == "completed", j2
    r2 = j2["result"]
    assert r2["detected_style"] == "APA 7th"
    assert not any(r["status"] == "ghost" for r in r2["references"])
    assert not any("Knight Capital" in i["citation_marker"] for i in r2["citation_issues"])
    _record("02_clean_apa7_complex.pdf", r2, t2, True)

    # 4. Case 03: High Plagiarism Verbatim
    code, j3, t3, pm3 = _submit_and_poll(CORPUS_DIR / "03_high_plagiarism_verbatim.pdf")
    assert code == 200 and j3["status"] == "completed", j3
    r3 = j3["result"]
    assert r3["originality_score"] <= 65.0
    assert len(r3["plagiarism_matches"]) >= 2
    _record("03_high_plagiarism_verbatim.pdf", r3, t3, True)

    # 5. Case 04: Full AI Generated
    code, j4, t4, pm4 = _submit_and_poll(CORPUS_DIR / "04_full_ai_generated.pdf")
    assert code == 200 and j4["status"] == "completed", j4
    r4 = j4["result"]
    assert r4["ai_stylometry"]["paper_wide_ai_risk"] is True
    assert r4["ai_risk_score"] >= 75.0
    _record("04_full_ai_generated.pdf", r4, t4, True)

    # 6. Case 05: Mixed Human + AI Section
    code, j5, t5, pm5 = _submit_and_poll(CORPUS_DIR / "05_mixed_human_plus_ai_section.pdf")
    assert code == 200 and j5["status"] == "completed", j5
    r5 = j5["result"]
    assert r5["ai_stylometry"]["drift_detected"] is True
    flagged_secs = [m["section"] for m in r5["ai_stylometry"]["section_metrics"] if m["flagged_drift"]]
    assert any("Discussion" in s for s in flagged_secs)
    _record("05_mixed_human_plus_ai_section.pdf", r5, t5, True)

    # 7. Case 06: Ghost + Real Venue Citations
    code, j6, t6, pm6 = _submit_and_poll(CORPUS_DIR / "06_ghost_and_real_venue_citations.pdf")
    assert code == 200 and j6["status"] == "completed", j6
    r6 = j6["result"]
    ghost_dois = [r["doi"] for r in r6["references"] if r["status"] == "ghost"]
    assert "10.1109/FAKE.2026.000001" in ghost_dois
    assert len(ghost_dois) == 1  # ZERO false ghosts on UAI/OpenReview/USENIX/R Core Team
    _record("06_ghost_and_real_venue_citations.pdf", r6, t6, True)

    # 8. Case 07: Self-Match Published
    code, j7, t7, pm7 = _submit_and_poll(CORPUS_DIR / "07_self_match_published.pdf")
    assert code == 200 and j7["status"] == "completed", j7
    r7 = j7["result"]
    assert any(m.get("possible_self_match") for m in r7["plagiarism_matches"])
    _record("07_self_match_published.pdf", r7, t7, True)

    # 9. Case 08: arXiv Stamp + Tables + Figures
    code, j8, t8, pm8 = _submit_and_poll(CORPUS_DIR / "08_arxiv_stamp_tables_figures.pdf")
    assert code == 200 and j8["status"] == "completed", j8
    r8 = j8["result"]
    assert "arXiv:2406.03231v5" not in r8["raw_text"]
    assert "RUNNING HEADER" not in r8["raw_text"]
    ss8 = r8["structure_summary"]
    assert ss8["tables_masked"] >= 1 and ss8["figures_masked"] >= 1 and ss8["equations_masked"] >= 1 and ss8["quotes_masked"] >= 1
    _record("08_arxiv_stamp_tables_figures.pdf", r8, t8, True)

    # 10. Case 09: Minimal + Corrupt + Non-PDF
    code, j9, t9, _ = _submit_and_poll(CORPUS_DIR / "09_edge_minimal.pdf")
    assert code == 200 and j9["status"] == "completed", j9
    r9 = j9["result"]
    assert r9["originality_score"] is None
    assert r9["ai_risk_score"] is None
    assert r9["citation_health_score"] is None
    _record("09_edge_minimal.pdf", r9, t9, True, "Honest N/A states")

    code_b, jb, tb, _ = _submit_and_poll(CORPUS_DIR / "09b_corrupt.pdf")
    assert code_b in (400, 422) or jb.get("status") == "failed"
    assert "Traceback" not in json.dumps(jb)
    _record("09b_corrupt.pdf", None, tb, True, "Clean failure, no traceback")

    code_c, jc, tc, _ = _submit_and_poll(CORPUS_DIR / "09c_not_a_pdf.txt", mime="text/plain")
    assert code_c == 400
    assert "Traceback" not in json.dumps(jc)
    _record("09c_not_a_pdf.txt", None, tc, True, "400 rejected cleanly")

    # 11. Case 10: 30-page Stress Test & Non-blocking polling (<300ms)
    code, j10, t10, pm10 = _submit_and_poll(CORPUS_DIR / "10_long_stress_30pages.pdf", timeout_s=240.0)
    assert code == 200 and j10["status"] == "completed", j10
    assert pm10 < 300.0
    _record("10_long_stress_30pages.pdf", j10["result"], t10, True, f"max_poll={pm10}ms")

    # 12. 3x Determinism Audit on Case 02 and Case 03
    det_matrix: Dict[str, List[Dict[str, Any]]] = {"02_clean_apa7_complex.pdf": [], "03_high_plagiarism_verbatim.pdf": []}
    for fname in det_matrix:
        for run_idx in range(3):
            c, j, _, _ = _submit_and_poll(CORPUS_DIR / fname)
            assert c == 200 and j["status"] == "completed"
            rr = j["result"]
            det_matrix[fname].append({
                "run": run_idx + 1,
                "originality": rr["originality_score"],
                "spans": len(rr["plagiarism_matches"]),
                "ai_risk": rr["ai_risk_score"],
                "citation_health": rr["citation_health_score"],
            })
        runs = det_matrix[fname]
        assert runs[0]["originality"] == runs[1]["originality"] == runs[2]["originality"]
        assert runs[0]["spans"] == runs[1]["spans"] == runs[2]["spans"]
        assert runs[0]["ai_risk"] == runs[1]["ai_risk"] == runs[2]["ai_risk"]
        assert runs[0]["citation_health"] == runs[1]["citation_health"] == runs[2]["citation_health"]

    METRICS_OUT.write_text(
        json.dumps({"scorecard": scorecard, "determinism": det_matrix, "max_poll_ms": pm10}, indent=2),
        encoding="utf-8",
    )
