"""Tests cho completeness detection (Milestone 3.1)."""

import pytest
from clinical_agent.completeness import detect_missing_fields
from clinical_agent.schemas import (
    ClinicalFact,
    ClinicalFactsOutput,
    CompletenessRule,
    CompletenessTemplate,
    FactEvidence,
    Transcript,
    TranscriptSegment,
)


@pytest.fixture
def sample_template() -> CompletenessTemplate:
    return CompletenessTemplate(
        template_id="t1",
        encounter_type="general",
        description="test template",
        rules=[
            CompletenessRule(
                field="chief_complaint",
                satisfied_by_categories=["chief_complaint", "symptom"],
                severity="blocking",
                required_source="any",
                question_hint="nhập cc",
            ),
            CompletenessRule(
                field="assessment",
                satisfied_by_categories=["assessment"],
                severity="blocking",
                required_source="doctor",
                question_hint="nhập assessment",
            ),
            CompletenessRule(
                field="plan",
                satisfied_by_categories=["plan", "investigation"],
                severity="blocking",
                required_source="doctor",
                question_hint="nhập plan",
            ),
            CompletenessRule(
                field="allergy",
                satisfied_by_categories=["allergy"],
                severity="warning",
                required_source="any",
                question_hint="nhập allergy",
            ),
            CompletenessRule(
                field="medication",
                satisfied_by_categories=["medication"],
                severity="warning",
                required_source="any",
                question_hint="nhập med",
            ),
        ],
    )


@pytest.fixture
def sample_transcript() -> Transcript:
    return Transcript(
        encounter_id="E01",
        language="vi",
        segments=[
            TranscriptSegment(turn_id="P01", speaker="patient", text="Tôi bị ho khan."),
            TranscriptSegment(turn_id="D01", speaker="doctor", text="Đánh giá viêm họng cấp. Uống thuốc 5 ngày."),
        ],
    )


def test_detect_missing_fields_all_satisfied(sample_template, sample_transcript):
    facts = ClinicalFactsOutput(
        facts=[
            ClinicalFact(
                fact_id="F01",
                category="symptom",
                concept="ho",
                text="ho khan",
                assertion="present",
                temporality="current",
                evidence=[FactEvidence(turn_id="P01", quote="ho khan", start_in_turn=7, end_in_turn=14)],
            ),
            ClinicalFact(
                fact_id="F02",
                category="assessment",
                concept="viêm họng cấp",
                text="viêm họng cấp",
                assertion="present",
                temporality="current",
                evidence=[FactEvidence(turn_id="D01", quote="viêm họng cấp", start_in_turn=9, end_in_turn=22)],
                assessment_type="confirmed_diagnosis",
            ),
            ClinicalFact(
                fact_id="F03",
                category="plan",
                concept="uống thuốc",
                text="uống thuốc 5 ngày",
                assertion="present",
                temporality="planned",
                evidence=[FactEvidence(turn_id="D01", quote="Uống thuốc 5 ngày", start_in_turn=24, end_in_turn=41)],
            ),
            ClinicalFact(
                fact_id="F04",
                category="allergy",
                concept="dị ứng amoxicillin",
                text="không dị ứng amoxicillin",
                assertion="negated",
                temporality="current",
                evidence=[FactEvidence(turn_id="P01", quote="ho khan", start_in_turn=7, end_in_turn=14)],
            ),
            ClinicalFact(
                fact_id="F05",
                category="medication",
                concept="paracetamol",
                text="dùng paracetamol",
                assertion="present",
                temporality="current",
                evidence=[FactEvidence(turn_id="P01", quote="ho khan", start_in_turn=7, end_in_turn=14)],
            ),
        ]
    )
    result = detect_missing_fields(facts, sample_transcript, sample_template)
    assert len(result.missing_fields) == 0
    assert result.has_blocking_missing_fields is False


def test_investigation_satisfies_plan_rule(sample_template, sample_transcript):
    facts = ClinicalFactsOutput(
        facts=[
            ClinicalFact(
                fact_id="F01",
                category="symptom",
                concept="ho",
                text="ho khan",
                assertion="present",
                temporality="current",
                evidence=[FactEvidence(turn_id="P01", quote="ho khan", start_in_turn=7, end_in_turn=14)],
            ),
            ClinicalFact(
                fact_id="F02",
                category="assessment",
                concept="chưa rõ nguyên nhân",
                text="chưa rõ nguyên nhân",
                assertion="present",
                temporality="current",
                evidence=[FactEvidence(turn_id="D01", quote="viêm họng cấp", start_in_turn=9, end_in_turn=22)],
                assessment_type="undifferentiated",
            ),
            ClinicalFact(
                fact_id="F03",
                category="investigation",
                concept="công thức máu",
                text="làm công thức máu",
                assertion="present",
                temporality="planned",
                evidence=[FactEvidence(turn_id="D01", quote="Uống thuốc 5 ngày", start_in_turn=24, end_in_turn=41)],
            ),
        ]
    )
    result = detect_missing_fields(facts, sample_transcript, sample_template)
    missing_fields = {m.field for m in result.missing_fields}
    assert "plan" not in missing_fields


def test_detect_missing_fields_missing_assessment_blocking(sample_template, sample_transcript):
    facts = ClinicalFactsOutput(
        facts=[
            ClinicalFact(
                fact_id="F01",
                category="symptom",
                concept="ho",
                text="ho khan",
                assertion="present",
                temporality="current",
                evidence=[FactEvidence(turn_id="P01", quote="ho khan", start_in_turn=7, end_in_turn=14)],
            ),
        ]
    )
    result = detect_missing_fields(facts, sample_transcript, sample_template)
    missing_fields = {m.field for m in result.missing_fields}
    assert "assessment" in missing_fields
    assert "plan" in missing_fields
    assert "allergy" in missing_fields
    assert "medication" in missing_fields
    assert result.has_blocking_missing_fields is True


def test_patient_self_diagnosis_not_satisfying_doctor_assessment(sample_template):
    t = Transcript(
        encounter_id="E01",
        language="vi",
        segments=[
            TranscriptSegment(turn_id="P01", speaker="patient", text="Tôi nghĩ tôi bị viêm phổi."),
        ],
    )
    facts = ClinicalFactsOutput(
        facts=[
            ClinicalFact(
                fact_id="F01",
                category="other",
                concept="viêm phổi",
                text="tự đoán viêm phổi",
                assertion="uncertain",
                temporality="current",
                evidence=[FactEvidence(turn_id="P01", quote="tôi bị viêm phổi", start_in_turn=11, end_in_turn=27)],
            ),
        ]
    )
    result = detect_missing_fields(facts, t, sample_template)
    missing_fields = {m.field: m.severity for m in result.missing_fields}
    assert missing_fields["assessment"] == "blocking"
    assert result.has_blocking_missing_fields is True
