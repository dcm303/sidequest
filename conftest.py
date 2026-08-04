# conftest.py (ở project root, cùng cấp với src/ và tests/)
"""pytest configuration — thêm src/ vào sys.path tự động."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "src"))
