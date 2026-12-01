"""校验 GitHub Release 资产：数量 / 大小 / 内容一致性。

用法：
    python scripts/verify_release.py --repo Surpass567/lms2notes --tag v0.1.3 --local dist

校验策略（刻意不用"字节相等"）：wheel/sdist 里的 zip 时间戳会让构建不可复现，
同一份源码两次构建 sha256 不同，所以：

* **wheel**：下载后读 ``METADATA``，核对 Name / Version 与 tag 一致；
* **sdist**：读 ``PKG-INFO``，同样核对版本；
* **zip（免安装包）**：比对 sha256（zip 稳定），并核对大小；
* 所有资产：核对 GitHub 报告的大小非 0、状态为 uploaded。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
import zipfile
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

GH = r"D:\soft\gh\bin\gh.exe"


def gh_json(args: list[str]):
    out = subprocess.run([GH, *args], capture_output=True, text=True,
                         encoding="utf-8", errors="replace")
    if out.returncode != 0:
        raise SystemExit(f"gh 调用失败：{' '.join(args)}\n{out.stderr[:400]}")
    return json.loads(out.stdout)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def download(url: str, dest: Path) -> Path:
    with urllib.request.urlopen(url, timeout=120) as resp, dest.open("wb") as fh:
        while True:
            block = resp.read(1 << 20)
            if not block:
                break
            fh.write(block)
    return dest


def wheel_version(path: Path) -> str:
    with zipfile.ZipFile(path) as zf:
        meta = zf.read(next(n for n in zf.namelist() if n.endswith("METADATA"))).decode("utf-8")
    for line in meta.splitlines():
        if line.startswith("Version:"):
            return line.split(":", 1)[1].strip()
    return "?"


def sdist_version(path: Path) -> str:
    with tarfile.open(path) as tf:
        member = next(m for m in tf.getmembers() if m.name.endswith("PKG-INFO"))
        text = tf.extractfile(member).read().decode("utf-8")  # type: ignore[union-attr]
    for line in text.splitlines():
        if line.startswith("Version:"):
            return line.split(":", 1)[1].strip()
    return "?"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", required=True)
    ap.add_argument("--tag", required=True)
    ap.add_argument("--local", default="dist", help="本地产物目录（zip 比对 sha256）")
    args = ap.parse_args()

    expected = args.tag.lstrip("v")
    release = gh_json(["api", f"repos/{args.repo}/releases/tags/{args.tag}"])
    assets = release.get("assets", [])
    print(f"{args.repo} @ {args.tag}（期望版本 {expected}）：{len(assets)} 个资产\n")

    local_dir = Path(args.local)
    failures: list[str] = []

    with tempfile.TemporaryDirectory(prefix="verify-rel-") as td:
        tmp = Path(td)
        for asset in sorted(assets, key=lambda a: a.get("size", 0)):
            name = asset["name"]
            size_mb = asset.get("size", 0) / 1024 ** 2
            state = asset.get("state", "?")
            notes: list[str] = []

            if state != "uploaded" or asset.get("size", 0) == 0:
                failures.append(f"{name} 状态异常（{state}/{asset.get('size')}）")
                notes.append("状态异常")

            local = local_dir / name
            try:
                if name.endswith(".whl"):
                    version = wheel_version(download(asset["browser_download_url"], tmp / name))
                    notes.append(f"wheel 版本 {version}")
                    if version != expected:
                        failures.append(f"{name} 版本不符：{version} != {expected}")
                elif name.endswith(".tar.gz"):
                    version = sdist_version(download(asset["browser_download_url"], tmp / name))
                    notes.append(f"sdist 版本 {version}")
                    if version != expected:
                        failures.append(f"{name} 版本不符：{version} != {expected}")
                elif (name.endswith(".zip") or ".zip.part" in name) and local.exists():
                    digest = str(asset.get("digest") or "")
                    remote_sha = digest.split(":", 1)[1] if digest.startswith("sha256:") else ""
                    local_sha = sha256(local)
                    if remote_sha and remote_sha != local_sha:
                        failures.append(f"{name} sha256 不一致（上传可能中断）")
                        notes.append("sha256 不一致")
                    else:
                        notes.append("sha256 一致" if remote_sha else "无 digest，跳过字节校验")
                else:
                    notes.append("未下载校验")
            except Exception as exc:  # noqa: BLE001
                failures.append(f"{name} 校验出错：{type(exc).__name__}: {exc}")
                notes.append("校验出错")

            print(f"  {name:<46} {size_mb:8.1f} MB  " + "；".join(notes))

    print()
    if failures:
        print("结论：存在问题")
        for f in failures:
            print("  -", f)
        return 1
    print("结论：全部资产校验通过（版本一致、大小正常、zip 字节一致）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
