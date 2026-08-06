"""Tests cho icd_index.py module (Milestone 3.1) — dùng fixture nhỏ."""

import json
import sqlite3
import pytest
from pathlib import Path

from clinical_agent.icd_index import build_icd_index, get_index_metadata


def test_build_icd_index_and_fts_query(tmp_path):
    fixture_jsonl = tmp_path / "test_icd.jsonl"
    db_file = tmp_path / "test_fts.db"

    records = [
        {
            "record_id": "REC-001",
            "record_type": "three_character_group",
            "code": "J06",
            "code_normalized": "J06",
            "name_vi": "Nhiễm khuẩn hô hấp trên cấp ở nhiều vị trí và không xác định",
            "name_en": "Acute upper respiratory infections of multiple and unspecified sites",
            "level": 1,
            "not_allowed_as_primary": False,
            "discouraged_as_primary": False,
            "requires_more_specific_code": True,
            "mortality_only": False,
            "female_specific": False,
            "male_specific": False,
            "search_text": "J06 Nhiễm khuẩn hô hấp trên cấp ở nhiều vị trí và không xác định",
        },
        {
            "record_id": "REC-002",
            "record_type": "detailed_code",
            "code": "J06.9",
            "code_normalized": "J069",
            "name_vi": "Nhiễm khuẩn hô hấp trên cấp, không xác định",
            "name_en": "Acute upper respiratory infection, unspecified",
            "parent_code": "J06",
            "level": 2,
            "not_allowed_as_primary": False,
            "discouraged_as_primary": False,
            "requires_more_specific_code": False,
            "mortality_only": False,
            "female_specific": False,
            "male_specific": False,
            "search_text": "J06.9 Nhiễm khuẩn hô hấp trên cấp, không xác định",
        },
    ]

    with fixture_jsonl.open("w", encoding="utf-8") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    meta = build_icd_index(fixture_jsonl, db_file, force=True)

    assert meta["catalog_id"] == "ICD-10-VI"
    assert meta["record_count"] == 2
    assert meta["detailed_code_count"] == 1
    assert meta["three_character_group_count"] == 1

    # Thử kết nối SQLite DB trực tiếp kiểm tra FTS5 query
    conn = sqlite3.connect(db_file)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()

    cursor.execute("SELECT * FROM icd_entries WHERE code_normalized = 'J069';")
    row = cursor.fetchone()
    assert row is not None
    assert row["code"] == "J06.9"

    cursor.execute(
        "SELECT e.* FROM icd_fts f JOIN icd_entries e ON f.record_id = e.record_id WHERE icd_fts MATCH 'hô hấp';"
    )
    fts_rows = cursor.fetchall()
    assert len(fts_rows) == 2

    conn.close()
