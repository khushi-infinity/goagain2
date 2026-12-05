"""Shared test setup.

* Puts code/src on the import path, so tests run from any folder (the repo root, code/, or the image).
* `samples` gives the organisers' sample files, read from their zip in place (docs/Data and FAQs/...).
  If the zip is not there (or $SYNTHFORGE_SAMPLES does not point at it), those tests are skipped.
"""
import sys
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[1] / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from synthforge.samples import SAMPLE_ZIP, SampleFiles  # noqa: E402


@pytest.fixture(scope="session")
def samples() -> SampleFiles:
    found = SampleFiles.locate(Path(__file__).resolve().parent)
    if found is None:
        pytest.skip(f"organisers' sample zip not found ({SAMPLE_ZIP})")
    return found
