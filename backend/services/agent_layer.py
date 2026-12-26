from __future__ import annotations

import json
import os
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeout
from typing import Any, Dict, List, Optional, TypedDict

import httpx
from langgraph.graph import END, StateGraph

from models.schemas import (
    AgentLayerResult,
    AgentSpanAnalysis,
    PlagiarismMatch,
)

NODE_TIMEOUT_SECONDS = 15.0


class AgentGraphState(TypedDict):
    spans: List[Dict[str, Any]]
    provider: str
    model_name: str
    paraphrase_notes: Dict[str, str]
    claim_notes: Dict[str, str]
    remediation_notes: Dict[str, Dict[str, Any]]
    error: Optional[str]


def _call_llm_json(prompt: str, provider: str, model_name: str) -> Dict[str, Any]:
    """Call Ollama or Gemini with strict JSON output and 15s timeout."""
    if provider == "ollama":
        ollama_url = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/")
        with httpx.Client(timeout=NODE_TIMEOUT_SECONDS) as client:
            resp = client.post(
                f"{ollama_url}/api/generate",
                json={
                    "model": model_name,
                    "prompt": prompt,
                    "format": "json",
                    "stream": False,
                },
            )
            resp.raise_for_status()
            raw = resp.json().get("response", "{}")
            return json.loads(raw)

    if provider == "gemini":
        api_key = os.getenv("GEMINI_API_KEY", "").strip()
        if not api_key:
            raise RuntimeError("GEMINI_API_KEY not set")
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=api_key)

        def _invoke():
            return client.models.generate_content(
                model=model_name,
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    temperature=0.2,
                ),
            )

        pool = ThreadPoolExecutor(max_workers=1)
        try:
            fut = pool.submit(_invoke)
            response = fut.result(timeout=NODE_TIMEOUT_SECONDS)
        finally:
            pool.shutdown(wait=False, cancel_futures=True)
        return json.loads(response.text or "{}")

    raise ValueError(f"Unsupported provider: {provider}")


def _detect_llm_provider() -> Optional[tuple[str, str]]:
    """Detect configured Ollama or Gemini provider without blocking."""
    ollama_model = os.getenv("OLLAMA_MODEL", "").strip()
    if ollama_model:
        ollama_url = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/")
        try:
            with httpx.Client(timeout=2.0) as client:
                r = client.get(f"{ollama_url}/api/tags")
                if r.status_code == 200:
                    return ("ollama", ollama_model)
        except Exception:
            pass

    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
    if gemini_key:
        return ("gemini", os.getenv("GEMINI_MODEL", "gemini-2.5-flash"))

    return None


def _node_paraphrase_investigator(state: AgentGraphState) -> AgentGraphState:
    if state.get("error"):
        return state
    try:
        items_desc = [
            {
                "id": s["id"],
                "match_type": s["match_type"],
                "lexical_score": s["lexical_score"],
                "semantic_score": s["semantic_score"],
                "span": s["span_text"][:300],
                "source_title": s["source_title"],
            }
            for s in state["spans"]
        ]
        prompt = (
            "You are ParaphraseInvestigator. Analyze these flagged academic spans and return JSON "
            'mapping {"assessments": {"<id>": "<1-sentence assessment>"}}. '
            f"Spans: {json.dumps(items_desc)}"
        )
        data = _call_llm_json(prompt, state["provider"], state["model_name"])
        state["paraphrase_notes"] = {
            str(k): str(v) for k, v in (data.get("assessments") or {}).items()
        }
    except Exception as exc:
        state["error"] = f"ParaphraseInvestigator failed: {exc}"
    return state


def _node_claim_verifier(state: AgentGraphState) -> AgentGraphState:
    if state.get("error"):
        return state
    try:
        items_desc = [
            {
                "id": s["id"],
                "span": s["span_text"][:280],
                "source_title": s["source_title"],
                "source_doi": s.get("source_doi"),
            }
            for s in state["spans"]
        ]
        prompt = (
            "You are ClaimAbstractVerifier. Check whether each span's claim aligns with its matched "
            'source title/context. Return JSON {"claims": {"<id>": "<1-sentence alignment note>"}}. '
            f"Spans: {json.dumps(items_desc)}"
        )
        data = _call_llm_json(prompt, state["provider"], state["model_name"])
        state["claim_notes"] = {
            str(k): str(v) for k, v in (data.get("claims") or {}).items()
        }
    except Exception as exc:
        state["error"] = f"ClaimAbstractVerifier failed: {exc}"
    return state


def _node_remediation_coach(state: AgentGraphState) -> AgentGraphState:
    if state.get("error"):
        return state
    try:
        items_desc = [
            {
                "id": s["id"],
                "match_type": s["match_type"],
                "paraphrase_note": state["paraphrase_notes"].get(s["id"], ""),
                "claim_note": state["claim_notes"].get(s["id"], ""),
            }
            for s in state["spans"]
        ]
        prompt = (
            "You are RemediationCoach. Provide actionable academic revision advice for each span. "
            'Return JSON {"remediations": {"<id>": {"advice": "<1-2 sentences>", "confidence": 0.85}}}. '
            f"Items: {json.dumps(items_desc)}"
        )
        data = _call_llm_json(prompt, state["provider"], state["model_name"])
        state["remediation_notes"] = data.get("remediations") or {}
    except Exception as exc:
        state["error"] = f"RemediationCoach failed: {exc}"
    return state


def _build_deterministic_fallback(
    top_spans: List[PlagiarismMatch],
    reason: str,
) -> AgentLayerResult:
    analyses: List[AgentSpanAnalysis] = []
    for sp in top_spans:
        if sp.match_type == "verbatim":
            p_note = f"High lexical overlap ({sp.lexical_score:.2f}) indicates near-verbatim reuse from '{sp.source_title}'."
            r_adv = "Either enclose exact wording in quotation marks with a direct citation or rewrite the sentence in original prose."
            conf = 0.92
        else:
            p_note = f"High semantic similarity ({sp.semantic_score:.2f}) with low lexical overlap ({sp.lexical_score:.2f}) suggests close paraphrasing."
            r_adv = "Add explicit attribution to the primary source and synthesize the finding in your own analytical framing."
            conf = 0.84
        c_note = (
            f"Matched against '{sp.source_title}'"
            + (f" (DOI: {sp.source_doi})." if sp.source_doi else ".")
        )
        analyses.append(
            AgentSpanAnalysis(
                span_id=sp.id,
                paraphrase_assessment=p_note,
                claim_alignment=c_note,
                remediation_advice=r_adv,
                confidence=conf,
            )
        )
    return AgentLayerResult(
        agent_mode="deterministic_fallback",
        model_used=None,
        fallback_reason=reason,
        analyses=analyses,
    )


def run_agent_verification(
    matches: List[PlagiarismMatch],
    enable_agents: bool = True,
) -> AgentLayerResult:
    """Run 3-node LangGraph workflow on top 6 flagged spans, with 15s timeout and deterministic fallback."""
    top_spans = matches[:6]
    if not top_spans:
        return AgentLayerResult(
            agent_mode="deterministic_fallback",
            fallback_reason="No flagged plagiarism spans requiring agent review.",
            analyses=[],
        )

    if not enable_agents:
        return _build_deterministic_fallback(top_spans, "Multi-agent reasoning disabled by user.")

    detected = _detect_llm_provider()
    if detected is None:
        return _build_deterministic_fallback(
            top_spans,
            "No reachable Ollama instance (OLLAMA_MODEL) or GEMINI_API_KEY configured; using deterministic fallback.",
        )

    provider, model_name = detected

    graph = StateGraph(AgentGraphState)
    graph.add_node("ParaphraseInvestigator", _node_paraphrase_investigator)
    graph.add_node("ClaimAbstractVerifier", _node_claim_verifier)
    graph.add_node("RemediationCoach", _node_remediation_coach)

    graph.set_entry_point("ParaphraseInvestigator")
    graph.add_edge("ParaphraseInvestigator", "ClaimAbstractVerifier")
    graph.add_edge("ClaimAbstractVerifier", "RemediationCoach")
    graph.add_edge("RemediationCoach", END)

    app = graph.compile()
    init_state: AgentGraphState = {
        "spans": [s.model_dump() for s in top_spans],
        "provider": provider,
        "model_name": model_name,
        "paraphrase_notes": {},
        "claim_notes": {},
        "remediation_notes": {},
        "error": None,
    }

    try:
        final_state = app.invoke(init_state)
        if final_state.get("error"):
            return _build_deterministic_fallback(top_spans, str(final_state["error"]))

        analyses: List[AgentSpanAnalysis] = []
        for sp in top_spans:
            rem = final_state["remediation_notes"].get(sp.id, {})
            if not isinstance(rem, dict):
                rem = {}
            analyses.append(
                AgentSpanAnalysis(
                    span_id=sp.id,
                    paraphrase_assessment=final_state["paraphrase_notes"].get(
                        sp.id, f"Flagged as {sp.match_type} match."
                    ),
                    claim_alignment=final_state["claim_notes"].get(
                        sp.id, f"Aligned with {sp.source_title}."
                    ),
                    remediation_advice=str(
                        rem.get("advice", "Cite primary source and revise phrasing.")
                    ),
                    confidence=float(min(1.0, max(0.0, rem.get("confidence", 0.85)))),
                )
            )

        mode = "langgraph_ollama" if provider == "ollama" else "langgraph_gemini"
        return AgentLayerResult(
            agent_mode=mode,  # type: ignore[arg-type]
            model_used=model_name,
            analyses=analyses,
        )
    except (FuturesTimeout, Exception) as exc:
        return _build_deterministic_fallback(top_spans, f"Automated reasoning fallback: {exc}")
