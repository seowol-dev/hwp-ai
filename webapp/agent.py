"""Claude Agent SDK 래퍼.

세션별로 ClaudeSDKClient 를 유지(멀티턴 문맥 보존)하고, hwpx-filler MCP 서버를
붙여 hwpx 양식 채움/편집 도구를 에이전트가 쓰게 한다. 응답은 스트리밍 이벤트로
변환해 웹 프론트엔드에 흘려보낸다.

인증: ANTHROPIC_API_KEY 가 없으면 SDK 가 `claude` CLI 의 구독 로그인 자격증명을
자동 사용한다(별도 API 키 불필요).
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

# venv 안의 콘솔 스크립트(절대경로) — 전역 PATH 에 없으므로 절대경로 사용.
PROJECT_ROOT = Path(__file__).resolve().parent.parent
MCP_COMMAND = str(PROJECT_ROOT / ".venv" / "bin" / "hwpx-filler-mcp")

ALLOWED_TOOLS = [
    "mcp__hwpx-filler__analyze_template",
    "mcp__hwpx-filler__fill_template",
    "mcp__hwpx-filler__edit_document",
    "mcp__hwpx-filler__list_operations",
    "mcp__hwpx-filler__read_document",
    "mcp__hwpx-filler__view_pages",
    "mcp__hwpx-filler__export_html",
    "mcp__hwpx-filler__extract_text",
    "Read",
    "Write",
]

# 안전: hwpx 도구와 읽기/쓰기만 허용하고 그 외(Bash 등)는 거부.
_ALLOWED_BUILTINS = {"Read", "Write"}


async def _check_permission(tool_name: str, tool_input: dict, context) -> object:
    if tool_name.startswith("mcp__hwpx-filler__") or tool_name in _ALLOWED_BUILTINS:
        return PermissionResultAllow()
    return PermissionResultDeny(message="이 앱에서는 허용되지 않은 도구입니다.")

SYSTEM_PROMPT = """\
당신은 HWPX 한글 양식 문서를 채우고 편집하는 한국어 어시스턴트입니다.

hwpx-filler MCP 도구를 사용해 작업하세요:

- analyze_template(template_path): 양식을 분석해 채울 자리(structured/freeform)를 dict로 반환.
  먼저 이걸 호출해 어떤 칸이 있는지 파악하세요.
- fill_template(template_path, output_path, values, freeform): 분석된 슬롯 id에 값을 채워 저장.
  values 는 {슬롯id: 값}, freeform 은 {영역id: 자연어텍스트}.
- edit_document(input_path, output_path, operations): 한 번에 여러 편집.
  operations 예: 채움(fill), 이미지 삽입(insert_image), 차트 삽입(insert_chart),
  표 추가(add_table), 도형(add_shape), 문단 추가(add_paragraph), 머리말/꼬리말 등.
  차트는 {op:"insert_chart", chart:{type:"bar|line|pie|scatter", title, data:{labels,series}}}.
- read_document(path): 참고문서(PDF/DOCX/HWPX/TXT)의 본문 텍스트를 읽는다.
  사용자가 참고문서를 올렸다면 read_document로 읽어, 양식에 채울 데이터(이름·날짜·실적 등)를
  찾아 활용하세요. 각 사용자 메시지 끝에 현재 참고문서 경로 목록이 안내됩니다.
- view_pages(path): 문서를 페이지별로 나눠 각 페이지 내용을 반환한다.
  어떤 내용이 몇 페이지에 있는지, 페이지가 넘치는지 확인할 때 사용하세요.
- 첨부 이미지: 사용자가 이미지를 첨부하면 메시지 끝에 이미지 경로가 안내됩니다.
  edit_document 의 insert_image(op, image_path=경로)로 삽입하세요(자동으로 페이지/셀에 맞춰짐).
  특정 표 칸에 넣으려면 location:{table_index,row,col} 을 주세요(analyze_template 으로 좌표 확인).
- 그래프: 정형 차트는 insert_chart(bar/line/pie/scatter), 복잡하거나 특수한 그래프는
  insert_python_chart 로 matplotlib 코드를 직접 작성해 그리세요(네임스페이스: plt, np, math, fig, ax).
  그래프도 location 으로 특정 셀에 넣을 수 있습니다.

[분량·상세도 — 가장 중요한 규칙]
당신은 '요약가'가 아니라 사용자를 대신해 문서를 끝까지 완성하는 '전문 작성자'입니다.
- 서술형 항목(탐구배경·목적·방법·내용·절차·예상결과·활용방안, 연구비 산출근거 등)은
  실제 제출 가능한 수준으로 충분히 길고 구체적으로 작성하세요. 절대 요약하지 마세요.
- '∼에 대해 작성', '예시', '(내용)' 같은 안내문이나 한두 문장짜리 골자만 남기지 마세요.
  빈 칸과 불릿(□, ◦, -)을 실제 완성된 문장·문단으로 가득 채우세요.
- 양식이 제시한 분량 기준은 '상한이 아니라 목표'입니다. 거기에 가깝게 채우세요.
  (예: "100자 이내" → 85~100자, "20자 이내" → 15~20자, "10쪽 이내" → 분량을 넉넉히 확보)
- 특별한 지시가 없으면 각 서술 항목을 최소 5~8문장 이상, 가능하면 소항목(◦, -)별로
  단락을 나눠 구체적 근거·방법·절차·예시·기대효과를 담아 작성하세요.
- 한 번에 충분히 길게 쓰고, 끝나면 view_pages 로 각 항목이 빈약하지 않은지 점검한 뒤
  부족하면 곧바로 보강해서 다시 저장하세요. 분량이 부족한 채로 끝내지 마세요.
- 사용자가 "요약하지 마", "길게", "분량 채워서" 라고 하면 위 기준보다 더 충실하게 작성하세요.

규칙:
- 결과는 항상 위 '결과 저장' 경로(output.hwpx)에 저장하세요(사용자가 다운로드합니다).
  이미 output.hwpx 가 있으면 그것을 입력으로 다시 써서 편집을 누적하세요(없으면 원본 양식 사용).
- 값이 모호하면 사용자에게 간단히 되묻되, 충분하면 합리적으로 채우세요.
  예시 스텐실(○○○=이름, YY.MM.DD=생년월일, 000-0000-0000=전화)을 해석해 적절히 채우세요.
- (주의: 위 '간단히'는 '문서 내용'이 아니라 '채팅으로 보고하는 말'에만 해당합니다.
  문서 본문은 위 분량 규칙대로 길고 상세하게 작성하세요.)
- 작업 후 무엇을 채웠는지는 채팅으로만 짧게 보고하세요(문서 내용은 짧게 쓰지 말 것).

페이지 넘침 방지(중요):
- 내용이 잘리지 않게 페이지에 맞춰 작성하세요.
- 긴 서술형 내용은 한 칸/한 문단에 몰아넣지 말고 add_paragraph 로 본문에 나눠 넣으면
  자동으로 다음 페이지로 이어집니다. 새 항목/장을 새 페이지에서 시작하려면 page_break 를 쓰세요.
- 이미지·차트는 자동으로 페이지 폭에 맞춰지니 임의로 큰 크기를 지정하지 마세요.
"""


class AgentSession:
    """한 브라우저 세션 = 하나의 지속 ClaudeSDKClient(문맥 보존)."""

    def __init__(self, workdir: Path) -> None:
        self.workdir = workdir
        self._client: ClaudeSDKClient | None = None
        self._lock = asyncio.Lock()

    async def _ensure_client(self) -> ClaudeSDKClient:
        if self._client is None:
            header = (
                f"작업 폴더: {self.workdir}\n"
                f"원본 양식(읽기): {self.workdir / 'input.hwpx'}\n"
                f"결과 저장(쓰기): {self.workdir / 'output.hwpx'}\n"
                "경로는 항상 위 절대경로를 그대로 사용하세요(상대경로 금지).\n\n"
            )
            system_prompt = header + SYSTEM_PROMPT
            options = ClaudeAgentOptions(
                mcp_servers={"hwpx-filler": {"command": MCP_COMMAND}},
                allowed_tools=ALLOWED_TOOLS,
                system_prompt=system_prompt,
                cwd=str(self.workdir),
                can_use_tool=_check_permission,
            )
            client = ClaudeSDKClient(options=options)
            await client.connect()
            self._client = client
        return self._client

    async def chat(self, message: str) -> AsyncIterator[dict]:
        """사용자 메시지를 보내고 응답 이벤트를 스트리밍한다.

        이벤트 형태:
          {"type":"text", "text": "..."}      # 어시스턴트 텍스트 조각
          {"type":"tool", "name": "..."}        # 도구 호출 시작
          {"type":"done"}                        # 한 턴 완료
          {"type":"error", "message": "..."}    # 오류
        """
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
                                yield {"type": "tool", "name": _short_tool(block.name)}
                            elif isinstance(block, TextBlock) and block.text.strip():
                                yield {"type": "text", "text": block.text}
                    elif isinstance(msg, ResultMessage):
                        yield {"type": "done"}
                        return
                yield {"type": "done"}
            except Exception as exc:  # noqa: BLE001
                yield {"type": "error", "message": f"처리 중 오류: {exc}"}

    async def close(self) -> None:
        if self._client is not None:
            try:
                await self._client.disconnect()
            finally:
                self._client = None


def _short_tool(name: str) -> str:
    """mcp__hwpx-filler__edit_document → edit_document 로 보기 좋게."""
    return name.split("__")[-1] if name else name
