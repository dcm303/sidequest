"""Module đánh giá tính đủ điều kiện gán mã ICD và truy vấn ứng viên ICD-10 (Milestone 3.1 & Benchmark Stages)."""

import math
import sqlite3
import unicodedata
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


def tokenize_query_ordered(text: str) -> list[str]:
    """Tokenize chuỗi giữ nguyên thứ tự xuất hiện đầu tiên, loại bỏ trùng lặp và dấu câu."""
    normalized = " ".join(text.casefold().split())
    for char in [".", ",", ";", ":", "-", "(", ")", "/", "\\", "'", '"', "[", "]", "?", "!"]:
        normalized = normalized.replace(char, " ")
    tokens = [w for w in normalized.split() if len(w) > 0]
    seen = set()
    dedup = []
    for t in tokens:
        if t not in seen:
            seen.add(t)
            dedup.append(t)
    return dedup


def remove_vietnamese_accents(text: str) -> str:
    """Loại bỏ dấu tiếng Việt chuẩn hóa."""
    text = text.replace("đ", "d").replace("Đ", "D")
    nfkd_form = unicodedata.normalize("NFKD", text)
    return "".join([c for c in nfkd_form if not unicodedata.combining(c)])


def _tokenize_text(text: str) -> set[str]:
    return set(tokenize_query_ordered(text))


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

    q_tokens = set(tokenize_query_ordered(query))
    t_tokens = set(tokenize_query_ordered(target_name))

    if not q_tokens or not t_tokens:
        return 0.0

    intersection = q_tokens.intersection(t_tokens)
    union = q_tokens.union(t_tokens)
    jaccard = len(intersection) / len(union)
    query_coverage = len(intersection) / len(q_tokens)

    seq_ratio = SequenceMatcher(None, q_norm, t_norm).ratio()

    raw_score = max(jaccard, query_coverage * 0.88, seq_ratio)
    return round(min(1.0, raw_score), 4)


def retrieve_lexical_candidates_v2(cursor, query: str, limit: int = 60) -> list[dict]:
    """Tạo danh sách ứng viên Lexical theo đúng thứ tự 7 bước ưu tiên (Stage 1)."""
    q_clean = " ".join(query.strip().split())
    q_norm = q_clean.casefold()
    q_code_norm = q_clean.replace(".", "").upper()
    tokens = tokenize_query_ordered(query)

    raw_rows = []
    seen_ids = set()

    def _add_rows(rows_iter, step_name: str):
        for r in rows_iter:
            row_dict = dict(r)
            rid = row_dict["record_id"]
            if rid not in seen_ids:
                seen_ids.add(rid)
                row_dict["_matched_step"] = step_name
                raw_rows.append(row_dict)

    # 1. Exact raw ICD code match
    cursor.execute("SELECT * FROM icd_entries WHERE code = ? OR code_normalized = ? LIMIT 10", (q_clean, q_code_norm))
    _add_rows(cursor.fetchall(), "exact_code")

    # 2. Exact normalized name match (VI & EN)
    cursor.execute("SELECT * FROM icd_entries WHERE LOWER(name_vi) = ? OR LOWER(name_en) = ? LIMIT 10", (q_norm, q_norm))
    _add_rows(cursor.fetchall(), "exact_name")

    # 3. Vietnamese phrase FTS search
    if len(tokens) >= 1:
        escaped_phrase = '"' + q_clean.replace('"', '""') + '"'
        try:
            cursor.execute(
                """
                SELECT e.*, bm25(icd_fts) as bm25_score FROM icd_fts f
                JOIN icd_entries e ON f.record_id = e.record_id
                WHERE icd_fts MATCH ? ORDER BY bm25(icd_fts) LIMIT 50
                """,
                (escaped_phrase,)
            )
            _add_rows(cursor.fetchall(), "phrase_fts")
        except sqlite3.OperationalError:
            pass

    # 4. AND-token FTS search
    if len(tokens) >= 1 and len(raw_rows) < limit:
        and_fts_query = " AND ".join(f'"{t}"' for t in tokens)
        try:
            cursor.execute(
                """
                SELECT e.*, bm25(icd_fts) as bm25_score FROM icd_fts f
                JOIN icd_entries e ON f.record_id = e.record_id
                WHERE icd_fts MATCH ? ORDER BY bm25(icd_fts) LIMIT 50
                """,
                (and_fts_query,)
            )
            _add_rows(cursor.fetchall(), "and_fts")
        except sqlite3.OperationalError:
            pass

    # 5. OR-token BM25 fallback
    if len(tokens) >= 1 and len(raw_rows) < limit:
        or_fts_query = " OR ".join(f'"{t}"' for t in tokens)
        try:
            cursor.execute(
                """
                SELECT e.*, bm25(icd_fts) as bm25_score FROM icd_fts f
                JOIN icd_entries e ON f.record_id = e.record_id
                WHERE icd_fts MATCH ? ORDER BY bm25(icd_fts) LIMIT 50
                """,
                (or_fts_query,)
            )
            _add_rows(cursor.fetchall(), "or_fts")
        except sqlite3.OperationalError:
            pass

    return raw_rows


def post_rank_candidates_v2(
    query: str,
    raw_candidates: list[dict],
    applies_safety_filtering: bool = True,
    use_rrf: bool = False,
) -> list[ICDCandidate]:
    """Xếp hạng lại ứng viên bằng các tín hiệu deterministic công khai (Stage 1, 2, 3, 4)."""
    q_norm = " ".join(query.casefold().split())
    q_unaccented = remove_vietnamese_accents(q_norm)
    q_tokens = tokenize_query_ordered(query)
    q_tokens_set = set(q_tokens)
    q_code_norm = query.replace(".", "").upper()

    scored: list[ICDCandidate] = []

    for row in raw_candidates:
        c_code = row["code"]
        c_code_norm = row["code_normalized"]
        c_name_vi = row["name_vi"]
        c_name_en = row.get("name_en") or ""
        c_name_vi_norm = " ".join(c_name_vi.casefold().split())
        c_name_vi_unaccented = remove_vietnamese_accents(c_name_vi_norm)
        c_tokens = tokenize_query_ordered(c_name_vi)
        c_tokens_set = set(c_tokens)

        # Đọc trực tiếp các cờ booleans gốc từ catalog
        mortality_only = bool(row.get("mortality_only", False))
        not_allowed_as_primary = bool(row.get("not_allowed_as_primary", False))
        discouraged_as_primary = bool(row.get("discouraged_as_primary", False))
        requires_more_specific_code = bool(row.get("requires_more_specific_code", False)) or (row.get("record_type") == "three_character_group")
        female_specific = bool(row.get("female_specific", False))
        male_specific = bool(row.get("male_specific", False))

        safety_flags = {
            "mortality_only": mortality_only,
            "not_allowed_as_primary": not_allowed_as_primary,
            "discouraged_as_primary": discouraged_as_primary,
            "requires_more_specific_code": requires_more_specific_code,
            "female_specific": female_specific,
            "male_specific": male_specific,
        }

        # Stage 2 Safety Filtering Rule
        if applies_safety_filtering:
            if mortality_only or not_allowed_as_primary:
                continue

        # 1. Base Score calculation
        base_score = 0.0
        if q_code_norm == c_code_norm or q_norm == c_code.casefold():
            base_score = 1.0
        elif q_norm == c_name_vi_norm or q_unaccented == c_name_vi_unaccented:
            base_score = 0.98
        elif q_norm in c_name_vi_norm or c_name_vi_norm in q_norm:
            sub_len = min(len(q_norm), len(c_name_vi_norm))
            max_len = max(len(q_norm), len(c_name_vi_norm))
            base_score = 0.82 + 0.14 * (sub_len / max_len)
        elif q_unaccented in c_name_vi_unaccented:
            sub_len = min(len(q_unaccented), len(c_name_vi_unaccented))
            max_len = max(len(q_unaccented), len(c_name_vi_unaccented))
            base_score = 0.78 + 0.14 * (sub_len / max_len)
        else:
            intersection = q_tokens_set.intersection(c_tokens_set)
            if intersection:
                q_cov = len(intersection) / len(q_tokens_set)
                t_cov = len(intersection) / len(c_tokens_set)
                jaccard = len(intersection) / len(q_tokens_set.union(c_tokens_set))
                seq_ratio = SequenceMatcher(None, q_norm, c_name_vi_norm).ratio()
                base_score = max(jaccard, q_cov * 0.85 + t_cov * 0.10, seq_ratio)
            else:
                base_score = SequenceMatcher(None, q_norm, c_name_vi_norm).ratio() * 0.5

        score = base_score

        # BM25 boost / Dense / RRF Boost
        if use_rrf and "rrf_score" in row:
            # RRF score scale ~ 0.015 - 0.033
            score = 0.7 * base_score + 0.3 * (row["rrf_score"] * 30.0)
        elif "dense_score" in row:
            score = 0.5 * base_score + 0.5 * float(row["dense_score"])

        bm25_score = row.get("bm25_score")
        if bm25_score is not None:
            score += min(0.05, max(0.0, -bm25_score * 0.01))

        # Detailed code vs 3-char group bonus
        if row.get("record_type") == "detailed_code":
            score += 0.04
        elif requires_more_specific_code:
            score -= 0.03

        # Safety penalties
        coding_warnings = []
        if discouraged_as_primary:
            coding_warnings.append("Cảnh báo chỉ số: Mã này không được khuyến khích làm mã chẩn đoán chính.")
            score -= 0.15

        if requires_more_specific_code:
            coding_warnings.append("Yêu cầu mã chi tiết hơn: Đây là nhóm mã 3 ký tự, cần chọn mã con chi tiết hơn nếu có.")

        if female_specific or male_specific:
            coding_warnings.append("Cần xác nhận giới tính: Mã này chỉ dành riêng cho giới tính cụ thể.")

        final_score = round(max(0.01, min(1.0, score)), 4)

        cand_obj = ICDCandidate(
            record_id=row["record_id"],
            code=row["code"],
            code_normalized=row["code_normalized"],
            name_vi=row["name_vi"],
            name_en=row.get("name_en") or "",
            record_type=row["record_type"],
            level=row["level"],
            parent_code=row.get("parent_code"),
            score=final_score,
            matched_field="name_vi",
            matched_text=row["name_vi"],
            coding_warnings=coding_warnings,
            requires_doctor_confirmation=True,
        )
        cand_obj.safety_flags = safety_flags
        scored.append(cand_obj)

    scored.sort(key=lambda c: c.score, reverse=True)
    return scored


def retrieve_hybrid_rrf_candidates(
    cursor,
    query: str,
    index_dir: Path,
    db_file: Path,
    top_k_branch: int = 50,
    rrf_k: int = 60,
) -> list[dict]:
    """Kết hợp Lexical top 50 và Dense top 50 bằng Reciprocal Rank Fusion (Stage 4)."""
    try:
        from clinical_agent.icd_dense import retrieve_dense_candidates
        dense_rows = retrieve_dense_candidates(query, index_dir, db_file, top_k=top_k_branch)
    except ImportError:
        dense_rows = []

    lexical_rows = retrieve_lexical_candidates_v2(cursor, query, limit=top_k_branch)

    merged_by_id = {}

    for l_rank, r in enumerate(lexical_rows, start=1):
        rid = r["record_id"]
        merged_by_id[rid] = dict(r)
        merged_by_id[rid]["lexical_rank"] = l_rank
        merged_by_id[rid]["dense_rank"] = None

    for d_rank, r in enumerate(dense_rows, start=1):
        rid = r["record_id"]
        if rid not in merged_by_id:
            merged_by_id[rid] = dict(r)
            merged_by_id[rid]["lexical_rank"] = None
        merged_by_id[rid]["dense_rank"] = d_rank
        merged_by_id[rid]["dense_score"] = r.get("dense_score")

    fused = []
    for rid, r in merged_by_id.items():
        l_r = r["lexical_rank"]
        d_r = r["dense_rank"]
        l_term = (1.0 / (rrf_k + l_r)) if l_r is not None else 0.0
        d_term = (1.0 / (rrf_k + d_r)) if d_r is not None else 0.0
        rrf_score = l_term + d_term
        r["rrf_score"] = round(rrf_score, 6)
        fused.append(r)

    fused.sort(key=lambda r: r["rrf_score"], reverse=True)
    return fused


def retrieve_icd_suggestions(
    icd_eligibility: ICDEligibilityOutput,
    facts: list[ClinicalFact],
    db_path: Path | str,
    top_k: int = 5,
    retriever_type: str = "stage_4_hybrid_rrf",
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

        if retriever_type in ("baseline", "current"):
            # Stage 0 Baseline implementation
            query_code_norm = query.replace(".", "").upper()
            cursor.execute(
                "SELECT * FROM icd_entries WHERE code_normalized = ? OR code = ? LIMIT 5;",
                (query_code_norm, query)
            )
            candidates_raw = list(cursor.fetchall())
            fts_query = " OR ".join(_tokenize_text(query))
            if fts_query:
                try:
                    cursor.execute(
                        "SELECT e.* FROM icd_fts f JOIN icd_entries e ON f.record_id = e.record_id WHERE icd_fts MATCH ? LIMIT 40;",
                        (fts_query,)
                    )
                    candidates_raw.extend(cursor.fetchall())
                except sqlite3.OperationalError:
                    pass

            seen_ids = set()
            unique_raw = []
            for row in candidates_raw:
                if row["record_id"] not in seen_ids:
                    seen_ids.add(row["record_id"])
                    unique_raw.append(row)

            scored_candidates: list[ICDCandidate] = []
            for row in unique_raw:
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

                final_score = round(score + (0.05 if row["record_type"] == "detailed_code" else 0.0), 4)
                final_score = min(1.0, final_score)

                cand_obj = ICDCandidate(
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
                cand_obj.safety_flags = {
                    "mortality_only": bool(row["mortality_only"]),
                    "not_allowed_as_primary": bool(row["not_allowed_as_primary"]),
                    "discouraged_as_primary": bool(row["discouraged_as_primary"]),
                    "requires_more_specific_code": bool(row["requires_more_specific_code"]),
                    "female_specific": bool(row["female_specific"]),
                    "male_specific": bool(row["male_specific"]),
                }
                scored_candidates.append(cand_obj)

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

        elif retriever_type == "stage_1_lexical":
            # Stage 1 Repaired Lexical retrieval (chưa áp dụng safety exclusion cứng)
            raw_candidates = retrieve_lexical_candidates_v2(cursor, query, limit=60)
            scored_candidates = post_rank_candidates_v2(query, raw_candidates, applies_safety_filtering=False)
            top_candidates = scored_candidates[:top_k]

            if not top_candidates:
                sugg_status = "no_confident_match"
            else:
                top_cand = top_candidates[0]
                if top_cand.score >= 0.40:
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
                    candidates=top_candidates if sugg_status == "matched" else [],
                )
            )

        elif retriever_type in ("stage_2_lexical_safety", "lexical"):
            # Stage 2 Repaired Lexical + Safety Filtering & Specificity Logic
            raw_candidates = retrieve_lexical_candidates_v2(cursor, query, limit=60)
            scored_candidates = post_rank_candidates_v2(query, raw_candidates, applies_safety_filtering=True)
            top_candidates = scored_candidates[:top_k]

            if not top_candidates:
                sugg_status = "no_confident_match"
            else:
                top_cand = top_candidates[0]
                flags = getattr(top_cand, "safety_flags", {})
                if top_cand.record_type == "three_character_group" or flags.get("requires_more_specific_code"):
                    sugg_status = "insufficient_specificity"
                    overall_has_insufficient_spec = True
                elif top_cand.score >= 0.40:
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

        elif retriever_type in ("stage_3_dense", "dense"):
            # Stage 3 Dense Retrieval
            from clinical_agent.icd_dense import retrieve_dense_candidates
            index_dir = db_file.parent
            raw_dense = retrieve_dense_candidates(query, index_dir, db_file, top_k=50)
            scored_candidates = post_rank_candidates_v2(query, raw_dense, applies_safety_filtering=True)
            top_candidates = scored_candidates[:top_k]

            if not top_candidates:
                sugg_status = "no_confident_match"
            else:
                top_cand = top_candidates[0]
                flags = getattr(top_cand, "safety_flags", {})
                if top_cand.record_type == "three_character_group" or flags.get("requires_more_specific_code"):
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

        elif retriever_type in ("stage_4_hybrid_rrf", "hybrid_rrf", "hybrid"):
            # Stage 4 Hybrid Lexical + Dense RRF
            index_dir = db_file.parent
            raw_fused = retrieve_hybrid_rrf_candidates(cursor, query, index_dir, db_file, top_k_branch=50, rrf_k=60)
            scored_candidates = post_rank_candidates_v2(query, raw_fused, applies_safety_filtering=True, use_rrf=True)
            top_candidates = scored_candidates[:top_k]

            if not top_candidates:
                sugg_status = "no_confident_match"
            else:
                top_cand = top_candidates[0]
                flags = getattr(top_cand, "safety_flags", {})
                if top_cand.record_type == "three_character_group" or flags.get("requires_more_specific_code"):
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

        elif retriever_type in ("stage_5_reranker", "hybrid_reranker", "reranker"):
            # Stage 5 Cross-Encoder Reranker với Graceful Fallback sang Stage 4 Hybrid RRF
            index_dir = db_file.parent
            raw_fused = retrieve_hybrid_rrf_candidates(cursor, query, index_dir, db_file, top_k_branch=50, rrf_k=60)
            scored_candidates = post_rank_candidates_v2(query, raw_fused, applies_safety_filtering=True, use_rrf=True)

            # Thử nghiệm Cross-Encoder Reranking thật với BAAI/bge-reranker-base
            try:
                global _GLOBAL_RERANKER_MODEL, _GLOBAL_RERANKER_TOKENIZER
                if "_GLOBAL_RERANKER_MODEL" not in globals() or _GLOBAL_RERANKER_MODEL is None:
                    from transformers import AutoModelForSequenceClassification, AutoTokenizer
                    m_name = "BAAI/bge-reranker-base"
                    _GLOBAL_RERANKER_TOKENIZER = AutoTokenizer.from_pretrained(m_name)
                    _GLOBAL_RERANKER_MODEL = AutoModelForSequenceClassification.from_pretrained(m_name)
                    _GLOBAL_RERANKER_MODEL.eval()

                pairs = [(query, f"{c.code} {c.name_vi}") for c in scored_candidates[:20]]
                inputs = _GLOBAL_RERANKER_TOKENIZER(pairs, padding=True, truncation=True, max_length=128, return_tensors="pt")
                import torch
                with torch.no_grad():
                    logits = _GLOBAL_RERANKER_MODEL(**inputs).logits.squeeze(-1)

                scores_list = logits.tolist() if isinstance(logits.tolist(), list) else [logits.item()]
                for idx, sc in enumerate(scores_list):
                    sig_score = 1.0 / (1.0 + math.exp(-sc))
                    # Kết hợp tỉ lệ 60% Cross-Encoder + 40% base RRF
                    scored_candidates[idx].score = round(max(0.01, min(1.0, 0.6 * sig_score + 0.4 * scored_candidates[idx].score)), 4)
                scored_candidates.sort(key=lambda c: c.score, reverse=True)
            except Exception as ex:
                print(f"[WARNING] Reranker fallback triggered: {ex}")
                pass

            top_candidates = scored_candidates[:top_k]

            if not top_candidates:
                sugg_status = "no_confident_match"
            else:
                top_cand = top_candidates[0]
                flags = getattr(top_cand, "safety_flags", {})
                if top_cand.record_type == "three_character_group" or flags.get("requires_more_specific_code"):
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

        else:
            raise ValueError(f"Chưa hỗ trợ retriever_type: {retriever_type}")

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
