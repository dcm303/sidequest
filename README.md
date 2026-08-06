# Clinical Documentation Agent: Milestone 3.1 & ICD Retrieval Optimization

Dự án này minh họa cách nâng cấp Clinical Documentation Agent hỗ trợ định dạng transcript thực tế (`.txt` tiếng Việt), tích hợp bộ danh mục chuẩn ICD-10 Việt Nam (15,843 bản ghi) bằng **Hybrid Search (SQLite FTS5 + Dense Vector Embeddings `intfloat/multilingual-e5-small` với Reciprocal Rank Fusion)**, mở rộng phân loại clinical facts (`past_medical_history`, `social_history`, `investigation`, `assessment_type`) và tuân thủ các quy tắc an toàn mã hóa y tế theo **LangGraph** và **Pydantic v2**.

---

## 1. Project Flow (Milestone 3.1 Graph Topology)

```text
Transcript (.txt hoặc .json)
      ↓
LLM Node 1: extract enriched clinical facts & assessment_type
      ↓
Python: validate grounding quotes & doctor source rules
      ↓
Python: detect missing fields từ completeness template (investigation thỏa mãn plan)
      ↓
      ├── Không thiếu blocking field
      │       ↓
      │   LLM Node 5: generate SOAP note từ clinical facts (chỉ đọc facts)
      │       ↓
      │   Python Node 6: assess ICD eligibility (xét confirmed_diagnosis / working_diagnosis)
      │       ├── Status = "eligible"
      │       │      ↓
      │       │   Python Node 7: retrieve ICD-10 candidates via Hybrid Lexical + Dense RRF Index (lọc safety flags)
      │       │      ↓
      │       │   END (completed)
      │       │
      │       └── Status = "not_codable" / "no_assessment"
      │              ↓
      │           Python Node 8: complete without ICD suggestions
      │              ↓
      │           END (completed)
      │
      └── Có missing field blocking
              ↓
          LLM Node 3: generate clarification questions
              ↓
          Có mock doctor answers?
              ├── Có
              │    ↓
              │ Append doctor turns (DCL01...) vào transcript
              │    ↓
              │ Re-run extraction & completeness check (tối đa 1 vòng)
              │
              └── Không / vẫn thiếu sau giới hạn
                   ↓
               Finish incomplete (soap = null, icd = null) → END
```

---

## ⚡ Quick Start (Chạy Pipeline Hoàn Chỉnh Đơn Giản)

Để chạy nhanh toàn bộ pipeline xử lý 1 transcript khám bệnh (`.txt` hoặc `.json`) ra SOAP note và gợi ý mã ICD-10 (Hybrid RRF):

```powershell
$env:PYTHONPATH="src"
python -m clinical_agent.main --input data/mock_data/transcripts_txt/ENC-001.txt --output outputs/result_ENC001.json
```

Lệnh trên sẽ tự động:
1. Parse transcript tiếng Việt.
2. Tự động kiểm tra & nạp 2 chỉ mục ICD-10 (SQLite FTS5 + Dense Vector Embeddings `e5-small`).
3. Chạy qua toàn bộ 8 LangGraph Nodes và xuất file `outputs/result_ENC001.json` chứa đầu ra của từng Node.

---

## 2. Phân biệt các loại Logic & Trách nhiệm

| Thành phần | Loại Logic | Nhiệm vụ |
|---|---|---|
| **LLM Nodes** | Generative Reasoning | Trích xuất clinical facts, gán `assessment_type`, sinh câu hỏi clarification, tổng hợp SOAP note. |
| **Python Rules** | Deterministic Validation | kiểm tra grounding quotes, detect missing fields, rẽ nhánh đồ thị (routing), tra cứu Hybrid Lexical FTS5 + Dense Vector ICD-10, áp dụng các bộ lọc an toàn mã hóa y tế (`mortality_only`, `not_allowed_as_primary`, `requires_more_specific_code`...). |
| **Doctor Responsibility** | Human Approval | Cung cấp thông tin bổ sung khi thiếu, duyệt SOAP nháp và xác nhận mã ICD gợi ý (`requires_doctor_confirmation=True`). |

---

## 3. Khái niệm `not mentioned != negated` & ICD Eligibility

- **Trường hợp chưa đề cập (`not mentioned`)**: Transcript không đề cập thông tin (ví dụ: dị ứng). Completeness detector nhận diện đây là missing field (warning).
- **Trường hợp phủ định (`negated`)**: Bệnh nhân trả lời *"Tôi không dị ứng với thuốc nào"*. LLM trích xuất `ClinicalFact` có `category="allergy"`, `assertion="negated"`, thỏa mãn quy tắc thông tin đã được ghi nhận.
- **ICD Eligibility Criteria**:
  - `confirmed_diagnosis` / `working_diagnosis`: Thỏa mãn điều kiện tra cứu ICD.
  - `differential` / `undifferentiated`: Không đủ điều kiện cấp mã ICD chính thức (`not_codable`), hệ thống chủ động từ chối tra cứu mã để đảm bảo an toàn lâm sàng.

---

## 4. Setup & Kiểm thử Unit Tests

Sử dụng môi trường Conda `p184-ai1`:

```powershell
$env:PYTHONPATH="src"
$env:PYTHONIOENCODING="utf-8"
conda run -n p184-ai1 pytest -v --basetemp=temp_pytest
```

---

## 5. Các Lệnh CLI & Hướng dẫn thực thi

### 5.1 Xây dựng SQLite FTS5 Index cho Catalog ICD-10 Việt Nam (15,843 records)

```powershell
$env:PYTHONPATH="src"
$env:PYTHONIOENCODING="utf-8"
conda run -n p184-ai1 python -m clinical_agent.icd_index `
  --source data/icd10/processed/icd10_vi.jsonl `
  --output data/icd10/index/icd10_fts.db
```

### 5.2 Xây dựng Dense Vector Embeddings Index (`e5-small` 384-dim)

```powershell
$env:PYTHONPATH="src"
$env:PYTHONIOENCODING="utf-8"
conda run -n p184-ai1 python -c "from clinical_agent.icd_dense import build_icd_dense_index; build_icd_dense_index('data/icd10/processed/icd10_vi.jsonl', 'data/icd10/index')"
```

### 5.3 Chạy Pipeline trên 1 Transcript Thực tế (`.txt` hoặc `.json`)

```powershell
$env:PYTHONPATH="src"
$env:PYTHONIOENCODING="utf-8"
conda run -n p184-ai1 python -m clinical_agent.main `
  --input data/mock_data/transcripts_txt/ENC-001.txt `
  --output outputs/real_data/ENC-001.json `
  --completeness-template data/completeness/general_outpatient_v1.json `
  --icd-jsonl data/icd10/processed/icd10_vi.jsonl `
  --icd-index data/icd10/index/icd10_fts.db
```

Output JSON thu được tại `outputs/real_data/ENC-001.json` sẽ chứa đầy đủ thông tin từng Node:
- `"clinical_facts"`: Danh sách facts được trích xuất từ Node 1.
- `"missing_fields"` & `"clarification_questions"`: Kết quả từ Node 2 & 3.
- `"soap_output"`: SOAP note tổng hợp từ Node 5.
- `"icd_eligibility"`: Kết quả đánh giá tính đủ điều kiện gán mã từ Node 6.
- `"icd_suggestions"`: Danh sách mã gợi ý từ Node 7 (sử dụng thuật toán sản phẩm **Hybrid RRF**).

### 5.4 Chạy ICD Retrieval Benchmark 6 Stage

```powershell
$env:PYTHONPATH="src"
$env:PYTHONIOENCODING="utf-8"
conda run -n p184-ai1 python -m clinical_agent.icd_benchmark `
  --benchmark data/evaluation/icd_retrieval_benchmark.json `
  --icd-index outputs/icd_retrieval/icd_fts.db `
  --retriever stage_4_hybrid_rrf `
  --output outputs/icd_retrieval/stage_4_hybrid_rrf.json
```

*Các tùy chọn `--retriever`: `baseline`, `stage_1_lexical`, `stage_2_lexical_safety`, `stage_3_dense`, `stage_4_hybrid_rrf`, `stage_5_reranker`.*

---

## 6. Regulatory & Safety Disclaimer

> [!IMPORTANT]
> Toàn bộ gợi ý mã ICD-10 được xuất ra với mục đích hỗ trợ tra cứu tham khảo cho bác sĩ. Hệ thống tự động đặt cờ `requires_doctor_confirmation=True` trên từng ứng viên ICD. Tuyệt đối không tự động đẩy mã vào hồ sơ thanh toán Bảo hiểm Y tế (BHYT) mà không qua xác nhận lâm sàng chuyên môn của bác sĩ điều trị.

---

## 7. Current Limitations & Roadmap

- **Mock Clarification UI**: Dùng tập file JSON phản hồi giả lập thay cho luồng Pause/Resume UI tương tác trực tiếp.
- **Single-Turn Limitation**: Giới hạn tối đa 1 vòng hỏi làm rõ thông tin bổ sung.
- **Thử nghiệm trên bộ dữ liệu đa dạng**: Đã kiểm thử thành công trên 24 kịch bản khám ngoại trú mẫu và 15,843 mã ICD-10 tiếng Việt.
