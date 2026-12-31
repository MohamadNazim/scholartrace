from __future__ import annotations

import math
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
_LM_MODEL_ID = "distilgpt2"

_neural_tokenizer = None
_neural_model = None
_neural_load_failed = False

_lm_tokenizer = None
_lm_model = None
_lm_load_failed = False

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
    "tables",
    "figures",
    "list of tables",
    "list of figures",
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


def _get_lm_scorer():
    """Load distilgpt2 (82M params) for true token-level causal LM perplexity."""
    global _lm_tokenizer, _lm_model, _lm_load_failed
    if _lm_load_failed:
        return None
    if _lm_tokenizer is not None and _lm_model is not None:
        return _lm_tokenizer, _lm_model
    try:
        from transformers import AutoModelForCausalLM, AutoTokenizer

        try:
            tok = AutoTokenizer.from_pretrained(_LM_MODEL_ID, local_files_only=True)
            mdl = AutoModelForCausalLM.from_pretrained(_LM_MODEL_ID, local_files_only=True)
            mdl.eval()
            _lm_tokenizer, _lm_model = tok, mdl
            return _lm_tokenizer, _lm_model
        except Exception:
            pass

        def _download_lm():
            tok = AutoTokenizer.from_pretrained(_LM_MODEL_ID)
            mdl = AutoModelForCausalLM.from_pretrained(_LM_MODEL_ID)
            mdl.eval()
            return tok, mdl

        pool = ThreadPoolExecutor(max_workers=1)
        try:
            _lm_tokenizer, _lm_model = pool.submit(_download_lm).result(timeout=25.0)
            return _lm_tokenizer, _lm_model
        finally:
            pool.shutdown(wait=False, cancel_futures=True)
    except Exception:
        _lm_load_failed = True
        return None


def _score_chunk_neural(chunk_text: str, tok, mdl) -> Tuple[Optional[float], Optional[float]]:
    """Return (0-100 AI probability, logit_diff = logit_ai - logit_human)."""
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
            logits = outputs.logits[0]
            probs = torch.softmax(logits, dim=-1)

        id2label = getattr(mdl.config, "id2label", {}) or {}
        ai_idx = None
        for idx, lbl in id2label.items():
            low = str(lbl).lower()
            if any(k in low for k in ("ai", "fake", "chatgpt", "generated", "machine")):
                ai_idx = int(idx)
                break
        if ai_idx is None:
            ai_idx = 1 if probs.numel() >= 2 else 0
        human_idx = 0 if ai_idx == 1 else 1
        prob = float(probs[ai_idx].item()) * 100.0
        ldiff = float((logits[ai_idx] - logits[human_idx]).item()) if logits.numel() >= 2 else 0.0
        return prob, ldiff
    except Exception:
        return None, None


def _compute_lm_perplexity(text: str, lm_pair) -> Tuple[float, bool]:
    """Compute true causal LM perplexity via distilgpt2, with calibrated heuristic fallback."""
    clean = re.sub(r"\[MASKED_(?:EQ|TOKEN|QUOTE)\]", "token", text).strip()
    if lm_pair is not None:
        try:
            import torch

            tok, mdl = lm_pair
            enc = tok(clean, return_tensors="pt", truncation=True, max_length=320)
            ids = enc.input_ids
            if ids.size(1) >= 8:
                with torch.no_grad():
                    out = mdl(ids, labels=ids)
                if not torch.isnan(out.loss):
                    ppl = float(torch.exp(out.loss).clamp(max=500.0).item())
                    return round(ppl, 2), True
        except Exception:
            pass

    ttr = _compute_lexical_diversity(clean)
    burst = _compute_burstiness(clean)
    cliches, _ = _count_cliches(clean)
    approx_ppl = 18.0 + ttr * 34.0 + burst * 2.6 - cliches * 3.5
    return round(max(14.0, min(95.0, approx_ppl)), 2), False


def _first_chunk(text: str, max_words: int = 260) -> Optional[str]:
    clean = re.sub(r"\[MASKED_(?:EQ|TOKEN|QUOTE)\]", "", text).strip()
    words = clean.split()
    if len(words) < 15:
        return None
    return " ".join(words[:max_words])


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


def _masked_word_count(masked_text: str) -> int:
    clean = re.sub(r"\[MASKED_(?:EQ|TOKEN|QUOTE)\]", "", masked_text)
    return len(re.findall(r"\b\w+\b", clean))


def analyze_ai_stylometry(
    sections: List[ParsedSection],
    override_metrics: Optional[List[Dict[str, float]]] = None,
    use_neural: bool = True,
) -> AIStylometryResult:
    """
    Deterministic 2-Model Contrastive Forensic AI Engine:
      Layer 1: Academic-calibrated RoBERTa logit-margin scoring (1 deterministic chunk/section, <= 12 sections)
      Layer 2: True causal LM perplexity (distilgpt2) + sentence-length burstiness + normalized cliché density
      Layer 3: MAD-based intra-document voice drift & Hybrid AI section localization
    """
    all_body_sections = [
        s for s in sections
        if s.name.lower().strip() not in EXCLUDED_ADMIN_SECTIONS
        and not s.name.lower().strip().startswith("appendix")
    ]
    sec_wc_pairs: List[Tuple[ParsedSection, int]] = []
    for s in all_body_sections:
        mwc = _masked_word_count(s.masked_text) if s.masked_text else s.word_count
        sec_wc_pairs.append((s, mwc))

    total_prose_words = sum(wc for _, wc in sec_wc_pairs)

    if total_prose_words < 50 and override_metrics is None:
        return AIStylometryResult(
            ai_status="insufficient_text",
            ai_risk_score=None,
            verdict_label="Insufficient Text",
            trigger_reason="Insufficient prose (< 50 words) for reliable AI stylometry.",
        )

    prose_sections = [s for s, wc in sec_wc_pairs if wc >= 45]
    eval_sections = (
        prose_sections
        if prose_sections
        else [s for s, wc in sec_wc_pairs if wc >= 15]
    )
    if not eval_sections:
        return AIStylometryResult(
            ai_status="insufficient_text",
            ai_risk_score=None,
            verdict_label="Insufficient Text",
            trigger_reason="Insufficient prose for reliable AI stylometry.",
        )

    full_prose = "\n".join(s.masked_text for s in all_body_sections)
    cliche_count, cliche_hits = _count_cliches(full_prose)

    metrics: List[SectionStyleMetric] = []
    sec_ldiffs: List[Optional[float]] = []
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
            sec_ldiffs.append(None)
    else:
        # Deterministic section selection (up to 12 evenly spaced sections >= 45 masked words)
        if len(eval_sections) > 12:
            pick_indices = sorted({round(i * (len(eval_sections) - 1) / 11) for i in range(12)})
            scored_sections = [eval_sections[i] for i in pick_indices]
        else:
            scored_sections = eval_sections

        detector = _get_neural_detector() if use_neural else None
        lm_pair = _get_lm_scorer() if use_neural else None
        neural_loaded = detector is not None
        ai_t0 = time.perf_counter()

        for sec in scored_sections:
            if len(metrics) >= 1 and (time.perf_counter() - ai_t0) >= 20.0:
                break
            mwc = _masked_word_count(sec.masked_text) if sec.masked_text else sec.word_count
            chunk = _first_chunk(sec.masked_text)
            n_prob: Optional[float] = None
            ldiff: Optional[float] = None
            if detector is not None and chunk:
                tok, mdl = detector
                n_prob, ldiff = _score_chunk_neural(chunk, tok, mdl)
            ppl, _ = _compute_lm_perplexity(chunk or sec.masked_text, lm_pair)
            burst = round(_compute_burstiness(sec.masked_text), 2)
            lex = round(_compute_lexical_diversity(sec.masked_text), 3)
            metrics.append(
                SectionStyleMetric(
                    section=sec.name,
                    word_count=mwc,
                    perplexity=ppl,
                    burstiness=burst,
                    lexical_diversity=lex,
                    neural_prob=round(n_prob, 1) if n_prob is not None else None,
                )
            )
            sec_ldiffs.append(ldiff)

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
    median_ppl = float(np.median(ppls))
    mad_ppl = max(5.0, float(np.median(np.abs(ppls - median_ppl))) * 1.4826)
    mad_burst = max(1.5, float(np.median(np.abs(bursts - median_burst))) * 1.4826)

    neural_vals = [m.neural_prob for m in metrics if m.neural_prob is not None]
    valid_ldiffs = [ld for ld in sec_ldiffs if ld is not None]
    median_ldiff = float(np.median(valid_ldiffs)) if valid_ldiffs else None

    drift_detected = False
    hybrid_ai_detected = False
    flagged_sections: List[str] = []

    if len(metrics) >= 2:
        for idx_m, m in enumerate(metrics):
            z_ppl = (m.perplexity - mean_ppl) / std_ppl if std_ppl > 1e-6 else 0.0
            z_burst = (m.burstiness - mean_burst) / std_burst if std_burst > 1e-6 else 0.0
            mad_z_ppl = (m.perplexity - median_ppl) / mad_ppl
            mad_z_burst = (m.burstiness - median_burst) / mad_burst
            m.z_perplexity = round(float(z_ppl), 2)
            m.z_burstiness = round(float(z_burst), 2)

            sec_neural = m.neural_prob
            sec_ld = sec_ldiffs[idx_m] if idx_m < len(sec_ldiffs) else None
            healthy_human = m.burstiness >= 8.0 and m.lexical_diversity >= 0.55

            ppl_drift = mad_z_ppl < -1.8 and (sec_neural is None or sec_neural >= 50.0)
            corroborated_by_burst = m.burstiness < 5.5 or mad_z_burst < -1.5
            corroborated_by_neural = sec_neural is not None and sec_neural >= 70.0

            reasons: List[str] = []
            if ppl_drift and (corroborated_by_burst or corroborated_by_neural) and not healthy_human:
                reasons.append(f"Perplexity dropped {abs(mad_z_ppl):.2f} SD below paper median")
            if mad_z_burst < -1.8 and m.burstiness < 5.0 and (sec_neural is None or sec_neural >= 50.0):
                reasons.append(f"Burstiness dropped {abs(mad_z_burst):.2f} SD below paper median")
            if (
                mad_z_ppl <= -1.3
                and mad_z_burst <= -1.3
                and m.burstiness < 5.0
                and not healthy_human
                and (sec_neural is None or sec_neural >= 50.0)
            ):
                reasons.append("Simultaneous drop in perplexity and sentence burstiness")

            sec_cliches = _count_cliches(scored_sections[idx_m].masked_text)[0] if idx_m < len(scored_sections) else 0
            sec_cliche_density = sec_cliches / max(0.25, m.word_count / 1000.0)
            if (
                sec_cliches >= 3
                and sec_cliche_density >= 4.0
                and (m.perplexity < 50.0 or m.burstiness < 6.0 or corroborated_by_neural)
                and len(metrics) >= 3
            ):
                reasons.append(f"Concentrated synthetic phrasing ({sec_cliches} cliché markers)")

            # Layer 3 Hybrid AI Localization via Logit-Margin Contrast (immune to softmax saturation)
            if (
                sec_ld is not None
                and median_ldiff is not None
                and m.word_count >= 45
                and sec_ld >= 6.5
                and (sec_ld - median_ldiff) >= 4.5
                and m.burstiness < 6.5
                and not healthy_human
            ):
                reasons.append(f"High neural AI spike vs. paper median (margin +{sec_ld - median_ldiff:.1f})")
                hybrid_ai_detected = True

            if reasons and m.word_count >= 45:
                m.flagged_drift = True
                m.reason = "; ".join(dict.fromkeys(reasons))
                drift_detected = True
                flagged_sections.append(m.section)

    cliche_density_per_1k = cliche_count / max(0.5, total_prose_words / 1000.0)
    floor_by_metrics = len(metrics) >= 2 and mean_ppl < 40.0 and mean_burst < 5.5
    floor_by_cliches = (
        cliche_count >= 3
        and cliche_density_per_1k >= 3.0
    )

    weighted_neural = (
        sum(m.neural_prob * m.word_count for m in metrics if m.neural_prob is not None)
        / max(1, sum(m.word_count for m in metrics if m.neural_prob is not None))
        if neural_vals
        else None
    )
    weighted_ldiff = (
        sum(ld * metrics[i].word_count for i, ld in enumerate(sec_ldiffs) if ld is not None)
        / max(1, sum(metrics[i].word_count for i, ld in enumerate(sec_ldiffs) if ld is not None))
        if valid_ldiffs
        else None
    )
    min_ldiff = min(valid_ldiffs) if valid_ldiffs else -10.0

    # Pure / Paper-wide AI floor: requires sustained high neural logit margin across sections
    # (no human anchor sections) OR strong stylometric corroboration.
    floor_by_neural = (
        weighted_ldiff is not None
        and weighted_neural is not None
        and (
            (weighted_ldiff >= 4.6 and min_ldiff >= 1.5 and mean_burst < 7.5)
            or (weighted_neural >= 80.0 and (mean_burst < 5.0 or cliche_density_per_1k >= 2.5))
            or (len(metrics) <= 3 and mean_burst < 4.2 and max(neural_vals) >= 85.0)
        )
    )
    paper_wide_ai_risk = floor_by_metrics or floor_by_cliches or floor_by_neural

    ai_highlight_spans: List[AIHighlightSpan] = []

    if paper_wide_ai_risk:
        for m in metrics:
            if m.perplexity < 42.0 or m.burstiness < 5.5 or floor_by_cliches or (m.neural_prob is not None and m.neural_prob >= 75.0):
                m.flagged_drift = True
                if not m.reason:
                    m.reason = "Matches paper-wide AI writing profile"
        for sec in scored_sections:
            for s_txt in _split_sentences(sec.masked_text):
                if len(s_txt.split()) >= 8:
                    ai_highlight_spans.append(
                        AIHighlightSpan(
                            id=f"ai-{len(ai_highlight_spans) + 1}",
                            section=sec.name,
                            span_text=s_txt,
                            reason="Sustained AI neural signature & uniform stylometry",
                        )
                    )
                    if len(ai_highlight_spans) >= 8:
                        break
            if len(ai_highlight_spans) >= 8:
                break

        ppl_contrib = max(0.0, (42.0 - min(mean_ppl, 42.0)) * 0.9)
        burst_contrib = max(0.0, (5.8 - min(mean_burst, 5.8)) * 3.5)
        cliche_contrib = min(22.0, cliche_count * 3.5)
        stylometry_score = min(95.0, max(72.0, 72.0 + ppl_contrib + burst_contrib + cliche_contrib))
        trigger_parts = []
        if floor_by_metrics:
            trigger_parts.append(f"mean perplexity {mean_ppl:.1f} < 40 & burstiness {mean_burst:.2f} < 5.5")
        if floor_by_cliches:
            trigger_parts.append(f"{cliche_count} synthetic phrasing markers ({cliche_density_per_1k:.1f}/1k words)")
        if floor_by_neural and weighted_neural is not None:
            trigger_parts.append(f"sustained neural AI confidence ({weighted_neural:.1f}%)")
        trigger_reason = f"Global stylometric floor triggered ({'; '.join(trigger_parts)})."
    elif drift_detected:
        trigger_reason = f"Intra-paper style drift detected in: {', '.join(flagged_sections)}."
        total_scored_prose_words = max(1, sum(m.word_count for m in metrics))
        flagged_words = sum(m.word_count for m in metrics if m.flagged_drift)
        flagged_word_ratio = flagged_words / total_scored_prose_words
        base_classifier_risk = (
            min(24.0, (weighted_neural or 0.0) * 0.25 + cliche_count * 1.5)
            if weighted_neural is not None
            else min(18.0, 6.0 + cliche_count * 2.0)
        )
        stylometry_score = min(95.0, base_classifier_risk + flagged_word_ratio * 65.0)
        if hybrid_ai_detected:
            stylometry_score = max(stylometry_score, 24.0)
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
        stylometry_score = max(4.0, min(19.0, 6.0 + cliche_density_per_1k * 1.5 + max(0.0, 42.0 - min(mean_ppl, 42.0)) * 0.4))

    if drift_detected and not paper_wide_ai_risk:
        blended = stylometry_score
    elif paper_wide_ai_risk and weighted_neural is not None:
        blended = max(78.0, 0.70 * weighted_neural + 0.30 * stylometry_score)
    elif weighted_ldiff is not None:
        # Calibrated temperature-scaled probability from logit margin (prevents 99.9% human saturation)
        cal_prob = 100.0 / (1.0 + math.exp(-(weighted_ldiff - 3.0) / 1.8))
        if min_ldiff < 1.0 and cliche_density_per_1k < 2.0 and mean_burst >= 5.0:
            blended = min(14.5, 0.75 * stylometry_score + 0.25 * cal_prob)
        else:
            blended = 0.55 * cal_prob + 0.45 * stylometry_score
    else:
        blended = stylometry_score

    if len(metrics) >= 3 and not drift_detected and not paper_wide_ai_risk:
        blended *= 0.85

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

    if hybrid_ai_detected and not paper_wide_ai_risk and overall_ai_risk < 65.0:
        verdict_label = "Hybrid AI Detected"
    elif overall_ai_risk >= 65.0 or paper_wide_ai_risk:
        verdict_label = "High AI Probability"
    elif overall_ai_risk >= 20.0 or drift_detected:
        verdict_label = "Mixed / Hybrid Signals"
    else:
        verdict_label = "Consistent Voice"

    # Reconcile trigger_reason so subtitle ALWAYS matches the active verdict band
    if verdict_label == "High AI Probability" and not paper_wide_ai_risk:
        trigger_reason = "Elevated AI writing probability detected across manuscript sections."
    elif verdict_label in {"Mixed / Hybrid Signals", "Hybrid AI Detected"} and not drift_detected:
        trigger_reason = "Moderate AI-like stylometry or AI-assisted phrasing detected across sections."
    elif verdict_label == "Consistent Voice":
        trigger_reason = "No significant AI writing patterns detected"

    is_short = total_prose_words < 200 and override_metrics is None
    if is_short and not paper_wide_ai_risk and not hybrid_ai_detected:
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
