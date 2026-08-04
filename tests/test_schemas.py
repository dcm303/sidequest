"""Tests cho Pydantic schemas và grounding validation functions."""

import pytest
from pydantic import ValidationError

from clinical_agent.schemas import (
    Transcript,
    TranscriptSegment,
    ClinicalFact,
    ClinicalFactsOutput,
    SOAPSectionItem,
    SOAPOutput,
    validate_fact_references,
    validate_soap_references,
)


# ---------------------------------------------------------------------------
# TranscriptSegment & Transcript
# ---------------------------------------------------------------------------

def test_transcript_segment_valid():
    seg = TranscriptSegment(turn_id="P01", speaker="patient", text="Ho khan.")
    assert seg.speaker == "patient"


def test_transcript_segment_invalid_speaker():
    with pytest.raises(ValidationError):
        TranscriptSegment(turn_id="X01", speaker="nurse", text="Xin chào.")


def test_transcript_valid():
    t = Transcript(
        encounter_id="ENC-001",
        language="vi",
        segments=[
            TranscriptSegment(turn_id="P01", speaker="patient", text="Ho khan."),
            TranscriptSegment(turn_id="D01", speaker="doctor", text="Không ran."),
        ],
    )
    assert len(t.segments) == 2


# ---------------------------------------------------------------------------
# ClinicalFact & ClinicalFactsOutput
# ---------------------------------------------------------------------------

def test_clinical_fact_valid():
    fact = ClinicalFact(
        fact_id="F001",
        category="symptom",
        text="Ho khan",
        source_turn_ids=["P01"],
    )
    assert fact.category == "symptom"


def test_clinical_fact_invalid_category():
    with pytest.raises(ValidationError):
        ClinicalFact(
            fact_id="F001",
            category="unknown_cat",
            text="Gì đó",
            source_turn_ids=["P01"],
        )


# ---------------------------------------------------------------------------
# SOAPOutput
# ---------------------------------------------------------------------------

def test_soap_output_valid():
    soap = SOAPOutput(
        subjective=[SOAPSectionItem(text="Ho khan 3 ngày.", fact_ids=["F001"])],
        objective=[SOAPSectionItem(text="Nhiệt độ 37.2°C.", fact_ids=["F002"])],
        assessment=[SOAPSectionItem(text="Viêm hô hấp trên.", fact_ids=["F003"])],
        plan=[SOAPSectionItem(text="Theo dõi tại nhà.", fact_ids=["F004"])],
        disclaimer="Bản nháp do AI tạo.",
    )
    assert soap.disclaimer


# ---------------------------------------------------------------------------
# Grounding validation
# ---------------------------------------------------------------------------

def _make_transcript() -> Transcript:
    return Transcript(
        encounter_id="ENC-001",
        language="vi",
        segments=[
            TranscriptSegment(turn_id="P01", speaker="patient", text="Ho khan."),
            TranscriptSegment(turn_id="D01", speaker="doctor", text="Không ran."),
            TranscriptSegment(turn_id="D02", speaker="doctor", text="Viêm hô hấp trên."),
        ],
    )


def test_validate_fact_references_ok():
    transcript = _make_transcript()
    facts = ClinicalFactsOutput(
        facts=[
            ClinicalFact(fact_id="F001", category="symptom", text="Ho khan", source_turn_ids=["P01"]),
            ClinicalFact(fact_id="F002", category="assessment", text="Viêm hô hấp trên", source_turn_ids=["D02"]),
        ]
    )
    validate_fact_references(facts, transcript)  # không raise


def test_validate_fact_references_invalid_turn_id():
    transcript = _make_transcript()
    facts = ClinicalFactsOutput(
        facts=[
            ClinicalFact(fact_id="F001", category="symptom", text="Ho", source_turn_ids=["INVALID"]),
        ]
    )
    with pytest.raises(ValueError, match="không tồn tại"):
        validate_fact_references(facts, transcript)


def test_validate_fact_references_assessment_from_patient():
    transcript = _make_transcript()
    facts = ClinicalFactsOutput(
        facts=[
            ClinicalFact(fact_id="F001", category="assessment", text="Sai", source_turn_ids=["P01"]),
        ]
    )
    with pytest.raises(ValueError, match="không phải của bác sĩ"):
        validate_fact_references(facts, transcript)


def test_validate_soap_references_ok():
    facts = ClinicalFactsOutput(
        facts=[
            ClinicalFact(fact_id="F001", category="symptom", text="Ho khan", source_turn_ids=["P01"]),
            ClinicalFact(fact_id="F002", category="assessment", text="Viêm hô hấp", source_turn_ids=["D01"]),
            ClinicalFact(fact_id="F003", category="plan", text="Theo dõi nhà", source_turn_ids=["D02"]),
        ]
    )
    soap = SOAPOutput(
        subjective=[SOAPSectionItem(text="Ho khan.", fact_ids=["F001"])],
        objective=[],
        assessment=[SOAPSectionItem(text="Viêm hô hấp.", fact_ids=["F002"])],
        plan=[SOAPSectionItem(text="Theo dõi.", fact_ids=["F003"])],
        disclaimer="AI draft.",
    )
    validate_soap_references(soap, facts)  # không raise


def test_validate_soap_references_unknown_fact_id():
    facts = ClinicalFactsOutput(facts=[])
    soap = SOAPOutput(
        subjective=[SOAPSectionItem(text="Gì đó", fact_ids=["F999"])],
        objective=[], assessment=[], plan=[],
        disclaimer="AI draft.",
    )
    with pytest.raises(ValueError, match="không tồn tại"):
        validate_soap_references(soap, facts)
