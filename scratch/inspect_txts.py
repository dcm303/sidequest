from pathlib import Path
import sys

_SRC = Path(__file__).resolve().parents[1] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from clinical_agent.transcript_io import load_transcript

txt_dir = Path(__file__).resolve().parents[1] / "data" / "mock_data" / "transcripts_txt"
for txt_path in sorted(txt_dir.glob("*.txt")):
    t = load_transcript(txt_path)
    doc_turns = [s.text for s in t.segments if s.speaker == "doctor"]
    print(f"=== {txt_path.name} ===")
    for d in doc_turns:
        if any(kw in d.lower() for kw in ["đánh giá", "chẩn đoán", "nguyên nhân", "bệnh", "liên quan đến"]):
            print("  ->", d)
