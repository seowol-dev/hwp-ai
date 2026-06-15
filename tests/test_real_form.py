"""실제 한글 양식 fixture 기반 통합 테스트.

tests/fixtures/ 에 .hwpx 가 있으면 실행하고, 없으면 skip 한다.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from hwpx import HwpxDocument

from hwpx_filler import analyze, fill

FIXTURES = Path(__file__).parent / "fixtures"
REAL_FORMS = sorted(FIXTURES.glob("*.hwpx"))

pytestmark = pytest.mark.skipif(not REAL_FORMS, reason="실제 양식 fixture 없음")


@pytest.fixture(params=[str(p) for p in REAL_FORMS], ids=lambda p: Path(p).name[:20])
def real_form(request):
    return request.param


def test_analyze_real_form_dedups_and_is_serializable(real_form):
    import json

    result = analyze(real_form)
    # 병합셀 dedup: 같은 (table,row,col) 슬롯이 중복되지 않아야 한다
    cells = [(s.table_index, s.row, s.col) for s in result.structured if s.kind == "cell"]
    assert len(cells) == len(set(cells))
    # 무언가는 잡혀야 한다
    assert result.structured or result.freeform
    json.dumps(result.to_dict(), ensure_ascii=False)


def test_fill_real_form_round_trip(real_form, tmp_path):
    result = analyze(real_form)
    cell_slots = [s for s in result.structured if s.kind == "cell"]
    if not cell_slots:
        pytest.skip("채울 표 셀 없음")

    target = cell_slots[0]
    out = tmp_path / "filled.hwpx"
    fill_result = fill(real_form, out, {target.id: "테스트값123"}, {})

    assert fill_result.applied_count == 1
    assert fill_result.failed_count == 0
    text = HwpxDocument.open(str(out)).export_text()
    assert "테스트값123" in text
