from __future__ import annotations

import asyncio
import json
import re
import time
import unicodedata
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional, Tuple

import httpx

from models.schemas import (
    CitationIssue,
    DocumentElement,
    ParsedSection,
    ReferenceEntry,
    ReplacementSuggestion,
)
from services.cache_db import CacheDB, cache_db
from services.citation_agent import classify_reference_category, run_citation_mapping_agent

OPENALEX_MAILTO = "scholartrace@research.local"
SEED_PATH = Path(__file__).resolve().parent.parent / "data" / "offline_seed_abstracts.json"

DOI_REGEX = re.compile(r"10\.\d{4,9}/[-._;()/:A-Za-z0-9]+")
DOI_SPACE_REGEX = re.compile(r"10\.\d{4,9}/[-._;()/:A-Za-z0-9]+(?:\s+\d+[-._;()/:A-Za-z0-9]*)?")
YEAR_REGEX = re.compile(r"\b(19\d{2}|20[0-3]\d)\b")
APA_REF_DATE_REGEX = re.compile(r"\((\d{4}[a-z]?)(?:,\s*[^)]+)?\)")
APA_LEGAL_REF_DATE_REGEX = re.compile(r"\([^()]*\b(\d{4}[a-z]?)\b[^()]*\)")
NUMERIC_CITE_REGEX = re.compile(
    r"\[(\d+(?:\s*[-,\u2013\u2014\u2212]\s*\d+)*)\](?:\s*[-\u2013\u2014\u2212]\s*\[(\d+)\])?"
)
APA_PAREN_GROUP_REGEX = re.compile(
    r"\(([^()]{4,220}?(?:19|20)\d{2}[a-z]?[^()]{0,40})\)"
)
APA_NARRATIVE_REGEX = re.compile(
    r"\b([A-Z\u00C0-\u024F][\w.\-]+(?:\s+(?:&|and)\s+[A-Z\u00C0-\u024F][\w.\-]+|\s+et\s+al\.)?)\s*\(((?:19|20)\d{2}[a-z]?(?:\s*,\s*(?:19|20)\d{2}[a-z]?)*)\)"
)
APA_MULTI_NARRATIVE_REGEX = re.compile(
    r"\b([A-Z\u00C0-\u024F][\w.\-]+(?:\s+(?:&|and)\s+[A-Z\u00C0-\u024F][\w.\-]+|\s+et\s+al\.))\s*\(((?:19|20)\d{2}[a-z]?(?:\s*,\s*(?:19|20)\d{2}[a-z]?)*)\)"
)
APA_LEGAL_NARRATIVE_REGEX = re.compile(
    r"\b(?:In\s+|See\s+(?:also\s+)?)?([A-Z][A-Za-z0-9'.\-]*(?:\s+[A-Z][A-Za-z0-9'.\-]*){0,3}\s+v\.\s+[A-Z][A-Za-z0-9'.\-]*(?:\s+[A-Z][A-Za-z0-9'.\-]*){0,4})\s*\(((?:19|20)\d{2}[a-z]?)\)"
)
APA_CITE_ITEM_REGEX = re.compile(
    r"^\s*(?:(?:e\.g\.|see(?:\s+also)?|cf\.|i\.e\.|also|compare|e\.g|in)[,;:\s]+)*"
    r"([A-Z\u00C0-\u024F][^,\d()]{1,95}?)(?:,\s*|\s+)"
    r"((?:19|20)\d{2}[a-z]?(?:\s*,\s*(?:19|20)\d{2}[a-z]?)*)\s*$"
)
ACRONYM_DECL_REGEX = re.compile(
    r"([A-Z][A-Za-z0-9&.,'\-\s]{4,80}?)\s*\(([A-Z]{2,10})(?:,\s*(?:19|20)\d{2}[a-z]?)?\)"
)
NARRATIVE_NON_AUTHOR_TOKENS = {
    "table", "figure", "section", "chapter", "level", "stage", "phase",
    "version", "model", "system", "act", "regulation", "directive", "framework",
    "incident", "study", "report", "copilot", "chatgpt", "claude", "gemini",
    "appendix", "equation", "algorithm", "theorem", "lemma", "protocol",
    "standard", "policy", "article", "case", "rule", "law", "order",
}


def _normalize_curly(text: str) -> str:
    """Normalize curly apostrophes and quotes (‘’ -> ', “” -> ")."""
    return (
        text.replace("\u2018", "'")
        .replace("\u2019", "'")
        .replace("\u201c", '"')
        .replace("\u201d", '"')
    )


def normalize_author(text: str) -> str:
    """Normalize detached LaTeX diacritics, Unicode accents, curly quotes, case, and punctuation."""
    text = _normalize_curly(text)
    cleaned_latex = re.sub(r"[\u00b4\u00a8\u02c6\u02dc´`¨^~¸]\s*([A-Za-z])", r"\1", text)
    decomposed = unicodedata.normalize("NFKD", cleaned_latex)
    stripped = "".join(c for c in decomposed if not unicodedata.combining(c))
    lowered = stripped.lower()
    cleaned = re.sub(r"[^\w\s-]", " ", lowered)
    return re.sub(r"\s+", " ", cleaned).strip()


def _clean_doi(raw_doi: str) -> str:
    d = raw_doi.strip()
    d = re.sub(r"^(?:doi:\s*|https?://(?:dx\.)?doi\.org/)", "", d, flags=re.IGNORECASE)
    return d.strip().rstrip(".,;)]")


def detect_citation_style(prose_text: str) -> Literal["ieee", "apa7"]:
    """Auto-detect IEEE vs APA 7th referencing style from in-text citation patterns."""
    numeric_hits = len(
        [m for m in re.findall(r"\[(\d+(?:\s*[-,\u2013\u2014\u2212]\s*\d+)*)\]", prose_text) if m != "0"]
    )
    author_year_hits = len(APA_PAREN_GROUP_REGEX.findall(prose_text)) + len(
        APA_NARRATIVE_REGEX.findall(prose_text)
    )
    return "ieee" if numeric_hits >= author_year_hits else "apa7"


def _parse_numeric_markers(expr: str) -> List[str]:
    ids: List[str] = []
    for part in expr.split(","):
        part = part.strip()
        if any(sep in part for sep in ("-", "\u2013", "\u2014", "\u2212")):
            bounds = re.split(r"[-\u2013\u2014\u2212]", part)
            if len(bounds) == 2 and bounds[0].strip().isdigit() and bounds[1].strip().isdigit():
                start_n, end_n = int(bounds[0].strip()), int(bounds[1].strip())
                if 0 < end_n - start_n <= 30:
                    ids.extend(str(n) for n in range(max(1, start_n), end_n + 1))
        elif part.isdigit() and int(part) >= 1:
            ids.append(part)
    return ids


def _extract_references_list(ref_text: str) -> List[Tuple[str, str]]:
    """Parse References section into (ref_id, raw_entry_text) pairs."""
    if not ref_text.strip():
        return []
    lines = [ln.strip() for ln in ref_text.splitlines() if ln.strip()]
    entries: List[Tuple[str, str]] = []
    current_id: Optional[str] = None
    current_buf: List[str] = []

    for ln in lines:
        m_num = re.match(r"^\[(\d+)\]\s*(.+)$", ln)
        m_dot = re.match(r"^(\d+)\.\s+(.+)$", ln)
        if m_num:
            if current_id is not None:
                entries.append((current_id, " ".join(current_buf)))
            current_id = m_num.group(1)
            current_buf = [m_num.group(2)]
        elif m_dot:
            if current_id is not None:
                entries.append((current_id, " ".join(current_buf)))
            current_id = m_dot.group(1)
            current_buf = [m_dot.group(2)]
        else:
            if current_id is not None:
                current_buf.append(ln)
            else:
                # APA-style unnumbered reference: personal "Surname, I.", group "Org Name. (2024)", or legal "Party v. Party"
                is_new_apa = bool(
                    re.match(r"^[^\d,(]{2,80},\s+[A-Z\u00C0-\u024F]\.", ln)
                    or re.match(r"^[^(\n]{2,100}\.\s*\(\d{4}[a-z]?(?:,\s*[^)]+)?\)", ln)
                    or re.match(r"^[A-Z][A-Za-z0-9'.\-\s]{2,50}\s+v\.\s+[A-Z]", ln)
                )
                if is_new_apa and current_buf:
                    entries.append((f"ref-{len(entries) + 1}", " ".join(current_buf)))
                    current_buf = [ln]
                else:
                    current_buf.append(ln)

    if current_buf:
        entries.append((current_id or f"ref-{len(entries) + 1}", " ".join(current_buf)))

    return entries


def _extract_title_from_ref(raw_ref: str) -> Optional[str]:
    """Extract reference title from IEEE/LaTeX/curly quotes or APA segment after (YYYY), dehyphenating wrapped words."""
    clean_ref = re.sub(r"([a-zA-Z])-\s+([a-z])", r"\1\2", raw_ref)
    m_q = re.search(r'(?:"([^"]{8,240})"|“([^”]{8,240})”|``([^\']{8,240})\'\')', clean_ref)
    if m_q:
        extracted = next((g for g in m_q.groups() if g), "")
        return extracted.strip().rstrip(",.")
    m_apa = re.search(r"\(\d{4}[a-z]?(?:,\s*[^)]+)?\)\.\s*([^.]{8,240})\.", clean_ref)
    if m_apa:
        return m_apa.group(1).strip()
    return None


def _title_similarity(title_a: str, title_b: str) -> float:
    """Compute normalized token Jaccard + containment similarity between two titles."""
    na = re.sub(r"'s\b", "", _normalize_curly(title_a))
    nb = re.sub(r"'s\b", "", _normalize_curly(title_b))
    ta = set(re.findall(r"[a-z0-9]+", normalize_author(na)))
    tb = set(re.findall(r"[a-z0-9]+", normalize_author(nb)))
    if not ta or not tb:
        return 0.0
    inter = len(ta & tb)
    return max(inter / max(1, len(ta | tb)), inter / max(1, min(len(ta), len(tb))))


def _author_matches_list(norm_surname: str, authors: List[str]) -> bool:
    if not norm_surname or not authors:
        return True
    indexed_norms = [normalize_author(a) for a in authors if a.strip()]
    if not indexed_norms:
        return True
    return any(
        norm_surname == idx_n
        or norm_surname in idx_n.split()
        or idx_n.endswith(norm_surname)
        or norm_surname in idx_n.split("-")
        for idx_n in indexed_norms
    )


def _best_tier2_match(
    cands: List[Dict[str, Any]],
    title: str,
    norm_surname: str,
    year: Optional[int],
    min_sim: float = 0.80,
) -> Optional[Dict[str, Any]]:
    ranked: List[Tuple[int, float, Dict[str, Any]]] = []
    for cand in cands:
        sim = _title_similarity(title, cand["title"])
        if sim < min_sim:
            continue
        c_year = cand.get("year")
        year_ok = (year is None) or (c_year is None) or (abs(int(year) - int(c_year)) <= 1)
        author_ok = _author_matches_list(norm_surname, cand.get("authors") or [])
        tier_score = (2 if author_ok else 0) + (1 if year_ok else 0)
        if tier_score > 0:
            ranked.append((tier_score, sim, cand))
    if not ranked:
        return None
    ranked.sort(key=lambda x: (x[0], x[1]), reverse=True)
    return ranked[0][2]


TRUSTED_VENUE_DOMAINS = (
    "openreview.net",
    "usenix.org",
    "auai.org",
    "proceedings.neurips.cc",
    "proceedings.mlr.press",
    "aclanthology.org",
    "arxiv.org",
    "pubmed.ncbi.nlm.nih.gov",
    "pmc.ncbi.nlm.nih.gov",
    "dl.acm.org",
    "ieeexplore.ieee.org",
)


def _extract_trusted_venue_url(raw_entry: str) -> Optional[str]:
    for m in re.finditer(r"https?://[^\s)\]>]+", raw_entry, re.IGNORECASE):
        url = m.group(0).rstrip(".,;")
        host_m = re.match(r"https?://([^/]+)", url, re.IGNORECASE)
        if host_m:
            host = host_m.group(1).lower()
            if any(host == dom or host.endswith(f".{dom}") for dom in TRUSTED_VENUE_DOMAINS):
                return url
    return None


async def _verify_openreview_api_async(
    client: httpx.AsyncClient,
    sem: asyncio.Semaphore,
    forum_id: str,
    venue_url: str,
    title: str,
    norm_surname: str,
    year: Optional[int],
) -> Optional[Dict[str, Any]]:
    """Query OpenReview public JSON API v2 with v1 fallback for forum/pdf IDs."""
    for api_base in ("https://api2.openreview.net/notes", "https://api.openreview.net/notes"):
        async with sem:
            try:
                resp = await client.get(api_base, params={"id": forum_id}, follow_redirects=True)
                if resp.status_code != 200:
                    continue
                notes = resp.json().get("notes") or []
                if not notes:
                    continue
                content = notes[0].get("content") or {}
                raw_t = content.get("title")
                note_title = (raw_t.get("value") if isinstance(raw_t, dict) else raw_t) or ""
                note_title = str(note_title).strip()

                raw_a = content.get("authors")
                authors_val = (raw_a.get("value") if isinstance(raw_a, dict) else raw_a) or []
                note_authors = [str(a).strip() for a in authors_val if str(a).strip()]

                title_ok = bool(note_title and _title_similarity(title, note_title) >= 0.78)
                author_ok = bool(norm_surname and note_authors and _author_matches_list(norm_surname, note_authors))
                if title_ok or author_ok:
                    return {
                        "title": note_title or title,
                        "year": year,
                        "authors": note_authors[:6] or ([norm_surname] if norm_surname else []),
                        "doi": None,
                        "url": venue_url,
                        "source": "openreview_api",
                        "status_note": "Verified via OpenReview API",
                    }
            except Exception:
                continue
    return None


async def _verify_venue_url_async(
    client: httpx.AsyncClient,
    sem: asyncio.Semaphore,
    venue_url: str,
    title: str,
    norm_surname: str,
    year: Optional[int],
    db: CacheDB,
) -> Optional[Dict[str, Any]]:
    cache_key = f"venue_url_v2::{venue_url.lower()}"
    cached = db.get_search(cache_key)
    if cached is not None:
        return None if cached.get("_not_found") else cached

    m_or = re.search(r"openreview\.net/(?:forum|pdf)\?[^#\s]*\bid=([A-Za-z0-9_-]+)", venue_url, re.IGNORECASE)
    if m_or:
        or_payload = await _verify_openreview_api_async(
            client, sem, m_or.group(1), venue_url, title, norm_surname, year
        )
        if or_payload is not None:
            db.set_search(cache_key, or_payload)
            return or_payload

    sig_words = [
        w.lower()
        for w in re.findall(r"[a-zA-Z]{4,}", title)
        if w.lower() not in {"with", "from", "that", "this", "using", "toward", "towards", "about", "into"}
    ]

    verified_payload: Optional[Dict[str, Any]] = None
    async with sem:
        try:
            is_pdf = venue_url.lower().endswith(".pdf")
            resp = (
                await client.head(venue_url, follow_redirects=True)
                if is_pdf
                else await client.get(venue_url, follow_redirects=True)
            )
            if resp.status_code == 200:
                ctype = (resp.headers.get("content-type") or "").lower()
                if is_pdf or "application/pdf" in ctype:
                    ok = True
                else:
                    body_low = normalize_author(resp.text[:25000])
                    surname_ok = bool(norm_surname and norm_surname in body_low)
                    title_hits = sum(1 for w in sig_words[:8] if w in body_low)
                    ok = surname_ok or title_hits >= 2
                if ok:
                    verified_payload = {
                        "title": title,
                        "year": year,
                        "authors": [norm_surname] if norm_surname else [],
                        "doi": None,
                        "url": venue_url,
                        "source": "official_venue_url",
                        "status_note": "Verified via official venue URL",
                    }
        except Exception:
            pass

    if verified_payload is not None:
        db.set_search(cache_key, verified_payload)
        return verified_payload

    db.set_search(cache_key, {"_not_found": True})
    return None


async def _tier2_lookup_async(
    client: httpx.AsyncClient,
    sem: asyncio.Semaphore,
    title: str,
    surname: Optional[str],
    year: Optional[int],
    db: CacheDB,
    use_network: bool = True,
    venue_url: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Tier 2 async verification: OpenAlex -> CrossRef -> DBLP -> Official Venue URL."""
    norm_t = normalize_author(title)
    if len(norm_t.split()) < 3:
        return None
    cache_key = f"tier2_v2::{norm_t}::{year or ''}::{venue_url or ''}"
    cached = db.get_search(cache_key)
    if cached is not None:
        return None if cached.get("_not_found") else cached
    if not use_network:
        return None

    norm_surname = normalize_author(surname) if surname else ""
    clean_title = re.sub(r"\s+", " ", re.sub(r"[^\w\s']", " ", _normalize_curly(title))).strip()
    oa_cands: List[Dict[str, Any]] = []

    async with sem:
        try:
            resp = await client.get(
                "https://api.openalex.org/works",
                params={
                    "search": clean_title[:160],
                    "per-page": 5,
                    "mailto": OPENALEX_MAILTO,
                    "select": "doi,title,publication_year,authorships",
                },
            )
            if resp.status_code == 200:
                for w in resp.json().get("results", []) or []:
                    w_title = (w.get("title") or "").strip()
                    w_doi = _clean_doi(w.get("doi") or "")
                    w_year = w.get("publication_year")
                    w_authors = [
                        a.get("author", {}).get("display_name", "")
                        for a in (w.get("authorships") or [])[:6]
                        if a.get("author", {}).get("display_name")
                    ]
                    if w_title:
                        oa_cands.append({
                            "title": w_title,
                            "year": w_year,
                            "authors": w_authors,
                            "doi": w_doi or None,
                            "url": f"https://doi.org/{w_doi}" if w_doi else None,
                            "source": "scholarly_index",
                        })
        except Exception:
            pass

    best = _best_tier2_match(oa_cands, title, norm_surname, year)
    if best is None:
        cr_cands: List[Dict[str, Any]] = []
        async with sem:
            try:
                bib_q = f"{clean_title[:140]} {norm_surname} {year or ''}".strip()
                cr_resp = await client.get(
                    "https://api.crossref.org/works",
                    params={"query.bibliographic": bib_q, "rows": 5, "mailto": OPENALEX_MAILTO},
                )
                if cr_resp.status_code == 200:
                    for item in cr_resp.json().get("message", {}).get("items", []) or []:
                        titles = item.get("title") or []
                        c_title = titles[0].strip() if titles else ""
                        c_doi = _clean_doi(item.get("DOI") or "")
                        issued = item.get("issued", {}).get("date-parts", [[None]])
                        c_year = issued[0][0] if issued and issued[0] else None
                        c_authors = [
                            f"{a.get('given', '')} {a.get('family', '')}".strip()
                            for a in (item.get("author") or [])[:6]
                        ]
                        if c_title:
                            cr_cands.append({
                                "title": c_title,
                                "year": c_year,
                                "authors": [a for a in c_authors if a],
                                "doi": c_doi or None,
                                "url": f"https://doi.org/{c_doi}" if c_doi else None,
                                "source": "scholarly_index",
                            })
            except Exception:
                pass
        best = _best_tier2_match(cr_cands, title, norm_surname, year)

    if best is None:
        dblp_cands: List[Dict[str, Any]] = []
        async with sem:
            try:
                dblp_q = f"{clean_title[:140]} {norm_surname}".strip()
                dblp_resp = await client.get(
                    "https://dblp.org/search/publ/api",
                    params={"q": dblp_q, "format": "json", "h": 3},
                )
                if dblp_resp.status_code == 200:
                    hits_raw = dblp_resp.json().get("result", {}).get("hits", {}).get("hit", [])
                    if isinstance(hits_raw, dict):
                        hits_raw = [hits_raw]
                    for h in hits_raw or []:
                        info = h.get("info") or {}
                        d_title = (info.get("title") or "").strip().rstrip(".")
                        d_yr_raw = str(info.get("year") or "")
                        d_year = int(d_yr_raw) if d_yr_raw.isdigit() else None
                        d_doi = _clean_doi(info.get("doi") or "")
                        d_url = info.get("ee") or info.get("url") or (f"https://doi.org/{d_doi}" if d_doi else None)
                        raw_auths = (info.get("authors") or {}).get("author", [])
                        if isinstance(raw_auths, (dict, str)):
                            raw_auths = [raw_auths]
                        d_authors = [
                            (a.get("text") if isinstance(a, dict) else str(a)).strip()
                            for a in raw_auths[:6]
                        ]
                        if d_title:
                            dblp_cands.append({
                                "title": d_title,
                                "year": d_year,
                                "authors": [a for a in d_authors if a],
                                "doi": d_doi or None,
                                "url": d_url,
                                "source": "dblp",
                            })
            except Exception:
                pass
        best = _best_tier2_match(dblp_cands, title, norm_surname, year, min_sim=0.78)

    if best is None:
        arxiv_cands: List[Dict[str, Any]] = []
        async with sem:
            try:
                ax_q = f"{clean_title[:140]} {norm_surname}".strip()
                ax_resp = await client.get(
                    "https://export.arxiv.org/api/query",
                    params={"search_query": f"all:{ax_q}", "max_results": 3},
                )
                if ax_resp.status_code == 200 and ax_resp.text:
                    root = ET.fromstring(ax_resp.text)
                    ns = {"atom": "http://www.w3.org/2005/Atom"}
                    for entry in root.findall("atom:entry", ns):
                        t_el = entry.find("atom:title", ns)
                        id_el = entry.find("atom:id", ns)
                        pub_el = entry.find("atom:published", ns)
                        a_title = re.sub(r"\s+", " ", (t_el.text or "")).strip() if t_el is not None else ""
                        a_doi = None
                        a_url = None
                        if id_el is not None and id_el.text:
                            m_ax = re.search(r"arxiv\.org/abs/([^\s/]+)", id_el.text)
                            if m_ax:
                                ax_id = re.sub(r"v\d+$", "", m_ax.group(1))
                                a_doi = f"10.48550/arXiv.{ax_id}"
                                a_url = f"https://arxiv.org/abs/{ax_id}"
                        a_year = None
                        if pub_el is not None and pub_el.text and len(pub_el.text) >= 4 and pub_el.text[:4].isdigit():
                            a_year = int(pub_el.text[:4])
                        a_authors = [
                            (au.find("atom:name", ns).text or "").strip()
                            for au in entry.findall("atom:author", ns)[:6]
                            if au.find("atom:name", ns) is not None
                        ]
                        if a_title:
                            arxiv_cands.append({
                                "title": a_title,
                                "year": a_year,
                                "authors": [a for a in a_authors if a],
                                "doi": a_doi,
                                "url": a_url,
                                "source": "arxiv",
                                "status_note": "Verified via arXiv preprint index",
                            })
            except Exception:
                pass
        best = _best_tier2_match(arxiv_cands, title, norm_surname, year, min_sim=0.78)

    if best is None and venue_url:
        best = await _verify_venue_url_async(client, sem, venue_url, title, norm_surname, year, db)

    if best is not None:
        db.set_search(cache_key, best)
        return best

    return None


async def _run_tier2_batch_async(
    targets: List[Dict[str, Any]],
    db: CacheDB,
    use_network: bool,
) -> Dict[str, Optional[Dict[str, Any]]]:
    sem = asyncio.Semaphore(10)
    results: Dict[str, Optional[Dict[str, Any]]] = {}
    headers = {"User-Agent": f"ScholarTrace/1.0 (mailto:{OPENALEX_MAILTO})"}
    async with httpx.AsyncClient(timeout=6.0, headers=headers) as client:
        async def _one(item: Dict[str, Any]) -> None:
            rid = item["ref_id"]
            try:
                results[rid] = await _tier2_lookup_async(
                    client,
                    sem,
                    item["extracted_title"],
                    item["surname"],
                    item["year"],
                    db,
                    use_network,
                    venue_url=item.get("venue_url"),
                )
            except Exception:
                results[rid] = None

        try:
            await asyncio.wait_for(
                asyncio.gather(*[_one(t) for t in targets], return_exceptions=True),
                timeout=45.0,
            )
        except asyncio.TimeoutError:
            pass
    return results


def _run_tier2_batch(
    targets: List[Dict[str, Any]],
    db: CacheDB,
    use_network: bool,
) -> Dict[str, Optional[Dict[str, Any]]]:
    if not targets:
        return {}
    try:
        asyncio.get_running_loop()
        with ThreadPoolExecutor(max_workers=1) as pool:
            return pool.submit(asyncio.run, _run_tier2_batch_async(targets, db, use_network)).result(timeout=46.0)
    except RuntimeError:
        return asyncio.run(_run_tier2_batch_async(targets, db, use_network))


def _tier2_lookup_by_title(
    title: str,
    surname: Optional[str],
    year: Optional[int],
    db: CacheDB,
    use_network: bool = True,
) -> Optional[Dict[str, Any]]:
    """Synchronous single-item wrapper for Tier-2 verification."""
    res = _run_tier2_batch(
        [{"ref_id": "_single", "extracted_title": title, "surname": surname, "year": year}],
        db,
        use_network,
    )
    return res.get("_single")
def _extract_surname_from_ref(raw_ref: str) -> Optional[str]:
    cleaned = re.sub(r"[\u00b4\u00a8\u02c6\u02dc´`¨^~¸]\s*([A-Za-z])", r"\1", raw_ref.strip())
    cleaned = re.sub(r"^(?:\[\d+\]|\d+\.)\s*", "", cleaned)
    # APA personal: "Surname, I."
    m_apa = re.match(r"^([^.\d,(]+?),\s+[A-Z\u00C0-\u024F]\.", cleaned)
    if m_apa:
        return normalize_author(m_apa.group(1))
    # APA/ASCE group or author-year: "Org Name. (2024)" or "Author (2024)"
    m_group = re.match(r"^([^.(]{2,100}?)\.?\s*\(\d{4}", cleaned)
    if m_group:
        seg = m_group.group(1).strip()
        # If personal "First Last", take last word; if org/acronym, keep normalized
        if len(seg.split()) <= 3 and not re.search(r"\b(?:of|and|for|institute|association|commission|database)\b", seg, re.I):
            words = re.findall(r"[^\W\d_]+(?:-[^\W\d_]+)*", seg)
            if words and re.match(r"^[A-Z]\.", seg):
                return normalize_author(words[-1])
        return normalize_author(seg)
    # IEEE: first author segment before first comma or " and ", strip leading initials "X. Y."
    first_seg = re.split(r",|\s+and\s+", cleaned, maxsplit=1)[0].strip()
    first_seg = re.sub(r"\s+et\s+al\.?$", "", first_seg, flags=re.IGNORECASE).strip()
    first_seg = re.sub(r"^(?:[A-Z\u00C0-\u024F]\.\s*)+", "", first_seg).strip()
    words = re.findall(r"[^\W\d_]+(?:-[^\W\d_]+)*", first_seg)
    return normalize_author(words[-1]) if words else None


def _derive_group_acronyms(author_text: str) -> Tuple[set[str], str]:
    """Derive acronyms & initials string from group-author strings (e.g., U.S. Securities and Exchange Commission -> sec)."""
    acronyms: set[str] = set()
    for tok in re.findall(r"\b[A-Z]{2,10}\b", author_text):
        acronyms.add(tok.lower())
    stop = {"of", "and", "for", "the", "on", "in", "to", "a", "an", "u.s.", "us", "u.s", "u.k.", "uk", "foundation", "inc", "corp"}
    words = [w for w in re.split(r"[\s,./]+", author_text) if w and w.lower() not in stop]
    initials_str = "".join(w[0].lower() for w in words if w[0].isalpha())
    if len(initials_str) >= 2:
        acronyms.add(initials_str)
    return acronyms, initials_str


def _apa_sort_key(raw_entry: str) -> str:
    """Compute APA 7th Section 9.44 sort key: strip leading articles, normalize accents, strip punctuation/spaces."""
    head = re.split(r"\(\d{4}|\sv\.\s", raw_entry.strip(), maxsplit=1)[0].strip()
    head = re.sub(r"^(?:the|a|an)\s+", "", head, flags=re.IGNORECASE)
    cleaned_latex = re.sub(r"[\u00b4\u00a8\u02c6\u02dc´`¨^~¸]\s*([A-Za-z])", r"\1", head)
    decomposed = unicodedata.normalize("NFKD", cleaned_latex)
    ascii_str = "".join(c for c in decomposed if not unicodedata.combining(c)).lower()
    return re.sub(r"[^a-z0-9]", "", ascii_str)


def _is_non_doi_source(raw_entry: str) -> bool:
    """Identify legal cases, official statutes/regulations/standards, and web/press URLs that legitimately lack a DOI."""
    if re.search(r"\sv\.\s", raw_entry) or re.search(r"\b(?:BCCRT|F\.\d+d|S\.Ct\.|U\.S\.\s+\d+|Civ\.\s+Resol\.\s+Trib\.)\b", raw_entry):
        return True
    if re.search(r"\b(?:Regulation\s*\(EU\)|Directive|Public Law|U\.S\.C\.|Executive Order|NIST|ISO/\w+|IEC\s+\d+|IEEE\s+Std|ACI\s+\d+|ASTM\s+\w+|AASHTO|OWASP)\b", raw_entry):
        return True
    if re.search(r"\b(?:Act|Regulation)\b", raw_entry) and re.search(r"https?://(?:eur-lex\.europa\.eu|www\.congress\.gov|www\.legislation\.gov|nvd\.nist\.gov|csrc\.nist\.gov)", raw_entry, re.IGNORECASE):
        return True
    has_url = bool(re.search(r"https?://", raw_entry, re.IGNORECASE))
    has_academic_markers = bool(
        re.search(
            r"\b(?:proceedings|conference|symposium|transactions|journal|arxiv|vol\.|pp\.|issue|springer|elsevier|ieee|acm)\b",
            raw_entry,
            re.IGNORECASE,
        )
    )
    return has_url and not has_academic_markers


def _batch_lookup_dois(
    dois: List[str],
    db: CacheDB,
    use_network: bool = True,
) -> Dict[str, Optional[Dict[str, Any]]]:
    """Batch up to 50 DOIs per OpenAlex filter call with CrossRef fallback and SQLite caching."""
    results: Dict[str, Optional[Dict[str, Any]]] = {}
    uncached: List[str] = []

    # Deduplicate DOIs case-insensitively while preserving clean form
    dedup_map: Dict[str, str] = {}
    for d in dois:
        clean = _clean_doi(d)
        if clean and clean.lower() not in dedup_map:
            dedup_map[clean.lower()] = clean

    for clean in dedup_map.values():
        cached = db.get_doi(clean)
        if cached is not None:
            results[clean] = None if cached.get("_not_found") else cached
        else:
            uncached.append(clean)

    if not uncached or not use_network:
        for d in uncached:
            results[d] = None
        return results

    with httpx.Client(timeout=10.0, headers={"User-Agent": f"ScholarTrace/1.0 (mailto:{OPENALEX_MAILTO})"}) as client:
        for i in range(0, len(uncached), 50):
            batch = uncached[i : i + 50]
            filter_val = "|".join(f"https://doi.org/{d}" for d in batch)
            oa_found: Dict[str, Dict[str, Any]] = {}
            try:
                resp = client.get(
                    "https://api.openalex.org/works",
                    params={
                        "filter": f"doi:{filter_val}",
                        "per-page": 50,
                        "mailto": OPENALEX_MAILTO,
                        "select": "id,doi,title,publication_year,authorships",
                    },
                )
                if resp.status_code == 200:
                    for w in resp.json().get("results", []):
                        w_doi = _clean_doi(w.get("doi") or "")
                        if w_doi:
                            payload = {
                                "title": w.get("title"),
                                "year": w.get("publication_year"),
                                "authors": [
                                    a.get("author", {}).get("display_name", "")
                                    for a in (w.get("authorships") or [])[:6]
                                    if a.get("author", {}).get("display_name")
                                ],
                                "url": f"https://doi.org/{w_doi}",
                                "source": "openalex",
                            }
                            oa_found[w_doi.lower()] = payload
                            db.set_doi(w_doi, payload)
                            results[w_doi] = payload
            except Exception:
                pass

            # Direct OpenAlex single-work lookup before CrossRef fallback on 404
            for d in batch:
                if d.lower() in oa_found:
                    continue
                direct_oa = None
                try:
                    oa_single = client.get(
                        f"https://api.openalex.org/works/https://doi.org/{d}",
                        params={"mailto": OPENALEX_MAILTO},
                    )
                    if oa_single.status_code == 200:
                        w = oa_single.json()
                        direct_oa = {
                            "title": w.get("title"),
                            "year": w.get("publication_year"),
                            "authors": [
                                a.get("author", {}).get("display_name", "")
                                for a in (w.get("authorships") or [])[:6]
                                if a.get("author", {}).get("display_name")
                            ],
                            "url": f"https://doi.org/{d}",
                            "source": "scholarly_index",
                        }
                        db.set_doi(d, direct_oa)
                        results[d] = direct_oa
                        continue
                except Exception:
                    pass

                cr_payload = None
                try:
                    cr_resp = client.get(f"https://api.crossref.org/works/{d}")
                    if cr_resp.status_code == 200:
                        msg = cr_resp.json().get("message", {})
                        titles = msg.get("title") or []
                        title = titles[0] if titles else None
                        issued = msg.get("issued", {}).get("date-parts", [[None]])
                        year = issued[0][0] if issued and issued[0] else None
                        authors = [
                            f"{a.get('given', '')} {a.get('family', '')}".strip()
                            for a in (msg.get("author") or [])[:6]
                        ]
                        cr_payload = {
                            "title": title,
                            "year": year,
                            "authors": [a for a in authors if a],
                            "url": f"https://doi.org/{d}",
                            "source": "scholarly_index",
                        }
                        db.set_doi(d, cr_payload)
                        results[d] = cr_payload
                    elif cr_resp.status_code == 404:
                        db.set_doi(d, {"_not_found": True})
                        results[d] = None
                    else:
                        results[d] = None
                except Exception:
                    results[d] = None

    return results


def _extract_quoted_title(raw_ref: str) -> Optional[str]:
    """Extract paper title inside quotes in a reference entry."""
    m = re.search(r'["“]([^"”]{10,220})["”]', raw_ref)
    if m:
        return m.group(1).strip().rstrip(",.")
    return None


def _suggest_replacements(
    claim_sentence: str,
    db: CacheDB,
    use_network: bool = True,
    raw_ref: str = "",
) -> List[ReplacementSuggestion]:
    """Find up to 3 real verified replacement papers using extracted title or claim sentence."""
    suggestions: List[ReplacementSuggestion] = []
    extracted_title = _extract_quoted_title(raw_ref) if raw_ref else None
    source_text = extracted_title or claim_sentence
    # Strip DOIs and journal acronyms like JBHI/IEEE/Trans from query
    clean_source = DOI_REGEX.sub("", source_text)
    clean_source = re.sub(r"\b(?:IEEE|JBHI|Trans|Proc|Vol|No|pp|doi)\b\.?", "", clean_source, flags=re.IGNORECASE)
    q_words = [
        w for w in re.findall(r"\b[a-zA-Z]{4,}\b", clean_source)
        if w.lower() not in {"this", "that", "with", "from", "have", "were", "their", "using", "http", "https"}
    ]
    query = " ".join(q_words[:8])

    excluded_title_terms = ("editorial", "erratum", "corrigendum", "supplementary", "table of contents", "front cover", "reviewer list")

    if use_network and query:
        cached = db.get_search(f"oa_replace_v2::{query}")
        works = cached
        if works is None:
            try:
                with httpx.Client(timeout=8.0) as client:
                    resp = client.get(
                        "https://api.openalex.org/works",
                        params={
                            "search": query,
                            "filter": "type:article|preprint,is_paratext:false",
                            "per-page": 6,
                            "mailto": OPENALEX_MAILTO,
                            "select": "doi,title,publication_year,authorships,type",
                        },
                    )
                    if resp.status_code == 200:
                        works = resp.json().get("results", [])
                        db.set_search(f"oa_replace_v2::{query}", works)
            except Exception:
                works = []
        for w in (works or []):
            doi = _clean_doi(w.get("doi") or "")
            title = (w.get("title") or "").strip()
            if not doi or not title:
                continue
            if any(term in title.lower() for term in excluded_title_terms):
                continue
            suggestions.append(
                ReplacementSuggestion(
                    title=title,
                    authors=[
                        a.get("author", {}).get("display_name", "")
                        for a in (w.get("authorships") or [])[:3]
                        if a.get("author", {}).get("display_name")
                    ],
                    year=w.get("publication_year"),
                    doi=doi,
                    url=f"https://doi.org/{doi}",
                    relevance_note="Verified via scholarly index search",
                )
            )
            if len(suggestions) >= 3:
                break

    if not suggestions and SEED_PATH.exists():
        try:
            seeds = json.loads(SEED_PATH.read_text(encoding="utf-8"))
            q_set = {w.lower() for w in q_words}
            ranked = sorted(
                seeds,
                key=lambda s: len(q_set & set(re.findall(r"[a-z]+", (s["title"] + " " + s["abstract"]).lower()))),
                reverse=True,
            )
            for s in ranked[:3]:
                suggestions.append(
                    ReplacementSuggestion(
                        title=s["title"],
                        authors=s.get("authors", [])[:3],
                        year=s.get("year"),
                        doi=s.get("doi"),
                        url=f"https://doi.org/{s['doi']}" if s.get("doi") else None,
                        relevance_note="Verified offline seed candidate",
                    )
                )
        except Exception:
            pass

    return suggestions[:3]


def audit_citations(
    sections: List[ParsedSection],
    citation_style: Literal["ieee", "apa7"] = "ieee",
    db: Optional[CacheDB] = None,
    use_network: bool = True,
    grobid_linked_refs: Optional[List[str]] = None,
    elements: Optional[List[DocumentElement]] = None,
    grobid_citations: Optional[List[Dict[str, Any]]] = None,
) -> Tuple[List[ReferenceEntry], List[CitationIssue], Optional[float]]:
    """Audit DOIs, orphan/unused citations, and IEEE/APA 7th style compliance using PROSE-only blocks."""
    active_db = db or cache_db
    body_sections = [s for s in sections if s.name.lower() != "references"]
    if elements:
        prose_blocks: List[Tuple[str, str, int]] = [
            (el.section, el.text, el.start_char)
            for el in elements
            if el.element_type == "PROSE" and el.section.lower() not in {"references", "preamble"}
        ]
    else:
        prose_blocks = [
            (s.name, s.text, s.start_char)
            for s in body_sections
            if s.name.lower() != "preamble"
        ]
    ref_sections = [s for s in sections if s.name.lower() == "references"]
    ref_text = "\n".join(s.text for s in ref_sections)

    raw_refs = _extract_references_list(ref_text)
    dois_to_lookup: List[str] = []
    seen_ref_dois: set[str] = set()
    parsed_refs: List[Dict[str, Any]] = []

    for ref_id, raw_entry in raw_refs:
        doi_space_m = DOI_SPACE_REGEX.search(raw_entry)
        doi_m = DOI_REGEX.search(raw_entry)
        doi_candidates: List[str] = []
        if doi_space_m and re.search(r"\s", doi_space_m.group(0)):
            raw_span = doi_space_m.group(0)
            cand_hyphen = _clean_doi(re.sub(r"\s+", "-", raw_span))
            cand_joined = _clean_doi(re.sub(r"\s+", "", raw_span))
            for c in (cand_hyphen, cand_joined):
                if c and c not in doi_candidates:
                    doi_candidates.append(c)
        if doi_m:
            c_plain = _clean_doi(doi_m.group(0))
            if c_plain and c_plain not in doi_candidates:
                doi_candidates.append(c_plain)
        doi = doi_candidates[0] if doi_candidates else None
        for c_doi in doi_candidates:
            if c_doi.lower() not in seen_ref_dois:
                seen_ref_dois.add(c_doi.lower())
                dois_to_lookup.append(c_doi)
        is_legal_case = bool(re.search(r"\sv\.\s", raw_entry))
        apa_date_m = (
            APA_LEGAL_REF_DATE_REGEX.search(raw_entry)
            if is_legal_case
            else APA_REF_DATE_REGEX.search(raw_entry)
        )
        if apa_date_m:
            year_label = apa_date_m.group(1).lower()
            year = int(year_label[:4])
        else:
            year_m = YEAR_REGEX.search(raw_entry)
            year = int(year_m.group(1)) if year_m else None
            year_label = str(year) if year else ""
        surname = _extract_surname_from_ref(raw_entry)
        # Extract full author segment before date for group-acronym derivation
        pre_date = raw_entry.split("(")[0].strip().rstrip(".")
        group_acronyms, group_initials = _derive_group_acronyms(pre_date)
        legal_keys: set[str] = set()
        if re.search(r"\sv\.\s", raw_entry):
            case_seg = re.split(r"[,(]", raw_entry, maxsplit=1)[0].strip()
            case_norm = normalize_author(case_seg)
            if case_norm:
                legal_keys.add(case_norm)
                first_party = case_norm.split(" v ")[0].strip()
                if first_party:
                    legal_keys.add(first_party)
                if not surname:
                    surname = case_norm
        extracted_title = _extract_title_from_ref(raw_entry)
        ref_class = classify_reference_category(raw_entry, doi)
        venue_url = _extract_trusted_venue_url(raw_entry)
        parsed_refs.append(
            {
                "ref_id": ref_id,
                "raw_text": raw_entry,
                "raw_text_norm": normalize_author(raw_entry),
                "doi": doi,
                "doi_candidates": doi_candidates,
                "venue_url": venue_url,
                "ref_class": ref_class,
                "extracted_title": extracted_title,
                "year": year,
                "year_label": year_label,
                "surname": surname,
                "pre_date_norm": normalize_author(pre_date),
                "group_acronyms": group_acronyms,
                "group_initials": group_initials,
                "legal_keys": legal_keys,
                "sort_key": _apa_sort_key(raw_entry),
            }
        )

    doi_meta_map = _batch_lookup_dois(dois_to_lookup, active_db, use_network=use_network)

    # Agent 2 gating: skip Tier-2 scholarly search for legal/standard/web and software/dataset references
    tier2_targets = [
        item for item in parsed_refs
        if not item["doi"]
        and item.get("extracted_title")
        and item["ref_class"] in {"scholarly_article", "book_or_chapter"}
    ]
    tier2_results = _run_tier2_batch(tier2_targets, active_db, use_network)

    # Agent 1: Full-manuscript PROSE + bibliography citation mapping (when network/LLM enabled)
    agent1_result: Optional[Dict[str, Any]] = None
    if use_network and prose_blocks and parsed_refs:
        prose_joined = "\n\n".join(p_txt for _, p_txt, _ in prose_blocks)
        numbered_refs = [(p["ref_id"], p["raw_text"]) for p in parsed_refs]
        agent1_result = run_citation_mapping_agent(prose_joined, numbered_refs, db=active_db)

    # Known reference keys for safe single-token narrative matching
    known_ref_keys: set[str] = set()
    for item in parsed_refs:
        if item["surname"]:
            known_ref_keys.add(item["surname"])
        known_ref_keys.update(item["group_acronyms"])
        known_ref_keys.update(item["legal_keys"])

    # Extract in-text acronym declarations from PROSE blocks only
    acronym_to_full: Dict[str, str] = {}
    for _, p_text, _ in prose_blocks:
        for m in ACRONYM_DECL_REGEX.finditer(p_text):
            full_org = normalize_author(m.group(1))
            acro = m.group(2).lower()
            if full_org and acro:
                acronym_to_full[acro] = full_org

    # Extract in-text citations in appearance order: (marker, author_norm, year_label, start, end, is_narrative, alt_author_norm)
    in_text_numeric_order: List[str] = []
    in_text_apa: List[Tuple[str, str, str, int, int, bool, str]] = []
    in_text_numeric_locs: Dict[str, Tuple[str, int, int, str]] = {}

    if grobid_citations:
        # GROBID-first primary citation source: already resolved <ref type="bibl" target="#bN">
        for gc in grobid_citations:
            marker = str(gc.get("marker") or "")
            sec_name = str(gc.get("section") or "Body")
            ctx = str(gc.get("context") or "")
            if citation_style == "ieee":
                for m in NUMERIC_CITE_REGEX.finditer(marker):
                    nums = _parse_numeric_markers(f"{m.group(1)}-{m.group(2)}" if m.group(2) else m.group(1))
                    for n in nums:
                        in_text_numeric_order.append(n)
                        if n not in in_text_numeric_locs:
                            in_text_numeric_locs[n] = (sec_name, 0, 0, ctx)
            else:
                ref_raw = str(gc.get("ref_raw_text") or "")
                ref_yr = str(gc.get("ref_year") or "")
                ref_sur = _extract_surname_from_ref(ref_raw) or ""
                if ref_sur:
                    in_text_apa.append((marker, ref_sur, ref_yr, 0, 0, False, ""))

    for sec_name, p_text, base_off in prose_blocks:
        if not grobid_citations:
            for m in NUMERIC_CITE_REGEX.finditer(p_text):
                if m.group(2):
                    nums = _parse_numeric_markers(f"{m.group(1)}-{m.group(2)}")
                else:
                    nums = _parse_numeric_markers(m.group(1))
                for n in nums:
                    in_text_numeric_order.append(n)
                    if n not in in_text_numeric_locs:
                        ctx_start = max(0, m.start() - 140)
                        ctx_end = min(len(p_text), m.end() + 140)
                        in_text_numeric_locs[n] = (
                            sec_name,
                            base_off + m.start(),
                            base_off + m.end(),
                            p_text[ctx_start:ctx_end],
                        )
        # Parenthetical semicolon multi-citations + bracketed acronym stripping
        for m in APA_PAREN_GROUP_REGEX.finditer(p_text):
            inner = m.group(1)
            for part in inner.split(";"):
                item_m = APA_CITE_ITEM_REGEX.match(part)
                if not item_m:
                    continue
                raw_lead = re.split(r"\s+(?:&|and\b|et\s+al\.?)", item_m.group(1), maxsplit=1)[0].strip()
                raw_lead = re.sub(r"^(?:In|See(?:\s+also)?|cf\.|e\.g\.|compare)\s+", "", raw_lead, flags=re.IGNORECASE).strip()
                alt_acro = ""
                m_brk = re.search(r"\[([A-Za-z]{2,12})\]", raw_lead)
                if m_brk:
                    alt_acro = m_brk.group(1).lower()
                    raw_lead = re.sub(r"\s*\[[A-Za-z0-9]{2,12}\]\s*", " ", raw_lead).strip()
                author_norm = normalize_author(raw_lead)
                years_list = [y.strip().lower() for y in item_m.group(2).split(",") if y.strip()]
                for yr_label in years_list:
                    in_text_apa.append((
                        m.group(0),
                        author_norm,
                        yr_label,
                        base_off + m.start(),
                        base_off + m.end(),
                        False,
                        alt_acro,
                    ))
        if not grobid_citations:
            # Legal case narrative citations: In Moffatt v. Air Canada (2024)
            for m in APA_LEGAL_NARRATIVE_REGEX.finditer(p_text):
                author_norm = normalize_author(m.group(1))
                in_text_apa.append((
                    m.group(0),
                    author_norm,
                    m.group(2).lower(),
                    base_off + m.start(),
                    base_off + m.end(),
                    True,
                    "",
                ))
            # Multi-author narrative citations: Surname et al. (Year), A and B (Year)
            for m in APA_MULTI_NARRATIVE_REGEX.finditer(p_text):
                raw_lead = re.split(r"\s+(?:&|and\b|et\s+al\.?)", m.group(1), maxsplit=1)[0].strip()
                if any(ch.isdigit() for ch in raw_lead) or raw_lead.lower() in NARRATIVE_NON_AUTHOR_TOKENS:
                    continue
                author_norm = normalize_author(raw_lead)
                if not author_norm or len(author_norm) < 2:
                    continue
                years_list = [y.strip().lower() for y in m.group(2).split(",") if y.strip()]
                for yr_label in years_list:
                    in_text_apa.append((
                        m.group(0),
                        author_norm,
                        yr_label,
                        base_off + m.start(),
                        base_off + m.end(),
                        True,
                        "",
                    ))
            # Single-token narrative Surname (YYYY): ONLY when Surname exists in paper's References
            for m in APA_NARRATIVE_REGEX.finditer(p_text):
                raw_lead = re.split(r"\s+(?:&|and\b|et\s+al\.?)", m.group(1), maxsplit=1)[0].strip()
                author_norm = normalize_author(raw_lead)
                if author_norm not in known_ref_keys:
                    continue
                years_list = [y.strip().lower() for y in m.group(2).split(",") if y.strip()]
                for yr_label in years_list:
                    in_text_apa.append((
                        m.group(0),
                        author_norm,
                        yr_label,
                        base_off + m.start(),
                        base_off + m.end(),
                        True,
                        "",
                    ))

    references: List[ReferenceEntry] = []
    issues: List[CitationIssue] = []
    issue_counter = 0

    def next_issue_id() -> str:
        nonlocal issue_counter
        issue_counter += 1
        return f"cite-{issue_counter}"

    # Evaluate each reference
    for item in parsed_refs:
        ref_id = item["ref_id"]
        raw_entry = item["raw_text"]
        doi = item["doi"]
        year = item["year"]
        surname = item["surname"]
        style_errors: List[str] = []

        if citation_style == "apa7":
            if doi and "https://doi.org/" not in raw_entry.lower():
                style_errors.append("APA 7th requires full https://doi.org/... URL format.")
            has_apa_date = (
                bool(APA_LEGAL_REF_DATE_REGEX.search(raw_entry))
                if re.search(r"\sv\.\s", raw_entry)
                else bool(APA_REF_DATE_REGEX.search(raw_entry))
            )
            if not has_apa_date:
                style_errors.append("APA 7th requires publication year in parentheses, e.g. (2023).")
        elif citation_style == "ieee":
            if not ref_id.isdigit():
                style_errors.append("IEEE references must use numbered [N] labels.")

        status: Literal["verified", "mismatch", "ghost", "non_doi_source", "book_or_chapter", "software_or_dataset"] = "verified"
        source_category: Literal["scholarly", "non_doi_source", "book_or_chapter", "software_or_dataset"] = "scholarly"
        status_reason = "Verified against academic index."
        ref_class = item["ref_class"]
        v_title = None
        v_authors: List[str] = []
        v_year = None
        v_url = None
        replacements: List[ReplacementSuggestion] = []

        if doi:
            matched_doi = None
            meta = None
            for cand_d in item.get("doi_candidates") or [doi]:
                found = next(
                    (v for k, v in doi_meta_map.items() if k.lower() == cand_d.lower()),
                    None,
                )
                if found is not None:
                    matched_doi = cand_d
                    meta = found
                    break
            if matched_doi:
                doi = matched_doi
            if meta is None and item.get("extracted_title") and ref_class in {"scholarly_article", "book_or_chapter"}:
                meta = _tier2_lookup_by_title(
                    item["extracted_title"], surname, year, active_db, use_network=use_network
                )
                if meta and meta.get("doi"):
                    doi = meta["doi"]
            if meta is None:
                status = "ghost"
                status_reason = "Unverified reference — no matching record found in scholarly index."
                claim_ctx = in_text_numeric_locs.get(ref_id, ("", 0, 0, raw_entry))[3]
                replacements = _suggest_replacements(claim_ctx or raw_entry, active_db, use_network=use_network, raw_ref=raw_entry)
                issues.append(
                    CitationIssue(
                        id=next_issue_id(),
                        issue_type="ghost",
                        severity="high",
                        citation_marker=f"[{ref_id}]" if ref_id.isdigit() else ref_id,
                        section="References",
                        message=status_reason,
                        ref_id=ref_id,
                        suggestions=replacements,
                    )
                )
            else:
                v_title = meta.get("title")
                v_authors = meta.get("authors", [])
                v_year = meta.get("year")
                v_url = meta.get("url")
                mismatch_reasons = []
                if year and v_year and abs(int(year) - int(v_year)) > 1:
                    mismatch_reasons.append(f"Year mismatch: cited {year} vs. published {v_year}.")
                if surname and v_authors and not _author_matches_list(normalize_author(surname), v_authors):
                    mismatch_reasons.append(f"Author mismatch: '{surname}' not found in {v_authors[:3]}.")
                if mismatch_reasons:
                    status = "mismatch"
                    status_reason = " ".join(mismatch_reasons)
                    issues.append(
                        CitationIssue(
                            id=next_issue_id(),
                            issue_type="mismatch",
                            severity="medium",
                            citation_marker=f"[{ref_id}]" if ref_id.isdigit() else ref_id,
                            section="References",
                            message=status_reason,
                            ref_id=ref_id,
                        )
                    )
        else:
            # Tier 2 Verification Cascade for DOI-less references
            t2_meta = tier2_results.get(ref_id)
            if t2_meta is not None:
                v_title = t2_meta.get("title")
                v_authors = t2_meta.get("authors", [])
                v_year = t2_meta.get("year")
                v_url = t2_meta.get("url")
                if t2_meta.get("doi"):
                    doi = t2_meta["doi"]
                mismatch_reasons = []
                if year and v_year and abs(int(year) - int(v_year)) > 1:
                    mismatch_reasons.append(f"Year mismatch: cited {year} vs. published {v_year}.")
                if surname and v_authors and not _author_matches_list(normalize_author(surname), v_authors):
                    mismatch_reasons.append(f"Author mismatch: '{surname}' not found in {v_authors[:3]}.")
                if mismatch_reasons:
                    status = "mismatch"
                    status_reason = " ".join(mismatch_reasons)
                    issues.append(
                        CitationIssue(
                            id=next_issue_id(),
                            issue_type="mismatch",
                            severity="medium",
                            citation_marker=f"[{ref_id}]" if ref_id.isdigit() else ref_id,
                            section="References",
                            message=status_reason,
                            ref_id=ref_id,
                        )
                    )
                else:
                    status = "verified"
                    status_reason = t2_meta.get("status_note") or "Verified via scholarly title/metadata match."
            else:
                if ref_class == "software_or_dataset":
                    source_category = "software_or_dataset"
                    status = "software_or_dataset"
                    status_reason = "Software or dataset citation (excluded from scholarly DOI check)."
                elif ref_class == "book_or_chapter":
                    source_category = "book_or_chapter"
                    status = "book_or_chapter"
                    status_reason = "Book or edited chapter (not indexed in journal DOI registry)."
                elif ref_class == "legal_or_standard_or_web" or _is_non_doi_source(raw_entry):
                    source_category = "non_doi_source"
                    status = "non_doi_source"
                    status_reason = "Web, legal, or standard source (excluded from scholarly DOI check)."
                else:
                    status = "mismatch"
                    status_reason = "No DOI detected and title/metadata could not be confirmed in scholarly index."

        references.append(
            ReferenceEntry(
                ref_id=ref_id,
                raw_text=raw_entry,
                doi=doi,
                extracted_year=year,
                extracted_authors=[surname] if surname else [],
                source_category=source_category,
                status=status,
                status_reason=status_reason,
                style_errors=style_errors,
                verified_title=v_title,
                verified_authors=v_authors,
                verified_year=v_year,
                verified_url=v_url,
                replacement_suggestions=replacements,
            )
        )

    # Orphan & style checks
    ref_ids_set = {r.ref_id for r in references}
    grobid_linked_norm = {normalize_author(g) for g in (grobid_linked_refs or []) if g.strip()}

    if agent1_result is not None:
        # Agent 1 (LLM Citation Mapping Agent) replaces regex (...) guessing
        for orph in agent1_result.get("true_orphans", []) or []:
            c_marker = str(orph.get("citation") or "").strip()
            if not c_marker:
                continue
            reason = str(orph.get("reason") or "").strip()
            issues.append(
                CitationIssue(
                    id=next_issue_id(),
                    issue_type="orphan_in_text",
                    severity="high",
                    citation_marker=c_marker,
                    section="Body",
                    message=reason or f"Orphan citation {c_marker} has no matching entry in References.",
                )
            )
        mapped_ids = {str(rid) for rid in (agent1_result.get("mapped_ref_ids") or [])}
        for r in references:
            if r.ref_id not in mapped_ids and normalize_author(r.raw_text) not in grobid_linked_norm:
                issues.append(
                    CitationIssue(
                        id=next_issue_id(),
                        issue_type="unused_reference",
                        severity="medium",
                        citation_marker=f"[{r.ref_id}]" if r.ref_id.isdigit() else r.ref_id,
                        section="References",
                        message=f"Unused reference ({r.ref_id}) is never cited in the body.",
                        ref_id=r.ref_id,
                    )
                )
        if citation_style == "apa7":
            sort_entries = [(item["sort_key"], item["raw_text"][:55].strip()) for item in parsed_refs if item["sort_key"]]
            inversions = [
                sort_entries[i + 1][1]
                for i in range(len(sort_entries) - 1)
                if sort_entries[i][0] > sort_entries[i + 1][0]
            ]
            if len(inversions) >= 2:
                issues.append(
                    CitationIssue(
                        id=next_issue_id(),
                        issue_type="style_error",
                        severity="medium",
                        citation_marker="References",
                        section="References",
                        message=f"APA 7th alphabetical order violation: '{inversions[0]}...' appears out of sequence.",
                    )
                )
    elif citation_style == "ieee":
        # Check orphan in-text [N]
        seen_cited = set()
        expected_next = 1
        order_warned = False
        for n in in_text_numeric_order:
            if n not in ref_ids_set and n not in seen_cited:
                sec_name, s_ch, e_ch, _ = in_text_numeric_locs[n]
                issues.append(
                    CitationIssue(
                        id=next_issue_id(),
                        issue_type="orphan_in_text",
                        severity="high",
                        citation_marker=f"[{n}]",
                        section=sec_name,
                        message=f"Orphan in-text citation [{n}] has no matching entry in References.",
                        start_char=s_ch,
                        end_char=e_ch,
                    )
                )
            if n.isdigit() and int(n) not in seen_cited:
                num_val = int(n)
                if num_val != expected_next and not order_warned:
                    order_warned = True
                    issues.append(
                        CitationIssue(
                            id=next_issue_id(),
                            issue_type="style_error",
                            severity="low",
                            citation_marker=f"[{n}]",
                            section=in_text_numeric_locs[n][0],
                            message=f"IEEE sequential order violation: expected [{expected_next}] before [{n}].",
                        )
                    )
                if num_val >= expected_next:
                    expected_next = num_val + 1
            seen_cited.add(n)

        # Unused references (also respect GROBID TEI <ref type="bibl"> links)
        grobid_linked_norm = {normalize_author(g) for g in (grobid_linked_refs or []) if g.strip()}
        cited_set = set(in_text_numeric_order)
        for r in references:
            if r.ref_id not in cited_set and normalize_author(r.raw_text) not in grobid_linked_norm:
                issues.append(
                    CitationIssue(
                        id=next_issue_id(),
                        issue_type="unused_reference",
                        severity="medium",
                        citation_marker=f"[{r.ref_id}]",
                        section="References",
                        message=f"Unused reference [{r.ref_id}] is listed in References but never cited in the body.",
                        ref_id=r.ref_id,
                    )
                )

        if in_text_apa:
            issues.append(
                CitationIssue(
                    id=next_issue_id(),
                    issue_type="style_error",
                    severity="medium",
                    citation_marker=in_text_apa[0][0],
                    section="Body",
                    message="Target style is IEEE [N], but APA-style (Author, Year) in-text citations were detected.",
                )
            )
    else:
        # APA 7th checks (Section 9.44 alphabetical order with >= 2 out-of-order pairs)
        sort_entries = [(item["sort_key"], item["raw_text"][:55].strip()) for item in parsed_refs if item["sort_key"]]
        inversions = [
            sort_entries[i + 1][1]
            for i in range(len(sort_entries) - 1)
            if sort_entries[i][0] > sort_entries[i + 1][0]
        ]
        if len(inversions) >= 2:
            issues.append(
                CitationIssue(
                    id=next_issue_id(),
                    issue_type="style_error",
                    severity="medium",
                    citation_marker="References",
                    section="References",
                    message=f"APA 7th alphabetical order violation: '{inversions[0]}...' appears out of sequence.",
                )
            )

        matched_ref_indices = set()
        seen_apa_orphans: set[Tuple[str, str]] = set()
        for marker, author_norm, yr_label, s_ch, e_ch, is_narrative, alt_acro in in_text_apa:
            expanded_full = acronym_to_full.get(author_norm, "") or (acronym_to_full.get(alt_acro, "") if alt_acro else "")
            found_idx = None
            yr_base = int(yr_label[:4]) if yr_label[:4].isdigit() else None
            for idx, item in enumerate(parsed_refs):
                ref_surname = item["surname"] or ""
                ref_pre = item["pre_date_norm"]
                ref_acronyms = item["group_acronyms"]
                ref_initials = item["group_initials"]
                ref_legal = item["legal_keys"]
                ref_raw_norm = item["raw_text_norm"]
                ref_yr_label = item["year_label"]
                ref_yr_base = item["year"]

                year_ok = (
                    not ref_yr_label
                    or ref_yr_label == yr_label
                    or (len(yr_label) == 4 and len(ref_yr_label) == 4 and ref_yr_label[:4] == yr_label[:4])
                    or (is_narrative and yr_base is not None and ref_yr_base is not None and abs(yr_base - ref_yr_base) <= 1)
                )
                if not year_ok:
                    continue

                author_ok = (
                    author_norm == ref_surname
                    or author_norm in ref_acronyms
                    or author_norm in ref_legal
                    or (alt_acro and (alt_acro in ref_acronyms or alt_acro == ref_surname or alt_acro in ref_initials))
                    or (len(author_norm) >= 2 and author_norm in ref_initials)
                    or (ref_surname and author_norm in ref_surname.split())
                    or ref_raw_norm.startswith(author_norm)
                    or (expanded_full and (expanded_full in ref_pre or ref_pre in expanded_full))
                    or (len(author_norm) >= 2 and bool(re.search(rf"\b{re.escape(author_norm)}\b", ref_raw_norm)))
                )
                if author_ok:
                    found_idx = idx
                    break
            if found_idx is None:
                orphan_key = (author_norm, yr_label)
                if orphan_key not in seen_apa_orphans:
                    seen_apa_orphans.add(orphan_key)
                    issues.append(
                        CitationIssue(
                            id=next_issue_id(),
                            issue_type="orphan_in_text",
                            severity="high",
                            citation_marker=marker,
                            section="Body",
                            message=f"Orphan APA citation {marker} has no matching entry in References.",
                            start_char=s_ch,
                            end_char=e_ch,
                        )
                    )
            else:
                matched_ref_indices.add(found_idx)

        grobid_linked_norm = {normalize_author(g) for g in (grobid_linked_refs or []) if g.strip()}
        for idx, r in enumerate(references):
            if idx not in matched_ref_indices and normalize_author(r.raw_text) not in grobid_linked_norm:
                issues.append(
                    CitationIssue(
                        id=next_issue_id(),
                        issue_type="unused_reference",
                        severity="medium",
                        citation_marker=r.ref_id,
                        section="References",
                        message=f"Unused reference ({r.ref_id}) is never cited in the body.",
                        ref_id=r.ref_id,
                    )
                )

        if in_text_numeric_order:
            issues.append(
                CitationIssue(
                    id=next_issue_id(),
                    issue_type="style_error",
                    severity="medium",
                    citation_marker=f"[{in_text_numeric_order[0]}]",
                    section="Body",
                    message="Target style is APA 7th (Author, Year), but IEEE [N] numeric citations were detected.",
                )
            )

    # Style errors on individual references
    for r in references:
        for err in r.style_errors:
            issues.append(
                CitationIssue(
                    id=next_issue_id(),
                    issue_type="style_error",
                    severity="low",
                    citation_marker=f"[{r.ref_id}]" if r.ref_id.isdigit() else r.ref_id,
                    section="References",
                    message=err,
                    ref_id=r.ref_id,
                )
            )

    return references, issues, compute_citation_health(references, issues)


def compute_citation_health(
    references: List[ReferenceEntry],
    issues: List[CitationIssue],
) -> Optional[float]:
    """Proportional Citation & Style Health: 75% scholarly verification + 25% reference-scaled integrity."""
    scholarly_refs = [r for r in references if r.source_category == "scholarly"]
    non_doi_refs = [
        r for r in references
        if r.source_category in {"non_doi_source", "book_or_chapter", "software_or_dataset"}
    ]
    total_scholarly = len(scholarly_refs)
    verified_scholarly = sum(1 for r in scholarly_refs if r.status == "verified")
    non_doi_sources = len(non_doi_refs)
    total_refs = len(references)

    if total_scholarly == 0 and non_doi_sources == 0:
        return None

    if total_scholarly == 0 and non_doi_sources > 0:
        verification_score = 75.0
    else:
        verification_score = (verified_scholarly / max(1, total_scholarly)) * 75.0

    weighted_penalty = sum(
        2.0 if i.issue_type in {"ghost", "mismatch"} else 0.75
        for i in issues
    )
    integrity_score = max(0.0, 25.0 * (1.0 - (weighted_penalty / max(8.0, total_refs * 0.6))))
    return round(min(100.0, verification_score + integrity_score), 1)


def format_citation_csl(
    doi: str,
    style: Literal["apa", "ieee"] = "ieee",
    db: Optional[CacheDB] = None,
) -> Tuple[str, bool, str]:
    """Return formatted citation from SQLite cache or CrossRef Accept: text/x-bibliography."""
    active_db = db or cache_db
    clean = _clean_doi(doi)
    cached = active_db.get_csl(clean, style)
    if cached is not None and isinstance(cached, dict) and cached.get("formatted"):
        return cached["formatted"], True, cached.get("source", "cache")

    csl_style = "apa" if style == "apa" else "ieee"
    try:
        with httpx.Client(timeout=10.0, follow_redirects=True) as client:
            resp = client.get(
                f"https://api.crossref.org/works/{clean}/transform",
                headers={"Accept": f"text/x-bibliography; style={csl_style}"},
            )
            if resp.status_code == 200 and resp.text.strip():
                formatted = resp.text.strip()
                active_db.set_csl(clean, style, {"formatted": formatted, "source": "crossref"})
                return formatted, False, "crossref"
    except Exception:
        pass

    # Fallback using DOI cache metadata if CrossRef CSL transform is unavailable
    meta = active_db.get_doi(clean)
    if meta and not meta.get("_not_found"):
        authors = ", ".join(meta.get("authors", [])[:3]) or "Unknown Author"
        year = meta.get("year") or "n.d."
        title = meta.get("title") or "Untitled Work"
        if style == "apa":
            formatted = f"{authors} ({year}). {title}. https://doi.org/{clean}"
        else:
            formatted = f'{authors}, "{title}," {year}, doi: {clean}.'
        active_db.set_csl(clean, style, {"formatted": formatted, "source": "local_fallback"})
        return formatted, False, "local_fallback"

    raise ValueError(f"Unable to format DOI '{clean}' (not found in scholarly index or local cache).")
