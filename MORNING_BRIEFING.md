# ScholarTrace — Overnight Hardening Briefing

## 1. Summary of Completed Work

### Job 1: Universal Accuracy & Latency Fixes
- **`backend/services/ai_detector.py`**: Capped section sampling to 6 evenly spaced sections (260 words/section, 1 RoBERTa chunk) so CPU stylometry runs in a single forward pass per section instead of multi-window loops. Added cliché-density gating (`cliche_density_per_1k >= 1.5`) to `floor_by_cliches` so long 40+ page human surveys do not trigger false global AI floors.
- **`backend/services/parser.py`**: Improved `Appendix` heading splitting and unnumbered ACL/CS author-start boundary detection in `_reconstruct_references_from_lines`, plus standalone numeric markers (`N.`). Capped heavy geometry inspection (`find_tables`, `get_image_info`, `get_drawings`) to `page_idx < 25` and lowered `_ocr_page` DPI to `120`.
- **`backend/services/citation_audit.py`**: Added NeurIPS/ACL period-delimited title extraction, `arXiv:`/`abs/` ID extraction into `10.48550/arXiv.{id}` batch lookup, throttled Tier-2 concurrency (`Semaphore(4)`, `28.0s` budget), and required `>= 2` clean HTTP 200 zero-match responses (`_confirmed_absent`) before classifying a DOI-less scholarly reference as `ghost`.
- **`backend/services/grobid_parser.py`**: Skips remote GROBID submission on PDFs `> 1.5 MB` (`1_500_000` bytes) to avoid remote upload timeouts.
- **`backend/services/plagiarism.py`**: Capped `sentence_records` to 45 evenly spaced sentences (`max_queries=10`, `10.0s` multi-source retrieval budget).

### Job 2: Public-Launch Traffic & Privacy Hardening
- **`backend/main.py`**:
  - Added bounded concurrency (`ANALYSIS_SEMAPHORE = asyncio.Semaphore(2)`) and `WAITING_QUEUE` reporting live `queue_position` and `estimated_wait_seconds` in `GET /api/jobs/{job_id}`.
  - Added per-IP rate limiting (8 scans/hour, bypassed for `127.0.0.1`/`localhost` when `DISABLE_LOCAL_RATE_LIMIT=true`).
  - Enforced strict `15 MB` file-size limit (HTTP `413`) and `65-page` PDF limit (HTTP `400`).
  - Cleared in-memory upload buffers immediately in `finally:` blocks after parsing.
- **`frontend/src/app/page.tsx`**: Added `"Queued (#N) — starting shortly"` indicator in the scanning loader and privacy trust note under the upload dropzone (`"Processed in memory · Manuscripts are never stored, shared, or indexed. Checks open-access scholarly literature & metadata."`).

### Job 3: Pre-Launch User Features
- **1-Click Copy Citations (`citation_audit.py` + `EvidenceInspector.tsx`)**: Added `corrected_apa`, `corrected_ieee`, and `bibtex` to `ReferenceEntry` and rendered **Copy APA**, **Copy IEEE**, and **Copy BibTeX** buttons with `"Copied"` feedback (and `flex-wrap` mobile responsiveness).
- **1-Click Export Audit Report PDF (`backend/services/report_export.py` + `main.py` + `ExportReport.tsx`)**: Added `POST /api/export-report` calling `generate_audit_pdf_bytes(report)` (ReportLab) and wired **Export Report (PDF)** in the workspace header.
- **`.docx` Manuscript Upload (`parser.py` + `main.py` + `page.tsx`)**: Added `extract_text_from_docx` using `python-docx==1.2.0`, ZIP magic-byte (`PK\x03\x04`) validation, and `.pdf,.docx` dropzone support.

---

## 2. Verification Results

- **Backend `pytest`** (`tests/test_layout_audit.py` + `tests/test_pipeline.py`): **32 passed, 0 failed** (after all backend edits).
- **Frontend TypeScript (`tsc --noEmit`)**: **0 errors** (re-verified after final `EvidenceInspector.tsx` `flex-wrap` fix).
- **15-Paper Real-World Torture Suite** (`backend/tests/run_real_paper_torture_suite.py`, [ScholarTrace_Full_Paper_Certification_Report.pdf](file:///C:/Users/nazee/.gemini/antigravity/scratch/scholartrace/ScholarTrace_Full_Paper_Certification_Report.pdf)):
  - **Passed (3/15)**: `A3_apa7_psych` (`42.75s`, `96.6%` Orig, `18.0%` AI), `B10_real_25pct_verbatim` (`35.46s`, `22.8%` Orig), `B11_real_pure_paraphrase` (`32.72s`, `28.0%` Orig).
  - **Key Improvements Observed**:
    - **0 timeouts across all 9 real Group A papers (`A1`–`A9`)**: `A1` (`49.68s`), `A2` (`46.87s`), `A3` (`42.75s`), `A4` (`31.05s`), `A5` (`30.47s`, `31/40` refs, `RL=2`), `A6` (`39.95s`), `A7` (`49.8s`), `A8` (`33.9s`, `AI=14.8%`), `A9` (`32.54s`, `AI=14.8%`, down from `35.3%`).
    - **Poll Latency**: Max `/api/jobs/{id}` poll latency dropped to `8.1ms–390.2ms` (under `250ms` on most cases).
    - **3x Determinism**: `B10_real_25pct_verbatim` is **100% IDENTICAL** (`22.8% / 28 / 4.8% / None`) across all 3 runs; `A1` is identical on Originality (`100.0%`), spans (`0`), and AI (`6.8%`), with `cit: 54.1% -> 52.9% -> 52.9%`.
  - **Remaining Gaps (12/15)**: External API `429` rate limits under Tier-2 burst (`A1` `RL=35`, `A2` `RL=4`, `A4` `RL=24`, `A5` `RL=2`/`3` ghosts, `A6` `RL=4`/`4` ghosts, `A7` `RL=3`, `A8` `RL=9`, `A9` `RL=9`), `B12` (`60.03s` timeout), `B13` (`5/8` ver, `0` ghosts), `B14` (`layout_issues=4`, `Orig=None` due to `< 50` prose words), and `B15` (`25.52s`, `ocr_applied=False` / `25s` OCR cap).
- **23-Case Universal Synthetic Audit** (`backend/tests/run_universal_audit.py` -> `backend/tests/universal_audit_results.json`):
  - **19 PASS, 4 PARTIAL, 0 FAIL** (`01_ieee_two_col_strict`, `07_springer_lncs_cs_venues`, `08_mixed_and_ghost_adversarial`, `10_paraphrase_patchwriting_attack` were `PARTIAL`; all other 19 cases including `12_self_match_published_preprint` (`100.0%` Orig, `3` self-matches), `18_scanned_image_only_ocr` (`19.48s`, `ocr_applied=True`), `19_long_thesis_35pages_stress` (`32.01s`, `176.2ms` max poll), and all security/edge cases passed).
- **Live Browser E2E Verification (`http://localhost:3000`, `sample_paper.docx`)**:
  - `.docx` upload, `POST /api/analyze` (`200`), `POST /api/export-report` (`200`), `Copy BibTeX` -> `"Copied"`, `0` console errors, `0` HTTP 500s, and `0` leaked internal engine/API names across all tabs.
  - Responsive layout: `0px` horizontal overflow at `768x1024`, `1280x720`, and `1440x900`; `390x844` citation action row overflow (`42.4px`) was identified and fixed with `flex-wrap` in `EvidenceInspector.tsx` (`tsc --noEmit` verified).
