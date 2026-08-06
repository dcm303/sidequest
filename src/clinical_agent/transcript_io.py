"""Module hỗ trợ đọc và parse transcript (JSON và TXT)."""

import json
from pathlib import Path

from clinical_agent.schemas import Transcript, TranscriptSegment

SPEAKER_MAPPING = {
    "Bác sĩ:": ("doctor", "D"),
    "Bệnh nhân:": ("patient", "P"),
}


def load_transcript(path: Path | str) -> Transcript:
    """Tự động phát hiện định dạng file (.json hoặc .txt) và load Transcript."""
    file_path = Path(path).resolve()
    if not file_path.exists():
        raise FileNotFoundError(f"Tập tin transcript không tồn tại: {file_path}")

    ext = file_path.suffix.lower()
    if ext == ".json":
        return load_json_transcript(file_path)
    elif ext == ".txt":
        return load_txt_transcript(file_path)
    else:
        raise ValueError(
            f"Định dạng tập tin '{ext}' không được hỗ trợ. Chỉ chấp nhận .json hoặc .txt."
        )


def load_json_transcript(path: Path | str) -> Transcript:
    """Load transcript từ file JSON."""
    file_path = Path(path).resolve()
    content = json.loads(file_path.read_text(encoding="utf-8"))
    return Transcript(**content)


def load_txt_transcript(path: Path | str) -> Transcript:
    """Load transcript từ file TXT theo quy tắc định dạng tiếng Việt.
    
    Quy tắc:
    - encounter_id = stem của file (ví dụ ENC-001.txt -> ENC-001)
    - "Bác sĩ:" -> speaker="doctor", turn_id=D001, D002...
    - "Bệnh nhân:" -> speaker="patient", turn_id=P001, P002...
    - Loại bỏ dòng trống, kiểm tra dòng không rỗng có tiền tố speaker hợp lệ.
    """
    file_path = Path(path).resolve()
    encounter_id = file_path.stem

    raw_text = file_path.read_text(encoding="utf-8")
    lines = raw_text.splitlines()

    doctor_count = 0
    patient_count = 0
    segments = []

    for line_num, raw_line in enumerate(lines, 1):
        line = raw_line.strip()
        if not line:
            continue

        matched_speaker = None
        matched_prefix = None
        matched_prefix_char = None

        for prefix, (spk, pfx_char) in SPEAKER_MAPPING.items():
            if line.startswith(prefix):
                matched_speaker = spk
                matched_prefix = prefix
                matched_prefix_char = pfx_char
                break

        if not matched_speaker:
            raise ValueError(
                f"Lỗi cú pháp dòng {line_num} trong file {file_path.name}: "
                f"Không có tiền tố speaker hợp lệ ('Bác sĩ:' hoặc 'Bệnh nhân:'). Nội dung: '{line}'"
            )

        utterance = line[len(matched_prefix):].strip()
        if not utterance:
            raise ValueError(
                f"Lỗi cú pháp dòng {line_num} trong file {file_path.name}: "
                f"Nội dung lượt thoại rỗng sau tiền tố '{matched_prefix}'."
            )

        if matched_speaker == "doctor":
            doctor_count += 1
            turn_id = f"{matched_prefix_char}{doctor_count:03d}"
        else:
            patient_count += 1
            turn_id = f"{matched_prefix_char}{patient_count:03d}"

        segments.append(
            TranscriptSegment(
                turn_id=turn_id,
                speaker=matched_speaker,
                text=utterance,
            )
        )

    if not segments:
        raise ValueError(f"File {file_path.name} không chứa lượt thoại nào.")

    return Transcript(
        encounter_id=encounter_id,
        language="vi",
        segments=segments,
    )
