"""Module benchmark đánh giá chất lượng Node Extractor (Milestone 3.1).

Thực thi đo đạc trên bộ dữ liệu 10 ca Gold Encounters (gold_facts_extraction.json).
Hỗ trợ:
- Deterministic 1-to-1 matching (Bipartite matching)
- Fact Precision, Recall, F1
- Category Accuracy, Assertion Accuracy, Temporality Accuracy, Assessment-Type Accuracy
- Exact Grounding Accuracy & Critical Fact Recall
"""

import json
import re
import unicodedata
from pathlib import Path
from typing import Any

from clinical_agent.graph import build_graph
from clinical_agent.schemas import ClinicalFact, ClinicalFactsOutput, Transcript


def normalize_concept(text: str) -> str:
    """Chuẩn hóa concept bằng Unicode NFC + casefold + loại bỏ dấu câu & khoảng trắng thừa."""
    if not text:
        return ""
    # Unicode NFC
    normalized = unicodedata.normalize("NFC", text)
    # Casefold
    normalized = normalized.casefold()
    # Remove punctuation
    normalized = re.sub(r"[^\w\s]", " ", normalized, flags=re.UNICODE)
    # Collapse whitespaces
    return " ".join(normalized.split())


def _extract_primary_turn(fact: dict | ClinicalFact) -> str:
    """Lấy turn_id từ chứng cứ đầu tiên."""
    if isinstance(fact, ClinicalFact):
        evs = fact.evidence
        return evs[0].turn_id if evs else ""
    elif isinstance(fact, dict):
        evs = fact.get("evidence", [])
        return evs[0].get("turn_id", "") if evs else ""
    return ""


def _extract_category(fact: dict | ClinicalFact) -> str:
    if isinstance(fact, ClinicalFact):
        return fact.category
    return fact.get("category", "")


def _extract_concept(fact: dict | ClinicalFact) -> str:
    if isinstance(fact, ClinicalFact):
        return fact.concept
    return fact.get("concept", "")


def _extract_assertion(fact: dict | ClinicalFact) -> str:
    if isinstance(fact, ClinicalFact):
        return fact.assertion
    return fact.get("assertion", "")


def _extract_temporality(fact: dict | ClinicalFact) -> str:
    if isinstance(fact, ClinicalFact):
        return fact.temporality
    return fact.get("temporality", "")


def _extract_assessment_type(fact: dict | ClinicalFact) -> str | None:
    if isinstance(fact, ClinicalFact):
        return fact.assessment_type
    return fact.get("assessment_type", None)


def match_fact(pred: dict | ClinicalFact, gold: dict) -> bool:
    """Quy tắc match: same category + same evidence turn + exact normalized concept match."""
    p_cat = _extract_category(pred)
    g_cat = _extract_category(gold)
    if p_cat != g_cat:
        return False

    p_turn = _extract_primary_turn(pred)
    g_turn = _extract_primary_turn(gold)
    if p_turn != g_turn:
        return False

    p_concept_norm = normalize_concept(_extract_concept(pred))
    g_concept_norm = normalize_concept(_extract_concept(gold))

    return p_concept_norm == g_concept_norm


def run_extractor_benchmark(
    gold_data_path: Path | str = "data/mock_data/gold_facts_extraction.json",
    save_report_path: Path | str | None = None,
) -> dict[str, Any]:
    """Chạy benchmark Extractor trên bộ 10 ca Gold Encounters và lập báo cáo chi tiết."""
    gold_path = Path(gold_data_path).resolve()
    if not gold_path.exists():
        raise FileNotFoundError(f"Tập tin gold data không tồn tại: {gold_path}")

    gold_cases = json.loads(gold_path.read_text(encoding="utf-8"))
    graph = build_graph()

    total_gold_facts = 0
    total_pred_facts = 0
    total_pred_evidences = 0
    valid_resolved_spans = 0

    matched_pairs = []

    # Count breakdown
    concept_turn_matches = 0
    matched_categories = 0

    matched_assertions = 0
    matched_temporalities = 0

    assessment_matched_count = 0
    matched_assessment_types = 0

    critical_gold_facts = 0
    critical_matched_facts = 0

    case_summaries = []

    for case in gold_cases:
        enc_id = case["encounter_id"]
        transcript_dict = case["transcript"]
        gold_facts = case["gold_facts"]

        transcript_obj = Transcript(**transcript_dict)
        from clinical_agent.icd_index import build_icd_index

        root_dir = Path(__file__).resolve().parents[2]
        icd_jsonl = root_dir / "data" / "icd10" / "processed" / "icd10_vi.jsonl"
        icd_fts_db = root_dir / "data" / "icd10" / "index" / "icd10_fts.db"
        if icd_jsonl.exists() and not icd_fts_db.exists():
            build_icd_index(icd_jsonl, icd_fts_db)

        state_input = {
            "transcript": transcript_obj.model_dump(),
            "completeness_template": {
                "template_id": "DEFAULT",
                "encounter_type": "general",
                "description": "default",
                "rules": [
                    {
                        "field": "assessment",
                        "satisfied_by_categories": ["assessment"],
                        "severity": "blocking",
                        "required_source": "doctor",
                        "question_hint": "hint",
                    }
                ],
            },
            "icd_index_path": str(icd_fts_db),
            "retriever_type": "stage_1_lexical",
            "mock_clarification_answers": None,
            "clarification_round": 0,
            "max_clarification_rounds": 1,
        }

        # Invoke Node 1 extract_clinical_facts trực tiếp
        from clinical_agent.graph import extract_clinical_facts
        output_state = extract_clinical_facts(state_input)

        cf_data = output_state.get("clinical_facts") or {}
        pred_facts_raw = cf_data.get("facts", [])
        wf_status = output_state.get("workflow_status", "")

        total_gold_facts += len(gold_facts)
        total_pred_facts += len(pred_facts_raw)

        # Count critical gold facts (assessment + plan)
        for gf in gold_facts:
            if gf["category"] in ("assessment", "plan"):
                critical_gold_facts += 1

        # Check Resolved Span Validity for all predicted facts
        seg_by_id = {s.turn_id: s.text for s in transcript_obj.segments}
        for p_fact in pred_facts_raw:
            p_evs = p_fact.get("evidence", []) if isinstance(p_fact, dict) else [e.model_dump() for e in p_fact.evidence]
            for ev in p_evs:
                total_pred_evidences += 1
                turn_id = ev.get("turn_id")
                quote = ev.get("quote")
                start = ev.get("start_in_turn")
                end = ev.get("end_in_turn")
                seg_text = seg_by_id.get(turn_id)
                if seg_text and start is not None and end is not None:
                    if 0 <= start < end <= len(seg_text) and seg_text[start:end] == quote:
                        valid_resolved_spans += 1

        # 1. Concept + Turn matching to compute Category Accuracy meaningfully
        matched_gold_for_cat = set()
        for p_idx, p_fact in enumerate(pred_facts_raw):
            p_turn = _extract_primary_turn(p_fact)
            p_concept = normalize_concept(_extract_concept(p_fact))
            for g_idx, g_fact in enumerate(gold_facts):
                if g_idx in matched_gold_for_cat:
                    continue
                g_turn = _extract_primary_turn(g_fact)
                g_concept = normalize_concept(_extract_concept(g_fact))
                if p_turn == g_turn and p_concept == g_concept:
                    matched_gold_for_cat.add(g_idx)
                    concept_turn_matches += 1
                    if _extract_category(p_fact) == _extract_category(g_fact):
                        matched_categories += 1
                    break

        # 2. Strict 1-to-1 Bipartite Matching for Fact Precision/Recall
        matched_gold_indices = set()
        matched_pred_indices = set()

        for p_idx, p_fact in enumerate(pred_facts_raw):
            for g_idx, g_fact in enumerate(gold_facts):
                if g_idx in matched_gold_indices:
                    continue
                if match_fact(p_fact, g_fact):
                    matched_gold_indices.add(g_idx)
                    matched_pred_indices.add(p_idx)
                    matched_pairs.append((p_fact, g_fact))

                    if _extract_assertion(p_fact) == _extract_assertion(g_fact):
                        matched_assertions += 1

                    if _extract_temporality(p_fact) == _extract_temporality(g_fact):
                        matched_temporalities += 1

                    if g_fact["category"] == "assessment":
                        assessment_matched_count += 1
                        if _extract_assessment_type(p_fact) == _extract_assessment_type(g_fact):
                            matched_assessment_types += 1

                    if g_fact["category"] in ("assessment", "plan"):
                        critical_matched_facts += 1

                    break

        case_summaries.append(
            {
                "encounter_id": enc_id,
                "workflow_status": wf_status,
                "gold_fact_count": len(gold_facts),
                "pred_fact_count": len(pred_facts_raw),
                "matched_count": len(matched_pred_indices),
            }
        )

    # Compute overall metrics
    tp = len(matched_pairs)
    fp = total_pred_facts - tp
    fn = total_gold_facts - tp

    precision = tp / total_pred_facts if total_pred_facts > 0 else 0.0
    recall = tp / total_gold_facts if total_gold_facts > 0 else 0.0
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) > 0 else 0.0

    cat_acc = matched_categories / concept_turn_matches if concept_turn_matches > 0 else 1.0
    assertion_acc = matched_assertions / tp if tp > 0 else 0.0
    temporality_acc = matched_temporalities / tp if tp > 0 else 0.0
    assessment_type_acc = (
        matched_assessment_types / assessment_matched_count if assessment_matched_count > 0 else 1.0
    )
    resolved_span_validity = (
        valid_resolved_spans / total_pred_evidences if total_pred_evidences > 0 else 1.0
    )

    critical_recall = critical_matched_facts / critical_gold_facts if critical_gold_facts > 0 else 0.0

    report = {
        "dataset": gold_path.name,
        "total_encounters": len(gold_cases),
        "total_gold_facts": total_gold_facts,
        "total_pred_facts": total_pred_facts,
        "true_positives": tp,
        "false_positives": fp,
        "false_negatives": fn,
        "metrics": {
            "fact_precision": round(precision, 4),
            "fact_recall": round(recall, 4),
            "fact_f1": round(f1, 4),
            "category_accuracy": round(cat_acc, 4),
            "assertion_accuracy": round(assertion_acc, 4),
            "temporality_accuracy": round(temporality_acc, 4),
            "assessment_type_accuracy": round(assessment_type_acc, 4),
            "resolved_span_validity": round(resolved_span_validity, 4),
            "critical_fact_recall": round(critical_recall, 4),
        },
        "cases": case_summaries,
    }

    if save_report_path:
        out_path = Path(save_report_path).resolve()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    return report


if __name__ == "__main__":
    report = run_extractor_benchmark(
        gold_data_path="data/mock_data/gold_facts_extraction.json",
        save_report_path="outputs/extractor_post_implementation_report.json",
    )
    print("\n================ Extractor Benchmark Report ================")
    print(json.dumps(report, ensure_ascii=False, indent=2))
