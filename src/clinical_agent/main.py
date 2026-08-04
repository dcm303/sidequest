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
