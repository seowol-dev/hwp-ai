"""양식 HWPX 분석 → 채움 스키마(structured + freeform) 생성.

규칙은 ① 병합셀 dedup ② 라벨↔채울칸 짝짓기 ③ 예시/안내 스텐실 식별까지만 한다.
실제 값(○○○ → 이름, YY.MM.DD → 생년월일 등) 해석은 LLM 몫이므로,
각 슬롯에 현재 텍스트(current_text)와 라벨/문맥을 함께 실어 보낸다.
"""

from __future__ import annotations

from os import PathLike

from . import rules
from .document import load, ordered_tables
from .models import AnalysisResult, FreeformRegion, StructuredSlot


class _Counter:
    def __init__(self, prefix: str) -> None:
        self.prefix = prefix
        self.n = 0

    def __call__(self) -> str:
        self.n += 1
        return f"{self.prefix}{self.n}"


def analyze(template_path: str | PathLike[str]) -> AnalysisResult:
    """경로에서 양식을 열어 분석한다."""
    return analyze_document(load(template_path), template_name=str(template_path))


def analyze_document(document, template_name: str = "") -> AnalysisResult:
    """이미 열린 문서를 분석한다.

    - 네이티브 누름틀 → structured(kind=field)
    - 표의 채울 칸(빈칸/예시 스텐실): 라벨이 잡히면 structured(kind=cell),
      못 잡으면 freeform. 병합셀은 anchor 기준 1회만.
    - 본문 플레이스홀더 토큰 → structured(kind=placeholder)
    - 본문 밑줄 빈칸 / 빈 불릿 골격 → freeform
    """
    sid = _Counter("s")
    fid = _Counter("f")
    structured: list[StructuredSlot] = []
    freeform: list[FreeformRegion] = []
    n_cell = n_placeholder = n_field = 0

    # 1) 네이티브 폼 필드(누름틀)
    for index, fld in enumerate(document.list_form_fields()):
        name = fld.get("name") or fld.get("field_id") or f"필드{index + 1}"
        structured.append(
            StructuredSlot(
                id=sid(),
                kind="field",
                label=str(name),
                context=str(fld.get("text", "")),
                current_text=str(fld.get("text", "")),
                field_index=index,
            )
        )
        n_field += 1

    # 2) 표: anchor 기준 dedup → 채울 칸 식별 → 라벨 짝짓기
    for ti, table in enumerate(ordered_tables(document)):
        anchors = _anchor_cells(table)
        for (ar, ac), text in sorted(anchors.items()):
            if not rules.is_fillable_cell(text):
                continue  # 라벨/헤더/주석 등 정적 셀은 건너뜀
            label = _find_label(anchors, ar, ac)
            current = text.strip()
            location = {"kind": "table_cell", "table_index": ti, "row": ar, "col": ac}
            if label:
                structured.append(
                    StructuredSlot(
                        id=sid(),
                        kind="cell",
                        label=label,
                        context=f"표{ti}",
                        current_text=current,
                        table_index=ti,
                        row=ar,
                        col=ac,
                    )
                )
                n_cell += 1
            else:
                freeform.append(
                    FreeformRegion(
                        id=fid(),
                        location=location,
                        surrounding_text=current or "(빈 셀)",
                        hint=f"표{ti} 셀({ar},{ac}) — 라벨 미상",
                    )
                )

    # 3) 본문 문단: 플레이스홀더 + 밑줄 빈칸 + 빈 불릿 골격
    for index, paragraph in enumerate(document.paragraphs):
        text = paragraph.text or ""
        for token, label, _kind in rules.find_placeholders(text):
            structured.append(
                StructuredSlot(
                    id=sid(),
                    kind="placeholder",
                    label=label,
                    context=text.strip(),
                    token=token,
                )
            )
            n_placeholder += 1
        for blank in rules.find_blanks(text):
            freeform.append(
                FreeformRegion(
                    id=fid(),
                    location={"kind": "body_paragraph", "paragraph_index": index},
                    surrounding_text=text.strip(),
                    hint="본문 밑줄 빈칸",
                    token=blank,
                )
            )
        if rules.is_writing_skeleton(text):
            freeform.append(
                FreeformRegion(
                    id=fid(),
                    location={"kind": "body_paragraph", "paragraph_index": index},
                    surrounding_text=_skeleton_context(document, index),
                    hint="본문 자유서술(빈 불릿)",
                )
            )

    summary = (
        f"표 셀 슬롯 {n_cell}개, 플레이스홀더 {n_placeholder}개, "
        f"누름틀 {n_field}개, freeform {len(freeform)}개"
    )
    return AnalysisResult(
        template=template_name,
        structured=structured,
        freeform=freeform,
        summary=summary,
    )


def _anchor_cells(table) -> dict[tuple[int, int], str]:
    """병합셀을 anchor(좌상단) 기준으로 1회씩만 모아 {(row,col): text} 반환."""
    anchors: dict[tuple[int, int], str] = {}
    for grid in table.iter_grid():
        anchor = tuple(grid.anchor)
        if anchor in anchors:
            continue
        anchors[anchor] = grid.cell.text or ""
    return anchors


def _find_label(anchors: dict[tuple[int, int], str], row: int, col: int) -> str | None:
    """채울 칸의 라벨을 왼쪽→위 순서로 탐색.

    왼쪽은 '라벨 | 값' 형태라 바로 인접 칸만 본다. 위쪽은 '헤더행 + 데이터행'
    형태가 많아 채울 셀(빈칸/예시)을 건너뛰며 컬럼 헤더까지 거슬러 올라간다.
    """
    # 같은 행에서 바로 왼쪽
    for c in range(col - 1, -1, -1):
        if (row, c) not in anchors:
            continue
        text = anchors[(row, c)]
        if _is_label_cell(text):
            return rules.strip_label(text)
        break  # 바로 왼쪽이 라벨이 아니면 더 왼쪽은 보지 않음
    # 같은 열에서 위로(채울 셀은 건너뛰며 컬럼 헤더 탐색)
    for r in range(row - 1, -1, -1):
        if (r, col) not in anchors:
            continue
        text = anchors[(r, col)]
        if _is_label_cell(text):
            return rules.strip_label(text)
        if rules.is_fillable_cell(text):
            continue  # 위쪽 데이터/빈 셀은 건너뛰고 헤더 계속 탐색
        break  # 라벨도 채울칸도 아닌 정적 셀을 만나면 중단
    return None


def _is_label_cell(text: str) -> bool:
    """라벨로 쓸 수 있는 셀(비어있지 않고 예시/안내가 아니며 라벨처럼 보임)."""
    if rules.is_fillable_cell(text):
        return False
    return rules.looks_like_label(text)


def _skeleton_context(document, index: int) -> str:
    """빈 불릿 골격 위쪽의 가장 가까운 비어있지 않은 문단을 문맥으로."""
    paragraphs = list(document.paragraphs)
    for i in range(index - 1, max(index - 6, -1), -1):
        text = (paragraphs[i].text or "").strip()
        if text and not rules.is_writing_skeleton(text):
            return f"…{text}"
    return "(자유서술 자리)"
