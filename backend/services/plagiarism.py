from __future__ import annotations

import asyncio
import json
import os
import random
import re
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set, Tuple
from urllib.parse import quote

import httpx
import numpy as np
from bs4 import BeautifulSoup

from models.schemas import ParsedSection, PlagiarismMatch
from services.cache_db import CacheDB, cache_db

SEED_PATH = Path(__file__).resolve().parent.parent / "data" / "offline_seed_abstracts.json"
OPENALEX_MAILTO = "admin@scholartrace.org"

STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "are", "was", "were",
    "have", "has", "been", "into", "using", "used", "based", "which", "their",
    "these", "such", "also", "more", "than", "between", "across", "during",
    "where", "while", "when", "through", "paper", "study", "results", "method",
    "approach", "system", "model", "models", "data", "proposed", "performance",
    "however", "therefore", "moreover", "furthermore", "additionally", "consequently",
    "within", "without", "under", "over", "each", "both", "all", "can",
    "could", "would", "should", "will", "about", "many", "some", "most", "other",
}

_embedder = None
_embedder_failed = False


def _get_embedder():
    global _embedder, _embedder_failed
    if _embedder_failed:
        return None
    if _embedder is not None:
        return _embedder
    try:
        from sentence_transformers import SentenceTransformer

        hf_root = Path(os.getenv("HF_HOME") or (Path.home() / ".cache" / "huggingface"))
        hf_hub = hf_root / "hub"
        for model_name in ("BAAI/bge-base-en-v1.5", "sentence-transformers/all-MiniLM-L6-v2"):
            folder = hf_hub / f"models--{model_name.replace('/', '--')}"
            if folder.exists():
                try:
                    _embedder = SentenceTransformer(model_name, local_files_only=True)
                    return _embedder
                except Exception:
                    pass

        def _load_bge():
            return SentenceTransformer("BAAI/bge-base-en-v1.5")

        pool = ThreadPoolExecutor(max_workers=1)
        try:
            _embedder = pool.submit(_load_bge).result(timeout=25.0)
            return _embedder
        except Exception:
            pass
        finally:
            pool.shutdown(wait=False, cancel_futures=True)

        _embedder_failed = True
        return None
    except Exception:
        _embedder_failed = True
        return None


def reconstruct_openalex_abstract(inverted_index: Optional[Dict[str, List[int]]]) -> str:
    """Rebuild plain text from an OpenAlex abstract_inverted_index by sorting (pos, word) pairs."""
    if not inverted_index or not isinstance(inverted_index, dict):
        return ""
    pairs: List[Tuple[int, str]] = []
    for word, positions in inverted_index.items():
        if not isinstance(positions, list):
            continue
        for pos in positions:
            if isinstance(pos, int):
                pairs.append((pos, word))
    if not pairs:
        return ""
    pairs.sort(key=lambda item: item[0])
    return " ".join(word for _, word in pairs)


def _load_seed_abstracts() -> List[Dict[str, Any]]:
    if not SEED_PATH.exists():
        return []
    try:
        return json.loads(SEED_PATH.read_text(encoding="utf-8"))
    except Exception:
        return []


def _split_sentences(text: str) -> List[str]:
    clean = re.sub(r"\s+", " ", text).strip()
    sents = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9\[])", clean)
    return [s.strip() for s in sents if len(s.strip().split()) >= 5]


def _extract_prose_sentences(sections: List[ParsedSection]) -> List[Tuple[str, str, int, int]]:
    """Extract every substantive prose sentence (>= 6 words) across non-Reference body sections."""
    records: List[Tuple[str, str, int, int]] = []
    seen: Set[str] = set()
    for sec in sections:
        if sec.name.lower() in {"references", "preamble"}:
            continue
        for sent in _split_sentences(sec.masked_text):
            clean = re.sub(r"\[MASKED_(?:EQ|TOKEN|QUOTE)\]", "", sent).strip()
            if len(clean.split()) < 6:
                continue
            key = f"{sec.name}::{clean.lower()}"
            if key in seen:
                continue
            seen.add(key)
            frag = clean[:40]
            rel_idx = sec.text.find(frag) if frag else 0
            if rel_idx < 0:
                rel_idx = 0
            start_char = sec.start_char + rel_idx
            end_char = min(sec.end_char, start_char + len(sent))
            records.append((sec.name, sent, start_char, end_char))
    return records


def _build_sentence_queries(
    sentence_records: List[Tuple[str, str, int, int]],
    max_queries: int = 35,
) -> List[str]:
    """Build distinctive 6-10 word queries from substantive prose sentences (up to 35)."""
    queries: List[str] = []
    seen: Set[str] = set()
    for _, sent, _, _ in sentence_records:
        no_cite = re.sub(r"\[\d+(?:\s*[-,–]\s*\d+)*\]", "", sent)
        no_mask = re.sub(r"\[MASKED_(?:EQ|TOKEN|QUOTE)\]", "", no_cite)
        words = [
            w.lower()
            for w in re.findall(r"\b[a-zA-Z]{3,}\b", no_mask)
            if w.lower() not in STOPWORDS
        ]
        if len(words) < 4:
            continue
        q = " ".join(words[:6])
        if q not in seen:
            seen.add(q)
            queries.append(q)
        if len(queries) >= max_queries:
            break
    return queries


async def _fetch_s2(client: httpx.AsyncClient, sem: asyncio.Semaphore, query: str) -> List[Dict[str, Any]]:
    s2_key = (os.getenv("S2_API_KEY") or "").strip()
    s2_headers = {"x-api-key": s2_key} if s2_key else {}
    async with sem:
        for attempt in range(2):
            try:
                resp = await client.get(
                    "https://api.semanticscholar.org/graph/v1/paper/search",
                    params={
                        "query": query,
                        "limit": 6,
                        "fields": "title,abstract,authors,year,citationCount,externalIds",
                    },
                    headers=s2_headers,
                )
                if resp.status_code == 200:
                    out = []
                    for p in resp.json().get("data", []) or []:
                        abstract = (p.get("abstract") or "").strip()
                        title = (p.get("title") or "").strip()
                        if not title or not abstract:
                            continue
                        ext = p.get("externalIds") or {}
                        arxiv_id = ext.get("ArXiv")
                        doi = ext.get("DOI") or (f"10.48550/arXiv.{arxiv_id}" if arxiv_id else None)
                        out.append({
                            "title": title,
                            "abstract": abstract,
                            "authors": [a.get("name", "") for a in (p.get("authors") or [])[:5] if a.get("name")],
                            "year": p.get("year"),
                            "doi": doi,
                            "arxiv_id": arxiv_id,
                            "oa_url": f"https://arxiv.org/html/{arxiv_id}" if arxiv_id else None,
                            "cited_by_count": int(p.get("citationCount") or 0),
                        })
                    return out
                if resp.status_code in {429, 500, 502, 503, 504}:
                    if attempt >= 1:
                        return []
                    await asyncio.sleep(0.4 * (2 ** attempt))
                else:
                    return []
            except Exception:
                if attempt >= 1:
                    return []
                await asyncio.sleep(0.3 * (2 ** attempt))
    return []


async def _fetch_arxiv(client: httpx.AsyncClient, sem: asyncio.Semaphore, query: str) -> List[Dict[str, Any]]:
    terms = [t for t in query.split() if len(t) >= 3][:4]
    if not terms:
        return []
    arxiv_q = " AND ".join(f"all:{t}" for t in terms)
    async with sem:
        await asyncio.sleep(0.15)
        for attempt in range(4):
            try:
                resp = await client.get(
                    "https://export.arxiv.org/api/query",
                    params={
                        "search_query": arxiv_q,
                        "max_results": 6,
                        "sortBy": "relevance",
                        "sortOrder": "descending",
                    },
                )
                if resp.status_code == 200 and resp.text:
                    root = ET.fromstring(resp.text)
                    ns = {"atom": "http://www.w3.org/2005/Atom"}
                    out = []
                    for entry in root.findall("atom:entry", ns):
                        title_el = entry.find("atom:title", ns)
                        sum_el = entry.find("atom:summary", ns)
                        id_el = entry.find("atom:id", ns)
                        pub_el = entry.find("atom:published", ns)
                        title = re.sub(r"\s+", " ", title_el.text or "").strip() if title_el is not None else ""
                        abstract = re.sub(r"\s+", " ", sum_el.text or "").strip() if sum_el is not None else ""
                        if not title or not abstract:
                            continue
                        doi = None
                        arxiv_id = None
                        if id_el is not None and id_el.text:
                            m_id = re.search(r"arxiv\.org/abs/([^\s/]+)", id_el.text)
                            if m_id:
                                arxiv_id = re.sub(r"v\d+$", "", m_id.group(1))
                                doi = f"10.48550/arXiv.{arxiv_id}"
                        year = None
                        if pub_el is not None and pub_el.text and len(pub_el.text) >= 4:
                            try:
                                year = int(pub_el.text[:4])
                            except ValueError:
                                pass
                        authors = [
                            (a.find("atom:name", ns).text or "").strip()
                            for a in entry.findall("atom:author", ns)[:5]
                            if a.find("atom:name", ns) is not None
                        ]
                        out.append({
                            "title": title,
                            "abstract": abstract,
                            "authors": [a for a in authors if a],
                            "year": year,
                            "doi": doi,
                            "arxiv_id": arxiv_id,
                            "oa_url": f"https://arxiv.org/html/{arxiv_id}" if arxiv_id else None,
                            "cited_by_count": 0,
                        })
                    return out
                if resp.status_code in {429, 500, 502, 503, 504}:
                    if attempt >= 1:
                        return []
                    await asyncio.sleep(0.4 * (2 ** attempt))
                else:
                    return []
            except Exception:
                if attempt >= 1:
                    return []
                await asyncio.sleep(0.3 * (2 ** attempt))
    return []


async def _fetch_openalex(client: httpx.AsyncClient, sem: asyncio.Semaphore, query: str) -> List[Dict[str, Any]]:
    oa_q = " ".join(query.split()[:4])
    oa_params: Dict[str, Any] = {
        "search": oa_q,
        "per-page": 8,
        "mailto": OPENALEX_MAILTO,
        "select": "id,doi,title,publication_year,authorships,abstract_inverted_index,cited_by_count,open_access",
    }
    oa_key = (os.getenv("OPENALEX_API_KEY") or "").strip()
    if oa_key:
        oa_params["api_key"] = oa_key
    async with sem:
        for attempt in range(2):
            try:
                resp = await client.get(
                    "https://api.openalex.org/works",
                    params=oa_params,
                )
                if resp.status_code == 200:
                    out = []
                    for w in resp.json().get("results", []) or []:
                        abstract = reconstruct_openalex_abstract(w.get("abstract_inverted_index"))
                        title = (w.get("title") or "").strip()
                        if not title or not abstract:
                            continue
                        doi_raw = w.get("doi") or ""
                        doi_clean = doi_raw.replace("https://doi.org/", "").strip() if doi_raw else None
                        arxiv_id = None
                        if doi_clean and "arxiv." in doi_clean.lower():
                            m_ax = re.search(r"arXiv\.([^\s/]+)$", doi_clean, re.IGNORECASE)
                            if m_ax:
                                arxiv_id = m_ax.group(1)
                        oa_info = w.get("open_access") or {}
                        oa_url = oa_info.get("oa_url")
                        authors = [
                            a.get("author", {}).get("display_name", "")
                            for a in (w.get("authorships") or [])[:5]
                            if a.get("author", {}).get("display_name")
                        ]
                        out.append({
                            "title": title,
                            "abstract": abstract,
                            "authors": authors,
                            "year": w.get("publication_year"),
                            "doi": doi_clean,
                            "arxiv_id": arxiv_id,
                            "oa_url": (f"https://arxiv.org/html/{arxiv_id}" if arxiv_id else oa_url),
                            "cited_by_count": int(w.get("cited_by_count") or 0),
                        })
                    return out
                if resp.status_code in {429, 500, 502, 503, 504}:
                    if attempt >= 1:
                        return []
                    await asyncio.sleep(0.4 * (2 ** attempt))
                else:
                    return []
            except Exception:
                if attempt >= 1:
                    return []
                await asyncio.sleep(0.3 * (2 ** attempt))
    return []


async def _fetch_crossref(client: httpx.AsyncClient, sem: asyncio.Semaphore, query: str) -> List[Dict[str, Any]]:
    async with sem:
        for attempt in range(4):
            try:
                resp = await client.get(
                    "https://api.crossref.org/works",
                    params={
                        "query": query,
                        "rows": 5,
                        "filter": "has-abstract:true",
                        "mailto": OPENALEX_MAILTO,
                    },
                )
                if resp.status_code == 200:
                    out = []
                    for item in resp.json().get("message", {}).get("items", []) or []:
                        raw_abs = (item.get("abstract") or "").strip()
                        abstract = re.sub(r"<[^>]+>", " ", raw_abs)
                        abstract = re.sub(r"\s+", " ", abstract).strip()
                        titles = item.get("title") or []
                        title = titles[0].strip() if titles else ""
                        if not title or not abstract:
                            continue
                        issued = item.get("issued", {}).get("date-parts", [[None]])
                        year = issued[0][0] if issued and issued[0] else None
                        authors = [
                            f"{a.get('given', '')} {a.get('family', '')}".strip()
                            for a in (item.get("author") or [])[:5]
                        ]
                        out.append({
                            "title": title,
                            "abstract": abstract,
                            "authors": [a for a in authors if a],
                            "year": year,
                            "doi": item.get("DOI"),
                            "cited_by_count": int(item.get("is-referenced-by-count") or 0),
                        })
                    return out
                if resp.status_code in {429, 500, 502, 503, 504}:
                    if attempt >= 1:
                        return []
                    await asyncio.sleep(0.4 * (2 ** attempt))
                else:
                    return []
            except Exception:
                if attempt >= 1:
                    return []
                await asyncio.sleep(0.3 * (2 ** attempt))
    return []


async def _fetch_wikipedia(client: httpx.AsyncClient, sem: asyncio.Semaphore, query: str) -> List[Dict[str, Any]]:
    """Fetch top 2 Wikipedia article extracts for web/encyclopedia plagiarism detection."""
    async with sem:
        try:
            search_resp = await client.get(
                "https://en.wikipedia.org/w/api.php",
                params={
                    "action": "query",
                    "list": "search",
                    "srsearch": query,
                    "srlimit": 2,
                    "format": "json",
                },
            )
            if search_resp.status_code != 200:
                return []
            hits = search_resp.json().get("query", {}).get("search", []) or []
            page_ids = [str(h["pageid"]) for h in hits[:2] if h.get("pageid")]
            if not page_ids:
                return []

            ext_resp = await client.get(
                "https://en.wikipedia.org/w/api.php",
                params={
                    "action": "query",
                    "prop": "extracts",
                    "explaintext": 1,
                    "exchars": 4500,
                    "pageids": "|".join(page_ids),
                    "format": "json",
                },
            )
            if ext_resp.status_code != 200:
                return []
            pages = ext_resp.json().get("query", {}).get("pages", {}) or {}
            out: List[Dict[str, Any]] = []
            for p in pages.values():
                title = (p.get("title") or "").strip()
                extract = re.sub(r"\s+", " ", (p.get("extract") or "")).strip()
                if not title or len(extract.split()) < 15:
                    continue
                wiki_url = f"https://en.wikipedia.org/wiki/{quote(title.replace(' ', '_'))}"
                out.append({
                    "title": f"{title} — Wikipedia",
                    "abstract": extract,
                    "authors": ["Wikipedia Contributors"],
                    "year": None,
                    "doi": None,
                    "url": wiki_url,
                    "cited_by_count": 0,
                })
            return out
        except Exception:
            return []


async def _fetch_fulltext_sentences_async(
    oa_candidates: List[Dict[str, Any]],
    db: CacheDB,
) -> Dict[int, List[str]]:
    """Fetch full-text HTML bodies for top open-access candidate papers and extract sentences."""
    out_map: Dict[int, List[str]] = {}
    if not oa_candidates:
        return out_map

    headers = {"User-Agent": f"ScholarTrace/1.0 (mailto:{OPENALEX_MAILTO})"}
    async with httpx.AsyncClient(timeout=4.5, headers=headers, follow_redirects=True) as client:
        for doc_idx, doc in oa_candidates:
            arxiv_id = doc.get("arxiv_id")
            target_url = f"https://arxiv.org/html/{arxiv_id}" if arxiv_id else doc.get("oa_url")
            if not target_url or target_url.lower().endswith(".pdf"):
                continue

            cache_key = f"fulltext_v1::{target_url}"
            cached_sents = db.get_search(cache_key)
            if cached_sents is not None:
                out_map[doc_idx] = cached_sents
                continue

            try:
                resp = await client.get(target_url)
                if resp.status_code == 200 and "text/html" in resp.headers.get("content-type", ""):
                    soup = BeautifulSoup(resp.text, "html.parser")
                    for tag in soup(["script", "style", "nav", "header", "footer", "figure", "table"]):
                        tag.decompose()
                    paragraphs = [p.get_text(" ", strip=True) for p in soup.find_all("p")]
                    full_prose = "\n".join(p for p in paragraphs if len(p.split()) >= 6)
                    sents = _split_sentences(full_prose)[:250]
                    if sents:
                        db.set_search(cache_key, sents)
                        out_map[doc_idx] = sents
            except Exception:
                continue

    return out_map


async def _multi_source_retrieve_async(
    queries: List[str],
    db: CacheDB,
    progress_callback: Optional[Callable[[int, int], None]] = None,
) -> Tuple[List[Dict[str, Any]], bool]:
    """Retrieve candidate papers deterministically across scholarly sources with SQLite query caching."""
    results_by_idx: List[List[Dict[str, Any]]] = [[] for _ in range(len(queries))]
    uncached_items: List[Tuple[int, str]] = []
    total = len(queries)
    completed = 0

    for idx, q in enumerate(queries):
        norm_q = re.sub(r"\s+", " ", q.strip().lower())
        cached = db.get_search(f"deep_v5::{norm_q}")
        if cached is not None:
            results_by_idx[idx] = cached
            completed += 1
            if progress_callback:
                progress_callback(completed, total)
        else:
            uncached_items.append((idx, norm_q))

    any_network_failure = False
    primary_scholarly_hits = 0
    if uncached_items:
        sem = asyncio.Semaphore(6)
        arxiv_sem = asyncio.Semaphore(3)
        headers = {"User-Agent": f"ScholarTrace/1.0 (mailto:{OPENALEX_MAILTO})"}
        async with httpx.AsyncClient(timeout=httpx.Timeout(connect=3.5, read=4.5, write=4.0, pool=4.0), headers=headers) as client:
            async def _run_one(idx: int, q: str) -> None:
                nonlocal completed, any_network_failure, primary_scholarly_hits
                res_list = await asyncio.gather(
                    _fetch_s2(client, sem, q),
                    _fetch_arxiv(client, arxiv_sem, q),
                    _fetch_openalex(client, sem, q),
                    _fetch_crossref(client, sem, q),
                    _fetch_wikipedia(client, sem, q),
                    return_exceptions=True,
                )
                combined_q: List[Dict[str, Any]] = []
                for src_i, res in enumerate(res_list):
                    if isinstance(res, list):
                        combined_q.extend(res)
                        if src_i < 3:
                            primary_scholarly_hits += len(res)
                    else:
                        any_network_failure = True
                if combined_q:
                    db.set_search(f"deep_v5::{q}", combined_q)
                    results_by_idx[idx] = combined_q
                else:
                    any_network_failure = True
                completed += 1
                if progress_callback:
                    progress_callback(completed, total)

            try:
                await asyncio.wait_for(
                    asyncio.gather(*(_run_one(idx, q) for idx, q in uncached_items)),
                    timeout=10.0,
                )
            except asyncio.TimeoutError:
                any_network_failure = True

    all_candidates: List[Dict[str, Any]] = []
    for chunk in results_by_idx:
        all_candidates.extend(chunk)
    scholarly_unavailable = (len(all_candidates) == 0 or (bool(uncached_items) and primary_scholarly_hits == 0)) and any_network_failure
    return all_candidates, scholarly_unavailable


def _run_async(coro_fn):
    try:
        asyncio.get_running_loop()
        pool = ThreadPoolExecutor(max_workers=1)
        try:
            return pool.submit(lambda: asyncio.run(coro_fn())).result(timeout=75.0)
        finally:
            pool.shutdown(wait=False, cancel_futures=True)
    except RuntimeError:
        return asyncio.run(coro_fn())


def _normalize_tokens(text: str) -> List[str]:
    no_cite = re.sub(r"\[\d+(?:\s*[-,–]\s*\d+)*\]", "", text)
    no_mask = re.sub(r"\[MASKED_(?:EQ|TOKEN|QUOTE)\]", "", no_cite)
    return re.findall(r"[a-z0-9]+", no_mask.lower())


def _threegram_containment(tokens_s: List[str], tokens_c: List[str]) -> float:
    if len(tokens_s) < 3 or len(tokens_c) < 3:
        return 0.0
    grams_s = {tuple(tokens_s[i : i + 3]) for i in range(len(tokens_s) - 2)}
    grams_c = {tuple(tokens_c[i : i + 3]) for i in range(len(tokens_c) - 2)}
    if not grams_s:
        return 0.0
    return float(len(grams_s & grams_c) / max(1, len(grams_s)))


def _longest_contiguous_len(tokens_s: List[str], tokens_c: List[str]) -> int:
    """Return longest contiguous word match length between two token lists."""
    m, n = len(tokens_s), len(tokens_c)
    if m < 8 or n < 8:
        return 0
    dp = [0] * (n + 1)
    best = 0
    for i in range(1, m + 1):
        prev = 0
        for j in range(1, n + 1):
            temp = dp[j]
            if tokens_s[i - 1] == tokens_c[j - 1]:
                dp[j] = prev + 1
                if dp[j] > best:
                    best = dp[j]
            else:
                dp[j] = 0
            prev = temp
    return best


def _longest_contiguous_ratio(tokens_s: List[str], tokens_c: List[str]) -> float:
    """Return longest contiguous word match / len(tokens_s) when >= 8 consecutive words match."""
    best = _longest_contiguous_len(tokens_s, tokens_c)
    if best >= 8:
        return float(best / max(1, len(tokens_s)))
    return 0.0


def _exact_lexical_score(tokens_s: List[str], tokens_c: List[str]) -> float:
    c3 = _threegram_containment(tokens_s, tokens_c)
    contig = _longest_contiguous_ratio(tokens_s, tokens_c)
    return max(c3, contig)


def _sentence_similarity_matrix(
    paper_sents: List[str],
    cand_sents: List[str],
    deadline: Optional[float] = None,
) -> np.ndarray:
    if not paper_sents or not cand_sents:
        return np.zeros((len(paper_sents), len(cand_sents)), dtype=float)
    embedder = _get_embedder() if (deadline is None or time.perf_counter() < deadline - 1.5) else None
    if embedder is not None and len(paper_sents) <= 20 and len(cand_sents) <= 60:
        p_emb = embedder.encode(paper_sents, batch_size=32, normalize_embeddings=True, show_progress_bar=False)
        c_emb = embedder.encode(cand_sents, batch_size=32, normalize_embeddings=True, show_progress_bar=False)
        return np.clip(np.matmul(p_emb, c_emb.T), 0.0, 1.0)

    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.metrics.pairwise import cosine_similarity

    vec = TfidfVectorizer(stop_words="english", ngram_range=(1, 2))
    mat = vec.fit_transform(paper_sents + cand_sents)
    tfidf_sim = np.clip(cosine_similarity(mat[: len(paper_sents)], mat[len(paper_sents) :]), 0.0, 1.0)
    if embedder is not None and len(paper_sents) > 0 and len(cand_sents) > 0 and (deadline is None or time.perf_counter() < deadline - 1.5):
        # Embed evenly spaced paper sentences and top-candidate pool within <= 8s Railway CPU budget
        p_idx = sorted({round(i * (len(paper_sents) - 1) / min(19, len(paper_sents) - 1)) for i in range(min(20, len(paper_sents)))}) if len(paper_sents) > 1 else [0]
        c_idx = sorted({round(i * (len(cand_sents) - 1) / min(59, len(cand_sents) - 1)) for i in range(min(60, len(cand_sents)))}) if len(cand_sents) > 1 else [0]
        p_emb = embedder.encode([paper_sents[i] for i in p_idx], batch_size=32, normalize_embeddings=True, show_progress_bar=False)
        c_emb = embedder.encode([cand_sents[i] for i in c_idx], batch_size=32, normalize_embeddings=True, show_progress_bar=False)
        sub_sim = np.clip(np.matmul(p_emb, c_emb.T), 0.0, 1.0)
        for ii, pi in enumerate(p_idx):
            for jj, cj in enumerate(c_idx):
                if sub_sim[ii, jj] > tfidf_sim[pi, cj]:
                    tfidf_sim[pi, cj] = sub_sim[ii, jj]
    return tfidf_sim


def _match_sentences_against_pool(
    paper_clean_sents: List[str],
    paper_tokens: List[List[str]],
    sentence_records: List[Tuple[str, str, int, int]],
    cand_sent_texts: List[str],
    cand_sent_tokens: List[List[str]],
    cand_sent_doc_idx: List[int],
    corpus: List[Dict[str, Any]],
    deadline: Optional[float] = None,
) -> Tuple[Dict[int, PlagiarismMatch], Dict[int, float]]:
    """Run vectorized sentence-to-sentence matching and return best match per paper sentence + doc scores."""
    sem_matrix = _sentence_similarity_matrix(paper_clean_sents, cand_sent_texts, deadline=deadline)
    matches_by_sent: Dict[int, PlagiarismMatch] = {}
    doc_scores: Dict[int, float] = {}

    for s_idx, (sec_name, raw_sent, start_char, end_char) in enumerate(sentence_records):
        toks_s = paper_tokens[s_idx]
        if len(toks_s) < 5:
            continue

        top_sem_indices = np.argsort(sem_matrix[s_idx])[::-1][:15]
        s_set = set(toks_s)
        candidate_indices = set(int(i) for i in top_sem_indices)
        for c_idx, toks_c in enumerate(cand_sent_tokens):
            if c_idx in candidate_indices:
                continue
            if len(s_set & set(toks_c)) >= 5:
                candidate_indices.add(c_idx)

        qualifying: List[Tuple[float, int, float, float, bool]] = []
        for c_idx in sorted(candidate_indices):
            toks_c = cand_sent_tokens[c_idx]
            contig_len = _longest_contiguous_len(toks_s, toks_c)
            lex = max(_threegram_containment(toks_s, toks_c), contig_len / max(1, len(toks_s)) if contig_len >= 8 else 0.0)
            sem = float(sem_matrix[s_idx, c_idx])
            d_idx = cand_sent_doc_idx[c_idx]
            doc_scores[d_idx] = max(doc_scores.get(d_idx, 0.0), max(lex, sem))

            # Turnitin minimum match rule + high-confidence pure semantic paraphrase gate (>= 0.86)
            is_verbatim = contig_len >= 8
            is_stat_line = bool(re.search(r"\b(?:p\s*[<>=]\s*0?\.\d+|F\(\d+\s*,\s*\d+\)\s*=|SD\s*=)", raw_sent))
            is_paraphrase = (
                (not is_verbatim)
                and (not is_stat_line)
                and len(toks_s) >= 12
                and ((lex >= 0.35 and sem >= 0.82) or sem >= 0.83)
            )
            if is_verbatim or is_paraphrase:
                combined_score = max(lex, sem)
                qualifying.append((combined_score, c_idx, lex, sem, is_verbatim))

        if qualifying:
            max_score = max(item[0] for item in qualifying)
            near_ties = [item for item in qualifying if abs(max_score - item[0]) <= 0.03]
            _, best_cand_idx, best_lex, best_sem, best_is_verb = min(
                near_ties,
                key=lambda item: (
                    -int(corpus[cand_sent_doc_idx[item[1]]].get("cited_by_count") or 0),
                    int(corpus[cand_sent_doc_idx[item[1]]].get("year") or 9999),
                    -round(item[0], 6),
                    (corpus[cand_sent_doc_idx[item[1]]].get("doi") or corpus[cand_sent_doc_idx[item[1]]].get("title") or "").lower(),
                ),
            )
            doc = corpus[cand_sent_doc_idx[best_cand_idx]]
            match_type = "verbatim" if best_is_verb else "paraphrase"
            doi = doc.get("doi")
            url = doc.get("url") or (f"https://doi.org/{doi}" if doi else None)
            matches_by_sent[s_idx] = PlagiarismMatch(
                id=f"plag-{s_idx + 1}",
                section=sec_name,
                span_text=raw_sent,
                start_char=start_char,
                end_char=end_char,
                match_type=match_type,  # type: ignore[arg-type]
                lexical_score=round(best_lex, 3),
                semantic_score=round(best_sem, 3),
                source_title=doc["title"],
                source_authors=doc.get("authors", []),
                source_year=doc.get("year"),
                source_doi=doi,
                source_url=url,
            )

    return matches_by_sent, doc_scores


def detect_plagiarism(
    sections: List[ParsedSection],
    db: Optional[CacheDB] = None,
    use_network: bool = True,
    progress_callback: Optional[Callable[[int, int], None]] = None,
) -> Tuple[List[PlagiarismMatch], Optional[float], bool]:
    """
    Strict live multi-source plagiarism detection (Semantic Scholar + arXiv + OpenAlex + CrossRef + Wikipedia)
    with open-access full-text body expansion and body-prose-only originality denominator.
    """
    plag_t0 = time.perf_counter()
    plag_deadline = plag_t0 + 20.0
    active_db = db or cache_db

    # Body-prose-only denominator: strictly exclude Preamble and References (and masked tokens)
    body_sections = [s for s in sections if s.name.lower() not in {"references", "preamble"}]
    total_body_words = sum(
        len(re.findall(r"\b\w+\b", re.sub(r"\[MASKED_(?:EQ|TOKEN|QUOTE)\]", "", s.masked_text)))
        for s in body_sections
    )
    if total_body_words < 50:
        return [], None, False

    sentence_records = _extract_prose_sentences(sections)
    if not sentence_records:
        return [], 100.0, False

    if total_body_words >= 3000 and len(sentence_records) > 120:
        pick_long = sorted({round(i * (len(sentence_records) - 1) / 119) for i in range(120)})
        sentence_records = [sentence_records[i] for i in pick_long]

    if len(sentence_records) > 45:
        pick_idx = sorted({round(i * (len(sentence_records) - 1) / 44) for i in range(45)})
        eval_records = [sentence_records[i] for i in pick_idx]
    else:
        eval_records = sentence_records

    live_docs: List[Dict[str, Any]] = []
    offline_used = False

    if use_network:
        queries = _build_sentence_queries(eval_records, max_queries=8)
        if queries:
            try:
                live_docs, offline_used = _run_async(
                    lambda: asyncio.wait_for(
                        _multi_source_retrieve_async(queries, active_db, progress_callback),
                        timeout=9.0,
                    )
                )
            except (asyncio.TimeoutError, TimeoutError):
                live_docs, offline_used = [], True

    if live_docs and not offline_used:
        raw_pool = live_docs
    elif live_docs and offline_used:
        raw_pool = live_docs + _load_seed_abstracts()
    else:
        raw_pool = _load_seed_abstracts()
        if use_network:
            offline_used = True

    corpus: List[Dict[str, Any]] = []
    seen_keys: Set[str] = set()
    for doc in raw_pool:
        title = (doc.get("title") or "").strip()
        abstract = (doc.get("abstract") or "").strip()
        if not title or not abstract or len(abstract.split()) < 10:
            continue
        doi_norm = (doc.get("doi") or "").strip().lower()
        key = doi_norm or doc.get("url") or re.sub(r"\s+", " ", title.lower())
        if key in seen_keys:
            continue
        seen_keys.add(key)
        corpus.append(doc)

    if not corpus:
        return [], 100.0, offline_used

    corpus.sort(key=lambda d: ((d.get("doi") or "").lower(), d["title"].lower()))

    cand_sent_texts: List[str] = []
    cand_sent_tokens: List[List[str]] = []
    cand_sent_doc_idx: List[int] = []

    for d_idx, doc in enumerate(corpus):
        for cs in _split_sentences(doc["abstract"]):
            toks = _normalize_tokens(cs)
            if len(toks) < 5:
                continue
            cand_sent_texts.append(cs)
            cand_sent_tokens.append(toks)
            cand_sent_doc_idx.append(d_idx)

    if not cand_sent_texts:
        return [], 100.0, offline_used

    paper_clean_sents = [
        re.sub(r"\[MASKED_(?:EQ|TOKEN|QUOTE)\]", "", rec[1]).strip()
        for rec in sentence_records
    ]
    paper_tokens = [_normalize_tokens(s) for s in paper_clean_sents]

    matches_by_sent, doc_scores = _match_sentences_against_pool(
        paper_clean_sents,
        paper_tokens,
        sentence_records,
        cand_sent_texts,
        cand_sent_tokens,
        cand_sent_doc_idx,
        corpus,
        deadline=plag_deadline,
    )

    # Full-Text Open-Access Body Matching for top 2 highest-matching OA papers (strictly within 10s budget)
    if use_network and (time.perf_counter() - plag_t0) < 10.0:
        oa_ranked = sorted(
            (
                (score, d_idx, corpus[d_idx])
                for d_idx, score in doc_scores.items()
                if corpus[d_idx].get("arxiv_id") or corpus[d_idx].get("oa_url")
            ),
            key=lambda item: (-round(item[0], 6), item[1]),
        )[:2]
        if oa_ranked:
            try:
                ft_map = _run_async(
                    lambda: asyncio.wait_for(
                        _fetch_fulltext_sentences_async(
                            [(d_idx, doc) for _, d_idx, doc in oa_ranked],
                            active_db,
                        ),
                        timeout=6.0,
                    )
                )
            except (asyncio.TimeoutError, TimeoutError):
                ft_map = {}
            ft_texts: List[str] = []
            ft_tokens: List[List[str]] = []
            ft_doc_idx: List[int] = []
            for d_idx, sents in ft_map.items():
                for cs in sents:
                    toks = _normalize_tokens(cs)
                    if len(toks) >= 5:
                        ft_texts.append(cs)
                        ft_tokens.append(toks)
                        ft_doc_idx.append(d_idx)

            if ft_texts:
                unmatched_indices = [
                    i for i in range(len(sentence_records))
                    if i not in matches_by_sent or matches_by_sent[i].match_type != "verbatim"
                ]
                if unmatched_indices:
                    sub_clean = [paper_clean_sents[i] for i in unmatched_indices]
                    sub_toks = [paper_tokens[i] for i in unmatched_indices]
                    sub_recs = [sentence_records[i] for i in unmatched_indices]
                    ft_matches, _ = _match_sentences_against_pool(
                        sub_clean, sub_toks, sub_recs, ft_texts[:150], ft_tokens[:150], ft_doc_idx[:150], corpus, deadline=plag_deadline
                    )
                    for local_i, m in ft_matches.items():
                        orig_i = unmatched_indices[local_i]
                        if orig_i not in matches_by_sent or m.match_type == "verbatim":
                            matches_by_sent[orig_i] = m

    matches = [matches_by_sent[i] for i in sorted(matches_by_sent.keys())]
    for idx, m in enumerate(matches):
        m.id = f"plag-{idx + 1}"

    unique_flagged_words = sum(
        len(re.findall(r"\b\w+\b", re.sub(r"\[MASKED_(?:EQ|TOKEN|QUOTE)\]", "", m.span_text)))
        for m in matches
    )
    similarity_pct = round((unique_flagged_words / max(1, total_body_words)) * 100.0, 1)
    originality_score = round(max(0.0, 100.0 - similarity_pct), 1)
    return matches, originality_score, offline_used
