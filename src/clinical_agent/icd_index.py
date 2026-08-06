"""Module xây dựng và quản lý chỉ mục SQLite FTS5 từ catalog ICD-10 Việt Nam (JSONL)."""

import argparse
import json
import sqlite3
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent.parent


def build_icd_index(jsonl_path: Path | str, db_path: Path | str, force: bool = False) -> dict:
    """Đọc JSONL dòng theo dòng và xây dựng SQLite FTS5 database một cách nguyên tử (atomically)."""
    source_file = Path(jsonl_path).resolve()
    target_db = Path(db_path).resolve()

    if not source_file.exists():
        raise FileNotFoundError(f"Tập tin nguồn ICD JSONL không tồn tại: {source_file}")

    if target_db.exists() and not force:
        # Nếu index đã tồn tại và không ép buộc rebuild, đọc metadata trả về
        try:
            meta = get_index_metadata(target_db)
            if meta:
                return meta
        except Exception:
            pass  # Nếu lỗi đọc metadata thì tiến hành rebuild lại DB

    target_db.parent.mkdir(parents=True, exist_ok=True)
    temp_db = target_db.with_suffix(".db.tmp")
    if temp_db.exists():
        temp_db.unlink()

    start_time = time.time()

    conn = sqlite3.connect(temp_db)
    cursor = conn.cursor()

    # Bật PRAGMA tăng tốc độ ghi
    cursor.execute("PRAGMA synchronous = OFF;")
    cursor.execute("PRAGMA journal_mode = MEMORY;")

    # Tạo bảng icd_entries lưu chi tiết
    cursor.execute("""
    CREATE TABLE icd_entries (
        record_id TEXT PRIMARY KEY,
        record_type TEXT NOT NULL,
        code TEXT NOT NULL,
        code_normalized TEXT NOT NULL,
        name_vi TEXT NOT NULL,
        name_en TEXT NOT NULL,
        additional_coding_guidance_vi TEXT,
        additional_coding_guidance_en TEXT,
        parent_code TEXT,
        level INTEGER NOT NULL,
        not_allowed_as_primary INTEGER NOT NULL,
        discouraged_as_primary INTEGER NOT NULL,
        requires_more_specific_code INTEGER NOT NULL,
        mortality_only INTEGER NOT NULL,
        female_specific INTEGER NOT NULL,
        male_specific INTEGER NOT NULL,
        search_text TEXT NOT NULL
    );
    """)

    # Tạo FTS5 virtual table cho tìm kiếm toàn văn
    cursor.execute("""
    CREATE VIRTUAL TABLE icd_fts USING fts5(
        record_id UNINDEXED,
        code,
        code_normalized,
        name_vi,
        name_en,
        search_text,
        tokenize='unicode61 remove_diacritics 2'
    );
    """)

    # Tạo bảng metadata
    cursor.execute("""
    CREATE TABLE index_metadata (
        key TEXT PRIMARY KEY,
        value TEXT NOT NULL
    );
    """)

    record_count = 0
    detailed_code_count = 0
    three_character_group_count = 0

    entries_batch = []
    fts_batch = []

    with source_file.open("r", encoding="utf-8") as f:
        for line in f:
            line_str = line.strip()
            if not line_str:
                continue

            rec = json.loads(line_str)
            record_id = rec["record_id"]
            record_type = rec["record_type"]
            code = rec["code"]
            code_norm = rec.get("code_normalized", code.replace(".", "").upper())
            name_vi = rec["name_vi"]
            name_en = rec.get("name_en", "")
            guidance_vi = rec.get("additional_coding_guidance_vi")
            guidance_en = rec.get("additional_coding_guidance_en")
            parent_code = rec.get("parent_code")
            level = int(rec.get("level", 1))

            not_allowed = 1 if rec.get("not_allowed_as_primary", False) else 0
            discouraged = 1 if rec.get("discouraged_as_primary", False) else 0
            requires_spec = 1 if rec.get("requires_more_specific_code", False) else 0
            mortality_only = 1 if rec.get("mortality_only", False) else 0
            female_spec = 1 if rec.get("female_specific", False) else 0
            male_spec = 1 if rec.get("male_specific", False) else 0

            search_text = rec.get("search_text", f"{code} {name_vi} {name_en}")

            record_count += 1
            if record_type == "detailed_code":
                detailed_code_count += 1
            elif record_type == "three_character_group":
                three_character_group_count += 1

            entries_batch.append((
                record_id, record_type, code, code_norm, name_vi, name_en,
                guidance_vi, guidance_en, parent_code, level,
                not_allowed, discouraged, requires_spec, mortality_only,
                female_spec, male_spec, search_text
            ))

            fts_batch.append((
                record_id, code, code_norm, name_vi, name_en, search_text
            ))

            if len(entries_batch) >= 2000:
                cursor.executemany(
                    "INSERT INTO icd_entries VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    entries_batch
                )
                cursor.executemany(
                    "INSERT INTO icd_fts VALUES (?,?,?,?,?,?)",
                    fts_batch
                )
                entries_batch.clear()
                fts_batch.clear()

    if entries_batch:
        cursor.executemany(
            "INSERT INTO icd_entries VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            entries_batch
        )
        cursor.executemany(
            "INSERT INTO icd_fts VALUES (?,?,?,?,?,?)",
            fts_batch
        )

    # Index bổ sung trên code_normalized để truy vấn exact code cực nhanh
    cursor.execute("CREATE INDEX idx_icd_code_norm ON icd_entries(code_normalized);")
    cursor.execute("CREATE INDEX idx_icd_code ON icd_entries(code);")

    duration = time.time() - start_time
    built_at_iso = datetime.now(timezone.utc).isoformat()

    metadata_dict = {
        "catalog_id": "ICD-10-VI",
        "source_file_name": source_file.name,
        "record_count": str(record_count),
        "detailed_code_count": str(detailed_code_count),
        "three_character_group_count": str(three_character_group_count),
        "built_at": built_at_iso,
        "schema_version": "v3.1",
        "build_duration_seconds": f"{duration:.2f}",
    }

    for k, v in metadata_dict.items():
        cursor.execute("INSERT INTO index_metadata VALUES (?, ?)", (k, v))

    conn.commit()
    conn.close()

    # Hoàn thành tạo DB tạm thời, đổi tên thành DB chính một cách atomic
    temp_db.replace(target_db)

    return get_index_metadata(target_db)


def get_index_metadata(db_path: Path | str) -> dict:
    """Đọc metadata từ chỉ mục SQLite FTS5."""
    target_db = Path(db_path).resolve()
    if not target_db.exists():
        raise FileNotFoundError(f"Chỉ mục SQLite ICD không tồn tại: {target_db}")

    conn = sqlite3.connect(target_db)
    cursor = conn.cursor()

    cursor.execute("SELECT key, value FROM index_metadata;")
    rows = cursor.fetchall()
    conn.close()

    meta = {k: v for k, v in rows}
    if "record_count" in meta:
        meta["record_count"] = int(meta["record_count"])
    if "detailed_code_count" in meta:
        meta["detailed_code_count"] = int(meta["detailed_code_count"])
    if "three_character_group_count" in meta:
        meta["three_character_group_count"] = int(meta["three_character_group_count"])
    return meta


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Build SQLite FTS5 ICD-10 Index from JSONL."
    )
    parser.add_argument(
        "--source",
        type=str,
        default=str(_ROOT / "data" / "icd10" / "processed" / "icd10_vi.jsonl"),
        help="Thư mục/file nguồn JSONL của catalog ICD-10.",
    )
    parser.add_argument(
        "--output",
        type=str,
        default=str(_ROOT / "data" / "icd10" / "index" / "icd10_fts.db"),
        help="Tập tin SQLite DB đầu ra.",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Ép buộc rebuild lại DB ngay cả khi file đã tồn tại.",
    )

    args = parser.parse_args()
    source_file = Path(args.source).resolve()
    db_file = Path(args.output).resolve()

    print(f"-> Khởi động xây dựng chỉ mục SQLite FTS5 từ {source_file.name}...")
    meta = build_icd_index(source_file, db_file, force=args.force)

    print("\n=== ICD Indexing Summary ===")
    print(f"Catalog ID           : {meta.get('catalog_id')}")
    print(f"Index DB Path        : {db_file}")
    print(f"Total Records        : {meta.get('record_count')}")
    print(f"Detailed Codes       : {meta.get('detailed_code_count')}")
    print(f"3-Char Groups        : {meta.get('three_character_group_count')}")
    print(f"Built At             : {meta.get('built_at')}")
    print(f"Build Duration (s)   : {meta.get('build_duration_seconds')}")


if __name__ == "__main__":
    main()
