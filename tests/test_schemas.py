"""Tests cho Pydantic schemas và grounding validation functions (Milestone 2)."""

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
    )
    assert fact.concept == "ho"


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


def test_validate_fact_references_nonexistent_turn():
    t = _make_transcript()
    facts = ClinicalFactsOutput(
        facts=[
            ClinicalFact(
                fact_id="F001",
                category="symptom",
                concept="ho",
                text="ho khan",
                assertion="present",
                temporality="current",
                evidence=[FactEvidence(turn_id="P999", quote="ho khan")],
            )
        ]
    )
    with pytest.raises(ValueError, match="không tồn tại"):
        validate_fact_references(facts, t)


def test_validate_fact_references_quote_not_found():
    t = _make_transcript()
    facts = ClinicalFactsOutput(
        facts=[
            ClinicalFact(
                fact_id="F001",
                category="symptom",
                concept="ho",
                text="ho khan",
                assertion="present",
                temporality="current",
                evidence=[FactEvidence(turn_id="P01", quote="đau bụng dai dẳng")],
            )
        ]
    )
    with pytest.raises(ValueError, match="không xuất hiện trong turn"):
        validate_fact_references(facts, t)


def test_validate_fact_references_normalized_quote_match():
    t = _make_transcript()
    facts = ClinicalFactsOutput(
        facts=[
            ClinicalFact(
                fact_id="F001",
                category="symptom",
                concept="ho",
                text="ho khan",
                assertion="present",
                temporality="current",
                evidence=[FactEvidence(turn_id="P01", quote="HO   KHAN")],
            )
        ]
    )
    validate_fact_references(facts, t)  # không raise


def test_validate_fact_references_assessment_from_patient():
    t = _make_transcript()
    facts = ClinicalFactsOutput(
        facts=[
            ClinicalFact(
                fact_id="F001",
                category="assessment",
                concept="viêm phổi",
                text="viêm phổi",
                assertion="present",
                temporality="current",
                evidence=[FactEvidence(turn_id="P01", quote="ho khan")],
            )
        ]
    )
    with pytest.raises(ValueError, match="không phải của bác sĩ"):
        validate_fact_references(facts, t)


def test_validate_fact_references_plan_from_patient():
    t = _make_transcript()
    facts = ClinicalFactsOutput(
        facts=[
            ClinicalFact(
                fact_id="F001",
                category="plan",
                concept="uống thuốc",
                text="uống thuốc",
                assertion="present",
                temporality="planned",
                evidence=[FactEvidence(turn_id="P01", quote="ho khan")],
            )
        ]
    )
    with pytest.raises(ValueError, match="không phải của bác sĩ"):
        validate_fact_references(facts, t)


# ---------------------------------------------------------------------------
# Grounding validation — SOAP
# ---------------------------------------------------------------------------

def _make_facts_output() -> ClinicalFactsOutput:
    return ClinicalFactsOutput(
        facts=[
            ClinicalFact(
                fact_id="F001",
                category="symptom",
                concept="ho",
                text="ho khan",
                assertion="present",
                temporality="current",
                evidence=[FactEvidence(turn_id="P01", quote="ho khan")],
            ),
            ClinicalFact(
                fact_id="F002",
                category="vital_sign",
                concept="nhiệt độ",
                text="37,2 độ C",
                assertion="present",
                temporality="current",
                evidence=[FactEvidence(turn_id="D01", quote="37,2 độ C")],
            ),
            ClinicalFact(
                fact_id="F003",
                category="assessment",
                concept="viêm hô hấp",
                text="viêm hô hấp trên",
                assertion="present",
                temporality="current",
                evidence=[FactEvidence(turn_id="D02", quote="viêm đường hô hấp trên")],
            ),
            ClinicalFact(
                fact_id="F004",
                category="plan",
                concept="theo dõi",
                text="theo dõi tại nhà",
                assertion="present",
                temporality="planned",
                evidence=[FactEvidence(turn_id="D02", quote="Theo dõi tại nhà")],
            ),
        ]
    )


def test_validate_soap_subjective_valid():
    facts = _make_facts_output()
    soap = SOAPOutput(
        subjective=[SOAPSectionItem(text="Ho khan.", fact_ids=["F001"])],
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


def test_validate_soap_unknown_fact_id():
    facts = _make_facts_output()
    soap = SOAPOutput(
        subjective=[SOAPSectionItem(text="Lỗi.", fact_ids=["F999"])],
        objective=[],
        assessment=[],
        plan=[],
        disclaimer="Bản nháp do AI tạo.",
    )
    with pytest.raises(ValueError, match="không tồn tại"):
        validate_soap_references(soap, facts)


def test_validate_soap_item_duplicate_fact_ids():
    facts = _make_facts_output()
    soap = SOAPOutput(
        subjective=[SOAPSectionItem(text="Ho khan.", fact_ids=["F001", "F001"])],
        objective=[],
        assessment=[],
        plan=[],
        disclaimer="Bản nháp do AI tạo.",
    )
    with pytest.raises(ValueError, match="duplicate fact_id"):
        validate_soap_references(soap, facts)


# ---------------------------------------------------------------------------
# Milestone 3 Schema Tests
# ---------------------------------------------------------------------------

from clinical_agent.schemas import (
    CompletenessRule,
    CompletenessTemplate,
    MissingField,
    MissingFieldsOutput,
    ClarificationQuestion,
    ClarificationQuestionsOutput,
    MockClarificationAnswer,
    MockClarificationAnswers,
    ICDEntry,
    ICDCandidate,
    AssessmentICDSuggestion,
    ICDSuggestionsOutput,
)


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


def test_completeness_rule_duplicate_categories():
    with pytest.raises(ValidationError, match="Duplicate category"):
        CompletenessRule(
            field="chief_complaint",
            satisfied_by_categories=["symptom", "symptom"],
            severity="blocking",
            required_source="any",
            question_hint="hint",
        )


def test_missing_fields_output_blocking_flag_mismatch():
    m1 = MissingField(
        field="assessment",
        severity="blocking",
        required_source="doctor",
        reason="reason",
        question_hint="hint",
    )
    with pytest.raises(ValidationError, match="does not match"):
        MissingFieldsOutput(
            missing_fields=[m1],
            has_blocking_missing_fields=False,
        )


def test_clarification_questions_output_duplicate_field():
    q1 = ClarificationQuestion(field="assessment", question="Q1?")
    q2 = ClarificationQuestion(field="assessment", question="Q2?")
    with pytest.raises(ValidationError, match="Duplicate field"):
        ClarificationQuestionsOutput(questions=[q1, q2])


def test_mock_clarification_answers_duplicate_field():
    a1 = MockClarificationAnswer(field="assessment", answer="A1")
    a2 = MockClarificationAnswer(field="assessment", answer="A2")
    with pytest.raises(ValidationError, match="Duplicate field"):
        MockClarificationAnswers(encounter_id="E1", answers=[a1, a2])


def test_icd_entry_is_mock_false():
    with pytest.raises(ValidationError):
        ICDEntry(
            code="J06",
            title_vi="Viêm đường hô hấp",
            aliases=["uri"],
            version="v1",
            is_mock=False,
        )


def test_assessment_icd_suggestion_matched_no_candidates():
    with pytest.raises(ValidationError, match="Status 'matched' requires at least one candidate"):
        AssessmentICDSuggestion(
            assessment_fact_id="F01",
            query="viêm họng",
            status="matched",
            candidates=[],
        )


def test_assessment_icd_suggestion_no_match_with_candidates():
    c = ICDCandidate(
        code="J02",
        title_vi="Viêm họng",
        score=0.9,
        matched_term="viêm họng",
        version="v1",
    )
    with pytest.raises(ValidationError, match="Status 'no_confident_match' must not contain candidates"):
        AssessmentICDSuggestion(
            assessment_fact_id="F01",
            query="viêm họng",
            status="no_confident_match",
            candidates=[c],
        )


def test_icd_suggestions_output_no_assessment_with_suggestions():
    sugg = AssessmentICDSuggestion(
        assessment_fact_id="F01",
        query="viêm họng",
        status="matched",
        candidates=[
            ICDCandidate(
                code="J02",
                title_vi="Viêm họng",
                score=0.9,
                matched_term="viêm họng",
                version="v1",
            )
        ],
    )
    with pytest.raises(ValidationError, match="Status 'no_assessment' must have empty suggestions"):
        ICDSuggestionsOutput(
            status="no_assessment",
            suggestions=[sugg],
        )

