from __future__ import annotations

import asyncio
import hashlib
import logging
import os
import re
import time
import traceback
import uuid
from pathlib import Path
from typing import Dict, List, Literal, Optional

import fitz
from dotenv import load_dotenv
from fastapi import BackgroundTasks, Body, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response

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
    detect_citation_style_detail,
    format_citation_csl,
)
from services.citation_judge import get_semantic_judge_status, judge_citation_edge_cases
from services.layout_audit import audit_layout
from services.parser import parse_document
from services.plagiarism import detect_plagiarism
from services.report_export import generate_audit_pdf_bytes

_ENV_PATH = Path(__file__).resolve().parent / ".env"
if _ENV_PATH.exists():
    load_dotenv(_ENV_PATH)

app = FastAPI(title="ScholarTrace Integrity API", version="1.0.0")

_ALLOWED_ORIGINS = ["http://localhost:3000", "http://127.0.0.1:3000"]
_FRONTEND_URL = (os.getenv("FRONTEND_URL") or "").strip().rstrip("/")
if _FRONTEND_URL and _FRONTEND_URL not in _ALLOWED_ORIGINS:
    _ALLOWED_ORIGINS.append(_FRONTEND_URL)

app.add_middleware(
    CORSMiddleware,
    allow_origins=_ALLOWED_ORIGINS,
    allow_origin_regex=r"https://.*\.vercel\.app",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

JOBS: Dict[str, JobStatusResponse] = {}
DEMO_PDF_PATH = Path(__file__).resolve().parent.parent / "sample_papers" / "test_2col_ieee.pdf"


logger = logging.getLogger("scholartrace")

ANALYSIS_SEMAPHORE = asyncio.Semaphore(2)
CPU_ML_LOCK = asyncio.Lock()
WAITING_QUEUE: List[str] = []
IP_REQUEST_TIMES: Dict[str, List[float]] = {}
MAX_FILE_BYTES = 15 * 1024 * 1024  # 15 MB
MAX_PDF_PAGES = 65
RATE_LIMIT_PER_HOUR = 8


def _update_job(job_id: str, progress: int, stage: str) -> None:
    if job_id in JOBS:
        JOBS[job_id].progress = progress
        JOBS[job_id].stage = stage
        JOBS[job_id].queue_position = None
        JOBS[job_id].estimated_wait_seconds = None


async def _run_audit_pipeline(
    job_id: str,
    filename: str,
    pdf_bytes: Optional[bytes],
    docx_bytes: Optional[bytes],
    raw_text: Optional[str],
    citation_style: Optional[Literal["ieee", "apa7"]],
    enable_agents: bool,
) -> None:
    WAITING_QUEUE.append(job_id)
    try:
        pipe_t0 = time.perf_counter()
        async with ANALYSIS_SEMAPHORE:
            if job_id in WAITING_QUEUE:
                WAITING_QUEUE.remove(job_id)
            _update_job(job_id, 15, "Parsing manuscript structure & equations")
            t_parse0 = time.perf_counter()
            parsed = await asyncio.to_thread(
                parse_document,
                pdf_bytes=pdf_bytes,
                raw_text=raw_text,
                use_grobid=True,
                docx_bytes=docx_bytes,
            )
            parse_s = round(time.perf_counter() - t_parse0, 2)

        prose_only = "\n".join(
            s.text for s in parsed.sections if s.name.lower() != "references"
        )
        ref_only = "\n".join(
            s.text for s in parsed.sections if s.name.lower() == "references"
        )
        if citation_style is not None:
            resolved_style: Literal["ieee", "apa7"] = citation_style
            detected_style_label: Literal["IEEE", "APA 7th", "Author-Year (Conference)", "Harvard (Author-Year)"] = (
                "IEEE" if resolved_style == "ieee" else "APA 7th"
            )
        else:
            resolved_style, detected_style_label = detect_citation_style_detail(prose_only, ref_only)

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

        async def _timed_stage(fn, fallback_val, timeout_s: float, *args, **kwargs):
            ts = time.perf_counter()
            try:
                res = await asyncio.wait_for(asyncio.to_thread(fn, *args, **kwargs), timeout=timeout_s)
            except (asyncio.TimeoutError, TimeoutError):
                res = fallback_val
            return res, round(time.perf_counter() - ts, 2)

        async def _run_ml_block():
            from models.schemas import AIStylometryResult
            async with CPU_ML_LOCK:
                plag_res, p_s = await _timed_stage(
                    detect_plagiarism,
                    ([], None, True),
                    45.0,
                    parsed.sections,
                    use_network=True,
                    progress_callback=_plag_progress,
                )
                ai_res, a_s = await _timed_stage(
                    analyze_ai_stylometry,
                    AIStylometryResult(
                        ai_status="fallback_heuristic",
                        ai_risk_score=None,
                        trigger_reason="Stylometry timed out under load.",
                    ),
                    35.0,
                    parsed.sections,
                )
                return (plag_res, p_s), (ai_res, a_s)

        (
            (((matches, originality_score, offline_plag), plag_s), (ai_result, ai_s)),
            ((references, citation_issues, citation_health), cit_s),
            ((missing_elements, layout_issues, readiness_score), layout_s),
        ) = await asyncio.gather(
            _run_ml_block(),
            _timed_stage(
                audit_citations,
                ([], [], None),
                55.0,
                parsed.sections,
                citation_style=resolved_style,
                use_network=True,
                grobid_linked_refs=parsed.grobid_linked_refs,
                elements=parsed.elements,
                grobid_citations=parsed.grobid_citations,
                detected_style_label=detected_style_label,
            ),
            _timed_stage(
                audit_layout,
                ([], [], None),
                25.0,
                parsed,
                pdf_bytes=pdf_bytes,
                detected_style=detected_style_label,
            ),
        )
        if offline_plag:
            warnings.append("Scholarly search partially rate-limited/offline; local reference corpus included.")

        _update_job(job_id, 86, "Auditing references & compiling integrity report")
        from models.schemas import AgentLayerResult
        try:
            (references, citation_issues), agent_result = await asyncio.wait_for(
                asyncio.gather(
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
                ),
                timeout=15.0,
            )
        except (asyncio.TimeoutError, TimeoutError):
            agent_result = AgentLayerResult(
                agent_mode="deterministic_fallback",
                fallback_reason="Post-processing timeout",
            )
        citation_health = compute_citation_health(references, citation_issues)

        # Attach agent notes & possible self-match detection onto matched spans
        preamble_text = next((s.text for s in parsed.sections if s.name == "Preamble"), "")
        preamble_lower = preamble_text.lower()
        preamble_arxiv_ids = set(re.findall(r"(?:arxiv[:\s/]+)(\d{4}\.\d{4,5})", preamble_lower))
        preamble_dois = set(re.findall(r"(10\.\d{4,9}/[^\s,;]+)", preamble_lower))
        title_words = [w for w in (parsed.title or "").split() if len(w) > 1]
        agent_map = {a.span_id: a for a in agent_result.analyses}
        for m in matches:
            src_doi_lower = (m.source_doi or "").lower()
            exact_id_match = (
                bool(src_doi_lower and any(d in src_doi_lower for d in preamble_dois))
                or bool(src_doi_lower and any(aid in src_doi_lower for aid in preamble_arxiv_ids))
            )
            title_sim = _title_similarity(parsed.title, m.source_title)
            high_title_match = len(title_words) >= 4 and title_sim >= 0.80
            author_surnames = [
                a.strip().split()[-1].lower()
                for a in (m.source_authors or [])
                if a and a.strip()
            ]
            surname_in_preamble = any(
                len(sn) >= 3 and re.search(rf"\b{re.escape(sn)}\b", preamble_lower)
                for sn in author_surnames
            )
            if exact_id_match or high_title_match or (surname_in_preamble and title_sim >= 0.55):
                m.possible_self_match = True
            if m.id in agent_map:
                a = agent_map[m.id]
                m.agent_note = f"{a.paraphrase_assessment} {a.claim_alignment}"
                m.agent_verdict = f"Confidence {int(a.confidence * 100)}%"
                m.remediation_suggestion = a.remediation_advice

        raw_originality = originality_score
        if originality_score is not None and any(m.possible_self_match for m in matches):
            prose_secs = [
                s for s in parsed.sections
                if s.name.lower() not in {"references", "bibliography", "works cited", "preamble"}
            ]
            total_prose_words = max(
                1,
                sum(len(re.findall(r"\b\w+\b", re.sub(r"\[MASKED_(?:EQ|TOKEN|QUOTE)\]", "", s.masked_text))) for s in prose_secs),
            )
            non_self_flagged = sum(
                len(re.findall(r"\b\w+\b", re.sub(r"\[MASKED_(?:EQ|TOKEN|QUOTE)\]", "", m.span_text)))
                for m in matches
                if not m.possible_self_match
            )
            originality_score = round(max(0.0, 100.0 - (non_self_flagged / total_prose_words) * 100.0), 1)

        unmasked_originality = (
            round(max(5.0, originality_score - parsed.masking_stats.unmasked_penalty_delta), 1)
            if originality_score is not None
            else None
        )

        total_s = round(time.perf_counter() - pipe_t0, 2)
        stage_timings = {
            "parse_s": parse_s,
            "plag_s": plag_s,
            "ai_s": ai_s,
            "cit_s": cit_s,
            "layout_s": layout_s,
            "total_s": total_s,
        }
        logger.info(
            "Timings job=%s parse=%.2fs plag=%.2fs ai=%.2fs cit=%.2fs layout=%.2fs total=%.2fs",
            job_id[:8], parse_s, plag_s, ai_s, cit_s, layout_s, total_s,
        )

        report = AuditReport(
            job_id=job_id,
            filename=filename,
            citation_style=resolved_style,
            detected_style=detected_style_label,
            originality_score=originality_score,
            raw_originality_score=raw_originality,
            unmasked_originality_score=unmasked_originality,
            ai_risk_score=ai_result.ai_risk_score,
            citation_health_score=citation_health,
            readiness_score=readiness_score,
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
            missing_elements=missing_elements,
            layout_issues=layout_issues,
            ai_stylometry=ai_result,
            agent_layer=agent_result,
            raw_text=parsed.raw_text,
            warnings=warnings,
            stage_timings=stage_timings,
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
    finally:
        if job_id in WAITING_QUEUE:
            WAITING_QUEUE.remove(job_id)
        # Zero-retention privacy cleanup: release in-memory manuscript buffers immediately
        pdf_bytes = None
        docx_bytes = None


@app.on_event("startup")
def _log_startup_status() -> None:
    import threading
    from services.ai_detector import _get_lm_scorer, _get_neural_detector
    from services.plagiarism import _get_embedder

    active, detail = get_semantic_judge_status()
    if active:
        print(f"[ScholarTrace] Semantic Citation Judge: ACTIVE ({detail})", flush=True)
    else:
        print(f"[ScholarTrace] Semantic Citation Judge: {detail}", flush=True)

    def _prewarm_models() -> None:
        try:
            import torch
            torch.set_num_threads(max(1, min(4, (os.cpu_count() or 4) // 2)))
            _get_embedder()
            _get_neural_detector()
            _get_lm_scorer()
            print("[ScholarTrace] Local ML models pre-warmed.", flush=True)
        except Exception:
            pass

    threading.Thread(target=_prewarm_models, daemon=True).start()


@app.get("/health")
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
    request: Request,
    background_tasks: BackgroundTasks,
    file: Optional[UploadFile] = File(default=None),
    raw_text: Optional[str] = Form(default=None),
    citation_style: Optional[Literal["ieee", "apa7"]] = Form(default=None),
    enable_agents: bool = Form(default=True),
) -> Dict[str, str]:
    client_ip = request.client.host if request.client else "unknown"
    disable_local = os.getenv("DISABLE_LOCAL_RATE_LIMIT", "true").lower() == "true"
    if not (disable_local and client_ip in {"127.0.0.1", "::1", "localhost"}):
        now = time.time()
        recent = [t for t in IP_REQUEST_TIMES.get(client_ip, []) if now - t < 3600.0]
        if len(recent) >= RATE_LIMIT_PER_HOUR:
            raise HTTPException(
                status_code=429,
                detail=f"Rate limit exceeded ({RATE_LIMIT_PER_HOUR} scans/hour). Please try again later.",
            )
        recent.append(now)
        IP_REQUEST_TIMES[client_ip] = recent

    if file is None and (not raw_text or not raw_text.strip()):
        raise HTTPException(status_code=400, detail="Provide either a PDF/DOCX file or non-empty raw_text.")

    pdf_bytes: Optional[bytes] = None
    docx_bytes: Optional[bytes] = None
    filename = "pasted_manuscript.txt"
    if file is not None:
        filename = file.filename or "uploaded.pdf"
        low_name = filename.lower()
        is_pdf = low_name.endswith(".pdf")
        is_docx = low_name.endswith(".docx")
        if not (is_pdf or is_docx):
            raise HTTPException(status_code=400, detail="Unsupported file type. Please upload a PDF or DOCX file.")
        allowed_mimes = {
            "application/pdf",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            "application/octet-stream",
            "binary/octet-stream",
        }
        if file.content_type and file.content_type not in allowed_mimes:
            raise HTTPException(status_code=400, detail="Unsupported MIME type. Please upload a PDF or DOCX file.")
        raw_bytes = await file.read()
        if not raw_bytes:
            raise HTTPException(status_code=400, detail="Uploaded file is empty.")
        if len(raw_bytes) > MAX_FILE_BYTES:
            raise HTTPException(status_code=413, detail="Uploaded file exceeds the 15 MB size limit.")
        if is_pdf:
            if not raw_bytes.lstrip()[:5].startswith(b"%PDF-"):
                raise HTTPException(status_code=400, detail="Invalid PDF file header.")
            try:
                doc_chk = fitz.open(stream=raw_bytes, filetype="pdf")
                pg_cnt = len(doc_chk)
                doc_chk.close()
                if pg_cnt > MAX_PDF_PAGES:
                    raise HTTPException(status_code=400, detail=f"PDF exceeds the {MAX_PDF_PAGES}-page limit ({pg_cnt} pages).")
            except HTTPException:
                raise
            except Exception:
                # Corrupt/encrypted PDFs proceed to clean pipeline failure reporting
                pass
            pdf_bytes = raw_bytes
        else:
            if not raw_bytes.startswith(b"PK\x03\x04"):
                raise HTTPException(status_code=400, detail="Invalid DOCX file header.")
            docx_bytes = raw_bytes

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
        docx_bytes,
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
    if job.status == "running" and job_id in WAITING_QUEUE:
        pos = WAITING_QUEUE.index(job_id) + 1
        job.queue_position = pos
        job.estimated_wait_seconds = pos * 20
        job.stage = f"Queued (#{pos}) — starting shortly"
    return job


@app.post("/api/export-report")
def export_report_pdf(payload: Dict[str, object] = Body(...)) -> Response:
    job_id = payload.get("job_id")
    report_obj: Optional[AuditReport] = None
    if isinstance(job_id, str) and job_id in JOBS and JOBS[job_id].result is not None:
        report_obj = JOBS[job_id].result
    elif "filename" in payload and "ai_stylometry" in payload:
        report_obj = AuditReport.model_validate(payload)
    if report_obj is None:
        raise HTTPException(status_code=404, detail="Completed audit report not found for export.")
    pdf_out = generate_audit_pdf_bytes(report_obj)
    safe_id = str(report_obj.job_id)[:8]
    return Response(
        content=pdf_out,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="scholartrace-report-{safe_id}.pdf"'},
    )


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
