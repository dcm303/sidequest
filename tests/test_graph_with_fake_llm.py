"""Tests cho LangGraph graph flow với fake LLM (Milestone 3) — không cần API key."""

import json
import pytest

from clinical_agent.schemas import (
    ClinicalFactsOutput,
    ClinicalFact,
    FactEvidence,
    ClarificationQuestion,
    ClarificationQuestionsOutput,
    SOAPOutput,
    SOAPSectionItem,
)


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
            "satisfied_by_categories": ["plan"],
            "severity": "blocking",
            "required_source": "doctor",
            "question_hint": "Bổ sung kế hoạch.",
        },
    ],
}

MOCK_CATALOG_DICT = [
    {
        "code": "MOCK-J06.9",
        "title_vi": "Nhiễm trùng đường hô hấp trên cấp, không xác định",
        "aliases": ["viêm đường hô hấp trên"],
        "version": "v1",
        "is_mock": True,
    }
]

FAKE_FACTS = ClinicalFactsOutput(
    facts=[
        ClinicalFact(
            fact_id="F001",
            category="symptom",
            concept="ho",
            text="ho khan ba ngày",
            assertion="present",
            temporality="current",
            evidence=[FactEvidence(turn_id="P01", quote="ho khan ba ngày")],
        ),
        ClinicalFact(
            fact_id="F002",
            category="vital_sign",
            concept="nhiệt độ",
            text="Nhiệt độ 37.2°C",
            assertion="present",
            temporality="current",
            evidence=[FactEvidence(turn_id="D01", quote="Nhiệt độ 37.2°C")],
        ),
        ClinicalFact(
            fact_id="F003",
            category="physical_exam",
            concept="khám phổi",
            text="Phổi không ran",
            assertion="negated",
            temporality="current",
            evidence=[FactEvidence(turn_id="D01", quote="khám phổi không ran")],
        ),
        ClinicalFact(
            fact_id="F004",
            category="assessment",
            concept="viêm đường hô hấp trên",
            text="viêm đường hô hấp trên",
            assertion="present",
            temporality="current",
            evidence=[FactEvidence(turn_id="D02", quote="viêm đường hô hấp trên")],
        ),
        ClinicalFact(
            fact_id="F005",
            category="plan",
            concept="theo dõi",
            text="theo dõi tại nhà",
            assertion="present",
            temporality="planned",
            evidence=[FactEvidence(turn_id="D02", quote="Theo dõi tại nhà")],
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


def _make_initial_state(transcript=None, template=None, catalog=None, clarifications=None, max_rounds=1):
    return {
        "transcript": transcript or MOCK_TRANSCRIPT_DICT,
        "completeness_template": template or MOCK_TEMPLATE_DICT,
        "icd_catalog": catalog if catalog is not None else MOCK_CATALOG_DICT,
        "mock_clarification_answers": clarifications,
        "clinical_facts": None,
        "missing_fields": [],
        "has_blocking_missing_fields": False,
        "clarification_questions": [],
        "clarification_round": 0,
        "max_clarification_rounds": max_rounds,
        "soap_output": None,
        "icd_suggestions": None,
        "workflow_status": "initialized",
    }


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

def test_full_graph_complete_flow(monkeypatch):
    fake_llm = _QueuedFakeLLM({
        ClinicalFactsOutput: [FAKE_FACTS],
        SOAPOutput: [FAKE_SOAP],
    })

    import clinical_agent.graph as graph_module
    monkeypatch.setattr(graph_module, "create_llm", lambda: fake_llm)

    graph = graph_module.build_graph()
    final_state = graph.invoke(_make_initial_state())

    assert final_state["workflow_status"] == "completed"
    assert final_state["soap_output"] is not None
    assert final_state["icd_suggestions"]["status"] == "matched"
    assert len(fake_llm.call_log) == 2


def test_clarification_flow_success(monkeypatch):
    facts_before = ClinicalFactsOutput(
        facts=[
            ClinicalFact(
                fact_id="F01",
                category="symptom",
                concept="ho",
                text="ho khan ba ngày",
                assertion="present",
                temporality="current",
                evidence=[FactEvidence(turn_id="P01", quote="ho khan ba ngày")],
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
        ClinicalFactsOutput: [facts_before, FAKE_FACTS],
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
    # Turn DCL01 và DCL02 đã được thêm
    turn_ids = [seg["turn_id"] for seg in final_state["transcript"]["segments"]]
    assert "DCL01" in turn_ids
    assert "DCL02" in turn_ids


def test_clarification_no_answers_incomplete(monkeypatch):
    facts_missing = ClinicalFactsOutput(
        facts=[
            ClinicalFact(
                fact_id="F01",
                category="symptom",
                concept="ho",
                text="ho khan ba ngày",
                assertion="present",
                temporality="current",
                evidence=[FactEvidence(turn_id="P01", quote="ho khan ba ngày")],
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
        ClinicalFactsOutput: [facts_missing],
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


def test_clarification_partial_answer_incomplete(monkeypatch):
    facts_before = ClinicalFactsOutput(
        facts=[
            ClinicalFact(
                fact_id="F01",
                category="symptom",
                concept="ho",
                text="ho khan ba ngày",
                assertion="present",
                temporality="current",
                evidence=[FactEvidence(turn_id="P01", quote="ho khan ba ngày")],
            )
        ]
    )

    questions = ClarificationQuestionsOutput(
        questions=[
            ClarificationQuestion(field="assessment", question="Chẩn đoán?"),
            ClarificationQuestion(field="plan", question="Kế hoạch?"),
        ]
    )

    facts_after = ClinicalFactsOutput(
        facts=[
            ClinicalFact(
                fact_id="F01",
                category="symptom",
                concept="ho",
                text="ho khan ba ngày",
                assertion="present",
                temporality="current",
                evidence=[FactEvidence(turn_id="P01", quote="ho khan ba ngày")],
            ),
            ClinicalFact(
                fact_id="F04",
                category="assessment",
                concept="viêm đường hô hấp trên",
                text="viêm đường hô hấp trên",
                assertion="present",
                temporality="current",
                evidence=[FactEvidence(turn_id="DCL01", quote="viêm đường hô hấp trên")],
            ),
        ]
    )

    partial_answers = {
        "encounter_id": "ENC-001",
        "answers": [
            {"field": "assessment", "answer": "Đánh giá viêm đường hô hấp trên."},
        ],
    }

    fake_llm = _QueuedFakeLLM({
        ClinicalFactsOutput: [facts_before, facts_after],
        ClarificationQuestionsOutput: [questions],
    })

    import clinical_agent.graph as graph_module
    monkeypatch.setattr(graph_module, "create_llm", lambda: fake_llm)

    graph = graph_module.build_graph()
    final_state = graph.invoke(_make_initial_state(clarifications=partial_answers, max_rounds=1))

    assert final_state["workflow_status"] == "incomplete"
    assert final_state["clarification_round"] == 1
    assert final_state["soap_output"] is None


def test_icd_node_does_not_call_llm(monkeypatch):
    fake_llm = _QueuedFakeLLM({
        ClinicalFactsOutput: [FAKE_FACTS],
        SOAPOutput: [FAKE_SOAP],
    })

    import clinical_agent.graph as graph_module
    monkeypatch.setattr(graph_module, "create_llm", lambda: fake_llm)

    graph = graph_module.build_graph()
    final_state = graph.invoke(_make_initial_state())

    # create_llm chỉ được gọi 2 lần (extraction + SOAP), ICD node dùng python purely
    assert len(fake_llm.call_log) == 2
    assert final_state["icd_suggestions"]["status"] == "matched"


def test_clarification_encounter_id_mismatch_raises(monkeypatch):
    facts_before = ClinicalFactsOutput(
        facts=[
            ClinicalFact(
                fact_id="F01",
                category="symptom",
                concept="ho",
                text="ho khan ba ngày",
                assertion="present",
                temporality="current",
                evidence=[FactEvidence(turn_id="P01", quote="ho khan ba ngày")],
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
        ClinicalFactsOutput: [facts_before],
        ClarificationQuestionsOutput: [questions],
    })

    import clinical_agent.graph as graph_module
    monkeypatch.setattr(graph_module, "create_llm", lambda: fake_llm)

    graph = graph_module.build_graph()
    initial = _make_initial_state(clarifications=mismatched_answers)

    with pytest.raises(ValueError, match="encounter_id .* does not match"):
        graph.invoke(initial)

