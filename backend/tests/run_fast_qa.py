from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any, Dict, List

import httpx

API_BASE = "http://127.0.0.1:8000"
UI_BASE = "http://localhost:3000"
CORPUS_DIR = Path(__file__).resolve().parent / "qa_corpus"
OUT_JSON = Path(__file__).resolve().parent / "fast_qa_metrics.json"


def submit_and_poll(file_path: Path, timeout_s: float = 45.0) -> Dict[str, Any]:
    t0 = time.perf_counter()
    with httpx.Client(timeout=20.0) as client:
        with file_path.open("rb") as f:
            resp = client.post(
                f"{API_BASE}/api/analyze",
                files={"file": (file_path.name, f, "application/pdf")},
            )
        if resp.status_code != 200:
            return {
                "case": file_path.name,
                "http_status": resp.status_code,
                "status": "rejected",
                "runtime_s": round(time.perf_counter() - t0, 2),
                "body": resp.text[:300],
            }
        job_id = resp.json()["job_id"]
        while time.perf_counter() - t0 < timeout_s:
            jr = client.get(f"{API_BASE}/api/jobs/{job_id}")
            data = jr.json()
            if data.get("status") in ("completed", "failed"):
                return {
                    "case": file_path.name,
                    "http_status": jr.status_code,
                    "status": data["status"],
                    "runtime_s": round(time.perf_counter() - t0, 2),
                    "error": data.get("error"),
                    "result": data.get("result"),
                }
            time.sleep(1.0)
    return {
        "case": file_path.name,
        "http_status": 200,
        "status": "timeout",
        "runtime_s": round(time.perf_counter() - t0, 2),
        "error": f"Exceeded {timeout_s}s timeout",
        "result": None,
    }


def evaluate_case(rec: Dict[str, Any]) -> Dict[str, Any]:
    name = rec["case"]
    res = rec.get("result")
    err = rec.get("error") or ""
    passed = False
    note = ""

    if name == "05b_corrupt.pdf":
        passed = rec["http_status"] in (400, 422) or rec["status"] == "failed"
        note = f"HTTP {rec['http_status']} / status={rec['status']}"
        return {
            "case": name,
            "runtime_s": rec["runtime_s"],
            "originality": "N/A",
            "ai_risk": "N/A",
            "citation_health": "N/A",
            "refs": "0/0",
            "alerts": 0,
            "pass": passed,
            "note": note,
        }

    if rec["status"] != "completed" or not res:
        return {
            "case": name,
            "runtime_s": rec["runtime_s"],
            "originality": "N/A",
            "ai_risk": "N/A",
            "citation_health": "N/A",
            "refs": "0/0",
            "alerts": 0,
            "pass": False,
            "note": err or f"status={rec['status']}",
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
    secs = [s["name"] for s in res.get("sections", [])]

    if name == "01_clean_ieee.pdf":
        checks = [
            res.get("detected_style") == "IEEE",
            orig is not None and orig >= 85.0,
            ai is not None and ai < 25.0,
            not any(i.get("citation_marker") == "[0]" for i in alerts),
            "Stage 1" not in secs and "Policy" not in secs and "V1" not in secs,
        ]
        passed = all(checks)
        if not passed:
            note = f"style={res.get('detected_style')}, orig={orig}, ai={ai}, secs={secs}"
    elif name == "02_clean_apa7.pdf":
        ghosts = [r for r in refs if r.get("status") == "ghost"]
        kc = [i for i in alerts if "Knight Capital" in i.get("citation_marker", "")]
        passed = res.get("detected_style") == "APA 7th" and len(ghosts) == 0 and len(kc) == 0
        if not passed:
            note = f"style={res.get('detected_style')}, ghosts={len(ghosts)}, kc={len(kc)}"
    elif name == "03_high_plagiarism_ai.pdf":
        ghosts = [r.get("doi") for r in refs if r.get("status") == "ghost"]
        orphans = [i for i in alerts if i.get("issue_type") == "orphan_in_text"]
        passed = (
            orig is not None
            and orig <= 75.0
            and ai is not None
            and ai >= 65.0
            and "10.1109/FAKE.2026.000001" in ghosts
            and len(orphans) >= 1
        )
        if not passed:
            note = f"orig={orig}, ai={ai}, ghosts={ghosts}, orphans={len(orphans)}"
    elif name == "04_real_cs_venues.pdf":
        ghosts = [r.get("raw_text", "")[:40] for r in refs if r.get("status") == "ghost"]
        passed = len(refs) >= 3 and len(ghosts) == 0
        if not passed:
            note = f"refs={len(refs)}, ghosts={ghosts}"
    elif name == "05_edge_minimal_and_corrupt.pdf":
        passed = orig is None and ai is None and cit is None
        note = "Honest N/A states" if passed else f"Expected N/A, got orig={orig}, ai={ai}, cit={cit}"

    return {
        "case": name,
        "runtime_s": rec["runtime_s"],
        "originality": f"{orig}%" if orig is not None else "N/A",
        "ai_risk": f"{ai}%" if ai is not None else "N/A",
        "citation_health": f"{cit}%" if cit is not None else "N/A",
        "refs": f"{ver_refs}/{len(refs)}",
        "alerts": len(alerts),
        "pass": passed,
        "note": note,
    }


def main() -> None:
    with httpx.Client(timeout=10.0) as client:
        hr = client.get(f"{API_BASE}/api/health")
        assert hr.status_code == 200, f"Backend health failed: {hr.status_code}"
        ui_r = client.get(UI_BASE, timeout=15.0)
        assert ui_r.status_code == 200, f"Frontend failed: {ui_r.status_code}"

    files = [
        "01_clean_ieee.pdf",
        "02_clean_apa7.pdf",
        "03_high_plagiarism_ai.pdf",
        "04_real_cs_venues.pdf",
        "05_edge_minimal_and_corrupt.pdf",
        "05b_corrupt.pdf",
    ]
    rows: List[Dict[str, Any]] = []
    run1_apa: Dict[str, Any] = {}
    for fname in files:
        rec = submit_and_poll(CORPUS_DIR / fname, timeout_s=45.0)
        row = evaluate_case(rec)
        rows.append(row)
        if fname == "02_clean_apa7.pdf":
            res = rec.get("result") or {}
            run1_apa = {
                "originality": res.get("originality_score"),
                "spans": len(res.get("plagiarism_matches", [])),
                "ai_risk": res.get("ai_risk_score"),
                "citation_health": res.get("citation_health_score"),
            }

    rec2 = submit_and_poll(CORPUS_DIR / "02_clean_apa7.pdf", timeout_s=45.0)
    res2 = rec2.get("result") or {}
    run2_apa = {
        "originality": res2.get("originality_score"),
        "spans": len(res2.get("plagiarism_matches", [])),
        "ai_risk": res2.get("ai_risk_score"),
        "citation_health": res2.get("citation_health_score"),
    }

    payload = {
        "scorecard": rows,
        "determinism_02_clean_apa7": {
            "run_1": run1_apa,
            "run_2": run2_apa,
            "identical": run1_apa == run2_apa,
        },
    }
    OUT_JSON.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(json.dumps(payload, indent=2))


if __name__ == "__main__":
    main()
