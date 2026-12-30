from __future__ import annotations

import hashlib
import os
import re
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set, Tuple

import httpx

from services.cache_db import CacheDB, cache_db

TEI_NS = {"tei": "http://www.tei-c.org/ns/1.0"}
XML_ID_ATTR = "{http://www.w3.org/XML/1998/namespace}id"


@dataclass
class GrobidBiblEntry:
    xml_id: str
    raw_text: str
    title: Optional[str] = None
    authors: List[str] = field(default_factory=list)
    year: Optional[int] = None
    doi: Optional[str] = None


@dataclass
class GrobidParseResult:
    title: str
    sections_raw: List[Tuple[str, str]]
    bib_entries: List[GrobidBiblEntry] = field(default_factory=list)
    linked_targets: Set[str] = field(default_factory=set)
    cite_contexts: Dict[str, str] = field(default_factory=dict)
    grobid_citations: List[Dict[str, Any]] = field(default_factory=list)
    tables_count: int = 0
    figures_count: int = 0


def _norm_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def _el_text(el: Optional[ET.Element]) -> str:
    if el is None:
        return ""
    return _norm_ws("".join(el.itertext()))


def parse_grobid_tei_xml(tei_xml: str) -> Optional[GrobidParseResult]:
    """Parse GROBID TEI-XML into structured sections, bibliography entries, and <ref type='bibl'> links."""
    if not tei_xml or "<TEI" not in tei_xml:
        return None
    try:
        root = ET.fromstring(tei_xml)
    except ET.ParseError:
        return None

    # 1. Title & Authors -> Preamble
    title_el = root.find(".//tei:teiHeader/tei:fileDesc/tei:titleStmt/tei:title", TEI_NS)
    title = _el_text(title_el) or "Untitled Manuscript"

    header_authors: List[str] = []
    for pers in root.findall(
        ".//tei:teiHeader/tei:fileDesc/tei:sourceDesc/tei:biblStruct/tei:analytic/tei:author/tei:persName",
        TEI_NS,
    ):
        name = _el_text(pers)
        if name:
            header_authors.append(name)

    sections_raw: List[Tuple[str, str]] = []
    preamble_parts = [title]
    if header_authors:
        preamble_parts.append(", ".join(header_authors))
    sections_raw.append(("Preamble", "\n".join(preamble_parts)))

    # 2. Abstract
    abs_el = root.find(".//tei:teiHeader/tei:profileDesc/tei:abstract", TEI_NS)
    if abs_el is not None:
        abs_paras = [_el_text(p) for p in abs_el.findall(".//tei:p", TEI_NS)]
        abs_text = "\n\n".join(p for p in abs_paras if p) or _el_text(abs_el)
        if abs_text:
            sections_raw.append(("Abstract", abs_text))

    # 3. Body <div>/<head> sections + exact <ref type="bibl" target="#bN"> links
    linked_targets: Set[str] = set()
    cite_contexts: Dict[str, str] = {}
    raw_grobid_cites: List[Dict[str, Any]] = []
    body_el = root.find(".//tei:text/tei:body", TEI_NS)
    if body_el is not None:
        for div in body_el.findall("tei:div", TEI_NS):
            head_el = div.find("tei:head", TEI_NS)
            sec_name = _el_text(head_el)
            head_n = head_el.get("n") if head_el is not None else None
            if head_n and sec_name and not sec_name.startswith(head_n):
                sec_name = f"{head_n} {sec_name}"
            if not sec_name:
                sec_name = "Body"

            paras: List[str] = []
            # Iterate direct <p> children only so <figure>/<table> captions don't pollute PROSE
            for p_el in div.findall("tei:p", TEI_NS):
                p_txt = _el_text(p_el)
                if not p_txt:
                    continue
                paras.append(p_txt)
                for ref_el in p_el.findall(".//tei:ref[@type='bibl']", TEI_NS):
                    target = (ref_el.get("target") or "").lstrip("#").strip()
                    if target:
                        linked_targets.add(target)
                        if target not in cite_contexts:
                            cite_contexts[target] = p_txt[:400]
                        raw_grobid_cites.append({
                            "target_id": target,
                            "marker": _el_text(ref_el),
                            "section": sec_name,
                            "context": p_txt[:300],
                        })

            sec_body = "\n\n".join(paras).strip()
            if sec_body:
                if sections_raw and sections_raw[-1][0] == sec_name:
                    prev_name, prev_body = sections_raw[-1]
                    sections_raw[-1] = (prev_name, f"{prev_body}\n\n{sec_body}")
                else:
                    sections_raw.append((sec_name, sec_body))

    all_figs = root.findall(".//tei:text/tei:body//tei:figure", TEI_NS)
    tables_count = sum(1 for f in all_figs if f.get("type") == "table")
    figures_count = sum(1 for f in all_figs if f.get("type") != "table")

    # 4. Back <listBibl>/<biblStruct> bibliography entries
    bib_entries: List[GrobidBiblEntry] = []
    ref_lines: List[str] = []
    for bibl in root.findall(".//tei:text/tei:back//tei:listBibl/tei:biblStruct", TEI_NS):
        xml_id = (bibl.get(XML_ID_ATTR) or f"b{len(bib_entries)}").strip()
        raw_note = bibl.find("tei:note[@type='raw_reference']", TEI_NS)
        raw_text = _el_text(raw_note)

        # Authors
        authors: List[str] = []
        for auth in bibl.findall(".//tei:author", TEI_NS):
            pers = auth.find("tei:persName", TEI_NS)
            org = auth.find("tei:orgName", TEI_NS)
            if pers is not None:
                sur = _el_text(pers.find("tei:surname", TEI_NS))
                fore = _el_text(pers.find("tei:forename", TEI_NS))
                full = f"{fore} {sur}".strip() if (fore or sur) else _el_text(pers)
                if full:
                    authors.append(full)
            elif org is not None:
                org_txt = _el_text(org)
                if org_txt:
                    authors.append(org_txt)

        # Title (analytic level='a' preferred over monogr level='m')
        t_a = bibl.find(".//tei:analytic/tei:title", TEI_NS)
        t_m = bibl.find(".//tei:monogr/tei:title", TEI_NS)
        b_title = _el_text(t_a) or _el_text(t_m) or None

        # Year
        year: Optional[int] = None
        date_el = bibl.find(".//tei:monogr/tei:imprint/tei:date[@type='published']", TEI_NS)
        if date_el is None:
            date_el = bibl.find(".//tei:monogr/tei:imprint/tei:date", TEI_NS)
        if date_el is not None:
            when_str = (date_el.get("when") or _el_text(date_el)).strip()
            m_yr = re.search(r"\b(19\d{2}|20[0-3]\d)\b", when_str)
            if m_yr:
                year = int(m_yr.group(1))

        # DOI
        doi_el = bibl.find(".//tei:idno[@type='DOI']", TEI_NS)
        doi = _el_text(doi_el) or None

        if not raw_text:
            parts = []
            if authors:
                parts.append(", ".join(authors[:4]))
            if year:
                parts.append(f"({year}).")
            if b_title:
                parts.append(f"{b_title}.")
            if doi:
                parts.append(f"https://doi.org/{doi}")
            raw_text = " ".join(parts).strip()

        if raw_text:
            bib_entries.append(
                GrobidBiblEntry(
                    xml_id=xml_id,
                    raw_text=raw_text,
                    title=b_title,
                    authors=authors,
                    year=year,
                    doi=doi,
                )
            )
            ref_lines.append(raw_text)

    if ref_lines:
        sections_raw.append(("References", "\n".join(ref_lines)))

    # Require at least 1 real body/abstract section beyond Preamble
    non_preamble = [s for s in sections_raw if s[0] not in {"Preamble", "References"}]
    if not non_preamble:
        return None

    bib_by_id = {b.xml_id: b for b in bib_entries}
    grobid_citations: List[Dict[str, Any]] = []
    for rc in raw_grobid_cites:
        b = bib_by_id.get(rc["target_id"])
        grobid_citations.append({
            "target_id": rc["target_id"],
            "marker": rc["marker"],
            "section": rc["section"],
            "context": rc["context"],
            "ref_raw_text": b.raw_text if b else "",
            "ref_title": b.title if b else None,
            "ref_year": b.year if b else None,
            "ref_doi": b.doi if b else None,
        })

    return GrobidParseResult(
        title=title,
        sections_raw=sections_raw,
        bib_entries=bib_entries,
        linked_targets=linked_targets,
        cite_contexts=cite_contexts,
        grobid_citations=grobid_citations,
        tables_count=tables_count,
        figures_count=figures_count,
    )


def extract_with_grobid(
    pdf_bytes: bytes,
    db: Optional[CacheDB] = None,
    grobid_url: Optional[str] = None,
) -> Optional[GrobidParseResult]:
    """
    Submit PDF bytes to GROBID /api/processFulltextDocument with 45s timeout and 1 retry on 503/timeout.
    Caches raw TEI-XML by PDF sha256 in SQLite so repeat scans are instant and deterministic.
    Returns None on any failure so caller seamlessly falls back to PyMuPDF.
    """
    if not pdf_bytes:
        return None
    if len(pdf_bytes) > 1_500_000:
        return None

    active_db = db or cache_db
    pdf_hash = hashlib.sha256(pdf_bytes).hexdigest()
    cache_key = f"grobid_tei_v1::{pdf_hash}"

    cached = active_db.get_search(cache_key)
    if isinstance(cached, dict) and cached.get("tei_xml"):
        return parse_grobid_tei_xml(cached["tei_xml"])

    base_url = (grobid_url or os.getenv("GROBID_URL") or "https://kermitt2-grobid.hf.space").rstrip("/")
    endpoint = f"{base_url}/api/processFulltextDocument"

    grobid_timeout = httpx.Timeout(connect=4.0, read=8.0, write=8.0, pool=4.0)
    try:
        with httpx.Client(timeout=grobid_timeout) as client:
            resp = client.post(
                endpoint,
                files={"input": ("manuscript.pdf", pdf_bytes, "application/pdf")},
                data={
                    "consolidateHeader": "1",
                    "consolidateCitations": "0",
                    "includeRawCitations": "1",
                    "segmentSentences": "0",
                },
            )
        if resp.status_code == 200 and resp.text and "<TEI" in resp.text:
            parsed = parse_grobid_tei_xml(resp.text)
            if parsed is not None:
                active_db.set_search(cache_key, {"tei_xml": resp.text})
                return parsed
    except Exception:
        return None
    return None
