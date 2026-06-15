from hwpx import HwpxDocument

from hwpx_filler import analyze, fill


def _ids_by_label(result):
    return {s.label: s.id for s in result.structured}


def test_fill_applies_all(sample_template, tmp_path):
    schema = analyze(sample_template)
    labels = _ids_by_label(schema)

    values = {
        labels["성명"]: "홍길동",
        labels["부서"]: "개발팀",
        labels["날짜"]: "2026-06-12",
        labels["담당자"]: "김철수",
    }
    freeform = {schema.freeform[0].id: "연차 휴가 사용"}

    out = tmp_path / "out.hwpx"
    result = fill(sample_template, out, values, freeform)

    assert result.failed_count == 0
    assert result.applied_count == 5

    text = HwpxDocument.open(str(out)).export_text()
    assert "홍길동" in text
    assert "개발팀" in text
    assert "2026-06-12" in text
    assert "김철수" in text
    assert "연차 휴가 사용" in text
    # 플레이스홀더 원본 토큰은 사라져야 한다
    assert "{{날짜}}" not in text
    assert "______" not in text


def test_unknown_id_reported_as_failure(sample_template, tmp_path):
    out = tmp_path / "out.hwpx"
    result = fill(sample_template, out, {"nope": "x"}, {})
    assert result.failed_count == 1
    assert result.applied_count == 0


def test_partial_fill_keeps_unfilled(sample_template, tmp_path):
    schema = analyze(sample_template)
    labels = _ids_by_label(schema)
    out = tmp_path / "out.hwpx"
    result = fill(sample_template, out, {labels["성명"]: "이순신"}, {})
    assert result.applied_count == 1
    text = HwpxDocument.open(str(out)).export_text()
    assert "이순신" in text
    assert "{{날짜}}" in text  # 안 채운 플레이스홀더는 그대로
