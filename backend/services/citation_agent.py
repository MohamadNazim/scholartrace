from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional, Tuple

import httpx
from dotenv import load_dotenv

from services.cache_db import CacheDB, cache_db

ENV_PATH = Path(__file__).resolve().parent.parent / ".env"
if ENV_PATH.exists():
    load_dotenv(ENV_PATH)

RefClass = Literal[
    "scholarly_article",
    "book_or_chapter",
    "software_or_dataset",
    "legal_or_standard_or_web",
]

AGENT1_SYSTEM_PROMPT = """You are Agent 1: a strict academic Citation Understanding & Mapping Agent.
Given clean manuscript PROSE text and a numbered bibliography (ref_id -> reference entry):
1. Identify ONLY genuine academic, legal, standard, or web in-text citations.
   Explicitly IGNORE:
   - parenthetical statistics like (p < .001), (SD = 4.2), (N = 120), (95% CI)
   - acronyms like (RL), (AI), (LLM), (GDP)
   - section/case subheadings, dates, or product/event mentions like Knight Capital Group (2012) or Air Canada Chatbot (2024)
   - figure/table pointers like (see Table 1) or (Figure 2)
2. Map every genuine in-text citation to its exact ref_id in the bibliography (understanding et al., acronyms like [NVD]/SEC/OWASP, narrative citations, IEEE [1]-[5] ranges, legal v. cases, and line-wrapped citations).
3. Return ONLY valid JSON matching:
{
  "mapped_ref_ids": ["..."],
  "true_orphans": [{"citation": "...", "context": "...", "reason": "..."}],
  "truly_unused_refs": ["..."],
  "citation_style": "APA 7th | IEEE | Chicago | Harvard | Vancouver | Other"
}"""


def classify_reference_category(raw_entry: str, doi: Optional[str] = None) -> RefClass:
    """
    Agent 2: Classify a reference before scholarly API lookup into:
    - scholarly_article
    - book_or_chapter
    - software_or_dataset
    - legal_or_standard_or_web
    """
    # Explicit legal cases, statutes, standards, or non-academic web URLs
    if re.search(r"\sv\.\s", raw_entry) or re.search(r"\b(?:BCCRT|F\.\d+d|S\.Ct\.|U\.S\.\s+\d+|Civ\.\s+Resol\.\s+Trib\.)\b", raw_entry):
        return "legal_or_standard_or_web"
    if re.search(r"\b(?:Regulation\s*\(EU\)|Directive|Public Law|U\.S\.C\.|Executive Order|NIST|ISO/\w+|IEC\s+\d+|IEEE\s+Std|ACI\s+\d+|ASTM\s+\w+|AASHTO|OWASP)\b", raw_entry):
        return "legal_or_standard_or_web"
    if re.search(r"\b(?:Act|Regulation)\b", raw_entry) and re.search(
        r"https?://(?:eur-lex\.europa\.eu|www\.congress\.gov|www\.legislation\.gov|nvd\.nist\.gov|csrc\.nist\.gov)",
        raw_entry,
        re.IGNORECASE,
    ):
        return "legal_or_standard_or_web"

    # Software packages, R/Python libraries, or datasets
    if re.search(
        r"\b(?:R Core Team|CRAN|Bioconductor|lme4|ggplot2|PyTorch|TensorFlow|scikit-learn|NumPy|SciPy|Computer software|R package|Python package)\b",
        raw_entry,
        re.IGNORECASE,
    ) or re.search(r"https?://(?:github\.com|cran\.r-project\.org|osf\.io|zenodo\.org|huggingface\.co|pypi\.org)", raw_entry, re.IGNORECASE):
        if not doi or "zenodo" not in raw_entry.lower():
            return "software_or_dataset"

    # Books and edited book chapters (without a journal/conference/DOI)
    has_journal_markers = bool(
        re.search(
            r"\b(?:proceedings|proc\.|conference|symposium|transactions|journal|arxiv|jmlr|uai|icml|neurips|nips|iclr|aaai|ijcai|vol\.|pp\.|pages|ieee|acm|springer)\b",
            raw_entry,
            re.IGNORECASE,
        )
    )
    if not doi and not has_journal_markers:
        if re.search(r"\b(?:Ed\.|Eds\.|edition|\d+(?:st|nd|rd|th)\s+ed\.|University Press|MIT Press|Routledge|Sage|Wiley|Pearson|Oxford|Cambridge|McGraw-Hill|Addison-Wesley)\b", raw_entry, re.IGNORECASE):
            return "book_or_chapter"

    has_url = bool(re.search(r"https?://", raw_entry, re.IGNORECASE))
    is_trusted_venue_url = bool(
        re.search(
            r"https?://(?:[^/\s]+\.)?(?:openreview\.net|usenix\.org|auai\.org|proceedings\.neurips\.cc|proceedings\.mlr\.press|aclanthology\.org|arxiv\.org|jmlr\.org|pubmed\.ncbi\.nlm\.nih\.gov|pmc\.ncbi\.nlm\.nih\.gov|dl\.acm\.org|ieeexplore\.ieee\.org)",
            raw_entry,
            re.IGNORECASE,
        )
    )
    if is_trusted_venue_url or has_journal_markers:
        return "scholarly_article"
    if not doi and has_url:
        return "legal_or_standard_or_web"

    return "scholarly_article"


def _call_agent1_gemini(payload_json: str, api_key: str) -> Optional[Dict[str, Any]]:
    model = os.getenv("GEMINI_JUDGE_MODEL", "gemini-2.5-flash")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    try:
        with httpx.Client(timeout=9.0) as client:
            resp = client.post(
                url,
                params={"key": api_key},
                json={
                    "systemInstruction": {"parts": [{"text": AGENT1_SYSTEM_PROMPT}]},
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


def _call_agent1_groq(payload_json: str, api_key: str) -> Optional[Dict[str, Any]]:
    model = os.getenv("GROQ_JUDGE_MODEL", "llama-3.3-70b-versatile")
    try:
        with httpx.Client(timeout=30.0) as client:
            resp = client.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers={"Authorization": f"Bearer {api_key}"},
                json={
                    "model": model,
                    "temperature": 0,
                    "response_format": {"type": "json_object"},
                    "messages": [
                        {"role": "system", "content": AGENT1_SYSTEM_PROMPT},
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


def run_citation_mapping_agent(
    prose_text: str,
    numbered_refs: List[Tuple[str, str]],
    db: Optional[CacheDB] = None,
) -> Optional[Dict[str, Any]]:
    """
    Agent 1: Map PROSE in-text citations to bibliography ref_ids in JSON mode (temperature=0).
    Chunks >12,000-word prose into 2 chunks cleanly. Cached by SHA-256 in SQLite.
    Returns None if no LLM API key is configured or call fails (triggering GROBID/regex fallback).
    """
    if not prose_text.strip() or not numbered_refs:
        return None

    if ENV_PATH.exists():
        load_dotenv(ENV_PATH, override=False)

    gemini_key = (os.getenv("GEMINI_API_KEY") or "").strip()
    groq_key = (os.getenv("GROQ_API_KEY") or "").strip()
    if not gemini_key and not groq_key:
        return None

    active_db = db or cache_db
    refs_payload = [{"ref_id": rid, "text": rtxt[:320]} for rid, rtxt in numbered_refs]
    cache_src = prose_text + "\n---\n" + json.dumps(refs_payload, sort_keys=True, ensure_ascii=False)
    cache_key = f"cite_agent1_v1::{hashlib.sha256(cache_src.encode('utf-8')).hexdigest()}"

    cached = active_db.get_search(cache_key)
    if isinstance(cached, dict) and "mapped_ref_ids" in cached:
        return cached

    words = prose_text.split()
    chunks: List[str] = []
    if len(words) <= 12000:
        chunks.append(prose_text)
    else:
        mid = len(words) // 2
        chunks.append(" ".join(words[:mid]))
        chunks.append(" ".join(words[mid:]))

    merged_mapped: set[str] = set()
    merged_orphans: List[Dict[str, str]] = []
    seen_orphan_cites: set[str] = set()
    detected_style = "Other"

    for ch in chunks:
        payload_json = json.dumps({"prose": ch, "bibliography": refs_payload}, ensure_ascii=False)
        res = _call_agent1_gemini(payload_json, gemini_key) if gemini_key else None
        if res is None and groq_key:
            res = _call_agent1_groq(payload_json, groq_key)
        if not isinstance(res, dict):
            return None

        for rid in res.get("mapped_ref_ids", []) or []:
            merged_mapped.add(str(rid))
        for orph in res.get("true_orphans", []) or []:
            if isinstance(orph, dict) and orph.get("citation"):
                c_key = str(orph["citation"]).strip().lower()
                if c_key not in seen_orphan_cites:
                    seen_orphan_cites.add(c_key)
                    merged_orphans.append({
                        "citation": str(orph.get("citation", "")).strip(),
                        "context": str(orph.get("context", "")).strip(),
                        "reason": str(orph.get("reason", "")).strip(),
                    })
        if res.get("citation_style"):
            detected_style = str(res["citation_style"])

    all_ref_ids = [rid for rid, _ in numbered_refs]
    truly_unused = [rid for rid in all_ref_ids if rid not in merged_mapped]

    final_out = {
        "mapped_ref_ids": sorted(merged_mapped),
        "true_orphans": merged_orphans,
        "truly_unused_refs": truly_unused,
        "citation_style": detected_style,
    }
    active_db.set_search(cache_key, final_out)
    return final_out
