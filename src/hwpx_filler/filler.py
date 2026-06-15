"""채움 스키마 + 값(JSON) + freeform(자연어) → 적용 후 저장."""

from __future__ import annotations

from os import PathLike
from typing import Any, Mapping

from .analyzer import analyze_document
from .document import load, ordered_tables, save
from .models import FillResult, FreeformRegion, StructuredSlot


def fill(
    template_path: str | PathLike[str],
    output_path: str | PathLike[str],
    values: Mapping[str, Any] | None = None,
    freeform: Mapping[str, Any] | None = None,
) -> FillResult:
    """양식을 채워 ``output_path`` 로 저장.

    Args:
        values: ``{slot_id: 값}`` — structured 슬롯용(JSON).
        freeform: ``{region_id: 자연어 텍스트}`` — freeform 영역용.
    """
    document = load(template_path)
    applied, failed = apply_fill(document, values, freeform)
    out = save(document, output_path)
    return FillResult(applied=applied, failed=failed, output_path=out)


def apply_fill(
    document,
    values: Mapping[str, Any] | None = None,
    freeform: Mapping[str, Any] | None = None,
) -> tuple[list[dict], list[dict]]:
    """이미 열린 문서에 값을 적용하고 (applied, failed) 를 반환(저장은 호출측)."""
    values = dict(values or {})
    freeform = dict(freeform or {})

    # 슬롯 id 는 현재 문서 분석으로 재구성한다(호출 간 상태 비저장).
    schema = analyze_document(document)
    by_id = {s.id: s for s in schema.structured}
    ff_by_id = {r.id: r for r in schema.freeform}

    applied: list[dict] = []
    failed: list[dict] = []

    for slot_id, value in values.items():
        slot = by_id.get(slot_id)
        if slot is None:
            failed.append({"id": slot_id, "reason": "알 수 없는 슬롯 id"})
            continue
        try:
            ok = _apply_structured(document, slot, str(value))
        except Exception as exc:  # noqa: BLE001 - 실패 사유를 결과에 담는다
            failed.append({"id": slot_id, "kind": slot.kind, "reason": str(exc)})
            continue
        record = {"id": slot_id, "kind": slot.kind, "label": slot.label, "value": value}
        if ok:
            applied.append(record)
        else:
            failed.append({**record, "reason": "일치하는 대상 없음"})

    for region_id, text in freeform.items():
        region = ff_by_id.get(region_id)
        if region is None:
            failed.append({"id": region_id, "reason": "알 수 없는 freeform id"})
            continue
        try:
            ok = _apply_freeform(document, region, str(text))
        except Exception as exc:  # noqa: BLE001
            failed.append({"id": region_id, "kind": "freeform", "reason": str(exc)})
            continue
        record = {"id": region_id, "kind": "freeform", "value": text}
        if ok:
            applied.append(record)
        else:
            failed.append({**record, "reason": "적용 위치를 찾지 못함"})

    return applied, failed


def _apply_structured(document, slot: StructuredSlot, value: str) -> bool:
    if slot.kind == "placeholder":
        return document.replace_text_in_runs(slot.token, value) > 0

    if slot.kind == "cell":
        return _set_cell(document, slot.table_index, slot.row, slot.col, value)

    if slot.kind == "field":
        document.fill_form_field(value, field_index=slot.field_index)
        return True

    return False


def _apply_freeform(document, region: FreeformRegion, text: str) -> bool:
    loc = region.location
    kind = loc.get("kind")

    if kind in ("table_cell", "table_cell_paragraph"):
        return _set_cell(document, loc.get("table_index"), loc.get("row"), loc.get("col"), text)

    if kind == "body_paragraph":
        paragraph = _body_paragraph(document, loc.get("paragraph_index"))
        if paragraph is None:
            return False
        if region.token:  # 밑줄 빈칸만 교체(주변 텍스트 보존)
            for run in paragraph.runs:
                if region.token in run.text:
                    run.text = run.text.replace(region.token, text)
                    return True
            return False
        paragraph.clear_text()
        paragraph.add_run(text)
        return True

    return False


def _set_cell(document, table_index, row, col, value: str) -> bool:
    if table_index is None or row is None or col is None:
        return False
    tables = ordered_tables(document)
    if not (0 <= table_index < len(tables)):
        return False
    cell = tables[table_index].cell(row, col)  # 병합셀은 anchor 셀 반환
    cell.set_text(value)
    return True


def _body_paragraph(document, index):
    if index is None:
        return None
    paragraphs = list(document.paragraphs)
    if 0 <= index < len(paragraphs):
        return paragraphs[index]
    return None
