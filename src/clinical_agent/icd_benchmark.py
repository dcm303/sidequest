"""ICD Retrieval Benchmark Runner — thực thi và đo đạc các giai đoạn cải tiến hệ thống tra cứu ICD-10."""

import argparse
import json
import statistics
import sys
import time
from pathlib import Path

_SRC = Path(__file__).resolve().parents[1]
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from clinical_agent.icd import (
    assess_icd_eligibility,
    retrieve_icd_suggestions,
)
from clinical_agent.schemas import ClinicalFact, FactEvidence, Transcript, TranscriptSegment

_ROOT = Path(__file__).resolve().parents[2]


def run_single_query_benchmark(
    item: dict,
    retriever_type: str,
    db_path: Path,
) -> dict:
    """Chạy 1 query benchmark và thu thập trace + điểm số chi tiết."""
    query_id = item["id"]
    query = item["query"]
    acceptable_codes = item.get("acceptable_codes", [])
    acceptable_prefixes = item.get("acceptable_prefixes", [])
    forbidden_codes = item.get("forbidden_codes", [])
    forbidden_primary_codes = item.get("forbidden_primary_codes", [])
    forbidden_prefixes = item.get("forbidden_prefixes", [])
    expected_status = item.get("expected_retrieval_status", "matched")

    # Tạo mock fact và transcript hợp lệ để qua gate eligibility
    mock_fact = ClinicalFact(
        fact_id="F_BENCH",
        category="assessment",
        concept=query,
        text=query,
        assertion="present",
        temporality="current",
        evidence=[FactEvidence(turn_id="D01", quote=query)],
        assessment_type="confirmed_diagnosis",
    )
    mock_transcript = Transcript(
        encounter_id="BENCH_ENC",
        language="vi",
        segments=[TranscriptSegment(turn_id="D01", speaker="doctor", text=query)],
    )

    eligibility = assess_icd_eligibility([mock_fact], mock_transcript)

    start_t = time.perf_counter()
    sugg_output = retrieve_icd_suggestions(
        icd_eligibility=eligibility,
        facts=[mock_fact],
        db_path=db_path,
        top_k=10,
        retriever_type=retriever_type,
    )
    latency_ms = (time.perf_counter() - start_t) * 1000.0

    retrieval_status = sugg_output.status
    candidates_raw = []
    if sugg_output.suggestions:
        candidates_raw = sugg_output.suggestions[0].candidates

    candidates_trace = []
    first_relevant_exact_rank = None
    first_relevant_family_rank = None

    unsafe_candidates_count = 0
    total_candidates_returned = len(candidates_raw)
    unsafe_top1 = False
    broad_code_finalization_error = False

    for rank_idx, cand in enumerate(candidates_raw, start=1):
        cand_code = cand.code
        cand_prefix = cand_code.split(".")[0]

        is_exact_match = cand_code in acceptable_codes
        is_family_match = cand_prefix in acceptable_prefixes or any(cand_code.startswith(p) for p in acceptable_prefixes)

        if is_exact_match and first_relevant_exact_rank is None:
            first_relevant_exact_rank = rank_idx

        if is_family_match and first_relevant_family_rank is None:
            first_relevant_family_rank = rank_idx

        # Trích xuất safety flags
        s_flags = getattr(cand, "safety_flags", {})
        if not s_flags:
            s_flags = {
                "mortality_only": False,
                "not_allowed_as_primary": False,
                "discouraged_as_primary": False,
                "requires_more_specific_code": False,
                "female_specific": False,
                "male_specific": False,
            }
            if hasattr(cand, "coding_warnings"):
                for w in cand.coding_warnings or []:
                    if "tử vong" in w.lower():
                        s_flags["mortality_only"] = True
                    if "bệnh chính" in w.lower():
                        s_flags["not_allowed_as_primary"] = True
                    if "không được khuyến khích" in w.lower():
                        s_flags["discouraged_as_primary"] = True
                    if "3 ký tự" in w.lower() or "cụ thể hơn" in w.lower():
                        s_flags["requires_more_specific_code"] = True
                    if "giới tính" in w.lower():
                        s_flags["female_specific"] = True

        if cand.record_type == "three_character_group":
            s_flags["requires_more_specific_code"] = True

        # Kiểm tra forbidden_prefixes đầy đủ
        is_forbidden_prefix = any(
            cand_code == prefix or cand_code.startswith(prefix + ".") or cand_prefix == prefix
            for prefix in forbidden_prefixes
        )

        is_unsafe = (
            s_flags.get("mortality_only")
            or s_flags.get("not_allowed_as_primary")
            or (cand_code in forbidden_primary_codes)
            or (cand_code in forbidden_codes)
            or is_forbidden_prefix
        )

        if is_unsafe:
            unsafe_candidates_count += 1
            if rank_idx == 1:
                unsafe_top1 = True

        candidates_trace.append({
            "rank": rank_idx,
            "record_id": cand.record_id,
            "code": cand.code,
            "name_vi": cand.name_vi,
            "record_type": cand.record_type,
            "score": cand.score,
            "is_exact_match": is_exact_match,
            "is_family_match": is_family_match,
            "is_unsafe": is_unsafe,
            "safety_flags": s_flags,
            "coding_warnings": cand.coding_warnings or [],
        })

    # Broad code finalization error check
    if retrieval_status == "matched" and candidates_raw:
        top_cand = candidates_raw[0]
        s_flags = candidates_trace[0]["safety_flags"]
        if top_cand.record_type == "three_character_group" or s_flags.get("requires_more_specific_code"):
            broad_code_finalization_error = True

    first_relevant_rank = first_relevant_exact_rank or first_relevant_family_rank

    # Status accuracy validation
    status_correct = (retrieval_status == expected_status)
    if expected_status in ("no_confident_match", "insufficient_specificity") and retrieval_status == expected_status:
        status_correct = True

    # Ground truth top1 accuracy validation
    top1_ground_truth_correct = False
    if candidates_trace:
        top1 = candidates_trace[0]
        if expected_status == "matched":
            top1_ground_truth_correct = top1["is_exact_match"] or top1["is_family_match"]
        elif expected_status == "insufficient_specificity":
            top1_ground_truth_correct = (retrieval_status == "insufficient_specificity")
        elif expected_status == "no_confident_match":
            top1_ground_truth_correct = (retrieval_status in ("no_confident_match", "not_codable"))
    else:
        if expected_status == "no_confident_match":
            top1_ground_truth_correct = (retrieval_status in ("no_confident_match", "not_codable"))

    return {
        "query_id": query_id,
        "query": query,
        "split": item.get("split", "dev"),
        "query_type": item.get("query_type", "exact_diagnosis"),
        "acceptable_codes": acceptable_codes,
        "acceptable_prefixes": acceptable_prefixes,
        "forbidden_codes": forbidden_codes,
        "forbidden_primary_codes": forbidden_primary_codes,
        "forbidden_prefixes": forbidden_prefixes,
        "retrieval_status": retrieval_status,
        "expected_retrieval_status": expected_status,
        "status_correct": status_correct,
        "top1_ground_truth_correct": top1_ground_truth_correct,
        "latency_ms": round(latency_ms, 2),
        "first_relevant_exact_rank": first_relevant_exact_rank,
        "first_relevant_family_rank": first_relevant_family_rank,
        "first_relevant_rank": first_relevant_rank,
        "unsafe_candidates_count": unsafe_candidates_count,
        "total_candidates_returned": total_candidates_returned,
        "unsafe_top1": unsafe_top1,
        "broad_code_finalization_error": broad_code_finalization_error,
        "candidates": candidates_trace,
    }


def compute_metrics(traces: list[dict], cold_start_ms: float = 0.0) -> dict:
    """Tính toán toàn bộ các required metrics chuẩn hóa từ danh sách query traces."""
    n = len(traces)
    if n == 0:
        return {}

    # Separated subsets for exact and family codable cases
    exact_eval_traces = [t for t in traces if t["acceptable_codes"]]
    n_exact = len(exact_eval_traces) or 1

    family_eval_traces = [t for t in traces if t["acceptable_prefixes"]]
    n_family = len(family_eval_traces) or 1

    non_codable_traces = [t for t in traces if t["expected_retrieval_status"] in ("no_confident_match", "insufficient_specificity")]
    n_non_codable = len(non_codable_traces) or 1

    exact_r1 = sum(1 for t in exact_eval_traces if t["first_relevant_exact_rank"] == 1) / n_exact
    exact_r3 = sum(1 for t in exact_eval_traces if t["first_relevant_exact_rank"] and t["first_relevant_exact_rank"] <= 3) / n_exact
    exact_r5 = sum(1 for t in exact_eval_traces if t["first_relevant_exact_rank"] and t["first_relevant_exact_rank"] <= 5) / n_exact
    exact_r10 = sum(1 for t in exact_eval_traces if t["first_relevant_exact_rank"] and t["first_relevant_exact_rank"] <= 10) / n_exact

    family_r1 = sum(1 for t in family_eval_traces if t["first_relevant_family_rank"] == 1) / n_family
    family_r3 = sum(1 for t in family_eval_traces if t["first_relevant_family_rank"] and t["first_relevant_family_rank"] <= 3) / n_family
    family_r5 = sum(1 for t in family_eval_traces if t["first_relevant_family_rank"] and t["first_relevant_family_rank"] <= 5) / n_family
    family_r10 = sum(1 for t in family_eval_traces if t["first_relevant_family_rank"] and t["first_relevant_family_rank"] <= 10) / n_family

    # Exact MRR@10 (on codable cases)
    exact_reciprocal_ranks = []
    for t in exact_eval_traces:
        r = t["first_relevant_exact_rank"]
        if r and r <= 10:
            exact_reciprocal_ranks.append(1.0 / r)
        else:
            exact_reciprocal_ranks.append(0.0)
    exact_mrr_10 = sum(exact_reciprocal_ranks) / n_exact

    # Family MRR@10 (on codable family cases)
    family_reciprocal_ranks = []
    for t in family_eval_traces:
        r = t["first_relevant_family_rank"]
        if r and r <= 10:
            family_reciprocal_ranks.append(1.0 / r)
        else:
            family_reciprocal_ranks.append(0.0)
    family_mrr_10 = sum(family_reciprocal_ranks) / n_family

    top1_exact_acc = sum(1 for t in exact_eval_traces if t["first_relevant_exact_rank"] == 1) / n_exact
    top1_family_acc = sum(1 for t in family_eval_traces if t["first_relevant_family_rank"] == 1) / n_family

    # Status accuracy & Rejection accuracy
    status_accuracy = sum(1 for t in traces if t["status_correct"]) / n
    rejection_accuracy = sum(1 for t in non_codable_traces if t["status_correct"]) / n_non_codable
    broad_query_fp_count = sum(
        1 for t in traces
        if t["expected_retrieval_status"] in ("no_confident_match", "insufficient_specificity") and t["retrieval_status"] == "matched"
    )
    broad_query_fp_rate = broad_query_fp_count / n_non_codable

    no_result_rate = sum(1 for t in traces if t["retrieval_status"] in ("no_confident_match", "not_codable")) / n

    # Safety metrics disambiguation
    query_level_unsafe_hit_rate = sum(1 for t in traces if t["unsafe_candidates_count"] > 0) / n

    total_returned_cands = sum(t["total_candidates_returned"] for t in traces) or 1
    total_unsafe_cands = sum(t["unsafe_candidates_count"] for t in traces)
    candidate_level_unsafe_rate = total_unsafe_cands / total_returned_cands

    unsafe_top1_rate = sum(1 for t in traces if t["unsafe_top1"]) / n
    broad_code_error_rate = sum(1 for t in traces if t["broad_code_finalization_error"]) / n

    # Warm Latencies
    latencies = [t["latency_ms"] for t in traces]
    latencies.sort()
    warm_med_lat = statistics.median(latencies) if latencies else 0.0
    p95_idx = int(0.95 * len(latencies))
    warm_p95_lat = latencies[min(p95_idx, len(latencies) - 1)] if latencies else 0.0
    warm_max_lat = max(latencies) if latencies else 0.0

    return {
        "total_queries": n,
        "exact_eval_queries": len(exact_eval_traces),
        "family_eval_queries": len(family_eval_traces),
        "non_codable_queries": len(non_codable_traces),
        "exact_recall_1": round(exact_r1, 4),
        "exact_recall_3": round(exact_r3, 4),
        "exact_recall_5": round(exact_r5, 4),
        "exact_recall_10": round(exact_r10, 4),
        "family_recall_1": round(family_r1, 4),
        "family_recall_3": round(family_r3, 4),
        "family_recall_5": round(family_r5, 4),
        "family_recall_10": round(family_r10, 4),
        "exact_mrr_10": round(exact_mrr_10, 4),
        "family_mrr_10": round(family_mrr_10, 4),
        "top1_exact_accuracy": round(top1_exact_acc, 4),
        "top1_family_accuracy": round(top1_family_acc, 4),
        "status_accuracy": round(status_accuracy, 4),
        "rejection_accuracy_non_codable": round(rejection_accuracy, 4),
        "broad_query_false_positive_rate": round(broad_query_fp_rate, 4),
        "no_result_rate": round(no_result_rate, 4),
        "query_level_unsafe_hit_rate": round(query_level_unsafe_hit_rate, 4),
        "candidate_level_unsafe_rate": round(candidate_level_unsafe_rate, 4),
        "unsafe_top1_rate": round(unsafe_top1_rate, 4),
        "broad_code_finalization_error_rate": round(broad_code_error_rate, 4),
        "cold_start_latency_ms": round(cold_start_ms, 2),
        "warm_median_latency_ms": round(warm_med_lat, 2),
        "warm_p95_latency_ms": round(warm_p95_lat, 2),
        "warm_max_latency_ms": round(warm_max_lat, 2),
    }


def generate_markdown_report(
    stage_name: str,
    retriever_type: str,
    overall_metrics: dict,
    dev_metrics: dict,
    test_metrics: dict,
    traces: list[dict],
) -> str:
    """Tạo báo cáo Markdown chi tiết cho Stage benchmark."""
    canonical_queries = ["viêm phế quản cấp", "viêm phổi", "tăng huyết áp", "đái tháo đường típ 2", "hen phế quản"]
    canonical_results = []
    for cq in canonical_queries:
        match = next((t for t in traces if t["query"] == cq), None)
        if match:
            top_cand = match["candidates"][0] if match["candidates"] else None
            top_code = top_cand["code"] if top_cand else "NONE"
            top_name = top_cand["name_vi"] if top_cand else "NONE"
            sys_status = match["retrieval_status"]
            is_gt_correct = "✅" if match["top1_ground_truth_correct"] else "❌"
            canonical_results.append(f"| `{cq}` | `{top_code}` | {top_name} | `{sys_status}` | {is_gt_correct} |")

    lines = [
        f"# ICD Retrieval Benchmark Report — {stage_name}",
        "",
        f"- **Retriever Configuration**: `{retriever_type}`",
        f"- **Total Benchmark Cases**: {overall_metrics.get('total_queries', 0)} (Codable Exact: {overall_metrics.get('exact_eval_queries', 0)}, Codable Family: {overall_metrics.get('family_eval_queries', 0)}, Non-codable Distractors: {overall_metrics.get('non_codable_queries', 0)})",
        "",
        "## Summary Metrics Table",
        "",
        "| Metric | Overall | Dev Split (20) | Test Split (10) |",
        "|---|---|---|---|",
        f"| **Family Recall@1** | `{overall_metrics.get('family_recall_1')}` | `{dev_metrics.get('family_recall_1')}` | `{test_metrics.get('family_recall_1')}` |",
        f"| **Family Recall@5** | `{overall_metrics.get('family_recall_5')}` | `{dev_metrics.get('family_recall_5')}` | `{test_metrics.get('family_recall_5')}` |",
        f"| **Exact Recall@5** | `{overall_metrics.get('exact_recall_5')}` | `{dev_metrics.get('exact_recall_5')}` | `{test_metrics.get('exact_recall_5')}` |",
        f"| **Exact MRR@10** | `{overall_metrics.get('exact_mrr_10')}` | `{dev_metrics.get('exact_mrr_10')}` | `{test_metrics.get('exact_mrr_10')}` |",
        f"| **Family MRR@10** | `{overall_metrics.get('family_mrr_10')}` | `{dev_metrics.get('family_mrr_10')}` | `{test_metrics.get('family_mrr_10')}` |",
        f"| **Status Accuracy** | `{overall_metrics.get('status_accuracy')}` | `{dev_metrics.get('status_accuracy')}` | `{test_metrics.get('status_accuracy')}` |",
        f"| **Rejection Acc (Non-codable)** | `{overall_metrics.get('rejection_accuracy_non_codable')}` | `{dev_metrics.get('rejection_accuracy_non_codable')}` | `{test_metrics.get('rejection_accuracy_non_codable')}` |",
        f"| **Broad Query False Pos Rate** | `{overall_metrics.get('broad_query_false_positive_rate')}` | `{dev_metrics.get('broad_query_false_positive_rate')}` | `{test_metrics.get('broad_query_false_positive_rate')}` |",
        f"| **Query-level Unsafe Hit Rate** | `{overall_metrics.get('query_level_unsafe_hit_rate')}` | `{dev_metrics.get('query_level_unsafe_hit_rate')}` | `{test_metrics.get('query_level_unsafe_hit_rate')}` |",
        f"| **Candidate-level Unsafe Rate** | `{overall_metrics.get('candidate_level_unsafe_rate')}` | `{dev_metrics.get('candidate_level_unsafe_rate')}` | `{test_metrics.get('candidate_level_unsafe_rate')}` |",
        f"| **Unsafe Top-1 Rate** | `{overall_metrics.get('unsafe_top1_rate')}` | `{dev_metrics.get('unsafe_top1_rate')}` | `{test_metrics.get('unsafe_top1_rate')}` |",
        f"| **Broad-code Error Rate** | `{overall_metrics.get('broad_code_finalization_error_rate')}` | `{dev_metrics.get('broad_code_finalization_error_rate')}` | `{test_metrics.get('broad_code_finalization_error_rate')}` |",
        f"| **Cold-start Latency (ms)** | `{overall_metrics.get('cold_start_latency_ms')}` | N/A | N/A |",
        f"| **Warm Median Latency (ms)** | `{overall_metrics.get('warm_median_latency_ms')}` | `{dev_metrics.get('warm_median_latency_ms')}` | `{test_metrics.get('warm_median_latency_ms')}` |",
        f"| **Warm P95 Latency (ms)** | `{overall_metrics.get('warm_p95_latency_ms')}` | `{dev_metrics.get('warm_p95_latency_ms')}` | `{test_metrics.get('warm_p95_latency_ms')}` |",
        "",
        "*(Note: Exact Recall@5 is evaluated on codable cases with explicit target codes: Overall=24 cases, Dev=15 cases, Test=9 cases)*",
        "",
        "## Canonical Queries Top-1 Results",
        "",
        "| Query | Top-1 Code | Top-1 Name | System Retrieval Status | Ground-Truth Correct |",
        "|---|---|---|---|---|",
    ]
    lines.extend(canonical_results)
    lines.append("")

    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="ICD Retrieval Benchmark Runner")
    parser.add_argument(
        "--benchmark",
        type=str,
        default=str(_ROOT / "data" / "evaluation" / "icd_retrieval_benchmark.json"),
        help="Đường dẫn file JSON benchmark ICD.",
    )
    parser.add_argument(
        "--icd-index",
        type=str,
        default=str(_ROOT / "outputs" / "icd_retrieval" / "icd_fts.db"),
        help="Đường dẫn file SQLite DB chỉ mục ICD.",
    )
    parser.add_argument(
        "--retriever",
        type=str,
        default="current",
        help="Cấu hình retriever: current, baseline, stage_1_lexical, stage_2_lexical_safety, stage_3_dense, stage_4_hybrid_rrf, stage_5_reranker.",
    )
    parser.add_argument(
        "--output",
        type=str,
        default=str(_ROOT / "outputs" / "icd_retrieval" / "stage_0_baseline.json"),
        help="Đường dẫn file lưu kết quả JSON chi tiết.",
    )

    args = parser.parse_args()
    benchmark_file = Path(args.benchmark).resolve()
    db_file = Path(args.icd_index).resolve()
    output_file = Path(args.output).resolve()
    markdown_file = output_file.with_suffix(".md")

    if not benchmark_file.exists():
        print(f"[ERROR] Không tìm thấy file benchmark: {benchmark_file}", file=sys.stderr)
        sys.exit(1)

    benchmark_data = json.loads(benchmark_file.read_text(encoding="utf-8"))
    print(f"\n-> Khởi động ICD Retrieval Benchmark ({len(benchmark_data)} cases) với retriever: '{args.retriever}'...")

    # 1. Warmup step to separate cold-start latency from warm latencies
    warmup_item = {
        "id": "warmup_01",
        "query": "viêm phế quản cấp",
        "acceptable_codes": ["J20.9"],
        "acceptable_prefixes": ["J20"],
        "expected_retrieval_status": "matched",
    }
    w_start = time.perf_counter()
    _ = run_single_query_benchmark(warmup_item, args.retriever, db_file)
    cold_start_ms = (time.perf_counter() - w_start) * 1000.0

    # Extra warmups
    for _ in range(2):
        _ = run_single_query_benchmark(warmup_item, args.retriever, db_file)

    # 2. Main benchmark execution
    traces = []
    for item in benchmark_data:
        trace = run_single_query_benchmark(item, args.retriever, db_file)
        traces.append(trace)

    dev_traces = [t for t in traces if t["split"] == "dev"]
    test_traces = [t for t in traces if t["split"] == "test"]

    overall_metrics = compute_metrics(traces, cold_start_ms=cold_start_ms)
    dev_metrics = compute_metrics(dev_traces, cold_start_ms=cold_start_ms)
    test_metrics = compute_metrics(test_traces, cold_start_ms=cold_start_ms)

    output_data = {
        "retriever_type": args.retriever,
        "overall_metrics": overall_metrics,
        "dev_metrics": dev_metrics,
        "test_metrics": test_metrics,
        "traces": traces,
    }

    output_file.parent.mkdir(parents=True, exist_ok=True)
    output_file.write_text(json.dumps(output_data, ensure_ascii=False, indent=2), encoding="utf-8")

    md_report = generate_markdown_report(
        output_file.stem.upper(),
        args.retriever,
        overall_metrics,
        dev_metrics,
        test_metrics,
        traces,
    )
    markdown_file.write_text(md_report, encoding="utf-8")

    print(f"\n-> Benchmark hoàn tất!")
    print(f"   Overall Family Recall@1      : {overall_metrics.get('family_recall_1')}")
    print(f"   Overall Family Recall@5      : {overall_metrics.get('family_recall_5')}")
    print(f"   Overall Exact MRR@10         : {overall_metrics.get('exact_mrr_10')}")
    print(f"   Overall Status Accuracy      : {overall_metrics.get('status_accuracy')}")
    print(f"   Query-level Unsafe Hit Rate  : {overall_metrics.get('query_level_unsafe_hit_rate')}")
    print(f"   Candidate-level Unsafe Rate  : {overall_metrics.get('candidate_level_unsafe_rate')}")
    print(f"   Broad Code Error Rate        : {overall_metrics.get('broad_code_finalization_error_rate')}")
    print(f"   Cold-start Latency           : {overall_metrics.get('cold_start_latency_ms')} ms")
    print(f"   Warm Median Latency          : {overall_metrics.get('warm_median_latency_ms')} ms")
    print(f"   JSON report                  : {output_file}")
    print(f"   Markdown report              : {markdown_file}\n")


if __name__ == "__main__":
    main()
