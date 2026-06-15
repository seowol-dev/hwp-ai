"""HWPX 양식 채움 MCP 서버 (FastMCP).

LLM 호스트(예: Claude)가 다음 흐름으로 사용한다:
    1. analyze_template(template) → structured/freeform 스키마(dict) 수신
    2. 사용자 의도를 각 슬롯에 매핑 (structured=JSON, freeform=자연어)
    3. fill_template(template, output, values, freeform) → 채운 HWPX 저장
"""

from __future__ import annotations

from typing import Any

from mcp.server.fastmcp import FastMCP

from .analyzer import analyze
from .document import load
from .extractors import extract_document_text
from .filler import fill
from .layout import page_view
from .operations import available_operations
from .operations import edit_document as _edit_document

mcp = FastMCP("hwpx-filler")


@mcp.tool()
def analyze_template(template_path: str) -> dict[str, Any]:
    """HWPX 양식을 분석해 채울 자리를 dict로 반환.

    반환:
      - structured: 규칙으로 잡힌 슬롯 리스트. 각 항목의 ``id`` 를 키로,
        채울 값을 fill_template 의 ``values`` 에 JSON으로 넘긴다.
        kind 는 placeholder/table/field.
      - freeform: 규칙으로 값을 정할 수 없는 영역. ``id`` 를 키로, 문맥
        (surrounding_text)을 보고 작성한 자연어 텍스트를 ``freeform`` 으로 넘긴다.
    """
    return analyze(template_path).to_dict()


@mcp.tool()
def fill_template(
    template_path: str,
    output_path: str,
    values: dict[str, str] | None = None,
    freeform: dict[str, str] | None = None,
) -> dict[str, Any]:
    """양식을 채워 새 HWPX로 저장.

    Args:
      template_path: 원본 양식 경로.
      output_path: 저장할 결과 경로.
      values: ``{슬롯 id: 값}`` — analyze_template 의 structured 슬롯용.
      freeform: ``{영역 id: 자연어 텍스트}`` — analyze_template 의 freeform 영역용.

    반환: applied_count/failed_count 와 적용·실패 상세, output_path.
    """
    return fill(template_path, output_path, values, freeform).to_dict()


@mcp.tool()
def edit_document(
    input_path: str,
    output_path: str,
    operations: list[dict],
) -> dict[str, Any]:
    """문서에 여러 편집 작업을 한 번에 적용해 저장(채움/이미지/차트/표/도형 등).

    operations 는 작업 dict 리스트이며 순서대로 적용된다. 지원 op:
      - fill: {op:"fill", values:{slot_id:값}, freeform:{region_id:텍스트}}
      - replace_text: {op:"replace_text", search, replacement, limit?}
      - add_paragraph: {op:"add_paragraph", text, bold?, size?, color?, align?}
      - add_table: {op:"add_table", rows:[[...],...], header?}
      - insert_image: {op:"insert_image", image_path|image_base64|image_url, format?, width_mm?, align?, location?}
      - insert_chart: {op:"insert_chart", chart:{type:"bar|line|pie|scatter|barh",
                       title?, x_label?, y_label?, data:{labels:[...], series:[{name,values}]}},
                       width_mm?, align?, location?}
      - insert_python_chart: {op:"insert_python_chart", code:"<matplotlib 파이썬 코드>",
                       width_px?, height_px?, align?, location?}  # plt,np,math,fig,ax 주입

      location(이미지·차트·표 위치):
        {table_index,row,col} = 표 셀 / {marker:"본문 텍스트"} 또는 {paragraph_index:N} = 본문 그 위치
        (마커 텍스트는 삽입 시 자동 대체) / 생략 = 본문 끝. image_url=웹 이미지 직접 URL.
      - add_shape: {op:"add_shape", shape:"rectangle|ellipse|line", width?, height?, fill_color?, line_color?}
      - set_header / set_footer: {op:"set_header", text}
      - add_hyperlink: {op:"add_hyperlink", url, text}
      - page_break: {op:"page_break}  # 다음 내용을 새 페이지에서 시작

    이미지/차트(insert_image, insert_chart)는 페이지 본문 영역에 자동으로 맞춰져
    잘리지 않는다(종횡비 유지). 긴 본문 텍스트는 add_paragraph 로 넣으면 다음
    페이지로 자동으로 넘어간다.

    반환: {output_path, applied_count, failed_count, results}.
    """
    return _edit_document(input_path, output_path, operations)


@mcp.tool()
def list_operations() -> list[str]:
    """edit_document 가 지원하는 작업(op) 종류 목록."""
    return available_operations()


@mcp.tool()
def insert_chart(
    input_path: str,
    output_path: str,
    chart: dict,
    location: dict | None = None,
    width_mm: float | None = None,
) -> dict[str, Any]:
    """정형 차트(그래프)를 문서에 삽입한다.

    chart = {type:"bar|barh|line|pie|scatter", title?, x_label?, y_label?,
             data:{labels:[...], series:[{name, values:[...]}]}}
    location: {table_index,row,col}=표 셀, {marker:"본문텍스트"}|{paragraph_index:N}=본문 그 위치, 생략=본문 끝(자동 크기 맞춤).
    """
    op = {"op": "insert_chart", "chart": chart}
    if location:
        op["location"] = location
    if width_mm:
        op["width_mm"] = width_mm
    return _edit_document(input_path, output_path, [op])


@mcp.tool()
def insert_python_chart(
    input_path: str,
    output_path: str,
    code: str,
    location: dict | None = None,
    width_px: int = 1000,
    height_px: int = 600,
) -> dict[str, Any]:
    """matplotlib 파이썬 코드로 그래프를 그려 문서에 삽입(복잡한 그래프용).

    code 네임스페이스에 plt, np, math, fig, ax 가 주입된다.
    """
    op = {"op": "insert_python_chart", "code": code, "width_px": width_px, "height_px": height_px}
    if location:
        op["location"] = location
    return _edit_document(input_path, output_path, [op])


@mcp.tool()
def insert_image(
    input_path: str,
    output_path: str,
    image_path: str | None = None,
    image_url: str | None = None,
    image_base64: str | None = None,
    location: dict | None = None,
    width_mm: float | None = None,
) -> dict[str, Any]:
    """이미지를 문서에 삽입한다(로컬 경로 / 웹 URL / base64).

    location: {table_index,row,col}=표 셀, {marker:"본문텍스트"}|{paragraph_index:N}=본문 그 위치, 생략=본문 끝(자동 크기 맞춤).
    """
    op = {"op": "insert_image"}
    if image_path:
        op["image_path"] = image_path
    if image_url:
        op["image_url"] = image_url
    if image_base64:
        op["image_base64"] = image_base64
    if location:
        op["location"] = location
    if width_mm:
        op["width_mm"] = width_mm
    return _edit_document(input_path, output_path, [op])


@mcp.tool()
def insert_table(
    input_path: str,
    output_path: str,
    rows: list[list[str]],
    header: bool = False,
    location: dict | None = None,
) -> dict[str, Any]:
    """표를 문서에 추가한다. rows = [[셀,셀,...], ...] (첫 행 머리행은 header=True).

    location: {marker:"본문텍스트"} 또는 {paragraph_index:N} = 본문 그 위치, 생략 = 본문 끝.
    """
    op = {"op": "add_table", "rows": rows, "header": header}
    if location:
        op["location"] = location
    return _edit_document(input_path, output_path, [op])


@mcp.tool()
def view_pages(path: str) -> dict[str, Any]:
    """문서를 페이지별로 나눠 각 페이지의 내용(텍스트/문단수/표수)을 반환.

    어떤 내용이 몇 페이지에 있는지, 페이지가 넘치는지 확인할 때 사용한다.
    """
    return page_view(path)


@mcp.tool()
def export_html(path: str) -> str:
    """문서를 HTML로 변환(브라우저 미리보기용)."""
    return load(path).export_html()


@mcp.tool()
def read_document(path: str) -> str:
    """참고문서(PDF/DOCX/HWPX/TXT 등)의 본문 텍스트를 추출해 반환.

    양식에 채울 데이터를 참고문서에서 가져올 때 사용한다.
    """
    return extract_document_text(path)


@mcp.tool()
def extract_text(path: str) -> str:
    """HWPX 문서 전체 텍스트를 추출(디버그/문맥 확인용)."""
    return load(path).export_text()


def main() -> None:
    """stdio MCP 서버 실행 진입점."""
    mcp.run()


if __name__ == "__main__":
    main()
