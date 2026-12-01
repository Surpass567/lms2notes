"""把 dist 下的发布目录压成 zip（可单独用，避免重复构建）。

用法：python packaging/zip_dist.py dist/lms2notes-0.1.1-win64-lite [更多目录...]
"""

from __future__ import annotations

import sys
import zipfile
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parent.parent


def zip_dir(folder: Path) -> Path:
    archive = folder.parent / f"{folder.name}.zip"
    files = [f for f in folder.rglob("*") if f.is_file()]
    total = sum(f.stat().st_size for f in files)
    print(f"打包 {folder.name}（{len(files)} 个文件，{total / 1024 ** 2:.0f} MB）→ {archive.name}", flush=True)
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for i, f in enumerate(files, 1):
            zf.write(f, f.relative_to(folder.parent))
            if i % 2000 == 0:
                print(f"  {i}/{len(files)} …", flush=True)
    print(f"[OK] {archive}  {archive.stat().st_size / 1024 ** 2:.0f} MB")
    return archive


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__)
        return 1
    for raw in argv:
        folder = Path(raw)
        if not folder.is_absolute():
            folder = ROOT / folder
        if not folder.is_dir():
            print(f"[WARN] 不是目录，跳过：{folder}")
            continue
        zip_dir(folder)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
