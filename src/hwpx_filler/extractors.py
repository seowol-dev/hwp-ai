"""참고문서 텍스트 추출.

PDF / DOCX / HWPX / 텍스트 파일에서 본문 텍스트를 뽑아낸다. 에이전트가
업로드된 참고문서(이력서·기존 보고서 등) 내용을 읽어 양식 채움에 활용한다.
"""

from __future__ import annotations

from os import PathLike
from pathlib import Path

# 추출 가능한 확장자
SUPPORTED_SUFFIXES = (".pdf", ".docx", ".hwpx", ".txt", ".md", ".csv", ".tsv")


def extract_document_text(path: str | PathLike[str], *, max_chars: int = 200_000) -> str:
    """문서에서 텍스트를 추출한다(확장자로 형식 판별).

    max_chars 초과 시 잘라내고 말미에 안내를 붙인다.
    """
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"파일 없음: {path}")
    suffix = p.suffix.lower()

    if suffix == ".pdf":
        text = _extract_pdf(p)
    elif suffix == ".docx":
        text = _extract_docx(p)
    elif suffix == ".hwpx":
        from .document import load

        text = load(str(p)).export_text()
    elif suffix in (".txt", ".md", ".csv", ".tsv"):
        text = p.read_text(encoding="utf-8", errors="replace")
    else:
        raise ValueError(
            f"지원하지 않는 형식: {suffix} (지원: {', '.join(SUPPORTED_SUFFIXES)})"
        )

    text = text.strip()
    if len(text) > max_chars:
        text = text[:max_chars] + f"\n\n…(이하 생략, 총 {len(text)}자)"
    return text


def _extract_pdf(path: Path) -> str:
    from pypdf import PdfReader

    reader = PdfReader(str(path))
    parts = []
    for i, page in enumerate(reader.pages, 1):
        page_text = (page.extract_text() or "").strip()
        if page_text:
            parts.append(f"[p.{i}]\n{page_text}")
    return "\n\n".join(parts)


def _extract_docx(path: Path) -> str:
    import docx

    document = docx.Document(str(path))
    parts: list[str] = [p.text for p in document.paragraphs if p.text.strip()]
    # 표 내용도 포함
    for table in document.tables:
        for row in table.rows:
            cells = [c.text.strip() for c in row.cells]
            if any(cells):
                parts.append("\t".join(cells))
    return "\n".join(parts)
