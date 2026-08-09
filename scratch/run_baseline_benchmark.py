"""Run extraction benchmark against the HEAD (baseline) code in scratch/head_wt."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scratch" / "head_wt" / "src"))

import clinical_agent  # noqa: E402
assert "head_wt" in clinical_agent.__file__, f"Wrong module loaded: {clinical_agent.__file__}"

from clinical_agent.extraction_benchmark import run_extractor_benchmark  # noqa: E402

report = run_extractor_benchmark(
    gold_data_path=str(ROOT / "data" / "mock_data" / "gold_facts_extraction.json"),
    save_report_path=str(ROOT / "outputs" / "review" / "extractor_baseline_review.json"),
)
print(json.dumps(report["metrics"], indent=2))
