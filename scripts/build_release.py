"""构建发布产物（sdist + wheel），打印文件名与 SHA256。

用法：
    python scripts/build_release.py
"""

from __future__ import annotations

import hashlib
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def main() -> int:
    if DIST.exists():
        shutil.rmtree(DIST)
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", "build"], check=True)
    subprocess.run([sys.executable, "-m", "build"], cwd=ROOT, check=True)

    print("\n构建完成：")
    for artifact in sorted(DIST.iterdir()):
        print(f"  {artifact.name}  {artifact.stat().st_size / 1024:.1f} KB  sha256={sha256(artifact)}")
    print("\n下一步：")
    print("  gh release create v0.1.0 dist/* --title 'v0.1.0' --notes-file CHANGELOG.md")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
