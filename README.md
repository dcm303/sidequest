# Clinical Documentation Agent: Milestone 3.1

Dự án này minh họa cách nâng cấp Clinical Documentation Agent hỗ trợ định dạng transcript thực tế (`.txt` tiếng Việt), tích hợp bộ danh mục chuẩn ICD-10 Việt Nam (15,843 bản ghi) bằng SQLite FTS5 Full-Text Search, mở rộng phân loại clinical facts (`past_medical_history`, `social_history`, `investigation`, `assessment_type`) và tuân thủ các quy tắc an toàn mã hóa y tế theo **LangGraph** và **Pydantic v2**.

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
      │       │   Python Node 7: retrieve ICD-10 candidates via SQLite FTS5 index (lọc safety flags)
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

## 2. Phân biệt các loại Logic & Trách nhiệm

| Thành phần | Loại Logic | Nhiệm vụ |
|---|---|---|
| **LLM Nodes** | Generative Reasoning | Trích xuất clinical facts, gán `assessment_type`, sinh câu hỏi clarification, tổng hợp SOAP note. |
| **Python Rules** | Deterministic Validation | kiểm tra grounding quotes, detect missing fields, rẽ nhánh đồ thị (routing), tra cứu SQLite FTS5 ICD-10, áp dụng các bộ lọc an toàn mã hóa y tế (`mortality_only`, `not_allowed_as_primary`, `requires_more_specific_code`...). |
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
conda run -n p184-ai1 python -m pytest tests/ -v --basetemp=temp_pytest
```

---

## 5. Các Lệnh CLI (Milestone 3.1)

### 5.1 Xây dựng SQLite FTS5 Index cho Catalog ICD-10 Việt Nam (15,843 records)

```powershell
$env:PYTHONPATH="src"
$env:PYTHONIOENCODING="utf-8"
conda run -n p184-ai1 python -m clinical_agent.icd_index `
  --source data/icd10/processed/icd10_vi.jsonl `
  --output data/icd10/index/icd10_fts.db
```

### 5.2 Validate Bộ Dữ liệu Transcript Thực tế (.txt)

```powershell
$env:PYTHONPATH="src"
$env:PYTHONIOENCODING="utf-8"
conda run -n p184-ai1 python -m clinical_agent.validate_dataset `
  --input-dir data/mock_data/transcripts_txt `
  --output outputs/dataset_validation.json
```

### 5.3 Chạy Pipeline trên 1 Transcript Thực tế (`.txt`)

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

### 5.4 Chạy Pipeline Tương thích Ngược với File Transcript (`.json`)

```powershell
$env:PYTHONPATH="src"
$env:PYTHONIOENCODING="utf-8"
conda run -n p184-ai1 python -m clinical_agent.main `
  --input data/cases/case_001_happy_path.json `
  --output outputs/backward_compatibility.json
```

### 5.5 Chạy Batch Evaluation

```powershell
$env:PYTHONPATH="src"
$env:PYTHONIOENCODING="utf-8"
conda run -n p184-ai1 python -m clinical_agent.evaluate `
  --cases-dir data/cases `
  --clarifications-dir data/clarifications `
  --expectations data/evaluation_expectations.json `
  --completeness-template data/completeness/general_outpatient_v1.json `
  --icd-jsonl data/icd10/processed/icd10_vi.jsonl `
  --icd-index data/icd10/index/icd10_fts.db `
  --outputs-dir outputs/cases `
  --summary outputs/evaluation_summary.json
```

---

## 6. Regulatory & Safety Disclaimer

> [!IMPORTANT]
> Toàn bộ gợi ý mã ICD-10 được xuất ra với mục đích hỗ trợ tra cứu tham khảo cho bác sĩ. Hệ thống tự động đặt cờ `requires_doctor_confirmation=True` trên từng ứng viên ICD. Tuyệt đối không tự động đẩy mã vào hồ sơ thanh toán Bảo hiểm Y tế (BHYT) mà không qua xác nhận lâm sàng chuyên môn của bác sĩ điều trị.

---

## 7. Current Limitations & Roadmap

- **Mock Clarification UI**: Dùng tập file JSON phản hồi giả lập thay cho luồng Pause/Resume UI tương tác trực tiếp.
- **Single-Turn Limitation**: Giới hạn tối đa 1 vòng hỏi làm rõ thông tin bổ sung.
- **Thử nghiệm trên bộ dữ liệu đa dạng**: Đã kiểm thử thành công trên 24 kịch bản khám ngoại trú mẫu và 15,843 mã ICD-10 tiếng Việt.
