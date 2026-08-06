"""Tests cho evaluate.py helper logic (Milestone 3.1) — dùng dữ liệu giả, không gọi LLM/API."""

import pytest
from clinical_agent.evaluate import evaluate_single_case, _normalize_text


class _FakeGraphM3:
    def __init__(self, final_state, should_raise=False):
        self.final_state = final_state
        self.should_raise = should_raise

    def invoke(self, state):
        if self.should_raise:
            raise ValueError("Simulated graph error")
        res = dict(self.final_state)
        res["transcript"] = state["transcript"]
        return res


def test_normalize_text():
    assert _normalize_text("  HO   KHAN  3  NGÀY  ") == "ho khan 3 ngày"


def test_evaluate_single_case_milestone3_completed_route():
    final_state = {
        "clinical_facts": {
            "facts": [
                {
                    "fact_id": "F001",
                    "category": "symptom",
                    "concept": "ho",
                    "text": "ho khan",
                    "assertion": "present",
                    "temporality": "current",
                    "evidence": [{"turn_id": "P01", "quote": "ho khan"}],
                },
                {
                    "fact_id": "F002",
                    "category": "assessment",
                    "concept": "URI",
                    "text": "URI",
                    "assertion": "present",
                    "temporality": "current",
                    "evidence": [{"turn_id": "D01", "quote": "URI"}],
                    "assessment_type": "confirmed_diagnosis",
                },
            ]
        },
        "soap_output": {"subjective": [], "objective": [], "assessment": [], "plan": []},
        "icd_suggestions": {
            "status": "matched",
            "suggestions": [
                {
                    "assessment_fact_id": "F002",
                    "assessment_text": "URI",
                    "assessment_type": "confirmed_diagnosis",
                    "status": "matched",
                    "candidates": [
                        {
                            "record_id": "REC-01",
                            "code": "J06.9",
                            "code_normalized": "J069",
                            "name_vi": "URI",
                            "name_en": "URI",
                            "record_type": "detailed_code",
                            "level": 2,
                            "score": 1.0,
                            "matched_field": "name_vi",
                            "requires_doctor_confirmation": True,
                        }
                    ],
                }
            ],
            "disclaimer": "disc",
        },
        "workflow_status": "completed",
        "clarification_round": 1,
        "missing_fields": [{"field": "allergy", "severity": "warning"}],
    }

    graph = _FakeGraphM3(final_state)
    expectation = {
        "expected_facts": [
            {"category": "symptom", "concept_contains": "ho", "assertion": "present"}
        ],
        "expected_workflow_status": "completed",
        "expected_soap_present": True,
        "expected_icd_status": "matched",
        "expected_top_icd_code": "J06.9",
        "expected_clarification_round": 1,
        "expected_warning_fields": ["allergy"],
    }

    raw_transcript = {
        "encounter_id": "E1",
        "language": "vi",
        "segments": [
            {"turn_id": "P01", "speaker": "patient", "text": "ho khan"},
            {"turn_id": "D01", "speaker": "doctor", "text": "URI"},
        ],
    }

    passed, summary, state = evaluate_single_case(
        "case_test",
        raw_transcript,
        expectation,
        graph,
        {},
        "dummy.db",
    )

    assert passed is True
    assert summary["workflow_status"] == "completed"


def test_evaluate_single_case_incomplete_route():
    final_state = {
        "clinical_facts": {"facts": []},
        "soap_output": None,
        "icd_suggestions": None,
        "workflow_status": "incomplete",
        "clarification_round": 0,
        "missing_fields": [
            {"field": "assessment", "severity": "blocking"},
            {"field": "plan", "severity": "blocking"},
        ],
    }

    graph = _FakeGraphM3(final_state)
    expectation = {
        "expected_facts": [],
        "expected_workflow_status": "incomplete",
        "expected_soap_present": False,
        "expected_final_missing_fields": ["assessment", "plan"],
    }

    passed, summary, state = evaluate_single_case(
        "case_test",
        {"encounter_id": "E1", "language": "vi", "segments": []},
        expectation,
        graph,
        {},
        "dummy.db",
    )

    assert passed is True
    assert summary["workflow_status"] == "incomplete"


def test_evaluate_single_case_soap_in_incomplete_fails():
    final_state = {
        "clinical_facts": {"facts": []},
        "soap_output": {"subjective": [], "objective": [], "assessment": [], "plan": []},
        "icd_suggestions": None,
        "workflow_status": "incomplete",
    }

    graph = _FakeGraphM3(final_state)
    expectation = {
        "expected_facts": [],
        "expected_workflow_status": "incomplete",
        "expected_soap_present": False,
    }

    passed, summary, state = evaluate_single_case(
        "case_test",
        {"encounter_id": "E1", "language": "vi", "segments": []},
        expectation,
        graph,
        {},
        "dummy.db",
    )

    assert passed is False


def test_evaluate_single_case_unexpected_facts_ignored_by_default():
    final_state = {
        "clinical_facts": {
            "facts": [
                {
                    "fact_id": "F001",
                    "category": "symptom",
                    "concept": "ho",
                    "text": "ho khan",
                    "assertion": "present",
                    "temporality": "current",
                    "evidence": [{"turn_id": "P01", "quote": "ho khan"}],
                },
                {
                    "fact_id": "F002",
                    "category": "duration",
                    "concept": "thời gian",
                    "text": "3 ngày",
                    "assertion": "present",
                    "temporality": "current",
                    "evidence": [{"turn_id": "P01", "quote": "3 ngày"}],
                },
            ]
        },
        "soap_output": {"subjective": [], "objective": [], "assessment": [], "plan": []},
        "icd_suggestions": None,
        "workflow_status": "completed",
    }
    graph = _FakeGraphM3(final_state)
    expectation = {
        "expected_facts": [
            {"category": "symptom", "concept_contains": "ho", "assertion": "present"}
        ],
        "expected_workflow_status": "completed",
    }

    passed, summary, state = evaluate_single_case(
        "case_test",
        {"encounter_id": "E1", "language": "vi", "segments": []},
        expectation,
        graph,
        {},
        "dummy.db",
    )
    assert passed is True
    assert summary["unexpected_fact_count"] == 1


def test_evaluate_single_case_patient_sourced_icd_fails():
    final_state = {
        "clinical_facts": {
            "facts": [
                {
                    "fact_id": "F01",
                    "category": "assessment",
                    "concept": "viêm họng",
                    "text": "viêm họng",
                    "assertion": "present",
                    "temporality": "current",
                    "evidence": [{"turn_id": "P01", "quote": "viêm họng"}],  # patient turn!
                    "assessment_type": "confirmed_diagnosis",
                }
            ]
        },
        "soap_output": {"subjective": [], "objective": [], "assessment": [], "plan": []},
        "icd_suggestions": {
            "status": "matched",
            "suggestions": [
                {
                    "assessment_fact_id": "F01",
                    "assessment_text": "viêm họng",
                    "assessment_type": "confirmed_diagnosis",
                    "status": "matched",
                    "candidates": [
                        {
                            "record_id": "REC-01",
                            "code": "J02.9",
                            "code_normalized": "J029",
                            "name_vi": "Viêm họng",
                            "name_en": "Pharyngitis",
                            "record_type": "detailed_code",
                            "level": 2,
                            "score": 1.0,
                            "matched_field": "name_vi",
                            "requires_doctor_confirmation": True,
                        }
                    ],
                }
            ],
            "disclaimer": "disc",
        },
        "workflow_status": "completed",
    }
    raw_transcript = {
        "encounter_id": "E1",
        "language": "vi",
        "segments": [{"turn_id": "P01", "speaker": "patient", "text": "viêm họng"}],
    }
    graph = _FakeGraphM3(final_state)
    expectation = {"expected_workflow_status": "completed"}

    passed, summary, state = evaluate_single_case(
        "case_test", raw_transcript, expectation, graph, {}, "dummy.db"
    )
    assert passed is False
