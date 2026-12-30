from __future__ import annotations

import re
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Dict, List, Optional, Tuple

import numpy as np

from models.schemas import (
    AIHighlightSpan,
    AIStylometryResult,
    ParsedSection,
    SectionStyleMetric,
)

_NEURAL_MODEL_ID = "fakespot-ai/roberta-base-ai-text-detection-v1"
_neural_tokenizer = None
_neural_model = None
_neural_load_failed = False

LLM_CLICHES = [
    "unequivocally",
    "transformative",
    "seamlessly",
    "synergistic",
    "unprecedented",
    "holistic",
    "tapestry",
    "delve",
    "paving the way",
    "testament to",
    "multifaceted",
    "critical chasm",
    "paradigm",
]

EXCLUDED_ADMIN_SECTIONS = {
    "preamble",
    "references",
    "bibliography",
    "acknowledgements",
    "acknowledgments",
    "data availability",
    "data availability statement",
    "funding",
    "conflicts of interest",
    "competing interests",
    "author contributions",
    "ethics statement",
    "appendix",
    "nomenclature",
}


def _get_neural_detector():
    """Load fakespot-ai/roberta-base-ai-text-detection-v1 (125M params) with bounded timeout."""
    global _neural_tokenizer, _neural_model, _neural_load_failed
    if _neural_load_failed:
        return None
    if _neural_tokenizer is not None and _neural_model is not None:
        return _neural_tokenizer, _neural_model
    try:
        from transformers import AutoModelForSequenceClassification, AutoTokenizer

        try:
            tok = AutoTokenizer.from_pretrained(_NEURAL_MODEL_ID, local_files_only=True)
            mdl = AutoModelForSequenceClassification.from_pretrained(_NEURAL_MODEL_ID, local_files_only=True)
            mdl.eval()
            _neural_tokenizer, _neural_model = tok, mdl
            return _neural_tokenizer, _neural_model
        except Exception:
            pass

        def _download_model():
            tok = AutoTokenizer.from_pretrained(_NEURAL_MODEL_ID)
            mdl = AutoModelForSequenceClassification.from_pretrained(_NEURAL_MODEL_ID)
            mdl.eval()
            return tok, mdl

        pool = ThreadPoolExecutor(max_workers=1)
        try:
            _neural_tokenizer, _neural_model = pool.submit(_download_model).result(timeout=25.0)
            return _neural_tokenizer, _neural_model
        finally:
            pool.shutdown(wait=False, cancel_futures=True)
    except Exception:
        _neural_load_failed = True
        return None


def _score_chunk_ai_prob(chunk_text: str, tok, mdl) -> Optional[float]:
    """Return 0-100 AI probability for one chunk (max_length=512, torch.no_grad)."""
    try:
        import torch

        inputs = tok(
            chunk_text,
            return_tensors="pt",
            truncation=True,
            max_length=512,
        )
        with torch.no_grad():
            outputs = mdl(**inputs)
            probs = torch.softmax(outputs.logits, dim=-1)[0]

        id2label = getattr(mdl.config, "id2label", {}) or {}
        ai_idx = None
        for idx, lbl in id2label.items():
            low = str(lbl).lower()
            if any(k in low for k in ("ai", "fake", "chatgpt", "generated", "machine")):
                ai_idx = int(idx)
                break
        if ai_idx is None:
            # Default: if 2 classes and 0 is Human/Real, 1 is AI
            ai_idx = 1 if probs.numel() >= 2 else 0
        return float(probs[ai_idx].item()) * 100.0
    except Exception:
        return None


def _overlapping_windows(text: str, window_words: int = 280, stride_words: int = 140) -> List[str]:
    clean = re.sub(r"\[MASKED_(?:EQ|TOKEN|QUOTE)\]", "", text).strip()
    words = clean.split()
    if len(words) < 15:
        return []
    if len(words) <= window_words:
        return [" ".join(words)]
    windows: List[str] = []
    for start in range(0, len(words), stride_words):
        chunk = " ".join(words[start : start + window_words])
        windows.append(chunk)
        if start + window_words >= len(words):
            break
    return windows


def _split_sentences(text: str) -> List[str]:
    clean = re.sub(r"\[MASKED_(?:EQ|TOKEN|QUOTE)\]", "", text)
    sents = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9])", clean.strip())
    return [s.strip() for s in sents if len(s.strip().split()) >= 3]


def _compute_burstiness(text: str) -> float:
    sents = _split_sentences(text)
    if len(sents) < 2:
        return 0.0
    lengths = [len(re.findall(r"\b\w+\b", s)) for s in sents]
    return float(np.std(lengths))


def _compute_lexical_diversity(text: str) -> float:
    words = [w.lower() for w in re.findall(r"\b[a-zA-Z]{2,}\b", text)]
    if not words:
        return 0.0
    return float(len(set(words)) / len(words))


def _count_cliches(text: str) -> Tuple[int, List[str]]:
    lower = text.lower()
    hits: List[str] = []
    total = 0
    for phrase in LLM_CLICHES:
        matches = re.findall(r"\b" + re.escape(phrase) + r"\b", lower)
        if matches:
            total += len(matches)
            hits.append(f"{phrase} ({len(matches)})")
    return total, hits


def _compute_stylometric_perplexity(text: str) -> float:
    """Fast calibrated stylometric perplexity proxy based on lexical diversity, burstiness, and clichés."""
    clean = re.sub(r"\[MASKED_(?:EQ|TOKEN|QUOTE)\]", "token", text).strip()
    ttr = _compute_lexical_diversity(clean)
    burst = _compute_burstiness(clean)
    cliches, _ = _count_cliches(clean)
    approx_ppl = 18.0 + ttr * 34.0 + burst * 2.6 - cliches * 3.5
    return round(max(14.0, min(95.0, approx_ppl)), 2)


def analyze_ai_stylometry(
    sections: List[ParsedSection],
    override_metrics: Optional[List[Dict[str, float]]] = None,
    use_neural: bool = True,
) -> AIStylometryResult:
    """
    3-Layer Forensic AI Engine:
      Layer 1: fakespot-ai/roberta-base-ai-text-detection-v1 (overlapping windows, <= 12 chunks, <= 10s CPU)
      Layer 2: Sentence-length burstiness, lexical diversity & synthetic cliché density
      Layer 3: Intra-document voice drift vs. paper median baseline + Hybrid AI section detection
    """
    prose_sections = [
        s for s in sections
        if s.name.lower().strip() not in EXCLUDED_ADMIN_SECTIONS
        and not s.name.lower().strip().startswith("appendix")
        and s.word_count >= 80
    ]
    all_body_sections = [
        s for s in sections
        if s.name.lower().strip() not in EXCLUDED_ADMIN_SECTIONS
        and not s.name.lower().strip().startswith("appendix")
    ]
    total_prose_words = sum(s.word_count for s in all_body_sections)

    if total_prose_words < 80 and override_metrics is None:
        return AIStylometryResult(
            ai_status="insufficient_text",
            ai_risk_score=None,
            verdict_label="Insufficient Text",
            trigger_reason="Insufficient prose (< 80 words) for reliable AI stylometry.",
        )

    eval_sections = (
        prose_sections
        if len(prose_sections) >= 2
        else [s for s in all_body_sections if s.word_count >= 40]
    )
    if not eval_sections:
        eval_sections = [s for s in all_body_sections if s.word_count >= 15]

    full_prose = "\n".join(s.masked_text for s in all_body_sections)
    cliche_count, cliche_hits = _count_cliches(full_prose)

    metrics: List[SectionStyleMetric] = []
    scored_sections = eval_sections
    neural_loaded = False

    if override_metrics is not None:
        for idx, m in enumerate(override_metrics):
            sec_name = str(m.get("section", f"Section {idx+1}"))
            wc = int(m.get("word_count", 150))
            ppl = float(m.get("perplexity", 48.0))
            burst = float(m.get("burstiness", 6.0))
            lex = float(m.get("lexical_diversity", 0.55))
            n_prob = m.get("neural_prob")
            metrics.append(
                SectionStyleMetric(
                    section=sec_name,
                    word_count=wc,
                    perplexity=round(ppl, 2),
                    burstiness=round(burst, 2),
                    lexical_diversity=round(lex, 3),
                    neural_prob=round(float(n_prob), 1) if n_prob is not None else None,
                )
            )
    else:
        # Select up to 12 evenly spaced prose sections (>= 80w) so every section up to 12 is scored
        if len(eval_sections) > 12:
            pick_indices = sorted({round(i * (len(eval_sections) - 1) / 11) for i in range(12)})
            scored_sections = [eval_sections[i] for i in pick_indices]
        else:
            scored_sections = eval_sections

        detector = _get_neural_detector() if use_neural else None
        neural_loaded = detector is not None
        t_neural_start = time.perf_counter()
        chunks_budget = 12
        chunks_used = 0

        # Allocate at least 1 chunk per section, plus extra overlapping windows if budget allows
        per_sec_windows = [_overlapping_windows(sec.masked_text) for sec in scored_sections]
        sec_neural_probs: List[Optional[float]] = [None] * len(scored_sections)

        if detector is not None and scored_sections:
            tok, mdl = detector
            per_sec_scores: List[List[float]] = [[] for _ in scored_sections]
            # Round-robin across sections so every section gets scored before extra windows are added
            max_rounds = max((len(w) for w in per_sec_windows), default=0)
            for rnd in range(max_rounds):
                if chunks_used >= chunks_budget or (time.perf_counter() - t_neural_start) >= 10.0:
                    break
                for idx, wins in enumerate(per_sec_windows):
                    if chunks_used >= chunks_budget or (time.perf_counter() - t_neural_start) >= 10.0:
                        break
                    if rnd < len(wins):
                        p = _score_chunk_ai_prob(wins[rnd], tok, mdl)
                        chunks_used += 1
                        if p is not None:
                            per_sec_scores[idx].append(p)
            for idx, sc_list in enumerate(per_sec_scores):
                if sc_list:
                    sec_neural_probs[idx] = float(np.mean(sc_list))

        for idx, sec in enumerate(scored_sections):
            ppl = _compute_stylometric_perplexity(sec.masked_text)
            burst = round(_compute_burstiness(sec.masked_text), 2)
            lex = round(_compute_lexical_diversity(sec.masked_text), 3)
            n_prob = sec_neural_probs[idx]
            metrics.append(
                SectionStyleMetric(
                    section=sec.name,
                    word_count=sec.word_count,
                    perplexity=ppl,
                    burstiness=burst,
                    lexical_diversity=lex,
                    neural_prob=round(n_prob, 1) if n_prob is not None else None,
                )
            )

    if not metrics:
        return AIStylometryResult(
            ai_status="insufficient_text",
            ai_risk_score=None,
            verdict_label="Insufficient Text",
            trigger_reason="Insufficient prose sections for stylometric analysis.",
        )

    ppls = np.array([m.perplexity for m in metrics], dtype=float)
    bursts = np.array([m.burstiness for m in metrics], dtype=float)
    mean_ppl = float(np.mean(ppls))
    std_ppl = float(np.std(ppls))
    mean_burst = float(np.mean(bursts))
    std_burst = float(np.std(bursts))
    median_burst = float(np.median(bursts))

    neural_vals = [m.neural_prob for m in metrics if m.neural_prob is not None]
    median_neural = float(np.median(neural_vals)) if neural_vals else None

    drift_detected = False
    hybrid_ai_detected = False
    flagged_sections: List[str] = []

    if len(metrics) >= 2:
        for idx_m, m in enumerate(metrics):
            z_ppl = (m.perplexity - mean_ppl) / std_ppl if std_ppl > 1e-6 else 0.0
            z_burst = (m.burstiness - mean_burst) / std_burst if std_burst > 1e-6 else 0.0
            m.z_perplexity = round(float(z_ppl), 2)
            m.z_burstiness = round(float(z_burst), 2)

            sec_neural = m.neural_prob
            healthy_human = m.burstiness >= 8.0 and m.lexical_diversity >= 0.55

            ppl_drift = std_ppl > 1e-6 and z_ppl < -1.5
            corroborated_by_burst = m.burstiness < 5.5 or (std_burst > 1e-6 and z_burst < -1.5)
            corroborated_by_neural = sec_neural is not None and sec_neural >= 65.0

            reasons: List[str] = []
            if ppl_drift and (corroborated_by_burst or corroborated_by_neural) and not healthy_human:
                reasons.append(f"Perplexity dropped {abs(z_ppl):.2f} SD below paper mean")
            if std_burst > 1e-6 and z_burst < -1.5 and m.burstiness < 5.5:
                reasons.append(f"Burstiness dropped {abs(z_burst):.2f} SD below paper mean")
            if (
                std_ppl > 1e-6
                and std_burst > 1e-6
                and z_ppl <= -1.0
                and z_burst <= -1.0
                and m.burstiness < 5.0
                and not healthy_human
            ):
                reasons.append("Simultaneous drop in perplexity and sentence burstiness")

            sec_cliches = _count_cliches(scored_sections[idx_m].masked_text)[0] if idx_m < len(scored_sections) else 0
            sec_cliche_density = sec_cliches / max(0.25, m.word_count / 1000.0)
            if (
                sec_cliches >= 3
                and sec_cliche_density >= 4.0
                and (m.perplexity < 45.0 or m.burstiness < 6.0 or corroborated_by_neural)
                and len(metrics) >= 3
            ):
                reasons.append(f"Concentrated synthetic phrasing ({sec_cliches} cliché markers)")

            # Layer 3 Hybrid AI Rule: section >= 100 words with >= 78% neural AI probability
            # MUST show BOTH clear contrast vs. paper median (>= 30% higher) AND stylometric corroboration
            has_contrast = (
                median_neural is not None
                and sec_neural is not None
                and (sec_neural - median_neural) >= 30.0
            )
            has_style_corroboration = (
                m.burstiness < 5.5
                or sec_cliches >= 1
                or (std_burst > 1e-6 and z_burst <= -0.8)
            )
            if (
                sec_neural is not None
                and m.word_count >= 100
                and sec_neural >= 78.0
                and not healthy_human
                and has_contrast
                and has_style_corroboration
            ):
                reasons.append(f"High neural AI signal ({sec_neural:.1f}% vs. {median_neural:.1f}% paper median)")
                hybrid_ai_detected = True

            # Neural + burstiness intra-document voice drift vs. paper median
            if (
                sec_neural is not None
                and median_neural is not None
                and m.word_count >= 100
                and (sec_neural - median_neural) >= 35.0
                and sec_neural >= 68.0
                and not healthy_human
                and m.burstiness <= max(5.2, median_burst * 0.8)
            ):
                reasons.append("Intra-document voice drift vs. paper median baseline")
                hybrid_ai_detected = True

            if reasons and m.word_count >= 80:
                m.flagged_drift = True
                m.reason = "; ".join(dict.fromkeys(reasons))
                drift_detected = True
                flagged_sections.append(m.section)
    elif (
        len(metrics) == 1
        and metrics[0].neural_prob is not None
        and metrics[0].neural_prob >= 78.0
        and metrics[0].word_count >= 100
        and metrics[0].burstiness < 5.0
        and cliche_count >= 2
    ):
        metrics[0].flagged_drift = True
        metrics[0].reason = f"High neural AI signal ({metrics[0].neural_prob:.1f}%)"
        drift_detected = True
        hybrid_ai_detected = True
        flagged_sections.append(metrics[0].section)

    sections_with_cliches = sum(1 for sec in scored_sections if _count_cliches(sec.masked_text)[0] >= 1)
    cliche_density_per_1k = cliche_count / max(1.0, total_prose_words / 1000.0)
    floor_by_metrics = len(metrics) >= 2 and mean_ppl < 42.0 and mean_burst < 5.5
    floor_by_cliches = (
        cliche_count >= 4
        and cliche_density_per_1k >= 1.5
        and (len(metrics) <= 2 or sections_with_cliches >= 2)
    )
    weighted_neural = (
        sum(m.neural_prob * m.word_count for m in metrics if m.neural_prob is not None)
        / max(1, sum(m.word_count for m in metrics if m.neural_prob is not None))
        if neural_vals
        else None
    )
    floor_by_neural = (
        weighted_neural is not None
        and weighted_neural >= 75.0
        and len(metrics) >= 2
        and (mean_burst < 6.0 or cliche_count >= 2 or mean_ppl < 44.0)
    )
    paper_wide_ai_risk = floor_by_metrics or floor_by_cliches or floor_by_neural

    ai_highlight_spans: List[AIHighlightSpan] = []

    if paper_wide_ai_risk:
        for m in metrics:
            if m.perplexity < 42.0 or m.burstiness < 5.0 or floor_by_cliches or (m.neural_prob is not None and m.neural_prob >= 65.0):
                m.flagged_drift = True
                if not m.reason:
                    m.reason = "Matches paper-wide uniform synthetic style floor"
        for sec in scored_sections:
            for s_txt in _split_sentences(sec.masked_text):
                if len(s_txt.split()) >= 8:
                    ai_highlight_spans.append(
                        AIHighlightSpan(
                            id=f"ai-{len(ai_highlight_spans) + 1}",
                            section=sec.name,
                            span_text=s_txt,
                            reason="Uniform synthetic stylometry / elevated AI probability",
                        )
                    )
                    if len(ai_highlight_spans) >= 8:
                        break
            if len(ai_highlight_spans) >= 8:
                break

        ppl_contrib = max(0.0, (42.0 - min(mean_ppl, 42.0)) * 0.9)
        burst_contrib = max(0.0, (5.5 - min(mean_burst, 5.5)) * 3.5)
        cliche_contrib = min(22.0, cliche_count * 3.5)
        stylometry_score = min(95.0, max(65.0, 65.0 + ppl_contrib + burst_contrib + cliche_contrib))
        trigger_parts = []
        if floor_by_metrics:
            trigger_parts.append(f"mean perplexity {mean_ppl:.1f} < 42 & burstiness {mean_burst:.2f} < 5.5")
        if floor_by_cliches:
            trigger_parts.append(f"{cliche_count} synthetic phrasing markers detected")
        if floor_by_neural and weighted_neural is not None:
            trigger_parts.append(f"word-weighted neural AI probability {weighted_neural:.1f}%")
        trigger_reason = f"Global stylometric floor triggered ({'; '.join(trigger_parts)})."
    elif drift_detected:
        trigger_reason = f"Intra-paper style drift detected in: {', '.join(flagged_sections)}."
        total_scored_prose_words = max(1, sum(m.word_count for m in metrics))
        flagged_words = sum(m.word_count for m in metrics if m.flagged_drift)
        flagged_word_ratio = flagged_words / total_scored_prose_words
        base_classifier_risk = (
            min(25.0, (weighted_neural or 0.0) * 0.35 + cliche_count * 1.5)
            if weighted_neural is not None
            else min(18.0, 6.0 + cliche_count * 2.0)
        )
        stylometry_score = min(95.0, base_classifier_risk + flagged_word_ratio * 65.0)
        if hybrid_ai_detected:
            stylometry_score = max(stylometry_score, 22.0)
        for sec in eval_sections:
            if sec.name in flagged_sections:
                sents = _split_sentences(sec.masked_text)
                if sents:
                    ai_highlight_spans.append(
                        AIHighlightSpan(
                            id=f"ai-{len(ai_highlight_spans) + 1}",
                            section=sec.name,
                            span_text=sents[0],
                            reason="Section-level AI signal / voice drift vs. paper baseline",
                        )
                    )
    else:
        trigger_reason = "Consistent authorial voice; no global floor or intra-paper drift triggered."
        stylometry_score = max(4.0, min(19.0, 6.0 + cliche_count * 2.5 + max(0.0, 42.0 - min(mean_ppl, 42.0)) * 0.4))

    # Word-weighted overall AI risk blending neural classifier + stylometry
    if drift_detected and not paper_wide_ai_risk:
        blended = stylometry_score
    elif weighted_neural is not None:
        if paper_wide_ai_risk:
            blended = 0.60 * weighted_neural + 0.40 * stylometry_score
        else:
            # ESL-safe academic calibration: formal academic prose can score high on web-trained
            # classifiers even when human-written; require stylometric alignment before elevating risk.
            if mean_burst >= 5.5 and cliche_count < 3:
                blended = 0.75 * stylometry_score + 0.25 * min(35.0, weighted_neural * 0.35)
            else:
                blended = 0.55 * weighted_neural + 0.45 * stylometry_score
    else:
        blended = stylometry_score

    # ESL protection: dampen by 20% when author voice is consistent across 3+ sections
    if len(metrics) >= 3 and not drift_detected and not paper_wide_ai_risk:
        blended *= 0.80

    # Suppress purple section noise below 12% AI risk unless Hybrid AI or Global Floor triggered
    if blended < 12.0 and not paper_wide_ai_risk and not hybrid_ai_detected:
        drift_detected = False
        for m in metrics:
            m.flagged_drift = False
            m.reason = None
        ai_highlight_spans = []
        trigger_reason = "No significant AI writing patterns detected"

    overall_ai_risk = round(float(max(0.0, min(100.0, blended))), 1)
    peak_candidates = [m.neural_prob for m in metrics if m.neural_prob is not None]
    peak_section_ai = round(float(max(peak_candidates)), 1) if peak_candidates else None

    # Verdict label calibration
    if hybrid_ai_detected and not paper_wide_ai_risk:
        verdict_label = "Hybrid AI Detected"
    elif overall_ai_risk > 45.0 or paper_wide_ai_risk:
        verdict_label = "High AI Probability"
    elif overall_ai_risk >= 15.0 or drift_detected:
        verdict_label = "Mixed / Hybrid Signals"
    else:
        verdict_label = "Consistent Voice"

    is_short = total_prose_words < 250 and override_metrics is None
    if is_short:
        ai_status = "short_text_low_confidence"
        trigger_reason = f"Short text (lower confidence) — {trigger_reason}"
    else:
        ai_status = "analyzed" if neural_loaded else "fallback_heuristic"

    return AIStylometryResult(
        ai_status=ai_status,  # type: ignore[arg-type]
        ai_risk_score=overall_ai_risk,
        verdict_label=verdict_label,
        peak_section_ai=peak_section_ai,
        intra_document_voice_drift=drift_detected,
        trigger_reason=trigger_reason,
        paper_wide_ai_risk=paper_wide_ai_risk,
        drift_detected=drift_detected,
        cliche_count=cliche_count,
        cliche_hits=cliche_hits,
        ai_highlight_spans=ai_highlight_spans,
        mean_perplexity=round(mean_ppl, 2),
        std_perplexity=round(std_ppl, 2),
        mean_burstiness=round(mean_burst, 2),
        std_burstiness=round(std_burst, 2),
        section_metrics=metrics,
    )
