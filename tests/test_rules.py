from hwpx_filler import rules


def test_find_placeholders_variants():
    found = rules.find_placeholders("이름 {{성명}} / 날짜 ${date} / <담당> 항목 [코드]")
    tokens = {token for token, _, _ in found}
    assert "{{성명}}" in tokens
    assert "${date}" in tokens
    assert "<담당>" in tokens
    assert "[코드]" in tokens


def test_bracket_skips_sentence_like():
    found = rules.find_placeholders("참고[주의: 이것은 문장입니다.]")
    assert all(kind != "bracket" for _, _, kind in found)


def test_find_blanks():
    assert rules.find_blanks("사유: ______ 끝") == ["______"]
    assert rules.find_blanks("빈칸 없음") == []


def test_is_blank_text():
    assert rules.is_blank_text("")
    assert rules.is_blank_text("   ")
    assert rules.is_blank_text("____")
    assert not rules.is_blank_text("홍길동")


def test_looks_like_label():
    assert rules.looks_like_label("성명")
    assert rules.looks_like_label("신청 부서:")
    assert not rules.looks_like_label("이것은 매우 긴 설명 문장이며 라벨로 보기 어렵다 정말로요")


def test_strip_label():
    assert rules.strip_label("부서 ：") == "부서"
    assert rules.strip_label("성명:") == "성명"
