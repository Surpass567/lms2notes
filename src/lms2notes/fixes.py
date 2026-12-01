"""转写纠错表：把 ASR 常错的专有名词批量替换掉。

课堂录音里最容易被识别错的往往是**课程专有名词**（人名、算法名、缩写），
而这些恰恰是复习时最需要准确的。与其反复手改，不如维护一张表：

* 默认从 ``<home>/fixes.json`` 读取（不存在则为空）；
* 也可以用 ``--fixes 文件`` 指定；
* 支持两种写法：普通字符串替换，以及 ``"re:正则"`` 开头的正则替换。

示例 ``fixes.json``：

```json
{
  "尼德曼文奇": "Needleman-Wunsch",
  "re:bl\\s*ast\\s*n": "blastn",
  "布洛森姆六二": "BLOSUM62",
  "休哈特图": "休哈特控制图"
}
```
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Dict, List, Pattern, Tuple

from .errors import Lms2NotesError

Rule = Tuple[Pattern[str], str]


def load_rules(path: Path) -> Dict[str, str]:
    """读取纠错表；文件不存在返回空表。"""
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise Lms2NotesError(f"纠错表不是合法 JSON：{path}") from exc
    if not isinstance(data, dict):
        raise Lms2NotesError("纠错表应为 {错误写法: 正确写法} 形式的 JSON 对象")
    return {str(k): str(v) for k, v in data.items()}


def compile_rules(raw: Dict[str, str], *, ignore_case: bool = True) -> List[Rule]:
    """把字典编译成 [(正则, 替换), ...]，长模式优先（避免短词先吃掉长词）。"""
    rules: List[Rule] = []
    for pattern, replacement in sorted(raw.items(), key=lambda kv: -len(kv[0])):
        flags = re.IGNORECASE if ignore_case else 0
        if pattern.startswith("re:"):
            rules.append((re.compile(pattern[3:], flags), replacement))
        else:
            rules.append((re.compile(re.escape(pattern), flags), replacement))
    return rules


def apply_fixes(text: str, rules: List[Rule]) -> str:
    """按顺序应用全部规则。"""
    if not text or not rules:
        return text
    out = text
    for pattern, replacement in rules:
        out = pattern.sub(replacement, out)
    return out
