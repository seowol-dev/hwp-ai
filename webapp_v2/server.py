"""HWPX 양식 채움 에이전트 웹앱 v2 — FastAPI 백엔드.

온보딩(프로필·Claude 연결) → 탭형 메인(작업/대시보드/설정).
전역 설정·규칙·토큰 사용량은 영속화되어 모든 세션에 적용된다.

실행: uvicorn webapp_v2.server:app  (프로젝트 루트, .venv 활성화)
"""

from __future__ import annotations

import asyncio
import json
import shutil
import uuid
from datetime import datetime
from pathlib import Path

from fastapi import Body, FastAPI, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool

from hwpx_filler import analyze, extract_document_text
from hwpx_filler.document import load
from hwpx_filler.extractors import SUPPORTED_SUFFIXES

from . import config, greeting
from .agent import AgentSession, test_connection
from .pdfconv import hwpx_to_pdf

BASE_DIR = Path(__file__).resolve().parent
SESSIONS_DIR = BASE_DIR / "sessions"
SESSIONS_DIR.mkdir(exist_ok=True)
STATIC_DIR = BASE_DIR / "static"
IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp")

app = FastAPI(title="CLAUDE-HWP")
_sessions: dict[str, AgentSession] = {}
_primed: set[str] = set()  # 이번 프로세스에서 이전 대화 맥락을 주입한 채팅


class _Job:
    """채팅 1턴의 백그라운드 실행 — 클라이언트가 나가도 계속 돌아간다."""

    def __init__(self) -> None:
        self.events: list[dict] = []
        self.subscribers: set[asyncio.Queue] = set()
        self.done = False
        self.task: asyncio.Task | None = None


_jobs: dict[str, _Job] = {}


def _ndjson(ev: dict) -> str:
    return json.dumps(ev, ensure_ascii=False) + "\n"


async def _run_job(session_id: str, agent: AgentSession, message: str) -> None:
    """에이전트를 끝까지 실행(요청과 분리). 결과는 chat.jsonl 에 저장."""
    job = _jobs[session_id]
    parts: list[str] = []
    try:
        async for ev in agent.chat(message):
            if ev.get("type") == "text":
                parts.append(ev["text"])
            elif ev.get("type") == "done":
                config.record_usage(session_id=session_id, model=ev.get("model", ""),
                                    usage=ev.get("usage"), cost_usd=ev.get("cost_usd"))
            job.events.append(ev)
            for q in list(job.subscribers):
                try:
                    q.put_nowait(ev)
                except Exception:  # noqa: BLE001
                    pass
    finally:
        _append_chat(session_id, "assistant", "".join(parts).strip())
        job.done = True
        for q in list(job.subscribers):
            try:
                q.put_nowait({"type": "end"})
            except Exception:  # noqa: BLE001
                pass


async def _subscribe(job: _Job):
    """이미 쌓인 이벤트를 재생한 뒤 라이브 이벤트를 흘려보낸다."""
    for ev in list(job.events):
        yield _ndjson(ev)
    if job.done:
        return
    q: asyncio.Queue = asyncio.Queue()
    job.subscribers.add(q)
    try:
        while True:
            ev = await q.get()
            if ev.get("type") == "end":
                break
            yield _ndjson(ev)
    finally:
        job.subscribers.discard(q)


# --------------------------------------------------------------------------- #
# 세션 헬퍼
# --------------------------------------------------------------------------- #
def _session_dir(session_id: str) -> Path:
    path = SESSIONS_DIR / session_id
    if not path.is_dir():
        raise HTTPException(404, "세션을 찾을 수 없습니다.")
    return path


def _get_agent(session_id: str) -> AgentSession:
    directory = _session_dir(session_id)
    agent = _sessions.get(session_id)
    if agent is None:
        agent = AgentSession(directory.resolve())
        _sessions[session_id] = agent
    return agent


def _meta(session_id: str) -> Path:
    return SESSIONS_DIR / session_id / "session.json"


def _save_meta(session_id: str, **fields) -> dict:
    meta = _load_meta(session_id)
    meta.update(fields)
    _meta(session_id).write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    return meta


def _load_meta(session_id: str) -> dict:
    path = _meta(session_id)
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            pass
    return {}


def _chat_path(session_id: str) -> Path:
    return SESSIONS_DIR / session_id / "chat.jsonl"


def _append_chat(session_id: str, role: str, text: str) -> None:
    if not text:
        return
    with open(_chat_path(session_id), "a", encoding="utf-8") as fh:
        fh.write(json.dumps({"role": role, "text": text}, ensure_ascii=False) + "\n")


def _read_chat(session_id: str) -> list[dict]:
    path = _chat_path(session_id)
    if not path.exists():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            try:
                out.append(json.loads(line))
            except Exception:  # noqa: BLE001
                pass
    return out


def _dir_files(session_id: str, subdir: str) -> list[Path]:
    directory = SESSIONS_DIR / session_id / subdir
    return [p for p in sorted(directory.glob("*")) if p.is_file()] if directory.exists() else []


def _subdir(session_id: str, name: str) -> Path:
    path = _session_dir(session_id) / name
    path.mkdir(exist_ok=True)
    return path


def _safe_file(session_id: str, filename: str) -> Path:
    directory = _session_dir(session_id)
    target = (directory / filename).resolve()
    if directory.resolve() not in target.parents:
        raise HTTPException(400, "잘못된 파일 경로")
    if not target.exists():
        raise HTTPException(404, f"파일 없음: {filename}")
    return target


# --------------------------------------------------------------------------- #
# 설정 / 온보딩 / 대시보드
# --------------------------------------------------------------------------- #
@app.get("/api/config")
async def get_config():
    return config.public_config()


@app.post("/api/onboarding")
async def onboarding(payload: dict = Body(...)):
    config.complete_onboarding(payload.get("profile", {}), payload.get("settings", {}))
    return config.public_config()


@app.post("/api/settings")
async def set_settings(payload: dict = Body(...)):
    config.update_settings(payload or {})
    # 설정 변경은 새 세션부터 적용 → 기존 에이전트/맥락 캐시 비움
    _sessions.clear(); _primed.clear()
    return config.public_config()


@app.post("/api/profile")
async def set_profile(payload: dict = Body(...)):
    config.update_profile(payload or {})
    _sessions.clear(); _primed.clear()
    return config.public_config()


@app.post("/api/claude/test")
async def claude_test():
    return await test_connection()


@app.get("/api/greeting")
async def api_greeting():
    """접속 인사말(시간·방문기록·날씨 기반, 토큰 미사용)."""
    visit = config.record_visit()
    cfg = config.load_config()
    return await run_in_threadpool(greeting.build_greeting, cfg["profile"], visit)


@app.get("/api/dashboard")
async def dashboard():
    data = config.dashboard_data()
    data["session_count"] = sum(
        1 for d in SESSIONS_DIR.iterdir() if d.is_dir() and (d / "input.hwpx").exists()
    )
    rate = await run_in_threadpool(config.usd_krw_rate)
    data["usd_krw"] = round(rate, 1)
    data["totals"]["cost_krw"] = round(data["totals"]["cost_usd"] * rate)
    return data


# --------------------------------------------------------------------------- #
# 세션 관리
# --------------------------------------------------------------------------- #
@app.get("/api/sessions")
async def list_sessions():
    items = []
    for directory in SESSIONS_DIR.iterdir():
        if not directory.is_dir() or not (directory / "input.hwpx").exists():
            continue
        meta = _load_meta(directory.name)
        items.append({
            "id": directory.name,
            "title": meta.get("title") or directory.name,
            "created": meta.get("created", ""),
            "summary": meta.get("summary", ""),
        })
    items.sort(key=lambda x: x["created"], reverse=True)
    return {"sessions": items}


@app.get("/api/sessions/{session_id}")
async def session_detail(session_id: str):
    _session_dir(session_id)
    _get_agent(session_id)
    return {
        **_load_meta(session_id),
        "id": session_id,
        "chat": _read_chat(session_id),
        "files": [{"name": p.name, "size": p.stat().st_size}
                  for p in sorted((SESSIONS_DIR / session_id).glob("*.hwpx"))],
        "references": [{"name": p.name} for p in _dir_files(session_id, "references")],
        "images": [{"name": p.name} for p in _dir_files(session_id, "images")],
    }


@app.post("/api/sessions/{session_id}/rename")
async def rename_session(session_id: str, title: str = Form(...)):
    _session_dir(session_id)
    _save_meta(session_id, title=title)
    return {"id": session_id, "title": title}


@app.delete("/api/sessions/{session_id}")
async def delete_session(session_id: str):
    directory = _session_dir(session_id)
    agent = _sessions.pop(session_id, None)
    _primed.discard(session_id)
    if agent is not None:
        try:
            await agent.close()
        except Exception:  # noqa: BLE001
            pass
    shutil.rmtree(directory, ignore_errors=True)
    return {"deleted": session_id}


# --------------------------------------------------------------------------- #
# 업로드
# --------------------------------------------------------------------------- #
@app.post("/api/upload")
async def upload(file: UploadFile):
    if not file.filename or not file.filename.lower().endswith(".hwpx"):
        raise HTTPException(400, ".hwpx 파일만 업로드할 수 있습니다.")
    session_id = uuid.uuid4().hex[:12]
    directory = SESSIONS_DIR / session_id
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "input.hwpx").write_bytes(await file.read())
    _sessions[session_id] = AgentSession(directory.resolve())
    try:
        summary = analyze(str(directory / "input.hwpx")).summary
    except Exception as exc:  # noqa: BLE001
        summary = f"(분석 실패: {exc})"
    _save_meta(session_id, id=session_id, title=file.filename, original_name=file.filename,
               created=datetime.now().isoformat(timespec="seconds"), summary=summary)
    return {"session_id": session_id, "original_name": file.filename, "summary": summary}


@app.post("/api/upload_reference")
async def upload_reference(session_id: str = Form(...), file: UploadFile = None):
    references = _subdir(session_id, "references")
    if not file or not file.filename:
        raise HTTPException(400, "파일이 없습니다.")
    if Path(file.filename).suffix.lower() not in SUPPORTED_SUFFIXES:
        raise HTTPException(400, f"지원 형식: {', '.join(SUPPORTED_SUFFIXES)}")
    target = references / Path(file.filename).name
    target.write_bytes(await file.read())
    try:
        note = f"{len(extract_document_text(str(target)))}자 추출됨"
    except Exception as exc:  # noqa: BLE001
        note = f"(추출 실패: {exc})"
    return {"name": target.name, "note": note}


@app.get("/api/references/{session_id}")
async def list_references(session_id: str):
    return {"references": [{"name": p.name, "size": p.stat().st_size} for p in _dir_files(session_id, "references")]}


@app.post("/api/upload_image")
async def upload_image(session_id: str = Form(...), file: UploadFile = None):
    images = _subdir(session_id, "images")
    if not file or not file.filename:
        raise HTTPException(400, "파일이 없습니다.")
    if Path(file.filename).suffix.lower() not in IMAGE_SUFFIXES:
        raise HTTPException(400, f"이미지 형식만 가능: {', '.join(IMAGE_SUFFIXES)}")
    target = images / Path(file.filename).name
    target.write_bytes(await file.read())
    return {"name": target.name}


@app.get("/api/images/{session_id}")
async def list_session_images(session_id: str):
    return {"images": [{"name": p.name, "size": p.stat().st_size} for p in _dir_files(session_id, "images")]}


@app.get("/api/image/{session_id}/{filename}")
async def get_image(session_id: str, filename: str):
    directory = _subdir(session_id, "images")
    target = (directory / filename).resolve()
    if directory.resolve() not in target.parents or not target.exists():
        raise HTTPException(404, "이미지 없음")
    return FileResponse(target)


# --------------------------------------------------------------------------- #
# 채팅
# --------------------------------------------------------------------------- #
@app.post("/api/chat")
async def chat(session_id: str = Form(...), message: str = Form(...), web: bool = Form(False)):
    agent = _get_agent(session_id)
    await agent.set_web(web)

    # 이어서 작업: 새로 띄운(또는 재시작 후) 에이전트면 이전 대화 맥락을 한 번 주입
    preamble = ""
    if session_id not in _primed:
        _primed.add(session_id)
        history = _read_chat(session_id)
        if history:
            recent = history[-8:]
            convo = "\n".join(
                ("사용자" if m.get("role") == "user" else "어시스턴트") + ": " + (m.get("text", "")[:600])
                for m in recent
            )
            preamble = (
                "[이어서 작업하기 — 아래는 이 문서로 사용자와 나눈 이전 대화입니다. "
                "결과 문서(output.hwpx)에는 이미 이 작업이 반영돼 있으니 그 위에 이어서 작업하세요.]\n"
                + convo + "\n\n[이제 사용자의 새 요청]\n"
            )

    augmented = preamble + message
    refs = _dir_files(session_id, "references")
    if refs:
        augmented += "\n\n[참고문서 목록 — 필요하면 read_document로 읽으세요]\n" + \
            "\n".join(f"- {p.resolve()}" for p in refs)
    imgs = _dir_files(session_id, "images")
    if imgs:
        augmented += "\n\n[첨부 이미지 목록 — insert_image(image_path)로 삽입]\n" + \
            "\n".join(f"- {p.resolve()}" for p in imgs)
    existing = _jobs.get(session_id)
    if existing and not existing.done:
        raise HTTPException(409, "이미 작업이 진행 중입니다.")

    _append_chat(session_id, "user", message)

    # 요청과 분리된 백그라운드 태스크로 실행 → 브라우저를 나가도 계속 진행
    job = _Job()
    _jobs[session_id] = job
    job.task = asyncio.create_task(_run_job(session_id, agent, augmented))

    return StreamingResponse(_subscribe(job), media_type="application/x-ndjson")


@app.get("/api/chat_status/{session_id}")
async def chat_status(session_id: str):
    """현재 백그라운드 작업이 진행 중인지."""
    job = _jobs.get(session_id)
    return {"running": bool(job and not job.done)}


@app.get("/api/chat_stream/{session_id}")
async def chat_stream(session_id: str):
    """진행 중(또는 방금 끝난) 백그라운드 작업의 스트림에 다시 연결."""
    job = _jobs.get(session_id)
    if not job:
        return StreamingResponse(iter(()), media_type="application/x-ndjson")
    return StreamingResponse(_subscribe(job), media_type="application/x-ndjson")


# --------------------------------------------------------------------------- #
# 결과 파일 / 미리보기
# --------------------------------------------------------------------------- #
@app.get("/api/files/{session_id}")
async def list_files(session_id: str):
    directory = _session_dir(session_id)
    return {"files": [{"name": p.name, "size": p.stat().st_size} for p in sorted(directory.glob("*.hwpx"))]}


@app.get("/api/download/{session_id}/{filename}")
async def download(session_id: str, filename: str):
    target = _safe_file(session_id, filename)
    return FileResponse(target, media_type="application/octet-stream", filename=filename)


@app.get("/api/preview/{session_id}/{filename}", response_class=HTMLResponse)
async def preview(session_id: str, filename: str):
    target = _safe_file(session_id, filename)
    try:
        html = load(str(target)).export_html()
    except Exception as exc:  # noqa: BLE001
        html = f"<html><body><p>미리보기 변환 실패: {exc}</p></body></html>"
    return HTMLResponse(html)


@app.get("/api/preview_html/{session_id}/{filename}", response_class=HTMLResponse)
async def preview_html(session_id: str, filename: str):
    """레이아웃 HTML 미리보기(수정 페이지용 — 스크롤·페이지 위치 추적 가능, 같은 출처)."""
    target = _safe_file(session_id, filename)
    try:
        from hwpx.tools.layout_preview import render_layout_preview
        html = render_layout_preview(str(target), mode="pages").html
    except Exception as exc:  # noqa: BLE001
        html = f"<html><body><p>미리보기 변환 실패: {exc}</p></body></html>"
    return HTMLResponse(html)


@app.get("/api/preview_pdf/{session_id}/{filename}")
async def preview_pdf(session_id: str, filename: str):
    """hwpx 를 PDF로 변환해 반환(미리보기용). mtime 기준 캐시."""
    src = _safe_file(session_id, filename)
    pdf = src.with_suffix(".pdf")
    if (not pdf.exists()) or pdf.stat().st_mtime < src.stat().st_mtime:
        try:
            await run_in_threadpool(hwpx_to_pdf, src, pdf)
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(500, f"PDF 변환 실패: {exc}")
    return FileResponse(pdf, media_type="application/pdf", headers={"Cache-Control": "no-store"})


app.mount("/", StaticFiles(directory=str(STATIC_DIR), html=True), name="static")
