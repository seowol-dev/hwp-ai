"""테스트용 샘플 HWPX 양식을 프로그램으로 생성하는 fixture.

실제 한글 양식 fixture 가 생기면 tests/fixtures/ 에 넣고 별도 테스트를 추가한다.
"""

from __future__ import annotations

import pytest
from hwpx import HwpxDocument


@pytest.fixture
def sample_template(tmp_path):
    """표(라벨-값) + 플레이스홀더 + 밑줄 빈칸이 섞인 양식을 만든다."""
    document = HwpxDocument.new()
    section = document.sections[0]

    document.add_paragraph("휴가 신청서")

    table = document.add_table(rows=2, cols=2, section=section)
    table.set_cell_text(0, 0, "성명")
    table.set_cell_text(0, 1, "")
    table.set_cell_text(1, 0, "부서")
    table.set_cell_text(1, 1, "")

    document.add_paragraph("신청일: {{날짜}}")
    document.add_paragraph("담당자: ${담당자}")
    document.add_paragraph("사유: ______")

    path = tmp_path / "template.hwpx"
    document.save_to_path(path)
    return str(path)
