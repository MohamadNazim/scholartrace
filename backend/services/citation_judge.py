from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import httpx
from dotenv import load_dotenv

from models.schemas import CitationIssue, ParsedSection, ReferenceEntry
from services.cache_db import CacheDB, cache_db

ENV_PATH = Path(__file__).resolve().parent.parent / ".env"
if ENV_PATH.exists():
    load_dotenv(ENV_PATH)

JUDGE_SYSTEM_PROMPT = """You are a strict academic citation auditor.
You will receive a JSON payload containing:
1. "flags": a short list of flagged citation edge cases (orphan_in_text, unused_reference, mismatch), each with its id, type, marker, message, and surrounding context.
2. "references": the manuscript's compact reference list.

For each flag id, classify it as EITHER:
- "false_positive": if it is a company/event/product/subheading mention with a year (e.g., "Knight Capital Group (2012)", "Air Canada Chatbot (2024)"), an APA 7th legal case (e.g., "Moffatt v. Air Canada (2024)"), a valid acronym/group author matching a reference (e.g., "SEC", "NVD", "OWASP"), or a statute/regulation cited by enactment year whose text is reprinted in a later cited book (e.g., "European Union (2024)" vs. a 2026 book).
- "confirmed_issue": if it is a genuinely missing reference, real author/year error, or truly unused reference.

Return ONLY valid JSON matching:
{"decisions": [{"id": "...", "verdict": "false_positive" | "confirmed_issue", "explanation": "One concise sentence."}]}
Do not mention any AI model or API names in explanations."""


def _find_context_for_issue(issue: CitationIssue, sections: List[ParsedSection]) -> str:
    if issue.start_char is not None and issue.end_char is not None:
        for sec in sections:
            if sec.start_char <= issue.start_char <= sec.end_char:
                rel = max(0, issue.start_char - sec.start_char)
                return sec.text[max(0, rel - 140) : min(len(sec.text), rel + 180)]
    marker = issue.citation_marker.strip()
    if marker:
        for sec in sections:
            if sec.name.lower() == "references":
                continue
            idx = sec.text.find(marker)
            if idx >= 0:
                return sec.text[max(0, idx - 140) : min(len(sec.text), idx + 180)]
    return issue.message


def _call_gemini_judge(payload_json: str, api_key: str) -> Optional[Dict[str, Any]]:
    model = os.getenv("GEMINI_JUDGE_MODEL", "gemini-2.5-flash")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    try:
        with httpx.Client(timeout=10.0) as client:
            resp = client.post(
                url,
                params={"key": api_key},
                json={
                    "systemInstruction": {"parts": [{"text": JUDGE_SYSTEM_PROMPT}]},
                    "contents": [{"role": "user", "parts": [{"text": payload_json}]}],
                    "generationConfig": {
                        "temperature": 0,
                        "responseMimeType": "application/json",
                    },
                },
            )
        if resp.status_code != 200:
            return None
        candidates = resp.json().get("candidates") or []
        if not candidates:
            return None
        text = candidates[0].get("content", {}).get("parts", [{}])[0].get("text", "")
        return json.loads(text)
    except Exception:
        return None


def _call_groq_judge(payload_json: str, api_key: str) -> Optional[Dict[str, Any]]:
    model = os.getenv("GROQ_JUDGE_MODEL", "llama-3.3-70b-versatile")
    try:
        with httpx.Client(timeout=10.0) as client:
            resp = client.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers={"Authorization": f"Bearer {api_key}"},
                json={
                    "model": model,
                    "temperature": 0,
                    "response_format": {"type": "json_object"},
                    "messages": [
                        {"role": "system", "content": JUDGE_SYSTEM_PROMPT},
                        {"role": "user", "content": payload_json},
                    ],
                },
            )
        if resp.status_code != 200:
            return None
        content = resp.json()["choices"][0]["message"]["content"]
        return json.loads(content)
    except Exception:
        return None


def get_semantic_judge_status() -> Tuple[bool, str]:
    """Return (active, model_or_reason) without exposing any API key."""
    if ENV_PATH.exists():
        load_dotenv(ENV_PATH, override=False)
    gemini_key = (os.getenv("GEMINI_API_KEY") or "").strip()
    groq_key = (os.getenv("GROQ_API_KEY") or "").strip()
    if gemini_key:
        return True, os.getenv("GEMINI_JUDGE_MODEL", "gemini-2.5-flash")
    if groq_key:
        return True, os.getenv("GROQ_JUDGE_MODEL", "llama-3.3-70b-versatile")
    return False, "INACTIVE — set GEMINI_API_KEY or GROQ_API_KEY in backend/.env"


def judge_citation_edge_cases(
    sections: List[ParsedSection],
    references: List[ReferenceEntry],
    issues: List[CitationIssue],
    db: Optional[CacheDB] = None,
) -> Tuple[List[ReferenceEntry], List[CitationIssue]]:
    """
    Deterministic LLM Edge-Case Citation Judge (temperature=0, JSON mode, SQLite SHA-256 cached).
    Inspects all remaining citation alerts (orphan_in_text, unused_reference, mismatch, style_error).
    Skips gracefully if neither GEMINI_API_KEY nor GROQ_API_KEY is configured.
    """
    verified_ref_ids = {r.ref_id for r in references if r.status == "verified"}
    edge_issues = [
        i for i in issues
        if i.issue_type in {"orphan_in_text", "unused_reference", "mismatch", "style_error"}
        and not (i.issue_type == "mismatch" and i.ref_id in verified_ref_ids)
    ]
    if not edge_issues:
        return references, issues

    if ENV_PATH.exists():
        load_dotenv(ENV_PATH, override=False)

    gemini_key = (os.getenv("GEMINI_API_KEY") or "").strip()
    groq_key = (os.getenv("GROQ_API_KEY") or "").strip()
    if not gemini_key and not groq_key:
        return references, issues

    active_db = db or cache_db

    compact_refs = [
        {"ref_id": r.ref_id, "text": r.raw_text[:280], "status": r.status}
        for r in references[:120]
    ]
    compact_flags = [
        {
            "id": i.id,
            "type": i.issue_type,
            "marker": i.citation_marker,
            "message": i.message,
            "context": _find_context_for_issue(i, sections),
        }
        for i in edge_issues[:24]
    ]

    payload_obj = {"flags": compact_flags, "references": compact_refs}
    payload_json = json.dumps(payload_obj, sort_keys=True, ensure_ascii=False)
    payload_hash = hashlib.sha256(payload_json.encode("utf-8")).hexdigest()
    cache_key = f"cite_judge_v1::{payload_hash}"

    parsed_resp = active_db.get_search(cache_key)
    if parsed_resp is None:
        if gemini_key:
            parsed_resp = _call_gemini_judge(payload_json, gemini_key)
        if parsed_resp is None and groq_key:
            parsed_resp = _call_groq_judge(payload_json, groq_key)
        if isinstance(parsed_resp, dict) and isinstance(parsed_resp.get("decisions"), list):
            active_db.set_search(cache_key, parsed_resp)

    if not isinstance(parsed_resp, dict):
        return references, issues

    decisions_map: Dict[str, Dict[str, str]] = {}
    for dec in parsed_resp.get("decisions", []) or []:
        if isinstance(dec, dict) and dec.get("id"):
            decisions_map[str(dec["id"])] = {
                "verdict": str(dec.get("verdict", "")).strip().lower(),
                "explanation": str(dec.get("explanation", "")).strip(),
            }

    false_positive_ref_ids: set[str] = set()
    filtered_issues: List[CitationIssue] = []
    for iss in issues:
        dec = decisions_map.get(iss.id)
        if dec and dec["verdict"] == "false_positive":
            if iss.issue_type == "mismatch" and iss.ref_id:
                false_positive_ref_ids.add(iss.ref_id)
            continue
        if dec and dec["verdict"] == "confirmed_issue" and dec["explanation"]:
            iss.message = dec["explanation"]
        filtered_issues.append(iss)

    if false_positive_ref_ids:
        for ref in references:
            if ref.ref_id in false_positive_ref_ids and ref.status == "mismatch":
                ref.status = "verified"
                ref.status_reason = "Verified after edge-case citation review."

    return references, filtered_issues
