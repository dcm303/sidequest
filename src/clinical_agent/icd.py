"""Module đánh giá tính đủ điều kiện gán mã ICD và truy vấn ứng viên ICD-10 từ SQLite FTS5 index (Milestone 3.1)."""

import sqlite3
from difflib import SequenceMatcher
from pathlib import Path

from clinical_agent.icd_index import get_index_metadata
from clinical_agent.schemas import (
    AssessmentICDEligibility,
    AssessmentICDSuggestion,
    ClinicalFact,
    ICDCandidate,
    ICDEligibilityOutput,
    ICDSuggestionsOutput,
    Transcript,
)


def assess_icd_eligibility(
    facts: list[ClinicalFact],
    transcript: Transcript,
) -> ICDEligibilityOutput:
    """Đánh giá tính đủ điều kiện gán mã ICD một cách hoàn toàn deterministic từ các fact bác sĩ.
    
    Quy tắc:
    - confirmed_diagnosis -> eligible=True
    - working_diagnosis   -> eligible=True (kèm warning)
    - differential        -> eligible=False (not_codable)
    - undifferentiated    -> eligible=False (not_codable)
    """
    segment_by_id = {seg.turn_id: seg for seg in transcript.segments}
    assessment_evals: list[AssessmentICDEligibility] = []

    for fact in facts:
        if fact.category != "assessment":
            continue

        # Kiểm tra evidence quote phải thuộc lượt thoại bác sĩ
        is_doctor_sourced = all(
            segment_by_id.get(ev.turn_id) and segment_by_id[ev.turn_id].speaker == "doctor"
            for ev in fact.evidence
        )
        if not is_doctor_sourced:
            continue

        atype = fact.assessment_type or "undifferentiated"

        if atype == "confirmed_diagnosis":
            assessment_evals.append(
                AssessmentICDEligibility(
                    assessment_fact_id=fact.fact_id,
                    assessment_type=atype,
                    eligible=True,
                    reason="Chẩn đoán xác định từ bác sĩ.",
                )
            )
        elif atype == "working_diagnosis":
            assessment_evals.append(
                AssessmentICDEligibility(
                    assessment_fact_id=fact.fact_id,
                    assessment_type=atype,
                    eligible=True,
                    reason="Chẩn đoán sơ bộ từ bác sĩ.",
                    warning="Chẩn đoán sơ bộ cần được xác nhận trước khi dùng làm mã chẩn đoán chính thức.",
                )
            )
        elif atype == "differential":
            assessment_evals.append(
                AssessmentICDEligibility(
                    assessment_fact_id=fact.fact_id,
                    assessment_type=atype,
                    eligible=False,
                    reason="Chẩn đoán phân biệt / loại trừ không đủ điều kiện gán mã ICD.",
                )
            )
        else:  # undifferentiated
            assessment_evals.append(
                AssessmentICDEligibility(
                    assessment_fact_id=fact.fact_id,
                    assessment_type=atype,
                    eligible=False,
                    reason="Nhận định lâm sàng chưa rõ nguyên nhân không đủ điều kiện gán mã ICD.",
                )
            )

    if not assessment_evals:
        return ICDEligibilityOutput(status="no_assessment", assessments=[])

    if any(a.eligible for a in assessment_evals):
        return ICDEligibilityOutput(status="eligible", assessments=assessment_evals)

    return ICDEligibilityOutput(status="not_codable", assessments=assessment_evals)


def _tokenize_text(text: str) -> set[str]:
    """Tokenize đơn giản loại bỏ dấu câu và chữ hoa."""
    normalized = " ".join(text.casefold().split())
    for char in [".", ",", ";", ":", "-", "(", ")", "/", "\\", "'", '"']:
        normalized = normalized.replace(char, " ")
    return {w for w in normalized.split() if len(w) > 1}


def _calculate_match_score(query: str, target_name: str, code: str) -> float:
    """Tính điểm khớp ngữ nghĩa kết hợp substring, token coverage, Jaccard và SequenceMatcher."""
    q_norm = " ".join(query.casefold().split())
    t_norm = " ".join(target_name.casefold().split())
    c_norm = code.casefold()

    if q_norm == t_norm or q_norm == c_norm:
        return 1.0

    if q_norm in t_norm:
        sub_ratio = len(q_norm) / len(t_norm)
        return min(0.98, 0.80 + 0.18 * sub_ratio)

    q_tokens = _tokenize_text(query)
    t_tokens = _tokenize_text(target_name)

    if not q_tokens or not t_tokens:
        return 0.0

    intersection = q_tokens.intersection(t_tokens)
    union = q_tokens.union(t_tokens)
    jaccard = len(intersection) / len(union)
    query_coverage = len(intersection) / len(q_tokens)

    seq_ratio = SequenceMatcher(None, q_norm, t_norm).ratio()

    # Tính điểm tổng hợp ưu tiên độ phủ từ của query
    raw_score = max(jaccard, query_coverage * 0.88, seq_ratio)
    return round(min(1.0, raw_score), 4)


def retrieve_icd_suggestions(
    icd_eligibility: ICDEligibilityOutput,
    facts: list[ClinicalFact],
    db_path: Path | str,
    top_k: int = 5,
) -> ICDSuggestionsOutput:
    """Truy vấn ứng viên ICD-10 từ SQLite FTS5 index cho các fact đủ điều kiện."""
    db_file = Path(db_path).resolve()
    if not db_file.exists():
        raise FileNotFoundError(f"Tập tin chỉ mục ICD SQLite không tồn tại: {db_file}")

    meta = get_index_metadata(db_file)
    catalog_record_count = meta.get("record_count", 0)

    if icd_eligibility.status != "eligible":
        return ICDSuggestionsOutput(
            status=icd_eligibility.status,
            suggestions=[],
            catalog_id=meta.get("catalog_id", "ICD-10-VI"),
            catalog_record_count=catalog_record_count,
        )

    fact_by_id = {f.fact_id: f for f in facts}
    suggestions: list[AssessmentICDSuggestion] = []

    conn = sqlite3.connect(db_file)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()

    overall_has_matched = False
    overall_has_insufficient_spec = False

    for eval_item in icd_eligibility.assessments:
        if not eval_item.eligible:
            suggestions.append(
                AssessmentICDSuggestion(
                    assessment_fact_id=eval_item.assessment_fact_id,
                    assessment_text=fact_by_id[eval_item.assessment_fact_id].concept if eval_item.assessment_fact_id in fact_by_id else "",
                    assessment_type=eval_item.assessment_type,
                    status="not_codable",
                    candidates=[],
                )
            )
            continue

        fact = fact_by_id.get(eval_item.assessment_fact_id)
        if not fact:
            continue

        query = fact.concept
        query_code_norm = query.replace(".", "").upper()

        # Stage 1: Candidate Generation bằng SQL FTS5 & exact code lookup
        cursor.execute(
            """
            SELECT * FROM icd_entries
            WHERE code_normalized = ? OR code = ?
            LIMIT 5;
            """,
            (query_code_norm, query)
        )
        candidates_raw = list(cursor.fetchall())

        # Tìm kiếm FTS5
        fts_query = " OR ".join(_tokenize_text(query))
        if fts_query:
            try:
                cursor.execute(
                    """
                    SELECT e.* FROM icd_fts f
                    JOIN icd_entries e ON f.record_id = e.record_id
                    WHERE icd_fts MATCH ?
                    LIMIT 40;
                    """,
                    (fts_query,)
                )
                candidates_raw.extend(cursor.fetchall())
            except sqlite3.OperationalError:
                pass

        # Loại bỏ trùng lặp record_id
        seen_ids = set()
        unique_raw = []
        for row in candidates_raw:
            if row["record_id"] not in seen_ids:
                seen_ids.add(row["record_id"])
                unique_raw.append(row)

        # Stage 2: Post-ranking & Coding Safety Filtering
        scored_candidates: list[ICDCandidate] = []

        for row in unique_raw:
            # Quy tắc an toàn: mortality_only và not_allowed_as_primary loại bỏ khỏi chẩn đoán chính
            if row["mortality_only"] == 1 or row["not_allowed_as_primary"] == 1:
                continue

            score = _calculate_match_score(query, row["name_vi"], row["code"])
            if score < 0.2:
                continue

            coding_warnings = []
            if row["discouraged_as_primary"] == 1:
                coding_warnings.append("Cảnh báo chỉ số: Mã này không được khuyến khích làm mã chẩn đoán chính.")
                score = max(0.1, score - 0.15)

            if row["requires_more_specific_code"] == 1:
                coding_warnings.append("Yêu cầu mã chi tiết hơn: Đây là nhóm mã 3 ký tự, cần chọn mã con chi tiết hơn nếu có.")

            if row["female_specific"] == 1 or row["male_specific"] == 1:
                coding_warnings.append("Cần xác nhận giới tính: Mã này chỉ dành riêng cho giới tính cụ thể.")

            # Ưu tiên nhẹ cho detailed_code so với nhóm 3 ký tự
            final_score = round(score + (0.05 if row["record_type"] == "detailed_code" else 0.0), 4)
            final_score = min(1.0, final_score)

            scored_candidates.append(
                ICDCandidate(
                    record_id=row["record_id"],
                    code=row["code"],
                    code_normalized=row["code_normalized"],
                    name_vi=row["name_vi"],
                    name_en=row["name_en"] or "",
                    record_type=row["record_type"],
                    level=row["level"],
                    parent_code=row["parent_code"],
                    score=final_score,
                    matched_field="name_vi",
                    matched_text=row["name_vi"],
                    coding_warnings=coding_warnings,
                    requires_doctor_confirmation=True,
                )
            )

        # Sắp xếp danh sách ứng viên theo điểm số giảm dần
        scored_candidates.sort(key=lambda c: c.score, reverse=True)
        top_candidates = scored_candidates[:top_k]

        if not top_candidates:
            sugg_status = "no_confident_match"
        else:
            top_cand = top_candidates[0]
            if top_cand.record_type == "three_character_group" and top_cand.coding_warnings and "Yêu cầu mã chi tiết hơn" in top_cand.coding_warnings[0]:
                sugg_status = "insufficient_specificity"
                overall_has_insufficient_spec = True
            elif top_cand.score >= 0.35:
                sugg_status = "matched"
                overall_has_matched = True
            else:
                sugg_status = "no_confident_match"

        suggestions.append(
            AssessmentICDSuggestion(
                assessment_fact_id=eval_item.assessment_fact_id,
                assessment_text=fact.text,
                assessment_type=eval_item.assessment_type,
                status=sugg_status,
                candidates=top_candidates if sugg_status in ("matched", "insufficient_specificity") else [],
            )
        )

    conn.close()

    if overall_has_matched:
        overall_status = "matched"
    elif overall_has_insufficient_spec:
        overall_status = "insufficient_specificity"
    else:
        overall_status = "no_confident_match"

    return ICDSuggestionsOutput(
        status=overall_status,
        suggestions=suggestions,
        catalog_id=meta.get("catalog_id", "ICD-10-VI"),
        catalog_record_count=catalog_record_count,
    )
