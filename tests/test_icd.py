"""Tests cho ICD retrieval module (Milestone 3)."""

import pytest
from clinical_agent.icd import (
    retrieve_candidates_for_assessment,
    retrieve_icd_suggestions,
)
from clinical_agent.schemas import (
    ClinicalFact,
    ClinicalFactsOutput,
    FactEvidence,
    ICDEntry,
    Transcript,
    TranscriptSegment,
)


@pytest.fixture
def sample_catalog() -> list[ICDEntry]:
    return [
        ICDEntry(
            code="MOCK-J06.9",
            title_vi="Nhiễm trùng đường hô hấp trên cấp, không xác định",
            aliases=["viêm đường hô hấp trên", "nhiễm trùng đường hô hấp trên"],
            version="v1",
            is_mock=True,
        ),
        ICDEntry(
            code="MOCK-J02.9",
            title_vi="Viêm họng cấp, không xác định",
            aliases=["viêm họng cấp", "viêm họng"],
            version="v1",
            is_mock=True,
        ),
    ]


@pytest.fixture
def sample_transcript() -> Transcript:
    return Transcript(
        encounter_id="E01",
        language="vi",
        segments=[
            TranscriptSegment(turn_id="P01", speaker="patient", text="Tôi tự nghĩ tôi bị bệnh."),
            TranscriptSegment(turn_id="D01", speaker="doctor", text="Đánh giá viêm đường hô hấp trên."),
        ],
    )


def test_exact_alias_match(sample_catalog):
    fact = ClinicalFact(
        fact_id="F01",
        category="assessment",
        concept="viêm đường hô hấp trên",
        text="viêm đường hô hấp trên",
        assertion="present",
        temporality="current",
        evidence=[FactEvidence(turn_id="D01", quote="viêm đường hô hấp trên")],
    )
    sugg = retrieve_candidates_for_assessment(fact, sample_catalog)
    assert sugg.status == "matched"
    assert len(sugg.candidates) >= 1
    assert sugg.candidates[0].code == "MOCK-J06.9"
    assert sugg.candidates[0].score == 1.0
    assert sugg.requires_doctor_confirmation is True


def test_substring_and_fuzzy_match(sample_catalog):
    fact = ClinicalFact(
        fact_id="F01",
        category="assessment",
        concept="viêm họng",
        text="viêm họng nhẹ",
        assertion="present",
        temporality="current",
        evidence=[FactEvidence(turn_id="D01", quote="viêm họng")],
    )
    sugg = retrieve_candidates_for_assessment(fact, sample_catalog)
    assert sugg.status == "matched"
    codes = [c.code for c in sugg.candidates]
    assert "MOCK-J02.9" in codes


def test_below_threshold_no_match(sample_catalog):
    fact = ClinicalFact(
        fact_id="F01",
        category="assessment",
        concept="gãy xương đùi",
        text="gãy xương đùi",
        assertion="present",
        temporality="current",
        evidence=[FactEvidence(turn_id="D01", quote="gãy xương đùi")],
    )
    sugg = retrieve_candidates_for_assessment(fact, sample_catalog, min_score=0.7)
    assert sugg.status == "no_confident_match"
    assert len(sugg.candidates) == 0


def test_retrieve_icd_suggestions_no_assessment(sample_catalog, sample_transcript):
    facts = ClinicalFactsOutput(
        facts=[
            ClinicalFact(
                fact_id="F01",
                category="symptom",
                concept="ho",
                text="ho",
                assertion="present",
                temporality="current",
                evidence=[FactEvidence(turn_id="P01", quote="tôi bị bệnh")],
            )
        ]
    )
    res = retrieve_icd_suggestions(facts, sample_transcript, sample_catalog)
    assert res.status == "no_assessment"
    assert len(res.suggestions) == 0


def test_patient_self_diagnosis_not_used_for_icd(sample_catalog, sample_transcript):
    facts = ClinicalFactsOutput(
        facts=[
            ClinicalFact(
                fact_id="F01",
                category="other",
                concept="viêm họng",
                text="bệnh nhân tự đoán viêm họng",
                assertion="uncertain",
                temporality="current",
                evidence=[FactEvidence(turn_id="P01", quote="tôi bị bệnh")],
            )
        ]
    )
    res = retrieve_icd_suggestions(facts, sample_transcript, sample_catalog)
    assert res.status == "no_assessment"
    assert len(res.suggestions) == 0
