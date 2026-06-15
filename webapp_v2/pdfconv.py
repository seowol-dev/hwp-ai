"""HWPX → PDF 변환 (레이아웃 미리보기 HTML → Chrome 헤드리스 인쇄).

Hancom/LibreOffice 없이 미리보기용 PDF를 만든다. python-hwpx 의 layout_preview 로
페이지 박스 HTML을 만들고, 설치된 Chrome 헤드리스로 PDF로 인쇄한다.
각 미리보기 페이지(.hwpx-preview-page)를 인쇄 1페이지에 맞춘다.
"""

from __future__ import annotations

import os
import shutil
import signal
import subprocess
import tempfile
import time
from pathlib import Path

from hwpx.tools.layout_preview import render_layout_preview

_CHROME_CANDIDATES = [
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    shutil.which("google-chrome") or "",
    shutil.which("chromium") or "",
    shutil.which("chromium-browser") or "",
]


def chrome_path() -> str | None:
    for path in _CHROME_CANDIDATES:
        if path and Path(path).exists():
            return path
    return None


def _print_css(width_mm: float, height_mm: float) -> str:
    return f"""<style id="pdf-print">
    @page {{ size: {width_mm:.1f}mm {height_mm:.1f}mm; margin: 0; }}
    @media print {{
      html, body {{ margin: 0 !important; padding: 0 !important; background: #fff !important; }}
      .hwpx-preview-page {{
        margin: 0 !important; border: 0 !important; box-shadow: none !important;
        width: {width_mm:.1f}mm !important; height: {height_mm:.1f}mm !important;
        overflow: hidden; break-after: page; page-break-after: always;
      }}
      .hwpx-preview-page:last-child {{ break-after: auto; page-break-after: auto; }}
    }}</style>"""


def hwpx_to_pdf(hwpx_path: str | Path, out_pdf: str | Path, *, timeout: int = 40) -> Path:
    """hwpx_path 를 PDF로 변환해 out_pdf 에 저장하고 경로 반환."""
    chrome = chrome_path()
    if not chrome:
        raise RuntimeError("PDF 변환에 필요한 Chrome/Chromium 을 찾지 못했습니다.")

    preview = render_layout_preview(str(hwpx_path), mode="pages")
    width_mm = preview.pages[0].width_mm if preview.pages else 210.0
    height_mm = preview.pages[0].height_mm if preview.pages else 297.0

    html = preview.html
    css = _print_css(width_mm, height_mm)
    html = html.replace("</head>", css + "</head>") if "</head>" in html else css + html

    out_pdf = Path(out_pdf)
    with tempfile.TemporaryDirectory() as tmp:
        html_path = Path(tmp) / "preview.html"
        html_path.write_text(html, encoding="utf-8")
        profile = Path(tmp) / "profile"
        if out_pdf.exists():
            out_pdf.unlink()
        cmd = [
            chrome, "--headless", "--disable-gpu", "--no-sandbox",
            f"--user-data-dir={profile}",
            "--no-first-run", "--no-default-browser-check",
            "--disable-background-networking", "--disable-extensions", "--disable-sync",
            "--print-to-pdf-no-header",
            f"--print-to-pdf={out_pdf}",
            html_path.as_uri(),
        ]
        # 옛 headless 는 PDF 생성 후에도 종료하지 않으므로, 파일이 완성되면 직접 종료시킨다.
        proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                start_new_session=True)
        try:
            deadline = time.monotonic() + timeout
            last_size = -1
            while time.monotonic() < deadline:
                if out_pdf.exists():
                    size = out_pdf.stat().st_size
                    if size > 0 and size == last_size:
                        break  # 크기가 안정되면 완성된 것
                    last_size = size
                elif proc.poll() is not None:
                    break
                time.sleep(0.3)
        finally:
            try:
                os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
            except Exception:  # noqa: BLE001
                pass
    if not out_pdf.exists() or out_pdf.stat().st_size == 0:
        raise RuntimeError("Chrome PDF 변환에 실패했습니다.")
    return out_pdf
