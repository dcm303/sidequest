"""Deterministic mock ICD catalog retrieval module (Milestone 3)."""

import re
from difflib import SequenceMatcher
from clinical_agent.schemas import (
    AssessmentICDSuggestion,
    ClinicalFact,
    ClinicalFactsOutput,
    ICDCandidate,
    ICDEntry,
    ICDSuggestionsOutput,
    Transcript,
)


def _normalize_text(text: str) -> str:
    """Normalize text cho matching (casefold, remove punctuation, strip whitespace)."""
    text_clean = re.sub(r"[^\w\s]", " ", text.casefold())
    return " ".join(text_clean.split())


def _calculate_match_score(query: str, target: str) -> float:
    norm_query = _normalize_text(query)
    norm_target = _normalize_text(target)

    if not norm_query or not norm_target:
        return 0.0

    if norm_query == norm_target:
        return 1.0

    if norm_query in norm_target or norm_target in norm_query:
        return 0.9

    seq_score = SequenceMatcher(None, norm_query, norm_target).ratio()
    q_tokens = set(norm_query.split())
    t_tokens = set(norm_target.split())
    union = q_tokens | t_tokens
    intersection = q_tokens & t_tokens
    jaccard = len(intersection) / len(union) if union else 0.0

    return 0.6 * seq_score + 0.4 * jaccard


def retrieve_candidates_for_assessment(
    assessment_fact: ClinicalFact,
    catalog: list[ICDEntry],
    *,
    top_k: int = 3,
    min_score: float = 0.60,
) -> AssessmentICDSuggestion:
    """Retrieve top ICD candidates cho một assessment fact."""
    query = assessment_fact.concept
    candidates: list[ICDCandidate] = []

    for entry in catalog:
        best_score = 0.0
        best_term = ""

        # Match với title_vi
        score_title = _calculate_match_score(query, entry.title_vi)
        if score_title > best_score:
            best_score = score_title
            best_term = entry.title_vi

        # Match với aliases
        for alias in entry.aliases:
            score_alias = _calculate_match_score(query, alias)
            if score_alias > best_score:
                best_score = score_alias
                best_term = alias

        if best_score >= min_score:
            candidates.append(
                ICDCandidate(
                    code=entry.code,
                    title_vi=entry.title_vi,
                    score=round(best_score, 4),
                    matched_term=best_term,
                    version=entry.version,
                    is_mock=True,
                )
            )

    # Sắp xếp giảm dần theo score
    candidates.sort(key=lambda c: c.score, reverse=True)
    top_candidates = candidates[:top_k]

    status = "matched" if len(top_candidates) > 0 else "no_confident_match"
    return AssessmentICDSuggestion(
        assessment_fact_id=assessment_fact.fact_id,
        query=query,
        status=status,
        candidates=top_candidates,
        requires_doctor_confirmation=True,
    )


def retrieve_icd_suggestions(
    facts_output: ClinicalFactsOutput,
    transcript: Transcript,
    catalog: list[ICDEntry],
    *,
    top_k: int = 3,
    min_score: float = 0.60,
) -> ICDSuggestionsOutput:
    """Retrieve ICD suggestions cho tất cả doctor-sourced assessment facts."""
    segment_by_id = {seg.turn_id: seg for seg in transcript.segments}

    doctor_assessment_facts = []
    for fact in facts_output.facts:
        if fact.category == "assessment":
            is_doctor = True
            for ev in fact.evidence:
                seg = segment_by_id.get(ev.turn_id)
                if seg is None or seg.speaker != "doctor":
                    is_doctor = False
                    break
            if is_doctor:
                doctor_assessment_facts.append(fact)

    if not doctor_assessment_facts:
        return ICDSuggestionsOutput(
            status="no_assessment",
            suggestions=[],
        )

    suggestions: list[AssessmentICDSuggestion] = []
    has_any_match = False

    for fact in doctor_assessment_facts:
        sugg = retrieve_candidates_for_assessment(
            fact, catalog, top_k=top_k, min_score=min_score
        )
        if sugg.status == "matched":
            has_any_match = True
        suggestions.append(sugg)

    overall_status = "matched" if has_any_match else "no_confident_match"
    return ICDSuggestionsOutput(
        status=overall_status,
        suggestions=suggestions,
    )
