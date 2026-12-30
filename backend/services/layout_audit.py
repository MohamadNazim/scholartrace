from __future__ import annotations

import re
from typing import Dict, List, Optional, Set, Tuple

import fitz  # PyMuPDF

from models.schemas import LayoutIssueItem, MissingElementItem, ParsedDocument


CORE_SECTION_SPECS: List[Tuple[str, Tuple[str, ...], str]] = [
    ("Introduction", ("introduction",), "warning"),
    ("Literature Review / Related Work", ("related work", "literature review", "background"), "info"),
    ("Methodology / Methods", ("method", "methodology", "materials and methods", "proposed", "approach", "architecture", "system design"), "warning"),
    ("Results / Analysis / Evaluation", ("result", "evaluation", "experiment", "analysis", "observation", "finding"), "warning"),
    ("Discussion / Conclusion", ("discussion", "conclusion", "concluding"), "warning"),
    ("Limitations / Future Work", ("limitation", "future work", "threats to validity"), "info"),
    ("References", ("references", "bibliography"), "warning"),
]

OPTIONAL_STATEMENTS: List[Tuple[str, Tuple[str, ...]]] = [
    ("Acknowledgements", ("acknowledgement", "acknowledgment")),
    ("Funding Statement", ("funding", "supported by", "grant no")),
    ("Data Availability", ("data availability", "code availability", "available at")),
    ("Conflict of Interest", ("conflict of interest", "competing interest", "no conflict")),
]

KNOWN_AMPERSAND_ABBREVS = {"r&d", "at&t", "q&a", "s&p", "b&w", "i&o", "m&a"}

APA_IN_TEXT_RE = re.compile(
    r"\(([A-Z][A-Za-zÀ-ÖØ-öø-ÿ'’\-]+(?:\s+et\s+al\.|\s+(?:&|and)\s+[A-Z][A-Za-zÀ-ÖØ-öø-ÿ'’\-]+)?,\s*(?:19|20)\d{2}[a-z]?)\)"
)
IEEE_BRACKET_RE = re.compile(r"\[([1-9]\d?(?:\s*[-–—,]\s*[1-9]\d?)*)\]")
BARE_BRACKET_SUBJ_RE = re.compile(
    r"(?:^|[.!?]\s+)(\[\d+\]\s+(?:proposed|showed|demonstrated|introduced|presented|argued|found|reported|noted|observed|developed|designed|evaluated|studied)\b[^.!?]{0,60})",
    re.MULTILINE,
)

FIG_CAPTION_RE = re.compile(r"^(?:Figure|Fig\.?)\s+(\d+)\s*[:.\-—]", re.IGNORECASE)
TBL_CAPTION_RE = re.compile(r"^(?:Table|TABLE)\s+(\d+|[IVX]{1,5})\s*[:.\-—]", re.IGNORECASE)
FIG_MENTION_RE = re.compile(r"\b(?:Figure|Fig\.?)\s+(\d+)\b", re.IGNORECASE)
TBL_MENTION_RE = re.compile(r"\b(?:Table|TABLE)\s+(\d+|[IVX]{1,5})\b", re.IGNORECASE)


def _roman_to_int(val: str) -> Optional[int]:
    if val.isdigit():
        return int(val)
    romans = {"I": 1, "V": 5, "X": 10}
    total = 0
    prev = 0
    for ch in reversed(val.upper()):
        cur = romans.get(ch, 0)
        if cur == 0:
            return None
        total += -cur if cur < prev else cur
        prev = cur
    return total


def _extract_page_texts_and_tables(pdf_bytes: Optional[bytes]) -> Tuple[List[str], Dict[int, int], List[Tuple[int, str]]]:
    """Return per-page texts, {page_num: table_count}, and [(page_num, edge_num_token)] for page-number checks."""
    if not pdf_bytes:
        return [], {}, []
    try:
        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    except Exception:
        return [], {}, []

    page_texts: List[str] = []
    table_counts: Dict[int, int] = {}
    edge_nums: List[Tuple[int, str]] = []

    for idx in range(len(doc)):
        page = doc[idx]
        pnum = idx + 1
        page_texts.append(page.get_text("text") or "")
        try:
            tabs = page.find_tables()
            table_counts[pnum] = len(tabs.tables) if tabs and tabs.tables else 0
        except Exception:
            table_counts[pnum] = 0

        h = float(page.rect.height or 792.0)
        try:
            pdict = page.get_text("dict")
            for b in pdict.get("blocks", []):
                for l in b.get("lines", []):
                    bbox = l.get("bbox", (0, 0, 0, 0))
                    if bbox[3] <= h * 0.09 or bbox[1] >= h * 0.91:
                        txt = "".join(s.get("text", "") for s in l.get("spans", [])).strip()
                        if re.fullmatch(r"\d{1,4}", txt):
                            edge_nums.append((pnum, txt))
        except Exception:
            pass

    return page_texts, table_counts, edge_nums


def _check_author_block_present(page1_text: str, preamble_text: str) -> bool:
    sample = page1_text[:1800] if page1_text else preamble_text[:1200]
    if not sample.strip():
        return False
    # Trim at Abstract/Introduction if present on page 1
    m_stop = re.search(r"\b(?:Abstract|1\.?\s+Introduction|I\.?\s+INTRODUCTION)\b", sample, re.IGNORECASE)
    header_zone = sample[: m_stop.start()] if m_stop else sample[:600]
    if "@" in header_zone:
        return True
    if re.search(r"\b(?:University|Institute|Department|College|School of|Laboratory|Faculty|Center for|Inc\.|Corp\.)\b", header_zone, re.IGNORECASE):
        return True
    # Multiple non-title lines with capitalized person-like names or comma-separated authors
    lines = [ln.strip() for ln in header_zone.splitlines() if ln.strip()]
    if len(lines) >= 2:
        tail = " ".join(lines[1:])
        if re.search(r"[A-Z][a-z]+\s+[A-Z][a-z]+", tail) and ("," in tail or "and " in tail.lower() or len(lines) >= 3):
            return True
    return False


def audit_layout(
    parsed: ParsedDocument,
    pdf_bytes: Optional[bytes] = None,
    detected_style: str = "IEEE",
) -> Tuple[List[MissingElementItem], List[LayoutIssueItem], Optional[float]]:
    """
    Universal manuscript completeness, formatting, and layout auditor.
    Works across IEEE, APA 7th, ACM, Springer, ASCE, and arXiv papers.
    """
    raw_text = parsed.raw_text or ""
    if parsed.total_words < 40:
        return [], [], None

    page_texts, table_counts, edge_nums = _extract_page_texts_and_tables(pdf_bytes)
    if not page_texts:
        page_texts = [raw_text]

    missing_elements: List[MissingElementItem] = []
    layout_issues: List[LayoutIssueItem] = []
    issue_seq = 0

    def _add_issue(
        severity: str,
        category: str,
        title: str,
        detail: str,
        fix: str,
        page: Optional[int] = None,
        snippet: Optional[str] = None,
    ) -> None:
        nonlocal issue_seq
        issue_seq += 1
        layout_issues.append(
            LayoutIssueItem(
                id=f"layout-{issue_seq}",
                severity=severity,  # type: ignore[arg-type]
                category=category,
                page=page,
                title=title,
                detail=detail,
                snippet=snippet[:180] if snippet else None,
                fix=fix,
            )
        )

    sec_names_lower = [s.name.lower() for s in parsed.sections]
    preamble_text = next((s.text for s in parsed.sections if s.name.lower() == "preamble"), "")

    # ------------------------------------------------------------------
    # A1. Title & Author/Affiliation Block
    # ------------------------------------------------------------------
    has_authors = _check_author_block_present(page_texts[0], preamble_text)
    if has_authors:
        missing_elements.append(
            MissingElementItem(
                element="Title & Author Block",
                status="present",
                severity="info",
                detail="Title and author/affiliation metadata detected on Page 1.",
            )
        )
    else:
        missing_elements.append(
            MissingElementItem(
                element="Author & Affiliation Block",
                status="missing",
                severity="info",
                detail="Missing author names/affiliations on Page 1 — acceptable for double-blind review, required for camera-ready submission.",
            )
        )

    # ------------------------------------------------------------------
    # A2. Abstract & Keywords / Index Terms
    # ------------------------------------------------------------------
    has_abstract = any("abstract" in s for s in sec_names_lower) or bool(
        re.search(r"(?:^|\n)\s*Abstract\b", raw_text, re.IGNORECASE)
    )
    missing_elements.append(
        MissingElementItem(
            element="Abstract",
            status="present" if has_abstract else "missing",
            severity="info" if has_abstract else "warning",
            detail="Abstract section detected." if has_abstract else "No Abstract section detected.",
        )
    )

    kw_matches = re.findall(r"^\s*(?:Index\s+Terms|Keywords|Key\s+words)\b", "\n".join(page_texts), re.IGNORECASE | re.MULTILINE)
    has_keywords = bool(kw_matches) or bool(re.search(r"\b(?:Index\s+Terms|Keywords)\b", raw_text, re.IGNORECASE))
    missing_elements.append(
        MissingElementItem(
            element="Keywords / Index Terms",
            status="present" if has_keywords else "missing",
            severity="info" if has_keywords else "warning",
            detail="Keywords / Index Terms block detected." if has_keywords else "No Keywords or Index Terms block found.",
        )
    )
    if len(kw_matches) >= 2:
        _add_issue(
            severity="warning",
            category="Duplicate Metadata",
            page=1,
            title="Duplicate Index Terms / Keywords block",
            detail=f"Found {len(kw_matches)} separate Index Terms / Keywords headers in the manuscript.",
            snippet=kw_matches[0].strip(),
            fix="Merge into a single Index Terms / Keywords block immediately following the Abstract.",
        )

    # ------------------------------------------------------------------
    # A3. Core Academic Sections
    # ------------------------------------------------------------------
    for label, keywords, miss_sev in CORE_SECTION_SPECS:
        found = any(any(kw in sn for kw in keywords) for sn in sec_names_lower)
        missing_elements.append(
            MissingElementItem(
                element=label,
                status="present" if found else "missing",
                severity="info" if found else miss_sev,  # type: ignore[arg-type]
                detail=f"{label} section is present." if found else f"Expected {label} section was not detected.",
            )
        )

    # ------------------------------------------------------------------
    # A4 & B2. Figure / Table Captions, Callouts, Ordering & Grid Check
    # ------------------------------------------------------------------
    fig_captions: List[Tuple[int, int, str]] = []
    tbl_captions: List[Tuple[int, int, str]] = []
    body_without_captions_lines: List[str] = []

    for p_idx, ptext in enumerate(page_texts, start=1):
        for raw_ln in ptext.splitlines():
            ln = raw_ln.strip()
            if not ln:
                continue
            mf = FIG_CAPTION_RE.match(ln)
            mt = TBL_CAPTION_RE.match(ln)
            if mf:
                fig_captions.append((int(mf.group(1)), p_idx, ln))
                continue
            if mt:
                tnum = _roman_to_int(mt.group(1))
                if tnum is not None:
                    tbl_captions.append((tnum, p_idx, ln))
                    continue
            body_without_captions_lines.append(ln)

    prose_for_callouts = "\n".join(body_without_captions_lines)
    fig_mentions = {int(m.group(1)) for m in FIG_MENTION_RE.finditer(prose_for_callouts)}
    tbl_mentions: Set[int] = set()
    for m in TBL_MENTION_RE.finditer(prose_for_callouts):
        val = _roman_to_int(m.group(1))
        if val is not None:
            tbl_mentions.add(val)

    fig_cap_nums = {n for n, _, _ in fig_captions}
    tbl_cap_nums = {n for n, _, _ in tbl_captions}

    unref_figs = sorted(fig_cap_nums - fig_mentions)
    unref_tbls = sorted(tbl_cap_nums - tbl_mentions)
    if unref_figs or unref_tbls:
        parts = []
        if unref_figs:
            parts.append("Fig. " + ", ".join(str(n) for n in unref_figs))
        if unref_tbls:
            parts.append("Table " + ", ".join(str(n) for n in unref_tbls))
        missing_elements.append(
            MissingElementItem(
                element="Unreferenced Figures / Tables",
                status="missing",
                severity="warning",
                detail=f"Captioned elements never cited in body prose: {'; '.join(parts)}.",
            )
        )

    missing_fig_caps = sorted(fig_mentions - fig_cap_nums)
    missing_tbl_caps = sorted(tbl_mentions - tbl_cap_nums)
    if missing_fig_caps or missing_tbl_caps:
        parts = []
        if missing_fig_caps:
            parts.append("Figure " + ", ".join(str(n) for n in missing_fig_caps))
        if missing_tbl_caps:
            parts.append("Table " + ", ".join(str(n) for n in missing_tbl_caps))
        missing_elements.append(
            MissingElementItem(
                element="Missing Figure / Table Captions",
                status="missing",
                severity="warning",
                detail=f"Referenced in prose without a matching caption: {'; '.join(parts)}.",
            )
        )

    # Duplicate & out-of-order captions
    def _check_caption_sequence(caps: List[Tuple[int, int, str]], kind: str) -> None:
        seen_caps: Dict[int, int] = {}
        max_seen = 0
        for num, pg, ln in caps:
            if num in seen_caps:
                _add_issue(
                    severity="warning",
                    category="Numbering Integrity",
                    page=pg,
                    title=f"Duplicate {kind} {num} caption",
                    detail=f"{kind} {num} appears on Page {pg} after already appearing on Page {seen_caps[num]}.",
                    snippet=ln,
                    fix=f"Renumber {kind} captions sequentially so each {kind.lower()} has a unique number.",
                )
            else:
                seen_caps[num] = pg
            if num < max_seen:
                _add_issue(
                    severity="warning",
                    category="Numbering Integrity",
                    page=pg,
                    title=f"Out-of-order {kind} {num} (after {kind} {max_seen})",
                    detail=f"{kind} {num} on Page {pg} appears after {kind} {max_seen}.",
                    snippet=ln,
                    fix=f"Reorder {kind.lower()} placements or renumber captions sequentially.",
                )
            if num > max_seen:
                max_seen = num

    _check_caption_sequence(fig_captions, "Figure")
    _check_caption_sequence(tbl_captions, "Table")

    # Collapsed / borderless table check
    if pdf_bytes:
        checked_tbl_pages: Set[int] = set()
        for tnum, pg, ln in tbl_captions:
            if pg in checked_tbl_pages:
                continue
            checked_tbl_pages.add(pg)
            if table_counts.get(pg, 0) == 0:
                _add_issue(
                    severity="warning",
                    category="Table Grid Integrity",
                    page=pg,
                    title=f"Borderless or collapsed table grid (Table {tnum})",
                    detail=f"Table {tnum} caption on Page {pg} has no detectable bordered table structure.",
                    snippet=ln,
                    fix="Ensure the table uses clean cell borders/rules rather than plain-text spacing or broken LaTeX tabulars.",
                )

    # ------------------------------------------------------------------
    # A5. Optional Camera-Ready Statements
    # ------------------------------------------------------------------
    lower_all = raw_text.lower()
    for stmt_name, kws in OPTIONAL_STATEMENTS:
        present = any(kw in sn for sn in sec_names_lower for kw in kws) or any(kw in lower_all for kw in kws)
        missing_elements.append(
            MissingElementItem(
                element=stmt_name,
                status="present" if present else "optional_missing",
                severity="info",
                detail=f"{stmt_name} detected." if present else f"Optional camera-ready statement ({stmt_name}) not found.",
            )
        )

    # ------------------------------------------------------------------
    # B1. Mixed Citation Styles & Bare Bracket Grammar
    # ------------------------------------------------------------------
    prose_body = "\n".join(
        s.text for s in parsed.sections if s.name.lower() not in {"preamble", "references"}
    )
    apa_hits = APA_IN_TEXT_RE.findall(prose_body)
    ieee_hits = IEEE_BRACKET_RE.findall(prose_body)
    is_ieee_bib = detected_style.upper() == "IEEE"

    if is_ieee_bib and apa_hits:
        examples = "; ".join(f"({h})" for h in apa_hits[:5])
        _add_issue(
            severity="critical",
            category="Mixed Citation Styles",
            title="APA author-year citations mixed into IEEE numeric manuscript",
            detail=f"Detected {len(apa_hits)} APA-style parenthetical citation(s) inside an IEEE numeric paper.",
            snippet=examples,
            fix="Convert all (Author, YYYY) citations to numbered IEEE brackets [N] matching the References list.",
        )
    elif not is_ieee_bib and ieee_hits:
        examples = "; ".join(f"[{h}]" for h in ieee_hits[:5])
        _add_issue(
            severity="critical",
            category="Mixed Citation Styles",
            title="IEEE numeric brackets mixed into author-year manuscript",
            detail=f"Detected {len(ieee_hits)} numeric bracket citation(s) inside an {detected_style} paper.",
            snippet=examples,
            fix=f"Replace numeric brackets [N] with {detected_style} (Author, YYYY) citations.",
        )

    bare_subj = BARE_BRACKET_SUBJ_RE.search(prose_body)
    if bare_subj:
        _add_issue(
            severity="warning",
            category="Citation Grammar",
            title="Bare numeric citation used as sentence subject",
            detail="A numbered reference bracket starts a sentence directly before a verb.",
            snippet=bare_subj.group(1).strip(),
            fix="Write 'Author et al. [N] proposed...' instead of '[N] proposed...'.",
        )

    # ------------------------------------------------------------------
    # B3. Crushed Run-In Headings
    # ------------------------------------------------------------------
    crushed_re = re.compile(
        r"^(?:[IVX]{1,4}\.|[1-9]\d?\.)\s+[A-Z][A-Z\s,&:\-]{2,35}\s+(?:[1-9]\d?\.\d{1,2}\s+|[A-Z][a-z]{2,}\s+)"
    )
    for p_idx, ptext in enumerate(page_texts, start=1):
        for raw_ln in ptext.splitlines():
            ln = raw_ln.strip()
            if crushed_re.match(ln) and len(ln.split()) >= 6:
                _add_issue(
                    severity="warning",
                    category="Crushed Headings",
                    page=p_idx,
                    title="Run-in / crushed section heading",
                    detail="A numbered section heading is fused onto the same line as a subsection or body paragraph.",
                    snippet=ln[:140],
                    fix="Insert a line break after the section heading before starting body text or subsection 1.1.",
                )
                break

    # ------------------------------------------------------------------
    # B4. Corrupt / Doubled Page Numbers
    # ------------------------------------------------------------------
    doubled_pages = [
        (pg, tok) for pg, tok in edge_nums
        if len(tok) >= 2 and tok == f"{pg}{pg}"
    ]
    if len(doubled_pages) >= 2:
        sample_seq = ", ".join(f"p.{pg}->'{tok}'" for pg, tok in doubled_pages[:5])
        _add_issue(
            severity="warning",
            category="Page Numbering",
            page=doubled_pages[0][0],
            title="Corrupt / doubled page numbers in header or footer",
            detail=f"Detected doubled page-number digits across {len(doubled_pages)} pages.",
            snippet=sample_seq,
            fix="Remove duplicate page-number fields from the LaTeX/Word running header or footer template.",
        )

    # ------------------------------------------------------------------
    # B5. PDF Export Spacing & Encoding Glitches
    # ------------------------------------------------------------------
    glued_amps: List[str] = []
    for m_amp in re.finditer(r"\b([A-Za-z]{2,}&[A-Za-z]{2,})\b", raw_text):
        tok = m_amp.group(1)
        if tok.lower() not in KNOWN_AMPERSAND_ABBREVS and tok not in glued_amps:
            glued_amps.append(tok)
    if glued_amps:
        _add_issue(
            severity="warning",
            category="Spacing Glitch",
            title="Glued ampersands in author or prose text",
            detail=f"Found {len(glued_amps)} term(s) with missing spaces around '&'.",
            snippet=", ".join(glued_amps[:5]),
            fix="Add spaces around '&' (e.g., 'Author1 & Author2').",
        )

    if "\ufffd" in raw_text:
        _add_issue(
            severity="warning",
            category="Encoding Glitch",
            title="Corrupt Unicode replacement character () detected",
            detail="One or more characters failed font/encoding export and rendered as replacement glyphs.",
            snippet="Contains '\ufffd' replacement character(s)",
            fix="Re-export the PDF with embedded UTF-8 fonts (avoid copy-pasting broken ligatures/apostrophes).",
        )

    # ------------------------------------------------------------------
    # Readiness Score (0-100)
    # ------------------------------------------------------------------
    deduction = 0.0
    for iss in layout_issues:
        if iss.severity == "critical":
            deduction += 14.0
        elif iss.severity == "warning":
            deduction += 6.0
        else:
            deduction += 2.0
    for me in missing_elements:
        if me.status == "missing":
            deduction += 4.5 if me.severity == "warning" else 1.5

    readiness_score = round(max(0.0, min(100.0, 100.0 - deduction)), 1)
    return missing_elements, layout_issues, readiness_score
