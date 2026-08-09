"""Pydantic schemas và grounding validation cho Clinical Documentation Agent (Milestone 3.1)."""

from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator


class BaseModelWithStrip(BaseModel):
    """Base model tự động strip khoảng trắng đầu cuối cho tất cả chuỗi."""

    model_config = ConfigDict(str_strip_whitespace=True)


class TranscriptSegment(BaseModelWithStrip):
    """Một lượt thoại trong transcript."""

    turn_id: str = Field(min_length=1)
    speaker: Literal["patient", "doctor"]
    text: str = Field(min_length=1)


class Transcript(BaseModelWithStrip):
    """Toàn bộ transcript của một encounter tiếng Việt."""

    encounter_id: str = Field(min_length=1)
    language: Literal["vi"] = "vi"
    segments: list[TranscriptSegment] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_unique_turn_ids(self) -> "Transcript":
        turn_ids = [seg.turn_id for seg in self.segments]
        if len(turn_ids) != len(set(turn_ids)):
            raise ValueError("Duplicate turn_id found in transcript segments.")
        return self


class CandidateEvidence(BaseModelWithStrip):
    """Đoạn bằng chứng trực tiếp do LLM đề xuất (chờ Python resolve span)."""

    turn_id: str = Field(min_length=1)
    quote: str = Field(min_length=1)
    occurrence: int = Field(default=1, ge=1)


FactCategory = Literal[
    "chief_complaint",
    "symptom",
    "duration",
    "past_medical_history",
    "medication",
    "allergy",
    "social_history",
    "vital_sign",
    "physical_exam",
    "assessment",
    "investigation",
    "plan",
    "other",
]

AssessmentType = Literal[
    "confirmed_diagnosis",
    "working_diagnosis",
    "differential",
    "undifferentiated",
]


class CandidateClinicalFact(BaseModelWithStrip):
    """Fact lâm sàng do LLM sinh (candidate) trước khi Python resolve grounding."""

    fact_id: str = Field(min_length=1)
    category: FactCategory
    concept: str = Field(min_length=1)
    text: str = Field(min_length=1)
    assertion: Literal[
        "present",
        "negated",
        "uncertain",
        "unknown",
    ]
    temporality: Literal[
        "current",
        "past",
        "resolved",
        "planned",
        "unknown",
    ]
    evidence: list[CandidateEvidence] = Field(min_length=1)
    assessment_type: AssessmentType | None = None


class CandidateFactsLLMOutput(BaseModelWithStrip):
    """Dữ liệu thô do LLM trích xuất."""

    facts: list[CandidateClinicalFact] = Field(default_factory=list)


class FactEvidence(BaseModelWithStrip):
    """Đoạn bằng chứng trực tiếp đã được Python resolve chính xác vị trí span."""

    turn_id: str = Field(min_length=1)
    quote: str = Field(min_length=1)
    start_in_turn: int = Field(ge=0)
    end_in_turn: int = Field(ge=0)

    @model_validator(mode="after")
    def validate_span_order(self) -> "FactEvidence":
        if self.start_in_turn >= self.end_in_turn:
            raise ValueError(
                f"Invalid span: start_in_turn ({self.start_in_turn}) must be strictly less than end_in_turn ({self.end_in_turn})."
            )
        return self


class ClinicalFact(BaseModelWithStrip):
    """Một dữ kiện lâm sàng có ngữ nghĩa và bằng chứng nguồn đã resolve."""

    fact_id: str = Field(min_length=1)
    category: FactCategory
    concept: str = Field(min_length=1)
    text: str = Field(min_length=1)
    assertion: Literal[
        "present",
        "negated",
        "uncertain",
        "unknown",
    ]
    temporality: Literal[
        "current",
        "past",
        "resolved",
        "planned",
        "unknown",
    ]
    evidence: list[FactEvidence] = Field(min_length=1)
    assessment_type: AssessmentType | None = None

    @model_validator(mode="after")
    def validate_assessment_type(self) -> "ClinicalFact":
        if self.category == "assessment":
            if self.assessment_type is None:
                raise ValueError("Fact category 'assessment' requires an assessment_type.")
        else:
            if self.assessment_type is not None:
                raise ValueError("Non-assessment fact category must have assessment_type=None.")
        return self


class ExtractionIssue(BaseModelWithStrip):
    """Chi tiết lỗi trích xuất hoặc grounding."""

    fact_id: str | None = None
    turn_id: str | None = None
    raw_quote: str | None = None
    issue_type: Literal[
        "quote_not_found",
        "normalized_quote_recovered",
        "invalid_turn_id",
        "occurrence_out_of_range",
        "speaker_mismatch",
        "missing_assessment_type",
        "no_valid_evidence",
        "llm_error",
        "structured_output_error",
    ]
    severity: Literal["warning", "critical"]
    message: str = Field(min_length=1)


class ClinicalFactsOutput(BaseModelWithStrip):
    """Tập hợp các clinical facts hoàn chỉnh đã qua Python grounding resolution."""

    facts: list[ClinicalFact] = Field(default_factory=list)
    status: Literal["success", "degraded", "failed"] = "success"
    issues: list[ExtractionIssue] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_unique_fact_ids(self) -> "ClinicalFactsOutput":
        fact_ids = [f.fact_id for f in self.facts]
        if len(fact_ids) != len(set(fact_ids)):
            raise ValueError("Duplicate fact_id found in clinical facts.")
        return self


class SOAPSectionItem(BaseModelWithStrip):
    """Một mục trong một section của SOAP note."""

    text: str = Field(min_length=1)
    fact_ids: list[str] = Field(min_length=1)


class SOAPOutput(BaseModelWithStrip):
    """SOAP note hoàn chỉnh."""

    subjective: list[SOAPSectionItem]
    objective: list[SOAPSectionItem]
    assessment: list[SOAPSectionItem]
    plan: list[SOAPSectionItem]
    disclaimer: str = Field(min_length=1)


# ---------------------------------------------------------------------------
# Grounding Resolver — Python thuần tự tính span và canonicalize quote
# ---------------------------------------------------------------------------

import re
import unicodedata


def _normalize_for_match(text: str) -> str:
    return " ".join(text.casefold().split())


def _find_quote_in_segment(
    raw_quote: str,
    occurrence: int,
    text: str,
) -> tuple[int, int, str, bool] | str:
    """Tìm vị trí quote trong text theo occurrence.

    Returns:
        (start, end, canonical_quote, is_recovered_by_norm) hoặc "occurrence_out_of_range" / "quote_not_found".
    """
    if not raw_quote or not text:
        return "quote_not_found"

    # Fast path cho occurrence=1 exact match
    if occurrence == 1:
        idx = text.find(raw_quote)
        if idx != -1:
            end = idx + len(raw_quote)
            canonical_quote = text[idx:end]
            return (idx, end, canonical_quote, False)

    # 1. General exact match search
    pattern = re.escape(raw_quote)
    exact_matches = [m.start() for m in re.finditer(pattern, text)]
    if exact_matches:
        if occurrence <= len(exact_matches):
            start = exact_matches[occurrence - 1]
            end = start + len(raw_quote)
            canonical_quote = text[start:end]
            assert text[start:end] == canonical_quote
            return (start, end, canonical_quote, False)
        else:
            return "occurrence_out_of_range"

    # 2. Tolerant match (whitespace / casefold)
    norm_chars = []
    orig_indices = []
    for idx, char in enumerate(text):
        if not char.isspace():
            norm_chars.append(char.casefold())
            orig_indices.append(idx)
        else:
            if norm_chars and norm_chars[-1] != " ":
                norm_chars.append(" ")
                orig_indices.append(idx)

    norm_text = "".join(norm_chars)
    norm_quote = " ".join(raw_quote.casefold().split())
    if not norm_quote:
        return "quote_not_found"

    norm_pattern = re.escape(norm_quote)
    norm_matches = [m.start() for m in re.finditer(norm_pattern, norm_text)]
    if norm_matches:
        if occurrence <= len(norm_matches):
            n_start = norm_matches[occurrence - 1]
            n_end = min(n_start + len(norm_quote), len(orig_indices))
            orig_start = orig_indices[n_start]
            orig_end = orig_indices[n_end - 1] + 1
            canonical_quote = text[orig_start:orig_end]
            assert text[orig_start:orig_end] == canonical_quote
            return (orig_start, orig_end, canonical_quote, True)
        else:
            return "occurrence_out_of_range"

    return "quote_not_found"


def resolve_and_ground_clinical_facts(
    candidate_output: CandidateFactsLLMOutput | None,
    transcript: Transcript,
    llm_error_message: str | None = None,
) -> ClinicalFactsOutput:
    """Tự động giải quyết grounding, tính toán span và đánh giá trạng thái output."""
    issues: list[ExtractionIssue] = []

    if candidate_output is None:
        issues.append(
            ExtractionIssue(
                issue_type="structured_output_error" if not llm_error_message else "llm_error",
                severity="critical",
                message=llm_error_message or "Không thể parse candidate facts từ LLM.",
            )
        )
        return ClinicalFactsOutput(facts=[], status="failed", issues=issues)

    segment_by_id = {seg.turn_id: seg for seg in transcript.segments}
    resolved_facts: list[ClinicalFact] = []

    total_candidates = len(candidate_output.facts)
    groundable_candidates_generated = 0
    critical_generated = {
        "assessment": 0,
        "plan": 0,
    }
    critical_resolved = {
        "assessment": 0,
        "plan": 0,
    }

    for candidate in candidate_output.facts:
        ass_type = candidate.assessment_type
        if candidate.category == "assessment" and ass_type is None:
            issues.append(
                ExtractionIssue(
                    fact_id=candidate.fact_id,
                    issue_type="missing_assessment_type",
                    severity="critical",
                    message=f"Candidate fact '{candidate.fact_id}' (category='assessment') thiếu assessment_type.",
                )
            )
            continue
        elif candidate.category != "assessment":
            ass_type = None

        groundable_candidates_generated += 1
        is_critical_category = candidate.category in ("assessment", "plan")
        if is_critical_category:
            critical_generated[candidate.category] += 1

        valid_evidences: list[FactEvidence] = []

        for cand_ev in candidate.evidence:
            segment = segment_by_id.get(cand_ev.turn_id)
            if segment is None:
                issues.append(
                    ExtractionIssue(
                        fact_id=candidate.fact_id,
                        turn_id=cand_ev.turn_id,
                        raw_quote=cand_ev.quote,
                        issue_type="invalid_turn_id",
                        severity="warning",
                        message=f"Turn ID '{cand_ev.turn_id}' không tồn tại trong transcript.",
                    )
                )
                continue

            if candidate.category in ("assessment", "investigation", "plan") and segment.speaker != "doctor":
                issues.append(
                    ExtractionIssue(
                        fact_id=candidate.fact_id,
                        turn_id=cand_ev.turn_id,
                        raw_quote=cand_ev.quote,
                        issue_type="speaker_mismatch",
                        severity="warning",
                        message=f"Fact category '{candidate.category}' trỏ tới turn người bệnh '{cand_ev.turn_id}'.",
                    )
                )
                continue

            match_res = _find_quote_in_segment(cand_ev.quote, cand_ev.occurrence, segment.text)
            if isinstance(match_res, tuple):
                start, end, canonical_quote, recovered = match_res
                valid_evidences.append(
                    FactEvidence(
                        turn_id=cand_ev.turn_id,
                        quote=canonical_quote,
                        start_in_turn=start,
                        end_in_turn=end,
                    )
                )
                if recovered:
                    issues.append(
                        ExtractionIssue(
                            fact_id=candidate.fact_id,
                            turn_id=cand_ev.turn_id,
                            raw_quote=cand_ev.quote,
                            issue_type="normalized_quote_recovered",
                            severity="warning",
                            message=f"Tolerant match đã khôi phục quote '{cand_ev.quote}' thành '{canonical_quote}'.",
                        )
                    )
            elif match_res == "occurrence_out_of_range":
                issues.append(
                    ExtractionIssue(
                        fact_id=candidate.fact_id,
                        turn_id=cand_ev.turn_id,
                        raw_quote=cand_ev.quote,
                        issue_type="occurrence_out_of_range",
                        severity="warning",
                        message=f"Occurrence {cand_ev.occurrence} vượt quá số lần xuất hiện của quote '{cand_ev.quote}' trong turn '{cand_ev.turn_id}'.",
                    )
                )
            else:
                issues.append(
                    ExtractionIssue(
                        fact_id=candidate.fact_id,
                        turn_id=cand_ev.turn_id,
                        raw_quote=cand_ev.quote,
                        issue_type="quote_not_found",
                        severity="warning",
                        message=f"Quote '{cand_ev.quote}' không tìm thấy trong turn '{cand_ev.turn_id}'.",
                    )
                )

        if valid_evidences:
            resolved_fact = ClinicalFact(
                fact_id=candidate.fact_id,
                category=candidate.category,
                concept=candidate.concept,
                text=candidate.text,
                assertion=candidate.assertion,
                temporality=candidate.temporality,
                evidence=valid_evidences,
                assessment_type=ass_type,
            )
            resolved_facts.append(resolved_fact)
            if is_critical_category:
                critical_resolved[candidate.category] += 1
        else:
            issues.append(
                ExtractionIssue(
                    fact_id=candidate.fact_id,
                    issue_type="no_valid_evidence",
                    severity="critical" if is_critical_category else "warning",
                    message=f"Fact '{candidate.fact_id}' bị loại bỏ hoàn toàn do không có bằng chứng hợp lệ.",
                )
            )

    # Đánh giá status
    if any(
        critical_generated[category] > 0 and critical_resolved[category] == 0
        for category in critical_generated
    ):
        status = "failed"
    elif groundable_candidates_generated > 0 and len(resolved_facts) == 0:
        status = "failed"
    elif issues:
        status = "degraded"
    else:
        status = "success"

    return ClinicalFactsOutput(facts=resolved_facts, status=status, issues=issues)


def validate_fact_references(
    facts_output: ClinicalFactsOutput,
    transcript: Transcript,
) -> None:
    """Hàm legacy backward-compatibility cho unit tests cũ."""
    if facts_output.status == "failed":
        raise ValueError("ClinicalFactsOutput có trạng thái failed.")
    segment_by_id = {seg.turn_id: seg for seg in transcript.segments}
    for fact in facts_output.facts:
        for ev in fact.evidence:
            segment = segment_by_id.get(ev.turn_id)
            if segment is None:
                raise ValueError(
                    f"Fact '{fact.fact_id}' tham chiếu turn_id '{ev.turn_id}' "
                    f"không tồn tại trong transcript."
                )

            if not (0 <= ev.start_in_turn < ev.end_in_turn <= len(segment.text)):
                raise ValueError(
                    f"Fact '{fact.fact_id}' evidence span [{ev.start_in_turn}:{ev.end_in_turn}] "
                    f"nằm ngoài phạm vi của turn '{ev.turn_id}' (độ dài {len(segment.text)})."
                )

            if segment.text[ev.start_in_turn:ev.end_in_turn] != ev.quote:
                raise ValueError(
                    f"Fact '{fact.fact_id}' evidence span [{ev.start_in_turn}:{ev.end_in_turn}] "
                    f"nội dung '{segment.text[ev.start_in_turn:ev.end_in_turn]}' không khớp với quote '{ev.quote}'."
                )

            if fact.category in ("assessment", "investigation", "plan") and segment.speaker != "doctor":
                raise ValueError(
                    f"Fact '{fact.fact_id}' (category='{fact.category}') "
                    f"trỏ tới turn '{ev.turn_id}' không phải của bác sĩ."
                )


SECTION_CATEGORIES = {
    "subjective": {
        "chief_complaint",
        "symptom",
        "duration",
        "past_medical_history",
        "medication",
        "allergy",
        "social_history",
        "other",
    },
    "objective": {
        "vital_sign",
        "physical_exam",
    },
    "assessment": {"assessment"},
    "plan": {"investigation", "plan"},
}


def validate_soap_references(
    soap: SOAPOutput,
    facts_output: ClinicalFactsOutput,
) -> None:
    """Kiểm tra mọi fact_id trong SOAP tồn tại và khớp section category.

    Raises:
        ValueError: Nếu fact_id không tồn tại, trùng lặp trong item, hoặc
                    tham chiếu sai category cho section.
    """
    fact_by_id: dict[str, ClinicalFact] = {
        f.fact_id: f for f in facts_output.facts
    }

    sections = [
        ("subjective", soap.subjective),
        ("objective", soap.objective),
        ("assessment", soap.assessment),
        ("plan", soap.plan),
    ]

    for section_name, items in sections:
        allowed_categories = SECTION_CATEGORIES[section_name]
        for item in items:
            if len(item.fact_ids) != len(set(item.fact_ids)):
                raise ValueError(
                    f"SOAP section '{section_name}' item chứa duplicate fact_id."
                )
            for fid in item.fact_ids:
                if fid not in fact_by_id:
                    raise ValueError(
                        f"SOAP section '{section_name}' tham chiếu "
                        f"fact_id '{fid}' không tồn tại."
                    )
                if fact_by_id[fid].category not in allowed_categories:
                    raise ValueError(
                        f"SOAP section '{section_name}' tham chiếu fact "
                        f"'{fid}' có category '{fact_by_id[fid].category}' "
                        f"không hợp lệ cho section này."
                    )


# ---------------------------------------------------------------------------
# Milestone 3.1 Schemas: Completeness, Clarification, ICD Eligibility & ICD Suggestions
# ---------------------------------------------------------------------------

class CompletenessRule(BaseModelWithStrip):
    field: str = Field(min_length=1)
    satisfied_by_categories: list[str] = Field(min_length=1)
    severity: Literal["blocking", "warning"]
    required_source: Literal["any", "doctor"] = "any"
    question_hint: str = Field(min_length=1)

    @model_validator(mode="after")
    def validate_categories(self) -> "CompletenessRule":
        allowed = {
            "chief_complaint",
            "symptom",
            "duration",
            "past_medical_history",
            "medication",
            "allergy",
            "social_history",
            "vital_sign",
            "physical_exam",
            "assessment",
            "investigation",
            "plan",
            "other",
        }
        if len(self.satisfied_by_categories) != len(set(self.satisfied_by_categories)):
            raise ValueError("Duplicate category in satisfied_by_categories.")
        for cat in self.satisfied_by_categories:
            if cat not in allowed:
                raise ValueError(f"Invalid category '{cat}' in satisfied_by_categories.")
        return self


class CompletenessTemplate(BaseModelWithStrip):
    template_id: str = Field(min_length=1)
    encounter_type: str = Field(min_length=1)
    description: str = Field(min_length=1)
    rules: list[CompletenessRule] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_unique_fields(self) -> "CompletenessTemplate":
        fields = [r.field for r in self.rules]
        if len(fields) != len(set(fields)):
            raise ValueError("Duplicate field in completeness rules.")
        return self


class MissingField(BaseModelWithStrip):
    field: str = Field(min_length=1)
    severity: Literal["blocking", "warning"]
    required_source: Literal["any", "doctor"] = "any"
    reason: str = Field(min_length=1)
    question_hint: str = Field(min_length=1)


class MissingFieldsOutput(BaseModelWithStrip):
    missing_fields: list[MissingField]
    has_blocking_missing_fields: bool

    @model_validator(mode="after")
    def validate_blocking_flag(self) -> "MissingFieldsOutput":
        expected = any(f.severity == "blocking" for f in self.missing_fields)
        if self.has_blocking_missing_fields != expected:
            raise ValueError(
                f"has_blocking_missing_fields ({self.has_blocking_missing_fields}) "
                f"does not match missing_fields severities ({expected})."
            )
        return self


class ClarificationQuestion(BaseModelWithStrip):
    field: str = Field(min_length=1)
    question: str = Field(min_length=1)


class ClarificationQuestionsOutput(BaseModelWithStrip):
    questions: list[ClarificationQuestion] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_unique_fields(self) -> "ClarificationQuestionsOutput":
        fields = [q.field for q in self.questions]
        if len(fields) != len(set(fields)):
            raise ValueError("Duplicate field in clarification questions.")
        return self


class MockClarificationAnswer(BaseModelWithStrip):
    field: str = Field(min_length=1)
    answer: str = Field(min_length=1)


class MockClarificationAnswers(BaseModelWithStrip):
    encounter_id: str = Field(min_length=1)
    answers: list[MockClarificationAnswer]

    @model_validator(mode="after")
    def validate_unique_fields(self) -> "MockClarificationAnswers":
        fields = [a.field for a in self.answers]
        if len(fields) != len(set(fields)):
            raise ValueError("Duplicate field in mock clarification answers.")
        return self


class AssessmentICDEligibility(BaseModelWithStrip):
    assessment_fact_id: str = Field(min_length=1)
    assessment_type: AssessmentType
    eligible: bool
    reason: str = Field(min_length=1)
    warning: str | None = None


class ICDEligibilityOutput(BaseModelWithStrip):
    status: Literal[
        "eligible",
        "no_assessment",
        "not_codable",
    ]
    assessments: list[AssessmentICDEligibility] = Field(default_factory=list)


class ICDCandidate(BaseModelWithStrip):
    record_id: str = Field(min_length=1)
    code: str = Field(min_length=1)
    code_normalized: str = Field(min_length=1)
    name_vi: str = Field(min_length=1)
    name_en: str = Field(default="")
    record_type: Literal["three_character_group", "detailed_code"]
    level: int = Field(ge=1)
    parent_code: str | None = None

    score: float = Field(ge=0.0, le=1.0)
    matched_field: str = Field(min_length=1)
    matched_text: str | None = None

    coding_warnings: list[str] = Field(default_factory=list)
    requires_doctor_confirmation: Literal[True] = True
    safety_flags: dict[str, bool] = Field(default_factory=dict)


class AssessmentICDSuggestion(BaseModelWithStrip):
    assessment_fact_id: str = Field(min_length=1)
    assessment_text: str = Field(min_length=1)
    assessment_type: str = Field(min_length=1)

    status: Literal[
        "matched",
        "no_confident_match",
        "insufficient_specificity",
        "not_codable",
    ]
    candidates: list[ICDCandidate] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_candidates_and_status(self) -> "AssessmentICDSuggestion":
        if self.status == "matched" and len(self.candidates) == 0:
            raise ValueError("Status 'matched' requires at least one candidate.")
        if self.status in ("no_confident_match", "not_codable") and len(self.candidates) > 0:
            raise ValueError(f"Status '{self.status}' must not contain candidates.")
        codes = [c.code for c in self.candidates]
        if len(codes) != len(set(codes)):
            raise ValueError("Duplicate ICD candidate codes in suggestion.")
        return self


ICD_DISCLAIMER = (
    "Danh mục ICD được sử dụng để tìm kiếm ứng viên mã. "
    "Kết quả chỉ là gợi ý kỹ thuật trong môi trường demo và phải được bác sĩ hoặc nhân viên mã hóa có thẩm quyền kiểm tra trước khi sử dụng."
)


class ICDSuggestionsOutput(BaseModelWithStrip):
    status: Literal[
        "matched",
        "no_assessment",
        "not_codable",
        "insufficient_specificity",
        "no_confident_match",
    ]
    suggestions: list[AssessmentICDSuggestion] = Field(default_factory=list)
    catalog_id: str = Field(default="ICD-10-VI")
    catalog_record_count: int = Field(default=0)
    disclaimer: str = Field(default=ICD_DISCLAIMER, min_length=1)

    @model_validator(mode="after")
    def validate_status_rules(self) -> "ICDSuggestionsOutput":
        if self.status in ("no_assessment", "not_codable") and len(self.suggestions) > 0:
            if any(s.candidates for s in self.suggestions):
                raise ValueError(f"Status '{self.status}' must not contain candidates in suggestions.")
        return self
