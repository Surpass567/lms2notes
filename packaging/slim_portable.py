"""给 portable 包瘦身：删除运行时里对使用无影响的文件（头文件、测试、缓存、静态库）。

用法：python packaging/slim_portable.py <portable 目录> [--dry]

⚠️ 只删“编译期 / 测试期 / 缓存”产物，绝不删 `.py` / `.pyd` / `.dll` / `.so`。
⚠️ 特别注意：**`torch/testing` 不能删** —— `torch.autograd` 在 import 时会引用它。
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

SP = "runtime/python/Lib/site-packages"

#: 相对包根的目录/文件模式（glob），命中即删
PATTERNS = [
    # torch：编译期才用的东西
    f"{SP}/torch/include",
    f"{SP}/torch/lib/*.lib",
    f"{SP}/torch/lib/*.pdb",
    # 其它包的测试目录（注意不要匹配 torch/testing）
    f"{SP}/**/tests",
    f"{SP}/*/test",
    # 字节码缓存（删掉只影响首次启动几毫秒）
    f"{SP}/**/__pycache__",
    f"{SP}/**/*.pyc",
    # 标准库里用不到的部分
    "runtime/python/Lib/test",
    "runtime/python/Lib/idlelib",
    "runtime/python/Lib/lib2to3",
    "runtime/python/Lib/turtledemo",
    "runtime/python/Lib/ensurepip",
    "runtime/python/Lib/tkinter/test",
    "runtime/python/share",
    "runtime/python/Doc",
]


def human(n: int) -> str:
    return f"{n / 1024 ** 3:.2f} GB" if n > 1024 ** 3 else f"{n / 1024 ** 2:.0f} MB"


def _size(path: Path) -> tuple[int, int]:
    if path.is_dir():
        files = [f for f in path.rglob("*") if f.is_file()]
        return sum(f.stat().st_size for f in files), len(files)
    try:
        return path.stat().st_size, 1
    except OSError:
        return 0, 0


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__)
        return 1
    root = Path(argv[0])
    dry = "--dry" in argv
    if not root.is_dir():
        print(f"不是目录：{root}")
        return 1

    before = sum(f.stat().st_size for f in root.rglob("*") if f.is_file())
    removed_files = 0
    removed_bytes = 0
    for pattern in PATTERNS:
        for path in root.glob(pattern):
            if not path.exists():
                continue
            size, count = _size(path)
            if dry:
                print(f"[dry] {path.relative_to(root)}  {human(size)}  {count} 个文件")
                continue
            if path.is_dir():
                shutil.rmtree(path, ignore_errors=True)
            else:
                path.unlink(missing_ok=True)
            removed_files += count
            removed_bytes += size
            print(f"[del] {path.relative_to(root)}  {human(size)}")

    after = sum(f.stat().st_size for f in root.rglob("*") if f.is_file())
    print(f"\n合计：{human(before)} → {human(after)}"
          f"（{'将省' if dry else '省'} {human(before - after)}，{removed_files} 个文件）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
