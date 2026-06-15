"""페이지 단위 레이아웃 보기.

python-hwpx 의 layout_preview 로 문서를 페이지 박스로 나눠, 각 페이지에 어떤
내용(텍스트·문단수·표수)이 있는지 반환한다. 에이전트가 "어느 내용이 몇 페이지에
있는지 / 페이지가 넘치는지"를 확인하는 데 쓴다.
"""

from __future__ import annotations

import html
import re
from os import PathLike

from hwpx.tools.layout_preview import render_layout_preview

_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"[ \t]+")
_NL_RE = re.compile(r"\n{3,}")


def _html_to_text(fragment: str) -> str:
    # 블록 태그는 줄바꿈으로
    text = re.sub(r"</(p|div|tr|h[1-6]|li)>", "\n", fragment, flags=re.I)
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.I)
    text = re.sub(r"</td>", "\t", text, flags=re.I)
    text = _TAG_RE.sub("", text)
    text = html.unescape(text).replace("\xa0", " ")
    # 줄 단위 정리
    lines = [_WS_RE.sub(" ", ln).strip() for ln in text.splitlines()]
    text = "\n".join(ln for ln in lines if ln)
    return _NL_RE.sub("\n\n", text).strip()


def page_view(path: str | PathLike[str], *, include_html: bool = False) -> dict:
    """문서를 페이지별로 나눠 내용을 반환.

    반환::

        {
          "page_count": 5,
          "pages": [
            {"index": 0, "section": 0, "size_mm": [210, 297],
             "paragraphs": 8, "tables": 1, "text": "..."},
            ...
          ],
          "warnings": [...]
        }
    """
    preview = render_layout_preview(str(path), mode="pages")
    fragments = preview.page_fragments or ()
    pages = []
    for i, pg in enumerate(preview.pages):
        fragment = fragments[i] if i < len(fragments) else ""
        page = {
            "index": pg.index,
            "section": pg.section_index,
            "size_mm": [round(pg.width_mm), round(pg.height_mm)],
            "paragraphs": pg.paragraph_count,
            "tables": pg.table_count,
            "text": _html_to_text(fragment),
        }
        if include_html:
            page["html"] = fragment
        pages.append(page)
    return {
        "page_count": len(pages),
        "pages": pages,
        "warnings": list(preview.warnings),
    }
