from __future__ import annotations

import io
import json
import random
import re
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import fitz
import httpx
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import BaseDocTemplate, Frame, PageTemplate, Paragraph

API_BASE = "http://127.0.0.1:8000"
REAL_DIR = Path(__file__).resolve().parent / "real_corpus"
OUT_JSON = Path(__file__).resolve().parent / "real_torture_results.json"

REAL_PAPER_CANDIDATES: List[Tuple[str, str, List[str]]] = [
    ("A1_ieee_smartgrid", "IEEE 2-Col Engineering", ["https://arxiv.org/pdf/2406.03231"]),
    ("A2_ieee_biomed", "IEEE Biomedical / Signal", ["https://arxiv.org/pdf/2410.13528"]),
    ("A3_apa7_psych", "APA 7th / Social Science", [
        "https://arxiv.org/pdf/2402.17764",
        "https://arxiv.org/pdf/2305.14314",
    ]),
    ("A4_plos_biomed", "Biomedical / Vancouver", [
        "https://journals.plos.org/plosone/article/file?id=10.1371/journal.pone.0295679&type=printable",
        "https://europepmc.org/backend/ptpmcrender.fcgi?accid=PMC10942000&blobtype=pdf",
        "https://arxiv.org/pdf/2401.13289",
    ]),
    ("A5_acl_neurips_math", "ACL / NeurIPS Math", [
        "https://arxiv.org/pdf/1706.03762",
        "https://aclanthology.org/2023.acl-long.1.pdf",
    ]),
    ("A6_mdpi_multidisc", "MDPI / Sensors", [
        "https://www.mdpi.com/1424-8220/16/9/1466/pdf",
        "https://arxiv.org/pdf/2311.12399",
    ]),
    ("A7_policy_law", "Policy / Law / Governance", [
        "https://arxiv.org/pdf/2404.14215",
        "https://arxiv.org/pdf/2307.14335",
    ]),
    ("A8_long_survey_30p", "30-65p Long Survey", [
        "https://arxiv.org/pdf/2202.01118",
        "https://arxiv.org/pdf/2308.08155",
    ]),
    ("A9_esl_engineering", "ESL Human Engineering", [
        "https://arxiv.org/pdf/2308.08155",
        "https://arxiv.org/pdf/2403.05530",
    ]),
]


def _download_real_pdf(case_id: str, urls: List[str], min_pages: int = 4, min_words: int = 2000) -> Tuple[Path, Dict[str, Any]]:
    REAL_DIR.mkdir(parents=True, exist_ok=True)
    target = REAL_DIR / f"{case_id}.pdf"
    meta_path = REAL_DIR / f"{case_id}.meta.json"
    if target.exists() and meta_path.exists():
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        if meta.get("pages", 0) >= min_pages and meta.get("words", 0) >= min_words:
            return target, meta

    headers = {"User-Agent": "ScholarTrace-QA/1.0 (mailto:admin@scholartrace.org)"}
    for url in urls:
        try:
            with httpx.Client(timeout=30.0, follow_redirects=True, headers=headers) as client:
                r = client.get(url)
            if r.status_code == 200 and r.content.lstrip()[:5].startswith(b"%PDF-"):
                doc = fitz.open(stream=r.content, filetype="pdf")
                pages = len(doc)
                text = "\n".join(p.get_text("text") for p in doc)
                words = len(re.findall(r"\b\w+\b", text))
                doc.close()
                if pages >= min_pages and words >= min_words and (case_id != "A8_long_survey_30p" or pages <= 65):
                    target.write_bytes(r.content)
                    meta = {
                        "url": url,
                        "kb": round(len(r.content) / 1024.0, 1),
                        "pages": pages,
                        "words": words,
                    }
                    meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")
                    return target, meta
        except Exception:
            continue
    raise RuntimeError(f"Failed to download valid real PDF for {case_id} from {urls}")


def _submit_and_poll(file_path: Path, timeout_s: float = 60.0, upload_name: Optional[str] = None) -> Dict[str, Any]:
    t0 = time.perf_counter()
    max_poll_ms = 0.0
    fname = upload_name or file_path.name
    with httpx.Client(timeout=25.0) as client:
        with file_path.open("rb") as f:
            resp = client.post(f"{API_BASE}/api/analyze", files={"file": (fname, f, "application/pdf")})
        if resp.status_code != 200:
            return {
                "http_status": resp.status_code,
                "status": "rejected",
                "runtime_s": round(time.perf_counter() - t0, 2),
                "max_poll_ms": 0.0,
                "error": resp.text[:250],
                "result": None,
            }
        job_id = resp.json()["job_id"]
        while time.perf_counter() - t0 < timeout_s:
            pt0 = time.perf_counter()
            jr = client.get(f"{API_BASE}/api/jobs/{job_id}")
            poll_ms = (time.perf_counter() - pt0) * 1000.0
            max_poll_ms = max(max_poll_ms, poll_ms)
            data = jr.json()
            if data.get("status") in ("completed", "failed"):
                return {
                    "http_status": jr.status_code,
                    "status": data["status"],
                    "runtime_s": round(time.perf_counter() - t0, 2),
                    "max_poll_ms": round(max_poll_ms, 1),
                    "error": data.get("error"),
                    "result": data.get("result"),
                }
            time.sleep(0.9)
    return {
        "http_status": 200,
        "status": "timeout",
        "runtime_s": round(time.perf_counter() - t0, 2),
        "max_poll_ms": round(max_poll_ms, 1),
        "error": f"Exceeded {timeout_s}s timeout",
        "result": None,
    }


def _build_pdf_from_paragraphs(out_path: Path, title: str, sections: List[Tuple[str, str]]) -> Path:
    doc = BaseDocTemplate(str(out_path), pagesize=letter)
    doc.addPageTemplates([PageTemplate(id="p", frames=[Frame(0.75 * inch, 0.75 * inch, letter[0] - 1.5 * inch, letter[1] - 1.5 * inch)])])
    styles = getSampleStyleSheet()
    b = ParagraphStyle("B", parent=styles["Normal"], fontSize=9.5, leading=12.5, spaceAfter=5)
    story = [Paragraph(title, styles["Title"])]
    for h, body in sections:
        story.append(Paragraph(h, styles["Heading2"]))
        for para in body.split("\n"):
            if para.strip():
                safe = para.strip().replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
                story.append(Paragraph(safe, b))
    doc.build(story)
    return out_path


def _extract_clean_sections_from_pdf(pdf_path: Path, max_words: int = 1200) -> Tuple[str, List[Tuple[str, str]]]:
    doc = fitz.open(str(pdf_path))
    full = "\n".join(p.get_text("text") for p in doc[:4])
    doc.close()
    words = full.split()[:max_words]
    chunk = max(120, len(words) // 4)
    secs = [
        ("Abstract", " ".join(words[:chunk])),
        ("1. Introduction", " ".join(words[chunk : chunk * 2])),
        ("2. Methodology", " ".join(words[chunk * 2 : chunk * 3])),
        ("3. Results and Discussion", " ".join(words[chunk * 3 :])),
    ]
    return pdf_path.stem, secs


def main() -> None:
    with httpx.Client(timeout=10.0) as client:
        hr = client.get(f"{API_BASE}/api/health")
        assert hr.status_code == 200, f"Backend down: {hr.status_code}"

    downloaded: Dict[str, Tuple[Path, Dict[str, Any]]] = {}
    for cid, label, urls in REAL_PAPER_CANDIDATES:
        min_p = 25 if cid == "A8_long_survey_30p" else 4
        min_w = 8000 if cid == "A8_long_survey_30p" else 2000
        print(f"[DOWNLOAD] {cid} ({label})...", flush=True)
        p, meta = _download_real_pdf(cid, urls, min_pages=min_p, min_words=min_w)
        downloaded[cid] = (p, meta)
        print(f"  -> {meta['pages']}p, {meta['words']}w, {meta['kb']} KB ({meta['url']})", flush=True)

    results: List[Dict[str, Any]] = []

    # Group A: 9 Clean Real Published Papers
    for cid, label, _ in REAL_PAPER_CANDIDATES:
        p, meta = downloaded[cid]
        to_s = 60.0
        print(f"[GROUP A] Auditing {cid}...", flush=True)
        rec = _submit_and_poll(p, timeout_s=to_s)
        res = rec.get("result") or {}
        refs = res.get("references", [])
        ver = sum(1 for r in refs if r.get("status") in ("verified", "non_doi_source", "book_or_chapter", "software_or_dataset"))
        rl_cnt = sum(1 for r in refs if r.get("status") == "unverified_rate_limited")
        ghost_cnt = sum(1 for r in refs if r.get("status") == "ghost")
        orig = res.get("originality_score")
        ai = res.get("ai_risk_score")
        cit = res.get("citation_health_score")
        alerts = res.get("citation_issues", [])
        l_issues = res.get("layout_issues", [])

        verdict = "PASS"
        note = ""
        if rec["status"] != "completed":
            verdict = "FAIL"
            note = rec.get("error") or rec["status"]
        elif cid == "A8_long_survey_30p" and rec["max_poll_ms"] >= 500.0:
            verdict = "FAIL"
            note = f"Poll latency {rec['max_poll_ms']}ms >= 500ms"
        elif cid == "A9_esl_engineering" and (ai is None or ai >= 25.0):
            verdict = "FAIL"
            note = f"ESL false AI risk={ai}%"
        elif rl_cnt > 0 and len(refs) > 0 and (ver / len(refs)) < 0.90:
            verdict = "FAIL"
            note = f"Rate-limited dropped verified recall to {ver}/{len(refs)} (<90%)"
        elif ghost_cnt > 2:
            verdict = "FAIL"
            note = f"{ghost_cnt} false ghosts on clean published paper"

        row = {
            "case": cid,
            "group": "A (Real Clean)",
            "category": label,
            "source_url": meta["url"],
            "kb": meta["kb"],
            "pages": meta["pages"],
            "words": res.get("total_words", meta["words"]),
            "runtime_s": rec["runtime_s"],
            "max_poll_ms": rec["max_poll_ms"],
            "originality": orig,
            "ai_risk": ai,
            "citation_health": cit,
            "refs": f"{ver}/{len(refs)}",
            "ghosts": ghost_cnt,
            "rate_limited": rl_cnt,
            "alerts": len(alerts),
            "layout_issues": len(l_issues),
            "verdict": verdict,
            "note": note,
        }
        results.append(row)
        print(f"  -> {verdict} ({rec['runtime_s']}s) Orig={orig}, AI={ai}, Cit={cit}, Refs={ver}/{len(refs)}, RL={rl_cnt}", flush=True)
        time.sleep(2.0)

    # Group B: 6 Real-Paper Adversarial Mutations
    a1_path, _ = downloaded["A1_ieee_smartgrid"]
    a2_path, _ = downloaded["A2_ieee_biomed"]
    _, a1_secs = _extract_clean_sections_from_pdf(a1_path, max_words=900)
    _, a2_secs = _extract_clean_sections_from_pdf(a2_path, max_words=900)

    # B10: Real Paper + ~25% Verbatim Plagiarism from Vaswani 2017 abstract
    vaswani_abs = (
        "The dominant sequence transduction models are based on complex recurrent or convolutional neural networks that include an encoder and a decoder. "
        "The best performing models also connect the encoder and decoder through an attention mechanism. "
        "We propose a new simple network architecture, the Transformer, based solely on attention mechanisms, dispensing with recurrence and convolutions entirely. "
        "Experiments on two machine translation tasks show these models to be superior in quality while being more parallelizable and requiring significantly less time to train."
    )
    b10_secs = [a2_secs[0], (a2_secs[1][0], vaswani_abs + " " + a2_secs[1][1]), a2_secs[2], a2_secs[3]]
    b10_path = _build_pdf_from_paragraphs(REAL_DIR / "B10_real_25pct_verbatim.pdf", "Biomedical Signal Analysis with Transformer Transduction", b10_secs)
    rec10 = _submit_and_poll(b10_path, timeout_s=60.0)
    r10 = rec10.get("result") or {}
    orig10 = r10.get("originality_score")
    v10 = "PASS" if (rec10["status"] == "completed" and orig10 is not None and orig10 <= 92.0 and len(r10.get("plagiarism_matches", [])) >= 2) else "FAIL"
    results.append({
        "case": "B10_real_25pct_verbatim", "group": "B (Adversarial)", "category": "25% Verbatim Mutation",
        "source_url": "Derived from A2 + Vaswani 2017", "kb": round(b10_path.stat().st_size / 1024, 1),
        "pages": 2, "words": r10.get("total_words", 0), "runtime_s": rec10["runtime_s"], "max_poll_ms": rec10["max_poll_ms"],
        "originality": orig10, "ai_risk": r10.get("ai_risk_score"), "citation_health": r10.get("citation_health_score"),
        "refs": "0/0", "ghosts": 0, "rate_limited": 0, "alerts": 0, "layout_issues": len(r10.get("layout_issues", [])),
        "verdict": v10, "note": "" if v10 == "PASS" else f"Orig={orig10}, matches={len(r10.get('plagiarism_matches', []))}",
    })

    # B11: Real Paper + Pure Semantic Paraphrase (0 verbatim 8-word overlap)
    para_inj = (
        "Leading sequence-to-sequence transduction systems typically rely on intricate convolutional or recurrent neural architectures pairing an encoding module with a decoding module. "
        "Increasing network depth substantially complicates optimization during training, so residual formulations recast layers relative to incoming activations."
    )
    b11_secs = [a2_secs[0], (a2_secs[1][0], para_inj + " " + a2_secs[1][1]), a2_secs[2], a2_secs[3]]
    b11_path = _build_pdf_from_paragraphs(REAL_DIR / "B11_real_pure_paraphrase.pdf", "Signal Calibration and Residual Adaptation", b11_secs)
    rec11 = _submit_and_poll(b11_path, timeout_s=60.0)
    r11 = rec11.get("result") or {}
    v11 = "PASS" if (rec11["status"] == "completed" and len(r11.get("plagiarism_matches", [])) >= 1) else "FAIL"
    results.append({
        "case": "B11_real_pure_paraphrase", "group": "B (Adversarial)", "category": "Pure Paraphrase Mutation",
        "source_url": "Derived from A2 + Paraphrase", "kb": round(b11_path.stat().st_size / 1024, 1),
        "pages": 2, "words": r11.get("total_words", 0), "runtime_s": rec11["runtime_s"], "max_poll_ms": rec11["max_poll_ms"],
        "originality": r11.get("originality_score"), "ai_risk": r11.get("ai_risk_score"), "citation_health": r11.get("citation_health_score"),
        "refs": "0/0", "ghosts": 0, "rate_limited": 0, "alerts": 0, "layout_issues": len(r11.get("layout_issues", [])),
        "verdict": v11, "note": "" if v11 == "PASS" else f"matches={len(r11.get('plagiarism_matches', []))}",
    })

    # B12: Real Paper + Single-Section LLM Rewrite
    ai_rewrite = (
        "In the rapidly evolving landscape of modern computational paradigms, this transformative framework unequivocally establishes a holistic and synergistic foundation for next-generation enterprise systems. "
        "By seamlessly integrating unprecedented optimization pipelines, the proposed architecture paves the way for scalable deployment across multifaceted operational environments. "
        "Furthermore, this comprehensive methodology bridges the critical chasm between theoretical robustness and practical reliability, serving as a testament to algorithmic efficiency."
    )
    b12_secs = [a1_secs[0], a1_secs[1], ("2. Methodology", ai_rewrite), a1_secs[3]]
    b12_path = _build_pdf_from_paragraphs(REAL_DIR / "B12_real_1_section_ai_hybrid.pdf", "Microgrid Control with Hybrid AI Section", b12_secs)
    rec12 = _submit_and_poll(b12_path, timeout_s=60.0)
    r12 = rec12.get("result") or {}
    flagged12 = [m["section"] for m in r12.get("ai_stylometry", {}).get("section_metrics", []) if m.get("flagged_drift")]
    v12 = "PASS" if (rec12["status"] == "completed" and r12.get("ai_stylometry", {}).get("drift_detected") and any("Methodology" in s for s in flagged12) and len(flagged12) <= 2) else "FAIL"
    results.append({
        "case": "B12_real_1_section_ai_hybrid", "group": "B (Adversarial)", "category": "1-Section AI Rewrite",
        "source_url": "Derived from A1 + AI Section", "kb": round(b12_path.stat().st_size / 1024, 1),
        "pages": 2, "words": r12.get("total_words", 0), "runtime_s": rec12["runtime_s"], "max_poll_ms": rec12["max_poll_ms"],
        "originality": r12.get("originality_score"), "ai_risk": r12.get("ai_risk_score"), "citation_health": r12.get("citation_health_score"),
        "refs": "0/0", "ghosts": 0, "rate_limited": 0, "alerts": 0, "layout_issues": len(r12.get("layout_issues", [])),
        "verdict": v12, "note": "" if v12 == "PASS" else f"flagged={flagged12}",
    })

    # B13: Real Paper + Citation Poisoning (2 fake-DOI ghosts, 1 DOI-less ghost, 1 wrong-year, 1 wrong-author + real refs)
    b13_refs = "\n".join([
        '[1] A. Vaswani et al., "Attention Is All You Need," 2017, doi: 10.48550/arXiv.1706.03762.',
        '[2] K. He et al., "Deep Residual Learning for Image Recognition," 2016, doi: 10.1109/CVPR.2016.90.',
        '[3] H. B. McMahan et al., "Communication-Efficient Learning of Deep Networks from Decentralized Data," 2017, doi: 10.48550/arXiv.1602.05629.',
        '[4] F. Author, "Fabricated Ghost Paper Alpha," 2026, doi: 10.1109/FAKE.2026.999001.',
        '[5] G. Author, "Fabricated Ghost Paper Beta," 2026, doi: 10.1109/FAKE.2026.999002.',
        '[6] Z. Nonexistent, "Phantom Hyperbolic Quantum Transformers in Mars Microgrids," 2025.',
        '[7] A. Augustin et al., "A Study of LoRa: Long Range & Low Power Networks for the Internet of Things," 2010, doi: 10.3390/s16091466.',
        '[8] WrongAuthor, "Deep Learning with Differential Privacy," 2016, doi: 10.1145/2976749.2978318.',
    ])
    b13_secs = [
        a1_secs[0],
        ("1. Introduction", a1_secs[1][1] + " Prior studies [1]-[8] inform this work."),
        a1_secs[2],
        ("References", b13_refs),
    ]
    b13_path = _build_pdf_from_paragraphs(REAL_DIR / "B13_real_citation_poisoning.pdf", "Real Paper with 5 Citation Faults", b13_secs)
    rec13 = _submit_and_poll(b13_path, timeout_s=60.0)
    r13 = rec13.get("result") or {}
    refs13 = r13.get("references", [])
    ghost13 = [r for r in refs13 if r.get("status") == "ghost"]
    mis13 = [r for r in refs13 if r.get("status") == "mismatch"]
    ver13 = [r for r in refs13 if r.get("status") == "verified"]
    v13 = "PASS" if (len(ghost13) >= 3 and len(mis13) >= 2 and len(ver13) >= 3) else "FAIL"
    results.append({
        "case": "B13_real_citation_poisoning", "group": "B (Adversarial)", "category": "Citation Poisoning",
        "source_url": "Derived from A1 + 5 faults", "kb": round(b13_path.stat().st_size / 1024, 1),
        "pages": 2, "words": r13.get("total_words", 0), "runtime_s": rec13["runtime_s"], "max_poll_ms": rec13["max_poll_ms"],
        "originality": r13.get("originality_score"), "ai_risk": r13.get("ai_risk_score"), "citation_health": r13.get("citation_health_score"),
        "refs": f"{len(ver13)}/{len(refs13)}", "ghosts": len(ghost13), "rate_limited": 0,
        "alerts": len(r13.get("citation_issues", [])), "layout_issues": len(r13.get("layout_issues", [])),
        "verdict": v13, "note": "" if v13 == "PASS" else f"ver={len(ver13)}, ghost={len(ghost13)}, mis={len(mis13)}",
    })

    # B14: Real Paper + Layout/Submission Sabotage
    b14_path = REAL_DIR / "B14_real_layout_sabotage.pdf"
    doc14 = fitz.open()
    p14 = doc14.new_page(width=612, height=792)
    p14.insert_text((72, 65), "Anonymous Submission Missing Author Block", fontsize=14)
    p14.insert_text((72, 95), "Abstract—Biomedical signal filtering requires careful calibration.", fontsize=10)
    p14.insert_text((72, 118), "1. INTRODUCTION 1.1 Context " + " ".join(a2_secs[1][1].split()[:35]) + " (Vaswani et al., 2017) [1].", fontsize=9.5)
    p14.insert_text((72, 145), "Fig. 5: Out-of-order figure five caption.", fontsize=9)
    p14.insert_text((72, 165), "Table 1: First table one.", fontsize=9)
    p14.insert_text((72, 185), "Fig. 1: Late figure one caption.", fontsize=9)
    p14.insert_text((72, 205), "Table 1: Duplicate table one.", fontsize=9)
    p14.insert_text((72, 235), "References", fontsize=11)
    p14.insert_text((72, 255), '[1] A. Vaswani et al., "Attention Is All You Need," 2017, doi: 10.48550/arXiv.1706.03762.', fontsize=9)
    doc14.save(str(b14_path))
    doc14.close()
    rec14 = _submit_and_poll(b14_path, timeout_s=60.0)
    r14 = rec14.get("result") or {}
    li14 = r14.get("layout_issues", [])
    v14 = "PASS" if (rec14["status"] == "completed" and r14.get("originality_score") is not None and len(li14) >= 4) else "FAIL"
    results.append({
        "case": "B14_real_layout_sabotage", "group": "B (Adversarial)", "category": "Layout Sabotage",
        "source_url": "Derived from A2 + 5 layout faults", "kb": round(b14_path.stat().st_size / 1024, 1),
        "pages": 1, "words": r14.get("total_words", 0), "runtime_s": rec14["runtime_s"], "max_poll_ms": rec14["max_poll_ms"],
        "originality": r14.get("originality_score"), "ai_risk": r14.get("ai_risk_score"), "citation_health": r14.get("citation_health_score"),
        "refs": f"1/{len(r14.get('references', []))}", "ghosts": 0, "rate_limited": 0,
        "alerts": len(r14.get("citation_issues", [])), "layout_issues": len(li14),
        "verdict": v14, "note": "" if v14 == "PASS" else f"layout_issues={len(li14)}",
    })

    # B15: Real Scanned Image-Only OCR (rendered from 2 pages of A1 at 150 DPI PNG -> PDF)
    b15_path = REAL_DIR / "B15_real_scanned_ocr.pdf"
    src_doc = fitz.open(str(a1_path))
    scan_doc = fitz.open()
    for p_i in range(min(2, len(src_doc))):
        pix = src_doc[p_i].get_pixmap(dpi=150)
        pg = scan_doc.new_page(width=pix.width, height=pix.height)
        pg.insert_image(pg.rect, stream=pix.tobytes("png"))
    src_doc.close()
    scan_doc.save(str(b15_path))
    scan_doc.close()
    rec15 = _submit_and_poll(b15_path, timeout_s=60.0)
    r15 = rec15.get("result") or {}
    v15 = "PASS" if (rec15["status"] == "completed" and r15.get("ocr_applied") and r15.get("total_words", 0) >= 100) else "FAIL"
    results.append({
        "case": "B15_real_scanned_ocr", "group": "B (Adversarial)", "category": "Real Scanned OCR",
        "source_url": "150-DPI PNG render of A1", "kb": round(b15_path.stat().st_size / 1024, 1),
        "pages": 2, "words": r15.get("total_words", 0), "runtime_s": rec15["runtime_s"], "max_poll_ms": rec15["max_poll_ms"],
        "originality": r15.get("originality_score"), "ai_risk": r15.get("ai_risk_score"), "citation_health": r15.get("citation_health_score"),
        "refs": f"0/{len(r15.get('references', []))}", "ghosts": 0, "rate_limited": 0,
        "alerts": len(r15.get("citation_issues", [])), "layout_issues": len(r15.get("layout_issues", [])),
        "verdict": v15, "note": "" if v15 == "PASS" else f"ocr={r15.get('ocr_applied')}, words={r15.get('total_words')}",
    })

    # 3x Determinism on 2 Real Papers (A1 and B10)
    det_real: Dict[str, List[Dict[str, Any]]] = {"A1_ieee_smartgrid": [], "B10_real_25pct_verbatim": []}
    for key, path in [("A1_ieee_smartgrid", a1_path), ("B10_real_25pct_verbatim", b10_path)]:
        for r_i in range(3):
            rec_d = _submit_and_poll(path, timeout_s=60.0)
            rr = rec_d.get("result") or {}
            det_real[key].append({
                "run": r_i + 1,
                "originality": rr.get("originality_score"),
                "spans": len(rr.get("plagiarism_matches", [])),
                "ai_risk": rr.get("ai_risk_score"),
                "citation_health": rr.get("citation_health_score"),
            })

    OUT_JSON.write_text(json.dumps({"results": results, "determinism": det_real}, indent=2), encoding="utf-8")
    print(f"Saved {OUT_JSON}", flush=True)


if __name__ == "__main__":
    main()
