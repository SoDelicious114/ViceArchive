# -*- coding: utf-8 -*-
"""校验并展开 Windows x64 Electron v43.3.0 运行库至 runtime/ 目录。"""
from pathlib import Path
import hashlib
import os
import sys
import zipfile

ROOT = Path(__file__).resolve().parent
EXPECTED_SHA256 = "18528bedc6a9b04bdc5efb7b803cbc3cb0e5ea6415d54046e23d464d89a00da9"
TARGET_ZIP_NAME = "electron-v43.3.0-win32-x64.zip"


def find_electron_archive() -> Path:
    if len(sys.argv) > 1:
        return Path(sys.argv[1])
    local_zip = ROOT / TARGET_ZIP_NAME
    if local_zip.is_file():
        return local_zip
    local_app = os.environ.get("LOCALAPPDATA", "")
    if local_app:
        cache_dir = Path(local_app) / "electron" / "Cache"
        if cache_dir.is_dir():
            for hit in cache_dir.rglob(TARGET_ZIP_NAME):
                return hit
    return local_zip


archive = find_electron_archive()
if not archive.is_file():
    raise SystemExit(f"未找到 Electron v43.3.0 运行库压缩包: {archive}\n用法: python setup.py <electron-v43.3.0-win32-x64.zip>")

actual_sha = hashlib.sha256(archive.read_bytes()).hexdigest()
if actual_sha != EXPECTED_SHA256:
    raise SystemExit(f"Electron 压缩包 SHA-256 校验不符: {actual_sha}")

dest = ROOT / "runtime"
if dest.exists():
    print("runtime 目录已存在，跳过重复展开。")
    sys.exit(0)

dest.mkdir()
with zipfile.ZipFile(archive) as z:
    for f in z.infolist():
        if not (dest / f.filename).resolve().is_relative_to(dest):
            raise ValueError(f.filename)
        if f.filename.startswith("locales/") and f.filename.split("/")[-1] not in ("en-US.pak", "zh-CN.pak", "zh-TW.pak"):
            continue
        if f.filename != "resources/default_app.asar":
            z.extract(f, dest)

print(f"Electron v43.3.0 运行库 SHA-256 校验通过并已展开至: {dest}")
