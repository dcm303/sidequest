"""LangGraph state, nodes và graph builder."""

import json
from typing import TypedDict

from langgraph.graph import StateGraph, START, END

from clinical_agent.llm import create_llm
from clinical_agent.schemas import (
    ClinicalFactsOutput,
    SOAPOutput,
    Transcript,
    validate_fact_references,
    validate_soap_references,
)
from clinical_agent.prompts import FACT_EXTRACTION_SYSTEM, SOAP_GENERATION_SYSTEM


# ---------------------------------------------------------------------------
# State
# ---------------------------------------------------------------------------

class ClinicalAgentState(TypedDict):
    """State được truyền qua các nodes trong LangGraph.

    Mỗi node nhận toàn bộ state và trả về dict chứa
    chỉ các key mà node đó cập nhật.
    """

    transcript: dict           # raw dict từ mock_transcript.json
    clinical_facts: dict | None    # output của extract_clinical_facts
    soap_output: dict | None       # output của generate_soap


# ---------------------------------------------------------------------------
# Node 1: extract_clinical_facts
# ---------------------------------------------------------------------------

def extract_clinical_facts(state: ClinicalAgentState) -> dict:
    """Node 1: Trích xuất clinical facts từ transcript.

    Input:  state["transcript"]
    Output: {"clinical_facts": dict}
    """
    # Tái tạo Transcript object để dùng trong validation
    transcript_obj = Transcript(**state["transcript"])

    # Chuẩn bị nội dung transcript dạng text cho LLM
    transcript_text = "\n".join(
        f"[{seg.turn_id}] {seg.speaker.upper()}: {seg.text}"
        for seg in transcript_obj.segments
    )

    # Lấy LLM với structured output
    llm = create_llm().with_structured_output(ClinicalFactsOutput)

    # Gọi LLM
    result: ClinicalFactsOutput = llm.invoke(
        [
            {"role": "system", "content": FACT_EXTRACTION_SYSTEM},
            {"role": "user", "content": f"Transcript:\n{transcript_text}"},
        ]
    )

    # Grounding validation
    validate_fact_references(result, transcript_obj)

    # In để người học quan sát
    print("\n=== [Node 1] Clinical Facts Extracted ===")
    for fact in result.facts:
        print(f"  [{fact.fact_id}] ({fact.category}) {fact.text}")
        print(f"        source: {fact.source_turn_ids}")

    return {"clinical_facts": result.model_dump()}


# ---------------------------------------------------------------------------
# Node 2: generate_soap
# ---------------------------------------------------------------------------

def generate_soap(state: ClinicalAgentState) -> dict:
    """Node 2: Sinh SOAP note từ clinical facts.

    Input:  state["clinical_facts"]   <- KHÔNG đọc transcript
    Output: {"soap_output": dict}
    """
    # Tái tạo ClinicalFactsOutput để validation
    facts_output = ClinicalFactsOutput(**state["clinical_facts"])

    # Chuẩn bị facts dạng JSON cho LLM
    facts_json = json.dumps(
        state["clinical_facts"], ensure_ascii=False, indent=2
    )

    # Lấy LLM với structured output
    llm = create_llm().with_structured_output(SOAPOutput)

    # Gọi LLM — chỉ truyền facts, không truyền lại transcript
    result: SOAPOutput = llm.invoke(
        [
            {"role": "system", "content": SOAP_GENERATION_SYSTEM},
            {"role": "user", "content": f"Clinical facts:\n{facts_json}"},
        ]
    )

    # Grounding validation
    validate_soap_references(result, facts_output)

    # In để người học quan sát
    print("\n=== [Node 2] SOAP Note Generated ===")
    print(f"  Subjective  : {len(result.subjective)} items")
    print(f"  Objective   : {len(result.objective)} items")
    print(f"  Assessment  : {len(result.assessment)} items")
    print(f"  Plan        : {len(result.plan)} items")
    print(f"  Disclaimer  : {result.disclaimer}")

    return {"soap_output": result.model_dump()}


# ---------------------------------------------------------------------------
# Graph builder
# ---------------------------------------------------------------------------

def build_graph():  # -> CompiledStateGraph (type omitted để tránh import thừa)
    """Xây dựng và compile LangGraph.

    Returns:
        Compiled graph sẵn sàng để invoke.
    """
    builder = StateGraph(ClinicalAgentState)

    builder.add_node("extract_clinical_facts", extract_clinical_facts)
    builder.add_node("generate_soap", generate_soap)

    builder.add_edge(START, "extract_clinical_facts")
    builder.add_edge("extract_clinical_facts", "generate_soap")
    builder.add_edge("generate_soap", END)

    return builder.compile()
