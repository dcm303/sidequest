"""Entry point — chạy Clinical Documentation Agent với argparse (Milestone 3)."""

import argparse
import json
import sys
from pathlib import Path

_SRC = Path(__file__).resolve().parents[1]
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from dotenv import load_dotenv

load_dotenv()

from clinical_agent.graph import build_graph
from clinical_agent.schemas import (
    CompletenessTemplate,
    ICDEntry,
    MockClarificationAnswers,
    Transcript,
)

_ROOT = Path(__file__).resolve().parents[2]


def main() -> None:
    """Chạy toàn bộ pipeline Milestone 3."""
    parser = argparse.ArgumentParser(
        description="Clinical Documentation Agent — Milestone 3 Runner"
    )
    parser.add_argument(
        "--input",
        type=str,
        default=str(_ROOT / "data" / "cases" / "case_001_happy_path.json"),
        help="Đường dẫn đến file transcript JSON đầu vào.",
    )
    parser.add_argument(
        "--output",
        type=str,
        default=str(_ROOT / "outputs" / "result.json"),
        help="Đường dẫn file lưu kết quả JSON đầu ra.",
    )
    parser.add_argument(
        "--completeness-template",
        type=str,
        default=str(_ROOT / "data" / "completeness" / "general_outpatient_v1.json"),
        help="Đường dẫn file completeness template JSON.",
    )
    parser.add_argument(
        "--icd-catalog",
        type=str,
        default=str(_ROOT / "data" / "icd" / "mock_icd_catalog.json"),
        help="Đường dẫn file mock ICD catalog JSON.",
    )
    parser.add_argument(
        "--clarifications",
        type=str,
        default=None,
        help="Đường dẫn file mock doctor clarification answers JSON (optional).",
    )
    parser.add_argument(
        "--max-clarification-rounds",
        type=int,
        default=1,
        help="Số vòng clarification tối đa (chỉ chấp nhận 0 hoặc 1 trong Milestone 3).",
    )

    args = parser.parse_args()

    if args.max_clarification_rounds not in (0, 1):
        print("[ERROR] --max-clarification-rounds chỉ chấp nhận 0 hoặc 1.", file=sys.stderr)
        sys.exit(1)

    input_file = Path(args.input).resolve()
    output_file = Path(args.output).resolve()
    template_file = Path(args.completeness_template).resolve()
    icd_file = Path(args.icd_catalog).resolve()

    # 1. Load và validate transcript
    if not input_file.exists():
        print(f"[ERROR] Không tìm thấy file transcript: {input_file}", file=sys.stderr)
        sys.exit(1)
    raw_transcript = json.loads(input_file.read_text(encoding="utf-8"))
    transcript = Transcript(**raw_transcript)

    # 2. Load và validate template
    if not template_file.exists():
        print(f"[ERROR] Không tìm thấy template file: {template_file}", file=sys.stderr)
        sys.exit(1)
    raw_template = json.loads(template_file.read_text(encoding="utf-8"))
    template = CompletenessTemplate(**raw_template)

    # 3. Load và validate ICD catalog
    if not icd_file.exists():
        print(f"[ERROR] Không tìm thấy ICD catalog file: {icd_file}", file=sys.stderr)
        sys.exit(1)
    raw_icd = json.loads(icd_file.read_text(encoding="utf-8"))
    catalog = [ICDEntry(**item) for item in raw_icd]
    icd_codes = [c.code for c in catalog]
    if len(icd_codes) != len(set(icd_codes)):
        print("[ERROR] Duplicate ICD codes found in catalog.", file=sys.stderr)
        sys.exit(1)

    # 4. Load và validate clarification answers (nếu có)
    clarification_answers = None
    if args.clarifications:
        clar_file = Path(args.clarifications).resolve()
        if not clar_file.exists():
            print(f"[ERROR] Không tìm thấy file clarifications: {clar_file}", file=sys.stderr)
            sys.exit(1)
        raw_clar = json.loads(clar_file.read_text(encoding="utf-8"))
        clarification_answers = MockClarificationAnswers(**raw_clar)
        if clarification_answers.encounter_id != transcript.encounter_id:
            print(
                f"[ERROR] Clarification encounter_id '{clarification_answers.encounter_id}' "
                f"không khớp transcript encounter_id '{transcript.encounter_id}'.",
                file=sys.stderr,
            )
            sys.exit(1)

    print(f"\n-> Chạy pipeline cho encounter: {transcript.encounter_id}")
    print(f"   Template ID : {template.template_id}")
    print(f"   ICD Catalog : {len(catalog)} entries")
    print(f"   Has Clarifs : {clarification_answers is not None}")

    # 5. Build và invoke graph
    graph = build_graph()

    initial_state = {
        "transcript": transcript.model_dump(),
        "completeness_template": template.model_dump(),
        "icd_catalog": [c.model_dump() for c in catalog],
        "mock_clarification_answers": clarification_answers.model_dump()
        if clarification_answers
        else None,
        "clinical_facts": None,
        "missing_fields": [],
        "has_blocking_missing_fields": False,
        "clarification_questions": [],
        "clarification_round": 0,
        "max_clarification_rounds": args.max_clarification_rounds,
        "soap_output": None,
        "icd_suggestions": None,
        "workflow_status": "initialized",
    }

    final_state = graph.invoke(initial_state)

    # 6. Lưu output
    output_file.parent.mkdir(parents=True, exist_ok=True)
    result = {
        "transcript": final_state["transcript"],
        "clinical_facts": final_state["clinical_facts"],
        "missing_fields": final_state["missing_fields"],
        "has_blocking_missing_fields": final_state["has_blocking_missing_fields"],
        "clarification_questions": final_state["clarification_questions"],
        "clarification_round": final_state["clarification_round"],
        "soap_output": final_state["soap_output"],
        "icd_suggestions": final_state["icd_suggestions"],
        "workflow_status": final_state["workflow_status"],
    }
    output_file.write_text(
        json.dumps(result, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"\n-> Kết quả đã lưu: {output_file}")
    print(f"   Workflow Status: {final_state['workflow_status']}")


if __name__ == "__main__":
    main()
