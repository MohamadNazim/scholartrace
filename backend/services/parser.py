from __future__ import annotations

import io
import re
import unicodedata
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

import fitz  # PyMuPDF
import numpy as np
from PIL import Image

from models.schemas import (
    DocumentElement,
    ElementType,
    MaskingItem,
    MaskingStats,
    ParsedDocument,
    ParsedSection,
    StructureSummary,
)

CANONICAL_SECTIONS = [
    ("Abstract", re.compile(r"^\s*(?:[IVX0-9.]+\s*)?abstract\b[:\s\-]*$", re.IGNORECASE)),
    ("Introduction", re.compile(r"^\s*(?:[IVX0-9.]+\s*)?introduction\b[:\s\-]*$", re.IGNORECASE)),
    ("Background", re.compile(r"^\s*(?:[IVX0-9.]+\s*)?background\b[:\s\-]*$", re.IGNORECASE)),
    ("Related Work", re.compile(r"^\s*(?:[IVX0-9.]+\s*)?related\s+work\b[:\s\-]*$", re.IGNORECASE)),
    ("Literature Review", re.compile(r"^\s*(?:[IVX0-9.]+\s*)?literature\s+review\b[:\s\-]*$", re.IGNORECASE)),
    ("Materials and Methods", re.compile(r"^\s*(?:[IVX0-9.]+\s*)?materials\s+and\s+methods\b[:\s\-]*$", re.IGNORECASE)),
    ("Methodology", re.compile(r"^\s*(?:[IVX0-9.]+\s*)?(?:methodology|proposed\s+(?:method|approach|system|framework)|system\s+architecture)\b[:\s\-]*$", re.IGNORECASE)),
    ("Methods", re.compile(r"^\s*(?:[IVX0-9.]+\s*)?methods?\b[:\s\-]*$", re.IGNORECASE)),
    ("Experiments", re.compile(r"^\s*(?:[IVX0-9.]+\s*)?(?:experiments|experimental\s+(?:results|setup)|evaluation)\b[:\s\-]*$", re.IGNORECASE)),
    ("Results", re.compile(r"^\s*(?:[IVX0-9.]+\s*)?results(?:\s+and\s+discussion)?\b[:\s\-]*$", re.IGNORECASE)),
    ("Discussion", re.compile(r"^\s*(?:[IVX0-9.]+\s*)?discussion\b[:\s\-]*$", re.IGNORECASE)),
    ("Limitations", re.compile(r"^\s*(?:[IVX0-9.]+\s*)?limitations\b[:\s\-]*$", re.IGNORECASE)),
    ("Future Work", re.compile(r"^\s*(?:[IVX0-9.]+\s*)?future\s+work\b[:\s\-]*$", re.IGNORECASE)),
    ("Conclusions", re.compile(r"^\s*(?:[IVX0-9.]+\s*)?(?:conclusions?|concluding\s+remarks)\b[:\s\-]*$", re.IGNORECASE)),
    ("Acknowledgements", re.compile(r"^\s*(?:[IVX0-9.]+\s*)?acknowledg(?:e)?ments?\b[:\s\-]*$", re.IGNORECASE)),
    ("Data Availability Statement", re.compile(r"^\s*(?:[IVX0-9.]+\s*)?data\s+availability(?:\s+statement)?\b[:\s\-]*$", re.IGNORECASE)),
    ("Funding", re.compile(r"^\s*(?:[IVX0-9.]+\s*)?funding\b[:\s\-]*$", re.IGNORECASE)),
    ("References", re.compile(r"^\s*(?:[IVX0-9.]+\s*)?(?:references|bibliography|works\s+cited|references\s+cited|literature\s+cited)\b[:\s\-]*$", re.IGNORECASE)),
    ("Tables", re.compile(r"^\s*(?:[IVX0-9.]+\s*)?(?:list\s+of\s+)?tables\b[:\s\-]*$", re.IGNORECASE)),
    ("Figures", re.compile(r"^\s*(?:[IVX0-9.]+\s*)?(?:list\s+of\s+)?figures\b[:\s\-]*$", re.IGNORECASE)),
    ("Appendix", re.compile(r"^\s*(?:[IVX0-9.]+\s*)?(?:appendix|supplemental\s+material)(?:\s+[A-Z0-9]+)?(?:\s*[:.\-—–]\s*.+|\s+[A-Z].*)?$", re.IGNORECASE)),
]

NUMBERED_HEADING_RE = re.compile(
    r"^(?:([IVX]{1,4})\.|([1-9]\d?)(?:\.\d{1,2})?\.?)\s+([A-Z].+)$"
)

MEASUREMENT_UNIT_RE = re.compile(
    r"^\s*(?:[1-9]\d?(?:\.\d+)?)\s*(?:MPa|GPa|Hz|kHz|MHz|GHz|ms|mm|cm|km|kg|mg|%|°C|V|mA|kV|W|kW)\b",
    re.IGNORECASE,
)

TRAILING_STOPWORDS = {
    "of", "the", "a", "an", "in", "on", "at", "to", "for", "with", "by", "from", "and", "or", "as",
}

BARE_SYMBOL_OR_ACRONYM_RE = re.compile(
    r"^(?:[A-Z]{1,4}\d{0,2}|[A-Za-z]\s+[A-Za-z]|\d+\-Lead)$"
)

PAGE_NUM_RE = re.compile(r"^\s*(?:\d{1,4}|Page\s+\d+(?:\s+of\s+\d+)?)\s*$", re.IGNORECASE)

DATASET_BENCHMARK_TOKENS = [
    "ImageNet", "CIFAR-10", "CIFAR-100", "MNIST", "Fashion-MNIST",
    "GLUE", "SuperGLUE", "SQuAD", "MS-COCO", "COCO", "MIMIC-III", "MIMIC-IV",
    "CICIDS2017", "UNSW-NB15", "Bot-IoT", "BLEU", "ROUGE-L", "ROUGE",
    "AUROC", "F1-score", "PyTorch", "TensorFlow", "AdamW", "ResNet-50",
    "BERT-base", "GPT-2", "ViT-B/16", "FEMNIST", "Shakespeare",
]

MATH_SYMBOLS = set("=∑∫√≤≥∈∀∃∇∂θλαβσ×÷±≈≠→^−²³")

_ocr_engine = None
_ocr_failed = False


@dataclass
class _PdfLine:
    page_idx: int
    x0: float
    y0: float
    x1: float
    y1: float
    text: str
    is_bold: bool
    is_centered: bool
    font_size: float = 10.0
    in_diagram_cluster: bool = False
    element_type: ElementType = "PROSE"


TABLE_CAPTION_RE = re.compile(r"^\s*(?:Table|TABLE)\s+(?:\d+|[IVX]+)\b[:.]?")
FIGURE_CAPTION_RE = re.compile(r"^\s*(?:Figure|Fig\.?)\s+(?:\d+|[IVX]+)\b[:.]?")
SUBHEADING_RE = re.compile(
    r"^\s*(?:Case\s+\d+\s*:\s*\S.+|\d+\.\d+(?:\.\d+)?\s+[A-Z]\S.+)"
)


def _is_subheading_line(line: _PdfLine, body_median_fs: float) -> bool:
    stripped = line.text.strip()
    if not stripped or len(stripped) > 110 or len(stripped.split()) > 15:
        return False
    if SUBHEADING_RE.match(stripped):
        return True
    if (line.is_bold or line.font_size >= body_median_fs + 0.8) and not stripped.endswith((".", ",", ";")) and len(stripped.split()) <= 10:
        if re.match(r"^[A-Z]", stripped):
            return True
    return False


def _clean_unicode_hygiene(text: str) -> str:
    """Normalize Unicode ligatures (NFKC), repair broken fi/fl/ti glyphs, and strip tofu/control chars."""
    normalized = unicodedata.normalize("NFKC", text)
    # Explicit ligature & broken glyph cleanup
    for src, dst in (
        ("\ufb00", "ff"),
        ("\ufb01", "fi"),
        ("\ufb02", "fl"),
        ("\ufb03", "ffi"),
        ("\ufb04", "ffl"),
        ("\ufb05", "ft"),
        ("\ufb06", "st"),
        ("\u200b", ""),
        ("\ufeff", ""),
    ):
        normalized = normalized.replace(src, dst)
    # Strip replacement char \ufffd and ASCII control chars (keep \n and \t)
    cleaned = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ufffd]", "", normalized)
    return cleaned


def _get_ocr_engine():
    global _ocr_engine, _ocr_failed
    if _ocr_failed:
        return None
    if _ocr_engine is not None:
        return _ocr_engine
    try:
        from rapidocr_onnxruntime import RapidOCR

        _ocr_engine = RapidOCR()
        return _ocr_engine
    except Exception:
        _ocr_failed = True
        return None


def _ocr_page(page: fitz.Page, timeout_s: float = 12.0) -> str:
    engine = _get_ocr_engine()
    if engine is None:
        return ""
    from concurrent.futures import ThreadPoolExecutor

    def _run():
        pix = page.get_pixmap(dpi=100, colorspace=fitz.csGRAY)
        img = Image.open(io.BytesIO(pix.tobytes("png"))).convert("L")
        if img.width > 1000:
            new_h = max(1, int(img.height * (1000.0 / img.width)))
            img = img.resize((1000, new_h), Image.Resampling.LANCZOS)
        result, _ = engine(np.array(img))
        if not result:
            return ""
        lines = [_clean_unicode_hygiene(str(item[1]).strip()) for item in result if len(item) >= 2 and str(item[1]).strip()]
        return "\n".join(lines)

    pool = ThreadPoolExecutor(max_workers=1)
    try:
        return pool.submit(_run).result(timeout=max(2.0, timeout_s))
    except Exception:
        return ""
    finally:
        pool.shutdown(wait=False, cancel_futures=True)


def _is_code_line(text: str) -> bool:
    t = text.strip()
    if not t:
        return False
    if re.match(r"^(?:def\s+\w+\s*\(|class\s+\w+|for\s+.+\s+in\s+|while\s+.+:|if\s+.+:|elif\s+.+:|else:|return\b|import\s+\w+|from\s+\w+\s+import\b)", t):
        return True
    if re.search(r"[{};]\s*$", t) and ("(" in t or "=" in t or "[" in t):
        return True
    return False


def _is_tabular_data_line(text: str) -> bool:
    t = text.strip()
    if not t:
        return False
    words = t.split()
    if len(words) > 16:
        return False
    num_tokens = len(re.findall(r"\b\d+(?:\.\d+)?%?\b|[±×·]", t))
    return num_tokens >= 2 and not re.search(r"[a-z]{4,}\s+[a-z]{4,}\s+[a-z]{4,}\.\s*$", t)


def _is_math_dense_line(line: str) -> bool:
    stripped = line.strip()
    if len(stripped) < 4:
        return False
    if any(tok in stripped for tok in (r"\frac", r"\sum", r"\mathcal", r"\mathbb", r"\theta", r"\nabla", "F(x", "R²")):
        return True
    symbol_hits = sum(1 for ch in stripped if ch in MATH_SYMBOLS)
    if symbol_hits >= 2 and len(stripped) < 160:
        return True
    if ("=" in stripped or "×" in stripped or "−" in stripped or "θ" in stripped) and len(stripped) < 120:
        if any(ch in stripped for ch in ("=", "×", "−", "θ", "R²")):
            return True
    if "=" in stripped and re.search(r"\(\d+\)\s*$", stripped):
        return True
    return False


def _repair_url_doi_wraps(text: str) -> str:
    """Repair soft line-wrap spaces inside URLs and DOIs and strip trailing page numbers."""
    fixed = re.sub(r"(https?://\S*-)\s+([a-zA-Z0-9._~:/?#\[\]@!$&'()*+,;=%-]+)", r"\1\2", text)
    fixed = re.sub(r"(https?://\S*/)\s+([a-zA-Z0-9._~:/?#\[\]@!$&'()*+,;=%-]+)", r"\1\2", fixed)
    fixed = re.sub(r"(10\.\d{4,9}/\S*-)\s+([a-zA-Z0-9._;()/:%-]+)", r"\1\2", fixed)
    fixed = re.sub(r"(10\.\d{4,9}/)\s+([a-zA-Z0-9._;()/:%-]+)", r"\1\2", fixed)
    fixed = re.sub(r"((?:https?://|10\.\d{4,9}/)\S+)\s+\d{1,4}\s*$", r"\1", fixed)
    return fixed


def _passes_heading_hygiene(stripped: str, line: _PdfLine) -> bool:
    """Reject non-heading lines: >12 words, >95 chars, punctuation/hyphen endings, keywords, symbols, diagram clusters."""
    if not stripped or len(stripped) > 95 or len(stripped.split()) > 12:
        return False
    if line.in_diagram_cluster:
        return False
    if re.match(r"^(?:index\s+terms|keywords?)\b", stripped, re.IGNORECASE):
        return False
    if stripped.startswith("(") or stripped.endswith((",", ";", "/", ".", "-")):
        return False
    if len(stripped) <= 3 or BARE_SYMBOL_OR_ACRONYM_RE.match(stripped):
        return False
    if MEASUREMENT_UNIT_RE.match(stripped):
        return False
    last_word = re.findall(r"[A-Za-z]+", stripped.lower())
    if last_word and last_word[-1] in TRAILING_STOPWORDS:
        return False
    return True


def _normalize_small_caps(text: str) -> str:
    """Collapse IEEE small-caps spacing artifacts like 'I. I NTRODUCTION' -> 'I. INTRODUCTION'."""
    return re.sub(r"\b([A-Z])\s+([A-Z]{2,})\b", r"\1\2", text)


def _is_heading_line(
    line: _PdfLine,
    body_median_fs: float,
    col_left_margins: List[float],
    allow_loose_bold: bool = True,
) -> Optional[str]:
    """
    Universal section heading detector:
    (a) Canonical academic keywords
    (b) Valid numbered headings (<= 25, not measurement units, footnote-safe)
    (c) Standalone bold / larger-font heading (disabled when manuscript uses numbered sections)
    """
    stripped = _normalize_small_caps(line.text.strip())
    if not _passes_heading_hygiene(stripped, line):
        return None

    # (a) Canonical academic headings
    for name, pattern in CANONICAL_SECTIONS:
        if pattern.match(stripped):
            return name

    # (b) Valid numbered headings (Roman I-IV or Arabic <= 25)
    m_num = NUMBERED_HEADING_RE.match(stripped)
    if m_num:
        arabic_str = m_num.group(2)
        if arabic_str and int(arabic_str) > 25:
            return None
        # Reject numbered body list items, arrow steps, colon definitions, or sentence-ended items
        if len(stripped.split()) > 8 or stripped.endswith(".") or "→" in stripped or re.search(r":\s+\S", stripped):
            return None
        # Require heading typography or canonical heading match
        body_text = NUMBERED_HEADING_RE.sub("", stripped).strip()
        is_canonical = body_text.lower() in CANONICAL_SECTIONS
        has_heading_typo = line.is_bold or line.font_size >= body_median_fs + 0.5 or stripped.isupper()
        if not (is_canonical or has_heading_typo):
            return None
        return stripped.title() if stripped.isupper() else stripped

    if not allow_loose_bold:
        return None

    # (c) Standalone bold or larger-font heading aligned to column left margin or centered
    near_left_margin = any(abs(line.x0 - m) <= 16.0 for m in col_left_margins)
    if (line.is_bold and (line.is_centered or near_left_margin)) or (
        line.font_size >= body_median_fs + 1.0 and (line.is_centered or near_left_margin)
    ):
        # Must start with uppercase letter and have at least one alphabetic word of len >= 3
        if re.match(r"^[A-Z]", stripped) and any(len(w) >= 3 for w in re.findall(r"[A-Za-z]+", stripped)):
            return stripped.title() if stripped.isupper() else stripped

    return None


def _append_ref_line(entries: List[str], txt: str) -> None:
    """Append continuation line to current reference entry, dehyphenating wrapped words (except URLs/DOIs)."""
    if not entries:
        entries.append(txt)
        return
    prev = entries[-1]
    last_tok = prev.rsplit(None, 1)[-1] if prev else ""
    is_url_or_doi = bool(re.match(r"^(?:https?://|doi:|10\.\d{4,9}/)", last_tok, re.IGNORECASE))
    if not is_url_or_doi and re.search(r"[a-zA-Z]-$", prev) and re.match(r"^[a-z]", txt):
        entries[-1] = f"{prev[:-1]}{txt}"
    else:
        entries[-1] = f"{prev} {txt}"


def _reconstruct_references_from_lines(ref_lines: List[_PdfLine]) -> str:
    """
    Adaptive reference entry reconstructor:
    - Computes base_x strictly from lines inside the References section (per column if 2-col).
    - Uses hanging-indent splitting ONLY if >= 25% of lines show an indent (>= base_x + 10).
    - Otherwise falls back to [N]/N. numeric markers or blank-line/gap + author-year entry starts.
    """
    if not ref_lines:
        return ""

    # Normalize non-breaking spaces and soft hyphens before reconstructing references
    for ln in ref_lines:
        ln.text = ln.text.replace("\u00a0", " ").replace("\u00ad", "")

    # Merge same-visual-line fragments (e.g. justified words on the same y0) before x0 analysis
    merged_lines: List[_PdfLine] = []
    for ln in ref_lines:
        t = ln.text.strip()
        if not t:
            continue
        if (
            merged_lines
            and merged_lines[-1].page_idx == ln.page_idx
            and abs(merged_lines[-1].y0 - ln.y0) <= 3.0
            and ln.x0 >= merged_lines[-1].x0
        ):
            merged_lines[-1].x1 = max(merged_lines[-1].x1, ln.x1)
            merged_lines[-1].y1 = max(merged_lines[-1].y1, ln.y1)
            merged_lines[-1].text = f"{merged_lines[-1].text.strip()} {t}"
        else:
            merged_lines.append(ln)
    ref_lines = merged_lines
    if not ref_lines:
        return ""

    # Compute column-aware base_x strictly from merged ref_lines
    xs = [ln.x0 for ln in ref_lines]
    spread = max(xs) - min(xs)
    if spread > 150.0:
        mid_x = min(xs) + spread * 0.5
        left_xs = [ln.x0 for ln in ref_lines if ln.x0 < mid_x]
        right_xs = [ln.x0 for ln in ref_lines if ln.x0 >= mid_x]
        left_base = float(np.percentile(left_xs, 10)) if left_xs else min(xs)
        right_base = float(np.percentile(right_xs, 10)) if right_xs else min(xs)
        def _base_for(ln: _PdfLine) -> float:
            return left_base if ln.x0 < mid_x else right_base
    else:
        single_base = float(np.percentile(xs, 10))
        def _base_for(ln: _PdfLine) -> float:
            return single_base

    # Use 4.0 pt tolerance for subtle indents (e.g. 6.0pt Frontiers first-line indents)
    indented_count = sum(1 for ln in ref_lines if ln.x0 >= _base_for(ln) + 4.0)
    is_bimodal_indent = len(ref_lines) >= 2 and (indented_count / len(ref_lines)) >= 0.15

    # Only treat 1..300 or LaTeX alpha-style [AuthorYear] as bibliography markers
    def _is_seq_num_marker(t: str) -> bool:
        if re.match(r"^\[[A-Za-z][A-Za-z0-9+\-]{1,15}\]\s+", t):
            return True
        m = re.match(r"^(?:\[(\d+)\]|(\d+)\.)(?:\s+|$)", t)
        if not m:
            return False
        num = int(m.group(1) or m.group(2))
        return 1 <= num <= 300

    has_numeric = any(_is_seq_num_marker(ln.text.strip()) for ln in ref_lines)
    apa_start_re = re.compile(
        r"^(?:[A-Z]\.(?:\s*[A-Z]\.)*\s+[A-Z\u00C0-\u024F][A-Za-z\u00C0-\u024F'’\-]+|[A-Z\u00C0-\u024F][A-Za-z\u00C0-\u024F'’\-]+,\s+[A-Z\u00C0-\u024F][A-Za-z\u00C0-\u024F.,\- ]{0,35}|[^(\n]{2,100}\.\s*\(\d{4}[a-z]?(?:,\s*[^)]+)?\)|[A-Z\u00C0-\u024F][A-Za-z\u00C0-\u024F'’\-\.]+(?:\s+[A-Z\u00C0-\u024F][A-Za-z\u00C0-\u024F'’\-\.]+){0,3}(?:,\s+[A-Z]|\.\s+(?:19|20)\d{2}[a-z]?\.))"
    )

    # Distinguish first-line indent (Frontiers/Springer: indented lines start entries) vs hanging indent (APA: base lines start entries)
    base_starts = sum(1 for ln in ref_lines if ln.x0 <= _base_for(ln) + 3.5 and apa_start_re.match(ln.text.strip()))
    indent_starts = sum(1 for ln in ref_lines if ln.x0 >= _base_for(ln) + 4.0 and apa_start_re.match(ln.text.strip()))
    is_first_line_indent = is_bimodal_indent and indent_starts > base_starts
    is_bimodal_hanging = is_bimodal_indent and not is_first_line_indent

    entries: List[str] = []
    prev_y1: Optional[float] = None
    prev_y0: Optional[float] = None
    prev_page: Optional[int] = None

    for ln in ref_lines:
        txt = ln.text.strip()
        if not txt:
            continue
        gap = (ln.y0 - prev_y1) if (prev_y1 is not None and prev_page == ln.page_idx) else 0.0
        same_visual_line = bool(prev_y0 is not None and prev_page == ln.page_idx and abs(ln.y0 - prev_y0) <= 3.0)
        line_h = max(8.0, ln.y1 - ln.y0)

        if is_first_line_indent:
            col_base = _base_for(ln)
            if not entries or (ln.x0 >= col_base + 4.0 and apa_start_re.match(txt)):
                entries.append(txt)
            else:
                _append_ref_line(entries, txt)
        elif is_bimodal_hanging:
            col_base = _base_for(ln)
            if not entries or (not same_visual_line and ln.x0 <= col_base + 5.5):
                entries.append(txt)
            else:
                _append_ref_line(entries, txt)
        elif has_numeric:
            if _is_seq_num_marker(txt):
                entries.append(txt)
            else:
                _append_ref_line(entries, txt)
        else:
            # Fallback: blank-line/vertical gap OR author-start after terminal bibliography boundary
            prev_ended_entry = bool(
                entries
                and len(entries[-1].strip()) >= 40
                and re.search(
                    r"(?:\.|(?:19|20)\d{2}[a-z]?\.?|pp\.\s*\d+(?:\s*[-–]\s*\d+)?\.?|https?://\S+|10\.\d{4,9}/\S+)$",
                    entries[-1].strip(),
                )
            )
            if not entries or gap > max(5.0, line_h * 0.45) or (apa_start_re.match(txt) and prev_ended_entry):
                entries.append(txt)
            else:
                _append_ref_line(entries, txt)

        prev_y1 = ln.y1
        prev_y0 = ln.y0
        prev_page = ln.page_idx

    repaired = [_repair_url_doi_wraps(re.sub(r"\s+", " ", e).strip()) for e in entries]
    return "\n".join(repaired)


def extract_text_from_pdf(
    pdf_bytes: bytes,
) -> Tuple[str, int, float, bool, bool, bool, str, Optional[List[Tuple[str, str]]], List[Tuple[ElementType, str, str]], int, int]:
    """
    Extract text from PDF using get_text('dict') with:
    - Rotated vertical margin text removal (abs(dir[1]) > 0.5)
    - Unicode ligature & tofu cleanup
    - Running header/footer & page-number stripping (top/bottom 8%)
    - 2-column reading-order sorting
    - Automatic RapidOCR fallback
    - Strict universal section splitting (Preamble preserved until Abstract/Introduction)
    - Hanging-indent reference reconstruction
    """
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    page_count = max(1, len(doc))
    two_column_detected = False
    ocr_applied = False
    first_title = "Untitled Manuscript"

    all_pages_lines: List[List[_PdfLine]] = []
    edge_line_counts: Dict[str, int] = {}
    ocr_page_texts: Dict[int, str] = {}
    all_font_sizes: List[float] = []
    tables_masked_count = 0
    figures_masked_count = 0

    total_digital_chars = 0
    for page_idx, page in enumerate(doc):
        width = float(page.rect.width)
        height = float(page.rect.height)
        page_dict = page.get_text("dict")
        extracted_lines: List[_PdfLine] = []

        for block in page_dict.get("blocks", []):
            if block.get("type") != 0:
                continue
            block_lines: List[_PdfLine] = []
            for ln in block.get("lines", []):
                # Drop rotated vertical margin text (e.g., arXiv sidebar stamps, vertical watermarks)
                direction = ln.get("dir", (1.0, 0.0))
                if isinstance(direction, (list, tuple)) and len(direction) >= 2 and abs(float(direction[1])) > 0.5:
                    continue

                spans = ln.get("spans", [])
                if not spans:
                    continue
                raw_txt = "".join(s.get("text", "") for s in spans)
                txt = _clean_unicode_hygiene(raw_txt).strip()
                if not txt:
                    continue
                x0, y0, x1, y1 = ln.get("bbox", (0.0, 0.0, 0.0, 0.0))
                total_chars = sum(len(s.get("text", "").strip()) for s in spans)
                bold_chars = sum(
                    len(s.get("text", "").strip())
                    for s in spans
                    if (int(s.get("flags", 0)) & 16) != 0 or "bold" in str(s.get("font", "")).lower()
                )
                is_bold = total_chars > 0 and (bold_chars / total_chars) >= 0.6
                avg_fs = float(np.mean([float(s.get("size", 10.0)) for s in spans]))
                center_x = (x0 + x1) * 0.5
                is_centered = abs(center_x - width * 0.5) <= width * 0.14
                block_lines.append(
                    _PdfLine(
                        page_idx=page_idx,
                        x0=float(x0),
                        y0=float(y0),
                        x1=float(x1),
                        y1=float(y1),
                        text=txt,
                        is_bold=is_bold,
                        is_centered=is_centered,
                        font_size=avg_fs,
                    )
                )

            # Flag figure/diagram clusters: >= 3 very short scattered labels in one block
            if len(block_lines) >= 3 and sum(1 for bl in block_lines if len(bl.text) <= 28) >= len(block_lines) * 0.8:
                if not any(re.match(r"^(?:\[\d+\]|\d+\.)\s+", bl.text) for bl in block_lines):
                    for bl in block_lines:
                        bl.in_diagram_cluster = True

            extracted_lines.extend(block_lines)

        # Flag text lines inside PyMuPDF tables (TABLE) and images/drawings (FIGURE) up to 80 pages
        table_rects: List[fitz.Rect] = []
        image_rects: List[fitz.Rect] = []
        drawing_rects: List[fitz.Rect] = []
        if page_idx < 80:
            try:
                tf = page.find_tables()
                for tbl in getattr(tf, "tables", []) or []:
                    tr = fitz.Rect(tbl.bbox)
                    if tr.width < width * 0.95 or tr.height < height * 0.85:
                        table_rects.append(tr)
            except Exception:
                pass

            try:
                for img in page.get_image_info(xrefs=False):
                    ir = fitz.Rect(img["bbox"])
                    if ir.width < width * 0.85 or ir.height < height * 0.85:
                        image_rects.append(ir)
            except Exception:
                pass
        try:
            for drw in page.get_drawings():
                dr = fitz.Rect(drw["rect"])
                if dr.width < width * 0.85 or dr.height < height * 0.85:
                    drawing_rects.append(dr)
        except Exception:
            pass

        tables_masked_count += len(table_rects)
        figures_masked_count += len(image_rects)

        for l in extracted_lines:
            lr = fitz.Rect(l.x0 - 2.0, l.y0 - 2.0, l.x1 + 2.0, l.y1 + 2.0)
            if any(lr.intersects(tr) for tr in table_rects) or TABLE_CAPTION_RE.match(l.text):
                l.element_type = "TABLE"
                if TABLE_CAPTION_RE.match(l.text) and not any(lr.intersects(tr) for tr in table_rects):
                    tables_masked_count += 1
            elif (
                l.in_diagram_cluster
                or FIGURE_CAPTION_RE.match(l.text)
                or any(lr.intersects(ir) for ir in image_rects)
                or sum(1 for dr in drawing_rects if lr.intersects(dr)) >= 3
            ):
                l.in_diagram_cluster = True
                l.element_type = "FIGURE"
                if FIGURE_CAPTION_RE.match(l.text) and not any(lr.intersects(ir) for ir in image_rects):
                    figures_masked_count += 1
            elif _is_math_dense_line(l.text) or _is_code_line(l.text):
                l.element_type = "EQUATION"

        # Borderless LaTeX/booktabs table masking: mask short tabular/numeric rows following Table captions
        # or clusters of >= 3 consecutive tabular data lines.
        in_table_body = 0
        for idx_l, l in enumerate(extracted_lines):
            if l.element_type == "TABLE":
                if TABLE_CAPTION_RE.match(l.text):
                    in_table_body = 14
                continue
            if in_table_body > 0:
                if l.element_type == "PROSE" and (_is_tabular_data_line(l.text) or (len(l.text.split()) <= 8 and not l.text.strip().endswith("."))):
                    l.element_type = "TABLE"
                    in_table_body -= 1
                else:
                    in_table_body = 0
        run_start = None
        for idx_l, l in enumerate(extracted_lines):
            if l.element_type == "PROSE" and _is_tabular_data_line(l.text):
                if run_start is None:
                    run_start = idx_l
            else:
                if run_start is not None and (idx_l - run_start) >= 3:
                    for k in range(run_start, idx_l):
                        extracted_lines[k].element_type = "TABLE"
                run_start = None
        if run_start is not None and (len(extracted_lines) - run_start) >= 3:
            for k in range(run_start, len(extracted_lines)):
                extracted_lines[k].element_type = "TABLE"

        page_char_count = sum(len(re.sub(r"\s+", "", l.text)) for l in extracted_lines)
        total_digital_chars += page_char_count

        for l in extracted_lines:
            if l.y1 <= height * 0.08 or l.y0 >= height * 0.92:
                norm = re.sub(r"\d+", "#", l.text.strip().lower())
                edge_line_counts[norm] = edge_line_counts.get(norm, 0) + 1
            elif len(l.text.split()) >= 5:
                all_font_sizes.append(l.font_size)

        all_pages_lines.append(extracted_lines)

    # Only trigger RapidOCR when the PDF is genuinely scanned (< 100 chars/page overall)
    if (total_digital_chars / page_count) < 100.0:
        import time as _time
        ocr_t0 = _time.perf_counter()
        for page_idx in range(min(page_count, 3)):
            elapsed = _time.perf_counter() - ocr_t0
            if elapsed >= 25.0:
                break
            ocr_text = _ocr_page(doc[page_idx], timeout_s=min(12.0, 25.0 - elapsed))
            if len(re.sub(r"\s+", "", ocr_text)) > 20:
                ocr_applied = True
                ocr_page_texts[page_idx] = ocr_text
                if page_idx == 0 and ocr_text.splitlines():
                    cand = ocr_text.splitlines()[0].strip()
                    if 5 <= len(cand) <= 200:
                        first_title = cand

    if ocr_applied and len(ocr_page_texts) == page_count:
        full_ocr = "\n\n".join(
            re.sub(r"(?<!\n)\n(?!\n)", " ", re.sub(r"-\s*\n\s*", "", ocr_page_texts[i])).strip()
            for i in sorted(ocr_page_texts.keys())
        ).strip()
        total_chars = len(re.sub(r"\s+", "", full_ocr))
        avg_chars = total_chars / page_count
        return full_ocr, page_count, round(avg_chars, 2), avg_chars < 100.0, True, False, first_title, None, [], 0, 0

    body_median_fs = float(np.median(all_font_sizes)) if all_font_sizes else 10.0

    ordered_lines: List[_PdfLine] = []
    col_left_margins: List[float] = []

    for page_idx, page_lines in enumerate(all_pages_lines):
        if page_idx in ocr_page_texts:
            for ln in ocr_page_texts[page_idx].splitlines():
                if ln.strip():
                    ordered_lines.append(_PdfLine(page_idx, 0.0, 0.0, 100.0, 10.0, ln.strip(), False, False))
            continue

        page = doc[page_idx]
        width = float(page.rect.width)
        height = float(page.rect.height)
        mid = width * 0.5

        filtered: List[_PdfLine] = []
        for l in page_lines:
            in_edge = l.y1 <= height * 0.08 or l.y0 >= height * 0.92
            in_extreme_margin = l.y1 <= height * 0.055 or l.y0 >= height * 0.945
            if in_edge:
                if PAGE_NUM_RE.match(l.text):
                    continue
                norm = re.sub(r"\d+", "#", l.text.strip().lower())
                if edge_line_counts.get(norm, 0) >= 2:
                    continue
                if in_extreme_margin and len(l.text.strip()) <= 80:
                    continue
            filtered.append(l)

        if not filtered:
            continue

        if page_idx == 0:
            top_line = min(filtered, key=lambda l: (l.y0, l.x0))
            if 5 <= len(top_line.text) <= 200:
                first_title = top_line.text

        full_top, left_col, right_col, full_bottom = [], [], [], []
        for l in filtered:
            spans_center = (l.x0 < mid - 18) and (l.x1 > mid + 18)
            if spans_center:
                if l.y0 < height * 0.42:
                    full_top.append(l)
                else:
                    full_bottom.append(l)
            elif (l.x0 + l.x1) * 0.5 < mid:
                left_col.append(l)
            else:
                right_col.append(l)

        if len(left_col) >= 4 and len(right_col) >= 4:
            two_column_detected = True
            col_left_margins.extend([
                float(np.percentile([l.x0 for l in left_col], 10)),
                float(np.percentile([l.x0 for l in right_col], 10)),
            ])
            page_ordered = (
                sorted(full_top, key=lambda l: (l.y0, l.x0))
                + sorted(left_col, key=lambda l: (l.y0, l.x0))
                + sorted(right_col, key=lambda l: (l.y0, l.x0))
                + sorted(full_bottom, key=lambda l: (l.y0, l.x0))
            )
        else:
            if filtered:
                col_left_margins.append(float(np.percentile([l.x0 for l in filtered], 10)))
            page_ordered = sorted(filtered, key=lambda l: (round(l.y0, 1), l.x0))

        ordered_lines.extend(page_ordered)

    unique_margins = sorted(set(round(m, 1) for m in col_left_margins)) or [72.0]

    # Auto-detect whether manuscript uses numbered sections (>= 2 valid Roman/Arabic headings)
    numbered_count = 0
    for l in ordered_lines:
        s = _normalize_small_caps(l.text.strip())
        if _passes_heading_hygiene(s, l):
            m_n = NUMBERED_HEADING_RE.match(s)
            if m_n:
                a_str = m_n.group(2)
                if not a_str or int(a_str) <= 25:
                    if l.is_bold or (len(s) <= 75 and l.font_size >= body_median_fs - 0.3):
                        numbered_count += 1
    allow_loose_bold = numbered_count < 2

    # Strict Section Splitter: keep all text before Abstract (or Introduction) inside Preamble
    sections_raw: List[Tuple[str, str]] = []
    raw_elements: List[Tuple[ElementType, str, str]] = []
    current_name = "Preamble"
    current_lines: List[_PdfLine] = []
    entered_body = False
    post_bib_headings = {"Tables", "Figures", "Appendix", "Acknowledgements", "Funding"}

    def _flush_section_elements(sec_name: str, lines: List[_PdfLine]) -> None:
        if not lines:
            return
        if sec_name.lower() == "references":
            ref_body = _reconstruct_references_from_lines(lines)
            if ref_body:
                sections_raw.append((sec_name, ref_body))
                raw_elements.append(("REFERENCE", sec_name, ref_body))
            return
        prose_lines = [ln for ln in lines if ln.element_type == "PROSE"]
        other_lines = [ln for ln in lines if ln.element_type != "PROSE"]
        for ol in other_lines:
            raw_elements.append((ol.element_type, sec_name, ol.text.strip()))
        prose_body = _join_prose_lines(prose_lines)
        if prose_body:
            raw_elements.append(("PROSE", sec_name, prose_body))
        full_body = _join_prose_lines(lines)
        if full_body:
            sections_raw.append((sec_name, full_body))

    for l in ordered_lines:
        stripped_l = l.text.strip()
        inline_abs = re.match(r"^(?:Abstract)\s*[—–:\-]+\s*(.+)$", stripped_l, re.IGNORECASE)
        if inline_abs and (current_name == "Preamble" or not entered_body):
            _flush_section_elements(current_name, current_lines)
            current_name = "Abstract"
            entered_body = True
            l_copy = _PdfLine(l.page_idx, l.x0, l.y0, l.x1, l.y1, inline_abs.group(1).strip(), False, False)
            current_lines = [l_copy]
            continue

        # Handle crushed run-in numbered headings: "1. INTRODUCTION 1.1 ..." or "I. INTRODUCTION This paper..."
        m_runin = re.match(
            r"^((?:[IVX]{1,4}\.|[1-9]\d?(?:\.\d{1,2})?\.?)\s+[A-Z][A-Z0-9\s,&:\-]{2,42}?)\s+((?:[1-9]\d?\.\d{1,2}\s+.+|[A-Z][a-z]{2,}\s+.+))$",
            stripped_l,
        )
        if m_runin and not re.match(r"^(?:MPa|GPa|Hz|kHz|ms|mm|cm|km|kg|mA)\b", m_runin.group(2)):
            head_part = m_runin.group(1).strip()
            rest_part = m_runin.group(2).strip()
            if len(head_part.split()) <= 8 and len(rest_part.split()) >= 3:
                cand_line = _PdfLine(l.page_idx, l.x0, l.y0, l.x1, l.y1, head_part, True, False)
                cand_name = _is_heading_line(cand_line, body_median_fs, unique_margins, allow_loose_bold=False)
                if cand_name:
                    _flush_section_elements(current_name, current_lines)
                    raw_elements.append(("HEADING", cand_name, head_part))
                    current_name = cand_name
                    entered_body = True
                    l_rest = _PdfLine(l.page_idx, l.x0, l.y0, l.x1, l.y1, rest_part, False, False)
                    current_lines = [l_rest]
                    continue

        if current_name == "References":
            cand = _is_heading_line(l, body_median_fs, unique_margins, allow_loose_bold=False)
            heading = cand if cand in post_bib_headings else None
        elif current_name == "Abstract":
            heading = _is_heading_line(
                l,
                body_median_fs,
                unique_margins,
                allow_loose_bold=(allow_loose_bold and l.is_centered),
            )
        else:
            heading = _is_heading_line(l, body_median_fs, unique_margins, allow_loose_bold=allow_loose_bold)

        # Before Abstract/Introduction, only allow Abstract or Introduction to start the body
        if heading and not entered_body:
            if heading in {"Abstract", "Introduction"}:
                entered_body = True
            else:
                heading = None

        if heading:
            _flush_section_elements(current_name, current_lines)
            raw_elements.append(("HEADING", heading, l.text.strip()))
            current_name = heading
            current_lines = []
        else:
            if l.element_type == "PROSE" and current_name not in {"Preamble", "References"} and _is_subheading_line(l, body_median_fs):
                l.element_type = "HEADING"
            current_lines.append(l)

    _flush_section_elements(current_name, current_lines)

    full_text = "\n\n".join(f"{name}\n{body}" for name, body in sections_raw).strip()
    total_chars = len(re.sub(r"\s+", "", full_text))
    avg_chars_per_page = total_chars / page_count
    scanned_pdf_detected = avg_chars_per_page < 100.0
    return (
        full_text,
        page_count,
        round(avg_chars_per_page, 2),
        scanned_pdf_detected,
        ocr_applied,
        two_column_detected,
        first_title,
        sections_raw,
        raw_elements,
        tables_masked_count,
        figures_masked_count,
    )


def _join_prose_lines(lines: List[_PdfLine]) -> str:
    if not lines:
        return ""
    paragraphs: List[str] = []
    buf: List[str] = []
    prev_y1: Optional[float] = None
    prev_page: Optional[int] = None

    for l in lines:
        txt = l.text.strip()
        if not txt:
            continue
        gap = (l.y0 - prev_y1) if (prev_y1 is not None and prev_page == l.page_idx) else 0.0
        if buf and (gap > 14.0 or (buf[-1].endswith((".", "?", "!")) and len(buf[-1]) < 65)):
            joined = _unwrap_lines(buf)
            if joined:
                paragraphs.append(joined)
            buf = [txt]
        else:
            buf.append(txt)
        prev_y1 = l.y1
        prev_page = l.page_idx

    if buf:
        joined = _unwrap_lines(buf)
        if joined:
            paragraphs.append(joined)
    return "\n\n".join(paragraphs)


def _unwrap_lines(lines: List[str]) -> str:
    raw = "\n".join(lines)
    unhyphenated = re.sub(r"-\s*\n\s*", "", raw)
    unwrapped = re.sub(r"(?<!\n)\n(?!\n)", " ", unhyphenated)
    return _repair_url_doi_wraps(re.sub(r"[ \t]{2,}", " ", unwrapped).strip())


def _split_sections(raw_text: str) -> List[Tuple[str, str, int, int]]:
    """Split raw pasted text into structured sections with character offsets."""
    lines = raw_text.splitlines(keepends=True)
    headings: List[Tuple[int, str, int]] = []
    entered_body = False

    offset = 0
    for idx, line in enumerate(lines):
        stripped = line.strip()
        inline_abs = re.match(r"^(?:Abstract)\s*[—:\-]\s*(.+)$", stripped, re.IGNORECASE)
        if inline_abs and not any(h[1] == "Abstract" for h in headings):
            headings.append((idx, "Abstract", offset))
            entered_body = True
        else:
            matched_name: Optional[str] = None
            for name, pattern in CANONICAL_SECTIONS:
                if pattern.match(stripped):
                    matched_name = name
                    break
            if not matched_name and not stripped.endswith(".") and len(stripped) <= 95 and len(stripped.split()) <= 12:
                m_num = NUMBERED_HEADING_RE.match(stripped)
                if m_num and not MEASUREMENT_UNIT_RE.match(stripped):
                    arabic_str = m_num.group(2)
                    if not arabic_str or int(arabic_str) <= 25:
                        matched_name = stripped.title() if stripped.isupper() else stripped
            if matched_name:
                if not entered_body and matched_name not in {"Abstract", "Introduction"}:
                    matched_name = None
                else:
                    entered_body = True
                    headings.append((idx, matched_name, offset))
        offset += len(line)

    if not headings:
        return [("Body", raw_text, 0, len(raw_text))]

    sections: List[Tuple[str, str, int, int]] = []
    if headings[0][2] > 0:
        preamble = raw_text[: headings[0][2]].strip()
        if len(preamble) > 20:
            sections.append(("Preamble", preamble, 0, headings[0][2]))

    for i, (line_idx, name, start_off) in enumerate(headings):
        end_off = headings[i + 1][2] if i + 1 < len(headings) else len(raw_text)
        chunk = raw_text[start_off:end_off]
        chunk_lines = chunk.splitlines(keepends=True)
        if chunk_lines:
            first_line = chunk_lines[0].strip()
            inline_abs = re.match(r"^(?:Abstract)\s*[—:\-]\s*(.+)$", first_line, re.IGNORECASE)
            if inline_abs:
                body = inline_abs.group(1) + "\n" + "".join(chunk_lines[1:])
            else:
                body = "".join(chunk_lines[1:])
        else:
            body = chunk
        body = body.strip()
        if body:
            sections.append((name, body, start_off, end_off))

    return sections


def _apply_safe_masking(section_name: str, text: str, base_offset: int, counter_start: int) -> Tuple[str, List[MaskingItem]]:
    items: List[MaskingItem] = []
    masked = text
    idx = counter_start

    eq_patterns = [
        re.compile(r"\$\$[\s\S]+?\$\$"),
        re.compile(r"\$[^$\n]{2,120}\$"),
    ]
    for pat in eq_patterns:
        for m in list(pat.finditer(masked)):
            idx += 1
            items.append(
                MaskingItem(
                    id=f"mask-{idx}",
                    section=section_name,
                    category="equation",
                    text=m.group(0),
                    start_char=base_offset + m.start(),
                    end_char=base_offset + m.end(),
                )
            )
        masked = pat.sub("[MASKED_EQ]", masked)

    out_lines = []
    running = 0
    for line in masked.splitlines(keepends=True):
        if "[MASKED_EQ]" not in line and _is_math_dense_line(line):
            idx += 1
            items.append(
                MaskingItem(
                    id=f"mask-{idx}",
                    section=section_name,
                    category="equation",
                    text=line.strip(),
                    start_char=base_offset + running,
                    end_char=base_offset + running + len(line.strip()),
                )
            )
            out_lines.append("[MASKED_EQ]\n")
        else:
            out_lines.append(line)
        running += len(line)
    masked = "".join(out_lines)

    quote_pat = re.compile(r'["“][^"”\n]{15,300}["”]')
    for m in quote_pat.finditer(masked):
        idx += 1
        items.append(
            MaskingItem(
                id=f"mask-{idx}",
                section=section_name,
                category="quoted_span",
                text=m.group(0),
                start_char=base_offset + m.start(),
                end_char=base_offset + m.end(),
            )
        )
    masked = quote_pat.sub("[MASKED_QUOTE]", masked)

    token_pat = re.compile(
        r"\b(" + "|".join(re.escape(t) for t in sorted(DATASET_BENCHMARK_TOKENS, key=len, reverse=True)) + r")\b"
    )
    for m in token_pat.finditer(masked):
        idx += 1
        items.append(
            MaskingItem(
                id=f"mask-{idx}",
                section=section_name,
                category="dataset_token",
                text=m.group(0),
                start_char=base_offset + m.start(),
                end_char=base_offset + m.end(),
            )
        )
    masked = token_pat.sub("[MASKED_TOKEN]", masked)

    return masked, items


def extract_text_from_docx(
    docx_bytes: bytes,
) -> Tuple[str, str, List[Tuple[str, str]], List[Tuple[ElementType, str, str]], int]:
    """Extract structured sections, headings, prose, and tables from a .docx manuscript in memory."""
    import docx

    doc = docx.Document(io.BytesIO(docx_bytes))
    sections_raw: List[Tuple[str, str]] = []
    raw_elements: List[Tuple[ElementType, str, str]] = []
    current_name = "Preamble"
    current_paras: List[str] = []
    first_title = "Untitled Manuscript"
    entered_body = False

    def _flush() -> None:
        if not current_paras:
            return
        body = "\n".join(current_paras).strip()
        if not body:
            return
        sections_raw.append((current_name, body))
        if current_name.lower() == "references":
            raw_elements.append(("REFERENCE", current_name, body))
        elif current_name.lower() == "preamble":
            raw_elements.append(("HEADING", current_name, body))
        else:
            raw_elements.append(("PROSE", current_name, body))

    for para in doc.paragraphs:
        txt = _clean_unicode_hygiene(para.text or "").strip()
        if not txt:
            continue
        style_name = (para.style.name or "").lower() if para.style else ""
        if first_title == "Untitled Manuscript" and ("title" in style_name or (len(txt.split()) <= 20 and not entered_body)):
            first_title = txt[:160]

        is_heading_style = "heading" in style_name
        canon_hit = None
        for cname, pat in CANONICAL_SECTIONS:
            if pat.match(txt):
                canon_hit = cname
                break
        is_num_heading = bool(NUMBERED_HEADING_RE.match(txt)) and len(txt) <= 95 and len(txt.split()) <= 12

        inline_abs = re.match(r"^(?:Abstract)\s*[—–:\-]+\s*(.+)$", txt, re.IGNORECASE)
        if inline_abs and (current_name == "Preamble" or not entered_body):
            _flush()
            current_name = "Abstract"
            entered_body = True
            current_paras = [inline_abs.group(1).strip()]
            continue

        if canon_hit or (is_heading_style and len(txt) <= 95) or is_num_heading:
            new_name = canon_hit or re.sub(r"^\d+(?:\.\d+)*\.?\s*", "", txt).strip() or txt
            if not entered_body and new_name not in {"Abstract", "Introduction"}:
                current_paras.append(txt)
                continue
            _flush()
            raw_elements.append(("HEADING", new_name, txt))
            current_name = new_name
            entered_body = True
            current_paras = []
        else:
            current_paras.append(txt)

    _flush()
    tables_masked = len(doc.tables)
    for t_idx, tbl in enumerate(doc.tables):
        t_text = " | ".join(
            " ".join(c.text.strip() for c in row.cells if c.text.strip())
            for row in tbl.rows
        ).strip()
        if t_text:
            raw_elements.append(("TABLE", f"Table {t_idx + 1}", t_text[:400]))

    full_text = "\n\n".join(f"{name}\n{body}" for name, body in sections_raw).strip()
    return full_text, first_title, sections_raw, raw_elements, tables_masked


def parse_document(
    pdf_bytes: Optional[bytes] = None,
    raw_text: Optional[str] = None,
    use_grobid: bool = False,
    docx_bytes: Optional[bytes] = None,
) -> ParsedDocument:
    """Parse a PDF, DOCX, or raw text manuscript in memory."""
    pre_sections: Optional[List[Tuple[str, str]]] = None
    raw_elements: List[Tuple[ElementType, str, str]] = []
    tables_masked = 0
    figures_masked = 0
    grobid_linked_refs: List[str] = []
    grobid_citations: List[Dict[str, Any]] = []

    if docx_bytes is not None:
        text, title, pre_sections, raw_elements, tables_masked = extract_text_from_docx(docx_bytes)
        page_count = max(1, len(text) // 2500 + 1)
        avg_chars = float(len(re.sub(r"\s+", "", text)) / page_count)
        scanned = False
        ocr_applied = False
        two_col = False
    elif pdf_bytes is not None:
        grobid_res = None
        if use_grobid:
            try:
                from services.grobid_parser import extract_with_grobid

                grobid_res = extract_with_grobid(pdf_bytes)
            except Exception:
                grobid_res = None

        if grobid_res is not None:
            title = grobid_res.title
            pre_sections = grobid_res.sections_raw
            tables_masked = grobid_res.tables_count
            figures_masked = grobid_res.figures_count
            grobid_citations = grobid_res.grobid_citations
            text = "\n\n".join(f"{name}\n{body}" for name, body in pre_sections).strip()
            for bib in grobid_res.bib_entries:
                if bib.xml_id in grobid_res.linked_targets:
                    grobid_linked_refs.append(bib.raw_text)
            for name, body in pre_sections:
                if name.lower() == "references":
                    raw_elements.append(("REFERENCE", name, body))
                elif name.lower() == "preamble":
                    raw_elements.append(("HEADING", name, body))
                else:
                    raw_elements.append(("HEADING", name, name))
                    raw_elements.append(("PROSE", name, body))
            try:
                doc = fitz.open(stream=pdf_bytes, filetype="pdf")
                page_count = max(1, len(doc))
                doc.close()
            except Exception:
                page_count = 1
            avg_chars = round(len(re.sub(r"\s+", "", text)) / max(1, page_count), 2)
            scanned = avg_chars < 100.0
            ocr_applied = False
            two_col = False
        else:
            (
                text,
                page_count,
                avg_chars,
                scanned,
                ocr_applied,
                two_col,
                title,
                pre_sections,
                raw_elements,
                tables_masked,
                figures_masked,
            ) = extract_text_from_pdf(pdf_bytes)
    elif raw_text is not None:
        text = _clean_unicode_hygiene(raw_text).strip()
        page_count = 1
        avg_chars = float(len(re.sub(r"\s+", "", text)))
        scanned = False
        ocr_applied = False
        two_col = False
        first_line = text.splitlines()[0].strip() if text.splitlines() else "Untitled Manuscript"
        title = first_line[:160] if 5 <= len(first_line) <= 160 else "Untitled Manuscript"
    else:
        raise ValueError("Either pdf_bytes or raw_text must be provided.")

    if pre_sections:
        raw_sections: List[Tuple[str, str, int, int]] = []
        cursor = 0
        for name, body in pre_sections:
            start_off = cursor
            end_off = cursor + len(body)
            raw_sections.append((name, body, start_off, end_off))
            cursor = end_off + 2
    else:
        raw_sections = _split_sections(text)

    if not raw_elements:
        for sec_name, sec_text, _, _ in raw_sections:
            if sec_name.lower() == "references":
                raw_elements.append(("REFERENCE", sec_name, sec_text))
            elif sec_name.lower() == "preamble":
                raw_elements.append(("HEADING", sec_name, sec_text))
            else:
                raw_elements.append(("PROSE", sec_name, sec_text))

    # Build strict PROSE-only text per section for masked_text isolation
    prose_by_sec: Dict[str, List[str]] = {}
    for el_type, el_sec, el_txt in raw_elements:
        if el_type == "PROSE" and el_txt.strip():
            prose_by_sec.setdefault(el_sec, []).append(el_txt.strip())

    # Universal Preamble Overflow Safety Net:
    # If body prose has < 100 words while Preamble (or total text) has >= 150 words,
    # keep <= 60 header words in Preamble and promote the rest into "Main Body" PROSE.
    body_prose_words = sum(
        len(re.findall(r"\b\w+\b", txt))
        for sec, chunks in prose_by_sec.items()
        if sec.lower() not in {"preamble", "references"}
        for txt in chunks
    )
    if body_prose_words < 100:
        pre_idx = next((i for i, s in enumerate(raw_sections) if s[0].lower() == "preamble"), None)
        if pre_idx is not None:
            _, pre_body, pre_start, pre_end = raw_sections[pre_idx]
            pre_words = pre_body.split()
            if len(pre_words) >= 150:
                header_part = " ".join(pre_words[:60]).strip()
                main_part = " ".join(pre_words[60:]).strip()
                raw_sections[pre_idx] = ("Preamble", header_part, pre_start, pre_start + len(header_part))
                raw_sections.insert(
                    pre_idx + 1,
                    ("Main Body", main_part, pre_start + len(header_part) + 1, pre_end),
                )
                raw_elements = [
                    (et, es, header_part if es.lower() == "preamble" else etxt)
                    for et, es, etxt in raw_elements
                ]
                raw_elements.append(("PROSE", "Main Body", main_part))
                prose_by_sec["Main Body"] = [main_part]

    parsed_sections: List[ParsedSection] = []
    all_masked_items: List[MaskingItem] = []

    for sec_name, sec_text, start_char, end_char in raw_sections:
        if sec_name.lower() == "references":
            masked_sec = sec_text
            word_count = len(re.findall(r"\b\w+\b", sec_text))
        else:
            prose_source = "\n\n".join(prose_by_sec.get(sec_name, []))
            masked_sec, sec_items = _apply_safe_masking(
                sec_name, prose_source, start_char, len(all_masked_items)
            )
            all_masked_items.extend(sec_items)
            word_count = len(re.findall(r"\b\w+\b", re.sub(r"\[MASKED_(?:EQ|TOKEN|QUOTE)\]", "", masked_sec)))

        parsed_sections.append(
            ParsedSection(
                name=sec_name,
                text=sec_text,
                masked_text=masked_sec,
                word_count=word_count,
                start_char=start_char,
                end_char=end_char,
            )
        )

    doc_elements: List[DocumentElement] = []
    sec_offset_map = {s.name: s.start_char for s in parsed_sections}
    for el_type, el_sec, el_txt in raw_elements:
        s_off = sec_offset_map.get(el_sec, 0)
        doc_elements.append(
            DocumentElement(
                element_type=el_type,
                section=el_sec,
                text=el_txt,
                start_char=s_off,
                end_char=s_off + len(el_txt),
            )
        )

    eq_count = sum(1 for i in all_masked_items if i.category == "equation") + sum(
        1 for el in doc_elements if el.element_type == "EQUATION"
    )
    tok_count = sum(1 for i in all_masked_items if i.category == "dataset_token")
    quote_count = sum(1 for i in all_masked_items if i.category == "quoted_span")
    unmasked_delta = min(18.5, round(eq_count * 2.4 + tok_count * 1.1 + quote_count * 3.2 + tables_masked * 0.8 + figures_masked * 0.8, 1))

    masking_stats = MaskingStats(
        total_masked_count=len(all_masked_items) + tables_masked + figures_masked,
        equation_count=eq_count,
        dataset_token_count=tok_count,
        quoted_span_count=quote_count,
        unmasked_penalty_delta=unmasked_delta,
        masked_items=all_masked_items,
    )

    prose_section_names = {
        el.section for el in doc_elements
        if el.element_type == "PROSE" and el.section.lower() not in {"preamble", "references"}
    }
    structure_summary = StructureSummary(
        prose_sections=len(prose_section_names),
        tables_masked=tables_masked,
        figures_masked=figures_masked,
        equations_masked=eq_count,
        quotes_masked=quote_count,
    )

    masked_full = "\n\n".join(f"{s.name}\n{s.masked_text}" for s in parsed_sections)
    prose_words = sum(s.word_count for s in parsed_sections if s.name.lower() != "references")

    return ParsedDocument(
        title=title,
        raw_text=text,
        masked_text=masked_full,
        page_count=page_count,
        avg_chars_per_page=avg_chars,
        scanned_pdf_detected=scanned,
        ocr_applied=ocr_applied,
        two_column_detected=two_col,
        total_words=prose_words,
        sections=parsed_sections,
        elements=doc_elements,
        structure_summary=structure_summary,
        masking_stats=masking_stats,
        grobid_linked_refs=grobid_linked_refs,
        grobid_citations=grobid_citations,
    )
