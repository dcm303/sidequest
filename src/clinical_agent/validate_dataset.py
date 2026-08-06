"""Module kiểm tra và xác thực toàn bộ tập tin transcript TXT trong dataset."""

import argparse
import json
import sys
from pathlib import Path

from clinical_agent.transcript_io import load_txt_transcript

_ROOT = Path(__file__).resolve().parent.parent.parent


def validate_dataset(input_dir: Path) -> dict:
    """Khám phá và xác thực toàn bộ tập tin ENC-*.txt trong thư mục."""
    txt_files = sorted(input_dir.glob("ENC-*.txt"))
    if not txt_files:
        # Fallback tìm mọi file .txt
        txt_files = sorted(input_dir.glob("*.txt"))

    total_files = len(txt_files)
    valid_files = 0
    invalid_files = 0
    total_segments = 0
    doctor_segments = 0
    patient_segments = 0
    errors = []

    seen_encounter_ids = set()

    for txt_file in txt_files:
        file_errors = []
        try:
            transcript = load_txt_transcript(txt_file)

            if transcript.encounter_id in seen_encounter_ids:
                file_errors.append(f"Duplicate encounter_id: '{transcript.encounter_id}'")
            else:
                seen_encounter_ids.add(transcript.encounter_id)

            d_count = sum(1 for s in transcript.segments if s.speaker == "doctor")
            p_count = sum(1 for s in transcript.segments if s.speaker == "patient")

            total_segments += len(transcript.segments)
            doctor_segments += d_count
            patient_segments += p_count

            if not file_errors:
                valid_files += 1
            else:
                invalid_files += 1
                errors.append({"file": txt_file.name, "errors": file_errors})

        except Exception as e:
            invalid_files += 1
            errors.append({"file": txt_file.name, "errors": [str(e)]})

    return {
        "total_files": total_files,
        "valid_files": valid_files,
        "invalid_files": invalid_files,
        "total_segments": total_segments,
        "doctor_segments": doctor_segments,
        "patient_segments": patient_segments,
        "errors": errors,
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Dataset Validator — Xác thực tập dữ liệu transcript TXT."
    )
    parser.add_argument(
        "--input-dir",
        type=str,
        default=str(_ROOT / "data" / "mock_data" / "transcripts_txt"),
        help="Thư mục chứa các tập tin transcript .txt",
    )
    parser.add_argument(
        "--output",
        type=str,
        default=str(_ROOT / "outputs" / "dataset_validation.json"),
        help="Tập tin JSON đầu ra báo cáo xác thực.",
    )

    args = parser.parse_args()
    input_dir = Path(args.input_dir).resolve()
    output_file = Path(args.output).resolve()

    if not input_dir.exists():
        print(f"[ERROR] Thư mục đầu vào không tồn tại: {input_dir}", file=sys.stderr)
        sys.exit(1)

    result = validate_dataset(input_dir)

    output_file.parent.mkdir(parents=True, exist_ok=True)
    output_file.write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    print("\n=== Dataset Validation Summary ===")
    print(f"Total files    : {result['total_files']}")
    print(f"Valid files    : {result['valid_files']}")
    print(f"Invalid files  : {result['invalid_files']}")
    print(f"Total segments : {result['total_segments']}")
    print(f"Doctor turns   : {result['doctor_segments']}")
    print(f"Patient turns  : {result['patient_segments']}")
    if result["errors"]:
        print(f"[WARNING] {len(result['errors'])} files failed validation:")
        for err in result["errors"]:
            print(f"  - {err['file']}: {err['errors']}")

    if result["invalid_files"] > 0:
        sys.exit(1)


if __name__ == "__main__":
    main()
