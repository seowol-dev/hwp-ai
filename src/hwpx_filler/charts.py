"""차트/그래프를 matplotlib로 렌더해 PNG 바이트로 반환.

HWPX에는 네이티브 차트 API가 없으므로, 차트를 이미지로 렌더해
``add_picture`` 로 삽입한다(operations.insert_chart 에서 사용).
한글 라벨이 깨지지 않도록 macOS 한글 폰트를 등록한다.
"""

from __future__ import annotations

import os
from io import BytesIO
from typing import Any

import matplotlib

matplotlib.use("Agg")  # GUI 없는 백엔드
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib import font_manager  # noqa: E402

# 한글 폰트 등록 (있는 것 중 첫 번째)
_KOREAN_FONT_CANDIDATES = [
    # macOS
    "/System/Library/Fonts/AppleSDGothicNeo.ttc",
    "/System/Library/Fonts/Supplemental/AppleGothic.ttf",
    "/Library/Fonts/AppleGothic.ttf",
    # Linux (apt: fonts-nanum / fonts-noto-cjk)
    "/usr/share/fonts/truetype/nanum/NanumGothic.ttf",
    "/usr/share/fonts/truetype/nanum/NanumBarunGothic.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJKkr-Regular.otf",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
    # 사용자 폰트
    str(os.path.expanduser("~/.fonts/NanumGothic.ttf")),
]


def _register_korean_font() -> None:
    for path in _KOREAN_FONT_CANDIDATES:
        if os.path.exists(path):
            try:
                font_manager.fontManager.addfont(path)
                name = font_manager.FontProperties(fname=path).get_name()
                plt.rcParams["font.family"] = name
                break
            except Exception:
                continue
    plt.rcParams["axes.unicode_minus"] = False  # 음수 부호 깨짐 방지


_register_korean_font()

SUPPORTED_TYPES = ("bar", "barh", "line", "pie", "scatter")


def render_chart(spec: dict[str, Any]) -> bytes:
    """차트 사양(dict)을 받아 PNG 바이트를 반환.

    spec 예시::

        {
          "type": "bar",            # bar | barh | line | pie | scatter
          "title": "분기 매출",
          "x_label": "분기", "y_label": "매출(억)",
          "data": {
            "labels": ["1Q", "2Q", "3Q", "4Q"],
            "series": [
              {"name": "국내", "values": [10, 12, 9, 15]},
              {"name": "해외", "values": [5, 7, 8, 11]}
            ]
          },
          "width_px": 1000, "height_px": 600
        }

    pie 는 첫 번째 series 값만 사용한다.
    """
    chart_type = (spec.get("type") or "bar").lower()
    if chart_type not in SUPPORTED_TYPES:
        raise ValueError(f"지원하지 않는 차트 종류: {chart_type} (가능: {SUPPORTED_TYPES})")

    data = spec.get("data") or {}
    labels = data.get("labels") or []
    series = data.get("series") or []
    if not series:
        raise ValueError("data.series 가 비어 있습니다")

    w = (spec.get("width_px") or 1000) / 100
    h = (spec.get("height_px") or 600) / 100
    fig, ax = plt.subplots(figsize=(w, h), dpi=100)

    try:
        if chart_type == "pie":
            values = series[0].get("values") or []
            ax.pie(values, labels=labels or None, autopct="%1.1f%%", startangle=90)
            ax.axis("equal")
        elif chart_type == "scatter":
            for s in series:
                ax.scatter(labels or range(len(s["values"])), s["values"], label=s.get("name"))
            if any(s.get("name") for s in series):
                ax.legend()
        elif chart_type == "line":
            for s in series:
                ax.plot(labels or range(len(s["values"])), s["values"], marker="o", label=s.get("name"))
            if any(s.get("name") for s in series):
                ax.legend()
        else:  # bar / barh
            _draw_bars(ax, labels, series, horizontal=(chart_type == "barh"))

        if spec.get("title"):
            ax.set_title(spec["title"], fontsize=14, fontweight="bold")
        if spec.get("x_label"):
            ax.set_xlabel(spec["x_label"])
        if spec.get("y_label"):
            ax.set_ylabel(spec["y_label"])
        fig.tight_layout()

        buf = BytesIO()
        fig.savefig(buf, format="png", bbox_inches="tight")
        return buf.getvalue()
    finally:
        plt.close(fig)


def render_python_chart(code: str, *, width_px: int = 1000, height_px: int = 600) -> bytes:
    """사용자(에이전트)가 작성한 파이썬 matplotlib 코드를 실행해 PNG 를 반환.

    실행 네임스페이스에 다음이 미리 주입된다:
      - ``plt`` (matplotlib.pyplot), ``np`` (numpy), ``math``
      - ``fig`` (생성된 Figure), ``ax`` (기본 Axes)
    코드는 plt/ax 로 자유롭게 그래프를 그리면 되고, 마지막에 현재 Figure 가
    이미지로 저장된다. (로컬 신뢰 환경 전용 — 임의 파이썬을 실행함)
    """
    import math

    import numpy as np

    plt.close("all")
    fig = plt.figure(figsize=(width_px / 100, height_px / 100), dpi=100)
    namespace = {
        "__builtins__": __builtins__,
        "plt": plt,
        "np": np,
        "math": math,
        "fig": fig,
        "ax": fig.gca(),
    }
    try:
        exec(code, namespace)  # noqa: S102 - 로컬 신뢰 환경의 의도된 실행
        buf = BytesIO()
        plt.gcf().savefig(buf, format="png", bbox_inches="tight")
        return buf.getvalue()
    finally:
        plt.close("all")


def _draw_bars(ax, labels, series, *, horizontal: bool) -> None:
    import numpy as np

    n = len(series)
    count = len(labels) if labels else len(series[0]["values"])
    x = np.arange(count)
    width = 0.8 / max(n, 1)
    for i, s in enumerate(series):
        offset = (i - (n - 1) / 2) * width
        if horizontal:
            ax.barh(x + offset, s["values"], height=width, label=s.get("name"))
        else:
            ax.bar(x + offset, s["values"], width=width, label=s.get("name"))
    if labels:
        if horizontal:
            ax.set_yticks(x, labels)
        else:
            ax.set_xticks(x, labels)
    if n > 1:
        ax.legend()
