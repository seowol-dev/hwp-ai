"""hwpx_filler — HWPX 양식 자동 채움 라이브러리.

핵심 API:
    analyze(template_path) -> AnalysisResult   # 채움 스키마 생성
    fill(template, output, values, freeform)   # 값 적용 후 저장
"""

from __future__ import annotations

from .analyzer import analyze, analyze_document
from .extractors import extract_document_text
from .filler import fill
from .layout import page_view
from .operations import apply_operations, available_operations, edit_document
from .models import AnalysisResult, FillResult, FreeformRegion, StructuredSlot

__all__ = [
    "analyze",
    "analyze_document",
    "fill",
    "edit_document",
    "apply_operations",
    "available_operations",
    "extract_document_text",
    "page_view",
    "AnalysisResult",
    "FillResult",
    "StructuredSlot",
    "FreeformRegion",
]

__version__ = "0.1.0"
