"""LangGraph state, nodes và graph builder cho Clinical Agent (Milestone 3.1)."""

import json
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from clinical_agent.completeness import detect_missing_fields
from clinical_agent.icd import assess_icd_eligibility, retrieve_icd_suggestions
from clinical_agent.llm import create_llm
from clinical_agent.prompts import (
    CLARIFICATION_SYSTEM,
    FACT_EXTRACTION_SYSTEM,
    SOAP_GENERATION_SYSTEM,
)
from clinical_agent.schemas import (
    CandidateFactsLLMOutput,
    ClarificationQuestionsOutput,
    ClinicalFactsOutput,
    CompletenessTemplate,
    ICDEligibilityOutput,
    MockClarificationAnswers,
    SOAPOutput,
    Transcript,
    TranscriptSegment,
    resolve_and_ground_clinical_facts,
    validate_soap_references,
)


# ---------------------------------------------------------------------------
# State
# ---------------------------------------------------------------------------

class ClinicalAgentState(TypedDict):
    """State được truyền qua các nodes trong LangGraph (Milestone 3.1)."""

    transcript: dict
    completeness_template: dict
    icd_index_path: str
    mock_clarification_answers: dict | None

    clinical_facts: dict | None
    extraction_status: str
    extraction_issues: list[dict]

    missing_fields: list[dict]
    has_blocking_missing_fields: bool

    clarification_questions: list[dict]
    clarification_round: int
    max_clarification_rounds: int

    soap_output: dict | None
    icd_eligibility: dict | None
    icd_suggestions: dict | None

    workflow_status: str


# ---------------------------------------------------------------------------
# Node 1: extract_clinical_facts
# ---------------------------------------------------------------------------

def extract_clinical_facts(state: ClinicalAgentState) -> dict:
    """Node 1: Trích xuất candidate facts từ transcript và Python resolve grounding."""
    transcript_obj = Transcript(**state["transcript"])

    transcript_text = "\n".join(
        f"[{seg.turn_id}] {seg.speaker.upper()}: {seg.text}"
        for seg in transcript_obj.segments
    )

    candidate_output: CandidateFactsLLMOutput | None = None
    llm_err_msg: str | None = None

    try:
        llm = create_llm().with_structured_output(CandidateFactsLLMOutput)
        candidate_output = llm.invoke(
            [
                {"role": "system", "content": FACT_EXTRACTION_SYSTEM},
                {"role": "user", "content": f"Transcript:\n{transcript_text}"},
            ]
        )
    except Exception as e:
        llm_err_msg = str(e)

    result: ClinicalFactsOutput = resolve_and_ground_clinical_facts(
        candidate_output, transcript_obj, llm_error_message=llm_err_msg
    )

    print("\n=== [Node 1] Grounded Clinical Facts Extracted ===")
    print(f"  Status : {result.status}")
    print(f"  Issues : {len(result.issues)}")
    for fact in result.facts:
        ev_str = ", ".join(
            f"{ev.turn_id} -> '{ev.quote}' [{ev.start_in_turn}:{ev.end_in_turn}]"
            for ev in fact.evidence
        )
        atype_str = f" | assessment_type={fact.assessment_type}" if fact.assessment_type else ""
        print(
            f"  [{fact.fact_id}] {fact.category} | concept={fact.concept} | "
            f"assertion={fact.assertion} | temporality={fact.temporality}{atype_str}"
        )
        print(f"        text: {fact.text}")
        print(f"        evidence: {ev_str}")

    wf_status = "extraction_failed" if result.status == "failed" else "facts_extracted"

    return {
        "clinical_facts": result.model_dump(),
        "extraction_status": result.status,
        "extraction_issues": [issue.model_dump() for issue in result.issues],
        "workflow_status": wf_status,
    }


def route_after_fact_extraction(state: ClinicalAgentState) -> str:
    """Router phân nhánh dựa trên trạng thái trích xuất của Extractor Node."""
    status = state.get("extraction_status")
    wf_status = state.get("workflow_status")
    if status == "failed" or wf_status == "extraction_failed":
        return "finish_extraction_failed"
    return "detect_missing_fields"


# ---------------------------------------------------------------------------
# Node 2: detect_missing_fields_node
# ---------------------------------------------------------------------------

def detect_missing_fields_node(state: ClinicalAgentState) -> dict:
    """Node 2: Deterministic missing-field detection từ template."""
    facts_output = ClinicalFactsOutput(**state["clinical_facts"])
    transcript_obj = Transcript(**state["transcript"])
    template_obj = CompletenessTemplate(**state["completeness_template"])

    missing_output = detect_missing_fields(
        facts_output, transcript_obj, template_obj
    )

    if missing_output.has_blocking_missing_fields:
        if state["clarification_round"] < state["max_clarification_rounds"]:
            status = "needs_clarification"
        else:
            status = "incomplete"
    else:
        status = "ready_for_soap"

    print("\n=== [Node 2] Completeness Check ===")
    print(f"  Missing fields count : {len(missing_output.missing_fields)}")
    print(f"  Has blocking missing : {missing_output.has_blocking_missing_fields}")
    print(f"  Workflow Status      : {status}")

    return {
        "missing_fields": [m.model_dump() for m in missing_output.missing_fields],
        "has_blocking_missing_fields": missing_output.has_blocking_missing_fields,
        "workflow_status": status,
    }


def route_after_missing_detection(state: ClinicalAgentState) -> str:
    """Router sau missing detection."""
    if not state["has_blocking_missing_fields"]:
        return "generate_soap"

    if state["clarification_round"] >= state["max_clarification_rounds"]:
        return "finish_incomplete"

    return "generate_clarification_questions"


# ---------------------------------------------------------------------------
# Node 3: generate_clarification_questions
# ---------------------------------------------------------------------------

def generate_clarification_questions(state: ClinicalAgentState) -> dict:
    """Node 3: Gọi LLM tạo câu hỏi cho blocking missing fields."""
    blocking_fields = [
        f for f in state["missing_fields"] if f["severity"] == "blocking"
    ]

    fields_json = json.dumps(blocking_fields, ensure_ascii=False, indent=2)

    llm = create_llm().with_structured_output(ClarificationQuestionsOutput)

    result: ClarificationQuestionsOutput = llm.invoke(
        [
            {"role": "system", "content": CLARIFICATION_SYSTEM},
            {"role": "user", "content": f"Blocking missing fields:\n{fields_json}"},
        ]
    )

    # Validate câu hỏi khớp đúng tập blocking fields
    ques_fields = {q.field for q in result.questions}
    block_fields = {f["field"] for f in blocking_fields}
    if ques_fields != block_fields:
        raise ValueError(
            f"Generated clarification questions fields {ques_fields} "
            f"do not match blocking fields {block_fields}."
        )

    print("\n=== [Node 3] Clarification Questions Generated ===")
    for q in result.questions:
        print(f"  [{q.field}]: {q.question}")

    return {
        "clarification_questions": [q.model_dump() for q in result.questions],
        "workflow_status": "clarification_questions_generated",
    }


def route_after_clarification_questions(state: ClinicalAgentState) -> str:
    """Router sau câu hỏi clarification."""
    answers = state.get("mock_clarification_answers")
    if answers and answers.get("answers"):
        return "apply_mock_clarification"
    return "finish_incomplete"


# ---------------------------------------------------------------------------
# Node 4: apply_mock_clarification
# ---------------------------------------------------------------------------

def apply_mock_clarification(state: ClinicalAgentState) -> dict:
    """Node 4: Append doctor turns từ mock answers vào transcript."""
    transcript_obj = Transcript(**state["transcript"])
    answers_obj = MockClarificationAnswers(**state["mock_clarification_answers"])

    if answers_obj.encounter_id != transcript_obj.encounter_id:
        raise ValueError(
            f"Mock clarification encounter_id '{answers_obj.encounter_id}' "
            f"does not match transcript encounter_id '{transcript_obj.encounter_id}'."
        )

    blocking_field_names = {
        f["field"] for f in state["missing_fields"] if f["severity"] == "blocking"
    }

    existing_turn_ids = {seg.turn_id for seg in transcript_obj.segments}
    new_segments = list(transcript_obj.segments)

    dcl_idx = 1
    for ans in answers_obj.answers:
        if ans.field in blocking_field_names:
            while f"DCL{dcl_idx:02d}" in existing_turn_ids:
                dcl_idx += 1
            turn_id = f"DCL{dcl_idx:02d}"
            existing_turn_ids.add(turn_id)

            new_segments.append(
                TranscriptSegment(
                    turn_id=turn_id,
                    speaker="doctor",
                    text=ans.answer,
                )
            )
            dcl_idx += 1

    updated_transcript = Transcript(
        encounter_id=transcript_obj.encounter_id,
        language=transcript_obj.language,
        segments=new_segments,
    )

    print("\n=== [Node 4] Applied Mock Doctor Clarifications ===")
    print(f"  Segments count updated: {len(updated_transcript.segments)}")

    return {
        "transcript": updated_transcript.model_dump(),
        "mock_clarification_answers": None,
        "clinical_facts": None,
        "missing_fields": [],
        "has_blocking_missing_fields": False,
        "clarification_round": state["clarification_round"] + 1,
        "soap_output": None,
        "icd_eligibility": None,
        "icd_suggestions": None,
        "workflow_status": "clarification_applied",
    }


# ---------------------------------------------------------------------------
# Node 5: generate_soap
# ---------------------------------------------------------------------------

def generate_soap(state: ClinicalAgentState) -> dict:
    """Node 5: Sinh SOAP note từ clinical facts (chỉ đọc facts)."""
    facts_output = ClinicalFactsOutput(**state["clinical_facts"])

    facts_json = json.dumps(
        state["clinical_facts"], ensure_ascii=False, indent=2
    )

    llm = create_llm().with_structured_output(SOAPOutput)

    result: SOAPOutput = llm.invoke(
        [
            {"role": "system", "content": SOAP_GENERATION_SYSTEM},
            {"role": "user", "content": f"Clinical facts:\n{facts_json}"},
        ]
    )

    validate_soap_references(result, facts_output)

    print("\n=== [Node 5] SOAP Note Generated ===")
    print(f"  Subjective  : {len(result.subjective)} items")
    print(f"  Objective   : {len(result.objective)} items")
    print(f"  Assessment  : {len(result.assessment)} items")
    print(f"  Plan        : {len(result.plan)} items")

    return {
        "soap_output": result.model_dump(),
        "workflow_status": "soap_generated",
    }


# ---------------------------------------------------------------------------
# Node 6: assess_icd_eligibility_node
# ---------------------------------------------------------------------------

def assess_icd_eligibility_node(state: ClinicalAgentState) -> dict:
    """Node 6: Đánh giá xem hồ sơ có đủ điều kiện gán mã ICD không."""
    facts_output = ClinicalFactsOutput(**state["clinical_facts"])
    transcript_obj = Transcript(**state["transcript"])

    eligibility = assess_icd_eligibility(facts_output.facts, transcript_obj)

    if eligibility.status == "eligible":
        status = "icd_search_ready"
    else:
        status = "icd_not_codable"

    print("\n=== [Node 6] ICD Eligibility Assessed ===")
    print(f"  Status      : {eligibility.status}")
    print(f"  Assessments : {len(eligibility.assessments)}")

    return {
        "icd_eligibility": eligibility.model_dump(),
        "workflow_status": status,
    }


def route_after_icd_eligibility(state: ClinicalAgentState) -> str:
    """Router phân nhánh dựa trên tính đủ điều kiện ICD."""
    eligibility = state.get("icd_eligibility") or {}
    if eligibility.get("status") == "eligible":
        return "retrieve_icd_candidates"
    return "complete_without_icd"


# ---------------------------------------------------------------------------
# Node 7: retrieve_icd_candidates
# ---------------------------------------------------------------------------

def retrieve_icd_candidates(state: ClinicalAgentState) -> dict:
    """Node 7: Retrieval deterministic ICD candidates từ SQLite FTS5 index."""
    facts_output = ClinicalFactsOutput(**state["clinical_facts"])
    eligibility = ICDEligibilityOutput(**state["icd_eligibility"])
    index_path = state["icd_index_path"]
    retriever_type = state.get("retriever_type", "stage_4_hybrid_rrf")

    suggestions_output = retrieve_icd_suggestions(
        eligibility, facts_output.facts, index_path, retriever_type=retriever_type
    )

    print("\n=== [Node 7] ICD Candidates Retrieved ===")
    print(f"  Status      : {suggestions_output.status}")
    print(f"  Suggestions : {len(suggestions_output.suggestions)}")

    return {
        "icd_suggestions": suggestions_output.model_dump(),
        "workflow_status": "completed",
    }


# ---------------------------------------------------------------------------
# Node 8: complete_without_icd
# ---------------------------------------------------------------------------

def complete_without_icd(state: ClinicalAgentState) -> dict:
    """Node 8: Kết thúc thành công nhưng không tạo gợi ý ICD (not_codable / no_assessment)."""
    facts_output = ClinicalFactsOutput(**state["clinical_facts"])
    eligibility = ICDEligibilityOutput(**state["icd_eligibility"])
    index_path = state["icd_index_path"]
    retriever_type = state.get("retriever_type", "stage_4_hybrid_rrf")

    suggestions_output = retrieve_icd_suggestions(
        eligibility, facts_output.facts, index_path, retriever_type=retriever_type
    )

    print("\n=== [Node 8] Completed Without ICD Suggestions ===")
    print(f"  Eligibility Status : {eligibility.status}")

    return {
        "icd_suggestions": suggestions_output.model_dump(),
        "workflow_status": "completed",
    }


# ---------------------------------------------------------------------------
# Node 9: finish_incomplete
# ---------------------------------------------------------------------------

def finish_incomplete(state: ClinicalAgentState) -> dict:
    """Node 9: Kết thúc luồng incomplete khi còn thiếu blocking field."""
    print("\n=== [Node 9] Workflow Finished Incomplete ===")
    print(f"  Clarification Round : {state['clarification_round']}")
    print(f"  Blocking missing    : {state['has_blocking_missing_fields']}")

    return {
        "soap_output": None,
        "icd_eligibility": None,
        "icd_suggestions": None,
        "workflow_status": "incomplete",
    }


# ---------------------------------------------------------------------------
# Node 10: finish_extraction_failed
# ---------------------------------------------------------------------------

def finish_extraction_failed(state: ClinicalAgentState) -> dict:
    """Node 10: Kết thúc an toàn khi trích xuất dữ kiện bị lỗi không khôi phục được."""
    print("\n=== [Node 10] Workflow Finished Extraction Failed ===")
    print(f"  Issues count : {len(state.get('extraction_issues', []))}")

    return {
        "soap_output": None,
        "icd_eligibility": None,
        "icd_suggestions": None,
        "workflow_status": "extraction_failed",
    }


# ---------------------------------------------------------------------------
# Graph builder
# ---------------------------------------------------------------------------

def build_graph():
    """Xây dựng và compile LangGraph cho Milestone 3.1."""
    builder = StateGraph(ClinicalAgentState)

    builder.add_node("extract_clinical_facts", extract_clinical_facts)
    builder.add_node("detect_missing_fields", detect_missing_fields_node)
    builder.add_node(
        "generate_clarification_questions", generate_clarification_questions
    )
    builder.add_node("apply_mock_clarification", apply_mock_clarification)
    builder.add_node("generate_soap", generate_soap)
    builder.add_node("assess_icd_eligibility", assess_icd_eligibility_node)
    builder.add_node("retrieve_icd_candidates", retrieve_icd_candidates)
    builder.add_node("complete_without_icd", complete_without_icd)
    builder.add_node("finish_incomplete", finish_incomplete)
    builder.add_node("finish_extraction_failed", finish_extraction_failed)

    builder.add_edge(START, "extract_clinical_facts")
    builder.add_conditional_edges(
        "extract_clinical_facts",
        route_after_fact_extraction,
        {
            "detect_missing_fields": "detect_missing_fields",
            "finish_extraction_failed": "finish_extraction_failed",
        },
    )

    builder.add_conditional_edges(
        "detect_missing_fields",
        route_after_missing_detection,
        {
            "generate_soap": "generate_soap",
            "generate_clarification_questions": "generate_clarification_questions",
            "finish_incomplete": "finish_incomplete",
        },
    )

    builder.add_conditional_edges(
        "generate_clarification_questions",
        route_after_clarification_questions,
        {
            "apply_mock_clarification": "apply_mock_clarification",
            "finish_incomplete": "finish_incomplete",
        },
    )

    builder.add_edge("apply_mock_clarification", "extract_clinical_facts")
    builder.add_edge("generate_soap", "assess_icd_eligibility")

    builder.add_conditional_edges(
        "assess_icd_eligibility",
        route_after_icd_eligibility,
        {
            "retrieve_icd_candidates": "retrieve_icd_candidates",
            "complete_without_icd": "complete_without_icd",
        },
    )

    builder.add_edge("retrieve_icd_candidates", END)
    builder.add_edge("complete_without_icd", END)
    builder.add_edge("finish_incomplete", END)
    builder.add_edge("finish_extraction_failed", END)

    return builder.compile()
