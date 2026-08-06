"""Entry point — chạy Clinical Agent với argparse (Milestone 3.1)."""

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
from clinical_agent.icd_index import build_icd_index, get_index_metadata
from clinical_agent.schemas import (
    CompletenessTemplate,
    MockClarificationAnswers,
)
from clinical_agent.transcript_io import load_transcript

_ROOT = Path(__file__).resolve().parents[2]


def main() -> None:
    """Chạy toàn bộ pipeline Milestone 3.1."""
    parser = argparse.ArgumentParser(
        description="Clinical Documentation Agent — Milestone 3.1 Runner"
    )
    parser.add_argument(
        "--input",
        type=str,
        default=str(_ROOT / "data" / "mock_data" / "transcripts_txt" / "ENC-001.txt"),
        help="Đường dẫn đến file transcript (.txt hoặc .json).",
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
        "--icd-jsonl",
        type=str,
        default=str(_ROOT / "data" / "icd10" / "processed" / "icd10_vi.jsonl"),
        help="Đường dẫn file catalog ICD-10 JSONL.",
    )
    parser.add_argument(
        "--icd-index",
        type=str,
        default=str(_ROOT / "data" / "icd10" / "index" / "icd10_fts.db"),
        help="Đường dẫn file SQLite DB chỉ mục ICD.",
    )
    parser.add_argument(
        "--rebuild-icd-index",
        action="store_true",
        help="Ép buộc rebuild lại SQLite DB index ngay cả khi file DB đã tồn tại.",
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
        help="Số vòng clarification tối đa (chỉ chấp nhận 0 hoặc 1).",
    )

    args = parser.parse_args()

    if args.max_clarification_rounds not in (0, 1):
        print("[ERROR] --max-clarification-rounds chỉ chấp nhận 0 hoặc 1.", file=sys.stderr)
        sys.exit(1)

    input_file = Path(args.input).resolve()
    output_file = Path(args.output).resolve()
    template_file = Path(args.completeness_template).resolve()
    icd_jsonl_file = Path(args.icd_jsonl).resolve()
    icd_index_file = Path(args.icd_index).resolve()

    # 1. Load và parse transcript (.txt hoặc .json)
    try:
        transcript = load_transcript(input_file)
    except Exception as e:
        print(f"[ERROR] Không thể đọc transcript '{input_file}': {e}", file=sys.stderr)
        sys.exit(1)

    # 2. Load và validate completeness template
    if not template_file.exists():
        print(f"[ERROR] Không tìm thấy template file: {template_file}", file=sys.stderr)
        sys.exit(1)
    raw_template = json.loads(template_file.read_text(encoding="utf-8"))
    template = CompletenessTemplate(**raw_template)

    # 3. Đảm bảo SQLite FTS5 ICD Index và Dense Vector Index tồn tại hoặc rebuild
    try:
        from clinical_agent.icd_dense import build_icd_dense_index
        icd_meta = build_icd_index(icd_jsonl_file, icd_index_file, force=args.rebuild_icd_index)
        build_icd_dense_index(icd_jsonl_file, icd_index_file.parent, force=args.rebuild_icd_index)
    except Exception as e:
        print(f"[ERROR] Lỗi xây dựng/đọc chỉ mục ICD SQLite/Dense: {e}", file=sys.stderr)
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

    print(f"\n-> Chạy pipeline Milestone 3.1 cho encounter: {transcript.encounter_id}")
    print(f"   Input Format: {input_file.suffix.upper()}")
    print(f"   Template ID : {template.template_id}")
    print(f"   ICD Index   : {icd_index_file.name} ({icd_meta.get('record_count', 0)} records)")
    print(f"   Has Clarifs : {clarification_answers is not None}")

    # 5. Build và invoke graph
    graph = build_graph()

    initial_state = {
        "transcript": transcript.model_dump(),
        "completeness_template": template.model_dump(),
        "icd_index_path": str(icd_index_file),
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
        "icd_eligibility": None,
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
        "icd_eligibility": final_state["icd_eligibility"],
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
