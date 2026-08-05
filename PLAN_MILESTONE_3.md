# PLAN.md — Clinical Documentation Agent: Milestone 3

> **Dành cho:** Coding agent thực thi trực tiếp trên repository `sidequest` hiện tại  
> **Môi trường:** Conda `p184-ai1` · Python 3.11  
> **Baseline:** Milestone 2 đã hoàn thành `Transcript → Enriched Clinical Facts → Grounded SOAP`, có evidence quote, assertion, temporality, multi-case evaluation và các lỗi tồn đọng đã được đóng.  
> **Mục tiêu Milestone 3:** Bổ sung kiểm tra độ đầy đủ của hồ sơ, một vòng clarification bằng dữ liệu bác sĩ giả lập, và gợi ý ICD từ catalog mock mà vẫn giữ code dễ đọc.  
> **Nguyên tắc tối thượng:** Không tự bịa phần thiếu · không tự chẩn đoán · không tự tạo mã ICD · mọi quyết định blocking dùng rule Python · bác sĩ vẫn là người xác nhận cuối cùng.

---

## 0. Bối cảnh hiện tại

Repository hiện đã có luồng:

```text
START
  ↓
extract_clinical_facts
  ↓
generate_soap
  ↓
END
```

Clinical facts hiện đã có:

```text
fact_id
category
concept
text
assertion
temporality
evidence[{turn_id, quote}]
```

Các đặc tính đúng phải giữ nguyên:

1. Transcript được validate bằng Pydantic trước khi graph chạy.
2. `extract_clinical_facts` gọi LLM và trả structured output.
3. Evidence quote được kiểm tra deterministic với transcript.
4. Assessment và Plan facts chỉ được lấy từ doctor turns.
5. `generate_soap` chỉ đọc clinical facts, không đọc transcript.
6. SOAP items tham chiếu facts bằng `fact_ids`.
7. SOAP section-category mapping được kiểm tra bằng Python.
8. OpenAI/OpenRouter tiếp tục dùng `create_llm()` hiện tại.
9. Tests không gọi API thật.
10. Evaluation hiện đã phát hiện và report cả expected facts lẫn unexpected facts.

Milestone 3 là **nâng cấp repository hiện có**, không scaffold lại từ đầu và không thay thế kiến trúc Milestone 2.

---

## 1. Kết quả cần đạt

Luồng sau Milestone 3:

```text
Transcript JSON
      ↓
LLM 1: extract enriched clinical facts
      ↓
Python: validate evidence và source rules
      ↓
Python: detect missing fields từ completeness template
      ↓
      ├── Không thiếu blocking
      │       ↓
      │   LLM: generate SOAP
      │       ↓
      │   Python: retrieve mock ICD candidates từ doctor Assessment
      │       ↓
      │      END
      │
      └── Có missing field blocking
              ↓
          LLM 2: generate clarification questions
              ↓
          Có mock doctor answers?
              ├── Có
              │    ↓
              │ Append doctor turns vào transcript
              │    ↓
              │ Chạy extraction lại đúng một vòng
              │    ↓
              │ Detect missing fields lại
              │
              └── Không / vẫn thiếu sau giới hạn
                   ↓
               Finish incomplete
                   ↓
                  END
```

Graph mục tiêu:

```text
START
  ↓
extract_clinical_facts
  ↓
detect_missing_fields
  ├── ready_for_soap ───────────────► generate_soap
  │                                      ↓
  │                                retrieve_icd_candidates
  │                                      ↓
  │                                     END
  │
  ├── needs_clarification ─────────► generate_clarification_questions
  │                                      ↓
  │                              route_after_questions
  │                                ├── apply_mock_clarification
  │                                │        ↓
  │                                │ extract_clinical_facts
  │                                │
  │                                └── finish_incomplete → END
  │
  └── clarification_limit_reached ─► finish_incomplete → END
```

Milestone này phải giúp người đọc hiểu được:

- Conditional edge trong LangGraph.
- Một loop có giới hạn hoạt động thế nào.
- Rule-based completeness khác LLM reasoning thế nào.
- `not mentioned` khác `negated` thế nào.
- Câu trả lời bác sĩ được đưa lại vào transcript và tái sử dụng extraction ra sao.
- Retrieval từ catalog khác việc LLM tự nhớ/tạo mã ra sao.
- Tại sao ICD chỉ được gợi ý từ Assessment có nguồn bác sĩ.

---

## 2. Scope chốt cho Milestone 3

Milestone 3 gồm đúng ba năng lực mới:

### 2.1. Clinical completeness

```text
verified/enriched facts
+ completeness template
→ missing fields
→ blocking hoặc warning
```

### 2.2. Mock clarification loop

```text
blocking missing fields
→ LLM tạo câu hỏi
→ đọc mock doctor answers
→ append doctor turns
→ extract lại
→ detect missing lại
```

### 2.3. Mock ICD suggestion

```text
doctor-sourced assessment facts
→ deterministic catalog search
→ top candidates
→ requires_doctor_confirmation=true
```

Không triển khai drug catalog trong milestone này. Case thuốc Milestone 2 vẫn được giữ để bảo đảm extraction không làm mất tên thuốc/liều, nhưng không thêm drug normalization, interaction checking hoặc medication recommendation.

---

## 3. Quy tắc thực thi bắt buộc

| # | Quy tắc |
|---|---|
| 1 | Chỉ dùng `conda run -n p184-ai1 ...`; không cài package vào global Python |
| 2 | Đọc toàn bộ code hiện tại và chạy baseline tests trước khi sửa |
| 3 | Không scaffold lại project, không đổi package layout nếu không cần |
| 4 | Giữ nguyên schema enriched facts của Milestone 2 trừ khi có thay đổi tối thiểu phục vụ scope |
| 5 | Missing-field detection phải deterministic bằng Python/config, không dùng LLM để quyết định field bắt buộc |
| 6 | LLM chỉ tạo cách diễn đạt clarification question; không tự trả lời phần thiếu |
| 7 | Mock clarification answers phải được append thành doctor transcript turns rồi chạy extraction lại |
| 8 | Loop clarification phải có giới hạn cứng; mặc định tối đa một vòng |
| 9 | `generate_soap` chỉ đọc `clinical_facts`, không đọc transcript |
| 10 | SOAP không được chạy nếu vẫn còn missing field blocking sau giới hạn |
| 11 | ICD lookup chỉ chạy từ Assessment facts có evidence nguồn bác sĩ |
| 12 | ICD candidate phải tồn tại trong catalog mock; không để LLM tự tạo code |
| 13 | ICD output luôn có `requires_doctor_confirmation=true` khi có candidates |
| 14 | Không thêm dependency mới; dùng standard library cho matching (`difflib`, `re`, `json`, `argparse`) |
| 15 | Không thêm checkpoint, `interrupt()`, database hoặc UI trong milestone này |
| 16 | Không sửa logic provider OpenAI/OpenRouter nếu không có bug |
| 17 | Không đọc, in hoặc commit `.env`; không log API keys |
| 18 | Tests phải chạy không cần internet/API key |
| 19 | Không để `TODO`, `FIXME`, placeholder hoặc silent exception |
| 20 | Không làm lỏng validation Milestone 2 để graph mới dễ chạy |
| 21 | Không triển khai chức năng ngoài scope dù thấy “hữu ích” |

---

## 4. Những phần không làm trong Milestone 3

Không triển khai:

- Candidate fact extraction node riêng.
- Semantic resolver node riêng.
- Fact reconciliation hoặc contradiction resolver tổng quát.
- LangGraph checkpoint.
- LangGraph `interrupt()` hoặc resume thật.
- Human review UI.
- Clarification nhiều vòng không giới hạn.
- Clarification từ bệnh nhân.
- Claim-level SOAP verifier.
- SOAP repair loop.
- Risk scoring.
- RAG/vector database.
- ICD API thật hoặc full ICD dataset.
- LLM reranking cho ICD.
- Tự chọn ICD code cuối cùng.
- Drug catalog/formulary.
- Drug interaction checking.
- Medication recommendation.
- ICD coding từ symptom hoặc patient self-diagnosis.
- Audio/STT.
- FastAPI/Streamlit.
- Database.
- Authentication.
- LLM-as-a-judge.

Nếu phát hiện nhu cầu cho các phần trên, chỉ ghi vào final report hoặc README roadmap; không tự triển khai.

---

## 5. Cấu trúc repository sau Milestone 3

Giữ cấu trúc hiện tại và thêm/thay đổi tối thiểu:

```text
.
├── PLAN.md
├── README.md
├── requirements.txt                       # giữ nguyên dependencies
├── conftest.py
│
├── data/
│   ├── cases/
│   │   ├── case_001_happy_path.json       # giữ các case Milestone 2
│   │   ├── ...
│   │   ├── case_007_medication_dosage.json
│   │   ├── case_008_warning_only.json
│   │   ├── case_009_clarification_incomplete.json
│   │   ├── case_010_icd_match.json
│   │   ├── case_011_no_answer_incomplete.json
│   │   └── case_012_icd_no_match.json
│   │
│   ├── clarifications/
│   │   ├── case_006_missing_assessment_plan.json
│   │   └── case_009_clarification_incomplete.json
│   │
│   ├── completeness/
│   │   └── general_outpatient_v1.json
│   │
│   ├── icd/
│   │   └── mock_icd_catalog.json
│   │
│   └── evaluation_expectations.json       # mở rộng expectation Milestone 2
│
├── outputs/
│   └── .gitkeep
│
├── src/
│   └── clinical_agent/
│       ├── __init__.py
│       ├── config.py                      # giữ nguyên nếu không có bug
│       ├── llm.py                         # giữ nguyên nếu không có bug
│       ├── schemas.py                     # thêm completeness/clarification/ICD schemas
│       ├── prompts.py                     # thêm clarification prompt
│       ├── completeness.py                # rule-based missing-field detection
│       ├── icd.py                         # deterministic mock catalog retrieval
│       ├── graph.py                       # thêm nodes, routes và loop giới hạn
│       ├── main.py                        # thêm CLI inputs cho template/catalog/answers
│       └── evaluate.py                    # mở rộng evaluation theo route mới
│
└── tests/
    ├── test_schemas.py
    ├── test_completeness.py
    ├── test_icd.py
    ├── test_graph_with_fake_llm.py
    └── test_evaluation.py
```

### Giới hạn file mới

Chỉ tạo hai module nghiệp vụ mới:

```text
completeness.py
icd.py
```

Không tạo service/repository/adapter package. Không tách thêm file nếu một function ngắn có thể nằm rõ ràng trong module trên.

---

## 6. Bước 1 — Kiểm tra baseline trước khi sửa

Chạy:

```powershell
conda env list
conda run -n p184-ai1 python --version
conda run -n p184-ai1 python -m pytest tests/ -v
```

Kiểm tra Git:

```powershell
git status --short
git branch --show-current
git log --oneline -5
```

Expected:

- Có environment `p184-ai1`.
- Python 3.11.x.
- Toàn bộ tests Milestone 2 pass.
- Working tree được hiểu rõ trước khi sửa.

Không đọc hoặc in nội dung `.env`.

Nếu baseline fail:

1. Ghi rõ test nào fail.
2. Xác định lỗi tồn tại từ trước hay do environment.
3. Không tiếp tục che lỗi bằng cách xóa/làm lỏng test.
4. Chỉ tiếp tục khi baseline đã được hiểu rõ.

Ghi kết quả baseline vào final report.

---

## 7. Bước 2 — Tạo completeness template

Tạo:

```text
data/completeness/general_outpatient_v1.json
```

Nội dung:

```json
{
  "template_id": "general_outpatient_v1",
  "encounter_type": "general_outpatient",
  "description": "Mock completeness rules for a general outpatient SOAP demo. Not for clinical use.",
  "rules": [
    {
      "field": "chief_complaint",
      "satisfied_by_categories": ["chief_complaint", "symptom"],
      "severity": "blocking",
      "required_source": "any",
      "question_hint": "Bổ sung lý do khám hoặc triệu chứng chính của bệnh nhân."
    },
    {
      "field": "assessment",
      "satisfied_by_categories": ["assessment"],
      "severity": "blocking",
      "required_source": "doctor",
      "question_hint": "Bổ sung nhận định lâm sàng do bác sĩ xác nhận."
    },
    {
      "field": "plan",
      "satisfied_by_categories": ["plan"],
      "severity": "blocking",
      "required_source": "doctor",
      "question_hint": "Bổ sung kế hoạch xử trí, theo dõi hoặc tái khám."
    },
    {
      "field": "allergy",
      "satisfied_by_categories": ["allergy"],
      "severity": "warning",
      "required_source": "any",
      "question_hint": "Xác nhận thông tin dị ứng nếu có."
    },
    {
      "field": "medication",
      "satisfied_by_categories": ["medication"],
      "severity": "warning",
      "required_source": "any",
      "question_hint": "Xác nhận thuốc đang sử dụng nếu có."
    }
  ]
}
```

### Quy tắc quan trọng

- `chief_complaint` có thể được thỏa bởi `chief_complaint` hoặc `symptom` để tránh detector quá giòn với cách phân loại của LLM.
- `assessment` và `plan` phải có nguồn bác sĩ.
- `allergy` và `medication` chỉ là warning; không chặn SOAP.
- Không hiểu “không được nhắc đến” là “không có”.
- Template là mock/demo, không tuyên bố là checklist lâm sàng chính thức.

---

## 8. Bước 3 — Mở rộng `schemas.py`

Giữ nguyên toàn bộ schema Milestone 2. Chỉ thêm các model cần thiết.

### 8.1. Type aliases

Có thể dùng `Literal` trực tiếp hoặc alias ngắn, ưu tiên dễ đọc:

```python
MissingSeverity = Literal["blocking", "warning"]
RequiredSource = Literal["any", "doctor"]
WorkflowStatus = Literal[
    "initialized",
    "facts_extracted",
    "needs_clarification",
    "clarification_questions_generated",
    "clarification_applied",
    "ready_for_soap",
    "soap_generated",
    "completed",
    "incomplete",
]
```

Không tạo Enum class nếu `Literal` đã đủ rõ.

### 8.2. Completeness models

```python
class CompletenessRule(BaseModel):
    field: str = Field(min_length=1)
    satisfied_by_categories: list[str] = Field(min_length=1)
    severity: Literal["blocking", "warning"]
    required_source: Literal["any", "doctor"] = "any"
    question_hint: str = Field(min_length=1)


class CompletenessTemplate(BaseModel):
    template_id: str = Field(min_length=1)
    encounter_type: str = Field(min_length=1)
    description: str = Field(min_length=1)
    rules: list[CompletenessRule] = Field(min_length=1)
```

Validation:

- Trim strings như schema Milestone 2.
- `field` trong một template không được trùng.
- `satisfied_by_categories` không được chứa duplicate.
- Mỗi category phải thuộc tập category đã hỗ trợ bởi `ClinicalFact`.

### 8.3. Missing field models

```python
class MissingField(BaseModel):
    field: str = Field(min_length=1)
    severity: Literal["blocking", "warning"]
    required_source: Literal["any", "doctor"]
    reason: str = Field(min_length=1)
    question_hint: str = Field(min_length=1)


class MissingFieldsOutput(BaseModel):
    missing_fields: list[MissingField]
    has_blocking_missing_fields: bool
```

Model validator phải bảo đảm:

```text
has_blocking_missing_fields == any(item.severity == "blocking" for item in missing_fields)
```

Không tự sửa giá trị không nhất quán; raise `ValueError`.

### 8.4. Clarification models

```python
class ClarificationQuestion(BaseModel):
    field: str = Field(min_length=1)
    question: str = Field(min_length=1)


class ClarificationQuestionsOutput(BaseModel):
    questions: list[ClarificationQuestion] = Field(min_length=1)
```

Validation:

- Không có duplicate `field` trong questions.
- Questions chỉ được sinh cho blocking missing fields.
- Việc đối chiếu field hợp lệ thực hiện bằng function trong graph/completeness module.

Mock answer file schema:

```python
class MockClarificationAnswer(BaseModel):
    field: str = Field(min_length=1)
    answer: str = Field(min_length=1)


class MockClarificationAnswers(BaseModel):
    encounter_id: str = Field(min_length=1)
    answers: list[MockClarificationAnswer]
```

Validation:

- Không có duplicate answer field.
- `encounter_id` phải khớp transcript khi load trong `main.py`/`evaluate.py`.

### 8.5. ICD models

```python
class ICDEntry(BaseModel):
    code: str = Field(min_length=1)
    title_vi: str = Field(min_length=1)
    aliases: list[str] = Field(min_length=1)
    version: str = Field(min_length=1)
    is_mock: Literal[True] = True


class ICDCandidate(BaseModel):
    code: str
    title_vi: str
    score: float = Field(ge=0.0, le=1.0)
    matched_term: str
    version: str
    is_mock: Literal[True] = True


class AssessmentICDSuggestion(BaseModel):
    assessment_fact_id: str
    query: str
    status: Literal["matched", "no_confident_match"]
    candidates: list[ICDCandidate]
    requires_doctor_confirmation: Literal[True] = True


class ICDSuggestionsOutput(BaseModel):
    status: Literal["matched", "no_assessment", "no_confident_match"]
    suggestions: list[AssessmentICDSuggestion]
    disclaimer: str = Field(min_length=1)
```

Validation:

- `matched` phải có ít nhất một candidate.
- `no_assessment` phải có `suggestions=[]`.
- `no_confident_match` không được chứa candidate vượt threshold.
- Duplicate ICD codes trong cùng suggestion bị reject.

Disclaimer cố định:

```text
Dữ liệu ICD trong milestone này là catalog giả lập phục vụ demo. Mọi mã gợi ý phải được bác sĩ kiểm tra và xác nhận; không dùng cho mục đích lâm sàng hoặc thanh toán thực tế.
```

---

## 9. Bước 4 — Tạo `completeness.py`

Module này chỉ chứa deterministic logic, không gọi LLM.

### 9.1. Helper xác định speaker nguồn

Tạo mapping transcript:

```python
segment_by_id = {
    segment.turn_id: segment
    for segment in transcript.segments
}
```

Một fact được xem là doctor-sourced nếu tất cả evidence dùng để thỏa rule đó đều đến từ doctor turns. Với `assessment` và `plan`, validation Milestone 2 đã bảo đảm điều này; completeness vẫn kiểm tra lại theo contract rõ ràng.

### 9.2. Hàm chính

```python
def detect_missing_fields(
    facts_output: ClinicalFactsOutput,
    transcript: Transcript,
    template: CompletenessTemplate,
) -> MissingFieldsOutput:
    ...
```

Algorithm dễ đọc:

```text
for từng rule:
    lấy facts có category thuộc rule.satisfied_by_categories

    nếu required_source == doctor:
        chỉ giữ facts có evidence từ doctor

    nếu không còn fact hợp lệ:
        thêm MissingField

has_blocking = có ít nhất một missing severity=blocking
```

Reason mẫu:

```text
field=assessment:
"Không tìm thấy Assessment có nguồn từ bác sĩ."

field=allergy:
"Transcript và clinical facts chưa ghi nhận thông tin dị ứng; trạng thái này là chưa được đề cập, không phải phủ định."
```

### 9.3. Không dùng nội dung text để đoán field

Không làm:

```text
Nếu text chứa từ "đánh giá" thì coi là assessment
```

Chỉ dùng structured facts/category/evidence đã có.

### 9.4. Tests bắt buộc

- Có symptom thì chief complaint rule được thỏa.
- Không có assessment → blocking missing.
- Patient self-diagnosis category `other` không thỏa assessment.
- Doctor assessment thỏa assessment.
- Không có allergy → warning, không blocking.
- Có allergy `assertion=negated` vẫn được xem là field đã được hỏi/ghi nhận, không missing.
- Không có medication → warning.
- `has_blocking_missing_fields` đúng với danh sách output.

---

## 10. Bước 5 — Thêm clarification prompt

Trong `prompts.py`, giữ nguyên hai prompts Milestone 2 và thêm:

```python
CLARIFICATION_SYSTEM = """..."""
```

Prompt phải yêu cầu:

- Viết câu hỏi dành cho bác sĩ, bằng tiếng Việt.
- Mỗi blocking missing field tạo đúng một câu hỏi.
- Câu hỏi ngắn, trực tiếp và không dẫn dắt chẩn đoán.
- Không tự điền Assessment, Plan hoặc thông tin còn thiếu.
- Không đưa ra treatment recommendation.
- Không hỏi lại warning fields trong milestone này.
- Giữ nguyên `field` từ input.
- Chỉ trả structured output `ClarificationQuestionsOutput`.

Ví dụ:

```text
assessment
→ "Bác sĩ vui lòng bổ sung nhận định lâm sàng cho lượt khám này."

plan
→ "Bác sĩ vui lòng bổ sung kế hoạch xử trí, theo dõi hoặc tái khám."
```

Không cần prompt dài hoặc nhiều few-shot examples.

---

## 11. Bước 6 — Tạo mock clarification data

### 11.1. Case 006: clarification đầy đủ

Tạo:

```text
data/clarifications/case_006_missing_assessment_plan.json
```

```json
{
  "encounter_id": "ENC-006",
  "answers": [
    {
      "field": "assessment",
      "answer": "Đánh giá viêm họng cấp."
    },
    {
      "field": "plan",
      "answer": "Theo dõi tại nhà, uống đủ nước và tái khám nếu sốt cao hoặc khó thở."
    }
  ]
}
```

Dữ liệu phải được ghi rõ là mock/synthetic trong README.

### 11.2. Case 009: clarification không đầy đủ

Tạo transcript mới:

```text
data/cases/case_009_clarification_incomplete.json
```

Transcript có symptom/objective nhưng thiếu assessment và plan.

Tạo answer file chỉ trả lời một field:

```text
data/clarifications/case_009_clarification_incomplete.json
```

```json
{
  "encounter_id": "ENC-009",
  "answers": [
    {
      "field": "assessment",
      "answer": "Đánh giá viêm đường hô hấp trên."
    }
  ]
}
```

Expected:

```text
Sau clarification vẫn thiếu plan
→ clarification_round == 1
→ workflow_status == incomplete
→ soap_output == null
```

### 11.3. Không tự tạo answer khi file không có

Nếu không truyền `--clarifications` hoặc không có file phù hợp:

```text
questions vẫn được tạo
→ finish_incomplete
```

Không để LLM tự đóng vai bác sĩ trả lời.

---

## 12. Bước 7 — Áp dụng mock doctor answers

Trong `graph.py` hoặc một helper ngắn trong `completeness.py`, tạo function deterministic:

```python
def append_mock_doctor_answers(
    transcript: Transcript,
    answers: MockClarificationAnswers,
    blocking_fields: set[str],
    clarification_round: int,
) -> Transcript:
    ...
```

Quy tắc:

1. Chỉ append answers có `field` thuộc blocking missing fields hiện tại.
2. Mỗi answer trở thành một `TranscriptSegment` với `speaker="doctor"`.
3. Turn ID có format dễ đọc và duy nhất:

```text
DCL01
DCL02
```

4. Nếu ID đã tồn tại, tăng số cho đến khi unique.
5. Text giữ nguyên answer sau trim.
6. Không tự parse answer thành facts ở node này.
7. Sau khi append, quay lại `extract_clinical_facts` để tái sử dụng LLM extraction và evidence validation.
8. Sau apply:

```text
clinical_facts = None
missing_fields = []
has_blocking_missing_fields = False
clarification_round += 1
workflow_status = clarification_applied
```

9. Mock answers đã dùng phải được xóa/đánh dấu used để không append lần hai.

### Tại sao append transcript thay vì tự tạo facts?

- Tái sử dụng flow extraction đã hiểu.
- Facts mới vẫn có evidence quote và turn ID.
- Không cần viết parser riêng cho answer.
- Dễ thay mock answer bằng doctor input thật ở milestone sau.

---

## 13. Bước 8 — Tạo mock ICD catalog

Tạo:

```text
data/icd/mock_icd_catalog.json
```

Nội dung tối thiểu:

```json
[
  {
    "code": "MOCK-J06.9",
    "title_vi": "Nhiễm trùng đường hô hấp trên cấp, không xác định",
    "aliases": [
      "viêm đường hô hấp trên",
      "nhiễm trùng đường hô hấp trên",
      "nhiễm khuẩn hô hấp trên",
      "uri"
    ],
    "version": "mock-demo-v1",
    "is_mock": true
  },
  {
    "code": "MOCK-J02.9",
    "title_vi": "Viêm họng cấp, không xác định",
    "aliases": [
      "viêm họng cấp",
      "viêm họng",
      "đau họng do viêm"
    ],
    "version": "mock-demo-v1",
    "is_mock": true
  },
  {
    "code": "MOCK-J20.9",
    "title_vi": "Viêm phế quản cấp, không xác định",
    "aliases": [
      "viêm phế quản cấp",
      "viêm phế quản"
    ],
    "version": "mock-demo-v1",
    "is_mock": true
  },
  {
    "code": "MOCK-I10",
    "title_vi": "Tăng huyết áp nguyên phát",
    "aliases": [
      "tăng huyết áp",
      "cao huyết áp",
      "tăng huyết áp nguyên phát"
    ],
    "version": "mock-demo-v1",
    "is_mock": true
  },
  {
    "code": "MOCK-K30",
    "title_vi": "Khó tiêu chức năng",
    "aliases": [
      "khó tiêu",
      "rối loạn tiêu hóa chức năng"
    ],
    "version": "mock-demo-v1",
    "is_mock": true
  }
]
```

Lưu ý bắt buộc:

- Catalog là dữ liệu giả lập phục vụ demo.
- Không tuyên bố các title/code là nguồn chính thức cho clinical use.
- Không đưa symptom-only entry để tránh vô tình coding từ symptom.
- Không thêm hàng trăm entries.
- Không dùng catalog thuốc trong milestone này.

---

## 14. Bước 9 — Tạo `icd.py`

Module này deterministic, không gọi LLM.

### 14.1. Normalize text

Tạo helper private:

```python
def _normalize_text(text: str) -> str:
    ...
```

Yêu cầu:

- `casefold()`.
- Trim/normalize whitespace.
- Có thể bỏ dấu câu đơn giản bằng `re`.
- Không bỏ dấu tiếng Việt bằng dependency ngoài.

### 14.2. Scoring giải thích được

Dùng standard library:

```python
from difflib import SequenceMatcher
```

Scoring đề xuất:

```text
Nếu query == normalized title/alias:
    score = 1.0

Nếu query là substring của title/alias hoặc ngược lại:
    score = 0.9

Ngược lại:
    sequence_score = SequenceMatcher(...).ratio()
    token_jaccard = intersection / union
    score = 0.6 * sequence_score + 0.4 * token_jaccard
```

Không cần tối ưu học thuật; ưu tiên dễ đọc và test được.

### 14.3. Hàm retrieve một Assessment

```python
def retrieve_candidates_for_assessment(
    assessment_fact: ClinicalFact,
    catalog: list[ICDEntry],
    *,
    top_k: int = 3,
    min_score: float = 0.60,
) -> AssessmentICDSuggestion:
    ...
```

Query ưu tiên:

```text
assessment_fact.concept
```

Có thể fallback `assessment_fact.text` nếu concept rỗng, nhưng schema hiện không cho concept rỗng nên không cần logic thừa.

Output:

- Sort score giảm dần.
- Loại duplicate code.
- Chỉ giữ `score >= min_score`.
- Tối đa `top_k`.
- Nếu không có candidate → `status=no_confident_match`.
- Luôn `requires_doctor_confirmation=true`.

### 14.4. Hàm retrieve toàn bộ

```python
def retrieve_icd_suggestions(
    facts_output: ClinicalFactsOutput,
    transcript: Transcript,
    catalog: list[ICDEntry],
    *,
    top_k: int = 3,
    min_score: float = 0.60,
) -> ICDSuggestionsOutput:
    ...
```

Rules:

1. Chỉ dùng facts `category == "assessment"`.
2. Assessment phải có doctor evidence; kiểm tra lại deterministic.
3. Patient self-diagnosis category `other` không được dùng.
4. Không có assessment → `status=no_assessment`, `suggestions=[]`.
5. Có assessment nhưng tất cả đều không match → `status=no_confident_match`.
6. Có ít nhất một match → `status=matched`.
7. Không tự tạo code ngoài catalog.

### 14.5. Tests bắt buộc

- Exact alias match score 1.0.
- Substring match.
- Fuzzy match vượt threshold.
- Dưới threshold → no match.
- Sort score đúng.
- `top_k` đúng.
- Không assessment → no_assessment.
- Patient self-diagnosis không được lookup.
- Candidate code phải đến từ catalog.
- `requires_doctor_confirmation` luôn true.

---

## 15. Bước 10 — Mở rộng LangGraph state

Cập nhật `ClinicalAgentState` trong `graph.py`:

```python
class ClinicalAgentState(TypedDict):
    transcript: dict

    completeness_template: dict
    icd_catalog: list[dict]
    mock_clarification_answers: dict | None

    clinical_facts: dict | None

    missing_fields: list[dict]
    has_blocking_missing_fields: bool

    clarification_questions: list[dict]
    clarification_round: int
    max_clarification_rounds: int

    soap_output: dict | None
    icd_suggestions: dict | None

    workflow_status: str
```

### Vì sao template/catalog nằm trong state?

- Nodes không tự đọc file.
- Graph dễ test bằng dữ liệu nhỏ.
- `main.py`/`evaluate.py` chịu trách nhiệm I/O.
- State thể hiện đầy đủ workflow inputs.

Khi lưu final result, không cần ghi lại toàn bộ template/catalog. Chỉ ghi output nghiệp vụ.

### Initial state

```python
initial_state = {
    "transcript": transcript.model_dump(),
    "completeness_template": template.model_dump(),
    "icd_catalog": [entry.model_dump() for entry in catalog],
    "mock_clarification_answers": answers.model_dump() if answers else None,
    "clinical_facts": None,
    "missing_fields": [],
    "has_blocking_missing_fields": False,
    "clarification_questions": [],
    "clarification_round": 0,
    "max_clarification_rounds": 1,
    "soap_output": None,
    "icd_suggestions": None,
    "workflow_status": "initialized",
}
```

Không thêm error/event history framework.

---

## 16. Bước 11 — Cập nhật các nodes trong `graph.py`

### 16.1. `extract_clinical_facts`

Giữ logic Milestone 2. Sau khi thành công, trả thêm:

```python
{
    "clinical_facts": result.model_dump(),
    "workflow_status": "facts_extracted",
}
```

Khi node chạy lại sau clarification, nó phải thay thế toàn bộ `clinical_facts` bằng extraction từ transcript đã cập nhật; không append facts cũ.

### 16.2. `detect_missing_fields_node`

Input:

```text
state["clinical_facts"]
state["transcript"]
state["completeness_template"]
```

Flow:

```text
parse Pydantic models
→ detect_missing_fields(...)
→ return missing_fields + blocking flag + status
```

Status:

```text
blocking=true và clarification_round < max
→ needs_clarification

blocking=true và clarification_round >= max
→ incomplete

blocking=false
→ ready_for_soap
```

### 16.3. Router sau missing detection

```python
def route_after_missing_detection(state: ClinicalAgentState) -> str:
    if not state["has_blocking_missing_fields"]:
        return "generate_soap"

    if state["clarification_round"] >= state["max_clarification_rounds"]:
        return "finish_incomplete"

    return "generate_clarification_questions"
```

Router chỉ đọc state, không mutate state.

### 16.4. `generate_clarification_questions`

Input chỉ gồm blocking missing fields:

```python
blocking_fields = [
    field
    for field in state["missing_fields"]
    if field["severity"] == "blocking"
]
```

LLM call:

```python
create_llm().with_structured_output(ClarificationQuestionsOutput)
```

Validation sau LLM:

- Questions field set phải đúng bằng blocking missing field set.
- Không thiếu question.
- Không thêm question ngoài scope.
- Không duplicate field.

Return:

```python
{
    "clarification_questions": result.model_dump()["questions"],
    "workflow_status": "clarification_questions_generated",
}
```

### 16.5. Router sau questions

```python
def route_after_clarification_questions(state: ClinicalAgentState) -> str:
    answers = state.get("mock_clarification_answers")
    if answers and answers.get("answers"):
        return "apply_mock_clarification"
    return "finish_incomplete"
```

Không để node câu hỏi tự đọc file.

### 16.6. `apply_mock_clarification`

Flow:

```text
parse transcript
parse mock answers
xác định blocking fields hiện tại
append doctor turns cho answer phù hợp
clear used answers
increment round
return updated transcript + reset derived fields
```

Return tối thiểu:

```python
{
    "transcript": updated_transcript.model_dump(),
    "mock_clarification_answers": None,
    "clinical_facts": None,
    "missing_fields": [],
    "has_blocking_missing_fields": False,
    "clarification_round": state["clarification_round"] + 1,
    "soap_output": None,
    "icd_suggestions": None,
    "workflow_status": "clarification_applied",
}
```

Sau node này, edge quay lại `extract_clinical_facts`.

### 16.7. `generate_soap`

Giữ boundary Milestone 2:

```text
chỉ đọc clinical_facts
không đọc transcript
```

Node chỉ được route tới khi không có blocking missing fields.

Return thêm:

```python
{
    "soap_output": result.model_dump(),
    "workflow_status": "soap_generated",
}
```

### 16.8. `retrieve_icd_candidates`

Input:

```text
clinical_facts
transcript
icd_catalog
```

Không gọi LLM.

Flow:

```text
parse models
→ retrieve_icd_suggestions(...)
→ return icd_suggestions + completed status
```

Return:

```python
{
    "icd_suggestions": output.model_dump(),
    "workflow_status": "completed",
}
```

### 16.9. `finish_incomplete`

Không gọi LLM.

Không sinh SOAP hoặc ICD.

Return:

```python
{
    "soap_output": None,
    "icd_suggestions": None,
    "workflow_status": "incomplete",
}
```

Giữ `missing_fields` và `clarification_questions` để người dùng biết đang thiếu gì và nên hỏi gì.

---

## 17. Bước 12 — Build graph với conditional edges

Graph phải được build rõ ràng:

```python
builder = StateGraph(ClinicalAgentState)

builder.add_node("extract_clinical_facts", extract_clinical_facts)
builder.add_node("detect_missing_fields", detect_missing_fields_node)
builder.add_node("generate_clarification_questions", generate_clarification_questions)
builder.add_node("apply_mock_clarification", apply_mock_clarification)
builder.add_node("generate_soap", generate_soap)
builder.add_node("retrieve_icd_candidates", retrieve_icd_candidates)
builder.add_node("finish_incomplete", finish_incomplete)

builder.add_edge(START, "extract_clinical_facts")
builder.add_edge("extract_clinical_facts", "detect_missing_fields")

builder.add_conditional_edges(
    "detect_missing_fields",
    route_after_missing_detection,
    {
        "generate_soap": "generate_soap",
        "generate_clarification_questions": "generate_clarification_questions",
        "finish_incomplete": "finish_incomplete",
    },
)

builder.add_conditional_edges(
    "generate_clarification_questions",
    route_after_clarification_questions,
    {
        "apply_mock_clarification": "apply_mock_clarification",
        "finish_incomplete": "finish_incomplete",
    },
)

builder.add_edge("apply_mock_clarification", "extract_clinical_facts")
builder.add_edge("generate_soap", "retrieve_icd_candidates")
builder.add_edge("retrieve_icd_candidates", END)
builder.add_edge("finish_incomplete", END)

graph = builder.compile()
```

Có thể điều chỉnh nhẹ theo API LangGraph đang dùng trong repo, nhưng topology phải giữ đúng ý nghĩa trên.

Không thêm subgraph, checkpoint hoặc retry.

---

## 18. Bước 13 — Cập nhật `main.py`

Giữ arguments hiện tại và thêm:

```text
--completeness-template
--icd-catalog
--clarifications
--max-clarification-rounds
```

Command mẫu không cần clarification:

```powershell
$env:PYTHONPATH="src"
conda run -n p184-ai1 python -m clinical_agent.main `
  --input data/cases/case_010_icd_match.json `
  --output outputs/case_010_result.json `
  --completeness-template data/completeness/general_outpatient_v1.json `
  --icd-catalog data/icd/mock_icd_catalog.json
```

Command có mock clarification:

```powershell
$env:PYTHONPATH="src"
conda run -n p184-ai1 python -m clinical_agent.main `
  --input data/cases/case_006_missing_assessment_plan.json `
  --output outputs/case_006_result.json `
  --clarifications data/clarifications/case_006_missing_assessment_plan.json `
  --completeness-template data/completeness/general_outpatient_v1.json `
  --icd-catalog data/icd/mock_icd_catalog.json `
  --max-clarification-rounds 1
```

Defaults:

```text
--completeness-template data/completeness/general_outpatient_v1.json
--icd-catalog data/icd/mock_icd_catalog.json
--max-clarification-rounds 1
```

`--clarifications` là optional.

Validation ở `main.py`:

1. Input transcript parse được.
2. Template parse được.
3. Catalog parse được và không duplicate code.
4. Nếu có clarification file, `encounter_id` phải khớp transcript.
5. `max_clarification_rounds` trong milestone này chỉ chấp nhận `0` hoặc `1` để giữ scope rõ.
6. Output parent directory được tạo nếu cần.

Final output JSON chỉ gồm:

```json
{
  "transcript": {},
  "clinical_facts": {},
  "missing_fields": [],
  "has_blocking_missing_fields": false,
  "clarification_questions": [],
  "clarification_round": 1,
  "soap_output": {},
  "icd_suggestions": {},
  "workflow_status": "completed"
}
```

Không ghi `completeness_template`, toàn bộ `icd_catalog` hoặc API config vào output.

---

## 19. Bước 14 — Tạo/mở rộng test cases

Giữ bảy cases Milestone 2.

### 19.1. Reuse case 006 cho successful clarification

`case_006_missing_assessment_plan.json` + clarification file đầy đủ.

Expected:

```text
initial missing: assessment, plan
clarification questions: assessment, plan
clarification round: 1
final blocking missing: none
SOAP generated: yes
ICD lookup: matched nếu assessment phù hợp catalog
workflow_status: completed
```

### 19.2. Case 008 — Warning only

Tạo:

```text
data/cases/case_008_warning_only.json
```

Transcript có:

- chief complaint/symptom.
- doctor assessment.
- doctor plan.
- không đề cập allergy/medication.

Expected:

```text
missing allergy + medication severity warning
has_blocking_missing_fields=false
không clarification
SOAP generated
ICD lookup chạy
workflow_status=completed
```

### 19.3. Case 009 — Clarification incomplete

Đã mô tả ở Bước 6.

Expected:

```text
clarification round=1
vẫn thiếu plan blocking
SOAP null
ICD null
workflow_status=incomplete
```

### 19.4. Case 010 — Direct ICD match

Tạo transcript có doctor Assessment rõ:

```text
"Đánh giá viêm đường hô hấp trên."
```

và Plan hợp lệ.

Expected:

```text
không clarification
ICD status=matched
top candidate=MOCK-J06.9
requires_doctor_confirmation=true
```

### 19.5. Case 011 — No answer available

Transcript thiếu assessment/plan, không truyền clarification file.

Expected:

```text
questions được tạo
không append turn
SOAP null
ICD null
workflow_status=incomplete
```

### 19.6. Case 012 — ICD no confident match

Transcript có doctor Assessment không liên quan catalog mock, ví dụ một diagnosis synthetic không có alias tương ứng.

Expected:

```text
SOAP generated
ICD status=no_confident_match
không tự tạo code
workflow_status=completed
```

### 19.7. Reuse case 005 — Patient self-diagnosis

Không có doctor Assessment.

Tùy có mock answer hay không:

- Không answer → incomplete vì assessment/plan thiếu.
- Tuyệt đối không lookup ICD từ patient self-diagnosis.

---

## 20. Bước 15 — Mở rộng evaluation expectations

Giữ format expected facts Milestone 2 và thêm optional fields theo case:

```json
{
  "expected_initial_missing_fields": ["assessment", "plan"],
  "expected_final_missing_fields": [],
  "expected_warning_fields": ["allergy", "medication"],
  "expected_clarification_fields": ["assessment", "plan"],
  "expected_clarification_round": 1,
  "expected_workflow_status": "completed",
  "expected_soap_present": true,
  "expected_icd_status": "matched",
  "expected_top_icd_code": "MOCK-J06.9"
}
```

Không bắt buộc mọi case phải khai báo mọi field.

### Vấn đề initial và final missing fields

Final state chỉ lưu missing fields cuối. Để evaluator kiểm tra initial missing fields mà không thêm event framework vào production state, chọn một trong hai cách đơn giản:

**Ưu tiên cách A:** Unit test trực tiếp `detect_missing_fields()` trên facts extraction fake trước clarification.

Evaluation runner chỉ kiểm tra final route/output:

```text
expected_final_missing_fields
expected_warning_fields
expected_clarification_fields
expected_workflow_status
expected_soap_present
expected_icd_status
expected_top_icd_code
```

Không thêm history/event log chỉ để evaluation thuận tiện.

---

## 21. Bước 16 — Cập nhật `evaluate.py`

Giữ các metrics Milestone 2 và thêm route-level checks.

Command:

```powershell
$env:PYTHONPATH="src"
conda run -n p184-ai1 python -m clinical_agent.evaluate `
  --cases-dir data/cases `
  --clarifications-dir data/clarifications `
  --expectations data/evaluation_expectations.json `
  --completeness-template data/completeness/general_outpatient_v1.json `
  --icd-catalog data/icd/mock_icd_catalog.json `
  --outputs-dir outputs/cases `
  --summary outputs/evaluation_summary.json
```

### Clarification file discovery

Nếu tồn tại:

```text
data/clarifications/<case_stem>.json
```

thì load; nếu không, dùng `None`.

Không đoán file khác theo encounter ID.

### Checks mới

- `workflow_status` đúng.
- `clarification_round` đúng.
- Clarification question fields đúng.
- Final missing fields đúng.
- Warning fields đúng.
- SOAP có/không đúng kỳ vọng.
- ICD status đúng.
- Top ICD code đúng nếu được khai báo.
- Mọi ICD code trong output tồn tại trong catalog.
- `requires_doctor_confirmation=true`.
- Nếu incomplete thì `soap_output is None` và `icd_suggestions is None`.
- Patient self-diagnosis không tạo ICD suggestion.

### Summary mới

```json
{
  "total_cases": 12,
  "passed_cases": 10,
  "failed_cases": 2,
  "completed_cases": 8,
  "incomplete_cases": 4,
  "cases_using_clarification": 2,
  "icd_matched_cases": 4,
  "icd_no_match_cases": 2,
  "failures": []
}
```

Không hard-code số case; tính từ runtime.

Giữ unexpected-fact reporting đã hoàn thiện ở Milestone 2.

---

## 22. Bước 17 — Cập nhật tests

### 22.1. `test_schemas.py`

Thêm tests cho:

- Completeness template valid.
- Duplicate rule field bị reject.
- Duplicate categories trong rule bị reject.
- MissingFieldsOutput blocking flag không nhất quán bị reject.
- Duplicate clarification question field bị reject.
- Duplicate mock answer field bị reject.
- ICD catalog entry valid.
- `is_mock=false` bị reject.
- ICD matched output không có candidate bị reject.
- ICD no_assessment có suggestions bị reject.

### 22.2. `test_completeness.py`

Thêm tests đã liệt kê ở Bước 9.

### 22.3. `test_icd.py`

Thêm tests đã liệt kê ở Bước 14.

### 22.4. `test_graph_with_fake_llm.py`

Fake LLM nên hỗ trợ queue theo output schema, không chỉ dựa trên tổng call count.

Gợi ý test helper chỉ nằm trong tests:

```python
fake_outputs = {
    ClinicalFactsOutput: [facts_before, facts_after],
    ClarificationQuestionsOutput: [questions],
    SOAPOutput: [soap],
}
```

Mỗi `with_structured_output(schema)` lấy output tiếp theo trong queue của schema đó.

Tests graph bắt buộc:

1. Complete case:

```text
extract → detect → SOAP → ICD → END
```

2. Successful clarification:

```text
extract missing
→ detect
→ questions
→ apply mock answer
→ extract lại
→ detect ready
→ SOAP
→ ICD
```

3. No answer:

```text
questions generated
→ finish incomplete
→ SOAP LLM không được gọi
```

4. Incomplete after one round:

```text
apply partial answer
→ extract lại
→ vẫn blocking
→ finish incomplete
```

5. Max rounds prevents infinite loop.

6. Warning-only case không clarification.

7. ICD node không gọi LLM.

8. Patient self-diagnosis không tạo ICD candidate.

9. `generate_soap` vẫn không nhận transcript trong prompt/messages.

10. Clarification answer được append thành doctor turn có unique ID.

### 22.5. `test_evaluation.py`

Thêm tests cho:

- Completed route matching.
- Incomplete route matching.
- Expected clarification fields.
- Expected warning fields.
- ICD top code.
- Code ngoài catalog làm case fail.
- SOAP xuất hiện trong incomplete case làm case fail.
- No-match đúng không bị coi là failure nếu expectation là no-match.

Không gọi test function thủ công trong module.

---

## 23. Bước 18 — Cập nhật README

README phải giải thích theo hướng người đang học.

### 23.1. Project flow

```text
Transcript
→ Facts
→ Completeness check
→ Optional mock clarification loop
→ SOAP
→ Mock ICD candidates
```

### 23.2. Phân biệt ba loại logic

```text
LLM:
- extract facts
- viết clarification questions
- compose SOAP

Python rules:
- validate evidence
- detect missing fields
- route graph
- append mock answers
- retrieve/rank mock ICD entries

Doctor responsibility:
- cung cấp clarification
- kiểm tra SOAP
- xác nhận hoặc từ chối ICD candidate
```

### 23.3. Giải thích `not mentioned != negated`

Ví dụ:

```text
Transcript không nói về dị ứng
→ missing warning

Transcript nói "không dị ứng thuốc"
→ allergy fact assertion=negated
→ field đã được ghi nhận, không missing
```

### 23.4. Commands

Bao gồm run trực tiếp, run clarification case và batch evaluation.

### 23.5. Mock data disclaimer

Nêu rõ:

- Transcript synthetic.
- Completeness template chỉ phục vụ demo.
- ICD catalog là mock.
- Không dùng cho clinical decision, billing hoặc coding thật.

### 23.6. Current limitations

- Clarification dùng file mock, chưa pause/resume.
- Chỉ tối đa một vòng.
- Không conflict resolution.
- Không semantic SOAP verification.
- ICD matching đơn giản.
- Không catalog chính thức.
- Không doctor approval UI.
- Không drug lookup.

### 23.7. Future roadmap

```text
Mock clarification
→ LangGraph interrupt/checkpoint
→ Doctor review
→ claim-level verification
→ catalog chính thức có versioning
```

Không mô tả các phần tương lai như đã hoàn thành.

---

## 24. Bước 19 — Verification

### 24.1. Static/project checks

```powershell
conda run -n p184-ai1 python --version
conda run -n p184-ai1 python -m pytest tests/ -v
```

Nếu repo hiện có Ruff/mypy thì chạy theo config hiện tại. Không thêm tool mới chỉ cho milestone này.

### 24.2. Demo không clarification

```powershell
$env:PYTHONPATH="src"
conda run -n p184-ai1 python -m clinical_agent.main `
  --input data/cases/case_010_icd_match.json `
  --output outputs/case_010_result.json
```

Expected:

```text
workflow_status=completed
clarification_round=0
soap_output != null
icd_suggestions.status=matched
```

### 24.3. Demo successful clarification

```powershell
$env:PYTHONPATH="src"
conda run -n p184-ai1 python -m clinical_agent.main `
  --input data/cases/case_006_missing_assessment_plan.json `
  --clarifications data/clarifications/case_006_missing_assessment_plan.json `
  --output outputs/case_006_result.json
```

Expected:

```text
clarification_round=1
updated transcript có DCL turns
final blocking missing fields không còn
SOAP được sinh
ICD candidates được retrieve từ doctor assessment
```

### 24.4. Demo incomplete

```powershell
$env:PYTHONPATH="src"
conda run -n p184-ai1 python -m clinical_agent.main `
  --input data/cases/case_011_no_answer_incomplete.json `
  --output outputs/case_011_result.json
```

Expected:

```text
workflow_status=incomplete
clarification_questions không rỗng
soap_output=null
icd_suggestions=null
```

### 24.5. Evaluation

```powershell
$env:PYTHONPATH="src"
conda run -n p184-ai1 python -m clinical_agent.evaluate `
  --cases-dir data/cases `
  --clarifications-dir data/clarifications `
  --expectations data/evaluation_expectations.json `
  --completeness-template data/completeness/general_outpatient_v1.json `
  --icd-catalog data/icd/mock_icd_catalog.json `
  --outputs-dir outputs/cases `
  --summary outputs/evaluation_summary.json
```

### 24.6. Security/cleanup checks

```powershell
git status --short
git ls-files .env
```

Expected:

- `.env` không được track.
- Runtime outputs không được commit nếu `.gitignore` đã loại trừ.
- Không có secret trong output/log.

### 24.7. Khi không có API key

- Tất cả tests fake LLM vẫn phải pass.
- Không được claim real demo đã chạy.
- Báo rõ real provider run chưa được thực hiện.

---

## 25. Tiêu chí hoàn thành Milestone 3

Milestone hoàn thành khi:

1. Baseline Milestone 2 không bị regression.
2. Completeness template được load và validate.
3. Missing-field detection chạy bằng Python rules.
4. `not mentioned` không bị biến thành `negated`.
5. Blocking và warning được phân biệt đúng.
6. Warning-only case vẫn sinh SOAP.
7. Blocking case tạo clarification questions.
8. LLM không tự trả lời clarification.
9. Mock doctor answers được append thành doctor transcript turns.
10. Extraction chạy lại sau clarification.
11. Loop tối đa một vòng và không thể chạy vô hạn.
12. Nếu vẫn thiếu blocking, SOAP và ICD không chạy.
13. Nếu đủ, SOAP chỉ nhận clinical facts như Milestone 2.
14. ICD lookup chỉ dùng doctor-sourced assessment facts.
15. Mọi ICD candidate đến từ catalog mock.
16. Không có assessment → không lookup ICD.
17. Patient self-diagnosis → không lookup ICD.
18. Low score → `no_confident_match`, không tự tạo code.
19. ICD output luôn yêu cầu doctor confirmation.
20. CLI hỗ trợ template, catalog và clarification file.
21. Evaluation kiểm tra route, missing fields, SOAP và ICD status.
22. Tests không gọi API thật và đều pass.
23. README giải thích được toàn bộ flow.
24. Không thêm dependency hoặc architecture ngoài scope.
25. Không lộ `.env` hoặc API key.

---

## 26. Final report của executor agent

Final response sau khi triển khai phải có đúng các phần sau.

### Baseline

- Python version.
- Branch.
- Baseline test result.
- Working tree status trước khi sửa.

### Files changed

Liệt kê ngắn gọn file thêm/sửa/xóa.

### Final graph

Hiển thị:

```text
extract
→ detect missing
→ clarification loop hoặc SOAP
→ ICD retrieval
→ END
```

### Completeness behavior

Nêu:

- Blocking fields.
- Warning fields.
- `not mentioned != negated`.
- Max clarification rounds.

### Clarification behavior

Nêu:

- LLM tạo questions.
- Mock answers được append thành doctor turns.
- Extraction chạy lại.
- Case nào completed/incomplete.

### ICD behavior

Nêu:

- Catalog path/version.
- Matching algorithm.
- Threshold/top-k.
- Doctor-sourced Assessment requirement.
- Disclaimer mock data.

### Commands executed

Chỉ liệt kê command thực sự đã chạy.

### Test result

Nêu số tests pass/fail/skip từ output thật.

### Real LLM demos

Với mỗi demo đã chạy thật:

- Case.
- Provider/model.
- Route.
- Workflow status.
- Missing fields.
- Clarification round.
- SOAP present hay không.
- ICD status/top candidate.

Không in API key.

### Evaluation summary

Nêu số case pass/fail và phân nhóm:

- completed.
- incomplete.
- clarification used.
- ICD matched/no-match.
- unexpected facts.

### Important simplifications retained

Nêu rõ chưa có:

- interrupt/checkpoint.
- doctor UI.
- real ICD catalog.
- drug lookup.
- semantic verifier.
- repair loop.

### Recommended Milestone 4

Chỉ đề xuất dựa trên lỗi quan sát được:

```text
Mock clarification đã ổn nhưng cần pause/resume
→ LangGraph interrupt + checkpoint + doctor review

SOAP vẫn tạo claim không được facts hỗ trợ
→ claim-level verifier

ICD matching kém do từ đồng nghĩa
→ cải thiện retrieval/catalog, không để LLM tự tạo code
```

Không tự triển khai Milestone 4.

---

## 27. Thứ tự thực thi tóm tắt

```text
1. Đọc repo + PLAN.md
2. Chạy baseline tests
3. Tạo completeness template
4. Thêm completeness/clarification/ICD schemas
5. Tạo completeness.py + unit tests
6. Thêm clarification prompt
7. Tạo clarification mock files
8. Tạo ICD mock catalog
9. Tạo icd.py + unit tests
10. Mở rộng LangGraph state
11. Thêm detect/clarification/apply/ICD/incomplete nodes
12. Thêm conditional edges + loop giới hạn
13. Cập nhật main CLI
14. Thêm cases + expectations
15. Mở rộng evaluate.py
16. Cập nhật graph/evaluation tests
17. Cập nhật README
18. Chạy toàn bộ tests
19. Chạy demos nếu có credentials
20. Chạy batch evaluation
21. Kiểm tra Git/security
22. Viết final report có evidence
```

---

## 28. Nguyên tắc quyết định Milestone 4

Không chọn Milestone 4 theo cảm tính. Dựa trên kết quả Milestone 3:

### Nếu mock clarification flow ổn nhưng cần người dùng thật

```text
Milestone 4:
LangGraph checkpoint + interrupt + resume + doctor review
```

### Nếu facts đúng nhưng SOAP vẫn sai nghĩa

```text
Milestone 4:
Atomic claim verification + deterministic/LLM repair routing
```

### Nếu nhiều case bị incomplete do template quá cứng

```text
Refine completeness rules/template trước khi thêm node mới
```

### Nếu ICD no-match nhiều do catalog quá nhỏ

```text
Mở rộng catalog hoặc retrieval evaluation
```

Không giải quyết bằng cách để LLM tự đoán code.

---

## 29. Definition of Done ngắn gọn

```text
Milestone 2 facts
→ deterministic completeness check
→ one-round mock doctor clarification loop
→ grounded SOAP only when complete
→ deterministic mock ICD candidates from doctor Assessment
→ clear completed/incomplete output
→ tests + evaluation + README
```

Hãy đọc toàn bộ repository và file này trước khi sửa. Thực thi lần lượt, giữ scope chặt và không tự thêm tính năng ngoài kế hoạch.
