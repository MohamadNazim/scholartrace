from __future__ import annotations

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

_gpt2_model = None
_gpt2_tokenizer = None
_gpt2_load_failed = False

_roberta_pipe = None
_roberta_load_failed = False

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


def _get_gpt2():
    global _gpt2_model, _gpt2_tokenizer, _gpt2_load_failed
    if _gpt2_load_failed:
        return None, None
    if _gpt2_model is not None and _gpt2_tokenizer is not None:
        return _gpt2_tokenizer, _gpt2_model
    try:
        from transformers import AutoModelForCausalLM, AutoTokenizer

        try:
            _gpt2_tokenizer = AutoTokenizer.from_pretrained("gpt2", local_files_only=True)
            _gpt2_model = AutoModelForCausalLM.from_pretrained("gpt2", local_files_only=True)
            _gpt2_model.eval()
            return _gpt2_tokenizer, _gpt2_model
        except Exception:
            pass

        def _download_with_limit():
            tok = AutoTokenizer.from_pretrained("gpt2")
            mdl = AutoModelForCausalLM.from_pretrained("gpt2")
            mdl.eval()
            return tok, mdl

        pool = ThreadPoolExecutor(max_workers=1)
        try:
            fut = pool.submit(_download_with_limit)
            _gpt2_tokenizer, _gpt2_model = fut.result(timeout=15.0)
        finally:
            pool.shutdown(wait=False, cancel_futures=True)
        return _gpt2_tokenizer, _gpt2_model
    except Exception:
        _gpt2_load_failed = True
        return None, None


def _get_neural_detector():
    """Load local Hello-SimpleAI/chatgpt-detector-roberta classifier with bounded timeout."""
    global _roberta_pipe, _roberta_load_failed
    if _roberta_load_failed:
        return None
    if _roberta_pipe is not None:
        return _roberta_pipe
    try:
        from transformers import pipeline

        try:
            _roberta_pipe = pipeline(
                "text-classification",
                model="Hello-SimpleAI/chatgpt-detector-roberta",
                tokenizer="Hello-SimpleAI/chatgpt-detector-roberta",
                local_files_only=True,
                truncation=True,
                max_length=512,
            )
            return _roberta_pipe
        except Exception:
            pass

        def _download_roberta():
            return pipeline(
                "text-classification",
                model="Hello-SimpleAI/chatgpt-detector-roberta",
                tokenizer="Hello-SimpleAI/chatgpt-detector-roberta",
                truncation=True,
                max_length=512,
            )

        pool = ThreadPoolExecutor(max_workers=1)
        try:
            _roberta_pipe = pool.submit(_download_roberta).result(timeout=15.0)
            return _roberta_pipe
        finally:
            pool.shutdown(wait=False, cancel_futures=True)
    except Exception:
        _roberta_load_failed = True
        return None


def _score_neural_ai_prob(text: str) -> Optional[float]:
    """Return 0-100 AI probability from chatgpt-detector-roberta averaged across chunks."""
    pipe = _get_neural_detector()
    if pipe is None:
        return None
    clean = re.sub(r"\[MASKED_(?:EQ|TOKEN|QUOTE)\]", "", text).strip()
    words = clean.split()
    if len(words) < 10:
        return None
    chunks = [" ".join(words[i : i + 250]) for i in range(0, len(words), 250)]
    probs: List[float] = []
    for ch in chunks[:4]:
        try:
            res = pipe(ch)[0]
            label = str(res.get("label", "")).lower()
            score = float(res.get("score", 0.5))
            ai_p = score if ("chatgpt" in label or "ai" in label or "fake" in label or "1" in label) else (1.0 - score)
            probs.append(ai_p * 100.0)
        except Exception:
            continue
    if not probs:
        return None
    return float(np.mean(probs))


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


def _compute_gpt2_perplexity(text: str) -> Tuple[float, bool]:
    """Compute 512-token sliding-window perplexity via local model, with calibrated fallback."""
    clean = re.sub(r"\[MASKED_(?:EQ|TOKEN|QUOTE)\]", "token", text).strip()
    tokenizer, model = _get_gpt2()
    if tokenizer is None or model is None:
        ttr = _compute_lexical_diversity(clean)
        burst = _compute_burstiness(clean)
        cliches, _ = _count_cliches(clean)
        approx_ppl = 18.0 + ttr * 34.0 + burst * 2.6 - cliches * 3.5
        approx_ppl = max(14.0, min(95.0, approx_ppl))
        return round(approx_ppl, 2), False

    import torch

    encodings = tokenizer(clean, return_tensors="pt", truncation=False)
    input_ids = encodings.input_ids
    seq_len = input_ids.size(1)
    if seq_len < 4:
        return 38.0, True

    max_length = 512
    stride = 256
    nlls = []
    prev_end_loc = 0

    with torch.no_grad():
        for begin_loc in range(0, seq_len, stride):
            end_loc = min(begin_loc + max_length, seq_len)
            trg_len = end_loc - prev_end_loc
            chunk_ids = input_ids[:, begin_loc:end_loc]
            target_ids = chunk_ids.clone()
            target_ids[:, :-trg_len] = -100
            outputs = model(chunk_ids, labels=target_ids)
            neg_log_likelihood = outputs.loss
            if not torch.isnan(neg_log_likelihood):
                nlls.append(neg_log_likelihood)
            prev_end_loc = end_loc
            if end_loc == seq_len:
                break

    if not nlls:
        return 38.0, True
    mean_nll = torch.stack(nlls).mean()
    ppl = float(torch.exp(mean_nll).clamp(max=500.0).item())
    return round(ppl, 2), True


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


def analyze_ai_stylometry(
    sections: List[ParsedSection],
    override_metrics: Optional[List[Dict[str, float]]] = None,
    use_neural: bool = True,
) -> AIStylometryResult:
    """
    Ensemble AI detection blending Stylometry (GPT-2 perplexity, burstiness, clichés, intra-paper drift)
    with local Neural Classifier (chatgpt-detector-roberta when available).
    Excludes administrative/non-prose sections and sections < 80 prose words from drift scoring.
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
            trigger_reason="Insufficient prose (< 80 words) for reliable AI stylometry.",
        )

    # Count clichés across all non-admin body prose; use >= 80w sections for per-section drift,
    # falling back to >= 40w body sections for global floor if fewer than 2 sections reach 80w.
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
    neural_scores: List[float] = []
    used_gpt2 = True

    if override_metrics is not None:
        for idx, m in enumerate(override_metrics):
            sec_name = str(m.get("section", f"Section {idx+1}"))
            wc = int(m.get("word_count", 150))
            ppl = float(m.get("perplexity", 48.0))
            burst = float(m.get("burstiness", 6.0))
            lex = float(m.get("lexical_diversity", 0.55))
            metrics.append(
                SectionStyleMetric(
                    section=sec_name,
                    word_count=wc,
                    perplexity=round(ppl, 2),
                    burstiness=round(burst, 2),
                    lexical_diversity=round(lex, 3),
                )
            )
    else:
        for sec in eval_sections:
            ppl, is_gpt2 = _compute_gpt2_perplexity(sec.masked_text)
            used_gpt2 = used_gpt2 and is_gpt2
            burst = round(_compute_burstiness(sec.masked_text), 2)
            lex = round(_compute_lexical_diversity(sec.masked_text), 3)
            if use_neural:
                n_prob = _score_neural_ai_prob(sec.masked_text)
                if n_prob is not None:
                    neural_scores.append(n_prob)
            metrics.append(
                SectionStyleMetric(
                    section=sec.name,
                    word_count=sec.word_count,
                    perplexity=ppl,
                    burstiness=burst,
                    lexical_diversity=lex,
                )
            )

    if not metrics:
        return AIStylometryResult(
            ai_status="insufficient_text",
            ai_risk_score=None,
            trigger_reason="No substantive prose sections available for AI stylometry.",
        )

    ppls = np.array([m.perplexity for m in metrics], dtype=float)
    bursts = np.array([m.burstiness for m in metrics], dtype=float)

    mean_ppl = float(np.mean(ppls))
    std_ppl = float(np.std(ppls))
    mean_burst = float(np.mean(bursts))
    std_burst = float(np.std(bursts))

    drift_detected = False
    flagged_sections: List[str] = []

    if total_prose_words >= 250 or override_metrics is not None:
        for idx_m, m in enumerate(metrics):
            z_ppl = (m.perplexity - mean_ppl) / std_ppl if std_ppl > 1e-6 else 0.0
            z_burst = (m.burstiness - mean_burst) / std_burst if std_burst > 1e-6 else 0.0
            m.z_perplexity = round(float(z_ppl), 2)
            m.z_burstiness = round(float(z_burst), 2)

            sec_neural = neural_scores[idx_m] if idx_m < len(neural_scores) else None
            healthy_human = m.burstiness >= 8.0 and m.lexical_diversity >= 0.55

            # Corroboration rule: do NOT flag solely on perplexity Z-score when section has healthy
            # human burstiness (>= 8.0) and lexical diversity (>= 0.55); require low burstiness (< 5.5)
            # or elevated neural probability (>= 65.0) to corroborate low perplexity.
            ppl_drift = std_ppl > 1e-6 and z_ppl < -1.5
            corroborated_by_burst = m.burstiness < 5.5 or (std_burst > 1e-6 and z_burst < -1.5)
            corroborated_by_neural = sec_neural is not None and sec_neural >= 65.0

            reasons = []
            if ppl_drift and (corroborated_by_burst or corroborated_by_neural) and not healthy_human:
                reasons.append(f"Perplexity dropped {abs(z_ppl):.2f} SD below paper mean")
            if std_burst > 1e-6 and z_burst < -1.5 and m.burstiness < 5.5:
                reasons.append(f"Burstiness dropped {abs(z_burst):.2f} SD below paper mean")

            # Only flag single-section AI drift on substantive sections (>= 80 words)
            sec_cliches = _count_cliches(eval_sections[idx_m].masked_text)[0] if idx_m < len(eval_sections) else 0
            if sec_cliches >= 3 and len(metrics) >= 3:
                reasons.append(f"Concentrated synthetic phrasing ({sec_cliches} cliché markers)")

            if reasons and m.word_count >= 80:
                m.flagged_drift = True
                m.reason = "; ".join(reasons)
                drift_detected = True
                flagged_sections.append(m.section)

    sections_with_cliches = sum(1 for sec in eval_sections if _count_cliches(sec.masked_text)[0] >= 1)
    floor_by_metrics = len(metrics) >= 2 and mean_ppl < 42.0 and mean_burst < 5.5
    floor_by_cliches = cliche_count >= 4 and (len(metrics) <= 2 or sections_with_cliches >= 2)
    paper_wide_ai_risk = floor_by_metrics or floor_by_cliches

    ai_highlight_spans: List[AIHighlightSpan] = []

    if paper_wide_ai_risk:
        for m in metrics:
            if m.perplexity < 42.0 or m.burstiness < 5.0 or floor_by_cliches:
                m.flagged_drift = True
                if not m.reason:
                    m.reason = "Matches global synthetic stylometric floor / cliché density"

        span_counter = 0
        for sec in eval_sections:
            for sent in _split_sentences(sec.masked_text):
                c_cnt, _ = _count_cliches(sent)
                if c_cnt >= 1 or (floor_by_metrics and len(ai_highlight_spans) < 6):
                    span_counter += 1
                    ai_highlight_spans.append(
                        AIHighlightSpan(
                            id=f"ai-{span_counter}",
                            section=sec.name,
                            span_text=sent,
                            reason="LLM cliché / uniform synthetic cadence" if c_cnt >= 1 else "Low-perplexity uniform cadence",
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
        trigger_reason = f"Global stylometric floor triggered ({'; '.join(trigger_parts)})."
    elif drift_detected:
        trigger_reason = f"Intra-paper style drift detected in: {', '.join(flagged_sections)} (> 1.5 SD below baseline)."
        total_scored_prose_words = max(1, sum(m.word_count for m in metrics))
        flagged_words = sum(m.word_count for m in metrics if m.flagged_drift)
        flagged_word_ratio = flagged_words / total_scored_prose_words
        base_classifier_risk = (
            min(25.0, float(np.mean(neural_scores)) * 0.35 + cliche_count * 1.5)
            if neural_scores
            else min(18.0, 6.0 + cliche_count * 2.0)
        )
        stylometry_score = min(95.0, base_classifier_risk + flagged_word_ratio * 65.0)
        for sec in eval_sections:
            if sec.name in flagged_sections:
                sents = _split_sentences(sec.masked_text)
                if sents:
                    ai_highlight_spans.append(
                        AIHighlightSpan(
                            id=f"ai-{len(ai_highlight_spans) + 1}",
                            section=sec.name,
                            span_text=sents[0],
                            reason="Section-level stylometric drift (>1.5 SD below baseline)",
                        )
                    )
    else:
        trigger_reason = "Consistent authorial voice; no global floor or intra-paper drift triggered."
        stylometry_score = max(4.0, min(19.0, 6.0 + cliche_count * 2.5 + max(0.0, 42.0 - min(mean_ppl, 42.0)) * 0.4))

    # Blend 50% neural + 50% stylometry for global/consistent cases; word-weighted drift already incorporates base risk
    if drift_detected and not paper_wide_ai_risk:
        blended = stylometry_score
    elif neural_scores:
        mean_neural = float(np.mean(neural_scores))
        blended = 0.50 * mean_neural + 0.50 * stylometry_score
    else:
        blended = stylometry_score

    # ESL protection: dampen by 20% when author voice is consistent across 3+ sections
    if len(metrics) >= 3 and not drift_detected and not paper_wide_ai_risk:
        blended *= 0.80

    # Suppress purple section noise below 12% AI risk when global floor is not triggered
    if blended < 12.0 and not paper_wide_ai_risk:
        drift_detected = False
        for m in metrics:
            m.flagged_drift = False
            m.reason = None
        ai_highlight_spans = []
        trigger_reason = "No significant AI writing patterns detected"

    is_short = total_prose_words < 250 and override_metrics is None
    if is_short:
        ai_status = "short_text_low_confidence"
        trigger_reason = f"Short text (lower confidence) — {trigger_reason}"
    else:
        ai_status = "analyzed" if used_gpt2 else "fallback_heuristic"

    return AIStylometryResult(
        ai_status=ai_status,  # type: ignore[arg-type]
        ai_risk_score=round(float(blended), 1),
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
