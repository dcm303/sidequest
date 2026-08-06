"""Tests cho transcript_io.py module (Milestone 3.1)."""

import pytest
from pathlib import Path

from clinical_agent.transcript_io import (
    load_json_transcript,
    load_transcript,
    load_txt_transcript,
)

_ROOT = Path(__file__).resolve().parent.parent


def test_load_txt_transcript_valid(tmp_path):
    txt_file = tmp_path / "ENC-999.txt"
    txt_file.write_text(
        "Bác sĩ: Chào bác, bác thấy sao?\n"
        "Bệnh nhân: Tôi bị ho khan 2 ngày nay.\n"
        "\n"
        "Bác sĩ: Bác có sốt không?\n"
        "Bệnh nhân: Không sốt ạ.\n",
        encoding="utf-8",
    )

    t = load_txt_transcript(txt_file)

    assert t.encounter_id == "ENC-999"
    assert t.language == "vi"
    assert len(t.segments) == 4

    assert t.segments[0].turn_id == "D001"
    assert t.segments[0].speaker == "doctor"
    assert t.segments[0].text == "Chào bác, bác thấy sao?"

    assert t.segments[1].turn_id == "P001"
    assert t.segments[1].speaker == "patient"
    assert t.segments[1].text == "Tôi bị ho khan 2 ngày nay."

    assert t.segments[2].turn_id == "D002"
    assert t.segments[3].turn_id == "P002"


def test_load_txt_transcript_invalid_speaker(tmp_path):
    txt_file = tmp_path / "ENC-BAD.txt"
    txt_file.write_text("Y tá: Mời bác vào phòng khám.", encoding="utf-8")

    with pytest.raises(ValueError, match="Không có tiền tố speaker hợp lệ"):
        load_txt_transcript(txt_file)


def test_load_txt_transcript_empty_utterance(tmp_path):
    txt_file = tmp_path / "ENC-EMPTY.txt"
    txt_file.write_text("Bác sĩ:   \n", encoding="utf-8")

    with pytest.raises(ValueError, match="Nội dung lượt thoại rỗng"):
        load_txt_transcript(txt_file)


def test_load_transcript_auto_detect(tmp_path):
    txt_file = tmp_path / "ENC-100.txt"
    txt_file.write_text("Bác sĩ: Alo.\nBệnh nhân: Dạ.\n", encoding="utf-8")

    t = load_transcript(txt_file)
    assert t.encounter_id == "ENC-100"


def test_parse_all_24_provided_transcripts():
    txt_dir = _ROOT / "data" / "mock_data" / "transcripts_txt"
    if not txt_dir.exists():
        pytest.skip("Chưa có thư mục transcripts_txt.")

    txt_files = sorted(txt_dir.glob("ENC-*.txt"))
    assert len(txt_files) == 24

    for f in txt_files:
        t = load_txt_transcript(f)
        assert t.encounter_id == f.stem
        assert len(t.segments) > 0
