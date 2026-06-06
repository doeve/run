"""Smoke tests that don't need a database: catalog + validation."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from run_api.languages import LANGUAGE_IDS  # noqa: E402
from run_api.schemas import JobCreate  # noqa: E402


def test_languages_present():
    assert {"python", "node", "go", "c"} <= LANGUAGE_IDS


def test_unknown_language_rejected():
    job = JobCreate(language="cobol", source="x")
    assert job.validate_language() is not None


def test_known_language_ok():
    job = JobCreate(language="python", source="print(1)")
    assert job.validate_language() is None
