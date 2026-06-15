from hwpx import HwpxDocument

from hwpx_filler import edit_document, page_view


def test_page_view_basic(tmp_path):
    src = tmp_path / "doc.hwpx"
    HwpxDocument.new().save_to_path(src)
    # 페이지 나눔으로 2페이지 만들기
    out = tmp_path / "out.hwpx"
    edit_document(str(src), str(out), [
        {"op": "add_paragraph", "text": "첫째 페이지 내용"},
        {"op": "page_break"},
        {"op": "add_paragraph", "text": "둘째 페이지 내용"},
    ])
    result = page_view(str(out))
    assert result["page_count"] >= 2
    joined = "\n".join(p["text"] for p in result["pages"])
    assert "첫째 페이지" in joined
    assert "둘째 페이지" in joined
    # 페이지 메타데이터
    for p in result["pages"]:
        assert "index" in p and "size_mm" in p and "text" in p


def test_page_view_real_form_paginates():
    import pathlib

    fixtures = pathlib.Path(__file__).parent / "fixtures"
    forms = list(fixtures.glob("*.hwpx"))
    if not forms:
        import pytest

        pytest.skip("실양식 fixture 없음")
    result = page_view(str(forms[0]))
    assert result["page_count"] >= 1
    assert any(p["text"] for p in result["pages"])
