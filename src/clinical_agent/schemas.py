"""Pydantic schemas cho Clinical Documentation Agent."""

from typing import Literal
from pydantic import BaseModel


class TranscriptSegment(BaseModel):
    """Một lượt thoại trong transcript."""

    turn_id: str
    speaker: Literal["patient", "doctor"]
    text: str


class Transcript(BaseModel):
    """Toàn bộ transcript của một encounter."""

    encounter_id: str
    language: str
    segments: list[TranscriptSegment]


class ClinicalFact(BaseModel):
    """Một dữ kiện lâm sàng được trích xuất từ transcript."""

    fact_id: str
    category: Literal[
        "chief_complaint",
        "symptom",
        "duration",
        "medication",
        "allergy",
        "vital_sign",
        "physical_exam",
        "assessment",
        "plan",
        "other",
    ]
    text: str
    source_turn_ids: list[str]


class ClinicalFactsOutput(BaseModel):
    """Tập hợp các clinical facts được trích xuất."""

    facts: list[ClinicalFact]


class SOAPSectionItem(BaseModel):
    """Một mục trong một section của SOAP note."""

    text: str
    fact_ids: list[str]


class SOAPOutput(BaseModel):
    """SOAP note hoàn chỉnh."""

    subjective: list[SOAPSectionItem]
    objective: list[SOAPSectionItem]
    assessment: list[SOAPSectionItem]
    plan: list[SOAPSectionItem]
    disclaimer: str


# ---------------------------------------------------------------------------
# Grounding validation — Python thuần, không phải Pydantic validator
# ---------------------------------------------------------------------------

def validate_fact_references(
    facts_output: ClinicalFactsOutput,
    transcript: Transcript,
) -> None:
    """Kiểm tra mọi source_turn_id trong facts tồn tại trong transcript.

    Raises:
        ValueError: Nếu có turn_id không tồn tại hoặc assessment/plan
                    trỏ tới patient turn.
    """
    valid_turn_ids = {seg.turn_id for seg in transcript.segments}
    doctor_turn_ids = {
        seg.turn_id for seg in transcript.segments if seg.speaker == "doctor"
    }

    for fact in facts_output.facts:
        for tid in fact.source_turn_ids:
            if tid not in valid_turn_ids:
                raise ValueError(
                    f"Fact '{fact.fact_id}' tham chiếu turn_id '{tid}' "
                    f"không tồn tại trong transcript."
                )
        if fact.category in ("assessment", "plan"):
            for tid in fact.source_turn_ids:
                if tid not in doctor_turn_ids:
                    raise ValueError(
                        f"Fact '{fact.fact_id}' (category='{fact.category}') "
                        f"trỏ tới turn '{tid}' không phải của bác sĩ."
                    )


def validate_soap_references(
    soap: SOAPOutput,
    facts_output: ClinicalFactsOutput,
) -> None:
    """Kiểm tra mọi fact_id trong SOAP tồn tại trong clinical facts.

    Raises:
        ValueError: Nếu fact_id không tồn tại hoặc assessment/plan
                    tham chiếu sai category.
    """
    fact_by_id: dict[str, ClinicalFact] = {
        f.fact_id: f for f in facts_output.facts
    }

    def _check_items(
        items: list[SOAPSectionItem],
        allowed_categories: list[str] | None,
        section_name: str,
    ) -> None:
        for item in items:
            for fid in item.fact_ids:
                if fid not in fact_by_id:
                    raise ValueError(
                        f"SOAP section '{section_name}' tham chiếu "
                        f"fact_id '{fid}' không tồn tại."
                    )
                if allowed_categories and (
                    fact_by_id[fid].category not in allowed_categories
                ):
                    raise ValueError(
                        f"SOAP section '{section_name}' tham chiếu fact "
                        f"'{fid}' có category '{fact_by_id[fid].category}' "
                        f"không hợp lệ cho section này."
                    )

    _check_items(soap.assessment, ["assessment"], "assessment")
    _check_items(soap.plan, ["plan"], "plan")
    _check_items(soap.subjective, None, "subjective")
    _check_items(soap.objective, None, "objective")
