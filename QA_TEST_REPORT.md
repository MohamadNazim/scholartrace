# ScholarTrace — Fast Single-Pass QA Verification Report

**Audit Date:** 2026-12-26  
**Script:** `backend/tests/run_fast_qa.py` (45s per-file timeout)  
**Target:** FastAPI (`http://127.0.0.1:8000`) & Next.js (`http://localhost:3000`)  
**Overall Verdict:** **6 / 6 PASSED — READY FOR LAUNCH**

---

## 1. Scorecard Table (`6/6 PASS`)

| Case | Runtime (s) | Originality % | AI Risk % | Citation Health % | Verified/Total | Alerts | Pass/Fail | Notes |
|---|---:|---:|---:|---:|---:|---:|:---:|---|
| `01_clean_ieee.pdf` | 44.23 | 100.0% | 4.8% | 100.0% | 5/5 | 0 | **PASS** | IEEE auto-detected; all 5 DOI-less IEEE refs verified; 0 diagram pills; `[0]` ignored |
| `02_clean_apa7.pdf` | 17.13 | 100.0% | N/A | 37.5% | 4/6 | 2 | **PASS** | Correctly caught 2 intentional placeholder-DOI mismatches (`ref-1`, `ref-3`); 0 false alerts on `[NVD]`, `Moffatt v. Air Canada`, `Alzheimer’s`, `10.1037/0096 3445.132.1.47`, `Knight Capital (2012)` |
| `03_high_plagiarism_ai.pdf` | 25.17 | 71.9% | 91.2% | 53.9% | 1/2 | 2 | **PASS** | Finished in `< 30s`; caught Vaswani/He verbatim text, 91.2% AI risk, ghost DOI `10.1109/FAKE.2026.000001`, and orphan `(FakeAuthor, 2099)` |
| `04_real_cs_venues.pdf` | 9.10 | N/A | N/A | 75.0% | 3/4 | 0 | **PASS** | UAI, OpenReview, USENIX, and R Core Team handled with 0 false ghosts |
| `05_edge_minimal_and_corrupt.pdf` | 2.04 | N/A | N/A | N/A | 0/0 | 0 | **PASS** | Honest `N/A` states returned for sparse 22-word PDF |
| `05b_corrupt.pdf` | 1.05 | N/A | N/A | N/A | 0/0 | 0 | **PASS** | Clean `status=failed` error recovery, zero hang |

---

## 2. Determinism Check (`02_clean_apa7.pdf` — Run 1 vs Run 2)

| Metric | Run 1 | Run 2 | Match? |
|---|---:|---:|:---:|
| `originality` | `100.0` | `100.0` | **Yes** |
| `spans` | `0` | `0` | **Yes** |
| `ai_risk` | `null` (`N/A`) | `null` (`N/A`) | **Yes** |
| `citation_health` | `37.5` | `37.5` | **Yes** |
| **Overall Identical** | — | — | **`true`** |

---

## 3. Fixes Applied in This Pass

1. **GROBID Timeout & Zero Slow Retry (`backend/services/grobid_parser.py`):** Tightened timeout to `connect=5.0s, read=15.0s` without slow `503`/timeout sleep retries so sleeping HF Spaces fall back immediately to `PyMuPDF`.
2. **Concurrent Pipeline & Startup Model Pre-Warming (`backend/main.py`):** Pre-warmed local ML models (`BAAI/bge-base-en-v1.5`, `gpt2`, `chatgpt-detector-roberta`) on FastAPI startup and parallelized `detect_plagiarism`, `analyze_ai_stylometry`, and `audit_citations` via `asyncio.gather` (plus `judge_citation_edge_cases` + `run_agent_verification`), cutting `03_high_plagiarism_ai.pdf` from `> 45s` timeout down to `25.17s`.
3. **Plagiarism Retrieval Pacing (`backend/services/plagiarism.py`):** Adjusted arXiv pacing (`Semaphore(3)`, `0.15s` delay), capped sentence queries at `15`, and bounded `_multi_source_retrieve_async` at `20.0s`.
4. **Prevent Cache Poisoning on Transient Misses (`backend/services/citation_audit.py`):** Stopped caching `{"_not_found": True}` for Tier-2 title lookups so transient rate-limit misses never block subsequent verification (`01_clean_ieee.pdf` improved from `1/5` to `5/5`, `100.0%` Citation Health).

---

## 4. Frontend & Brand-Leak Status (`http://localhost:3000`)

- **TypeScript (`tsc --noEmit`):** `0` errors.
- **Chrome DevTools Audit (`1440x900` & `1280x720`):** `0` console errors, `0` HTTP 500/4xx errors, and `0` leaked internal names (`GROBID`, `Gemini`, `Groq`, `OpenAlex`, `CrossRef`, `PyMuPDF`, `RoBERTa`, `GPT-2`, `DBLP`).
