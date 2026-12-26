from __future__ import annotations

import asyncio
import hashlib
import logging
import os
import traceback
import uuid
from pathlib import Path
from typing import Dict, Literal, Optional

from dotenv import load_dotenv
from fastapi import BackgroundTasks, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from models.schemas import (
    AuditReport,
    FormatCitationRequest,
    FormatCitationResponse,
    JobStatusResponse,
)
from services.agent_layer import run_agent_verification
from services.ai_detector import analyze_ai_stylometry
from services.citation_audit import (
    _title_similarity,
    audit_citations,
    compute_citation_health,
    detect_citation_style,
    format_citation_csl,
)
from services.citation_judge import get_semantic_judge_status, judge_citation_edge_cases
from services.parser import parse_document
from services.plagiarism import detect_plagiarism

_ENV_PATH = Path(__file__).resolve().parent / ".env"
if _ENV_PATH.exists():
    load_dotenv(_ENV_PATH)

app = FastAPI(title="ScholarTrace Integrity API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

JOBS: Dict[str, JobStatusResponse] = {}
DEMO_PDF_PATH = Path(__file__).resolve().parent.parent / "sample_papers" / "test_2col_ieee.pdf"


logger = logging.getLogger("scholartrace")


def _update_job(job_id: str, progress: int, stage: str) -> None:
    if job_id in JOBS:
        JOBS[job_id].progress = progress
        JOBS[job_id].stage = stage


async def _run_audit_pipeline(
    job_id: str,
    filename: str,
    pdf_bytes: Optional[bytes],
    raw_text: Optional[str],
    citation_style: Optional[Literal["ieee", "apa7"]],
    enable_agents: bool,
) -> None:
    try:
        _update_job(job_id, 15, "Parsing manuscript structure & equations")
        parsed = await asyncio.to_thread(
            parse_document,
            pdf_bytes=pdf_bytes,
            raw_text=raw_text,
            use_grobid=True,
        )

        prose_only = "\n".join(
            s.text for s in parsed.sections if s.name.lower() != "references"
        )
        resolved_style: Literal["ieee", "apa7"] = (
            citation_style if citation_style is not None else detect_citation_style(prose_only)
        )
        detected_style_label: Literal["IEEE", "APA 7th"] = (
            "IEEE" if resolved_style == "ieee" else "APA 7th"
        )

        warnings = []
        if parsed.scanned_pdf_detected:
            warnings.append(
                "Low extractable text detected (<100 chars/page). This PDF may be scanned or image-only."
            )

        _update_job(job_id, 22, "Scanning global scholarly literature & evaluating stylometry")

        def _plag_progress(done: int, total: int) -> None:
            if total > 0:
                pct = 22 + int((done / total) * 52)
                _update_job(job_id, min(74, pct), f"Scanning global scholarly literature ({done}/{total} sentences)")

        (matches, originality_score, offline_plag), ai_result, (references, citation_issues, citation_health) = await asyncio.gather(
            asyncio.to_thread(
                detect_plagiarism,
                parsed.sections,
                use_network=True,
                progress_callback=_plag_progress,
            ),
            asyncio.to_thread(analyze_ai_stylometry, parsed.sections),
            asyncio.to_thread(
                audit_citations,
                parsed.sections,
                citation_style=resolved_style,
                use_network=True,
                grobid_linked_refs=parsed.grobid_linked_refs,
                elements=parsed.elements,
                grobid_citations=parsed.grobid_citations,
            ),
        )
        if offline_plag:
            warnings.append("Scholarly search partially rate-limited/offline; local reference corpus included.")

        _update_job(job_id, 86, "Auditing references & compiling integrity report")
        (references, citation_issues), agent_result = await asyncio.gather(
            asyncio.to_thread(
                judge_citation_edge_cases,
                parsed.sections,
                references,
                citation_issues,
            ),
            asyncio.to_thread(
                run_agent_verification,
                matches,
                enable_agents=enable_agents,
            ),
        )
        citation_health = compute_citation_health(references, citation_issues)

        # Attach agent notes & possible self-match detection onto matched spans
        preamble_text = next((s.text for s in parsed.sections if s.name == "Preamble"), "")
        agent_map = {a.span_id: a for a in agent_result.analyses}
        for m in matches:
            if (
                _title_similarity(parsed.title, m.source_title) >= 0.85
                or (preamble_text and _title_similarity(preamble_text[:200], m.source_title) >= 0.85)
            ):
                m.possible_self_match = True
            if m.id in agent_map:
                a = agent_map[m.id]
                m.agent_note = f"{a.paraphrase_assessment} {a.claim_alignment}"
                m.agent_verdict = f"Confidence {int(a.confidence * 100)}%"
                m.remediation_suggestion = a.remediation_advice

        unmasked_originality = (
            round(max(5.0, originality_score - parsed.masking_stats.unmasked_penalty_delta), 1)
            if originality_score is not None
            else None
        )

        report = AuditReport(
            job_id=job_id,
            filename=filename,
            citation_style=resolved_style,
            detected_style=detected_style_label,
            originality_score=originality_score,
            unmasked_originality_score=unmasked_originality,
            ai_risk_score=ai_result.ai_risk_score,
            citation_health_score=citation_health,
            scanned_pdf_detected=parsed.scanned_pdf_detected,
            ocr_applied=parsed.ocr_applied,
            two_column_detected=parsed.two_column_detected,
            total_words=parsed.total_words,
            sections=parsed.sections,
            structure_summary=parsed.structure_summary,
            masking_stats=parsed.masking_stats,
            plagiarism_matches=matches,
            references=references,
            citation_issues=citation_issues,
            ai_stylometry=ai_result,
            agent_layer=agent_result,
            raw_text=parsed.raw_text,
            warnings=warnings,
        )

        JOBS[job_id] = JobStatusResponse(
            job_id=job_id,
            status="completed",
            progress=100,
            stage="Audit complete.",
            result=report,
        )
    except Exception as exc:
        logger.error("Audit pipeline failed for job %s:\n%s", job_id, traceback.format_exc())
        JOBS[job_id] = JobStatusResponse(
            job_id=job_id,
            status="failed",
            progress=100,
            stage="Audit failed.",
            error=f"Audit failed: {exc}",
            result=None,
        )


@app.on_event("startup")
def _log_startup_status() -> None:
    import threading
    from services.ai_detector import _get_gpt2, _get_neural_detector
    from services.plagiarism import _get_embedder

    active, detail = get_semantic_judge_status()
    if active:
        print(f"[ScholarTrace] Semantic Citation Judge: ACTIVE ({detail})", flush=True)
    else:
        print(f"[ScholarTrace] Semantic Citation Judge: {detail}", flush=True)

    def _prewarm_models() -> None:
        try:
            _get_embedder()
            _get_gpt2()
            _get_neural_detector()
            print("[ScholarTrace] Local ML models pre-warmed.", flush=True)
        except Exception:
            pass

    threading.Thread(target=_prewarm_models, daemon=True).start()


@app.get("/api/health")
def health() -> Dict[str, object]:
    active, _ = get_semantic_judge_status()
    grobid_url = (os.getenv("GROBID_URL") or "https://kermitt2-grobid.hf.space").rstrip("/")
    return {
        "status": "ok",
        "grobid_url": grobid_url,
        "semantic_judge_active": active,
    }


@app.post("/api/analyze")
async def analyze_paper(
    background_tasks: BackgroundTasks,
    file: Optional[UploadFile] = File(default=None),
    raw_text: Optional[str] = Form(default=None),
    citation_style: Optional[Literal["ieee", "apa7"]] = Form(default=None),
    enable_agents: bool = Form(default=True),
) -> Dict[str, str]:
    if file is None and (not raw_text or not raw_text.strip()):
        raise HTTPException(status_code=400, detail="Provide either a PDF file or non-empty raw_text.")

    pdf_bytes: Optional[bytes] = None
    filename = "pasted_manuscript.txt"
    if file is not None:
        filename = file.filename or "uploaded.pdf"
        if not filename.lower().endswith(".pdf"):
            raise HTTPException(status_code=400, detail="Unsupported file type. Please upload a PDF file.")
        if file.content_type and file.content_type not in {"application/pdf", "application/octet-stream", "binary/octet-stream"}:
            raise HTTPException(status_code=400, detail="Unsupported MIME type. Please upload a PDF file.")
        pdf_bytes = await file.read()
        if not pdf_bytes:
            raise HTTPException(status_code=400, detail="Uploaded PDF file is empty.")
        if len(pdf_bytes) > 50 * 1024 * 1024:
            raise HTTPException(status_code=413, detail="Uploaded PDF exceeds the 50 MB size limit.")
        if not pdf_bytes.lstrip()[:5].startswith(b"%PDF-"):
            raise HTTPException(status_code=400, detail="Invalid PDF file header.")

    job_id = str(uuid.uuid4())
    JOBS[job_id] = JobStatusResponse(
        job_id=job_id,
        status="running",
        progress=5,
        stage="Queued for ScholarTrace pipeline...",
        result=None,
    )

    background_tasks.add_task(
        _run_audit_pipeline,
        job_id,
        filename,
        pdf_bytes,
        raw_text,
        citation_style,
        enable_agents,
    )
    return {"job_id": job_id}


@app.get("/api/jobs/{job_id}", response_model=JobStatusResponse)
def get_job_status(job_id: str) -> JobStatusResponse:
    job = JOBS.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job ID not found.")
    return job


@app.post("/api/format-citation", response_model=FormatCitationResponse)
def format_citation(req: FormatCitationRequest) -> FormatCitationResponse:
    try:
        formatted, cached, source = format_citation_csl(req.doi, req.style)
        return FormatCitationResponse(
            doi=req.doi,
            style=req.style,
            formatted=formatted,
            cached=cached,
            source=source,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/api/demo-pdf")
def get_demo_pdf():
    if not DEMO_PDF_PATH.exists():
        raise HTTPException(status_code=404, detail="Demo PDF not generated yet.")
    return FileResponse(
        path=str(DEMO_PDF_PATH),
        media_type="application/pdf",
        filename="test_2col_ieee.pdf",
    )
