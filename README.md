# Clinical Documentation Agent: Milestone 3

Dự án này minh họa cách nâng cấp Clinical Documentation Agent với kiểm tra độ đầy đủ của hồ sơ bệnh án (Completeness Check), vòng làm rõ câu hỏi giả lập (Mock Doctor Clarification Loop) và gợi ý mã ICD từ catalog giả lập (Mock ICD Retrieval) bằng **LangGraph** và **Pydantic v2**.

---

## 1. Project Flow

```text
Transcript JSON
      ↓
LLM 1: extract enriched clinical facts (concept, assertion, temporality, evidence)
      ↓
Python: validate evidence & doctor source rules
      ↓
Python: detect missing fields từ completeness template
      ↓
      ├── Không thiếu blocking
      │       ↓
      │   LLM 2: generate SOAP note từ clinical facts (chỉ đọc facts)
      │       ↓
      │   Python: retrieve mock ICD candidates từ doctor Assessment
      │       ↓
      │      END (completed)
      │
      └── Có missing field blocking
              ↓
          LLM 3: generate clarification questions
              ↓
          Có mock doctor answers?
              ├── Có
              │    ↓
              │ Append doctor turns vào transcript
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
| **LLM Nodes** | Generative Reasoning | Trích xuất clinical facts, sinh câu hỏi clarification, tổng hợp SOAP note. |
| **Python Rules** | Deterministic Validation | kiểm tra grounding quotes, detect missing fields, rẽ nhánh đồ thị (routing), append mock doctor turns, tìm kiếm ICD candidates. |
| **Doctor Responsibility** | Human Approval | Cung cấp thông tin bổ sung khi thiếu, duyệt SOAP nháp và xác nhận mã ICD gợi ý. |

---

## 3. Khái niệm `not mentioned != negated`

- **Trường hợp chưa đề cập (`not mentioned`)**: Transcript không hề nhắc đến thông tin (ví dụ: không hỏi về dị ứng). Completeness detector nhận diện đây là missing field (warning).
- **Trường hợp phủ định (`negated`)**: Bệnh nhân trả lời *"Tôi không dị ứng với thuốc nào"*. LLM trích xuất `ClinicalFact` có `category="allergy"`, `assertion="negated"`. Việc này thỏa mãn quy tắc thông tin đã được ghi nhận, không bị coi là missing field.

---

## 4. Setup & Kiểm thử (Unit Tests)

Sử dụng môi trường Conda `p184-ai1`:

```powershell
# Chạy toàn bộ unit & integration tests (không cần API key)
conda run -n p184-ai1 python -m pytest tests/ -v
```

---

## 5. Chạy đơn lẻ 1 Case (CLI)

Case hoàn chỉnh không cần clarification:

```powershell
$env:PYTHONPATH="src"
conda run -n p184-ai1 python -m clinical_agent.main `
  --input data/cases/case_010_icd_match.json `
  --output outputs/case_010_result.json `
  --completeness-template data/completeness/general_outpatient_v1.json `
  --icd-catalog data/icd/mock_icd_catalog.json
```

Case có vòng mock doctor clarification:

```powershell
$env:PYTHONPATH="src"
conda run -n p184-ai1 python -m clinical_agent.main `
  --input data/cases/case_006_missing_assessment_plan.json `
  --clarifications data/clarifications/case_006_missing_assessment_plan.json `
  --output outputs/case_006_result.json `
  --completeness-template data/completeness/general_outpatient_v1.json `
  --icd-catalog data/icd/mock_icd_catalog.json `
  --max-clarification-rounds 1
```

---

## 6. Chạy Batch Evaluation (CLI)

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

---

## 7. Mock Data Disclaimer

> [!IMPORTANT]
> Dữ liệu transcript, completeness template và mã ICD trong milestone này là dữ liệu giả lập (mock/synthetic) phục vụ cho mục đích học thuật và minh họa kỹ thuật. Mọi mã ICD gợi ý luôn có thuộc tính `requires_doctor_confirmation=true` và tuyệt đối không sử dụng cho quyết định lâm sàng hay thanh toán thực tế.

---

## 8. Current Limitations

- **Mock Clarification**: Dùng tập tin JSON mock chứ chưa hỗ trợ giao diện pause/resume thực sự với người dùng thực.
- **Giới hạn vòng lặp**: Cố định tối đa 1 vòng clarification để bảo đảm không lặp vô tận.
- **ICD Search đơn giản**: Dùng matching kết hợp substring và Jaccard/Sequence ratio từ catalog mock nhỏ, chưa có vector embedding hay full ICD database.
- **Chưa Verify Semantic SOAP**: Chưa có Claim-level verifier kiểm tra từng khẳng định trong SOAP.

---

## 9. Định hướng Milestone 4

Dựa trên kết quả thực tế thu thập từ evaluation:
- Nếu cần tương tác thực tế với bác sĩ ➔ **Milestone 4: LangGraph Interrupt, Checkpoint & Review UI**.
- Nếu SOAP vẫn còn tình trạng bịa thông tin ➔ **Milestone 4: Claim-level Verification & Repair Routing**.
