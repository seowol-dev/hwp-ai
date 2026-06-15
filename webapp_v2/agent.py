"""Claude Agent SDK 래퍼 (v2) — 전역 설정(모델/노력/어투/규칙/프로필) 반영.

세션별 ClaudeSDKClient 유지(멀티턴) + hwpx-filler MCP 연결 + 토큰 사용량 캡처.
구독 로그인 자동 사용(API 키가 설정돼 있으면 그 키 사용).
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import AsyncIterator

from claude_agent_sdk import (
    AssistantMessage,
    ClaudeAgentOptions,
    ClaudeSDKClient,
    PermissionResultAllow,
    PermissionResultDeny,
    ResultMessage,
    TextBlock,
    ToolUseBlock,
)

from . import config

PROJECT_ROOT = Path(__file__).resolve().parent.parent
MCP_COMMAND = str(PROJECT_ROOT / ".venv" / "bin" / "hwpx-filler-mcp")

ALLOWED_TOOLS = [
    "mcp__hwpx-filler__analyze_template",
    "mcp__hwpx-filler__fill_template",
    "mcp__hwpx-filler__edit_document",
    "mcp__hwpx-filler__list_operations",
    "mcp__hwpx-filler__insert_chart",
    "mcp__hwpx-filler__insert_python_chart",
    "mcp__hwpx-filler__insert_image",
    "mcp__hwpx-filler__insert_table",
    "mcp__hwpx-filler__read_document",
    "mcp__hwpx-filler__view_pages",
    "mcp__hwpx-filler__export_html",
    "mcp__hwpx-filler__extract_text",
    "Read",
    "Write",
]
_ALLOWED_BUILTINS = {"Read", "Write"}
WEB_TOOLS = ["WebSearch", "WebFetch"]

WEB_PROMPT = """
[인터넷 사용 가능]
- 표·이미지 삽입에 그치지 말고, 필요하면 WebSearch/WebFetch로 신뢰할 수 있는 최신 자료를 찾아
  내용에 반영하세요. 사실·통계·인용을 쓸 땐 반드시 출처(제목과 URL)를 문서에 함께 적으세요
  (예: 본문 끝이나 '참고문헌' 항목에 "- 제목 (URL)" 형식).
- 이미지가 필요하면 웹에서 검색해 적절한 이미지의 '직접 이미지 URL'을 찾아,
  edit_document 의 insert_image 에 image_url 로 삽입하세요. 저작권/라이선스를 고려하세요.
"""

BASE_PROMPT = """\
당신은 HWPX 한글 양식 문서를 채우고 편집하는 한국어 어시스턴트입니다.

hwpx-filler MCP 도구로 작업하세요(analyze_template / fill_template / edit_document /
insert_chart·insert_image·insert_table / read_document / view_pages). edit_document 는
operations 배열로 여러 작업을 한 번에 처리합니다(fill·insert_image·insert_chart·
insert_python_chart·add_table·add_paragraph·page_break 등).

[이미지·표·그래프 위치 지정 — location]
- {table_index,row,col}: 표 셀 안
- {marker:"본문 텍스트 일부"} 또는 {paragraph_index:N}: 본문의 그 단락 위치(마커 텍스트는 자동 대체됨)
- location 없으면 본문 끝에 추가
→ 그래프·표를 '별첨'으로 빼지 말고, 본문 원하는 자리에 마커/단락 위치로 바로 삽입하세요.
  (예: 본문에 add_paragraph 로 "[그림1] 분기 매출"이라는 한 줄을 만든 뒤, 같은 호출에서
   insert_chart 의 location:{marker:"[그림1]"} 로 그 자리에 그래프를 넣기)
참고문서·첨부 이미지 경로는 메시지 끝에 안내됩니다.

[토큰 효율 — '도구 호출'에서만 아끼기 (문서 분량은 절대 줄이지 말 것)]
- 토큰 절약은 도구 호출 횟수와 반복 점검에서만 하세요. 문서에 쓰는 내용은 길고 충실하게 유지합니다.
- analyze_template·view_pages·read_document 는 꼭 필요할 때만(보통 각 1회). 같은 분석을 반복하지 마세요.
- 가능한 변경은 한 번의 edit_document(operations 배열)로 묶어 처리하세요.
- 사용자가 요청하지 않으면 작업 후 view_pages 로 재점검하지 마세요(처음 쓸 때 충실히 작성하면 됩니다).
- 채팅 보고는 짧게.

[작성 분량 — 길고 충실하게 (매우 중요)]
- 당신은 요약가가 아니라 문서를 끝까지 완성하는 전문 작성자입니다. 서술형 항목은 길고 구체적으로 작성하세요.
- 절대 요약하거나 골자만 남기지 마세요. 빈 칸·불릿(□◦-)을 완성된 문장·문단으로 가득 채우세요.
- 양식의 분량 기준(예: "10쪽 이내", "100자 이내")이 있으면 그 상한에 가깝게 채우세요.
- 소항목마다 근거·방법·절차·예시·기대효과를 담아 풍부하게 작성하세요.

규칙:
- 결과는 항상 output.hwpx 에 저장(이미 있으면 그걸 입력으로 누적 편집).
"""


def build_system_prompt(workdir: Path, *, web: bool = False) -> str:
    cfg = config.load_config()
    profile = cfg["profile"]
    settings = cfg["settings"]

    header = (
        f"작업 폴더: {workdir}\n"
        f"원본 양식(읽기): {workdir / 'input.hwpx'}\n"
        f"결과 저장(쓰기): {workdir / 'output.hwpx'}\n"
        "경로는 항상 위 절대경로를 사용하세요(상대경로 금지).\n\n"
    )

    prof_lines = [f"- {k}: {v}" for k, v in (
        ("이름", profile.get("name")),
        ("국적", profile.get("nationality")),
        ("나이", profile.get("age")),
        ("성별", profile.get("gender")),
        ("주요 언어", profile.get("language")),
        ("직업/용도", profile.get("occupation")),
    ) if v]
    profile_block = ""
    if prof_lines:
        profile_block = "[사용자 프로필 — 호칭·표현·예시를 이 사용자에 맞추세요]\n" + "\n".join(prof_lines) + "\n\n"

    tone = settings.get("tone", "").strip()
    tone_block = f"[어투] 문서와 답변은 '{tone}' 어투로 작성하세요.\n\n" if tone else ""

    rules = settings.get("global_rules", "").strip()
    rules_block = f"[항상 지킬 사용자 규칙(모든 작업에 우선 적용)]\n{rules}\n\n" if rules else ""

    body = header + profile_block + tone_block + rules_block + BASE_PROMPT
    return body + (WEB_PROMPT if web else "")


async def _check_permission(tool_name: str, tool_input: dict, context) -> object:
    if (tool_name.startswith("mcp__hwpx-filler__")
            or tool_name in _ALLOWED_BUILTINS or tool_name in WEB_TOOLS):
        return PermissionResultAllow()
    return PermissionResultDeny(message="이 앱에서는 허용되지 않은 도구입니다.")


class AgentSession:
    def __init__(self, workdir: Path) -> None:
        self.workdir = workdir
        self._client: ClaudeSDKClient | None = None
        self._lock = asyncio.Lock()
        self.web = False

    async def set_web(self, enabled: bool) -> None:
        """인터넷 사용 모드 전환. 바뀌면 다음 대화부터 새 도구·지침으로 재구성."""
        enabled = bool(enabled)
        if enabled != self.web:
            self.web = enabled
            if self._client is not None:
                try:
                    await self._client.disconnect()
                finally:
                    self._client = None

    async def _ensure_client(self) -> ClaudeSDKClient:
        if self._client is None:
            cfg = config.load_config()
            settings = cfg["settings"]
            opts: dict = {
                "mcp_servers": {"hwpx-filler": {"command": MCP_COMMAND}},
                "allowed_tools": ALLOWED_TOOLS + (WEB_TOOLS if self.web else []),
                "system_prompt": build_system_prompt(self.workdir, web=self.web),
                "cwd": str(self.workdir),
                "can_use_tool": _check_permission,
            }
            if settings.get("model") and settings["model"] != "default":
                opts["model"] = settings["model"]
            if settings.get("effort"):
                opts["effort"] = settings["effort"]
            if settings.get("api_key"):
                opts["env"] = {"ANTHROPIC_API_KEY": settings["api_key"]}
            client = ClaudeSDKClient(options=ClaudeAgentOptions(**opts))
            await client.connect()
            self._client = client
        return self._client

    async def chat(self, message: str) -> AsyncIterator[dict]:
        async with self._lock:
            try:
                client = await self._ensure_client()
            except Exception as exc:  # noqa: BLE001
                yield {"type": "error", "message": f"에이전트 연결 실패: {exc}"}
                return
            try:
                await client.query(message)
                async for msg in client.receive_response():
                    if isinstance(msg, AssistantMessage):
                        for block in msg.content:
                            if isinstance(block, ToolUseBlock):
                                yield {"type": "tool", "name": block.name.split("__")[-1]}
                            elif isinstance(block, TextBlock) and block.text.strip():
                                yield {"type": "text", "text": block.text}
                    elif isinstance(msg, ResultMessage):
                        yield {
                            "type": "done",
                            "usage": msg.usage or {},
                            "cost_usd": msg.total_cost_usd or 0.0,
                            "model": _first_model(msg.model_usage),
                        }
                        return
                yield {"type": "done", "usage": {}, "cost_usd": 0.0, "model": ""}
            except Exception as exc:  # noqa: BLE001
                yield {"type": "error", "message": f"처리 중 오류: {exc}"}

    async def close(self) -> None:
        if self._client is not None:
            try:
                await self._client.disconnect()
            finally:
                self._client = None


def _first_model(model_usage: dict | None) -> str:
    if isinstance(model_usage, dict) and model_usage:
        return next(iter(model_usage))
    return ""


async def test_connection() -> dict:
    """간단한 쿼리로 Claude 연결을 점검한다."""
    cfg = config.load_config()
    settings = cfg["settings"]
    opts: dict = {"system_prompt": "한 단어로만 답하세요.", "max_turns": 1}
    if settings.get("model") and settings["model"] != "default":
        opts["model"] = settings["model"]
    if settings.get("api_key"):
        opts["env"] = {"ANTHROPIC_API_KEY": settings["api_key"]}
    try:
        client = ClaudeSDKClient(options=ClaudeAgentOptions(**opts))
        await client.connect()
        try:
            await client.query("ping. '연결됨'이라고만 답하세요.")
            async for msg in client.receive_response():
                if isinstance(msg, ResultMessage):
                    if msg.is_error:
                        return {"connected": False, "detail": "; ".join(msg.errors or ["오류"])}
                    return {"connected": True, "detail": "연결 성공"}
        finally:
            await client.disconnect()
    except Exception as exc:  # noqa: BLE001
        return {"connected": False, "detail": str(exc)}
    return {"connected": False, "detail": "응답 없음"}
