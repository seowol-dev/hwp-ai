"""양식에서 '채울 자리'를 찾는 규칙(휴리스틱).

여기서 잡히면 structured(dict), 못 잡으면 analyzer 가 freeform 으로 분류한다.
"""

from __future__ import annotations

import re

# 플레이스홀더 토큰 패턴. (kind, 정규식) — 그룹1이 사람이 읽는 라벨.
_PLACEHOLDER_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("curly", re.compile(r"\{\{\s*([^{}]+?)\s*\}\}")),       # {{이름}}
    ("dollar", re.compile(r"\$\{\s*([^{}]+?)\s*\}")),        # ${날짜}
    ("angle", re.compile(r"<\s*([^<>]+?)\s*>")),             # <담당자>
]

# 대괄호는 일반 문장과 충돌이 잦아 별도/저신뢰로 취급: 내부가 짧고 문장부호가 없을 때만.
_BRACKET_PATTERN = re.compile(r"\[\s*([^\[\]]{1,20}?)\s*\]")
_SENTENCE_PUNCT = re.compile(r"[.!?。,，]")

# 밑줄/전각밑줄 3개 이상 = 빈칸
_BLANK_PATTERN = re.compile(r"[_＿]{3,}")

# 라벨로 인정하는 콜론류 접미사
_LABEL_SUFFIXES = ("：", ":")

# 빈칸으로 간주하는 placeholder 텍스트(점선/밑줄/공백만 있는 경우)
_BLANK_ONLY = re.compile(r"^[\s_＿.··‥…\-]*$")

# 예시/안내 스텐실: ○○○, 000-0000-0000, 000@00.000, OOO 등 마커/숫자영(0)만으로 구성
_STENCIL_MARKERS = re.compile(r"^[\s○◯〇●Oo0\-./:@~＿_xX×]+$")
# 날짜 스텐실: YY.MM.DD, YYYY.MM 등 (Y/M/D 가 포함된 형태)
_DATE_STENCIL = re.compile(r"^[\sYMDymd년월일.\-/0○]+$")
# '작성/기재/제시...' 류 '쓰기' 동사 — 셀 안내문구(채움 대상) 식별용.
# '표시/택1' 등 마킹 안내는 라벨 헤더에도 흔히 들어가 오탐을 유발하므로 제외.
_INSTRUCTION_KEYWORDS = ("작성", "기재", "제시", "입력", "서술", "기입")
# 본문 자유서술 골격: 불릿만 있고 내용이 비었거나 000 인 줄
_BULLET_SKELETON = re.compile(r"^[\s]*[□◦○●▪‣·\-]\s*(?:0{2,})?\s*$")


def find_placeholders(text: str) -> list[tuple[str, str, str]]:
    """텍스트에서 플레이스홀더를 찾아 ``(token, label, kind)`` 리스트로 반환.

    token 은 문서에 박힌 정확한 문자열(치환 검색어), label 은 사람이 읽는 키.
    """
    found: list[tuple[str, str, str]] = []
    seen: set[str] = set()
    for kind, pattern in _PLACEHOLDER_PATTERNS:
        for match in pattern.finditer(text):
            token = match.group(0)
            if token in seen:
                continue
            seen.add(token)
            found.append((token, match.group(1).strip(), kind))
    for match in _BRACKET_PATTERN.finditer(text):
        token = match.group(0)
        inner = match.group(1).strip()
        if token in seen or _SENTENCE_PUNCT.search(inner):
            continue
        seen.add(token)
        found.append((token, inner, "bracket"))
    return found


def find_blanks(text: str) -> list[str]:
    """밑줄 빈칸(예: ``______``) 문자열들을 반환."""
    return [m.group(0) for m in _BLANK_PATTERN.finditer(text)]


def looks_like_label(text: str) -> bool:
    """표 셀 텍스트가 '라벨'처럼 보이는지 판단."""
    stripped = text.strip()
    if not stripped or len(stripped) > 30:
        return False
    if stripped.endswith(_LABEL_SUFFIXES):
        return True
    # 콜론이 없어도 짧은 명사구면 라벨로 본다(표 첫 칸 등).
    return len(stripped) <= 15 and "\n" not in stripped


def is_blank_text(text: str) -> bool:
    """셀/문단이 비어 있는지(공백/밑줄/점선만) 판단."""
    return bool(_BLANK_ONLY.match(text or ""))


def strip_label(text: str) -> str:
    """라벨 텍스트에서 콜론 접미사/공백을 제거."""
    return text.strip().rstrip("：:").strip()


def is_example_text(text: str) -> bool:
    """셀 내용이 '채워야 할 예시/안내 스텐실'인지 판단.

    예: ``○○○``, ``YY.MM.DD``, ``000-0000-0000``, ``000@00.000``,
    ``국문 또는 영문으로 100자 이내 작성``. ※로 시작하는 주석은 제외.
    """
    s = (text or "").strip()
    if not s or len(s) > 80:
        return False
    if s.startswith(("※", "*")):  # 안내 주석은 유지(채움 대상 아님)
        return False
    if _STENCIL_MARKERS.match(s):
        return True
    upper = s.upper()
    if _DATE_STENCIL.match(s) and any(ch in upper for ch in "YMD"):
        return True
    if any(k in s for k in _INSTRUCTION_KEYWORDS):
        return True
    if "○○" in s or "000" in s:
        return True
    return False


def is_fillable_cell(text: str) -> bool:
    """셀이 채움 후보인지(빈칸이거나 예시 스텐실)."""
    return is_blank_text(text) or is_example_text(text)


def is_writing_skeleton(text: str) -> bool:
    """본문 문단이 빈 불릿 골격(자유서술 자리)인지."""
    return bool(_BULLET_SKELETON.match(text or ""))
