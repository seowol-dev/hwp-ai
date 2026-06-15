"""python-hwpx 어댑터.

버전별 차이/로그 노이즈를 이 한 곳에서 흡수한다. 다른 모듈은 가급적
``HwpxDocument`` 를 직접 다루지 않고 여기 헬퍼를 통해 접근한다.
"""

from __future__ import annotations

import logging
from os import PathLike

from hwpx import HwpxDocument

# HwpxDocument.open()/new() 가 manifest fallback 등으로 찍는 안내 로그를 줄인다.
logging.getLogger("hwpx").setLevel(logging.ERROR)


def load(source: str | PathLike[str] | bytes) -> HwpxDocument:
    """경로/바이트에서 문서를 연다."""
    return HwpxDocument.open(source)


def save(document: HwpxDocument, path: str | PathLike[str]) -> str:
    """문서를 저장하고 저장 경로 문자열을 반환한다."""
    return str(document.save_to_path(path))


def ordered_tables(document: HwpxDocument) -> list:
    """본문 문서 순서대로 표 객체 리스트를 반환한다.

    인덱스는 ``get_table_map()`` 의 ``table_index`` 와 일치한다(본문 최상위 표 기준).
    """
    tables: list = []
    for paragraph in document.paragraphs:
        tables.extend(paragraph.tables)
    return tables


def body_paragraph(document: HwpxDocument, index: int):
    """본문 문단을 인덱스로 가져온다(``location.paragraph_index`` 대응)."""
    paragraphs = list(document.paragraphs)
    if 0 <= index < len(paragraphs):
        return paragraphs[index]
    return None
