"""Tests cho LangGraph graph flow, dùng fake LLM — không cần API key."""

import json
import pytest

from clinical_agent.schemas import (
    ClinicalFactsOutput,
    ClinicalFact,
    SOAPOutput,
    SOAPSectionItem,
)


# ---------------------------------------------------------------------------
# Fixtures: dữ liệu giả lập
# ---------------------------------------------------------------------------

MOCK_TRANSCRIPT_DICT = {
    "encounter_id": "ENC-001",
    "language": "vi",
    "segments": [
        {"turn_id": "P01", "speaker": "patient", "text": "Ho khan ba ngày."},
        {"turn_id": "D01", "speaker": "doctor", "text": "Nhiệt độ 37.2°C. Không ran."},
        {"turn_id": "D02", "speaker": "doctor", "text": "Viêm hô hấp trên. Theo dõi nhà."},
    ],
}

FAKE_FACTS = ClinicalFactsOutput(
    facts=[
        ClinicalFact(fact_id="F001", category="symptom", text="Ho khan", source_turn_ids=["P01"]),
        ClinicalFact(fact_id="F002", category="duration", text="Ba ngày", source_turn_ids=["P01"]),
        ClinicalFact(fact_id="F003", category="vital_sign", text="Nhiệt độ 37.2°C", source_turn_ids=["D01"]),
        ClinicalFact(fact_id="F004", category="physical_exam", text="Phổi không ran", source_turn_ids=["D01"]),
        ClinicalFact(fact_id="F005", category="assessment", text="Viêm đường hô hấp trên", source_turn_ids=["D02"]),
        ClinicalFact(fact_id="F006", category="plan", text="Theo dõi tại nhà, tái khám nếu khó thở", source_turn_ids=["D02"]),
    ]
)

FAKE_SOAP = SOAPOutput(
    subjective=[
        SOAPSectionItem(text="Ho khan ba ngày.", fact_ids=["F001", "F002"]),
    ],
    objective=[
        SOAPSectionItem(text="Nhiệt độ 37.2°C. Phổi không ran.", fact_ids=["F003", "F004"]),
    ],
    assessment=[
        SOAPSectionItem(text="Viêm đường hô hấp trên.", fact_ids=["F005"]),
    ],
    plan=[
        SOAPSectionItem(text="Theo dõi tại nhà.", fact_ids=["F006"]),
    ],
    disclaimer=(
        "Bản nháp do AI tạo nhằm hỗ trợ tài liệu hóa. "
        "Bác sĩ phải kiểm tra và xác nhận trước khi sử dụng."
    ),
)


# ---------------------------------------------------------------------------
# Fake LLM
# ---------------------------------------------------------------------------

class _FakeLLM:
    """Stub LLM trả output cố định. Không gọi API."""

    def __init__(self, fixed_output):
        self._output = fixed_output

    def invoke(self, messages):
        return self._output

    def with_structured_output(self, schema):
        # Trả self vì invoke() đã trả đúng Pydantic object
        return self


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

def test_full_graph_flow(monkeypatch):
    """Graph đi đúng luồng transcript -> facts -> SOAP."""
    call_count = [0]

    def fake_create_llm():
        call_count[0] += 1
        # Lần 1: extract_clinical_facts -> FAKE_FACTS
        # Lần 2: generate_soap -> FAKE_SOAP
        if call_count[0] == 1:
            return _FakeLLM(FAKE_FACTS)
        return _FakeLLM(FAKE_SOAP)

    import clinical_agent.graph as graph_module
    monkeypatch.setattr(graph_module, "create_llm", fake_create_llm)

    from clinical_agent.graph import build_graph

    graph = build_graph()
    final_state = graph.invoke(
        {
            "transcript": MOCK_TRANSCRIPT_DICT,
            "clinical_facts": None,
            "soap_output": None,
        }
    )

    # Verify clinical_facts
    assert final_state["clinical_facts"] is not None
    facts = ClinicalFactsOutput(**final_state["clinical_facts"])
    assert len(facts.facts) == 6
    assert facts.facts[0].fact_id == "F001"

    # Verify soap_output
    assert final_state["soap_output"] is not None
    soap = SOAPOutput(**final_state["soap_output"])
    assert len(soap.assessment) == 1
    assert "F005" in soap.assessment[0].fact_ids


def test_generate_soap_node_uses_only_clinical_facts(monkeypatch):
    """Node generate_soap nhận clinical_facts và sinh đúng SOAP output.

    Verify gián tiếp: SOAP output chứa fact_ids từ clinical_facts,
    không chứa nội dung hallucinate từ transcript.
    """
    call_count = [0]

    def fake_create_llm():
        call_count[0] += 1
        if call_count[0] == 1:
            return _FakeLLM(FAKE_FACTS)
        return _FakeLLM(FAKE_SOAP)

    import clinical_agent.graph as graph_module
    monkeypatch.setattr(graph_module, "create_llm", fake_create_llm)

    from clinical_agent.graph import build_graph
    graph = build_graph()
    final_state = graph.invoke(
        {
            "transcript": MOCK_TRANSCRIPT_DICT,
            "clinical_facts": None,
            "soap_output": None,
        }
    )

    soap = SOAPOutput(**final_state["soap_output"])
    facts = ClinicalFactsOutput(**final_state["clinical_facts"])
    fact_ids_in_output = {f.fact_id for f in facts.facts}

    # Tất cả fact_ids trong SOAP phải xuất phát từ clinical_facts
    for section in [soap.subjective, soap.objective, soap.assessment, soap.plan]:
        for item in section:
            for fid in item.fact_ids:
                assert fid in fact_ids_in_output, (
                    f"SOAP tham chiếu fact_id '{fid}' không có trong clinical_facts"
                )
    # create_llm được gọi đúng 2 lần (1 lần mỗi node)
    assert call_count[0] == 2


def test_output_json_serializable():
    """Output có thể serialize sang JSON không lỗi."""
    result = {
        "transcript": MOCK_TRANSCRIPT_DICT,
        "clinical_facts": FAKE_FACTS.model_dump(),
        "soap_output": FAKE_SOAP.model_dump(),
    }
    serialized = json.dumps(result, ensure_ascii=False)
    parsed = json.loads(serialized)
    assert parsed["clinical_facts"]["facts"][0]["fact_id"] == "F001"
    assert parsed["soap_output"]["disclaimer"] != ""
