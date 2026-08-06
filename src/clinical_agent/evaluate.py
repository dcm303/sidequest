"""Batch evaluation runner cho Clinical Agent (Milestone 3.1)."""

import argparse
import json
import sqlite3
import sys
from pathlib import Path

_SRC = Path(__file__).resolve().parents[1]
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from dotenv import load_dotenv

load_dotenv()

from clinical_agent.graph import build_graph
from clinical_agent.icd_index import build_icd_index

_ROOT = Path(__file__).resolve().parents[2]


def _normalize_text(text: str) -> str:
    return " ".join(text.casefold().split())


def evaluate_single_case(
    case_id: str,
    raw_transcript: dict,
    expectation: dict,
    graph,
    raw_template: dict,
    icd_index_path: str,
    raw_clarification: dict | None = None,
    max_clarification_rounds: int = 1,
) -> tuple[bool, dict, dict | None]:
    """Đánh giá một case đối chiếu với expectation dict (Milestone 3.1)."""
    initial_state = {
        "transcript": raw_transcript,
        "completeness_template": raw_template,
        "icd_index_path": icd_index_path,
        "mock_clarification_answers": raw_clarification,
        "clinical_facts": None,
        "missing_fields": [],
        "has_blocking_missing_fields": False,
        "clarification_questions": [],
        "clarification_round": 0,
        "max_clarification_rounds": max_clarification_rounds,
        "soap_output": None,
        "icd_eligibility": None,
        "icd_suggestions": None,
        "workflow_status": "initialized",
    }

    try:
        final_state = graph.invoke(initial_state)
    except Exception as exc:
        return (
            False,
            {
                "case_id": case_id,
                "passed": False,
                "workflow_status": None,
                "matched_expected_facts": 0,
                "total_expected_facts": len(expectation.get("expected_facts", [])),
                "missing_expected_facts": expectation.get("expected_facts", []),
                "unexpected_facts": [],
                "unexpected_fact_count": 0,
                "forbidden_facts_found": [],
                "unexpected_non_empty_sections": [],
                "error": f"{type(exc).__name__}: {str(exc)}",
            },
            None,
        )

    clinical_facts = (final_state.get("clinical_facts") or {}).get("facts", [])
    soap_output = final_state.get("soap_output")
    icd_suggestions = final_state.get("icd_suggestions")
    workflow_status = final_state.get("workflow_status")

    expected_facts = expectation.get("expected_facts", [])
    forbidden_categories = set(expectation.get("forbidden_categories", []))
    expected_empty_soap_sections = expectation.get("expected_empty_soap_sections", [])

    # 1. Match expected facts
    matched_count = 0
    missing_facts = []
    matched_fact_indices = set()

    for exp in expected_facts:
        exp_cat = exp.get("category")
        exp_concept = exp.get("concept_contains")
        exp_text = exp.get("text_contains")
        exp_assert = exp.get("assertion")
        exp_temp = exp.get("temporality")
        exp_turn = exp.get("evidence_turn_id")

        matched_idx = None
        for idx, fact in enumerate(clinical_facts):
            if exp_cat and fact.get("category") != exp_cat:
                continue
            if exp_assert and fact.get("assertion") != exp_assert:
                continue
            if exp_temp and fact.get("temporality") != exp_temp:
                continue
            if exp_turn:
                fact_turns = [ev.get("turn_id") for ev in fact.get("evidence", [])]
                if exp_turn not in fact_turns:
                    continue
            if exp_concept:
                norm_exp_concept = _normalize_text(exp_concept)
                norm_fact_concept = _normalize_text(fact.get("concept", ""))
                norm_fact_text = _normalize_text(fact.get("text", ""))
                if (
                    norm_exp_concept not in norm_fact_concept
                    and norm_exp_concept not in norm_fact_text
                ):
                    continue
            if exp_text:
                norm_exp_text = _normalize_text(exp_text)
                norm_fact_text = _normalize_text(fact.get("text", ""))
                if norm_exp_text not in norm_fact_text:
                    continue

            matched_idx = idx
            break

        if matched_idx is not None:
            matched_count += 1
            matched_fact_indices.add(matched_idx)
        else:
            missing_facts.append(exp)

    unexpected_facts = [
        fact for idx, fact in enumerate(clinical_facts) if idx not in matched_fact_indices
    ]
    forbidden_found = [
        f for f in clinical_facts if f.get("category") in forbidden_categories
    ]

    unexpected_sections = []
    if soap_output is not None:
        for sec_name in expected_empty_soap_sections:
            sec_items = soap_output.get(sec_name, [])
            if len(sec_items) > 0:
                unexpected_sections.append(sec_name)

    # 2. Milestone 3.1 checks
    fail_on_unexpected = expectation.get("fail_on_unexpected_facts", False)
    passed = (
        matched_count == len(expected_facts)
        and (not fail_on_unexpected or len(unexpected_facts) == 0)
        and len(forbidden_found) == 0
        and len(unexpected_sections) == 0
    )

    # Status check
    if "expected_workflow_status" in expectation:
        if workflow_status != expectation["expected_workflow_status"]:
            passed = False

    # SOAP presence check
    if "expected_soap_present" in expectation:
        if (soap_output is not None) != expectation["expected_soap_present"]:
            passed = False

    # Incomplete case check: soap and icd must be null
    if workflow_status == "incomplete":
        if soap_output is not None or icd_suggestions is not None:
            passed = False

    # Final missing fields check
    missing_fields_state = final_state.get("missing_fields", [])
    if "expected_final_missing_fields" in expectation:
        actual_blocking_fields = {
            m["field"] for m in missing_fields_state if m.get("severity") == "blocking"
        }
        if set(expectation["expected_final_missing_fields"]) != actual_blocking_fields:
            passed = False

    if "expected_warning_fields" in expectation:
        actual_warning_fields = {
            m["field"] for m in missing_fields_state if m.get("severity") == "warning"
        }
        if set(expectation["expected_warning_fields"]) != actual_warning_fields:
            passed = False

    if "expected_clarification_round" in expectation:
        if final_state.get("clarification_round") != expectation["expected_clarification_round"]:
            passed = False

    if "expected_clarification_fields" in expectation:
        actual_clar_fields = {
            q["field"] for q in final_state.get("clarification_questions", [])
        }
        if set(expectation["expected_clarification_fields"]) != actual_clar_fields:
            passed = False

    # ICD checks: candidate code in catalog, requires_doctor_confirmation, doctor-sourced assessment
    segment_by_id = {seg["turn_id"]: seg for seg in raw_transcript.get("segments", [])}
    fact_by_id = {f["fact_id"]: f for f in clinical_facts}

    if icd_suggestions:
        for sugg in icd_suggestions.get("suggestions", []):
            for candidate in sugg.get("candidates", []):
                if candidate.get("requires_doctor_confirmation") is not True:
                    passed = False

            # Check assessment source is doctor
            fact = fact_by_id.get(sugg.get("assessment_fact_id"))
            if fact:
                for ev in fact.get("evidence", []):
                    seg = segment_by_id.get(ev.get("turn_id"))
                    if not seg or seg.get("speaker") != "doctor":
                        passed = False

    # ICD status check
    if "expected_icd_status" in expectation:
        actual_icd_status = icd_suggestions.get("status") if icd_suggestions else None
        if actual_icd_status != expectation["expected_icd_status"]:
            passed = False

    # ICD top code check
    if "expected_top_icd_code" in expectation:
        top_code = None
        if (
            icd_suggestions
            and icd_suggestions.get("suggestions")
            and len(icd_suggestions["suggestions"][0].get("candidates", [])) > 0
        ):
            top_code = icd_suggestions["suggestions"][0]["candidates"][0].get("code")
        if top_code != expectation["expected_top_icd_code"]:
            passed = False

    case_summary = {
        "case_id": case_id,
        "passed": passed,
        "workflow_status": workflow_status,
        "clarification_round": final_state.get("clarification_round"),
        "matched_expected_facts": matched_count,
        "total_expected_facts": len(expected_facts),
        "missing_expected_facts": missing_facts,
        "unexpected_facts": unexpected_facts,
        "unexpected_fact_count": len(unexpected_facts),
        "forbidden_facts_found": forbidden_found,
        "unexpected_non_empty_sections": unexpected_sections,
        "error": None,
    }

    return passed, case_summary, final_state


def main() -> None:
    """Chạy evaluation cho toàn bộ transcript cases."""
    parser = argparse.ArgumentParser(description="Clinical Agent Evaluation Runner — Milestone 3.1")
    parser.add_argument(
        "--cases-dir",
        type=str,
        default=str(_ROOT / "data" / "cases"),
        help="Thư mục chứa các file case transcript JSON.",
    )
    parser.add_argument(
        "--clarifications-dir",
        type=str,
        default=str(_ROOT / "data" / "clarifications"),
        help="Thư mục chứa các file mock clarification JSON.",
    )
    parser.add_argument(
        "--expectations",
        type=str,
        default=str(_ROOT / "data" / "evaluation_expectations.json"),
        help="File JSON chứa kết quả mong đợi.",
    )
    parser.add_argument(
        "--completeness-template",
        type=str,
        default=str(_ROOT / "data" / "completeness" / "general_outpatient_v1.json"),
        help="File JSON completeness template.",
    )
    parser.add_argument(
        "--icd-jsonl",
        type=str,
        default=str(_ROOT / "data" / "icd10" / "processed" / "icd10_vi.jsonl"),
        help="File JSONL mock ICD catalog.",
    )
    parser.add_argument(
        "--icd-index",
        type=str,
        default=str(_ROOT / "data" / "icd10" / "index" / "icd10_fts.db"),
        help="File SQLite DB chỉ mục ICD.",
    )
    parser.add_argument(
        "--rebuild-icd-index",
        action="store_true",
        help="Ép buộc rebuild lại SQLite DB index.",
    )
    parser.add_argument(
        "--outputs-dir",
        type=str,
        default=str(_ROOT / "outputs" / "cases"),
        help="Thư mục lưu kết quả từng case.",
    )
    parser.add_argument(
        "--summary",
        type=str,
        default=str(_ROOT / "outputs" / "evaluation_summary.json"),
        help="File lưu tổng hợp kết quả evaluation.",
    )

    args = parser.parse_args()
    cases_dir = Path(args.cases_dir).resolve()
    clarifications_dir = Path(args.clarifications_dir).resolve()
    expectations_file = Path(args.expectations).resolve()
    template_file = Path(args.completeness_template).resolve()
    icd_jsonl_file = Path(args.icd_jsonl).resolve()
    icd_index_file = Path(args.icd_index).resolve()
    outputs_dir = Path(args.outputs_dir).resolve()
    summary_file = Path(args.summary).resolve()

    if not cases_dir.exists():
        print(f"[ERROR] Không tìm thấy thư mục cases: {cases_dir}", file=sys.stderr)
        sys.exit(1)

    if not expectations_file.exists():
        print(f"[ERROR] Không tìm thấy expectations file: {expectations_file}", file=sys.stderr)
        sys.exit(1)

    expectations = json.loads(expectations_file.read_text(encoding="utf-8"))
    raw_template = json.loads(template_file.read_text(encoding="utf-8"))

    # Đảm bảo SQLite FTS5 DB được xây dựng
    build_icd_index(icd_jsonl_file, icd_index_file, force=args.rebuild_icd_index)

    outputs_dir.mkdir(parents=True, exist_ok=True)
    summary_file.parent.mkdir(parents=True, exist_ok=True)

    case_files = sorted(cases_dir.glob("*.json"))
    print(f"\n-> Khởi động Evaluation Milestone 3.1 trên {len(case_files)} cases...")
    graph = build_graph()

    passed_cases = 0
    failed_cases = 0
    completed_cases = 0
    incomplete_cases = 0
    cases_using_clarification = 0
    icd_matched_cases = 0
    icd_no_match_cases = 0

    case_summaries = []

    for case_file in case_files:
        case_id = case_file.stem
        expectation = expectations.get(case_id, {})
        print(f"\n--- Running: {case_id} ---")

        raw_transcript = json.loads(case_file.read_text(encoding="utf-8"))

        clar_file = clarifications_dir / f"{case_id}.json"
        raw_clarification = None
        if clar_file.exists():
            parsed_clar = json.loads(clar_file.read_text(encoding="utf-8"))
            if parsed_clar.get("encounter_id") == raw_transcript.get("encounter_id"):
                raw_clarification = parsed_clar
            else:
                print(
                    f"   [WARNING] Clarification encounter_id '{parsed_clar.get('encounter_id')}' "
                    f"mismatches transcript encounter_id '{raw_transcript.get('encounter_id')}' for {case_id}. Skipping clarification.",
                    file=sys.stderr,
                )

        passed, case_summary, final_state = evaluate_single_case(
            case_id,
            raw_transcript,
            expectation,
            graph,
            raw_template,
            str(icd_index_file),
            raw_clarification,
        )

        output_case_file = outputs_dir / f"{case_id}_result.json"
        case_summary["output_file"] = str(output_case_file)

        if final_state:
            res = {
                "transcript": final_state["transcript"],
                "clinical_facts": final_state["clinical_facts"],
                "missing_fields": final_state["missing_fields"],
                "has_blocking_missing_fields": final_state["has_blocking_missing_fields"],
                "clarification_questions": final_state["clarification_questions"],
                "clarification_round": final_state["clarification_round"],
                "soap_output": final_state["soap_output"],
                "icd_eligibility": final_state["icd_eligibility"],
                "icd_suggestions": final_state["icd_suggestions"],
                "workflow_status": final_state["workflow_status"],
            }
            output_case_file.write_text(
                json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8"
            )

            wf_status = final_state.get("workflow_status")
            if wf_status == "completed":
                completed_cases += 1
            elif wf_status == "incomplete":
                incomplete_cases += 1

            if final_state.get("clarification_round", 0) > 0:
                cases_using_clarification += 1

            icd_st = (final_state.get("icd_suggestions") or {}).get("status")
            if icd_st == "matched":
                icd_matched_cases += 1
            elif icd_st in ("no_confident_match", "not_codable", "insufficient_specificity"):
                icd_no_match_cases += 1

        if passed:
            passed_cases += 1
            print(
                f"   [PASSED] status={case_summary['workflow_status']}, "
                f"Match {case_summary['matched_expected_facts']}/{case_summary['total_expected_facts']} facts"
            )
        else:
            failed_cases += 1
            if case_summary["error"]:
                print(f"   [FAILED] Error: {case_summary['error']}")
            else:
                print(
                    f"   [FAILED] status={case_summary['workflow_status']}, "
                    f"Missing facts: {len(case_summary['missing_expected_facts'])}, "
                    f"Unexpected facts: {case_summary['unexpected_fact_count']}"
                )

        case_summaries.append(case_summary)

    summary_result = {
        "total_cases": len(case_files),
        "passed_cases": passed_cases,
        "failed_cases": failed_cases,
        "completed_cases": completed_cases,
        "incomplete_cases": incomplete_cases,
        "cases_using_clarification": cases_using_clarification,
        "icd_matched_cases": icd_matched_cases,
        "icd_no_match_cases": icd_no_match_cases,
        "cases": case_summaries,
    }

    summary_file.write_text(
        json.dumps(summary_result, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"\n-> Evaluation hoàn tất. Summary đã lưu: {summary_file}")
    print(f"   Passed: {passed_cases}/{len(case_files)}")


if __name__ == "__main__":
    main()
