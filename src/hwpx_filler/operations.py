"""문서 편집 작업(operation) 디스패처.

여러 작업을 한 번에 받아 열린 문서에 순서대로 적용한다. MCP ``edit_document``
툴이 이걸 호출한다. 각 작업은 ``{"op": "<종류>", ...}`` 형태의 dict.

지원 op:
  - fill         : 양식 채움 {values, freeform}
  - replace_text : 텍스트 치환 {search, replacement, limit?}
  - add_paragraph: 문단 추가 {text, bold?, size?, color?, align?}
  - add_table    : 표 추가 {rows:[[...]], header?:bool}
  - insert_image : 이미지 삽입 {image_path|image_base64, format?, width_mm?, height_mm?, align?}
  - insert_chart : 차트 삽입 {chart:{...}, width_mm?, height_mm?, align?}
  - add_shape    : 도형 추가 {shape:"rectangle"|"ellipse"|"line", ...}
  - set_header / set_footer : 머리말/꼬리말 {text}
  - add_hyperlink: 하이퍼링크 {url, text}
"""

from __future__ import annotations

import base64
import os
from typing import Any, Callable

from . import charts
from .document import load, ordered_tables, save
from .filler import apply_fill

# op 핸들러 레지스트리
_HANDLERS: dict[str, Callable[[Any, dict], dict]] = {}


def _op(name: str):
    def deco(fn: Callable[[Any, dict], dict]) -> Callable[[Any, dict], dict]:
        _HANDLERS[name] = fn
        return fn

    return deco


def apply_operations(document, operations: list[dict]) -> list[dict]:
    """작업 목록을 순서대로 적용하고 각 결과를 리스트로 반환."""
    results: list[dict] = []
    for index, op in enumerate(operations or []):
        kind = (op or {}).get("op")
        handler = _HANDLERS.get(kind)
        if handler is None:
            results.append({"index": index, "op": kind, "ok": False, "error": f"알 수 없는 op: {kind}"})
            continue
        try:
            info = handler(document, op) or {}
            results.append({"index": index, "op": kind, "ok": True, **info})
        except Exception as exc:  # noqa: BLE001 - 결과에 사유 기록
            results.append({"index": index, "op": kind, "ok": False, "error": str(exc)})
    return results


def available_operations() -> list[str]:
    return sorted(_HANDLERS)


def edit_document(input_path, output_path, operations: list[dict]) -> dict:
    """문서를 열어 작업들을 순서대로 적용하고 저장한다.

    반환: ``{output_path, applied_count, failed_count, results}``
    """
    document = load(input_path)
    results = apply_operations(document, operations)
    out = save(document, output_path)
    ok = sum(1 for r in results if r.get("ok"))
    return {
        "output_path": str(out),
        "applied_count": ok,
        "failed_count": len(results) - ok,
        "results": results,
    }


# ----------------------------------------------------------------------------- #
# 핸들러들
# ----------------------------------------------------------------------------- #


@_op("fill")
def _h_fill(document, op: dict) -> dict:
    applied, failed = apply_fill(document, op.get("values"), op.get("freeform"))
    return {"applied_count": len(applied), "failed_count": len(failed), "failed": failed}


@_op("replace_text")
def _h_replace_text(document, op: dict) -> dict:
    n = document.replace_text_in_runs(
        op["search"], op.get("replacement", ""), limit=op.get("limit")
    )
    return {"replaced": n}


@_op("add_paragraph")
def _h_add_paragraph(document, op: dict) -> dict:
    text = op.get("text", "")
    style = {
        k: op[k]
        for k in ("bold", "italic", "underline", "color", "font", "size")
        if k in op
    }
    if style:
        paragraph = document.add_paragraph("")
        paragraph.add_run(text, **style)
    else:
        paragraph = document.add_paragraph(text)
    if op.get("align"):
        try:
            document.set_paragraph_format(paragraph, align=op["align"])
        except Exception:
            pass
    return {"text": text}


@_op("add_table")
def _h_add_table(document, op: dict) -> dict:
    rows = op.get("rows") or []
    if not rows:
        raise ValueError("rows 가 비어 있습니다")
    n_rows = len(rows)
    n_cols = max(len(r) for r in rows)
    # 본문 특정 위치(단락 인덱스/마커)면 그 자리에, 아니면 본문 끝에
    location = op.get("location")
    para = _find_body_paragraph(document, location) if isinstance(location, dict) else None
    if para is not None:
        if op.get("replace_marker", True):
            para.clear_text()
        table = para.add_table(n_rows, n_cols)
        placed = "in_paragraph"
    else:
        table = document.add_table(n_rows, n_cols)
        placed = "appended"
    for r, row in enumerate(rows):
        for c, value in enumerate(row):
            table.set_cell_text(r, c, "" if value is None else str(value))
    return {"rows": n_rows, "cols": n_cols, "placed": placed}


@_op("insert_image")
def _h_insert_image(document, op: dict) -> dict:
    data, fmt = _read_image(op)
    return {"bytes": len(data), "format": fmt, **_place_image_bytes(document, data, fmt, op)}


@_op("insert_chart")
def _h_insert_chart(document, op: dict) -> dict:
    spec = op.get("chart") or op.get("spec")
    if not spec:
        raise ValueError("chart 사양이 없습니다")
    png = charts.render_chart(spec)
    return {"chart_type": spec.get("type"), "bytes": len(png), **_place_image_bytes(document, png, "png", op)}


@_op("insert_python_chart")
def _h_insert_python_chart(document, op: dict) -> dict:
    code = op.get("code")
    if not code:
        raise ValueError("code(파이썬 matplotlib 코드)가 필요합니다")
    png = charts.render_python_chart(
        code, width_px=int(op.get("width_px", 1000)), height_px=int(op.get("height_px", 600))
    )
    return {"engine": "python", "bytes": len(png), **_place_image_bytes(document, png, "png", op)}


def _place_image_bytes(document, data: bytes, fmt: str, op: dict) -> dict:
    """이미지/차트 PNG 를 위치에 따라 배치.

    location 종류:
      - {table_index,row,col}            → 표 셀 안
      - {paragraph_index:N} / {marker:"텍스트"} / {after_text:"텍스트"} → 본문 그 단락 위치
      - 없음                              → 본문 끝에 추가
    모두 페이지/셀 폭에 맞춰 자동 크기 조절.
    """
    location = op.get("location") or op.get("cell")
    if isinstance(location, dict):
        if location.get("table_index") is not None:
            return _insert_image_in_cell(document, data, fmt, location, op)
        para = _find_body_paragraph(document, location)
        if para is not None:
            return _insert_image_in_para(document, data, fmt, para, op)
    kwargs = _fit_picture_kwargs(document, data, op)
    document.add_picture(data, fmt, **kwargs)
    return {"placed": "appended", "width": kwargs.get("width")}


@_op("page_break")
def _h_page_break(document, op: dict) -> dict:
    """다음 내용을 새 페이지에서 시작(페이지 나눔 문단 삽입)."""
    document.add_paragraph("", pageBreak="1", inherit_style=False)
    return {}


@_op("add_shape")
def _h_add_shape(document, op: dict) -> dict:
    shape = (op.get("shape") or "rectangle").lower()
    common = {k: op[k] for k in ("line_color", "fill_color", "line_width") if k in op}
    if shape == "rectangle":
        document.add_rectangle(op.get("width", 14400), op.get("height", 7200), **common)
    elif shape == "ellipse":
        document.add_ellipse(op.get("width", 14400), op.get("height", 7200), **common)
    elif shape == "line":
        document.add_line(
            op.get("start_x", 0), op.get("start_y", 0),
            op.get("end_x", 14400), op.get("end_y", 0),
            **{k: v for k, v in common.items() if k != "fill_color"},
        )
    else:
        raise ValueError(f"지원하지 않는 도형: {shape}")
    return {"shape": shape}


@_op("set_header")
def _h_set_header(document, op: dict) -> dict:
    document.set_header_text(op.get("text", ""))
    return {"text": op.get("text", "")}


@_op("set_footer")
def _h_set_footer(document, op: dict) -> dict:
    document.set_footer_text(op.get("text", ""))
    return {"text": op.get("text", "")}


@_op("add_hyperlink")
def _h_add_hyperlink(document, op: dict) -> dict:
    document.add_hyperlink(op["url"], op.get("text", op["url"]))
    return {"url": op["url"]}


# ----------------------------------------------------------------------------- #
# 헬퍼
# ----------------------------------------------------------------------------- #


def _read_image(op: dict) -> tuple[bytes, str]:
    """image_path / image_base64 / image_url 에서 (bytes, format) 추출."""
    if op.get("image_path"):
        path = op["image_path"]
        with open(path, "rb") as fh:
            data = fh.read()
        fmt = op.get("format") or os.path.splitext(path)[1].lstrip(".").lower() or "png"
        return data, fmt
    if op.get("image_base64"):
        data = base64.b64decode(op["image_base64"])
        return data, (op.get("format") or "png")
    if op.get("image_url"):
        import urllib.request

        url = op["image_url"]
        req = urllib.request.Request(url, headers={"User-Agent": "claude-hwp"})
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = resp.read()
            ctype = resp.headers.get("Content-Type", "")
        fmt = op.get("format")
        if not fmt:
            if "png" in ctype:
                fmt = "png"
            elif "jpeg" in ctype or "jpg" in ctype:
                fmt = "jpg"
            elif "gif" in ctype:
                fmt = "gif"
            elif "webp" in ctype:
                fmt = "webp"
            else:
                fmt = os.path.splitext(url.split("?")[0])[1].lstrip(".").lower() or "png"
        return data, fmt
    raise ValueError("insert_image 에는 image_path / image_base64 / image_url 중 하나가 필요합니다")


def _picture_kwargs(op: dict) -> dict:
    """add_picture 용 크기/정렬 인자 추출."""
    kwargs: dict[str, Any] = {}
    for key in ("width", "height", "width_mm", "height_mm", "align"):
        if op.get(key) is not None:
            kwargs[key] = op[key]
    return kwargs


# 1mm = 7200/25.4 HWPUNIT
_MM_TO_HWPUNIT = 7200 / 25.4
# A4 본문 영역 기본값(HWPUNIT): 폭 ~170mm, 높이 ~237mm
_FALLBACK_BOX = (48190, 67000)


def _page_content_box(document) -> tuple[int, int]:
    """첫 섹션의 본문 영역 (width, height) 를 HWPUNIT 로 반환(여백 제외)."""
    try:
        properties = document.sections[0].properties
        page_w = page_h = None
        margins: dict[str, int] = {}
        for child in properties.element.iter():
            tag = child.tag.split("}")[-1]
            if tag == "pagePr":
                page_w = int(child.attrib.get("width", 0)) or None
                page_h = int(child.attrib.get("height", 0)) or None
            elif tag == "margin":
                for key, value in child.attrib.items():
                    if value.lstrip("-").isdigit():
                        margins[key] = int(value)
        if page_w and page_h:
            cw = page_w - margins.get("left", 0) - margins.get("right", 0)
            ch = (
                page_h
                - margins.get("top", 0)
                - margins.get("bottom", 0)
                - margins.get("header", 0)
                - margins.get("footer", 0)
            )
            if cw > 0 and ch > 0:
                return cw, ch
    except Exception:
        pass
    return _FALLBACK_BOX


def _find_body_paragraph(document, location: dict | None):
    """본문 단락을 인덱스 또는 마커 텍스트로 찾는다(없으면 None)."""
    if not isinstance(location, dict):
        return None
    paragraphs = list(document.paragraphs)
    idx = location.get("paragraph_index")
    if idx is not None:
        idx = int(idx)
        return paragraphs[idx] if 0 <= idx < len(paragraphs) else None
    marker = location.get("marker") or location.get("after_text")
    if marker:
        for paragraph in paragraphs:
            if marker in (paragraph.text or ""):
                return paragraph
    return None


def _insert_image_in_para(document, data: bytes, fmt: str, paragraph, op: dict) -> dict:
    """본문 단락 위치에 이미지를 삽입(페이지 폭에 맞춤). 기본은 마커 텍스트를 지우고 대체."""
    item_id = document.add_image(data, fmt)
    content_w, content_h = _page_content_box(document)
    width = content_w
    if op.get("width_mm") is not None:
        width = min(content_w, int(float(op["width_mm"]) * _MM_TO_HWPUNIT))
    dims = _image_dims_px(data)
    height = int(width * dims[1] / dims[0]) if dims and dims[0] else width
    if height > content_h:
        height = content_h
        width = int(height * dims[0] / dims[1]) if dims and dims[1] else width
    if op.get("replace_marker", True):
        paragraph.clear_text()
    kwargs = {"width": width, "height": height}
    if op.get("align"):
        kwargs["align"] = op["align"]
    paragraph.add_picture(item_id, **kwargs)
    return {"placed": "in_paragraph", "width": width}


def _insert_image_in_cell(document, data: bytes, fmt: str, location: dict, op: dict) -> dict:
    """표 셀 안에 이미지를 삽입(셀 폭의 95%에 맞춤)."""
    tables = ordered_tables(document)
    ti = int(location["table_index"])
    row = int(location["row"])
    col = int(location["col"])
    if not (0 <= ti < len(tables)):
        raise ValueError(f"표 인덱스 범위 초과: {ti}")
    cell = tables[ti].cell(row, col)
    item_id = document.add_image(data, fmt)
    cell_w = int(getattr(cell, "width", 0) or 7200)
    width = max(1, int(cell_w * 0.95))
    dims = _image_dims_px(data)
    height = int(width * dims[1] / dims[0]) if dims and dims[0] else width
    if op.get("clear_cell"):
        cell.set_text("")
    paragraph = cell.add_paragraph()
    paragraph.add_picture(item_id, width=width, height=height)
    return {"in_cell": [ti, row, col], "width": width}


def _image_dims_px(data: bytes) -> tuple[int, int] | None:
    try:
        from io import BytesIO

        from PIL import Image

        with Image.open(BytesIO(data)) as im:
            return im.size  # (width, height)
    except Exception:
        return None


def _fit_picture_kwargs(document, data: bytes, op: dict) -> dict:
    """이미지를 페이지 본문 영역에 맞춘다(종횡비 유지, 초과 방지).

    명시적 width/width_mm 가 있으면 그 값을 쓰되 본문 폭을 넘지 않게 제한하고,
    없으면 본문 폭에 맞춘다. 높이가 본문 높이를 넘으면 비율대로 축소한다.
    """
    kwargs = _picture_kwargs(op)
    content_w, content_h = _page_content_box(document)

    want_w = None
    if kwargs.get("width") is not None:
        want_w = int(kwargs["width"])
    elif kwargs.get("width_mm") is not None:
        want_w = int(float(kwargs["width_mm"]) * _MM_TO_HWPUNIT)
    if want_w is None:
        want_w = content_w  # 기본: 본문 폭에 맞춤
    want_w = max(1, min(want_w, content_w))  # 폭 초과 방지

    dims = _image_dims_px(data)
    if dims and dims[0] > 0:
        aspect = dims[1] / dims[0]  # 높이/폭
        want_h = int(want_w * aspect)
        if want_h > content_h:  # 높이 초과 시 비율대로 축소
            want_h = content_h
            want_w = int(want_h / aspect)
        kwargs.update(width=want_w, height=want_h)
    else:
        kwargs["width"] = want_w

    kwargs.pop("width_mm", None)
    kwargs.pop("height_mm", None)
    return kwargs
