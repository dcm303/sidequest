"""Tests cho Pydantic schemas và grounding validation functions (Milestone 3.1)."""

import pytest
from pydantic import ValidationError

from clinical_agent.schemas import (
    Transcript,
    TranscriptSegment,
    FactEvidence,
    ClinicalFact,
    ClinicalFactsOutput,
    SOAPSectionItem,
    SOAPOutput,
    validate_fact_references,
    validate_soap_references,
    CompletenessRule,
    CompletenessTemplate,
    MissingField,
    MissingFieldsOutput,
    ClarificationQuestion,
    ClarificationQuestionsOutput,
    MockClarificationAnswer,
    MockClarificationAnswers,
    AssessmentICDEligibility,
    ICDEligibilityOutput,
    ICDCandidate,
    AssessmentICDSuggestion,
    ICDSuggestionsOutput,
)


# ---------------------------------------------------------------------------
# Transcript & TranscriptSegment
# ---------------------------------------------------------------------------

def test_transcript_segment_valid():
    seg = TranscriptSegment(turn_id="P01", speaker="patient", text="Ho khan.")
    assert seg.speaker == "patient"


def test_transcript_language_invalid():
    with pytest.raises(ValidationError):
        Transcript(
            encounter_id="ENC-001",
            language="en",
            segments=[TranscriptSegment(turn_id="P01", speaker="patient", text="Hello")],
        )


def test_transcript_segment_text_empty():
    with pytest.raises(ValidationError):
        TranscriptSegment(turn_id="P01", speaker="patient", text="")


def test_transcript_segment_text_whitespace_only():
    with pytest.raises(ValidationError):
        TranscriptSegment(turn_id="P01", speaker="patient", text="   ")


def test_transcript_segment_turn_id_whitespace_only():
    with pytest.raises(ValidationError):
        TranscriptSegment(turn_id="   ", speaker="patient", text="Ho khan.")


def test_transcript_segments_empty():
    with pytest.raises(ValidationError):
        Transcript(encounter_id="ENC-001", language="vi", segments=[])


def test_transcript_duplicate_turn_ids():
    with pytest.raises(ValidationError, match="Duplicate turn_id"):
        Transcript(
            encounter_id="ENC-001",
            language="vi",
            segments=[
                TranscriptSegment(turn_id="P01", speaker="patient", text="Ho khan."),
                TranscriptSegment(turn_id="P01", speaker="doctor", text="Không sốt."),
            ],
        )


# ---------------------------------------------------------------------------
# ClinicalFact & ClinicalFactsOutput
# ---------------------------------------------------------------------------

def test_clinical_fact_enriched_valid():
    fact = ClinicalFact(
        fact_id="F001",
        category="symptom",
        concept="ho",
        text="ho khan 3 ngày",
        assertion="present",
        temporality="current",
        evidence=[FactEvidence(turn_id="P01", quote="ho khan")],
        assessment_type=None,
    )
    assert fact.concept == "ho"


def test_clinical_fact_assessment_requires_assessment_type():
    with pytest.raises(ValidationError, match="requires an assessment_type"):
        ClinicalFact(
            fact_id="F001",
            category="assessment",
            concept="viêm họng",
            text="viêm họng cấp",
            assertion="present",
            temporality="current",
            evidence=[FactEvidence(turn_id="D01", quote="viêm họng cấp")],
            assessment_type=None,
        )


def test_clinical_fact_non_assessment_rejects_assessment_type():
    with pytest.raises(ValidationError, match="must have assessment_type=None"):
        ClinicalFact(
            fact_id="F001",
            category="symptom",
            concept="ho",
            text="ho khan",
            assertion="present",
            temporality="current",
            evidence=[FactEvidence(turn_id="P01", quote="ho khan")],
            assessment_type="confirmed_diagnosis",
        )


def test_clinical_fact_whitespace_only_concept():
    with pytest.raises(ValidationError):
        ClinicalFact(
            fact_id="F001",
            category="symptom",
            concept="   ",
            text="ho khan",
            assertion="present",
            temporality="current",
            evidence=[FactEvidence(turn_id="P01", quote="ho khan")],
        )


def test_clinical_fact_evidence_empty():
    with pytest.raises(ValidationError):
        ClinicalFact(
            fact_id="F001",
            category="symptom",
            concept="ho",
            text="ho khan",
            assertion="present",
            temporality="current",
            evidence=[],
        )


def test_clinical_facts_output_duplicate_fact_ids():
    fact1 = ClinicalFact(
        fact_id="F001",
        category="symptom",
        concept="ho",
        text="ho khan",
        assertion="present",
        temporality="current",
        evidence=[FactEvidence(turn_id="P01", quote="ho khan")],
    )
    fact2 = ClinicalFact(
        fact_id="F001",
        category="symptom",
        concept="sốt",
        text="không sốt",
        assertion="negated",
        temporality="current",
        evidence=[FactEvidence(turn_id="P01", quote="không sốt")],
    )
    with pytest.raises(ValidationError, match="Duplicate fact_id"):
        ClinicalFactsOutput(facts=[fact1, fact2])


# ---------------------------------------------------------------------------
# Grounding validation — Facts
# ---------------------------------------------------------------------------

def _make_transcript() -> Transcript:
    return Transcript(
        encounter_id="ENC-001",
        language="vi",
        segments=[
            TranscriptSegment(turn_id="P01", speaker="patient", text="Tôi bị ho khan khoảng ba ngày và không sốt."),
            TranscriptSegment(turn_id="D01", speaker="doctor", text="Nhiệt độ 37,2 độ C. Khám phổi không ran."),
            TranscriptSegment(turn_id="D02", speaker="doctor", text="Đánh giá viêm đường hô hấp trên. Theo dõi tại nhà."),
        ],
    )


def _make_facts_output() -> ClinicalFactsOutput:
    return ClinicalFactsOutput(
        facts=[
            ClinicalFact(
                fact_id="F001",
                category="symptom",
                concept="ho",
                text="ho khan ba ngày",
                assertion="present",
                temporality="current",
                evidence=[FactEvidence(turn_id="P01", quote="ho khan khoảng ba ngày")],
            ),
            ClinicalFact(
                fact_id="F002",
                category="vital_sign",
                concept="nhiệt độ",
                text="37,2 độ C",
                assertion="present",
                temporality="current",
                evidence=[FactEvidence(turn_id="D01", quote="Nhiệt độ 37,2 độ C")],
            ),
            ClinicalFact(
                fact_id="F003",
                category="assessment",
                concept="viêm đường hô hấp trên",
                text="viêm đường hô hấp trên",
                assertion="present",
                temporality="current",
                evidence=[FactEvidence(turn_id="D02", quote="viêm đường hô hấp trên")],
                assessment_type="confirmed_diagnosis",
            ),
            ClinicalFact(
                fact_id="F004",
                category="plan",
                concept="theo dõi tại nhà",
                text="theo dõi tại nhà",
                assertion="present",
                temporality="planned",
                evidence=[FactEvidence(turn_id="D02", quote="Theo dõi tại nhà")],
            ),
        ]
    )


def test_validate_fact_references_nonexistent_turn():
    transcript = _make_transcript()
    facts = ClinicalFactsOutput(
        facts=[
            ClinicalFact(
                fact_id="F001",
                category="symptom",
                concept="ho",
                text="ho khan",
                assertion="present",
                temporality="current",
                evidence=[FactEvidence(turn_id="P99", quote="ho khan")],
            )
        ]
    )
    with pytest.raises(ValueError, match="không tồn tại"):
        validate_fact_references(facts, transcript)


def test_validate_fact_references_quote_not_found():
    transcript = _make_transcript()
    facts = ClinicalFactsOutput(
        facts=[
            ClinicalFact(
                fact_id="F001",
                category="symptom",
                concept="ho",
                text="đau ngực dữ dội",
                assertion="present",
                temporality="current",
                evidence=[FactEvidence(turn_id="P01", quote="đau ngực dữ dội")],
            )
        ]
    )
    with pytest.raises(ValueError, match="không xuất hiện"):
        validate_fact_references(facts, transcript)


def test_validate_fact_references_assessment_from_patient():
    transcript = _make_transcript()
    facts = ClinicalFactsOutput(
        facts=[
            ClinicalFact(
                fact_id="F001",
                category="assessment",
                concept="viêm họng",
                text="viêm họng",
                assertion="present",
                temporality="current",
                evidence=[FactEvidence(turn_id="P01", quote="ho khan")],
                assessment_type="confirmed_diagnosis",
            )
        ]
    )
    with pytest.raises(ValueError, match="không phải của bác sĩ"):
        validate_fact_references(facts, transcript)


def test_validate_fact_references_plan_from_patient():
    transcript = _make_transcript()
    facts = ClinicalFactsOutput(
        facts=[
            ClinicalFact(
                fact_id="F001",
                category="plan",
                concept="nghỉ ngơi",
                text="nghỉ ngơi",
                assertion="present",
                temporality="planned",
                evidence=[FactEvidence(turn_id="P01", quote="ho khan")],
            )
        ]
    )
    with pytest.raises(ValueError, match="không phải của bác sĩ"):
        validate_fact_references(facts, transcript)


# ---------------------------------------------------------------------------
# Grounding validation — SOAP Note
# ---------------------------------------------------------------------------

def test_validate_soap_subjective_valid():
    facts = _make_facts_output()
    soap = SOAPOutput(
        subjective=[SOAPSectionItem(text="Bệnh nhân ho khan.", fact_ids=["F001"])],
        objective=[],
        assessment=[],
        plan=[],
        disclaimer="Bản nháp do AI tạo.",
    )
    validate_soap_references(soap, facts)


def test_validate_soap_subjective_invalid_category():
    facts = _make_facts_output()
    soap = SOAPOutput(
        subjective=[SOAPSectionItem(text="Nhiệt độ.", fact_ids=["F002"])],  # vital_sign in subjective
        objective=[],
        assessment=[],
        plan=[],
        disclaimer="Bản nháp do AI tạo.",
    )
    with pytest.raises(ValueError, match="không hợp lệ cho section này"):
        validate_soap_references(soap, facts)


def test_validate_soap_objective_valid():
    facts = _make_facts_output()
    soap = SOAPOutput(
        subjective=[],
        objective=[SOAPSectionItem(text="Nhiệt độ 37.2°C.", fact_ids=["F002"])],
        assessment=[],
        plan=[],
        disclaimer="Bản nháp do AI tạo.",
    )
    validate_soap_references(soap, facts)


def test_validate_soap_objective_invalid_category():
    facts = _make_facts_output()
    soap = SOAPOutput(
        subjective=[],
        objective=[SOAPSectionItem(text="Ho khan.", fact_ids=["F001"])],  # symptom in objective
        assessment=[],
        plan=[],
        disclaimer="Bản nháp do AI tạo.",
    )
    with pytest.raises(ValueError, match="không hợp lệ cho section này"):
        validate_soap_references(soap, facts)


def test_validate_soap_assessment_plan_valid():
    facts = _make_facts_output()
    soap = SOAPOutput(
        subjective=[],
        objective=[],
        assessment=[SOAPSectionItem(text="Viêm hô hấp trên.", fact_ids=["F003"])],
        plan=[SOAPSectionItem(text="Theo dõi nhà.", fact_ids=["F004"])],
        disclaimer="Bản nháp do AI tạo.",
    )
    validate_soap_references(soap, facts)


# ---------------------------------------------------------------------------
# Milestone 3.1 Schema Tests
# ---------------------------------------------------------------------------

def test_completeness_template_duplicate_field():
    r1 = CompletenessRule(
        field="assessment",
        satisfied_by_categories=["assessment"],
        severity="blocking",
        required_source="doctor",
        question_hint="hint",
    )
    r2 = CompletenessRule(
        field="assessment",
        satisfied_by_categories=["assessment"],
        severity="blocking",
        required_source="doctor",
        question_hint="hint 2",
    )
    with pytest.raises(ValidationError, match="Duplicate field"):
        CompletenessTemplate(
            template_id="t1",
            encounter_type="general",
            description="desc",
            rules=[r1, r2],
        )


def test_assessment_icd_suggestion_matched_no_candidates():
    with pytest.raises(ValidationError, match="Status 'matched' requires at least one candidate"):
        AssessmentICDSuggestion(
            assessment_fact_id="F01",
            assessment_text="viêm họng",
            assessment_type="confirmed_diagnosis",
            status="matched",
            candidates=[],
        )


def test_assessment_icd_suggestion_no_match_with_candidates():
    c = ICDCandidate(
        record_id="REC-001",
        code="J02.9",
        code_normalized="J029",
        name_vi="Viêm họng cấp",
        name_en="Acute pharyngitis",
        record_type="detailed_code",
        level=2,
        score=0.9,
        matched_field="name_vi",
        matched_text="Viêm họng cấp",
    )
    with pytest.raises(ValidationError, match="Status 'no_confident_match' must not contain candidates"):
        AssessmentICDSuggestion(
            assessment_fact_id="F01",
            assessment_text="viêm họng",
            assessment_type="confirmed_diagnosis",
            status="no_confident_match",
            candidates=[c],
        )


def test_icd_suggestions_output_no_assessment_with_candidates():
    sugg = AssessmentICDSuggestion(
        assessment_fact_id="F01",
        assessment_text="viêm họng",
        assessment_type="confirmed_diagnosis",
        status="matched",
        candidates=[
            ICDCandidate(
                record_id="REC-001",
                code="J02.9",
                code_normalized="J029",
                name_vi="Viêm họng cấp",
                name_en="Acute pharyngitis",
                record_type="detailed_code",
                level=2,
                score=0.9,
                matched_field="name_vi",
                matched_text="Viêm họng cấp",
            )
        ],
    )
    with pytest.raises(ValidationError, match="must not contain candidates in suggestions"):
        ICDSuggestionsOutput(
            status="no_assessment",
            suggestions=[sugg],
        )
