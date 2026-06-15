import base64

from hwpx import HwpxDocument

from hwpx_filler import edit_document, available_operations
from hwpx_filler.charts import render_chart


def test_charts_render_png():
    spec = {
        "type": "bar",
        "title": "분기 매출",
        "x_label": "분기",
        "y_label": "매출",
        "data": {"labels": ["1Q", "2Q"], "series": [{"name": "국내", "values": [10, 12]}]},
    }
    png = render_chart(spec)
    assert png[:8] == b"\x89PNG\r\n\x1a\n"  # PNG signature
    assert len(png) > 1000


def test_chart_types_smoke():
    for t in ("bar", "barh", "line", "pie", "scatter"):
        spec = {"type": t, "data": {"labels": ["A", "B", "C"],
                                    "series": [{"name": "s", "values": [1, 2, 3]}]}}
        assert render_chart(spec)[:4] == b"\x89PNG"


def test_available_operations():
    ops = available_operations()
    for expected in ("fill", "insert_image", "insert_chart", "add_table", "add_shape",
                     "add_paragraph", "replace_text", "set_header", "add_hyperlink"):
        assert expected in ops


def test_edit_document_add_paragraph_and_table(tmp_path):
    src = tmp_path / "src.hwpx"
    HwpxDocument.new().save_to_path(src)
    out = tmp_path / "out.hwpx"
    result = edit_document(str(src), str(out), [
        {"op": "add_paragraph", "text": "보고서 제목", "bold": True, "size": 16},
        {"op": "add_table", "rows": [["항목", "값"], ["매출", "100"]]},
    ])
    assert result["failed_count"] == 0
    text = HwpxDocument.open(str(out)).export_text()
    assert "보고서 제목" in text
    assert "매출" in text and "100" in text


def test_edit_document_insert_chart(tmp_path):
    src = tmp_path / "src.hwpx"
    HwpxDocument.new().save_to_path(src)
    out = tmp_path / "out.hwpx"
    result = edit_document(str(src), str(out), [
        {"op": "insert_chart",
         "chart": {"type": "pie", "title": "비율",
                   "data": {"labels": ["A", "B"], "series": [{"name": "s", "values": [60, 40]}]}}},
    ])
    assert result["failed_count"] == 0
    # 차트가 이미지로 삽입됐는지
    assert HwpxDocument.open(str(out)).list_images()


def test_edit_document_insert_image_base64(tmp_path):
    png = render_chart({"type": "bar", "data": {"labels": ["A"], "series": [{"name": "s", "values": [1]}]}})
    src = tmp_path / "src.hwpx"
    HwpxDocument.new().save_to_path(src)
    out = tmp_path / "out.hwpx"
    result = edit_document(str(src), str(out), [
        {"op": "insert_image", "image_base64": base64.b64encode(png).decode(), "format": "png"},
    ])
    assert result["failed_count"] == 0
    assert HwpxDocument.open(str(out)).list_images()


def test_chart_fits_page_width(tmp_path):
    from hwpx_filler.operations import _page_content_box

    src = tmp_path / "src.hwpx"
    doc = HwpxDocument.new()
    content_w, _ = _page_content_box(doc)
    doc.save_to_path(src)
    out = tmp_path / "out.hwpx"
    result = edit_document(str(src), str(out), [
        {"op": "insert_chart", "chart": {"type": "bar",
            "data": {"labels": ["A", "B"], "series": [{"name": "s", "values": [1, 2]}]}}},
    ])
    width = result["results"][0]["width"]
    assert 0 < width <= content_w  # 본문 폭 이내


def test_oversized_image_is_capped(tmp_path):
    from PIL import Image
    from hwpx_filler.operations import _page_content_box

    img = tmp_path / "wide.png"
    Image.new("RGB", (4000, 500), (255, 255, 255)).save(img)
    src = tmp_path / "src.hwpx"
    doc = HwpxDocument.new()
    content_w, _ = _page_content_box(doc)
    doc.save_to_path(src)
    out = tmp_path / "out.hwpx"
    result = edit_document(str(src), str(out), [
        {"op": "insert_image", "image_path": str(img), "width_mm": 9999},
    ])
    assert result["results"][0]["width"] <= content_w


def test_page_break_op(tmp_path):
    src = tmp_path / "src.hwpx"
    HwpxDocument.new().save_to_path(src)
    out = tmp_path / "out.hwpx"
    result = edit_document(str(src), str(out), [
        {"op": "add_paragraph", "text": "1쪽"},
        {"op": "page_break"},
        {"op": "add_paragraph", "text": "2쪽"},
    ])
    assert result["failed_count"] == 0
    doc = HwpxDocument.open(str(out))
    assert any(p.element.get("pageBreak") == "1" for p in doc.paragraphs)


def test_insert_python_chart(tmp_path):
    src = tmp_path / "src.hwpx"
    HwpxDocument.new().save_to_path(src)
    out = tmp_path / "out.hwpx"
    result = edit_document(str(src), str(out), [
        {"op": "insert_python_chart",
         "code": "import numpy as np\nax.plot(np.arange(5), [1,3,2,4,3])\nax.set_title('테스트')"},
    ])
    assert result["failed_count"] == 0
    assert HwpxDocument.open(str(out)).list_images()


def test_insert_image_into_cell(tmp_path):
    from PIL import Image

    img = tmp_path / "p.png"
    Image.new("RGB", (200, 100), (10, 20, 30)).save(img)
    src = tmp_path / "src.hwpx"
    doc = HwpxDocument.new()
    doc.add_table(2, 2, section=doc.sections[0])
    doc.save_to_path(src)
    out = tmp_path / "out.hwpx"
    result = edit_document(str(src), str(out), [
        {"op": "insert_image", "image_path": str(img),
         "location": {"table_index": 0, "row": 0, "col": 1}},
    ])
    assert result["failed_count"] == 0
    assert result["results"][0]["in_cell"] == [0, 0, 1]
    assert HwpxDocument.open(str(out)).list_images()


def test_chart_into_cell(tmp_path):
    src = tmp_path / "src.hwpx"
    doc = HwpxDocument.new()
    doc.add_table(1, 2, section=doc.sections[0])
    doc.save_to_path(src)
    out = tmp_path / "out.hwpx"
    result = edit_document(str(src), str(out), [
        {"op": "insert_chart",
         "chart": {"type": "pie", "data": {"labels": ["A", "B"], "series": [{"name": "s", "values": [6, 4]}]}},
         "location": {"table_index": 0, "row": 0, "col": 1}},
    ])
    assert result["failed_count"] == 0
    assert result["results"][0].get("in_cell") == [0, 0, 1]


def test_edit_document_unknown_op_reported(tmp_path):
    src = tmp_path / "src.hwpx"
    HwpxDocument.new().save_to_path(src)
    out = tmp_path / "out.hwpx"
    result = edit_document(str(src), str(out), [{"op": "nonsense"}])
    assert result["failed_count"] == 1
    assert result["results"][0]["ok"] is False
