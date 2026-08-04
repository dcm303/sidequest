# Clinical Documentation Agent: Minimal Vertical Slice

Dự án này là một ví dụ học thuật tối giản minh họa cách xây dựng pipeline xử lý tài liệu y tế sử dụng LangGraph và Pydantic v2 trong Python.
Mục tiêu là trích xuất dữ kiện lâm sàng (Clinical Facts) từ đoạn thoại bác sĩ - bệnh nhân và tự động tạo bản nháp ghi chú SOAP (SOAP Note).

---

## 1. Project Flow

```text
[ mock_transcript.json ]
          │
          ▼
   Node 1: extract_clinical_facts (Gọi LLM + validate turn_ids)
          │
          ▼
   Node 2: generate_soap (Chỉ đọc clinical_facts, gọi LLM + validate fact_ids)
          │
          ▼
   [ outputs/result.json ]
```

1. **Input**: Đọc file JSON transcript thoại giữa bác sĩ và bệnh nhân.
2. **Node 1 (`extract_clinical_facts`)**: Đọc transcript, gọi LLM trích xuất danh sách các `ClinicalFact` kèm `source_turn_ids`. Sau đó thực hiện grounding validation.
3. **Node 2 (`generate_soap`)**: Đọc duy nhất `clinical_facts` từ State (không đọc lại transcript), gọi LLM tổng hợp SOAP note kèm theo `fact_ids` tham chiếu. Sau đó thực hiện grounding validation.
4. **Output**: Lưu kết quả cuối cùng dạng JSON vào `outputs/result.json`.

---

## 2. Khái niệm LangGraph chính

- **State (`ClinicalAgentState`)**: Một `TypedDict` đóng vai trò làm bộ nhớ trung tâm đi qua tất cả các nodes. Mỗi node cập nhật một số keys nhất định trong State.
- **Node**: Các hàm Python thuần xử lý logic nghiệp vụ. Trong project này gồm 2 nodes: `extract_clinical_facts` và `generate_soap`.
- **Edge**: Xác định luồng chuyển tiếp giữa các nodes (`START` ➔ `extract_clinical_facts` ➔ `generate_soap` ➔ `END`).

---

## 3. Vai trò các Files (File Responsibilities)

| File | Vai trò |
|---|---|
| `src/clinical_agent/schemas.py` | Định nghĩa Pydantic models & 2 hàm grounding validation Python thuần |
| `src/clinical_agent/config.py` | Dataclass `Settings` đọc cấu hình từ file `.env` |
| `src/clinical_agent/llm.py` | Factory function `create_llm()` linh hoạt cho OpenAI / OpenRouter |
| `src/clinical_agent/prompts.py` | System prompt constants cho Fact Extraction và SOAP Generation |
| `src/clinical_agent/graph.py` | Định nghĩa `ClinicalAgentState`, 2 nodes và xây dựng LangGraph |
| `src/clinical_agent/main.py` | Entry point đọc transcript, chạy graph và xuất `result.json` |
| `tests/test_schemas.py` | 11 unit tests kiểm tra validation logic |
| `tests/test_graph_with_fake_llm.py` | 3 integration tests kiểm tra luồng LangGraph với Fake LLM |

---

## 4. Setup & Cài đặt

Sử dụng môi trường Conda `p184-ai1`:

```powershell
conda run -n p184-ai1 python -m pip install -r requirements.txt
```

---

## 5. Cấu hình OpenAI

Tạo file `.env` từ `.env.example`:

```env
LLM_PROVIDER=openai
LLM_MODEL=gpt-4.1-mini
OPENAI_API_KEY=sk-proj-...
```

---

## 6. Cấu hình OpenRouter

Nêu muốn dùng OpenRouter, cấu hình `.env` như sau:

```env
LLM_PROVIDER=openrouter
LLM_MODEL=openai/gpt-4.1-mini
OPENROUTER_API_KEY=sk-or-v1-...
OPENROUTER_BASE_URL=https://openrouter.ai/api/v1
```

---

## 7. Cách chạy Demo (Execution)

Vì gói nguồn nằm trong thư mục `src/`, bạn cần đặt biến môi trường `PYTHONPATH` khi chạy:

```powershell
$env:PYTHONPATH="src"; conda run -n p184-ai1 python -m clinical_agent.main
```

---

## 8. Cấu trúc Output (`outputs/result.json`)

File `outputs/result.json` bao gồm 3 phần chính:
- `transcript`: Dữ liệu thoại đầu vào.
- `clinical_facts`: Danh sách các dữ kiện lâm sàng trích xuất được (category, text, source_turn_ids).
- `soap_output`: Báo cáo SOAP (subjective, objective, assessment, plan, disclaimer).

---

## 9. Current Limitations

- **Chưa có Audio / STT**: Đầu vào mặc định là file JSON text mock transcript.
- **Chưa có Human-in-the-Loop (HITL)**: Bác sĩ chưa thể xem và chỉnh sửa bản nháp trước khi phê duyệt.
- **Chưa có RAG / ICD Coding**: Chưa tích hợp tra cứu mã bệnh ICD-10 hoặc tài liệu y khoa.
- **Chưa có Repair Loop**: Nếu LLM trả sai schema hoặc grounding validation thất bại, pipeline sẽ báo lỗi chứ chưa tự động retry với LLM.

---

## 10. Future Roadmap

1. Tích hợp Whisper/STT để chuyển đổi ghi âm trực tiếp thành transcript.
2. Thêm breakpoint và Human-in-the-Loop cho phép bác sĩ chỉnh sửa SOAP note trước khi xuất bản.
3. Tích hợp RAG để tự động tra cứu mã ICD-10/ICD-11 và gợi ý phác đồ điều trị.
4. Bổ sung retry node để tự khôi phục khi validation không hợp lệ.
