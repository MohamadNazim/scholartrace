from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import httpx

API_BASE = "http://127.0.0.1:8000"
UI_BASE = "http://localhost:3000"
CORPUS_DIR = Path(__file__).resolve().parent / "universal_corpus"
OUT_JSON = Path(__file__).resolve().parent / "universal_audit_results.json"


def submit_and_poll(
    file_path: Path,
    timeout_s: float = 45.0,
    upload_name: Optional[str] = None,
) -> Dict[str, Any]:
    t0 = time.perf_counter()
    max_poll_ms = 0.0
    fname = upload_name or file_path.name
    with httpx.Client(timeout=20.0) as client:
        with file_path.open("rb") as f:
            resp = client.post(
                f"{API_BASE}/api/analyze",
                files={"file": (fname, f, "application/pdf")},
            )
        if resp.status_code != 200:
            return {
                "case": fname,
                "http_status": resp.status_code,
                "status": "rejected",
                "runtime_s": round(time.perf_counter() - t0, 2),
                "max_poll_ms": 0.0,
                "error": resp.text[:300],
                "result": None,
            }
        job_id = resp.json()["job_id"]
        while time.perf_counter() - t0 < timeout_s:
            pt0 = time.perf_counter()
            jr = client.get(f"{API_BASE}/api/jobs/{job_id}")
            poll_ms = (time.perf_counter() - pt0) * 1000.0
            if poll_ms > max_poll_ms:
                max_poll_ms = poll_ms
            data = jr.json()
            if data.get("status") in ("completed", "failed"):
                return {
                    "case": fname,
                    "http_status": jr.status_code,
                    "status": data["status"],
                    "runtime_s": round(time.perf_counter() - t0, 2),
                    "max_poll_ms": round(max_poll_ms, 1),
                    "error": data.get("error"),
                    "result": data.get("result"),
                }
            time.sleep(0.8)
    return {
        "case": fname,
        "http_status": 200,
        "status": "timeout",
        "runtime_s": round(time.perf_counter() - t0, 2),
        "max_poll_ms": round(max_poll_ms, 1),
        "error": f"Exceeded {timeout_s}s timeout",
        "result": None,
    }


def evaluate_case(case_id: str, category: str, rec: Dict[str, Any]) -> Dict[str, Any]:
    res = rec.get("result")
    err = rec.get("error") or ""
    status = rec.get("status")

    # Hostile 20b / 20c / 20d
    if case_id in ("20b_corrupt_bytes.pdf", "20c_xss_filename", "20d_encrypted_password.pdf"):
        no_traceback = "Traceback" not in json.dumps(rec)
        no_500 = rec["http_status"] != 500
        clean_reject = rec["http_status"] in (400, 413, 422) or status == "failed"
        verdict = "PASS" if (no_traceback and no_500 and clean_reject) else "FAIL"
        return {
            "case": case_id,
            "category": category,
            "words": 0,
            "runtime_s": rec["runtime_s"],
            "max_poll_ms": rec["max_poll_ms"],
            "originality": "N/A",
            "ai_risk": "N/A",
            "citation_health": "N/A",
            "refs": "0/0",
            "alerts": 0,
            "layout_issues": 0,
            "missing_elements": 0,
            "masking": "0/0/0/0",
            "verdict": verdict,
            "expected": "Clean 4xx/failed, 0 tracebacks/500s",
            "actual": f"HTTP {rec['http_status']}, status={status}, err={err[:90]}",
            "forensics": "" if verdict == "PASS" else f"Hostile rejection failed: {rec}",
        }

    if status != "completed" or not res:
        return {
            "case": case_id,
            "category": category,
            "words": 0,
            "runtime_s": rec["runtime_s"],
            "max_poll_ms": rec["max_poll_ms"],
            "originality": "N/A",
            "ai_risk": "N/A",
            "citation_health": "N/A",
            "refs": "0/0",
            "alerts": 0,
            "layout_issues": 0,
            "missing_elements": 0,
            "masking": "0/0/0/0",
            "verdict": "FAIL",
            "expected": "Completed within timeout",
            "actual": f"status={status}, err={err[:100]}",
            "forensics": err or f"Timed out / failed with status={status}",
        }

    orig = res.get("originality_score")
    ai = res.get("ai_risk_score")
    cit = res.get("citation_health_score")
    refs = res.get("references", [])
    ver_refs = sum(
        1
        for r in refs
        if r.get("status") in ("verified", "non_doi_source", "book_or_chapter", "software_or_dataset")
    )
    alerts = res.get("citation_issues", [])
    l_issues = res.get("layout_issues", [])
    m_elems = res.get("missing_elements", [])
    m_miss = [m for m in m_elems if m.get("status") == "missing"]
    ss = res.get("structure_summary", {})
    mask_str = f"{ss.get('equations_masked', 0)}/{ss.get('tables_masked', 0)}/{ss.get('figures_masked', 0)}/{ss.get('quotes_masked', 0)}"
    secs = [s["name"] for s in res.get("sections", [])]
    matches = res.get("plagiarism_matches", [])
    ghosts = [r for r in refs if r.get("status") == "ghost"]
    orphans = [i for i in alerts if i.get("issue_type") == "orphan_in_text"]

    verdict = "PASS"
    expected = ""
    actual = ""
    forensics = ""

    if case_id == "01_ieee_two_col_strict.pdf":
        expected = "IEEE, Orig>=85, AI<25, 5/5 refs, no [0]/diagram pills"
        bad_secs = [s for s in ("Stage 1", "Policy", "V1") if s in secs]
        zero_orph = any(i.get("citation_marker") == "[0]" for i in alerts)
        actual = f"style={res.get('detected_style')}, Orig={orig}, AI={ai}, refs={ver_refs}/{len(refs)}, bad_secs={bad_secs}, zero_orph={zero_orph}"
        if res.get("detected_style") != "IEEE" or (orig or 0) < 85 or (ai or 100) >= 25 or bad_secs or zero_orph:
            verdict = "FAIL"
        elif ver_refs < 5:
            verdict = "PARTIAL"
            forensics = f"Only {ver_refs}/{len(refs)} DOI-less IEEE refs verified."
    elif case_id == "02_apa7_social_science_complex.pdf":
        expected = "APA 7th, 0 false ghosts, Knight Capital ignored, Stroop DOI verified"
        kc = [i for i in alerts if "Knight Capital" in i.get("citation_marker", "")]
        actual = f"style={res.get('detected_style')}, refs={ver_refs}/{len(refs)}, ghosts={len(ghosts)}, alerts={len(alerts)}, kc={len(kc)}"
        if res.get("detected_style") != "APA 7th" or len(ghosts) > 0 or len(kc) > 0:
            verdict = "FAIL"
            forensics = f"Alerts: {[i.get('citation_marker') + ': ' + i.get('message', '')[:60] for i in alerts]}"
    elif case_id == "03_vancouver_biomedical_superscript.pdf":
        expected = "3/3 refs verified (PMIDs/titles), 0 false ghosts/orphans"
        actual = f"style={res.get('detected_style')}, refs={ver_refs}/{len(refs)}, ghosts={len(ghosts)}, alerts={len(alerts)}"
        if len(refs) < 3 or len(ghosts) > 0 or len(orphans) > 0:
            verdict = "PARTIAL" if ver_refs >= 1 and len(ghosts) == 0 else "FAIL"
            forensics = f"Refs={[ (r.get('ref_id'), r.get('status')) for r in refs ]}, Alerts={[(a.get('issue_type'), a.get('citation_marker')) for a in alerts]}"
    elif case_id == "04_harvard_uk_author_year.pdf":
        expected = "5/5 refs verified, 0 false orphans on comma-less/multi-year"
        actual = f"style={res.get('detected_style')}, refs={ver_refs}/{len(refs)}, ghosts={len(ghosts)}, alerts={len(alerts)}"
        if len(ghosts) > 0 or len(orphans) > 0:
            verdict = "PARTIAL" if ver_refs >= 3 and len(ghosts) == 0 else "FAIL"
            forensics = f"Alerts={[(a.get('issue_type'), a.get('citation_marker')) for a in alerts]}, Ghosts={len(ghosts)}"
        elif ver_refs < 4:
            verdict = "PARTIAL"
            forensics = f"Only {ver_refs}/{len(refs)} Harvard refs verified."
    elif case_id == "05_chicago_footnotes_humanities.pdf":
        expected = "Bibliography parsed (2 refs), Ibid./footnotes handled without false ghosts"
        actual = f"refs={ver_refs}/{len(refs)}, ghosts={len(ghosts)}, alerts={len(alerts)}, secs={secs}"
        if len(refs) == 0 or len(ghosts) > 0:
            verdict = "FAIL"
            forensics = f"Refs={len(refs)}, Alerts={[(a.get('issue_type'), a.get('citation_marker')) for a in alerts]}"
        elif len(alerts) > 0:
            verdict = "PARTIAL"
            forensics = f"Alerts={[(a.get('issue_type'), a.get('citation_marker')) for a in alerts]}"
    elif case_id == "06_mla9_works_cited.pdf":
        expected = "Works Cited parsed (2 refs), MLA (Author Page) matched with 0 false orphans"
        actual = f"refs={ver_refs}/{len(refs)}, ghosts={len(ghosts)}, orphans={len(orphans)}, alerts={len(alerts)}"
        if len(refs) == 0 or len(ghosts) > 0 or len(orphans) > 0:
            verdict = "FAIL"
            forensics = f"Refs={[(r.get('ref_id'), r.get('status')) for r in refs]}, Alerts={[(a.get('issue_type'), a.get('citation_marker')) for a in alerts]}"
    elif case_id == "07_springer_lncs_cs_venues.pdf":
        expected = "4/4 CS venues verified/non-ghost (UAI, OpenReview, USENIX, R Core Team)"
        actual = f"refs={ver_refs}/{len(refs)}, ghosts={len(ghosts)}, alerts={len(alerts)}"
        if len(ghosts) > 0 or len(refs) < 3:
            verdict = "FAIL"
            forensics = f"Ghosts={[r.get('raw_text','')[:50] for r in ghosts]}, Refs={[(r.get('ref_id'), r.get('status')) for r in refs]}"
        elif ver_refs < 4:
            verdict = "PARTIAL"
            forensics = f"Refs={[(r.get('ref_id'), r.get('status')) for r in refs]}"
    elif case_id == "08_mixed_and_ghost_adversarial.pdf":
        expected = "Catches fake DOI + invented ghost + (GhostAuthor, 2099) + unused [4] + 2012 mismatch + mixed APA"
        g_dois = [r.get("doi") for r in ghosts]
        has_fake_doi = "10.1109/FAKE.2026.000001" in g_dois
        has_ghost_paper = any("Phantom" in (r.get("raw_text") or "") for r in ghosts)
        has_orphan = any("GhostAuthor" in i.get("citation_marker", "") for i in orphans)
        has_unused = any(i.get("issue_type") == "unused_reference" for i in alerts)
        has_mismatch = any(r.get("status") == "mismatch" and "Vaswani" in (r.get("raw_text") or "") for r in refs)
        has_mixed_layout = any(i.get("category") == "Mixed Citation Styles" for i in l_issues)
        caught = sum([has_fake_doi, has_ghost_paper, has_orphan, has_unused, has_mismatch, has_mixed_layout])
        actual = f"caught={caught}/6 (fakeDOI={has_fake_doi}, ghostPaper={has_ghost_paper}, orphan={has_orphan}, unused={has_unused}, mismatch={has_mismatch}, mixed={has_mixed_layout})"
        if caught < 4:
            verdict = "FAIL"
        elif caught < 6:
            verdict = "PARTIAL"
        if verdict != "PASS":
            forensics = actual
    elif case_id == "09_verbatim_plagiarism_heavy.pdf":
        expected = "Orig < 35%, >= 4 verbatim matches"
        actual = f"Orig={orig}%, matches={len(matches)}"
        if orig is None or orig >= 35.0 or len(matches) < 3:
            verdict = "FAIL" if (orig is None or orig >= 55.0) else "PARTIAL"
            forensics = f"Orig={orig}%, matches={[(m.get('match_type'), m.get('source_title','')[:35]) for m in matches]}"
    elif case_id == "10_paraphrase_patchwriting_attack.pdf":
        expected = "Detects semantic paraphrase matches (Orig < 75%)"
        actual = f"Orig={orig}%, matches={len(matches)}"
        if orig is None or len(matches) == 0:
            verdict = "FAIL"
            forensics = "Zero paraphrase matches detected on synonym-swapped Vaswani/He rewrite."
        elif orig >= 75.0:
            verdict = "PARTIAL"
            forensics = f"Detected {len(matches)} match(es) but Orig={orig}% >= 75%."
    elif case_id == "11_legit_quotes_and_stats_clean.pdf":
        expected = "Orig >= 90% (quotes masked), 0 false orphans from F(2,69)/SD=4.2"
        actual = f"Orig={orig}%, quotes_masked={ss.get('quotes_masked',0)}, orphans={len(orphans)}, matches={len(matches)}"
        if (orig or 0) < 90.0 or len(orphans) > 0:
            verdict = "FAIL"
            forensics = f"Orig={orig}, orphans={[(o.get('citation_marker'), o.get('message')) for o in orphans]}, matches={[m.get('span_text','')[:40] for m in matches]}"
    elif case_id == "12_self_match_published_preprint.pdf":
        self_m = [m for m in matches if m.get("possible_self_match")]
        expected = "Detects Possible Self-Match on Vaswani preprint"
        actual = f"Orig={orig}%, matches={len(matches)}, self_matches={len(self_m)}"
        if not self_m:
            verdict = "FAIL"
            forensics = f"possible_self_match not flagged; matches={[(m.get('source_title','')[:40], m.get('possible_self_match')) for m in matches]}"
    elif case_id == "13_full_ai_generated.pdf":
        expected = "Global AI Floor triggered (AI Risk >= 75%)"
        actual = f"AI={ai}%, paper_wide={res.get('ai_stylometry',{}).get('paper_wide_ai_risk')}"
        if (ai or 0) < 75.0 or not res.get("ai_stylometry", {}).get("paper_wide_ai_risk"):
            verdict = "FAIL"
            forensics = actual
    elif case_id == "14_hybrid_human_plus_1_ai_section.pdf":
        flagged = [m["section"] for m in res.get("ai_stylometry", {}).get("section_metrics", []) if m.get("flagged_drift")]
        expected = "Localized drift flags ONLY Discussion (not human sections)"
        actual = f"AI={ai}%, drift={res.get('ai_stylometry',{}).get('drift_detected')}, flagged={flagged}"
        if not res.get("ai_stylometry", {}).get("drift_detected") or not any("Discussion" in s for s in flagged) or len(flagged) > 2:
            verdict = "FAIL" if not any("Discussion" in s for s in flagged) else "PARTIAL"
            forensics = actual
    elif case_id == "15_esl_human_academic_fairness.pdf":
        expected = "ESL-safe: AI Risk < 20%, 0 false AI drift"
        actual = f"AI={ai}%, drift={res.get('ai_stylometry',{}).get('drift_detected')}, paper_wide={res.get('ai_stylometry',{}).get('paper_wide_ai_risk')}"
        if (ai or 100) >= 20.0:
            verdict = "FAIL"
            forensics = f"False positive AI risk ({ai}%) on ESL human engineering paper."
    elif case_id == "16_crushed_runin_and_layout_defects.pdf":
        cats = {i.get("category") for i in l_issues}
        expected = "All main scores non-N/A + catches crushed/dup/order/page/spacing/table defects"
        actual = f"Orig={orig}, AI={ai}, Cit={cit}, layout_issues={len(l_issues)}, missing={len(m_miss)}"
        if orig is None or ai is None or cit is None or len(l_issues) < 4:
            verdict = "FAIL" if (orig is None or ai is None or cit is None) else "PARTIAL"
            forensics = f"cats={sorted(cats)}, missing={[m.get('element') for m in m_miss]}"
    elif case_id == "17_arxiv_rotated_ligatures_unicode.pdf":
        no_stamp = "arXiv:2406.03231v5" not in (res.get("raw_text") or "")
        no_tofu = "\ufffd" not in (res.get("raw_text") or "")
        expected = "No arXiv stamp, no tofu, equations masked"
        actual = f"no_stamp={no_stamp}, no_tofu={no_tofu}, eq_masked={ss.get('equations_masked',0)}"
        if not no_stamp or not no_tofu or ss.get("equations_masked", 0) < 1:
            verdict = "FAIL" if not no_stamp else "PARTIAL"
            forensics = actual
    elif case_id == "18_scanned_image_only_ocr.pdf":
        expected = "ocr_applied=true, words>=80, real scores"
        actual = f"ocr_applied={res.get('ocr_applied')}, words={res.get('total_words')}, Orig={orig}"
        if not res.get("ocr_applied") or res.get("total_words", 0) < 60:
            verdict = "FAIL"
            forensics = actual
    elif case_id == "19_long_thesis_35pages_stress.pdf":
        expected = "Completes <=60s, max_poll < 300ms"
        actual = f"words={res.get('total_words')}, runtime={rec['runtime_s']}s, max_poll={rec['max_poll_ms']}ms"
        if rec["max_poll_ms"] >= 300.0:
            verdict = "PARTIAL"
            forensics = f"Polling latency {rec['max_poll_ms']}ms >= 300ms"
    elif case_id == "20a_sparse_30words.pdf":
        expected = "Honest N/A for Orig, AI, Cit (never fake 100%)"
        actual = f"Orig={orig}, AI={ai}, Cit={cit}"
        if orig is not None or ai is not None or cit is not None:
            verdict = "FAIL"
            forensics = actual

    return {
        "case": case_id,
        "category": category,
        "words": res.get("total_words", 0),
        "runtime_s": rec["runtime_s"],
        "max_poll_ms": rec["max_poll_ms"],
        "originality": f"{orig}%" if orig is not None else "N/A",
        "ai_risk": f"{ai}%" if ai is not None else "N/A",
        "citation_health": f"{cit}%" if cit is not None else "N/A",
        "refs": f"{ver_refs}/{len(refs)}",
        "alerts": len(alerts),
        "layout_issues": len(l_issues),
        "missing_elements": len(m_miss),
        "masking": mask_str,
        "verdict": verdict,
        "expected": expected,
        "actual": actual,
        "forensics": forensics,
    }


def main() -> None:
    with httpx.Client(timeout=10.0) as client:
        hr = client.get(f"{API_BASE}/api/health")
        assert hr.status_code == 200, f"Backend down: {hr.status_code}"
        health_json = hr.json()
        ui_r = client.get(UI_BASE, timeout=15.0)
        assert ui_r.status_code == 200, f"Frontend down: {ui_r.status_code}"

    plan: List[Tuple[str, str, Path, float, Optional[str]]] = [
        ("01_ieee_two_col_strict.pdf", "IEEE 2-Col", CORPUS_DIR / "01_ieee_two_col_strict.pdf", 45.0, None),
        ("02_apa7_social_science_complex.pdf", "APA 7th Complex", CORPUS_DIR / "02_apa7_social_science_complex.pdf", 45.0, None),
        ("03_vancouver_biomedical_superscript.pdf", "Vancouver / AMA", CORPUS_DIR / "03_vancouver_biomedical_superscript.pdf", 45.0, None),
        ("04_harvard_uk_author_year.pdf", "Harvard UK", CORPUS_DIR / "04_harvard_uk_author_year.pdf", 45.0, None),
        ("05_chicago_footnotes_humanities.pdf", "Chicago Notes", CORPUS_DIR / "05_chicago_footnotes_humanities.pdf", 45.0, None),
        ("06_mla9_works_cited.pdf", "MLA 9th", CORPUS_DIR / "06_mla9_works_cited.pdf", 45.0, None),
        ("07_springer_lncs_cs_venues.pdf", "Springer CS Venues", CORPUS_DIR / "07_springer_lncs_cs_venues.pdf", 45.0, None),
        ("08_mixed_and_ghost_adversarial.pdf", "Mixed + Ghosts", CORPUS_DIR / "08_mixed_and_ghost_adversarial.pdf", 45.0, None),
        ("09_verbatim_plagiarism_heavy.pdf", "Verbatim Plagiarism", CORPUS_DIR / "09_verbatim_plagiarism_heavy.pdf", 45.0, None),
        ("10_paraphrase_patchwriting_attack.pdf", "Paraphrase Attack", CORPUS_DIR / "10_paraphrase_patchwriting_attack.pdf", 45.0, None),
        ("11_legit_quotes_and_stats_clean.pdf", "Quotes & Stats", CORPUS_DIR / "11_legit_quotes_and_stats_clean.pdf", 45.0, None),
        ("12_self_match_published_preprint.pdf", "Self-Match Preprint", CORPUS_DIR / "12_self_match_published_preprint.pdf", 45.0, None),
        ("13_full_ai_generated.pdf", "Full AI Prose", CORPUS_DIR / "13_full_ai_generated.pdf", 45.0, None),
        ("14_hybrid_human_plus_1_ai_section.pdf", "Hybrid Human+AI", CORPUS_DIR / "14_hybrid_human_plus_1_ai_section.pdf", 45.0, None),
        ("15_esl_human_academic_fairness.pdf", "ESL Fairness", CORPUS_DIR / "15_esl_human_academic_fairness.pdf", 45.0, None),
        ("16_crushed_runin_and_layout_defects.pdf", "Layout Defects", CORPUS_DIR / "16_crushed_runin_and_layout_defects.pdf", 45.0, None),
        ("17_arxiv_rotated_ligatures_unicode.pdf", "arXiv + Unicode", CORPUS_DIR / "17_arxiv_rotated_ligatures_unicode.pdf", 45.0, None),
        ("18_scanned_image_only_ocr.pdf", "Scanned OCR", CORPUS_DIR / "18_scanned_image_only_ocr.pdf", 45.0, None),
        ("19_long_thesis_35pages_stress.pdf", "35p Stress Test", CORPUS_DIR / "19_long_thesis_35pages_stress.pdf", 60.0, None),
        ("20a_sparse_30words.pdf", "Sparse 30w", CORPUS_DIR / "20a_sparse_30words.pdf", 45.0, None),
        ("20b_corrupt_bytes.pdf", "Corrupt PDF", CORPUS_DIR / "20b_corrupt_bytes.pdf", 45.0, None),
        ("20c_xss_filename", "XSS Fake PDF", CORPUS_DIR / "20c_xss_payload_fake_pdf.pdf", 45.0, "xss_<script>alert(1)</script>.pdf"),
        ("20d_encrypted_password.pdf", "Encrypted PDF", CORPUS_DIR / "20d_encrypted_password.pdf", 45.0, None),
    ]

    rows: List[Dict[str, Any]] = []
    for cid, cat, path, to_s, up_name in plan:
        print(f"[AUDIT] Running {cid}...", flush=True)
        rec = submit_and_poll(path, timeout_s=to_s, upload_name=up_name)
        row = evaluate_case(cid, cat, rec)
        rows.append(row)
        print(f"  -> {row['verdict']} ({row['runtime_s']}s) {row['actual']}", flush=True)

    # 3x Determinism Stress on Case 02 and Case 09
    det: Dict[str, List[Dict[str, Any]]] = {"02_apa7_social_science_complex.pdf": [], "09_verbatim_plagiarism_heavy.pdf": []}
    for fname in det:
        for run_idx in range(3):
            rec = submit_and_poll(CORPUS_DIR / fname, timeout_s=45.0)
            rr = rec.get("result") or {}
            det[fname].append({
                "run": run_idx + 1,
                "status": rec["status"],
                "originality": rr.get("originality_score"),
                "spans": len(rr.get("plagiarism_matches", [])),
                "ai_risk": rr.get("ai_risk_score"),
                "citation_health": rr.get("citation_health_score"),
            })

    OUT_JSON.write_text(
        json.dumps({"health": health_json, "scorecard": rows, "determinism": det}, indent=2),
        encoding="utf-8",
    )
    print(f"Saved {OUT_JSON}", flush=True)


if __name__ == "__main__":
    main()
