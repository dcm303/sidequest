"""Tests cho LangGraph graph flow với fake LLM (Milestone 3.1) — không cần API key."""

import json
from pathlib import Path
import pytest

from clinical_agent.schemas import (
    CandidateFactsLLMOutput,
    CandidateClinicalFact,
    CandidateEvidence,
    ClinicalFactsOutput,
    ClinicalFact,
    FactEvidence,
    ClarificationQuestion,
    ClarificationQuestionsOutput,
    SOAPOutput,
    SOAPSectionItem,
)

_ROOT = Path(__file__).resolve().parent.parent


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

MOCK_TRANSCRIPT_DICT = {
    "encounter_id": "ENC-001",
    "language": "vi",
    "segments": [
        {"turn_id": "P01", "speaker": "patient", "text": "Tôi bị ho khan ba ngày."},
        {"turn_id": "D01", "speaker": "doctor", "text": "Nhiệt độ 37.2°C. Khám phổi không ran."},
        {"turn_id": "D02", "speaker": "doctor", "text": "Đánh giá viêm đường hô hấp trên. Theo dõi tại nhà."},
    ],
}

MOCK_TEMPLATE_DICT = {
    "template_id": "t1",
    "encounter_type": "general",
    "description": "test template",
    "rules": [
        {
            "field": "chief_complaint",
            "satisfied_by_categories": ["chief_complaint", "symptom"],
            "severity": "blocking",
            "required_source": "any",
            "question_hint": "Bổ sung triệu chứng.",
        },
        {
            "field": "assessment",
            "satisfied_by_categories": ["assessment"],
            "severity": "blocking",
            "required_source": "doctor",
            "question_hint": "Bổ sung chẩn đoán.",
        },
        {
            "field": "plan",
            "satisfied_by_categories": ["plan", "investigation"],
            "severity": "blocking",
            "required_source": "doctor",
            "question_hint": "Bổ sung kế hoạch.",
        },
    ],
}

FAKE_CANDIDATE_FACTS = CandidateFactsLLMOutput(
    facts=[
        CandidateClinicalFact(
            fact_id="F001",
            category="symptom",
            concept="ho",
            text="ho khan ba ngày",
            assertion="present",
            temporality="current",
            evidence=[CandidateEvidence(turn_id="P01", quote="ho khan ba ngày", occurrence=1)],
        ),
        CandidateClinicalFact(
            fact_id="F002",
            category="vital_sign",
            concept="nhiệt độ",
            text="Nhiệt độ 37.2°C",
            assertion="present",
            temporality="current",
            evidence=[CandidateEvidence(turn_id="D01", quote="Nhiệt độ 37.2°C", occurrence=1)],
        ),
        CandidateClinicalFact(
            fact_id="F003",
            category="physical_exam",
            concept="khám phổi",
            text="Phổi không ran",
            assertion="negated",
            temporality="current",
            evidence=[CandidateEvidence(turn_id="D01", quote="khám phổi không ran", occurrence=1)],
        ),
        CandidateClinicalFact(
            fact_id="F004",
            category="assessment",
            concept="viêm đường hô hấp trên",
            text="viêm đường hô hấp trên",
            assertion="present",
            temporality="current",
            evidence=[CandidateEvidence(turn_id="D02", quote="viêm đường hô hấp trên", occurrence=1)],
            assessment_type="confirmed_diagnosis",
        ),
        CandidateClinicalFact(
            fact_id="F005",
            category="plan",
            concept="theo dõi",
            text="theo dõi tại nhà",
            assertion="present",
            temporality="planned",
            evidence=[CandidateEvidence(turn_id="D02", quote="Theo dõi tại nhà", occurrence=1)],
        ),
    ]
)

FAKE_SOAP = SOAPOutput(
    subjective=[
        SOAPSectionItem(text="Ho khan ba ngày.", fact_ids=["F001"]),
    ],
    objective=[
        SOAPSectionItem(text="Nhiệt độ 37.2°C. Phổi không ran.", fact_ids=["F002", "F003"]),
    ],
    assessment=[
        SOAPSectionItem(text="Viêm đường hô hấp trên.", fact_ids=["F004"]),
    ],
    plan=[
        SOAPSectionItem(text="Theo dõi tại nhà.", fact_ids=["F005"]),
    ],
    disclaimer=(
        "Bản nháp do AI tạo nhằm hỗ trợ tài liệu hóa. "
        "Bác sĩ phải kiểm tra và xác nhận trước khi sử dụng."
    ),
)


# ---------------------------------------------------------------------------
# Fake LLM với Queue
# ---------------------------------------------------------------------------

class _QueuedFakeLLM:
    def __init__(self, responses_by_schema: dict):
        self._queues = {k: list(v) for k, v in responses_by_schema.items()}
        self.call_log = []

    def with_structured_output(self, schema):
        self._current_schema = schema
        return self

    def invoke(self, messages):
        self.call_log.append((self._current_schema, messages))
        queue = self._queues.get(self._current_schema)
        if not queue:
            raise RuntimeError(f"No fake response queued for schema {self._current_schema}")
        return queue.pop(0)


def _make_initial_state(transcript=None, template=None, index_path=None, clarifications=None, max_rounds=1):
    default_db = _ROOT / "data" / "icd10" / "index" / "icd10_fts.db"
    if not index_path and not default_db.exists():
        import tempfile
        from clinical_agent.icd_index import build_icd_index
        temp_dir = Path(tempfile.gettempdir())
        jsonl_file = _ROOT / "data" / "icd10" / "processed" / "icd10_vi.jsonl"
        temp_db = temp_dir / "temp_icd10_test.db"
        if jsonl_file.exists():
            build_icd_index(jsonl_file, temp_db, force=False)
            index_path = str(temp_db)
        else:
            index_path = str(default_db)

    return {
        "transcript": transcript or MOCK_TRANSCRIPT_DICT,
        "completeness_template": template or MOCK_TEMPLATE_DICT,
        "icd_index_path": str(index_path or default_db),
        "mock_clarification_answers": clarifications,
        "clinical_facts": None,
        "missing_fields": [],
        "has_blocking_missing_fields": False,
        "clarification_questions": [],
        "clarification_round": 0,
        "max_clarification_rounds": max_rounds,
        "soap_output": None,
        "icd_eligibility": None,
        "icd_suggestions": None,
        "retriever_type": "stage_1_lexical",
        "workflow_status": "initialized",
    }


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

def test_full_graph_complete_flow(monkeypatch):
    fake_llm = _QueuedFakeLLM({
        CandidateFactsLLMOutput: [FAKE_CANDIDATE_FACTS],
        SOAPOutput: [FAKE_SOAP],
    })

    import clinical_agent.graph as graph_module
    monkeypatch.setattr(graph_module, "create_llm", lambda: fake_llm)

    graph = graph_module.build_graph()
    final_state = graph.invoke(_make_initial_state())

    assert final_state["workflow_status"] == "completed"
    assert final_state["soap_output"] is not None
    assert final_state["icd_eligibility"]["status"] == "eligible"
    assert final_state["icd_suggestions"]["status"] == "matched"


def test_graph_extraction_failed_safe_stop(monkeypatch):
    class ErrorLLM:
        def with_structured_output(self, schema):
            return self
        def invoke(self, messages):
            raise ValueError("Simulated LLM API error")

    import clinical_agent.graph as graph_module
    monkeypatch.setattr(graph_module, "create_llm", lambda: ErrorLLM())

    graph = graph_module.build_graph()
    final_state = graph.invoke(_make_initial_state())

    assert final_state["workflow_status"] == "extraction_failed"
    assert final_state["soap_output"] is None
    assert final_state["icd_eligibility"] is None
    assert final_state["icd_suggestions"] is None


FAKE_CANDIDATE_FACTS_UNDIFFERENTIATED = CandidateFactsLLMOutput(
    facts=[
        CandidateClinicalFact(
            fact_id="F001",
            category="symptom",
            concept="ho",
            text="ho khan ba ngày",
            assertion="present",
            temporality="current",
            evidence=[CandidateEvidence(turn_id="P01", quote="ho khan ba ngày", occurrence=1)],
        ),
        CandidateClinicalFact(
            fact_id="F004",
            category="assessment",
            concept="chưa rõ nguyên nhân",
            text="chưa gợi ý nguyên nhân duy nhất",
            assertion="present",
            temporality="current",
            evidence=[CandidateEvidence(turn_id="D02", quote="viêm đường hô hấp trên", occurrence=1)],
            assessment_type="undifferentiated",
        ),
        CandidateClinicalFact(
            fact_id="F005",
            category="plan",
            concept="theo dõi",
            text="theo dõi tại nhà",
            assertion="present",
            temporality="planned",
            evidence=[CandidateEvidence(turn_id="D02", quote="Theo dõi tại nhà", occurrence=1)],
        ),
    ]
)


FAKE_SOAP_UNDIFFERENTIATED = SOAPOutput(
    subjective=[
        SOAPSectionItem(text="Ho khan ba ngày.", fact_ids=["F001"]),
    ],
    objective=[],
    assessment=[
        SOAPSectionItem(text="Chưa rõ nguyên nhân.", fact_ids=["F004"]),
    ],
    plan=[
        SOAPSectionItem(text="Theo dõi tại nhà.", fact_ids=["F005"]),
    ],
    disclaimer=(
        "Bản nháp do AI tạo nhằm hỗ trợ tài liệu hóa. "
        "Bác sĩ phải kiểm tra và xác nhận trước khi sử dụng."
    ),
)


def test_undifferentiated_assessment_completed_without_icd(monkeypatch):
    fake_llm = _QueuedFakeLLM({
        CandidateFactsLLMOutput: [FAKE_CANDIDATE_FACTS_UNDIFFERENTIATED],
        SOAPOutput: [FAKE_SOAP_UNDIFFERENTIATED],
    })

    import clinical_agent.graph as graph_module
    monkeypatch.setattr(graph_module, "create_llm", lambda: fake_llm)

    graph = graph_module.build_graph()
    final_state = graph.invoke(_make_initial_state())

    assert final_state["workflow_status"] == "completed"
    assert final_state["soap_output"] is not None
    assert final_state["icd_eligibility"]["status"] == "not_codable"
    assert final_state["icd_suggestions"]["status"] == "not_codable"
    assert len(final_state["icd_suggestions"]["suggestions"]) == 0


def test_clarification_flow_success(monkeypatch):
    facts_before = CandidateFactsLLMOutput(
        facts=[
            CandidateClinicalFact(
                fact_id="F01",
                category="symptom",
                concept="ho",
                text="ho khan ba ngày",
                assertion="present",
                temporality="current",
                evidence=[CandidateEvidence(turn_id="P01", quote="ho khan ba ngày", occurrence=1)],
            )
        ]
    )

    questions = ClarificationQuestionsOutput(
        questions=[
            ClarificationQuestion(field="assessment", question="Bổ sung chẩn đoán?"),
            ClarificationQuestion(field="plan", question="Bổ sung kế hoạch?"),
        ]
    )

    mock_answers = {
        "encounter_id": "ENC-001",
        "answers": [
            {"field": "assessment", "answer": "Đánh giá viêm đường hô hấp trên."},
            {"field": "plan", "answer": "Theo dõi tại nhà."},
        ],
    }

    fake_llm = _QueuedFakeLLM({
        CandidateFactsLLMOutput: [facts_before, FAKE_CANDIDATE_FACTS],
        ClarificationQuestionsOutput: [questions],
        SOAPOutput: [FAKE_SOAP],
    })

    import clinical_agent.graph as graph_module
    monkeypatch.setattr(graph_module, "create_llm", lambda: fake_llm)

    graph = graph_module.build_graph()
    initial = _make_initial_state(clarifications=mock_answers)
    final_state = graph.invoke(initial)

    assert final_state["workflow_status"] == "completed"
    assert final_state["clarification_round"] == 1
    assert final_state["soap_output"] is not None
    turn_ids = [seg["turn_id"] for seg in final_state["transcript"]["segments"]]
    assert "DCL01" in turn_ids
    assert "DCL02" in turn_ids


def test_clarification_no_answers_incomplete(monkeypatch):
    facts_missing = CandidateFactsLLMOutput(
        facts=[
            CandidateClinicalFact(
                fact_id="F01",
                category="symptom",
                concept="ho",
                text="ho khan ba ngày",
                assertion="present",
                temporality="current",
                evidence=[CandidateEvidence(turn_id="P01", quote="ho khan ba ngày", occurrence=1)],
            )
        ]
    )
    questions = ClarificationQuestionsOutput(
        questions=[
            ClarificationQuestion(field="assessment", question="Chẩn đoán?"),
            ClarificationQuestion(field="plan", question="Kế hoạch?"),
        ]
    )

    fake_llm = _QueuedFakeLLM({
        CandidateFactsLLMOutput: [facts_missing],
        ClarificationQuestionsOutput: [questions],
    })

    import clinical_agent.graph as graph_module
    monkeypatch.setattr(graph_module, "create_llm", lambda: fake_llm)

    graph = graph_module.build_graph()
    final_state = graph.invoke(_make_initial_state())

    assert final_state["workflow_status"] == "incomplete"
    assert final_state["soap_output"] is None
    assert final_state["icd_suggestions"] is None
    assert len(final_state["clarification_questions"]) == 2


def test_clarification_encounter_id_mismatch_raises(monkeypatch):
    facts_before = CandidateFactsLLMOutput(
        facts=[
            CandidateClinicalFact(
                fact_id="F01",
                category="symptom",
                concept="ho",
                text="ho khan ba ngày",
                assertion="present",
                temporality="current",
                evidence=[CandidateEvidence(turn_id="P01", quote="ho khan ba ngày", occurrence=1)],
            )
        ]
    )
    questions = ClarificationQuestionsOutput(
        questions=[
            ClarificationQuestion(field="assessment", question="Chẩn đoán?"),
            ClarificationQuestion(field="plan", question="Kế hoạch?"),
        ]
    )

    mismatched_answers = {
        "encounter_id": "WRONG-ENC-ID",
        "answers": [
            {"field": "assessment", "answer": "Đánh giá viêm đường hô hấp trên."},
            {"field": "plan", "answer": "Theo dõi tại nhà."},
        ],
    }

    fake_llm = _QueuedFakeLLM({
        CandidateFactsLLMOutput: [facts_before],
        ClarificationQuestionsOutput: [questions],
    })

    import clinical_agent.graph as graph_module
    monkeypatch.setattr(graph_module, "create_llm", lambda: fake_llm)

    graph = graph_module.build_graph()
    initial = _make_initial_state(clarifications=mismatched_answers)

    with pytest.raises(ValueError, match="encounter_id .* does not match"):
        graph.invoke(initial)


def test_missing_assessment_type_end_to_end_incomplete(monkeypatch):
    """Case 3 end-to-end: LLM sinh candidate Assessment nhưng thiếu assessment_type -> candidate bị loại bỏ -> missing-field detector phát hiện thiếu Assessment -> luồng incomplete và ICD retrieval không chạy."""
    candidate_facts_invalid_assessment = CandidateFactsLLMOutput(
        facts=[
            CandidateClinicalFact(
                fact_id="F001",
                category="symptom",
                concept="ho",
                text="ho khan ba ngày",
                assertion="present",
                temporality="current",
                evidence=[CandidateEvidence(turn_id="P01", quote="ho khan ba ngày", occurrence=1)],
            ),
            CandidateClinicalFact(
                fact_id="F002",
                category="assessment",
                concept="viêm đường hô hấp trên",
                text="viêm đường hô hấp trên",
                assertion="present",
                temporality="current",
                assessment_type=None,  # Missing assessment_type
                evidence=[CandidateEvidence(turn_id="D02", quote="viêm đường hô hấp trên", occurrence=1)],
            ),
            CandidateClinicalFact(
                fact_id="F003",
                category="plan",
                concept="theo dõi",
                text="theo dõi tại nhà",
                assertion="present",
                temporality="planned",
                evidence=[CandidateEvidence(turn_id="D02", quote="Theo dõi tại nhà", occurrence=1)],
            ),
        ]
    )

    questions = ClarificationQuestionsOutput(
        questions=[
            ClarificationQuestion(field="assessment", question="Bổ sung chẩn đoán?"),
        ]
    )

    fake_llm = _QueuedFakeLLM({
        CandidateFactsLLMOutput: [candidate_facts_invalid_assessment],
        ClarificationQuestionsOutput: [questions],
    })

    import clinical_agent.graph as graph_module
    monkeypatch.setattr(graph_module, "create_llm", lambda: fake_llm)

    graph = graph_module.build_graph()
    final_state = graph.invoke(_make_initial_state())

    assert final_state["extraction_status"] == "degraded"
    assert any(i["issue_type"] == "missing_assessment_type" for i in final_state["extraction_issues"])
    assert final_state["has_blocking_missing_fields"] is True
    assert final_state["workflow_status"] == "incomplete"
    assert final_state["icd_suggestions"] is None
