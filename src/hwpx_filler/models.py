"""분석/채움 결과를 표현하는 dataclass들.

모든 객체는 ``to_dict()`` 로 JSON 직렬화 가능한 dict를 만든다.
MCP 서버는 이 dict를 그대로 LLM에게 넘긴다.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class StructuredSlot:
    """규칙으로 잡힌 채움 슬롯. LLM은 ``id`` 를 키로 값을 돌려준다.

    kind 별 디스패치 메타:
      - ``placeholder``: ``token`` (정확한 검색 문자열)을 값으로 치환
      - ``table``: ``path`` ("라벨 > right") 또는 (table_index,row,col) 셀에 값 입력
      - ``field``: 네이티브 누름틀, ``field_index`` 로 채움
    """

    id: str
    kind: str  # 'placeholder' | 'table' | 'field'
    label: str
    context: str = ""
    current_text: str = ""
    # --- 디스패치 메타 (kind 에 따라 일부만 채워짐) ---
    token: str | None = None
    path: str | None = None
    field_index: int | None = None
    table_index: int | None = None
    row: int | None = None
    col: int | None = None

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "id": self.id,
            "kind": self.kind,
            "label": self.label,
        }
        if self.context:
            out["context"] = self.context[:60]
        if self.current_text:
            out["current_text"] = self.current_text[:50]
        for key in ("token", "path", "field_index", "table_index", "row", "col"):
            value = getattr(self, key)
            if value is not None:
                out[key] = value
        return out


@dataclass
class FreeformRegion:
    """규칙으로 값을 정할 수 없어 LLM이 자연어로 채워야 하는 영역."""

    id: str
    location: dict[str, Any]
    surrounding_text: str = ""
    hint: str = ""
    token: str | None = None  # 밑줄 빈칸 등 치환 대상이 있으면 보관

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "id": self.id,
            "location": self.location,
        }
        if self.surrounding_text:
            out["surrounding_text"] = self.surrounding_text[:90]
        if self.hint:
            out["hint"] = self.hint
        if self.token:
            out["token"] = self.token
        return out


@dataclass
class AnalysisResult:
    template: str
    structured: list[StructuredSlot] = field(default_factory=list)
    freeform: list[FreeformRegion] = field(default_factory=list)
    summary: str = ""

    def slot_by_id(self, slot_id: str) -> StructuredSlot | None:
        return next((s for s in self.structured if s.id == slot_id), None)

    def region_by_id(self, region_id: str) -> FreeformRegion | None:
        return next((r for r in self.freeform if r.id == region_id), None)

    def to_dict(self) -> dict[str, Any]:
        return {
            "template": self.template,
            "summary": self.summary,
            "structured": [s.to_dict() for s in self.structured],
            "freeform": [r.to_dict() for r in self.freeform],
        }


@dataclass
class FillResult:
    applied: list[dict[str, Any]] = field(default_factory=list)
    failed: list[dict[str, Any]] = field(default_factory=list)
    output_path: str = ""

    @property
    def applied_count(self) -> int:
        return len(self.applied)

    @property
    def failed_count(self) -> int:
        return len(self.failed)

    def to_dict(self) -> dict[str, Any]:
        return {
            "output_path": self.output_path,
            "applied_count": self.applied_count,
            "failed_count": self.failed_count,
            "applied": self.applied,
            "failed": self.failed,
        }
