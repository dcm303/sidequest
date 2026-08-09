"""Independent review harness for the Hybrid Clinical Fact Extractor (review-only, no code changes)."""

import json
import sys
from pathlib import Path

_SRC = Path(__file__).resolve().parents[1] / "src"
sys.path.insert(0, str(_SRC))

from clinical_agent.schemas import (  # noqa: E402
    CandidateClinicalFact,
    CandidateEvidence,
    CandidateFactsLLMOutput,
    Transcript,
    TranscriptSegment,
    resolve_and_ground_clinical_facts,
)

RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond), detail))
    print(f"[{'PASS' if cond else 'FAIL'}] {name}" + (f" | {detail}" if detail and not cond else ""))


def make_transcript():
    return Transcript(
        encounter_id="ENC-REV",
        language="vi",
        segments=[
            TranscriptSegment(turn_id="P01", speaker="patient", text="Ho khan ba ngày và không sốt."),
            TranscriptSegment(turn_id="D01", speaker="doctor", text="Đánh giá viêm họng cấp. Nhắc lại: viêm họng cấp cần uống thuốc đúng giờ."),
            TranscriptSegment(turn_id="D02", speaker="doctor", text="Theo dõi tại nhà."),
        ],
    )


def cand(fact_id, category, evidence, **kw):
    defaults = dict(
        fact_id=fact_id, category=category, concept="c", text="t",
        assertion="present", temporality="current", evidence=evidence,
    )
    defaults.update(kw)
    return CandidateClinicalFact(**defaults)


def seg_eq(tr, ev):
    seg = next(s for s in tr.segments if s.turn_id == ev.turn_id)
    return seg.text[ev.start_in_turn:ev.end_in_turn] == ev.quote


T = make_transcript()
seg_d01 = T.segments[1].text

# 1. Exact quote incl. quote at index 0
r = resolve_and_ground_clinical_facts(
    CandidateFactsLLMOutput(facts=[cand("F1", "symptom", [CandidateEvidence(turn_id="P01", quote="Ho khan ba ngày", occurrence=1)])]), T)
ev = r.facts[0].evidence[0]
check("exact quote at index 0 resolves", r.status == "success" and ev.start_in_turn == 0 and seg_eq(T, ev), f"status={r.status}")

# 2. Normalized recovery (case + whitespace) -> degraded + issue
r = resolve_and_ground_clinical_facts(
    CandidateFactsLLMOutput(facts=[cand("F1", "symptom", [CandidateEvidence(turn_id="P01", quote="ho  khan   BA NGÀY", occurrence=1)])]), T)
ok_issue = any(i.issue_type == "normalized_quote_recovered" for i in r.issues)
ev = r.facts[0].evidence[0] if r.facts else None
check("tolerant recovery -> degraded + issue + canonical slice", r.status == "degraded" and ok_issue and ev is not None and seg_eq(T, ev) and ev.quote == "Ho khan ba ngày")

# 3. Repeated quote with occurrence=2
r = resolve_and_ground_clinical_facts(
    CandidateFactsLLMOutput(facts=[cand("F1", "assessment", [CandidateEvidence(turn_id="D01", quote="viêm họng cấp", occurrence=2)], assessment_type="confirmed_diagnosis")]), T)
ev = r.facts[0].evidence[0]
second_idx = seg_d01.find("viêm họng cấp", seg_d01.find("viêm họng cấp") + 1)
check("repeated quote occurrence=2 picks 2nd span", r.status == "success" and ev.start_in_turn == second_idx and seg_eq(T, ev), f"start={ev.start_in_turn} expected={second_idx}")

# 4. occurrence out of range -> issue + (critical) failed
r = resolve_and_ground_clinical_facts(
    CandidateFactsLLMOutput(facts=[cand("F1", "assessment", [CandidateEvidence(turn_id="D01", quote="viêm họng cấp", occurrence=3)], assessment_type="confirmed_diagnosis")]), T)
check("occurrence out of range -> failed + issue", r.status == "failed" and any(i.issue_type == "occurrence_out_of_range" for i in r.issues) and r.facts == [])

# 5. Invalid turn_id
r = resolve_and_ground_clinical_facts(
    CandidateFactsLLMOutput(facts=[cand("F1", "symptom", [CandidateEvidence(turn_id="P99", quote="x", occurrence=1)])]), T)
check("invalid turn_id -> issue + failed(no facts)", r.status == "failed" and any(i.issue_type == "invalid_turn_id" for i in r.issues))

# 6. Speaker mismatch (assessment from patient turn)
r = resolve_and_ground_clinical_facts(
    CandidateFactsLLMOutput(facts=[cand("F1", "assessment", [CandidateEvidence(turn_id="P01", quote="Ho khan", occurrence=1)], assessment_type="working_diagnosis")]), T)
check("speaker_mismatch issue created", any(i.issue_type == "speaker_mismatch" for i in r.issues) and r.facts == [] and r.status == "failed")

# 7. Multi-evidence: 1 invalid + 1 valid -> fact kept with 1 evidence, degraded, deterministic
evs = [CandidateEvidence(turn_id="D02", quote="cụm từ không tồn tại", occurrence=1), CandidateEvidence(turn_id="D02", quote="Theo dõi tại nhà", occurrence=1)]
r1 = resolve_and_ground_clinical_facts(CandidateFactsLLMOutput(facts=[cand("F1", "plan", evs)]), T)
r2 = resolve_and_ground_clinical_facts(CandidateFactsLLMOutput(facts=[cand("F1", "plan", evs)]), T)
check("multi-evidence partial recovery deterministic", r1.status == "degraded" and len(r1.facts) == 1 and len(r1.facts[0].evidence) == 1
      and any(i.issue_type == "quote_not_found" for i in r1.issues)
      and r1.model_dump() == r2.model_dump())

# 8. True missing A/P: only subjective facts -> success (NOT failure)
r = resolve_and_ground_clinical_facts(
    CandidateFactsLLMOutput(facts=[cand("F1", "symptom", [CandidateEvidence(turn_id="P01", quote="không sốt", occurrence=1)], assertion="negated")]), T)
check("true missing A/P -> success", r.status == "success" and r.facts[0].assertion == "negated")

# 9. 1 critical invalid + 1 critical valid -> degraded (not failed), issues kept
r = resolve_and_ground_clinical_facts(CandidateFactsLLMOutput(facts=[
    cand("F1", "assessment", [CandidateEvidence(turn_id="D01", quote="không có trong transcript", occurrence=1)], assessment_type="confirmed_diagnosis"),
    cand("F2", "assessment", [CandidateEvidence(turn_id="D01", quote="viêm họng cấp", occurrence=1)], assessment_type="confirmed_diagnosis"),
]), T)
check("1 critical invalid + 1 critical valid -> degraded", r.status == "degraded" and len(r.facts) == 1 and r.facts[0].fact_id == "F2" and len(r.issues) >= 2)

# 10. All critical candidates invalid (but non-critical ok) -> failed
r = resolve_and_ground_clinical_facts(CandidateFactsLLMOutput(facts=[
    cand("F1", "assessment", [CandidateEvidence(turn_id="D01", quote="trích dẫn sai", occurrence=1)], assessment_type="confirmed_diagnosis"),
    cand("F2", "symptom", [CandidateEvidence(turn_id="P01", quote="Ho khan", occurrence=1)]),
]), T)
check("all produced critical candidates invalid -> failed", r.status == "failed" and any(f.fact_id == "F2" for f in r.facts))

# 11. LLM error -> safe failed with llm_error issue
r = resolve_and_ground_clinical_facts(None, T, llm_error_message="API down")
check("LLM error -> failed + llm_error", r.status == "failed" and r.issues[0].issue_type == "llm_error" and r.issues[0].severity == "critical")

# 12. structured-output parse error -> failed with structured_output_error
r = resolve_and_ground_clinical_facts(None, T, llm_error_message=None)
check("None candidates -> failed + structured_output_error", r.status == "failed" and r.issues[0].issue_type == "structured_output_error")

# 13. Empty facts list -> success with 0 facts (goes to missing-field flow)
r = resolve_and_ground_clinical_facts(CandidateFactsLLMOutput(facts=[]), T)
check("empty candidate list -> success, 0 facts", r.status == "success" and r.facts == [] and r.issues == [])

# 14. missing_assessment_type reachability: CandidateClinicalFact validator blocks it
try:
    CandidateClinicalFact(fact_id="F1", category="assessment", concept="c", text="t", assertion="present", temporality="current",
                          evidence=[CandidateEvidence(turn_id="D01", quote="x")], assessment_type=None)
    reachable = True
except Exception:
    reachable = False
check("missing_assessment_type resolver branch is dead code (pydantic blocks it first)", not reachable,
      "assessment fact without assessment_type raises ValidationError before resolver ever sees it")

# 15. Global invariant: every resolved evidence slice matches quote exactly
def seg_eq_all(output, tr):
    return all(
        next(s for s in tr.segments if s.turn_id == ev.turn_id).text[ev.start_in_turn:ev.end_in_turn] == ev.quote
        for f in output.facts for ev in f.evidence
    )

big = CandidateFactsLLMOutput(facts=[
    cand("F1", "symptom", [CandidateEvidence(turn_id="P01", quote="ho khan", occurrence=1)], assertion="negated"),
    cand("F2", "assessment", [CandidateEvidence(turn_id="D01", quote="VIÊM HỌNG CẤP", occurrence=1)], assessment_type="working_diagnosis", assertion="uncertain"),
    cand("F3", "plan", [CandidateEvidence(turn_id="D02", quote="theo dõi tại nhà", occurrence=1)], temporality="planned"),
])
r = resolve_and_ground_clinical_facts(big, T)
check("slice invariant holds for all evidence", seg_eq_all(r, T))
check("semantic fields preserved (assertion/temporality/assessment_type)",
      r.facts[0].assertion == "negated" and r.facts[1].assessment_type == "working_diagnosis" and r.facts[2].temporality == "planned")

fails = [n for n, ok, _ in RESULTS if not ok]
print(f"\n== SUMMARY: {len(RESULTS) - len(fails)}/{len(RESULTS)} passed ==")
if fails:
    print("FAILED:", fails)
