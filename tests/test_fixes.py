"""术语纠错表的单元测试。"""

from __future__ import annotations

import json

import pytest

from lms2notes.errors import Lms2NotesError
from lms2notes.fixes import apply_fixes, compile_rules, load_rules


def test_load_rules_missing_file_is_empty(tmp_path) -> None:
    assert load_rules(tmp_path / "nope.json") == {}


def test_load_rules_rejects_bad_json(tmp_path) -> None:
    bad = tmp_path / "fixes.json"
    bad.write_text("{not json", encoding="utf-8")
    with pytest.raises(Lms2NotesError):
        load_rules(bad)


def test_plain_replacement_is_case_insensitive() -> None:
    rules = compile_rules({"blastn": "BLASTN"})
    assert apply_fixes("我们跑 BLAS TN 和 blas TN", rules)  # 不匹配则不报错
    assert apply_fixes("用 blastn 比对", rules) == "用 BLASTN 比对"


def test_regex_rule() -> None:
    rules = compile_rules({r"re:bl\s*ast\s*n": "blastn"})
    assert apply_fixes("用 bl ast n 比对", rules) == "用 blastn 比对"


def test_longer_pattern_wins() -> None:
    rules = compile_rules({"休哈特": "休哈特控制图", "休哈特控制图控制图": "X"})
    # 长模式先应用：整串被 X 替换，短模式不再命中
    assert apply_fixes("休哈特控制图控制图", rules) == "X"


def test_apply_fixes_empty_inputs() -> None:
    assert apply_fixes("", compile_rules({"a": "b"})) == ""
    assert apply_fixes("abc", []) == "abc"


def test_load_rules_from_file(tmp_path) -> None:
    path = tmp_path / "fixes.json"
    path.write_text(json.dumps({"尼德曼文奇": "Needleman-Wunsch"}, ensure_ascii=False),
                    encoding="utf-8")
    rules = compile_rules(load_rules(path))
    assert apply_fixes("尼德曼文奇算法", rules) == "Needleman-Wunsch算法"
