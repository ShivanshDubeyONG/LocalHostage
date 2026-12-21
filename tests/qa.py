"""Where tests leave screenshots for a person to look at. Outside runs/, so the dashboard's history only ever holds runs."""
from pathlib import Path

QA_ROOT = Path(__file__).resolve().parent.parent / "qa-output"  # gitignored


def qa_dir(name: str) -> Path:
    folder = QA_ROOT / name
    folder.mkdir(parents=True, exist_ok=True)
    return folder
