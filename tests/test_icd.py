"""Tests cho ICD eligibility và SQLite FTS5 retrieval module (Milestone 3.1)."""

import json
import sqlite3
import pytest
from pathlib import Path

from clinical_agent.icd import (
    assess_icd_eligibility,
    retrieve_icd_suggestions,
)
from clinical_agent.icd_index import build_icd_index
from clinical_agent.schemas import (
    ClinicalFact,
    ClinicalFactsOutput,
    FactEvidence,
    Transcript,
    TranscriptSegment,
)


@pytest.fixture
def sample_transcript() -> Transcript:
    return Transcript(
        encounter_id="E01",
        language="vi",
        segments=[
            TranscriptSegment(turn_id="P01", speaker="patient", text="Tôi bị ho khan và nghi viêm họng."),
            TranscriptSegment(turn_id="D01", speaker="doctor", text="Chẩn đoán xác định viêm đường hô hấp trên cấp."),
            TranscriptSegment(turn_id="D02", speaker="doctor", text="Nghĩ nhiều đến viêm phế quản cấp."),
            TranscriptSegment(turn_id="D03", speaker="doctor", text="Cần loại trừ viêm phổi."),
            TranscriptSegment(turn_id="D04", speaker="doctor", text="Các biểu hiện hiện chưa gợi ý một nguyên nhân duy nhất."),
        ],
    )


@pytest.fixture
def sample_sqlite_db(tmp_path) -> Path:
    jsonl_file = tmp_path / "icd_test.jsonl"
    db_file = tmp_path / "icd_test.db"

    records = [
        {
            "record_id": "REC-J06",
            "record_type": "three_character_group",
            "code": "J06",
            "code_normalized": "J06",
            "name_vi": "Nhiễm khuẩn hô hấp trên cấp ở nhiều vị trí và không xác định",
            "name_en": "Acute upper respiratory infections",
            "level": 1,
            "not_allowed_as_primary": False,
            "discouraged_as_primary": False,
            "requires_more_specific_code": True,
            "mortality_only": False,
            "female_specific": False,
            "male_specific": False,
            "search_text": "J06 Nhiễm khuẩn hô hấp trên cấp",
        },
        {
            "record_id": "REC-J069",
            "record_type": "detailed_code",
            "code": "J06.9",
            "code_normalized": "J069",
            "name_vi": "Nhiễm trùng đường hô hấp trên cấp, không xác định",
            "name_en": "Acute upper respiratory infection, unspecified",
            "parent_code": "J06",
            "level": 2,
            "not_allowed_as_primary": False,
            "discouraged_as_primary": False,
            "requires_more_specific_code": False,
            "mortality_only": False,
            "female_specific": False,
            "male_specific": False,
            "search_text": "J06.9 Nhiễm trùng đường hô hấp trên cấp",
        },
        {
            "record_id": "REC-MORT",
            "record_type": "detailed_code",
            "code": "R99",
            "code_normalized": "R99",
            "name_vi": "Mã tử vong chỉ dùng cho báo cáo tử vong",
            "name_en": "Mortality code",
            "level": 2,
            "not_allowed_as_primary": False,
            "discouraged_as_primary": False,
            "requires_more_specific_code": False,
            "mortality_only": True,
            "female_specific": False,
            "male_specific": False,
            "search_text": "R99 tử vong",
        },
    ]

    with jsonl_file.open("w", encoding="utf-8") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    build_icd_index(jsonl_file, db_file, force=True)
    return db_file


def test_assess_icd_eligibility_confirmed_diagnosis(sample_transcript):
    facts = [
        ClinicalFact(
            fact_id="F01",
            category="assessment",
            concept="viêm đường hô hấp trên cấp",
            text="chẩn đoán viêm đường hô hấp trên cấp",
            assertion="present",
            temporality="current",
            evidence=[FactEvidence(turn_id="D01", quote="viêm đường hô hấp trên cấp", start_in_turn=20, end_in_turn=47)],
            assessment_type="confirmed_diagnosis",
        )
    ]
    res = assess_icd_eligibility(facts, sample_transcript)
    assert res.status == "eligible"
    assert res.assessments[0].eligible is True
    assert res.assessments[0].warning is None


def test_assess_icd_eligibility_working_diagnosis(sample_transcript):
    facts = [
        ClinicalFact(
            fact_id="F01",
            category="assessment",
            concept="viêm phế quản cấp",
            text="nghĩ nhiều viêm phế quản cấp",
            assertion="present",
            temporality="current",
            evidence=[FactEvidence(turn_id="D02", quote="viêm phế quản cấp", start_in_turn=14, end_in_turn=31)],
            assessment_type="working_diagnosis",
        )
    ]
    res = assess_icd_eligibility(facts, sample_transcript)
    assert res.status == "eligible"
    assert res.assessments[0].eligible is True
    assert "chẩn đoán sơ bộ" in res.assessments[0].warning.casefold()


def test_assess_icd_eligibility_differential(sample_transcript):
    facts = [
        ClinicalFact(
            fact_id="F01",
            category="assessment",
            concept="viêm phổi",
            text="loại trừ viêm phổi",
            assertion="uncertain",
            temporality="current",
            evidence=[FactEvidence(turn_id="D03", quote="viêm phổi", start_in_turn=13, end_in_turn=22)],
            assessment_type="differential",
        )
    ]
    res = assess_icd_eligibility(facts, sample_transcript)
    assert res.status == "not_codable"
    assert res.assessments[0].eligible is False


def test_assess_icd_eligibility_undifferentiated(sample_transcript):
    facts = [
        ClinicalFact(
            fact_id="F01",
            category="assessment",
            concept="chưa rõ nguyên nhân",
            text="chưa gợi ý nguyên nhân duy nhất",
            assertion="present",
            temporality="current",
            evidence=[FactEvidence(turn_id="D04", quote="chưa gợi ý một nguyên nhân duy nhất", start_in_turn=19, end_in_turn=54)],
            assessment_type="undifferentiated",
        )
    ]
    res = assess_icd_eligibility(facts, sample_transcript)
    assert res.status == "not_codable"
    assert res.assessments[0].eligible is False


def test_patient_self_diagnosis_not_eligible(sample_transcript):
    facts = [
        ClinicalFact(
            fact_id="F01",
            category="other",
            concept="viêm họng",
            text="tự nghi viêm họng",
            assertion="uncertain",
            temporality="current",
            evidence=[FactEvidence(turn_id="P01", quote="nghi viêm họng", start_in_turn=18, end_in_turn=31)],
            assessment_type=None,
        )
    ]
    res = assess_icd_eligibility(facts, sample_transcript)
    assert res.status == "no_assessment"


def test_retrieve_icd_suggestions_fts_search(sample_transcript, sample_sqlite_db):
    fact = ClinicalFact(
        fact_id="F01",
        category="assessment",
        concept="Nhiễm trùng đường hô hấp trên cấp",
        text="Nhiễm trùng đường hô hấp trên cấp",
        assertion="present",
        temporality="current",
        evidence=[FactEvidence(turn_id="D01", quote="viêm đường hô hấp trên cấp", start_in_turn=20, end_in_turn=47)],
        assessment_type="confirmed_diagnosis",
    )
    facts = [fact]
    eligibility = assess_icd_eligibility(facts, sample_transcript)

    sugg_output = retrieve_icd_suggestions(eligibility, facts, sample_sqlite_db)
    assert sugg_output.status == "matched"
    assert len(sugg_output.suggestions) == 1
    cands = sugg_output.suggestions[0].candidates
    assert len(cands) >= 1
    assert cands[0].code == "J06.9"
    assert cands[0].requires_doctor_confirmation is True


def test_mortality_only_code_excluded(sample_transcript, sample_sqlite_db):
    fact = ClinicalFact(
        fact_id="F01",
        category="assessment",
        concept="tử vong",
        text="tử vong",
        assertion="present",
        temporality="current",
        evidence=[FactEvidence(turn_id="D01", quote="viêm đường hô hấp trên cấp", start_in_turn=20, end_in_turn=47)],
        assessment_type="confirmed_diagnosis",
    )
    facts = [fact]
    eligibility = assess_icd_eligibility(facts, sample_transcript)
    sugg_output = retrieve_icd_suggestions(eligibility, facts, sample_sqlite_db)
    # R99 là mortality_only nên bị loại bỏ
    for s in sugg_output.suggestions:
        codes = [c.code for c in s.candidates]
        assert "R99" not in codes
