# hwpx-filler

HWPX 양식 파일을 주면 내용을 자동으로 채우고, 이미지·그래프·표·도형까지 편집해주는 에이전트.
[python-hwpx](https://github.com/airmang/python-hwpx) 기반의 **재사용 Python 라이브러리** + **MCP 서버** + **Claude Agent SDK 웹앱**으로 구성된다.

3가지로 쓸 수 있다:
1. **Python 라이브러리** — `from hwpx_filler import analyze, fill, edit_document`
2. **MCP 서버** — Claude Code / Claude Desktop에 붙여 도구로 사용
3. **웹앱** — 브라우저에서 양식 업로드 → 대화로 지시 → 다운로드 (`webapp/`, [아래](#웹앱-claude-agent-sdk))

## 동작 개념

1. **MCP 서버가 양식을 자동 분석**한다. 표/누름틀/플레이스홀더처럼 규칙으로 잡히는 부분은 **JSON dict**(structured)로, 규칙으로 값을 정할 수 없는 부분은 **freeform 영역**으로 분리한다.
2. **LLM(MCP 호스트, 예: Claude)이 "두뇌"** 역할을 한다. 스키마를 받아 값을 결정하고, structured 슬롯은 JSON으로, freeform은 자연어로 다시 서버에 넘긴다.
3. 서버가 값을 채워 새 HWPX로 저장한다.

```
analyze_template ──▶ { structured:[…], freeform:[…] }  ──▶  LLM이 값 결정
                                                              │
fill_template  ◀── values(JSON) + freeform(자연어) ◀──────────┘
```

## 설치

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"      # python-hwpx, mcp, pytest 포함
```

요구사항: Python 3.10+.

## 라이브러리로 직접 사용

```python
from hwpx_filler import analyze, fill

schema = analyze("template.hwpx")
print(schema.summary)                 # "표 슬롯 2개, 플레이스홀더 1개, …"
for slot in schema.structured:
    print(slot.id, slot.kind, slot.label)

result = fill(
    "template.hwpx",
    "output.hwpx",
    values={"s1": "홍길동", "s2": "개발팀", "s3": "2026-06-12"},
    freeform={"f1": "연차 휴가 사용"},
)
print(result.applied_count, result.failed_count)
```

### 분석 스키마

- **structured** 슬롯 (`id` 를 키로 `values` 에 값 전달):
  - `kind="table"` — 표의 라벨 옆/아래 빈칸. `fill_by_path` 로 채움.
  - `kind="placeholder"` — `{{…}}`, `${…}`, `<…>`, `[…]` 토큰. 토큰을 값으로 치환.
  - `kind="field"` — 한글 네이티브 누름틀(form field).
- **freeform** 영역 (`id` 를 키로 `freeform` 에 자연어 텍스트 전달):
  - 밑줄 빈칸(`______`)이나 규칙으로 못 잡은 자리. `surrounding_text` 문맥을 보고 LLM이 작성.

## MCP 서버로 사용

서버 실행:

```bash
hwpx-filler-mcp          # 또는: python -m hwpx_filler.mcp_server
```

노출 툴:

| 툴 | 설명 |
|----|------|
| `analyze_template(template_path)` | 채움 스키마(structured/freeform) dict 반환 |
| `fill_template(template_path, output_path, values, freeform)` | 값 적용 후 새 HWPX 저장 |
| `edit_document(input_path, output_path, operations)` | 여러 편집을 한 번에(채움/이미지/차트/표/도형/머리말 등) |
| `list_operations()` | edit_document 가 지원하는 작업 종류 |
| `read_document(path)` | 참고문서(PDF/DOCX/HWPX/TXT) 본문 텍스트 추출 |
| `view_pages(path)` | 문서를 **페이지별**로 나눠 각 페이지 내용(텍스트/문단수/표수) 반환 |
| `export_html(path)` | HTML 변환(미리보기) |
| `extract_text(path)` | HWPX 전체 텍스트(디버그/문맥용) |

### edit_document 작업(op) 종류

```python
from hwpx_filler import edit_document

edit_document("input.hwpx", "output.hwpx", [
    {"op": "fill", "values": {"s1": "홍길동"}, "freeform": {"f1": "연차 사용"}},
    {"op": "add_paragraph", "text": "보고서", "bold": True, "size": 16},
    {"op": "add_table", "rows": [["항목", "값"], ["매출", "100"]]},
    {"op": "insert_image", "image_path": "logo.png",
     "location": {"table_index": 0, "row": 0, "col": 1}},   # 특정 표 셀에 삽입(생략 시 본문)
    {"op": "insert_chart", "chart": {
        "type": "bar", "title": "분기 매출",
        "data": {"labels": ["1Q", "2Q"], "series": [{"name": "국내", "values": [10, 12]}]}}},
    {"op": "insert_python_chart",                            # 복잡한 그래프는 파이썬 코드로
     "code": "ax.plot([1,2,3],[2,1,3]); ax.set_title('추이')"},
    {"op": "add_shape", "shape": "rectangle", "fill_color": "#EEF"},
    {"op": "set_header", "text": "대외비"},
    {"op": "add_hyperlink", "url": "https://...", "text": "링크"},
    {"op": "page_break"},                       # 다음 내용을 새 페이지에서 시작
])
```

그래프는 두 가지 방식:
- **정형 차트** `insert_chart` — `bar`/`barh`/`line`/`pie`/`scatter`, 데이터만 주면 matplotlib로 렌더.
- **파이썬 코드** `insert_python_chart` — `code` 에 matplotlib 코드를 직접 작성(네임스페이스에
  `plt`/`np`/`math`/`fig`/`ax` 주입). 복잡·특수한 그래프에 사용. *로컬 신뢰 환경 전용(코드 실행).*

이미지·차트 모두 `location:{table_index,row,col}` 으로 **특정 표 셀**에 넣을 수 있고, 생략하면
본문 끝에 추가된다. 한글 라벨 지원. 설치: `pip install -e ".[charts]"`.

**페이지 넘침 처리**: 이미지·차트는 **페이지 본문 영역에 자동으로 맞춰져** 잘리지 않는다
(종횡비 유지, 과대 크기는 본문 폭으로 제한). 긴 본문 텍스트는 `add_paragraph` 로 넣으면
다음 페이지로 자동으로 흐르고, `page_break` 로 새 페이지에서 시작할 수 있다.

### Claude Desktop / Claude Code 등록 예시

`claude_desktop_config.json` (또는 `.mcp.json`):

```json
{
  "mcpServers": {
    "hwpx-filler": {
      "command": "/절대경로/hwp-ai/.venv/bin/hwpx-filler-mcp"
    }
  }
}
```

등록 후 호스트 LLM에게 "이 양식을 휴가신청서로 채워줘"처럼 요청하면,
LLM이 `analyze_template` → (값 결정) → `fill_template` 순으로 호출한다.

## 웹앱 (Claude Agent SDK)

브라우저에서 양식을 올리고 대화로 채우는 웹 인터페이스. 백엔드는 **Claude Agent SDK**가
이 MCP 서버를 붙여 에이전트를 구동한다. **Claude 구독 로그인을 그대로 재사용**하므로
별도 API 키가 필요 없다(`claude` CLI 로그인 상태면 됨).

```bash
pip install -e ".[web]"      # matplotlib, claude-agent-sdk, fastapi, uvicorn 포함
./run_webapp.sh              # → http://127.0.0.1:8000
```

흐름: **양식 업로드 → (선택) 참고문서 업로드 → 대화로 지시 → 결과 다운로드 / 미리보기**.

**참고문서 기반 채움**: PDF·DOCX·HWPX·TXT 를 "참고문서"로 올리면, 에이전트가
`read_document` 로 내용을 읽어 양식에 들어갈 데이터(이름·날짜·실적 등)를 추출해 채운다.
(예: 이력서 DOCX + 학교정보 PDF → 신청서 양식 자동 채움)

**이미지/그래프 첨부**: 🖼️ 이미지 버튼으로 PNG·JPG 등을 첨부하면, "이 이미지를 1쪽 상단에
넣어줘" 처럼 지시해 문서에 삽입할 수 있다(자동으로 페이지 폭에 맞춰짐). 그래프는 데이터만
주면 에이전트가 차트로 그려 넣고, 완성된 그래프 이미지를 직접 첨부할 수도 있다.

**페이지별 보기**: 에이전트가 `view_pages` 로 결과 문서를 페이지 단위로 확인한다. "각 페이지에
뭐가 있는지 알려줘", "내용이 페이지를 넘기는지 봐줘" 같은 요청에 페이지별로 답한다.

**세션 유지/관리**: 모든 작업은 세션으로 디스크에 영속화된다(`session.json` 메타 + `chat.jsonl`
대화기록). 왼쪽 **세션 사이드바**에서 과거 세션을 전환·삭제하고, 서버를 재시작해도 목록·대화기록·
문서가 그대로 복원된다. (LLM 대화 맥락은 새로 시작되지만 파일·기록은 유지)

- 세션별 작업 폴더: `webapp/sessions/<id>/` — 원본 `input.hwpx`, 결과 `output.hwpx`,
  참고문서 `references/`, 첨부 이미지 `images/`, 메타 `session.json`, 대화기록 `chat.jsonl`
- 멀티턴 문맥 유지(ClaudeSDKClient), 안전을 위해 hwpx 도구와 Read/Write만 허용(Bash 등 거부)
- 구성: [webapp/server.py](webapp/server.py)(FastAPI), [webapp/agent.py](webapp/agent.py)(SDK 래퍼), [webapp/static/index.html](webapp/static/index.html)(UI)

> 인증: `ANTHROPIC_API_KEY`가 설정돼 있으면 그 키를 쓰고, 없으면 구독 로그인 자격증명으로 폴백한다.

## 웹앱 v2 (온보딩 · 대시보드 · 설정)

`webapp_v2/` 는 배포 수준으로 완성도를 높인 버전이다. (v1 `webapp/` 은 그대로 유지)

```bash
pip install -e ".[web]"
./run_webapp_v2.sh          # → http://127.0.0.1:8001
```

- **첫 실행 온보딩**: 환영 → 사용자 정보(이름·국적·나이·성별·언어·직업) → 에이전트 설정
  (모델·노력·어투·전역규칙) → Claude 연결 테스트 → "이제 작업을 시작할 수 있습니다!" → 메인.
  이후에는 바로 메인으로 진입한다.
- **탭 구조**: 작업 / 대시보드 / 설정 (좌측 SVG 아이콘 레일).
  - **작업**: 세션 사이드바 + 대화 + 첨부(이미지·참고문서) + 결과/미리보기.
  - **대시보드**: 총 비용·토큰·턴·세션 카드 + 최근 7일 출력 토큰 막대그래프(스켈레톤 로딩).
  - **설정**: 모델·노력·어투·전역규칙, 사용자 정보, Claude 연결(API 키 선택).
- **전역 커스터마이징**: 프로필·어투·전역규칙은 `config.json` 에 저장되어 **모든 세션에 적용**된다.
- **토큰 사용량**: 매 턴 `ResultMessage` 의 usage/cost 를 `usage.jsonl` 에 기록 → 대시보드 집계.
- UI는 이모지 대신 인라인 **SVG 라인 아이콘**, 다크 테마, 스켈레톤 로더로 구성.

구성: [config.py](webapp_v2/config.py) · [agent.py](webapp_v2/agent.py)(설정 반영) ·
[server.py](webapp_v2/server.py) · [static/](webapp_v2/static/)(index.html·styles.css·app.js)

## 테스트

```bash
pytest
```

`tests/conftest.py` 가 표·플레이스홀더·밑줄 빈칸이 섞인 샘플 양식을 프로그램으로
생성해 분석/채움을 검증한다. 실제 한글 양식 fixture 가 생기면 `tests/fixtures/` 에
추가하고 동일한 흐름으로 테스트한다.

## 구조

```
src/hwpx_filler/
  document.py    # python-hwpx 어댑터(버전차/로그 흡수)
  rules.py       # 플레이스홀더/라벨-값/빈칸 탐지 휴리스틱
  analyzer.py    # analyze() → 채움 스키마
  filler.py      # fill() → 값 적용 후 저장
  models.py      # AnalysisResult / StructuredSlot / FreeformRegion / FillResult
  mcp_server.py  # FastMCP 서버 (analyze_template / fill_template / extract_text)
```

## 한계 / 다음 단계

- 표 라벨-값 탐지는 "라벨 셀 + 오른쪽/아래 빈칸" 휴리스틱 기반. 복잡한 병합셀
  레이아웃은 `find_cell_by_label` 결과를 추가로 활용해 보강할 수 있다.
- 네이티브 누름틀(`kind=field`)은 실제 한글 양식으로 추가 검증 필요.
- 채운 결과는 한글에서 직접 열어 레이아웃 깨짐 여부를 육안 확인하는 것을 권장한다.
