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


class FactEvidence(BaseModelWithStrip):
    """Đoạn bằng chứng trực tiếp hỗ trợ một clinical fact."""

    turn_id: str = Field(min_length=1)
    quote: str = Field(min_length=1)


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


class ClinicalFact(BaseModelWithStrip):
    """Một dữ kiện lâm sàng có ngữ nghĩa và bằng chứng nguồn."""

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


class ClinicalFactsOutput(BaseModelWithStrip):
    """Tập hợp các clinical facts được trích xuất."""

    facts: list[ClinicalFact]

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
# Grounding validation — Python thuần, không phải Pydantic validator
# ---------------------------------------------------------------------------

def _normalize_for_match(text: str) -> str:
    return " ".join(text.casefold().split())


def validate_fact_references(
    facts_output: ClinicalFactsOutput,
    transcript: Transcript,
) -> None:
    """Kiểm tra mọi evidence in facts hợp lệ và khớp với transcript.

    Raises:
        ValueError: Nếu turn_id không tồn tại, quote không trùng khớp,
                    hoặc assessment/investigation/plan trỏ tới turn của bệnh nhân.
    """
    segment_by_id = {seg.turn_id: seg for seg in transcript.segments}

    for fact in facts_output.facts:
        for ev in fact.evidence:
            segment = segment_by_id.get(ev.turn_id)
            if segment is None:
                raise ValueError(
                    f"Fact '{fact.fact_id}' tham chiếu turn_id '{ev.turn_id}' "
                    f"không tồn tại trong transcript."
                )

            normalized_quote = _normalize_for_match(ev.quote)
            normalized_text = _normalize_for_match(segment.text)
            if normalized_quote not in normalized_text:
                raise ValueError(
                    f"Fact '{fact.fact_id}' evidence quote '{ev.quote}' "
                    f"không xuất hiện trong turn '{ev.turn_id}' text."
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
