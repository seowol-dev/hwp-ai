from hwpx_filler import analyze


def test_analyze_finds_all_slot_types(sample_template):
    result = analyze(sample_template)
    kinds = [s.kind for s in result.structured]

    # 표 라벨-값 2개(성명/부서) → kind=cell
    assert kinds.count("cell") == 2
    # 플레이스홀더 2개({{날짜}}, ${담당자})
    assert kinds.count("placeholder") == 2
    # 밑줄 빈칸 1개 → freeform
    blank = [f for f in result.freeform if f.token == "______"]
    assert len(blank) == 1


def test_analyze_table_slot_metadata(sample_template):
    result = analyze(sample_template)
    cell_slots = {s.label: s for s in result.structured if s.kind == "cell"}
    assert set(cell_slots) == {"성명", "부서"}
    assert cell_slots["성명"].table_index == 0
    assert (cell_slots["성명"].row, cell_slots["성명"].col) == (0, 1)


def test_to_dict_is_json_serializable(sample_template):
    import json

    result = analyze(sample_template).to_dict()
    json.dumps(result, ensure_ascii=False)  # raises if not serializable
    assert result["structured"]
    assert "summary" in result
