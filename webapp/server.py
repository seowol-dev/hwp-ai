"""HWPX 양식 채움 에이전트 웹앱 — FastAPI 백엔드.

기능: 양식 업로드 → 대화로 채움/이미지/차트 지시(Claude Agent SDK) →
결과 다운로드/미리보기. 세션은 디스크에 영속화되어 재시작 후에도 유지·관리된다.

실행: uvicorn webapp.server:app  (프로젝트 루트에서, .venv 활성화 상태)
"""

from __future__ import annotations

import json
import shutil
import uuid
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from hwpx_filler import analyze, extract_document_text
from hwpx_filler.document import load
from hwpx_filler.extractors import SUPPORTED_SUFFIXES

from .agent import AgentSession

BASE_DIR = Path(__file__).resolve().parent
SESSIONS_DIR = BASE_DIR / "sessions"
SESSIONS_DIR.mkdir(exist_ok=True)
STATIC_DIR = BASE_DIR / "static"
IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp")

app = FastAPI(title="HWPX 양식 채움 에이전트")

# 세션 id → AgentSession (메모리 캐시; 디스크에서 지연 복원)
_sessions: dict[str, AgentSession] = {}


# --------------------------------------------------------------------------- #
# 세션 영속화 헬퍼
# --------------------------------------------------------------------------- #
def _session_dir(session_id: str) -> Path:
    path = SESSIONS_DIR / session_id
    if not path.is_dir():
        raise HTTPException(404, "세션을 찾을 수 없습니다.")
    return path


def _get_agent(session_id: str) -> AgentSession:
    """AgentSession 을 가져오거나(없으면) 디스크 세션에서 지연 복원."""
    directory = _session_dir(session_id)
    agent = _sessions.get(session_id)
    if agent is None:
        agent = AgentSession(directory.resolve())
        _sessions[session_id] = agent
    return agent


def _meta_path(session_id: str) -> Path:
    return SESSIONS_DIR / session_id / "session.json"


def _save_meta(session_id: str, **fields) -> dict:
    path = _meta_path(session_id)
    meta = _load_meta(session_id)
    meta.update(fields)
    path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    return meta


def _load_meta(session_id: str) -> dict:
    path = _meta_path(session_id)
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
        line = line.strip()
        if line:
            try:
                out.append(json.loads(line))
            except Exception:  # noqa: BLE001
                pass
    return out


def _dir_files(session_id: str, subdir: str) -> list[Path]:
    directory = SESSIONS_DIR / session_id / subdir
    if not directory.exists():
        return []
    return [p for p in sorted(directory.glob("*")) if p.is_file()]


def _references_dir(session_id: str) -> Path:
    path = _session_dir(session_id) / "references"
    path.mkdir(exist_ok=True)
    return path


def _images_dir(session_id: str) -> Path:
    path = _session_dir(session_id) / "images"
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
# 세션 관리 API
# --------------------------------------------------------------------------- #
@app.get("/api/sessions")
async def list_sessions():
    """모든 세션 목록(최신순)."""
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
    """세션 상세: 메타 + 대화기록 + 파일/참고문서/이미지 목록."""
    _session_dir(session_id)
    _get_agent(session_id)  # 복원
    meta = _load_meta(session_id)
    return {
        **meta,
        "id": session_id,
        "chat": _read_chat(session_id),
        "files": [{"name": p.name, "size": p.stat().st_size}
                  for p in sorted((SESSIONS_DIR / session_id).glob("*.hwpx"))],
        "references": [{"name": p.name, "size": p.stat().st_size} for p in _dir_files(session_id, "references")],
        "images": [{"name": p.name, "size": p.stat().st_size} for p in _dir_files(session_id, "images")],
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
    if agent is not None:
        try:
            await agent.close()
        except Exception:  # noqa: BLE001
            pass
    shutil.rmtree(directory, ignore_errors=True)
    return {"deleted": session_id}


# --------------------------------------------------------------------------- #
# 업로드 / 채팅
# --------------------------------------------------------------------------- #
@app.post("/api/upload")
async def upload(file: UploadFile):
    """양식 hwpx 업로드 → 세션 생성. input.hwpx 저장 + 분석 요약 + 메타 기록."""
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

    _save_meta(
        session_id,
        id=session_id,
        title=file.filename,
        original_name=file.filename,
        created=datetime.now().isoformat(timespec="seconds"),
        summary=summary,
    )
    return {"session_id": session_id, "original_name": file.filename, "summary": summary}


@app.post("/api/upload_reference")
async def upload_reference(session_id: str = Form(...), file: UploadFile = None):
    """참고문서(PDF/DOCX/HWPX/TXT 등) 업로드. 세션의 references/ 에 저장."""
    references = _references_dir(session_id)
    if not file or not file.filename:
        raise HTTPException(400, "파일이 없습니다.")
    if Path(file.filename).suffix.lower() not in SUPPORTED_SUFFIXES:
        raise HTTPException(400, f"지원 형식: {', '.join(SUPPORTED_SUFFIXES)}")
    target = references / Path(file.filename).name
    target.write_bytes(await file.read())
    try:
        note = f"{len(extract_document_text(str(target)))}자 추출됨"
    except Exception as exc:  # noqa: BLE001
        note = f"(텍스트 추출 실패: {exc})"
    return {"name": target.name, "note": note}


@app.get("/api/references/{session_id}")
async def list_references(session_id: str):
    return {"references": [{"name": p.name, "size": p.stat().st_size}
                           for p in _dir_files(session_id, "references")]}


@app.post("/api/upload_image")
async def upload_image(session_id: str = Form(...), file: UploadFile = None):
    """문서에 삽입할 이미지/그래프 파일 업로드. 세션의 images/ 에 저장."""
    images = _images_dir(session_id)
    if not file or not file.filename:
        raise HTTPException(400, "파일이 없습니다.")
    if Path(file.filename).suffix.lower() not in IMAGE_SUFFIXES:
        raise HTTPException(400, f"이미지 형식만 가능: {', '.join(IMAGE_SUFFIXES)}")
    target = images / Path(file.filename).name
    target.write_bytes(await file.read())
    return {"name": target.name}


@app.get("/api/images/{session_id}")
async def list_session_images(session_id: str):
    return {"images": [{"name": p.name, "size": p.stat().st_size}
                       for p in _dir_files(session_id, "images")]}


@app.get("/api/image/{session_id}/{filename}")
async def get_image(session_id: str, filename: str):
    directory = _images_dir(session_id)
    target = (directory / filename).resolve()
    if directory.resolve() not in target.parents or not target.exists():
        raise HTTPException(404, "이미지 없음")
    return FileResponse(target)


@app.post("/api/chat")
async def chat(session_id: str = Form(...), message: str = Form(...)):
    """에이전트와 대화. NDJSON(줄당 JSON 이벤트) 스트림으로 응답하고 대화기록 저장."""
    agent = _get_agent(session_id)

    augmented = message
    refs = _dir_files(session_id, "references")
    if refs:
        listing = "\n".join(f"- {p.resolve()}" for p in refs)
        augmented += f"\n\n[참고문서 목록 — 필요하면 read_document로 읽으세요]\n{listing}"
    imgs = _dir_files(session_id, "images")
    if imgs:
        listing = "\n".join(f"- {p.resolve()}" for p in imgs)
        augmented += f"\n\n[첨부 이미지 목록 — insert_image(image_path)로 삽입]\n{listing}"

    _append_chat(session_id, "user", message)

    async def event_stream():
        parts: list[str] = []
        async for event in agent.chat(augmented):
            if event.get("type") == "text":
                parts.append(event["text"])
            yield json.dumps(event, ensure_ascii=False) + "\n"
        _append_chat(session_id, "assistant", "".join(parts).strip())

    return StreamingResponse(event_stream(), media_type="application/x-ndjson")


# --------------------------------------------------------------------------- #
# 결과 파일 / 미리보기
# --------------------------------------------------------------------------- #
@app.get("/api/files/{session_id}")
async def list_files(session_id: str):
    directory = _session_dir(session_id)
    return {"files": [{"name": p.name, "size": p.stat().st_size}
                      for p in sorted(directory.glob("*.hwpx"))]}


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


# 정적 프론트엔드 (마지막에 마운트해 /api 라우트와 충돌 방지)
app.mount("/", StaticFiles(directory=str(STATIC_DIR), html=True), name="static")
