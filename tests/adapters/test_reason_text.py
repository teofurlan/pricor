import json
from pathlib import Path

import pytest

from pricor.export.adapters.reason_text import localize_reason

CASES = json.loads((Path(__file__).parent.parent / "fixtures" / "rejection_reasons_es.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("case", CASES, ids=[case["raw"] for case in CASES])
def test_spanish_reason_matches_the_shared_fixture(case):
    assert localize_reason(case["raw"], "es") == case["es"]


@pytest.mark.parametrize("case", CASES, ids=[case["raw"] for case in CASES])
def test_english_reason_is_left_as_the_engine_wrote_it(case):
    assert localize_reason(case["raw"], "en") == case["raw"]
