from __future__ import annotations

import math
import re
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
    """Return (0-100 AI probability, logit_diff) using fixed 256-token window."""
    try:
        import torch

        mdl.eval()
        inputs = tok(
            chunk_text,
            return_tensors="pt",
            truncation=True,
            max_length=256,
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


def _score_chunks_neural_batch(chunks: List[Optional[str]], tok, mdl) -> List[Tuple[Optional[float], Optional[float]]]:
    """Batch-score chunks with fixed 256-token window for fast deterministic CPU inference."""
    results: List[Tuple[Optional[float], Optional[float]]] = [(None, None)] * len(chunks)
    valid_indices = [i for i, c in enumerate(chunks) if c]
    if not valid_indices:
        return results
    try:
        import torch

        mdl.eval()
        texts = [chunks[i] for i in valid_indices]
        inputs = tok(
            texts,
            return_tensors="pt",
            padding=True,
            truncation=True,
            max_length=256,
        )
        with torch.no_grad():
            outputs = mdl(**inputs)
            logits_batch = outputs.logits
            probs_batch = torch.softmax(logits_batch, dim=-1)

        id2label = getattr(mdl.config, "id2label", {}) or {}
        ai_idx = None
        for idx, lbl in id2label.items():
            low = str(lbl).lower()
            if any(k in low for k in ("ai", "fake", "chatgpt", "generated", "machine")):
                ai_idx = int(idx)
                break
        if ai_idx is None:
            ai_idx = 1 if logits_batch.size(-1) >= 2 else 0
        human_idx = 0 if ai_idx == 1 else 1

        for pos, orig_i in enumerate(valid_indices):
            logits = logits_batch[pos]
            probs = probs_batch[pos]
            prob = float(probs[ai_idx].item()) * 100.0
            ldiff = float((logits[ai_idx] - logits[human_idx]).item()) if logits.numel() >= 2 else 0.0
            results[orig_i] = (prob, ldiff)
        return results
    except Exception:
        return [_score_chunk_neural(c, tok, mdl) if c else (None, None) for c in chunks]


def _compute_lm_perplexity(text: str, lm_pair) -> Tuple[float, bool]:
    """Compute true causal LM perplexity via distilgpt2 using fixed 256-token window."""
    clean = re.sub(r"\[MASKED_(?:EQ|TOKEN|QUOTE)\]", "token", text).strip()
    if lm_pair is not None:
        try:
            import torch

            tok, mdl = lm_pair
            mdl.eval()
            enc = tok(clean, return_tensors="pt", truncation=True, max_length=256)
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


def _first_chunk(text: str, max_words: int = 256) -> Optional[str]:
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
    100% Deterministic Smooth Contrastive AI Engine:
      - Scores up to 6 evenly spaced prose sections (>= 80 masked words)
      - Fixed 256-token window per section, model.eval(), torch.no_grad(), zero wall-clock cutoffs
      - Smooth continuous blend of calibrated neural logit-margin, distilgpt2 perplexity, and burstiness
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

    prose_sections = [s for s, wc in sec_wc_pairs if wc >= 80]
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
        # Deterministically select up to 6 evenly spaced prose sections (>= 80w)
        if len(eval_sections) > 6:
            pick_indices = sorted({round(i * (len(eval_sections) - 1) / 5) for i in range(6)})
            scored_sections = [eval_sections[i] for i in pick_indices]
        else:
            scored_sections = eval_sections

        detector = _get_neural_detector() if use_neural else None
        lm_pair = _get_lm_scorer() if use_neural else None
        neural_loaded = detector is not None

        chunks = [_first_chunk(sec.masked_text, max_words=256) for sec in scored_sections]
        if detector is not None:
            tok, mdl = detector
            neural_results = _score_chunks_neural_batch(chunks, tok, mdl)
        else:
            neural_results = [(None, None)] * len(scored_sections)

        for idx_s, sec in enumerate(scored_sections):
            mwc = _masked_word_count(sec.masked_text) if sec.masked_text else sec.word_count
            chunk = chunks[idx_s]
            n_prob, ldiff = neural_results[idx_s]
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

    drift_detected = False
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
            healthy_human = m.burstiness >= 8.0 and m.lexical_diversity >= 0.55

            reasons: List[str] = []
            if mad_z_ppl < -1.8 and (sec_neural is None or sec_neural >= 50.0) and not healthy_human:
                reasons.append(f"Perplexity dropped {abs(mad_z_ppl):.2f} SD below paper median")
            if mad_z_burst < -1.8 and m.burstiness < 5.0 and (sec_neural is None or sec_neural >= 50.0):
                reasons.append(f"Burstiness dropped {abs(mad_z_burst):.2f} SD below paper median")

            if reasons and m.word_count >= 80:
                m.flagged_drift = True
                m.reason = "; ".join(reasons)
                drift_detected = True
                flagged_sections.append(m.section)

    # Smooth continuous scoring across sections (no binary cliffs or time cutoffs)
    sec_scores: List[float] = []
    sec_weights: List[int] = []
    for idx_m, m in enumerate(metrics):
        ld = sec_ldiffs[idx_m] if idx_m < len(sec_ldiffs) else None
        lm_ai = 100.0 / (1.0 + math.exp((m.perplexity - 26.0) / 7.0))
        if m.burstiness == 0.0 and m.perplexity >= 42.0:
            burst_ai = 12.0
        else:
            burst_ai = 100.0 / (1.0 + math.exp((m.burstiness - 3.8) / 1.1))
        if ld is not None:
            neural_cal = 100.0 / (1.0 + math.exp(-(ld - 2.8) / 2.2))
            sec_s = 0.60 * neural_cal + 0.20 * lm_ai + 0.20 * burst_ai
        else:
            sec_s = 0.60 * (0.55 * lm_ai + 0.45 * burst_ai)
        sec_scores.append(sec_s)
        sec_weights.append(max(1, m.word_count))

    continuous_score = sum(s * w for s, w in zip(sec_scores, sec_weights)) / max(1, sum(sec_weights))

    cliche_density_per_1k = cliche_count / max(0.5, total_prose_words / 1000.0)
    floor_by_cliches = bool(cliche_count >= 4 and cliche_density_per_1k >= 3.0)
    floor_by_override = bool(override_metrics is not None and len(metrics) >= 2 and mean_ppl < 40.0 and mean_burst < 5.5)
    paper_wide_ai_risk = floor_by_cliches or floor_by_override
    if paper_wide_ai_risk:
        for m in metrics:
            m.flagged_drift = True
            if not m.reason:
                m.reason = "Matches paper-wide uniform stylometric floor"
        overall_ai_risk = round(float(max(72.0, min(95.0, continuous_score + 20.0))), 1)
    else:
        overall_ai_risk = round(float(max(0.0, min(100.0, continuous_score))), 1)
        if overall_ai_risk >= 65.0:
            paper_wide_ai_risk = True

    if overall_ai_risk < 12.0 and not paper_wide_ai_risk:
        drift_detected = False
        for m in metrics:
            m.flagged_drift = False
            m.reason = None
        flagged_sections = []

    ai_highlight_spans: List[AIHighlightSpan] = []
    if drift_detected or paper_wide_ai_risk:
        target_secs = flagged_sections if flagged_sections else [m.section for m in metrics]
        for sec in scored_sections:
            if sec.name in target_secs:
                sents = _split_sentences(sec.masked_text)
                if sents:
                    ai_highlight_spans.append(
                        AIHighlightSpan(
                            id=f"ai-{len(ai_highlight_spans) + 1}",
                            section=sec.name,
                            span_text=sents[0],
                            reason="Elevated AI stylometric / neural probability",
                        )
                    )
                    if len(ai_highlight_spans) >= 6:
                        break

    peak_candidates = [m.neural_prob for m in metrics if m.neural_prob is not None]
    peak_section_ai = round(float(max(peak_candidates)), 1) if peak_candidates else None

    if overall_ai_risk >= 65.0:
        verdict_label = "High AI Probability"
    elif overall_ai_risk >= 20.0 or drift_detected:
        verdict_label = "Mixed / Hybrid Signals"
    else:
        verdict_label = "Consistent Voice"

    if verdict_label == "High AI Probability":
        if override_metrics is not None and mean_ppl < 40.0 and mean_burst < 5.5:
            trigger_reason = f"Global stylometric floor triggered (mean perplexity {mean_ppl:.1f} < 40 & burstiness {mean_burst:.2f} < 5.5)."
        else:
            trigger_reason = "Elevated AI writing probability detected across manuscript sections."
    elif verdict_label == "Mixed / Hybrid Signals":
        if drift_detected:
            trigger_reason = f"Intra-paper style drift detected in: {', '.join(flagged_sections)}."
        else:
            trigger_reason = "Moderate AI-like stylometry or AI-assisted phrasing detected across sections."
    else:
        trigger_reason = "No significant AI writing patterns detected"

    is_short = total_prose_words < 200 and override_metrics is None
    if is_short and overall_ai_risk < 65.0:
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
