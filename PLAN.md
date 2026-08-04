# PLAN.md — Clinical Documentation Agent: Minimal Vertical Slice

> **Dành cho:** Gemini Flash (executor agent)
> **Môi trường:** Conda `p184-ai1` · Python 3.11.15
> **Mục tiêu:** Xây dựng LangGraph pipeline học thuật trích xuất clinical facts và sinh SOAP note từ mock transcript.
> **Nguyên tắc tối thượng:** Dễ hiểu → Chạy được → Ngắn gọn. Không over-engineer.

---

## 0. Quy tắc thực thi

Trước khi bắt đầu, ghi nhớ các ràng buộc sau. **Vi phạm bất kỳ quy tắc nào là thất bại:**

| # | Quy tắc |
|---|---------|
| 1 | Chỉ dùng `conda run -n p184-ai1 ...` — **không** cài vào global Python |
| 2 | **Không** thêm file, folder nào ngoài cấu trúc đã định |
| 3 | **Không** thêm abstraction, class, pattern nào không có trong spec |
| 4 | **Không** để lại `TODO`, `FIXME`, broad `except Exception: pass` |
| 5 | Mỗi bước phải verify trước khi sang bước tiếp theo |
| 6 | Nếu bước nào fail, dừng và báo lỗi cụ thể — không tiếp tục |
| 7 | API key **không được** hardcode trong bất kỳ file nào |
| 8 | Node `generate_soap` chỉ đọc `state["clinical_facts"]`, **không** đọc transcript |

---

## 1. Verify môi trường

### Bước 1.1 — Kiểm tra conda env tồn tại

```powershell
conda env list
```

**Expected:** Có dòng chứa `p184-ai1`.

### Bước 1.2 — Kiểm tra Python version

```powershell
conda run -n p184-ai1 python --version
```

**Expected:** `Python 3.11.x`

Nếu không thỏa, dừng ngay và báo lỗi.

---

## 2. Tạo cấu trúc thư mục

Tạo đúng cây thư mục sau trong thư mục gốc của repository. Không thêm bất cứ thứ gì ngoài danh sách này:

```text
.
├── .env.example
├── .gitignore
├── README.md
├── requirements.txt
├── conftest.py          ← thêm src/ vào sys.path cho pytest
│
├── data/
│   └── mock_transcript.json
│
├── outputs/
│   └── .gitkeep
│
├── src/
│   └── clinical_agent/
│       ├── __init__.py
│       ├── config.py
│       ├── llm.py
│       ├── schemas.py
│       ├── prompts.py
│       ├── graph.py
│       └── main.py
│
└── tests/
    ├── test_schemas.py
    └── test_graph_with_fake_llm.py
```

**Lệnh tạo thư mục (PowerShell):**

```powershell
New-Item -ItemType Directory -Force -Path data, outputs, src/clinical_agent, tests
New-Item -ItemType File -Force -Path outputs/.gitkeep
```

**Tạo `conftest.py` ngay tại bước này** (nội dung chi tiết ở Bước 15b):

```python
# conftest.py (ở project root, cùng cấp với src/ và tests/)
"""pytest configuration — thêm src/ vào sys.path tự động."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "src"))
```

> **Lưu ý:** `conftest.py` chỉ phục vụ pytest. Khi chạy `python -m clinical_agent.main` vẫn cần `$env:PYTHONPATH="src"`.

---

## 3. Tạo `requirements.txt`

Tạo file `requirements.txt` với nội dung **chính xác** như sau:

```text
langgraph>=0.2.0
langchain-openai>=0.1.0
pydantic>=2.0.0
python-dotenv>=1.0.0
pytest>=7.0.0
```

> **Lưu ý:** Không thêm bất kỳ package nào khác. Nếu khi chạy có `ImportError` yêu cầu `typing-extensions`, thêm `typing-extensions>=4.8.0` vào cuối file và thông báo.

### Bước cài đặt (người dùng tự chạy):

```powershell
conda run -n p184-ai1 python -m pip install -r requirements.txt
```

Sau khi cài, verify:

```powershell
conda run -n p184-ai1 python -c "import langgraph, langchain_openai, pydantic, dotenv, pytest; print('OK')"
```

**Expected:** In ra `OK`.

---

## 4. Tạo `.env.example`

Tạo file `.env.example` với nội dung **chính xác**:

```env
# Chọn provider: openai hoặc openrouter
LLM_PROVIDER=openai

# Model name
# OpenAI: gpt-4.1-mini, gpt-4o, gpt-4o-mini, ...
# OpenRouter: openai/gpt-4.1-mini, anthropic/claude-3-haiku, ...
LLM_MODEL=gpt-4.1-mini

# OpenAI credentials (dùng khi LLM_PROVIDER=openai)
OPENAI_API_KEY=

# OpenRouter credentials (dùng khi LLM_PROVIDER=openrouter)
OPENROUTER_API_KEY=
OPENROUTER_BASE_URL=https://openrouter.ai/api/v1
```

> **Người dùng** copy file này thành `.env` và điền API key trước khi chạy demo thật.

---

## 5. Tạo `.gitignore`

```gitignore
# Environment
.env
__pycache__/
*.py[cod]
*.egg-info/
dist/
build/

# Outputs (bỏ qua nhưng giữ .gitkeep)
outputs/*
!outputs/.gitkeep

# IDE
.vscode/
.idea/
*.swp
```

---

## 6. Tạo `data/mock_transcript.json`

Nội dung **chính xác**, không thay đổi:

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

---

## 7. Tạo `src/clinical_agent/__init__.py`

File chỉ có docstring:

```python
"""Clinical Documentation Agent — minimal LangGraph vertical slice."""
```

---

## 8. Tạo `src/clinical_agent/schemas.py`

### Yêu cầu

- Dùng Pydantic v2 (`from pydantic import BaseModel`). Không import `Field` nếu không dùng.
- Mỗi model có docstring 1 dòng.
- Đặt đúng thứ tự: `TranscriptSegment` → `Transcript` → `ClinicalFact` → `ClinicalFactsOutput` → `SOAPSectionItem` → `SOAPOutput`.
- Sau các Pydantic models, định nghĩa **hai hàm validation Python thuần** (không phải Pydantic validator).

### Nội dung schemas

```python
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
```

---

## 9. Tạo `src/clinical_agent/config.py`

### Yêu cầu

- Dùng `python-dotenv` load `.env`.
- Dùng `dataclass` từ stdlib — **không** dùng Pydantic Settings.
- `load_dotenv()` phải được gọi **bên trong** `get_settings()`, không gọi ở module-level (tránh side-effect khi import trong tests).
- Hàm `get_settings()` là public API duy nhất.

### Nội dung

```python
"""Đọc cấu hình từ environment variables."""

import os
from dataclasses import dataclass
from dotenv import load_dotenv


@dataclass
class Settings:
    """Cấu hình LLM provider và credentials."""

    provider: str
    model: str
    openai_api_key: str
    openrouter_api_key: str
    openrouter_base_url: str


def get_settings() -> Settings:
    """Đọc và trả về settings từ environment.

    load_dotenv() được gọi tại đây để tránh side-effect
    khi module bị import trong môi trường test.

    Returns:
        Settings object với các giá trị từ .env.
    """
    load_dotenv()
    return Settings(
        provider=os.environ.get("LLM_PROVIDER", "openai").lower(),
        model=os.environ.get("LLM_MODEL", "gpt-4.1-mini"),
        openai_api_key=os.environ.get("OPENAI_API_KEY", ""),
        openrouter_api_key=os.environ.get("OPENROUTER_API_KEY", ""),
        openrouter_base_url=os.environ.get(
            "OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1"
        ),
    )
```

---

## 10. Tạo `src/clinical_agent/llm.py`

### Yêu cầu

- Chỉ một hàm `create_llm()`.
- Dùng `ChatOpenAI` từ `langchain_openai` cho cả hai provider.
- Raise `ValueError` rõ ràng nếu provider sai hoặc thiếu API key.
- `temperature=0` để output ổn định.

### Nội dung

```python
"""Factory function tạo LLM client."""

from langchain_openai import ChatOpenAI

from clinical_agent.config import get_settings


def create_llm() -> ChatOpenAI:
    """Tạo LLM client dựa trên LLM_PROVIDER trong .env.

    Hỗ trợ:
        - openai: Dùng OpenAI API trực tiếp.
        - openrouter: Dùng OpenRouter với base_url tuỳ chỉnh.

    Returns:
        ChatOpenAI instance đã cấu hình.

    Raises:
        ValueError: Nếu provider không hợp lệ hoặc thiếu API key.
    """
    settings = get_settings()

    if settings.provider == "openai":
        if not settings.openai_api_key:
            raise ValueError(
                "OPENAI_API_KEY chưa được đặt. "
                "Copy .env.example thành .env và điền API key."
            )
        return ChatOpenAI(
            model=settings.model,
            api_key=settings.openai_api_key,
            temperature=0,
        )

    if settings.provider == "openrouter":
        if not settings.openrouter_api_key:
            raise ValueError(
                "OPENROUTER_API_KEY chưa được đặt. "
                "Copy .env.example thành .env và điền API key."
            )
        return ChatOpenAI(
            model=settings.model,
            api_key=settings.openrouter_api_key,
            base_url=settings.openrouter_base_url,
            temperature=0,
        )

    raise ValueError(
        f"LLM_PROVIDER='{settings.provider}' không hợp lệ. "
        "Chỉ hỗ trợ 'openai' hoặc 'openrouter'."
    )
```

---

## 11. Tạo `src/clinical_agent/prompts.py`

### Yêu cầu

- Hai constants: `FACT_EXTRACTION_SYSTEM` và `SOAP_GENERATION_SYSTEM`.
- String thường — không phải class, không phải function.
- Ngôn ngữ prompt là tiếng Việt.
- Fact extraction: không tự suy luận, facts phải có `source_turn_ids`, assessment/plan chỉ từ bác sĩ.
- SOAP: chỉ dùng facts được cung cấp, không tạo fact mới, section trống trả list rỗng.

### Nội dung

```python
"""System prompts cho các LLM nodes."""

FACT_EXTRACTION_SYSTEM = """Bạn là hệ thống trích xuất dữ kiện lâm sàng từ hội thoại bác sĩ–bệnh nhân.

Quy tắc bắt buộc:
- Chỉ sử dụng thông tin xuất hiện tường minh trong transcript.
- Không suy luận, không bổ sung triệu chứng, không tự chẩn đoán.
- Không tạo treatment mà bác sĩ không đề cập.
- Giữ nguyên ý nghĩa phủ định (ví dụ: "không sốt", "không ran").
- Assessment và Plan chỉ được lấy từ lời bác sĩ (speaker: doctor).
- Mỗi fact phải liên kết đúng source_turn_ids với turn_id trong transcript.
- Gán fact_id theo dạng: F001, F002, ...
- Trả về đúng structured output theo schema ClinicalFactsOutput."""

SOAP_GENERATION_SYSTEM = """Bạn là hệ thống tạo bản nháp SOAP note từ danh sách clinical facts.

Quy tắc bắt buộc:
- Chỉ sử dụng các facts được cung cấp. Không tạo fact mới.
- Mỗi SOAP item phải liệt kê fact_ids tương ứng.
- Subjective: thông tin bệnh nhân trình bày (chief_complaint, symptom, duration, ...).
- Objective: vital signs và kết quả khám (vital_sign, physical_exam).
- Assessment: chỉ dùng facts có category="assessment".
- Plan: chỉ dùng facts có category="plan".
- Nếu một section không có dữ liệu, trả list rỗng [].
- Không tự điền nội dung còn thiếu.
- Disclaimer bắt buộc: "Bản nháp do AI tạo nhằm hỗ trợ tài liệu hóa. Bác sĩ phải kiểm tra và xác nhận trước khi sử dụng."
- Trả về đúng structured output theo schema SOAPOutput."""
```

---

## 12. Tạo `src/clinical_agent/graph.py`

### Yêu cầu

- `ClinicalAgentState` là `TypedDict` — **không** phải dataclass hay Pydantic model.
- Hai node functions (không phải class).
- Node `generate_soap` chỉ đọc `state["clinical_facts"]`.
- In output ra terminal với `print()` để người học quan sát.
- Gọi validation sau khi nhận LLM output.
- Graph builder rõ ràng: add_node → add_edge → compile.

### Nội dung

```python
"""LangGraph state, nodes và graph builder."""

import json
from typing import TypedDict

from langgraph.graph import StateGraph, START, END

from clinical_agent.llm import create_llm
from clinical_agent.schemas import (
    ClinicalFactsOutput,
    SOAPOutput,
    Transcript,
    validate_fact_references,
    validate_soap_references,
)
from clinical_agent.prompts import FACT_EXTRACTION_SYSTEM, SOAP_GENERATION_SYSTEM


# ---------------------------------------------------------------------------
# State
# ---------------------------------------------------------------------------

class ClinicalAgentState(TypedDict):
    """State được truyền qua các nodes trong LangGraph.

    Mỗi node nhận toàn bộ state và trả về dict chứa
    chỉ các key mà node đó cập nhật.
    """

    transcript: dict           # raw dict từ mock_transcript.json
    clinical_facts: dict | None    # output của extract_clinical_facts
    soap_output: dict | None       # output của generate_soap


# ---------------------------------------------------------------------------
# Node 1: extract_clinical_facts
# ---------------------------------------------------------------------------

def extract_clinical_facts(state: ClinicalAgentState) -> dict:
    """Node 1: Trích xuất clinical facts từ transcript.

    Input:  state["transcript"]
    Output: {"clinical_facts": dict}
    """
    # Tái tạo Transcript object để dùng trong validation
    transcript_obj = Transcript(**state["transcript"])

    # Chuẩn bị nội dung transcript dạng text cho LLM
    transcript_text = "\n".join(
        f"[{seg.turn_id}] {seg.speaker.upper()}: {seg.text}"
        for seg in transcript_obj.segments
    )

    # Lấy LLM với structured output
    llm = create_llm().with_structured_output(ClinicalFactsOutput)

    # Gọi LLM
    result: ClinicalFactsOutput = llm.invoke(
        [
            {"role": "system", "content": FACT_EXTRACTION_SYSTEM},
            {"role": "user", "content": f"Transcript:\n{transcript_text}"},
        ]
    )

    # Grounding validation
    validate_fact_references(result, transcript_obj)

    # In để người học quan sát
    print("\n=== [Node 1] Clinical Facts Extracted ===")
    for fact in result.facts:
        print(f"  [{fact.fact_id}] ({fact.category}) {fact.text}")
        print(f"        source: {fact.source_turn_ids}")

    return {"clinical_facts": result.model_dump()}


# ---------------------------------------------------------------------------
# Node 2: generate_soap
# ---------------------------------------------------------------------------

def generate_soap(state: ClinicalAgentState) -> dict:
    """Node 2: Sinh SOAP note từ clinical facts.

    Input:  state["clinical_facts"]   <- KHÔNG đọc transcript
    Output: {"soap_output": dict}
    """
    # Tái tạo ClinicalFactsOutput để validation
    facts_output = ClinicalFactsOutput(**state["clinical_facts"])

    # Chuẩn bị facts dạng JSON cho LLM
    facts_json = json.dumps(
        state["clinical_facts"], ensure_ascii=False, indent=2
    )

    # Lấy LLM với structured output
    llm = create_llm().with_structured_output(SOAPOutput)

    # Gọi LLM — chỉ truyền facts, không truyền lại transcript
    result: SOAPOutput = llm.invoke(
        [
            {"role": "system", "content": SOAP_GENERATION_SYSTEM},
            {"role": "user", "content": f"Clinical facts:\n{facts_json}"},
        ]
    )

    # Grounding validation
    validate_soap_references(result, facts_output)

    # In để người học quan sát
    print("\n=== [Node 2] SOAP Note Generated ===")
    print(f"  Subjective  : {len(result.subjective)} items")
    print(f"  Objective   : {len(result.objective)} items")
    print(f"  Assessment  : {len(result.assessment)} items")
    print(f"  Plan        : {len(result.plan)} items")
    print(f"  Disclaimer  : {result.disclaimer}")

    return {"soap_output": result.model_dump()}


# ---------------------------------------------------------------------------
# Graph builder
# ---------------------------------------------------------------------------

def build_graph():  # -> CompiledStateGraph (type omitted để tránh import thừa)
    """Xây dựng và compile LangGraph.

    Returns:
        Compiled graph sẵn sàng để invoke.
    """
    builder = StateGraph(ClinicalAgentState)

    builder.add_node("extract_clinical_facts", extract_clinical_facts)
    builder.add_node("generate_soap", generate_soap)

    builder.add_edge(START, "extract_clinical_facts")
    builder.add_edge("extract_clinical_facts", "generate_soap")
    builder.add_edge("generate_soap", END)

    return builder.compile()
```

---

## 13. Tạo `src/clinical_agent/main.py`

### Yêu cầu

- Load `.env` ở đầu file (trước bất kỳ import nào từ `clinical_agent`).
- Đọc và validate transcript bằng Pydantic.
- Invoke graph.
- In kết quả ra terminal.
- Lưu `outputs/result.json`.
- Chạy bằng:

```powershell
# conftest.py KHÔNG áp dụng cho lệnh này — cần set PYTHONPATH thủ công
$env:PYTHONPATH="src"; conda run -n p184-ai1 python -m clinical_agent.main
```

> **Giải thích:** `conftest.py` chỉ được pytest tự động load. Khi chạy script trực tiếp bằng `python -m`, phải set `PYTHONPATH` hoặc dùng editable install.

> **Quan trọng — `parents` index:**
> `main.py` nằm ở `src/clinical_agent/main.py`.
> - `parents[0]` = `src/clinical_agent/`
> - `parents[1]` = `src/`
> - `parents[2]` = project root ✓
>
> Dùng `parents[2]`, **không phải** `parents[3]`.

### Nội dung

```python
"""Entry point — chạy Clinical Documentation Agent."""

import json
import sys
from pathlib import Path

from dotenv import load_dotenv

# Load .env trước khi import bất cứ thứ gì từ clinical_agent
load_dotenv()

from clinical_agent.schemas import Transcript
from clinical_agent.graph import build_graph


# Đường dẫn từ project root
# main.py: src/clinical_agent/main.py
# parents[0] = src/clinical_agent/
# parents[1] = src/
# parents[2] = project root
_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = _ROOT / "data"
OUTPUT_DIR = _ROOT / "outputs"
TRANSCRIPT_FILE = DATA_DIR / "mock_transcript.json"
OUTPUT_FILE = OUTPUT_DIR / "result.json"


def main() -> None:
    """Chạy toàn bộ pipeline từ transcript đến SOAP output."""

    # 1. Đọc và validate transcript
    print(f"\n-> Đọc transcript: {TRANSCRIPT_FILE}")
    if not TRANSCRIPT_FILE.exists():
        print(f"[ERROR] Không tìm thấy file: {TRANSCRIPT_FILE}", file=sys.stderr)
        sys.exit(1)

    raw = json.loads(TRANSCRIPT_FILE.read_text(encoding="utf-8"))
    transcript = Transcript(**raw)  # ValidationError nếu schema sai
    print(f"   Encounter ID : {transcript.encounter_id}")
    print(f"   Language     : {transcript.language}")
    print(f"   Segments     : {len(transcript.segments)}")

    # 2. Build và invoke graph
    print("\n-> Khởi động LangGraph pipeline...")
    graph = build_graph()

    initial_state = {
        "transcript": raw,
        "clinical_facts": None,
        "soap_output": None,
    }

    final_state = graph.invoke(initial_state)

    # 3. Lưu output
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    result = {
        "transcript": final_state["transcript"],
        "clinical_facts": final_state["clinical_facts"],
        "soap_output": final_state["soap_output"],
    }
    OUTPUT_FILE.write_text(
        json.dumps(result, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"\n-> Kết quả đã lưu: {OUTPUT_FILE}")

    # 4. Verify JSON parse
    verify = json.loads(OUTPUT_FILE.read_text(encoding="utf-8"))
    assert "clinical_facts" in verify
    assert "soap_output" in verify
    print("-> JSON parse OK")


if __name__ == "__main__":
    main()
```

### Lưu ý về PYTHONPATH

Vì package nằm trong `src/`, cần set PYTHONPATH trước khi chạy:

```powershell
# Chạy từ thư mục gốc project
$env:PYTHONPATH="src"; conda run -n p184-ai1 python -m clinical_agent.main
```

**Hoặc** cài editable (tùy chọn, ghi rõ trong README):

Tạo `pyproject.toml` tối giản:

```toml
[build-system]
requires = ["setuptools"]
build-backend = "setuptools.backends.legacy:build"

[project]
name = "clinical-agent"
version = "0.1.0"

[tool.setuptools.packages.find]
where = ["src"]
```

Sau đó:

```powershell
conda run -n p184-ai1 python -m pip install -e .
conda run -n p184-ai1 python -m clinical_agent.main
```

---

## 14. Tạo `tests/test_schemas.py`

### Yêu cầu

- Không cần API key.
- Test Pydantic validation và hai hàm grounding validation.
- 11 test functions.

### Nội dung

```python
"""Tests cho Pydantic schemas và grounding validation functions."""

import pytest
from pydantic import ValidationError

from clinical_agent.schemas import (
    Transcript,
    TranscriptSegment,
    ClinicalFact,
    ClinicalFactsOutput,
    SOAPSectionItem,
    SOAPOutput,
    validate_fact_references,
    validate_soap_references,
)


# ---------------------------------------------------------------------------
# TranscriptSegment & Transcript
# ---------------------------------------------------------------------------

def test_transcript_segment_valid():
    seg = TranscriptSegment(turn_id="P01", speaker="patient", text="Ho khan.")
    assert seg.speaker == "patient"


def test_transcript_segment_invalid_speaker():
    with pytest.raises(ValidationError):
        TranscriptSegment(turn_id="X01", speaker="nurse", text="Xin chào.")


def test_transcript_valid():
    t = Transcript(
        encounter_id="ENC-001",
        language="vi",
        segments=[
            TranscriptSegment(turn_id="P01", speaker="patient", text="Ho khan."),
            TranscriptSegment(turn_id="D01", speaker="doctor", text="Không ran."),
        ],
    )
    assert len(t.segments) == 2


# ---------------------------------------------------------------------------
# ClinicalFact & ClinicalFactsOutput
# ---------------------------------------------------------------------------

def test_clinical_fact_valid():
    fact = ClinicalFact(
        fact_id="F001",
        category="symptom",
        text="Ho khan",
        source_turn_ids=["P01"],
    )
    assert fact.category == "symptom"


def test_clinical_fact_invalid_category():
    with pytest.raises(ValidationError):
        ClinicalFact(
            fact_id="F001",
            category="unknown_cat",
            text="Gì đó",
            source_turn_ids=["P01"],
        )


# ---------------------------------------------------------------------------
# SOAPOutput
# ---------------------------------------------------------------------------

def test_soap_output_valid():
    soap = SOAPOutput(
        subjective=[SOAPSectionItem(text="Ho khan 3 ngày.", fact_ids=["F001"])],
        objective=[SOAPSectionItem(text="Nhiệt độ 37.2°C.", fact_ids=["F002"])],
        assessment=[SOAPSectionItem(text="Viêm hô hấp trên.", fact_ids=["F003"])],
        plan=[SOAPSectionItem(text="Theo dõi tại nhà.", fact_ids=["F004"])],
        disclaimer="Bản nháp do AI tạo.",
    )
    assert soap.disclaimer


# ---------------------------------------------------------------------------
# Grounding validation
# ---------------------------------------------------------------------------

def _make_transcript() -> Transcript:
    return Transcript(
        encounter_id="ENC-001",
        language="vi",
        segments=[
            TranscriptSegment(turn_id="P01", speaker="patient", text="Ho khan."),
            TranscriptSegment(turn_id="D01", speaker="doctor", text="Không ran."),
            TranscriptSegment(turn_id="D02", speaker="doctor", text="Viêm hô hấp trên."),
        ],
    )


def test_validate_fact_references_ok():
    transcript = _make_transcript()
    facts = ClinicalFactsOutput(
        facts=[
            ClinicalFact(fact_id="F001", category="symptom", text="Ho khan", source_turn_ids=["P01"]),
            ClinicalFact(fact_id="F002", category="assessment", text="Viêm hô hấp trên", source_turn_ids=["D02"]),
        ]
    )
    validate_fact_references(facts, transcript)  # không raise


def test_validate_fact_references_invalid_turn_id():
    transcript = _make_transcript()
    facts = ClinicalFactsOutput(
        facts=[
            ClinicalFact(fact_id="F001", category="symptom", text="Ho", source_turn_ids=["INVALID"]),
        ]
    )
    with pytest.raises(ValueError, match="không tồn tại"):
        validate_fact_references(facts, transcript)


def test_validate_fact_references_assessment_from_patient():
    transcript = _make_transcript()
    facts = ClinicalFactsOutput(
        facts=[
            ClinicalFact(fact_id="F001", category="assessment", text="Sai", source_turn_ids=["P01"]),
        ]
    )
    with pytest.raises(ValueError, match="không phải của bác sĩ"):
        validate_fact_references(facts, transcript)


def test_validate_soap_references_ok():
    facts = ClinicalFactsOutput(
        facts=[
            ClinicalFact(fact_id="F001", category="symptom", text="Ho khan", source_turn_ids=["P01"]),
            ClinicalFact(fact_id="F002", category="assessment", text="Viêm hô hấp", source_turn_ids=["D01"]),
            ClinicalFact(fact_id="F003", category="plan", text="Theo dõi nhà", source_turn_ids=["D02"]),
        ]
    )
    soap = SOAPOutput(
        subjective=[SOAPSectionItem(text="Ho khan.", fact_ids=["F001"])],
        objective=[],
        assessment=[SOAPSectionItem(text="Viêm hô hấp.", fact_ids=["F002"])],
        plan=[SOAPSectionItem(text="Theo dõi.", fact_ids=["F003"])],
        disclaimer="AI draft.",
    )
    validate_soap_references(soap, facts)  # không raise


def test_validate_soap_references_unknown_fact_id():
    facts = ClinicalFactsOutput(facts=[])
    soap = SOAPOutput(
        subjective=[SOAPSectionItem(text="Gì đó", fact_ids=["F999"])],
        objective=[], assessment=[], plan=[],
        disclaimer="AI draft.",
    )
    with pytest.raises(ValueError, match="không tồn tại"):
        validate_soap_references(soap, facts)
```

---

## 15. Tạo `tests/test_graph_with_fake_llm.py`

### Yêu cầu

- Không cần API key.
- Monkeypatch `create_llm` trong module `clinical_agent.graph`.
- Fake LLM trả Pydantic output cố định.
- 3 test functions.

> **Lưu ý về spy test:** Không nên monkeypatch `generate_soap` trực tiếp trên module sau khi `build_graph()` đã chạy, vì LangGraph lưu tham chiếu hàm lúc `add_node()`. Thay vào đó, kiểm tra kết quả đầu ra của `generate_soap` (state sau invoke) để verify behavior — đây là approach an toàn và ổn định hơn.

### Nội dung

```python
"""Tests cho LangGraph graph flow, dùng fake LLM — không cần API key."""

import json
import pytest

from clinical_agent.schemas import (
    ClinicalFactsOutput,
    ClinicalFact,
    SOAPOutput,
    SOAPSectionItem,
)


# ---------------------------------------------------------------------------
# Fixtures: dữ liệu giả lập
# ---------------------------------------------------------------------------

MOCK_TRANSCRIPT_DICT = {
    "encounter_id": "ENC-001",
    "language": "vi",
    "segments": [
        {"turn_id": "P01", "speaker": "patient", "text": "Ho khan ba ngày."},
        {"turn_id": "D01", "speaker": "doctor", "text": "Nhiệt độ 37.2°C. Không ran."},
        {"turn_id": "D02", "speaker": "doctor", "text": "Viêm hô hấp trên. Theo dõi nhà."},
    ],
}

FAKE_FACTS = ClinicalFactsOutput(
    facts=[
        ClinicalFact(fact_id="F001", category="symptom", text="Ho khan", source_turn_ids=["P01"]),
        ClinicalFact(fact_id="F002", category="duration", text="Ba ngày", source_turn_ids=["P01"]),
        ClinicalFact(fact_id="F003", category="vital_sign", text="Nhiệt độ 37.2°C", source_turn_ids=["D01"]),
        ClinicalFact(fact_id="F004", category="physical_exam", text="Phổi không ran", source_turn_ids=["D01"]),
        ClinicalFact(fact_id="F005", category="assessment", text="Viêm đường hô hấp trên", source_turn_ids=["D02"]),
        ClinicalFact(fact_id="F006", category="plan", text="Theo dõi tại nhà, tái khám nếu khó thở", source_turn_ids=["D02"]),
    ]
)

FAKE_SOAP = SOAPOutput(
    subjective=[
        SOAPSectionItem(text="Ho khan ba ngày.", fact_ids=["F001", "F002"]),
    ],
    objective=[
        SOAPSectionItem(text="Nhiệt độ 37.2°C. Phổi không ran.", fact_ids=["F003", "F004"]),
    ],
    assessment=[
        SOAPSectionItem(text="Viêm đường hô hấp trên.", fact_ids=["F005"]),
    ],
    plan=[
        SOAPSectionItem(text="Theo dõi tại nhà.", fact_ids=["F006"]),
    ],
    disclaimer=(
        "Bản nháp do AI tạo nhằm hỗ trợ tài liệu hóa. "
        "Bác sĩ phải kiểm tra và xác nhận trước khi sử dụng."
    ),
)


# ---------------------------------------------------------------------------
# Fake LLM
# ---------------------------------------------------------------------------

class _FakeLLM:
    """Stub LLM trả output cố định. Không gọi API."""

    def __init__(self, fixed_output):
        self._output = fixed_output

    def invoke(self, messages):
        return self._output

    def with_structured_output(self, schema):
        # Trả self vì invoke() đã trả đúng Pydantic object
        return self


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

def test_full_graph_flow(monkeypatch):
    """Graph đi đúng luồng transcript -> facts -> SOAP."""
    call_count = [0]

    def fake_create_llm():
        call_count[0] += 1
        # Lần 1: extract_clinical_facts -> FAKE_FACTS
        # Lần 2: generate_soap -> FAKE_SOAP
        if call_count[0] == 1:
            return _FakeLLM(FAKE_FACTS)
        return _FakeLLM(FAKE_SOAP)

    import clinical_agent.graph as graph_module
    monkeypatch.setattr(graph_module, "create_llm", fake_create_llm)

    from clinical_agent.graph import build_graph

    graph = build_graph()
    final_state = graph.invoke(
        {
            "transcript": MOCK_TRANSCRIPT_DICT,
            "clinical_facts": None,
            "soap_output": None,
        }
    )

    # Verify clinical_facts
    assert final_state["clinical_facts"] is not None
    facts = ClinicalFactsOutput(**final_state["clinical_facts"])
    assert len(facts.facts) == 6
    assert facts.facts[0].fact_id == "F001"

    # Verify soap_output
    assert final_state["soap_output"] is not None
    soap = SOAPOutput(**final_state["soap_output"])
    assert len(soap.assessment) == 1
    assert "F005" in soap.assessment[0].fact_ids


def test_generate_soap_node_uses_only_clinical_facts(monkeypatch):
    """Node generate_soap nhận clinical_facts và sinh đúng SOAP output.

    Verify gián tiếp: SOAP output chứa fact_ids từ clinical_facts,
    không chứa nội dung hallucinate từ transcript.
    """
    call_count = [0]

    def fake_create_llm():
        call_count[0] += 1
        if call_count[0] == 1:
            return _FakeLLM(FAKE_FACTS)
        return _FakeLLM(FAKE_SOAP)

    import clinical_agent.graph as graph_module
    monkeypatch.setattr(graph_module, "create_llm", fake_create_llm)

    from clinical_agent.graph import build_graph
    graph = build_graph()
    final_state = graph.invoke(
        {
            "transcript": MOCK_TRANSCRIPT_DICT,
            "clinical_facts": None,
            "soap_output": None,
        }
    )

    soap = SOAPOutput(**final_state["soap_output"])
    facts = ClinicalFactsOutput(**final_state["clinical_facts"])
    fact_ids_in_output = {f.fact_id for f in facts.facts}

    # Tất cả fact_ids trong SOAP phải xuất phát từ clinical_facts
    for section in [soap.subjective, soap.objective, soap.assessment, soap.plan]:
        for item in section:
            for fid in item.fact_ids:
                assert fid in fact_ids_in_output, (
                    f"SOAP tham chiếu fact_id '{fid}' không có trong clinical_facts"
                )
    # create_llm được gọi đúng 2 lần (1 lần mỗi node)
    assert call_count[0] == 2


def test_output_json_serializable():
    """Output có thể serialize sang JSON không lỗi."""
    result = {
        "transcript": MOCK_TRANSCRIPT_DICT,
        "clinical_facts": FAKE_FACTS.model_dump(),
        "soap_output": FAKE_SOAP.model_dump(),
    }
    serialized = json.dumps(result, ensure_ascii=False)
    parsed = json.loads(serialized)
    assert parsed["clinical_facts"]["facts"][0]["fact_id"] == "F001"
    assert parsed["soap_output"]["disclaimer"] != ""
```

---

## 15b. Tạo `conftest.py` ở project root (bắt buộc)

Để pytest tự tìm thấy package `clinical_agent` mà không cần nhớ set `PYTHONPATH` thủ công, tạo file `conftest.py` ở root:

```python
# conftest.py (ở project root, cùng cấp với src/ và tests/)
"""pytest configuration — thêm src/ vào sys.path tự động."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "src"))
```

Sau đó chạy pytest **không cần** set PYTHONPATH:

```powershell
conda run -n p184-ai1 python -m pytest tests/ -v
```

Cũng cập nhật cây thư mục ở Bước 2 để thêm `conftest.py` vào root.

---

## 16. Tạo `README.md`

README phải viết **theo hướng học thuật**, dành cho người đang học LangGraph. Bao gồm đầy đủ các section:

1. **Giới thiệu ngắn** (2-3 câu về mục đích học tập)
2. **Project flow** — diagram text + giải thích từng bước
3. **LangGraph concepts** — giải thích State, Node, Edge cho người mới
4. **File responsibilities** — bảng ngắn mô tả vai trò mỗi file
5. **Setup** — cài requirements
6. **OpenAI config** — ví dụ `.env`
7. **OpenRouter config** — ví dụ `.env` với `LLM_PROVIDER=openrouter`
8. **Run** — lệnh chạy kèm giải thích về `conftest.py`
9. **Output** — mô tả `outputs/result.json`
10. **Current limitations** — liệt kê đúng từ spec (STT, HITL, RAG, ICD, ...)
11. **Future roadmap** — liệt kê đúng từ spec, không implement

---

## 17. Chạy tests

```powershell
# Từ thư mục gốc project (conftest.py tự set sys.path)
conda run -n p184-ai1 python -m pytest tests/ -v
```

**Expected — 14 tests PASSED:**

```
tests/test_schemas.py::test_transcript_segment_valid PASSED
tests/test_schemas.py::test_transcript_segment_invalid_speaker PASSED
tests/test_schemas.py::test_transcript_valid PASSED
tests/test_schemas.py::test_clinical_fact_valid PASSED
tests/test_schemas.py::test_clinical_fact_invalid_category PASSED
tests/test_schemas.py::test_soap_output_valid PASSED
tests/test_schemas.py::test_validate_fact_references_ok PASSED
tests/test_schemas.py::test_validate_fact_references_invalid_turn_id PASSED
tests/test_schemas.py::test_validate_fact_references_assessment_from_patient PASSED
tests/test_schemas.py::test_validate_soap_references_ok PASSED
tests/test_schemas.py::test_validate_soap_references_unknown_fact_id PASSED
tests/test_graph_with_fake_llm.py::test_full_graph_flow PASSED
tests/test_graph_with_fake_llm.py::test_generate_soap_node_uses_only_clinical_facts PASSED
tests/test_graph_with_fake_llm.py::test_output_json_serializable PASSED

14 passed
```

Tất cả 14 tests phải **PASSED** mà không cần API key.

---

## 18. Verification checklist cuối

| # | Checklist | Cách verify |
|---|-----------|-------------|
| 1 | Python 3.11 trong `p184-ai1` | `conda run -n p184-ai1 python --version` |
| 2 | Packages cài thành công | `conda run -n p184-ai1 python -c "import langgraph; print('OK')"` |
| 3 | Cây thư mục đúng spec (gồm `conftest.py`) | Liệt kê files, đối chiếu với Bước 2 |
| 4 | `mock_transcript.json` parse đúng | `conda run -n p184-ai1 python -c "import json; print(json.load(open('data/mock_transcript.json')))"` |
| 5 | 14 tests PASSED, không cần PYTHONPATH | `conda run -n p184-ai1 python -m pytest tests/ -v` |
| 6 | `_ROOT` trỏ đúng project root | Chạy `python -c "from pathlib import Path; print(Path('src/clinical_agent/main.py').resolve().parents[2])"`  và so sánh với thư mục gốc project |
| 7 | Chạy main.py thành công (nếu có API key) | `$env:PYTHONPATH="src"; conda run -n p184-ai1 python -m clinical_agent.main` |
| 8 | `.env` không được commit | Kiểm tra `.gitignore` có dòng `.env` |
| 9 | Không có API key trong source | Tìm kiếm `sk-` trong `src/` — phải rỗng |
| 10 | `outputs/.gitkeep` tồn tại | `Test-Path outputs/.gitkeep` → True |
| 11 | README có đủ 11 sections | Đọc README |

---

## 19. Final report format

Sau khi hoàn thành tất cả bước, báo cáo theo format:

```
## Files created
[cây thư mục với tất cả files]

## How the flow works
main() -> build_graph() -> invoke(initial_state)
  -> Node 1 extract_clinical_facts: đọc transcript, gọi LLM, validate grounding, trả clinical_facts
  -> Node 2 generate_soap: đọc clinical_facts (không đọc transcript), gọi LLM, validate grounding, trả soap_output
  -> main() lưu outputs/result.json

## Provider switching
Đổi LLM_PROVIDER=openai | openrouter trong file .env
OpenAI dùng OPENAI_API_KEY, OpenRouter dùng OPENROUTER_API_KEY + OPENROUTER_BASE_URL

## Commands executed
[liệt kê các command đã chạy và output tóm tắt]

## Test result
14/14 tests PASSED (không cần API key)

## Demo output
[nếu có API key: in vài clinical facts và SOAP items mẫu]
[nếu không có API key: "Demo thật chưa chạy do không có credentials."]

## Important simplifications (cố tình)
- Không có audio/STT
- Không có HITL/checkpoint/interrupt
- Không có RAG/ICD/vector database
- Không có missing-field loop
- Không có repair/verification loop
- Không có negation resolver riêng
- Không có FastAPI/Web UI
- Không có database
```

---

## Tóm tắt thứ tự thực thi (19 bước)

```
Bước 1  → Verify conda env p184-ai1 + Python 3.11
Bước 2  → Tạo cấu trúc thư mục (gồm conftest.py ở root)
Bước 3  → requirements.txt        [người dùng tự cài]
Bước 4  → .env.example
Bước 5  → .gitignore
Bước 6  → data/mock_transcript.json
Bước 7  → src/clinical_agent/__init__.py
Bước 8  → src/clinical_agent/schemas.py     ← Pydantic models + 2 validators
Bước 9  → src/clinical_agent/config.py      ← dataclass Settings, load_dotenv() trong get_settings()
Bước 10 → src/clinical_agent/llm.py         ← create_llm() factory
Bước 11 → src/clinical_agent/prompts.py     ← 2 system prompt constants
Bước 12 → src/clinical_agent/graph.py       ← TypedDict state + 2 nodes + builder
Bước 13 → src/clinical_agent/main.py        ← entry point (_ROOT = parents[2])
Bước 14 → tests/test_schemas.py             ← 11 tests
Bước 15 → tests/test_graph_with_fake_llm.py ← 3 tests (test_generate_soap_node_uses_only_clinical_facts)
Bước 15b→ conftest.py ở root               ← sys.path tự động cho pytest
Bước 16 → README.md
Bước 17 → Chạy tests: 14/14 PASSED (không cần PYTHONPATH)
Bước 18 → Final verification checklist (11 mục)
Bước 19 → Final report
```
