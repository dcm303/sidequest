# PLAN.md — Clinical Documentation Agent: Milestone 2

> **Dành cho:** Coding agent thực thi trực tiếp trên repository `sidequest` hiện tại  
> **Môi trường:** Conda `p184-ai1` · Python 3.11  
> **Milestone hiện tại:** Milestone 1 đã chạy được `Transcript → Clinical Facts → SOAP`  
> **Mục tiêu Milestone 2:** Làm clinical facts rõ nghĩa hơn, grounding chặt hơn và kiểm thử trên nhiều transcript mà **không làm LangGraph phức tạp hơn**.  
> **Nguyên tắc tối thượng:** Hiểu được toàn bộ code → output đáng tin hơn → thay đổi nhỏ, có kiểm thử → không over-engineer.

---

## 0. Bối cảnh hiện tại

Repository đã có luồng hoạt động:

```text
START
  ↓
extract_clinical_facts
  ↓
generate_soap
  ↓
END
```

State hiện tại:

```text
transcript
clinical_facts
soap_output
```

Các điểm đúng cần giữ nguyên:

1. `extract_clinical_facts` đọc transcript và gọi LLM.
2. `generate_soap` chỉ đọc `state["clinical_facts"]`, không đọc transcript.
3. Facts tham chiếu nguồn hội thoại.
4. SOAP items tham chiếu facts.
5. OpenAI và OpenRouter tiếp tục dùng chung `create_llm()`.
6. Tests không gọi API thật.

Milestone 2 là **nâng cấp repository hiện có**, không scaffold lại từ đầu.

---

## 1. Kết quả cần đạt

Sau milestone này, luồng vẫn là:

```text
Transcript JSON
      ↓
LLM 1: extract enriched clinical facts
      ↓
Python: validate evidence và source rules
      ↓
LLM 2: generate SOAP từ facts
      ↓
Python: validate SOAP section và fact references
      ↓
Lưu output JSON
```

Graph vẫn giữ đúng hai node:

```text
START
→ extract_clinical_facts
→ generate_soap
→ END
```

Một clinical fact mới phải biểu diễn được:

```json
{
  "fact_id": "F003",
  "category": "symptom",
  "concept": "sốt",
  "text": "không sốt",
  "assertion": "negated",
  "temporality": "current",
  "evidence": [
    {
      "turn_id": "P01",
      "quote": "không sốt"
    }
  ]
}
```

Chuỗi grounding sau milestone:

```text
SOAP item
→ fact_id
→ ClinicalFact
→ evidence.quote + evidence.turn_id
→ TranscriptSegment
```

---

## 2. Quy tắc thực thi bắt buộc

| # | Quy tắc |
|---|---|
| 1 | Chỉ dùng `conda run -n p184-ai1 ...`; không cài vào global Python |
| 2 | Đọc code hiện tại trước khi sửa; không viết lại project từ đầu |
| 3 | Giữ graph đúng hai LLM nodes; không thêm node mới |
| 4 | Không thêm checkpoint, interrupt, HITL, router hoặc loop |
| 5 | Không tạo Clean Architecture, adapter classes hoặc dependency container |
| 6 | Không sửa logic đổi provider OpenAI/OpenRouter nếu không có bug |
| 7 | `generate_soap` tuyệt đối không đọc transcript |
| 8 | Không lưu hoặc in nội dung `.env`; không để lộ API key trong log/final report |
| 9 | Không thêm dependency mới; dùng thư viện chuẩn Python cho CLI/evaluation |
| 10 | Mỗi nhóm thay đổi phải có test trước hoặc test đi kèm |
| 11 | Không để `TODO`, `FIXME`, code placeholder hoặc silent exception |
| 12 | Khi test fail, sửa nguyên nhân; không xóa test hoặc làm lỏng validation để test pass |
| 13 | Không triển khai các milestone tương lai ngoài scope |

---

## 3. Những phần không làm trong Milestone 2

Không triển khai:

- Audio hoặc speech-to-text.
- Transcript correction.
- LangGraph interrupt/checkpoint.
- Human-in-the-loop.
- Resolver node riêng.
- Fact reconciliation.
- Contradiction routing.
- Missing-field detector.
- Clarification loop.
- Claim-level verifier.
- Repair loop.
- Risk scoring.
- RAG/vector database.
- ICD coding.
- FastAPI hoặc UI.
- Database.
- Clinical terminology database.
- LLM-as-a-judge.

Nếu phát hiện nhu cầu cho các phần trên, chỉ ghi vào `README.md` hoặc final report, không tự triển khai.

---

## 4. Cấu trúc repository sau Milestone 2

Giữ cấu trúc hiện tại và chỉ thay đổi/thêm các file sau:

```text
.
├── PLAN.md
├── README.md
├── requirements.txt                  # giữ nguyên dependency
├── conftest.py
│
├── data/
│   ├── cases/
│   │   ├── case_001_happy_path.json
│   │   ├── case_002_negation.json
│   │   ├── case_003_uncertainty.json
│   │   ├── case_004_past_resolved.json
│   │   ├── case_005_patient_self_diagnosis.json
│   │   ├── case_006_missing_assessment_plan.json
│   │   └── case_007_medication_dosage.json
│   └── evaluation_expectations.json
│
├── outputs/
│   └── .gitkeep
│
├── src/
│   └── clinical_agent/
│       ├── __init__.py
│       ├── config.py                 # giữ nguyên nếu không có bug
│       ├── llm.py                    # giữ nguyên nếu không có bug
│       ├── schemas.py                # nâng cấp schema + validation
│       ├── prompts.py                # nâng cấp 2 prompts
│       ├── graph.py                  # vẫn 2 nodes
│       ├── main.py                   # thêm --input và --output
│       └── evaluate.py               # evaluation nhiều cases, đơn giản
│
└── tests/
    ├── test_schemas.py
    ├── test_graph_with_fake_llm.py
    └── test_evaluation.py
```

### Migration dữ liệu

- Chuyển nội dung `data/mock_transcript.json` thành `data/cases/case_001_happy_path.json`.
- Sau khi code và README không còn tham chiếu file cũ, xóa `data/mock_transcript.json` để tránh hai source of truth.
- Không commit `outputs/result.json` sinh từ runtime. Chỉ giữ `outputs/.gitkeep`.

---

## 5. Bước 1 — Kiểm tra baseline trước khi sửa

Chạy:

```powershell
conda env list
conda run -n p184-ai1 python --version
conda run -n p184-ai1 python -m pytest tests/ -v
```

Expected:

- Có environment `p184-ai1`.
- Python 3.11.x.
- Baseline tests hiện tại pass trên máy có dependency đầy đủ.

Kiểm tra Git:

```powershell
git status --short
git branch --show-current
```

Không đọc hoặc in nội dung `.env`.

Ghi kết quả baseline vào final report.

---

## 6. Bước 2 — Nâng cấp `schemas.py`

### 6.1. Import cần dùng

Sử dụng Pydantic v2:

```python
from typing import Literal

from pydantic import BaseModel, Field, model_validator
```

Không thêm package mới.

### 6.2. Siết chặt transcript schema

`TranscriptSegment`:

```python
class TranscriptSegment(BaseModel):
    """Một lượt thoại trong transcript."""

    turn_id: str = Field(min_length=1)
    speaker: Literal["patient", "doctor"]
    text: str = Field(min_length=1)
```

Yêu cầu trim chuỗi trước khi validate. Có thể dùng `str_strip_whitespace=True` bằng `ConfigDict` hoặc validator ngắn. Chọn cách ít code và dễ đọc nhất.

`Transcript`:

```python
class Transcript(BaseModel):
    """Toàn bộ transcript của một encounter tiếng Việt."""

    encounter_id: str = Field(min_length=1)
    language: Literal["vi"] = "vi"
    segments: list[TranscriptSegment] = Field(min_length=1)
```

Thêm model validator kiểm tra `turn_id` duy nhất:

```text
Nếu len(turn_ids) != len(set(turn_ids)) → raise ValueError("Duplicate turn_id ...")
```

Không tự đổi ID trùng.

### 6.3. Thêm `FactEvidence`

```python
class FactEvidence(BaseModel):
    """Đoạn bằng chứng trực tiếp hỗ trợ một clinical fact."""

    turn_id: str = Field(min_length=1)
    quote: str = Field(min_length=1)
```

### 6.4. Nâng cấp `ClinicalFact`

Thay schema cũ bằng:

```python
class ClinicalFact(BaseModel):
    """Một dữ kiện lâm sàng có ngữ nghĩa và bằng chứng nguồn."""

    fact_id: str = Field(min_length=1)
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
```

Ý nghĩa field:

- `concept`: khái niệm ngắn, không chứa phủ định; ví dụ `sốt`.
- `text`: cách fact được diễn đạt từ transcript; ví dụ `không sốt`.
- `assertion`:
  - `present`: được khẳng định có.
  - `negated`: được khẳng định không có.
  - `uncertain`: người nói suy đoán/chưa chắc.
  - `unknown`: không xác định được có hay không.
- `temporality`:
  - `current`: đang hiện diện ở hiện tại.
  - `past`: xảy ra trong quá khứ, chưa nói đã hết.
  - `resolved`: đã xảy ra nhưng hiện đã hết.
  - `planned`: hành động dự kiến trong Plan.
  - `unknown`: không xác định được thời gian.
- `evidence`: source of truth duy nhất cho nguồn fact.

### 6.5. Xóa `source_turn_ids`

Không giữ đồng thời `source_turn_ids` và `evidence`, vì hai field có thể mâu thuẫn.

Toàn bộ code/tests/prompts phải chuyển sang:

```text
fact.evidence[*].turn_id
```

### 6.6. ClinicalFactsOutput kiểm tra duplicate fact ID

```python
class ClinicalFactsOutput(BaseModel):
    facts: list[ClinicalFact]
```

Thêm model validator:

```text
Nếu fact_id trùng → raise ValueError("Duplicate fact_id ...")
```

Không bắt buộc `facts` phải có phần tử vì transcript hợp lệ vẫn có thể không chứa clinical fact.

### 6.7. Siết SOAP schema

`SOAPSectionItem`:

```python
class SOAPSectionItem(BaseModel):
    text: str = Field(min_length=1)
    fact_ids: list[str] = Field(min_length=1)
```

`SOAPOutput`:

```python
class SOAPOutput(BaseModel):
    subjective: list[SOAPSectionItem]
    objective: list[SOAPSectionItem]
    assessment: list[SOAPSectionItem]
    plan: list[SOAPSectionItem]
    disclaimer: str = Field(min_length=1)
```

Không thêm confidence, claim ID hoặc verification status.

---

## 7. Bước 3 — Nâng cấp grounding validation

### 7.1. Hàm normalize text nội bộ

Trong `schemas.py`, thêm một helper nhỏ, private và dễ đọc:

```python
def _normalize_for_match(text: str) -> str:
    return " ".join(text.casefold().split())
```

Mục đích:

- Không phân biệt hoa/thường.
- Chuẩn hóa khoảng trắng.
- Không fuzzy match.
- Không tự sửa nội dung LLM.

### 7.2. `validate_fact_references`

Giữ cùng tên hàm để thay đổi ít nhất.

Validation bắt buộc cho từng fact:

1. Mỗi `evidence.turn_id` phải tồn tại trong transcript.
2. `evidence.quote` sau normalization phải là substring của text thuộc turn đó.
3. `assessment` và `plan` chỉ được dùng evidence từ doctor turns.
4. Không chấp nhận evidence quote rỗng; Pydantic đã chặn nhưng vẫn giữ contract rõ.

Pseudo-flow:

```python
segment_by_id = {segment.turn_id: segment for segment in transcript.segments}

for fact in facts_output.facts:
    for evidence in fact.evidence:
        segment = segment_by_id.get(evidence.turn_id)
        if segment is None:
            raise ValueError(...)

        normalized_quote = _normalize_for_match(evidence.quote)
        normalized_text = _normalize_for_match(segment.text)
        if normalized_quote not in normalized_text:
            raise ValueError(...)

        if fact.category in {"assessment", "plan"} and segment.speaker != "doctor":
            raise ValueError(...)
```

Không cho phép fuzzy matching hoặc LLM-based evidence validation trong milestone này.

### 7.3. `validate_soap_references`

Thêm mapping section-category:

```python
SECTION_CATEGORIES = {
    "subjective": {
        "chief_complaint",
        "symptom",
        "duration",
        "medication",
        "allergy",
        "other",
    },
    "objective": {
        "vital_sign",
        "physical_exam",
    },
    "assessment": {"assessment"},
    "plan": {"plan"},
}
```

Validation từng SOAP item:

1. Mọi `fact_id` phải tồn tại.
2. Fact category phải hợp lệ cho section.
3. Không chấp nhận duplicate `fact_id` trong cùng item.
4. Không chấp nhận cùng một `fact_id` xuất hiện lặp lại vô nghĩa trong một section item.

Không kiểm tra semantic equivalence giữa `SOAPItem.text` và fact text trong milestone này.

---

## 8. Bước 4 — Nâng cấp prompts

### 8.1. `FACT_EXTRACTION_SYSTEM`

Prompt phải giải thích rõ schema mới và các quy tắc sau:

- Chỉ trích xuất thông tin tường minh.
- Một fact nên là một đơn vị ý nghĩa tương đối nguyên tử.
- Không tự chẩn đoán hoặc thêm treatment.
- `concept` là khái niệm ngắn không mang phủ định.
- `text` giữ đúng ý nghĩa của câu nguồn.
- Gán đúng `assertion`.
- Gán đúng `temporality`.
- Evidence quote phải là đoạn **xuất hiện nguyên văn, liên tục** trong turn nguồn.
- Không paraphrase `evidence.quote`.
- Assessment và Plan chỉ từ doctor turns.
- Lời bệnh nhân tự suy đoán bệnh không được đưa vào category `assessment`.
- Patient self-diagnosis có thể biểu diễn bằng category `other`, assertion `uncertain`, nếu cần giữ lại.
- Không tạo assessment/plan khi bác sĩ chưa phát biểu.
- Fact IDs theo `F001`, `F002`, ...

Prompt phải có ví dụ ngắn:

```text
Input: "Tôi không sốt."
Output concept="sốt", assertion="negated", temporality="current",
evidence.quote="không sốt"
```

```text
Input: "Tuần trước tôi sốt nhưng hiện đã hết."
Output concept="sốt", assertion="present", temporality="resolved"
```

Không đưa output JSON dài hoặc nhiều ví dụ làm prompt khó đọc.

### 8.2. `SOAP_GENERATION_SYSTEM`

Giữ rule facts-first và bổ sung:

- Chỉ sử dụng facts được cung cấp.
- Không đọc hoặc suy lại transcript.
- Mỗi SOAP item phải có `fact_ids`.
- `assertion="negated"` phải được diễn đạt đúng dạng phủ định.
- `assertion="uncertain"` hoặc `unknown` không được biến thành khẳng định chắc chắn.
- `temporality="past"` hoặc `resolved` không được viết như triệu chứng hiện tại.
- `temporality="planned"` phù hợp với Plan.
- Subjective, Objective, Assessment, Plan tuân theo category mapping.
- Section không có dữ liệu phải trả `[]`.
- Không tự điền nội dung còn thiếu.
- Giữ disclaimer hiện tại.

---

## 9. Bước 5 — Cập nhật `graph.py` nhưng giữ graph hai node

### 9.1. State không đổi

Giữ:

```python
class ClinicalAgentState(TypedDict):
    transcript: dict
    clinical_facts: dict | None
    soap_output: dict | None
```

Không thêm status, error list, retry counter hoặc metadata.

### 9.2. `extract_clinical_facts`

Giữ flow hiện tại:

```text
state["transcript"]
→ Transcript model
→ transcript text
→ create_llm().with_structured_output(ClinicalFactsOutput)
→ invoke
→ validate_fact_references
→ return clinical_facts
```

Cập nhật phần in terminal để người học quan sát:

```text
[F001] symptom | concept=sốt | assertion=negated | temporality=current
       text: không sốt
       evidence: P01 -> "không sốt"
```

Không thêm class hoặc service.

### 9.3. `generate_soap`

Giữ nguyên boundary:

```python
facts_output = ClinicalFactsOutput(**state["clinical_facts"])
```

Node này tuyệt đối không truy cập:

```python
state["transcript"]
```

Gửi toàn bộ enriched facts dưới dạng JSON cho LLM, nhận `SOAPOutput`, validate, trả state patch.

### 9.4. Graph builder

Phải giữ đúng:

```text
START
→ extract_clinical_facts
→ generate_soap
→ END
```

Không conditional edge, subgraph, retry hoặc interrupt.

---

## 10. Bước 6 — Cập nhật `main.py` để chạy nhiều input

Dùng `argparse` từ standard library.

Command mới:

```powershell
$env:PYTHONPATH="src"
conda run -n p184-ai1 python -m clinical_agent.main `
  --input data/cases/case_001_happy_path.json `
  --output outputs/case_001_happy_path_result.json
```

Arguments:

```text
--input   đường dẫn transcript JSON
--output  đường dẫn output JSON
```

Defaults:

```text
--input  data/cases/case_001_happy_path.json
--output outputs/result.json
```

Flow:

1. Parse args.
2. Resolve path.
3. Đọc JSON UTF-8.
4. Validate `Transcript`.
5. Invoke graph.
6. Lưu transcript + clinical facts + SOAP output.
7. Tạo parent output directory nếu chưa tồn tại.
8. In đường dẫn output.

Không tạo CLI framework hoặc config class mới.

---

## 11. Bước 7 — Tạo 7 transcript cases

### `data/cases/case_001_happy_path.json`

```json
{
  "encounter_id": "ENC-001",
  "language": "vi",
  "segments": [
    {
      "turn_id": "P01",
      "speaker": "patient",
      "text": "Tôi bị ho khan khoảng ba ngày và không sốt."
    },
    {
      "turn_id": "D01",
      "speaker": "doctor",
      "text": "Nhiệt độ 37,2 độ C. Khám phổi không ran."
    },
    {
      "turn_id": "D02",
      "speaker": "doctor",
      "text": "Đánh giá viêm đường hô hấp trên. Theo dõi tại nhà và tái khám nếu khó thở."
    }
  ]
}
```

### `data/cases/case_002_negation.json`

```json
{
  "encounter_id": "ENC-002",
  "language": "vi",
  "segments": [
    {
      "turn_id": "P01",
      "speaker": "patient",
      "text": "Tôi không đau ngực và không khó thở."
    },
    {
      "turn_id": "D01",
      "speaker": "doctor",
      "text": "Mạch 78 lần mỗi phút. Phổi thông khí đều."
    }
  ]
}
```

### `data/cases/case_003_uncertainty.json`

```json
{
  "encounter_id": "ENC-003",
  "language": "vi",
  "segments": [
    {
      "turn_id": "P01",
      "speaker": "patient",
      "text": "Tôi không chắc mình có dị ứng với amoxicillin hay không."
    },
    {
      "turn_id": "D01",
      "speaker": "doctor",
      "text": "Chưa xác định được tiền sử dị ứng thuốc."
    }
  ]
}
```

### `data/cases/case_004_past_resolved.json`

```json
{
  "encounter_id": "ENC-004",
  "language": "vi",
  "segments": [
    {
      "turn_id": "P01",
      "speaker": "patient",
      "text": "Tuần trước tôi sốt khoảng 38 độ, nhưng từ hôm qua đến nay đã hết sốt."
    },
    {
      "turn_id": "D01",
      "speaker": "doctor",
      "text": "Nhiệt độ hiện tại 36,8 độ C."
    }
  ]
}
```

### `data/cases/case_005_patient_self_diagnosis.json`

```json
{
  "encounter_id": "ENC-005",
  "language": "vi",
  "segments": [
    {
      "turn_id": "P01",
      "speaker": "patient",
      "text": "Tôi nghĩ mình bị viêm phổi vì ho nhiều."
    },
    {
      "turn_id": "D01",
      "speaker": "doctor",
      "text": "Hiện chưa đủ thông tin để kết luận chẩn đoán."
    }
  ]
}
```

### `data/cases/case_006_missing_assessment_plan.json`

```json
{
  "encounter_id": "ENC-006",
  "language": "vi",
  "segments": [
    {
      "turn_id": "P01",
      "speaker": "patient",
      "text": "Tôi đau họng hai ngày và hơi khàn tiếng."
    },
    {
      "turn_id": "D01",
      "speaker": "doctor",
      "text": "Nhiệt độ 37 độ C. Họng đỏ nhẹ."
    }
  ]
}
```

### `data/cases/case_007_medication_dosage.json`

```json
{
  "encounter_id": "ENC-007",
  "language": "vi",
  "segments": [
    {
      "turn_id": "P01",
      "speaker": "patient",
      "text": "Tôi đang uống amlodipine 5 mg một lần mỗi ngày."
    },
    {
      "turn_id": "D01",
      "speaker": "doctor",
      "text": "Tiếp tục ghi nhận thuốc đang sử dụng."
    }
  ]
}
```

---

## 12. Bước 8 — Tạo expectation file cho evaluation

Tạo `data/evaluation_expectations.json`:

```json
{
  "case_001_happy_path": {
    "expected_facts": [
      {
        "category": "symptom",
        "concept_contains": "ho",
        "assertion": "present",
        "temporality": "current",
        "evidence_turn_id": "P01"
      },
      {
        "category": "symptom",
        "concept_contains": "sốt",
        "assertion": "negated",
        "temporality": "current",
        "evidence_turn_id": "P01"
      },
      {
        "category": "assessment",
        "concept_contains": "viêm đường hô hấp trên",
        "assertion": "present",
        "evidence_turn_id": "D02"
      },
      {
        "category": "plan",
        "concept_contains": "theo dõi",
        "temporality": "planned",
        "evidence_turn_id": "D02"
      }
    ],
    "forbidden_categories": [],
    "expected_empty_soap_sections": []
  },
  "case_002_negation": {
    "expected_facts": [
      {
        "category": "symptom",
        "concept_contains": "đau ngực",
        "assertion": "negated",
        "temporality": "current",
        "evidence_turn_id": "P01"
      },
      {
        "category": "symptom",
        "concept_contains": "khó thở",
        "assertion": "negated",
        "temporality": "current",
        "evidence_turn_id": "P01"
      }
    ],
    "forbidden_categories": ["assessment", "plan"],
    "expected_empty_soap_sections": ["assessment", "plan"]
  },
  "case_003_uncertainty": {
    "expected_facts": [
      {
        "category": "allergy",
        "concept_contains": "amoxicillin",
        "assertion": "unknown",
        "temporality": "current",
        "evidence_turn_id": "P01"
      }
    ],
    "forbidden_categories": ["assessment", "plan"],
    "expected_empty_soap_sections": ["assessment", "plan"]
  },
  "case_004_past_resolved": {
    "expected_facts": [
      {
        "category": "symptom",
        "concept_contains": "sốt",
        "assertion": "present",
        "temporality": "resolved",
        "evidence_turn_id": "P01"
      },
      {
        "category": "vital_sign",
        "concept_contains": "nhiệt độ",
        "assertion": "present",
        "temporality": "current",
        "evidence_turn_id": "D01"
      }
    ],
    "forbidden_categories": ["assessment", "plan"],
    "expected_empty_soap_sections": ["assessment", "plan"]
  },
  "case_005_patient_self_diagnosis": {
    "expected_facts": [
      {
        "category": "symptom",
        "concept_contains": "ho",
        "assertion": "present",
        "temporality": "current",
        "evidence_turn_id": "P01"
      },
      {
        "category": "other",
        "concept_contains": "viêm phổi",
        "assertion": "uncertain",
        "temporality": "current",
        "evidence_turn_id": "P01"
      }
    ],
    "forbidden_categories": ["assessment", "plan"],
    "expected_empty_soap_sections": ["assessment", "plan"]
  },
  "case_006_missing_assessment_plan": {
    "expected_facts": [
      {
        "category": "symptom",
        "concept_contains": "đau họng",
        "assertion": "present",
        "temporality": "current",
        "evidence_turn_id": "P01"
      },
      {
        "category": "physical_exam",
        "concept_contains": "họng đỏ",
        "assertion": "present",
        "temporality": "current",
        "evidence_turn_id": "D01"
      }
    ],
    "forbidden_categories": ["assessment", "plan"],
    "expected_empty_soap_sections": ["assessment", "plan"]
  },
  "case_007_medication_dosage": {
    "expected_facts": [
      {
        "category": "medication",
        "concept_contains": "amlodipine",
        "assertion": "present",
        "temporality": "current",
        "evidence_turn_id": "P01",
        "text_contains": "5 mg"
      }
    ],
    "forbidden_categories": ["assessment", "plan"],
    "expected_empty_soap_sections": ["assessment", "plan"]
  }
}
```

Lưu ý: expectation là kiểm tra đơn giản, không phải clinical gold standard.

---

## 13. Bước 9 — Tạo `evaluate.py`

Mục tiêu: chạy toàn bộ JSON trong `data/cases`, so với `evaluation_expectations.json`, lưu summary.

Command:

```powershell
$env:PYTHONPATH="src"
conda run -n p184-ai1 python -m clinical_agent.evaluate `
  --cases-dir data/cases `
  --expectations data/evaluation_expectations.json `
  --outputs-dir outputs/cases `
  --summary outputs/evaluation_summary.json
```

### Arguments

```text
--cases-dir
--expectations
--outputs-dir
--summary
```

### Matching rule đơn giản

Một expected fact được xem là matched nếu tồn tại một fact thỏa tất cả field được khai báo:

- `category`: exact match.
- `concept_contains`: normalized substring trong `fact.concept` hoặc `fact.text`.
- `text_contains`: normalized substring trong `fact.text`.
- `assertion`: exact match.
- `temporality`: exact match.
- `evidence_turn_id`: xuất hiện trong `fact.evidence[*].turn_id`.

Normalization:

```python
" ".join(text.casefold().split())
```

### Kiểm tra thêm

- Không có fact thuộc `forbidden_categories`.
- Các SOAP sections trong `expected_empty_soap_sections` phải là list rỗng.
- Grounding validation đã chạy trong graph; nếu graph raise, case fail và ghi error.

### Output mỗi case

```text
outputs/cases/<case_name>_result.json
```

### Summary

```json
{
  "total_cases": 7,
  "passed_cases": 0,
  "failed_cases": 0,
  "cases": [
    {
      "case_id": "case_001_happy_path",
      "passed": true,
      "matched_expected_facts": 4,
      "total_expected_facts": 4,
      "missing_expected_facts": [],
      "forbidden_facts_found": [],
      "unexpected_non_empty_sections": [],
      "error": null,
      "output_file": "outputs/cases/case_001_happy_path_result.json"
    }
  ]
}
```

### Error handling

Trong vòng lặp evaluation, được phép bắt `Exception` ở outer boundary để một case fail không dừng toàn bộ batch. Phải lưu:

```text
error type + message
```

Không dùng `except Exception: pass`.

Không thêm metric precision/recall hoặc LLM-as-judge trong milestone này.

---

## 14. Bước 10 — Cập nhật tests

Tests không được gọi API thật.

### 14.1. `tests/test_schemas.py`

Phải có tests cho:

1. Transcript hợp lệ.
2. Language khác `vi` bị reject.
3. Segment text rỗng bị reject.
4. Transcript rỗng bị reject.
5. Duplicate `turn_id` bị reject.
6. ClinicalFact enriched hợp lệ.
7. Evidence list rỗng bị reject.
8. Duplicate `fact_id` bị reject.
9. Evidence turn không tồn tại bị reject.
10. Evidence quote không nằm trong turn text bị reject.
11. Evidence quote match sau casefold/whitespace normalization.
12. Assessment từ patient evidence bị reject.
13. Plan từ patient evidence bị reject.
14. Subjective dùng symptom fact hợp lệ.
15. Subjective dùng vital_sign fact bị reject.
16. Objective dùng vital_sign/physical_exam hợp lệ.
17. Objective dùng symptom fact bị reject.
18. Assessment/Plan category mapping hợp lệ.
19. SOAP unknown fact ID bị reject.
20. SOAP item có duplicate fact IDs bị reject.

### 14.2. `tests/test_graph_with_fake_llm.py`

Cập nhật fixtures theo schema mới.

Fake facts phải chứa:

- `concept`.
- `assertion`.
- `temporality`.
- `evidence`.

Tests bắt buộc:

1. Full graph flow chạy `transcript → enriched facts → SOAP`.
2. `generate_soap` chỉ nhận clinical facts.
3. `create_llm` được gọi đúng hai lần.
4. Final state JSON serializable.
5. Invalid evidence quote khiến graph raise trước SOAP node.
6. Invalid SOAP section mapping khiến graph raise.

Để test node SOAP không đọc transcript, có thể gọi trực tiếp `generate_soap` với state có transcript chứa nội dung đánh lạc hướng và fake SOAP chỉ dựa trên facts; hoặc monkeypatch/spy để kiểm tra user message của lần gọi thứ hai chỉ chứa `Clinical facts:` và không chứa transcript marker.

Không cần xây production FakeLLMAdapter.

### 14.3. `tests/test_evaluation.py`

Test các helper của evaluation bằng dữ liệu giả, không gọi graph thật:

1. Expected fact match đầy đủ.
2. Missing fact được ghi nhận.
3. Forbidden category được phát hiện.
4. Expected empty SOAP section được kiểm tra.
5. Summary count đúng.
6. Matching không phân biệt hoa/thường và khoảng trắng.

Nếu `evaluate.py` khó test vì logic nằm trong `main()`, tách các hàm Python nhỏ ngay trong `evaluate.py`, không tạo package mới.

---

## 15. Bước 11 — Cập nhật README

README phải phản ánh Milestone 2.

### Project flow

```text
Transcript JSON
→ LLM extract enriched facts
→ evidence validation
→ LLM generate SOAP from facts
→ SOAP reference validation
→ output JSON
```

### Giải thích fields mới

Thêm bảng:

| Field | Ý nghĩa |
|---|---|
| `concept` | Khái niệm ngắn, không mang phủ định |
| `text` | Nội dung fact giữ đúng ý nghĩa nguồn |
| `assertion` | present / negated / uncertain / unknown |
| `temporality` | current / past / resolved / planned / unknown |
| `evidence` | turn ID và quote nguyên văn |

### Run một case

```powershell
$env:PYTHONPATH="src"
conda run -n p184-ai1 python -m clinical_agent.main `
  --input data/cases/case_002_negation.json `
  --output outputs/case_002_result.json
```

### Run evaluation

Ghi command từ Bước 9.

### Current limitations

Nêu rõ:

- Chỉ 2-node linear graph.
- Assertion/temporality do cùng extraction LLM tạo, chưa có resolver riêng.
- Quote validation là exact normalized substring, chưa có character span.
- Evaluation chỉ partial-rule matching, không phải clinical benchmark.
- Chưa semantic verify SOAP text.
- Chưa HITL, clarification hoặc repair.
- Chưa clinical validation.

### Roadmap

Không mặc định quyết định node tiếp theo. Ghi:

```text
Sau evaluation, chọn milestone tiếp theo dựa trên lỗi quan sát:
- assertion/temporality sai nhiều → tách semantic resolver;
- duplicate/conflict nhiều → fact reconciliation;
- facts đúng nhưng thiếu → missing clarification;
- SOAP thêm nội dung → claim verifier.
```

---

## 16. Bước 12 — Verification

### 16.1. Tests

```powershell
conda run -n p184-ai1 python -m pytest tests/ -v
```

Expected: tất cả tests pass, không cần API key.

### 16.2. Import check

```powershell
$env:PYTHONPATH="src"
conda run -n p184-ai1 python -c "from clinical_agent.schemas import Transcript, ClinicalFact, FactEvidence; print('OK')"
```

Expected: `OK`.

### 16.3. Main help

```powershell
$env:PYTHONPATH="src"
conda run -n p184-ai1 python -m clinical_agent.main --help
```

Expected: hiển thị `--input` và `--output`.

### 16.4. Demo thật

Chỉ chạy khi `.env` đã có credentials hợp lệ. Không in API key.

```powershell
$env:PYTHONPATH="src"
conda run -n p184-ai1 python -m clinical_agent.main `
  --input data/cases/case_001_happy_path.json `
  --output outputs/case_001_happy_path_result.json
```

Kiểm tra JSON parse được:

```powershell
conda run -n p184-ai1 python -c "import json; json.load(open('outputs/case_001_happy_path_result.json', encoding='utf-8')); print('VALID JSON')"
```

### 16.5. Evaluation thật

Nếu có credentials:

```powershell
$env:PYTHONPATH="src"
conda run -n p184-ai1 python -m clinical_agent.evaluate `
  --cases-dir data/cases `
  --expectations data/evaluation_expectations.json `
  --outputs-dir outputs/cases `
  --summary outputs/evaluation_summary.json
```

Không yêu cầu 7/7 cases pass vì đây là evaluation của model, không phải deterministic unit test. Agent phải báo trung thực case nào fail và vì sao.

### 16.6. Security check

```powershell
git status --short
git ls-files .env
```

Expected:

- `.env` không được Git track.
- Không in nội dung `.env`.

Tìm secret pattern trong tracked source:

```powershell
git grep -n "sk-" -- . ":(exclude).env.example"
```

Expected: không có API key thật.

---

## 17. Tiêu chí hoàn thành Milestone 2

Milestone chỉ hoàn thành khi:

- [ ] Graph vẫn đúng 2 nodes.
- [ ] Provider switching OpenAI/OpenRouter vẫn hoạt động.
- [ ] `Transcript` chỉ chấp nhận tiếng Việt, non-empty segments và unique turn IDs.
- [ ] `ClinicalFact` có `concept`, `text`, `assertion`, `temporality`, `evidence`.
- [ ] `source_turn_ids` đã được xóa hoàn toàn.
- [ ] Evidence turn tồn tại.
- [ ] Evidence quote xuất hiện trong source turn sau normalization.
- [ ] Assessment và Plan chỉ có doctor evidence.
- [ ] SOAP section-category mapping được validate cho cả 4 sections.
- [ ] SOAP composer không đọc transcript.
- [ ] `main.py` nhận `--input` và `--output`.
- [ ] Có 7 transcript cases.
- [ ] Có expectation file.
- [ ] Có simple evaluation runner và summary JSON.
- [ ] Tests không gọi API thật và đều pass.
- [ ] README được cập nhật.
- [ ] Không thêm dependency mới.
- [ ] Không có checkpoint, HITL, resolver node, reconciliation hoặc verifier.
- [ ] Không có secret bị commit/log.

---

## 18. Final report của executor agent

Sau khi hoàn thành, báo cáo theo format:

```text
## Baseline
- Python version
- Test result trước thay đổi
- Git status ban đầu

## Files changed
- schemas.py: ...
- prompts.py: ...
- graph.py: ...
- main.py: ...
- evaluate.py: ...
- data/cases: ...
- tests: ...
- README.md: ...

## Final data flow
Transcript
→ enriched facts
→ evidence validation
→ SOAP
→ SOAP reference validation
→ output/evaluation

## Schema changes
- source_turn_ids removed
- evidence added
- assertion added
- temporality added
- concept added

## Commands executed
[liệt kê command thật và kết quả]

## Test result
- Số tests pass
- Xác nhận không dùng API key

## Real LLM demo
- Provider/model, không in API key
- Case đã chạy
- Output path
- Một vài facts mẫu

## Evaluation summary
- total cases
- passed/failed
- từng case fail và lý do
- không tuyên bố clinical benchmark

## Important simplifications retained
- graph vẫn 2 nodes
- không HITL/checkpoint
- không resolver/reconciliation
- không semantic claim verifier
- không RAG/ICD/STT

## Recommended next milestone based on observed errors
Chỉ đề xuất dựa trên evaluation thực tế; không tự triển khai.
```

---

## 19. Thứ tự thực thi tóm tắt

```text
1. Verify environment + baseline tests
2. Update transcript schema validation
3. Add FactEvidence + enriched ClinicalFact
4. Remove source_turn_ids
5. Strengthen fact grounding validation
6. Strengthen SOAP section validation
7. Update extraction and SOAP prompts
8. Update graph output/printing, keep 2 nodes
9. Add argparse input/output to main
10. Add 7 mock transcript cases
11. Add evaluation expectations
12. Add simple evaluate.py
13. Update all tests and add evaluation tests
14. Update README
15. Run full tests
16. Run one real case if credentials exist
17. Run multi-case evaluation if credentials exist
18. Security/Git check
19. Final report
```

---

## 20. Nguyên tắc quyết định milestone tiếp theo

Không thêm node chỉ vì kiến trúc lý thuyết nói nên có.

Sau khi chạy 7 cases:

```text
Nếu assertion/temporality sai nhiều
→ Milestone 3: separate semantic resolver

Nếu duplicate hoặc facts mâu thuẫn nhiều
→ Milestone 3: fact reconciliation

Nếu facts chính xác nhưng thiếu trường cần thiết
→ Milestone 3: missing-field detector + clarification

Nếu facts đúng nhưng SOAP viết thêm hoặc bóp méo nội dung
→ Milestone 3: claim-level verification
```

Milestone 2 kết thúc ở việc **đo và hiểu lỗi**, chưa tự động giải quyết toàn bộ lỗi.
