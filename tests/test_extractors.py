import pytest

from hwpx import HwpxDocument

from hwpx_filler import extract_document_text


def test_extract_txt(tmp_path):
    p = tmp_path / "memo.txt"
    p.write_text("성명: 홍길동\n부서: 개발팀", encoding="utf-8")
    text = extract_document_text(str(p))
    assert "홍길동" in text and "개발팀" in text


def test_extract_docx(tmp_path):
    docx = pytest.importorskip("docx")
    doc = docx.Document()
    doc.add_paragraph("이력서")
    doc.add_paragraph("이름: 김철수")
    table = doc.add_table(rows=1, cols=2)
    table.rows[0].cells[0].text = "전화"
    table.rows[0].cells[1].text = "010-1234-5678"
    path = tmp_path / "resume.docx"
    doc.save(str(path))

    text = extract_document_text(str(path))
    assert "김철수" in text
    assert "010-1234-5678" in text  # 표 셀 내용도 추출


def test_extract_hwpx(tmp_path):
    d = HwpxDocument.new()
    d.add_paragraph("참고 내용 ABC")
    path = tmp_path / "ref.hwpx"
    d.save_to_path(path)
    assert "참고 내용 ABC" in extract_document_text(str(path))


def test_unsupported_format(tmp_path):
    p = tmp_path / "x.zip"
    p.write_bytes(b"PK\x03\x04")
    with pytest.raises(ValueError):
        extract_document_text(str(p))


def test_truncation(tmp_path):
    p = tmp_path / "big.txt"
    p.write_text("가" * 5000, encoding="utf-8")
    text = extract_document_text(str(p), max_chars=1000)
    assert "이하 생략" in text
