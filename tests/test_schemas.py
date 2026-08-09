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
        evidence=[FactEvidence(turn_id="P01", quote="ho khan", start_in_turn=0, end_in_turn=7)],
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
            evidence=[FactEvidence(turn_id="D01", quote="viêm họng cấp", start_in_turn=0, end_in_turn=13)],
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
            evidence=[FactEvidence(turn_id="P01", quote="ho khan", start_in_turn=0, end_in_turn=7)],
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
            evidence=[FactEvidence(turn_id="P01", quote="ho khan", start_in_turn=0, end_in_turn=7)],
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
        evidence=[FactEvidence(turn_id="P01", quote="ho khan", start_in_turn=0, end_in_turn=7)],
    )
    fact2 = ClinicalFact(
        fact_id="F001",
        category="symptom",
        concept="sốt",
        text="không sốt",
        assertion="negated",
        temporality="current",
        evidence=[FactEvidence(turn_id="P01", quote="không sốt", start_in_turn=0, end_in_turn=9)],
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
                evidence=[FactEvidence(turn_id="P01", quote="ho khan khoảng ba ngày", start_in_turn=7, end_in_turn=29)],
            ),
            ClinicalFact(
                fact_id="F002",
                category="vital_sign",
                concept="nhiệt độ",
                text="37,2 độ C",
                assertion="present",
                temporality="current",
                evidence=[FactEvidence(turn_id="D01", quote="Nhiệt độ 37,2 độ C", start_in_turn=0, end_in_turn=18)],
            ),
            ClinicalFact(
                fact_id="F003",
                category="assessment",
                concept="viêm đường hô hấp trên",
                text="viêm đường hô hấp trên",
                assertion="present",
                temporality="current",
                evidence=[FactEvidence(turn_id="D02", quote="viêm đường hô hấp trên", start_in_turn=9, end_in_turn=31)],
                assessment_type="confirmed_diagnosis",
            ),
            ClinicalFact(
                fact_id="F004",
                category="plan",
                concept="theo dõi tại nhà",
                text="theo dõi tại nhà",
                assertion="present",
                temporality="planned",
                evidence=[FactEvidence(turn_id="D02", quote="Theo dõi tại nhà", start_in_turn=33, end_in_turn=49)],
            ),
        ]
    )


def test_resolve_and_ground_canonicalization():
    from clinical_agent.schemas import CandidateFactsLLMOutput, CandidateClinicalFact, CandidateEvidence, resolve_and_ground_clinical_facts
    transcript = _make_transcript()
    cand_output = CandidateFactsLLMOutput(
        facts=[
            CandidateClinicalFact(
                fact_id="F001",
                category="symptom",
                concept="ho",
                text="ho khan",
                assertion="present",
                temporality="current",
                evidence=[CandidateEvidence(turn_id="P01", quote="HO KHAN KHOẢNG BA NGÀY", occurrence=1)],
            )
        ]
    )
    res = resolve_and_ground_clinical_facts(cand_output, transcript)
    assert res.status == "degraded"
    assert len(res.facts) == 1
    ev = res.facts[0].evidence[0]
    seg = transcript.segments[0]
    assert seg.text[ev.start_in_turn:ev.end_in_turn] == ev.quote
    assert ev.quote == "ho khan khoảng ba ngày"
    assert any(i.issue_type == "normalized_quote_recovered" for i in res.issues)


def test_resolve_and_ground_occurrence_out_of_range():
    from clinical_agent.schemas import CandidateFactsLLMOutput, CandidateClinicalFact, CandidateEvidence, resolve_and_ground_clinical_facts
    transcript = _make_transcript()
    cand_output = CandidateFactsLLMOutput(
        facts=[
            CandidateClinicalFact(
                fact_id="F001",
                category="symptom",
                concept="ho",
                text="ho khan",
                assertion="present",
                temporality="current",
                evidence=[CandidateEvidence(turn_id="P01", quote="ho khan", occurrence=5)],
            )
        ]
    )
    res = resolve_and_ground_clinical_facts(cand_output, transcript)
    assert res.status == "failed"
    assert any(i.issue_type == "occurrence_out_of_range" for i in res.issues)


def test_resolve_and_ground_critical_failed():
    from clinical_agent.schemas import CandidateFactsLLMOutput, CandidateClinicalFact, CandidateEvidence, resolve_and_ground_clinical_facts
    transcript = _make_transcript()
    cand_output = CandidateFactsLLMOutput(
        facts=[
            CandidateClinicalFact(
                fact_id="F001",
                category="assessment",
                concept="ung thư",
                text="ung thư phổi",
                assertion="present",
                temporality="current",
                assessment_type="confirmed_diagnosis",
                evidence=[CandidateEvidence(turn_id="D01", quote="ung thư phổi không tồn tại", occurrence=1)],
            )
        ]
    )
    res = resolve_and_ground_clinical_facts(cand_output, transcript)
    assert res.status == "failed"


def test_resolve_and_ground_true_missing_success():
    from clinical_agent.schemas import CandidateFactsLLMOutput, CandidateClinicalFact, CandidateEvidence, resolve_and_ground_clinical_facts
    transcript = _make_transcript()
    cand_output = CandidateFactsLLMOutput(
        facts=[
            CandidateClinicalFact(
                fact_id="F001",
                category="symptom",
                concept="ho",
                text="ho khan",
                assertion="present",
                temporality="current",
                evidence=[CandidateEvidence(turn_id="P01", quote="ho khan khoảng ba ngày", occurrence=1)],
            )
        ]
    )
    res = resolve_and_ground_clinical_facts(cand_output, transcript)
    assert res.status == "success"
    assert len(res.facts) == 1


def test_resolve_occurrence_2_correct_position():
    from clinical_agent.schemas import CandidateFactsLLMOutput, CandidateClinicalFact, CandidateEvidence, resolve_and_ground_clinical_facts, TranscriptSegment, Transcript
    transcript = Transcript(
        encounter_id="ENC-OCC",
        language="vi",
        segments=[
            TranscriptSegment(turn_id="D01", speaker="doctor", text="Bác nhớ uống thuốc đúng giờ, tôi nhắc lại uống thuốc đúng giờ nhé.")
        ]
    )
    cand_output = CandidateFactsLLMOutput(
        facts=[
            CandidateClinicalFact(
                fact_id="F001",
                category="plan",
                concept="uống thuốc",
                text="uống thuốc đúng giờ",
                assertion="present",
                temporality="planned",
                evidence=[CandidateEvidence(turn_id="D01", quote="uống thuốc đúng giờ", occurrence=2)],
            )
        ]
    )
    res = resolve_and_ground_clinical_facts(cand_output, transcript)
    assert res.status == "success"
    ev = res.facts[0].evidence[0]
    assert ev.start_in_turn == 42
    assert ev.end_in_turn == 61
    assert transcript.segments[0].text[ev.start_in_turn:ev.end_in_turn] == "uống thuốc đúng giờ"


def test_resolve_multi_evidence_one_invalid_one_valid():
    from clinical_agent.schemas import CandidateFactsLLMOutput, CandidateClinicalFact, CandidateEvidence, resolve_and_ground_clinical_facts
    transcript = _make_transcript()
    cand_output = CandidateFactsLLMOutput(
        facts=[
            CandidateClinicalFact(
                fact_id="F001",
                category="symptom",
                concept="ho",
                text="ho khan",
                assertion="present",
                temporality="current",
                evidence=[
                    CandidateEvidence(turn_id="P01", quote="quote sai không có", occurrence=1),
                    CandidateEvidence(turn_id="P01", quote="ho khan khoảng ba ngày", occurrence=1),
                ],
            )
        ]
    )
    res = resolve_and_ground_clinical_facts(cand_output, transcript)
    assert res.status == "degraded"
    assert len(res.facts) == 1
    assert len(res.facts[0].evidence) == 1
    assert res.facts[0].evidence[0].quote == "ho khan khoảng ba ngày"


def test_resolve_one_critical_invalid_one_valid_degraded():
    from clinical_agent.schemas import CandidateFactsLLMOutput, CandidateClinicalFact, CandidateEvidence, resolve_and_ground_clinical_facts
    transcript = _make_transcript()
    cand_output = CandidateFactsLLMOutput(
        facts=[
            CandidateClinicalFact(
                fact_id="F001",
                category="assessment",
                concept="viêm phế quản",
                text="viêm phế quản",
                assertion="present",
                temporality="current",
                assessment_type="working_diagnosis",
                evidence=[CandidateEvidence(turn_id="D01", quote="không có chẩn đoán này", occurrence=1)],
            ),
            CandidateClinicalFact(
                fact_id="F002",
                category="assessment",
                concept="viêm đường hô hấp trên",
                text="viêm đường hô hấp trên",
                assertion="present",
                temporality="current",
                assessment_type="confirmed_diagnosis",
                evidence=[CandidateEvidence(turn_id="D02", quote="viêm đường hô hấp trên", occurrence=1)],
            ),
        ]
    )
    res = resolve_and_ground_clinical_facts(cand_output, transcript)
    assert res.status == "degraded"
    assert len(res.facts) == 1
    assert res.facts[0].fact_id == "F002"


def test_resolve_symptom_valid_and_critical_assessment_grounding_fails_status_failed():
    """Khi LLM sinh symptom (grounding đúng) và critical Assessment (grounding toàn bộ fail) -> status phải là failed (extraction grounding failure)."""
    from clinical_agent.schemas import CandidateFactsLLMOutput, CandidateClinicalFact, CandidateEvidence, resolve_and_ground_clinical_facts
    transcript = _make_transcript()
    cand_output = CandidateFactsLLMOutput(
        facts=[
            CandidateClinicalFact(
                fact_id="F001",
                category="symptom",
                concept="ho",
                text="ho khan ba ngày",
                assertion="present",
                temporality="current",
                evidence=[CandidateEvidence(turn_id="P01", quote="ho khan khoảng ba ngày", occurrence=1)],
            ),
            CandidateClinicalFact(
                fact_id="F002",
                category="assessment",
                concept="ung thư",
                text="ung thư phổi",
                assertion="present",
                temporality="current",
                assessment_type="confirmed_diagnosis",
                evidence=[CandidateEvidence(turn_id="D01", quote="chẩn đoán ung thư không tồn tại trong transcript", occurrence=1)],
            ),
        ]
    )
    res = resolve_and_ground_clinical_facts(cand_output, transcript)
    assert res.status == "failed"
    assert len(res.facts) == 1
    assert res.facts[0].fact_id == "F001"


def test_resolve_assessment_grounding_fails_and_plan_valid_status_failed():
    from clinical_agent.schemas import CandidateFactsLLMOutput, CandidateClinicalFact, CandidateEvidence, resolve_and_ground_clinical_facts
    transcript = _make_transcript()
    cand_output = CandidateFactsLLMOutput(
        facts=[
            CandidateClinicalFact(
                fact_id="F001",
                category="assessment",
                concept="ung thư",
                text="ung thư phổi",
                assertion="present",
                temporality="current",
                assessment_type="confirmed_diagnosis",
                evidence=[CandidateEvidence(turn_id="D01", quote="chẩn đoán ung thư không tồn tại trong transcript", occurrence=1)],
            ),
            CandidateClinicalFact(
                fact_id="F002",
                category="plan",
                concept="theo dõi tại nhà",
                text="theo dõi tại nhà",
                assertion="present",
                temporality="planned",
                evidence=[CandidateEvidence(turn_id="D02", quote="Theo dõi tại nhà", occurrence=1)],
            ),
        ]
    )
    res = resolve_and_ground_clinical_facts(cand_output, transcript)
    assert res.status == "failed"


def test_resolve_assessment_valid_and_plan_grounding_fails_status_failed():
    from clinical_agent.schemas import CandidateFactsLLMOutput, CandidateClinicalFact, CandidateEvidence, resolve_and_ground_clinical_facts
    transcript = _make_transcript()
    cand_output = CandidateFactsLLMOutput(
        facts=[
            CandidateClinicalFact(
                fact_id="F001",
                category="assessment",
                concept="viêm đường hô hấp trên",
                text="viêm đường hô hấp trên",
                assertion="present",
                temporality="current",
                assessment_type="confirmed_diagnosis",
                evidence=[CandidateEvidence(turn_id="D02", quote="viêm đường hô hấp trên", occurrence=1)],
            ),
            CandidateClinicalFact(
                fact_id="F002",
                category="plan",
                concept="theo dõi tại nhà",
                text="theo dõi tại nhà",
                assertion="present",
                temporality="planned",
                evidence=[CandidateEvidence(turn_id="D02", quote="kế hoạch không tồn tại trong transcript", occurrence=1)],
            ),
        ]
    )
    res = resolve_and_ground_clinical_facts(cand_output, transcript)
    assert res.status == "failed"


def test_resolve_missing_assessment_type_case_1_and_3():
    """Case 1 & 3: candidate Assessment có assessment_type = None bị loại bỏ, không sinh working_diagnosis."""
    from clinical_agent.schemas import CandidateFactsLLMOutput, CandidateClinicalFact, CandidateEvidence, resolve_and_ground_clinical_facts
    transcript = _make_transcript()
    cand_output = CandidateFactsLLMOutput(
        facts=[
            CandidateClinicalFact(
                fact_id="F001",
                category="assessment",
                concept="viêm đường hô hấp trên",
                text="viêm đường hô hấp trên",
                assertion="present",
                temporality="current",
                assessment_type=None,  # Missing assessment_type from LLM
                evidence=[CandidateEvidence(turn_id="D02", quote="viêm đường hô hấp trên", occurrence=1)],
            )
        ]
    )
    res = resolve_and_ground_clinical_facts(cand_output, transcript)
    assert res.status == "degraded"
    assert any(i.issue_type == "missing_assessment_type" for i in res.issues)
    assert len(res.facts) == 0  # Candidate excluded completely
    assert not any(f.assessment_type == "working_diagnosis" for f in res.facts)


def test_resolve_missing_assessment_type_case_2():
    """Case 2: 1 invalid Assessment + 1 valid Assessment -> invalid candidate removed, valid retained, status=degraded."""
    from clinical_agent.schemas import CandidateFactsLLMOutput, CandidateClinicalFact, CandidateEvidence, resolve_and_ground_clinical_facts
    transcript = _make_transcript()
    cand_output = CandidateFactsLLMOutput(
        facts=[
            CandidateClinicalFact(
                fact_id="F001",
                category="assessment",
                concept="viêm phế quản",
                text="viêm phế quản",
                assertion="present",
                temporality="current",
                assessment_type=None,  # Invalid missing assessment_type
                evidence=[CandidateEvidence(turn_id="D02", quote="viêm đường hô hấp trên", occurrence=1)],
            ),
            CandidateClinicalFact(
                fact_id="F002",
                category="assessment",
                concept="viêm đường hô hấp trên",
                text="viêm đường hô hấp trên",
                assertion="present",
                temporality="current",
                assessment_type="confirmed_diagnosis",  # Valid assessment
                evidence=[CandidateEvidence(turn_id="D02", quote="viêm đường hô hấp trên", occurrence=1)],
            ),
        ]
    )
    res = resolve_and_ground_clinical_facts(cand_output, transcript)
    assert res.status == "degraded"
    assert any(i.issue_type == "missing_assessment_type" for i in res.issues)
    assert len(res.facts) == 1
    assert res.facts[0].fact_id == "F002"
    assert res.facts[0].assessment_type == "confirmed_diagnosis"


def test_resolve_valid_working_diagnosis_case_4():
    """Case 4: Candidate explicitly working_diagnosis remains valid."""
    from clinical_agent.schemas import CandidateFactsLLMOutput, CandidateClinicalFact, CandidateEvidence, resolve_and_ground_clinical_facts
    transcript = _make_transcript()
    cand_output = CandidateFactsLLMOutput(
        facts=[
            CandidateClinicalFact(
                fact_id="F001",
                category="assessment",
                concept="viêm đường hô hấp trên",
                text="viêm đường hô hấp trên",
                assertion="present",
                temporality="current",
                assessment_type="working_diagnosis",
                evidence=[CandidateEvidence(turn_id="D02", quote="viêm đường hô hấp trên", occurrence=1)],
            )
        ]
    )
    res = resolve_and_ground_clinical_facts(cand_output, transcript)
    assert res.status == "success"
    assert len(res.facts) == 1
    assert res.facts[0].assessment_type == "working_diagnosis"


def test_resolve_valid_confirmed_diagnosis_case_5():
    """Case 5: Candidate explicitly confirmed_diagnosis remains valid."""
    from clinical_agent.schemas import CandidateFactsLLMOutput, CandidateClinicalFact, CandidateEvidence, resolve_and_ground_clinical_facts
    transcript = _make_transcript()
    cand_output = CandidateFactsLLMOutput(
        facts=[
            CandidateClinicalFact(
                fact_id="F001",
                category="assessment",
                concept="viêm đường hô hấp trên",
                text="viêm đường hô hấp trên",
                assertion="present",
                temporality="current",
                assessment_type="confirmed_diagnosis",
                evidence=[CandidateEvidence(turn_id="D02", quote="viêm đường hô hấp trên", occurrence=1)],
            )
        ]
    )
    res = resolve_and_ground_clinical_facts(cand_output, transcript)
    assert res.status == "success"
    assert len(res.facts) == 1
    assert res.facts[0].assessment_type == "confirmed_diagnosis"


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
                evidence=[FactEvidence(turn_id="P99", quote="ho khan", start_in_turn=0, end_in_turn=7)],
            )
        ]
    )
    with pytest.raises(ValueError, match="không tồn tại"):
        validate_fact_references(facts, transcript)


def test_validate_fact_references_invalid_span_bounds():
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
                evidence=[FactEvidence(turn_id="P01", quote="ho khan", start_in_turn=0, end_in_turn=500)],
            )
        ]
    )
    with pytest.raises(ValueError, match="nằm ngoài phạm vi"):
        validate_fact_references(facts, transcript)


def test_validate_fact_references_mismatched_span_content():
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
                evidence=[FactEvidence(turn_id="P01", quote="ho khan", start_in_turn=0, end_in_turn=7)],
            )
        ]
    )
    # segment.text[0:7] is "Tôi bị " != "ho khan"
    with pytest.raises(ValueError, match="không khớp với quote"):
        validate_fact_references(facts, transcript)


def test_validate_fact_references_quote_starting_at_zero():
    transcript = _make_transcript()
    facts = ClinicalFactsOutput(
        facts=[
            ClinicalFact(
                fact_id="F001",
                category="symptom",
                concept="Tôi bị",
                text="Tôi bị",
                assertion="present",
                temporality="current",
                evidence=[FactEvidence(turn_id="P01", quote="Tôi bị", start_in_turn=0, end_in_turn=6)],
            )
        ]
    )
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
                evidence=[FactEvidence(turn_id="P01", quote="ho khan", start_in_turn=7, end_in_turn=14)],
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
                evidence=[FactEvidence(turn_id="P01", quote="ho khan", start_in_turn=7, end_in_turn=14)],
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
