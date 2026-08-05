"""Rule-based completeness validation module (Milestone 3)."""

from clinical_agent.schemas import (
    ClinicalFactsOutput,
    CompletenessTemplate,
    MissingField,
    MissingFieldsOutput,
    Transcript,
)


def detect_missing_fields(
    facts_output: ClinicalFactsOutput,
    transcript: Transcript,
    template: CompletenessTemplate,
) -> MissingFieldsOutput:
    """Kiểm tra độ đầy đủ của facts đối chiếu với completeness template.

    Logic hoàn toàn deterministic bằng Python rules, không gọi LLM.
    """
    segment_by_id = {seg.turn_id: seg for seg in transcript.segments}
    missing_list: list[MissingField] = []

    for rule in template.rules:
        matching_facts = [
            f
            for f in facts_output.facts
            if f.category in rule.satisfied_by_categories
        ]

        if rule.required_source == "doctor":
            doctor_matching_facts = []
            for fact in matching_facts:
                is_doctor = True
                for ev in fact.evidence:
                    seg = segment_by_id.get(ev.turn_id)
                    if seg is None or seg.speaker != "doctor":
                        is_doctor = False
                        break
                if is_doctor:
                    doctor_matching_facts.append(fact)
            matching_facts = doctor_matching_facts

        if not matching_facts:
            reason = (
                f"Chưa có thông tin cho field '{rule.field}' "
                f"(categories={rule.satisfied_by_categories}, required_source='{rule.required_source}')."
            )
            missing_list.append(
                MissingField(
                    field=rule.field,
                    severity=rule.severity,
                    required_source=rule.required_source,
                    reason=reason,
                    question_hint=rule.question_hint,
                )
            )

    has_blocking = any(m.severity == "blocking" for m in missing_list)
    return MissingFieldsOutput(
        missing_fields=missing_list,
        has_blocking_missing_fields=has_blocking,
    )
