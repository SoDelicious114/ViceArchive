# -*- coding: utf-8 -*-
"""构建独立便携桌面程序《罪城档案 · ViceArchive》(dist/罪城档案-2.0.0/罪城档案.exe)。"""
from pathlib import Path
import ctypes as C
import ctypes.wintypes as W
import hashlib
import json
import shutil
import struct

ROOT = Path(__file__).resolve().parent
DEST = ROOT / "dist"
DEST.mkdir(exist_ok=True)
VERSION = json.loads((ROOT / "src" / "package.json").read_text("utf-8"))["version"]
OUT = DEST / f"罪城档案-{VERSION}"


def inject_icon(exe_path: Path, ico_path: Path):
    b = ico_path.read_bytes()
    nr = int.from_bytes(b[4:6], "little")
    k = C.WinDLL("kernel32", use_last_error=True)
    k.BeginUpdateResourceW.argtypes = [W.LPCWSTR, W.BOOL]
    k.BeginUpdateResourceW.restype = W.HANDLE
    k.UpdateResourceW.argtypes = [W.HANDLE, C.c_void_p, C.c_void_p, W.WORD, C.c_void_p, W.DWORD]
    k.UpdateResourceW.restype = W.BOOL
    k.EndUpdateResourceW.argtypes = [W.HANDLE, W.BOOL]
    k.EndUpdateResourceW.restype = W.BOOL

    h = k.BeginUpdateResourceW(str(exe_path), False)
    if not h:
        raise C.WinError(C.get_last_error())

    def add(res_type, num, lang, payload):
        arr = C.create_string_buffer(payload)
        if not k.UpdateResourceW(h, res_type, num, lang, arr, len(payload)):
            raise C.WinError(C.get_last_error())

    try:
        group = b[:6]
        for i in range(nr):
            j = 6 + i * 16
            sz, offset = struct.unpack_from("<II", b, j + 8)
            add(3, i + 200, 1033, b[offset : offset + sz])
            group += b[j : j + 12] + struct.pack("<H", i + 200)
        add(14, 1, 1033, group)
    except Exception:
        k.EndUpdateResourceW(h, True)
        raise
    if not k.EndUpdateResourceW(h, False):
        raise C.WinError(C.get_last_error())


def digest(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def build():
    if not (ROOT / "runtime" / "electron.exe").is_file():
        raise SystemExit("请先运行 setup.py 准备 Electron 运行库。")
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)

    for p in (ROOT / "runtime").rglob("*"):
        if not p.is_file() or p.name == "default_app.asar":
            continue
        rel = p.relative_to(ROOT / "runtime")
        target = OUT / "罪城档案.exe" if p.name == "electron.exe" else OUT / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, target)

    inject_icon(OUT / "罪城档案.exe", ROOT / "Vice.ico")

    app_dir = OUT / "resources" / "app"
    shutil.copytree(
        ROOT / "src",
        app_dir,
        dirs_exist_ok=True,
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
    )
    shutil.copy2(ROOT / "readme.txt", OUT / "使用说明.txt")

    for p in (ROOT / "src").iterdir():
        if p.is_file():
            assert digest(p) == digest(app_dir / p.name), f"文件校验不匹配: {p.name}"

    total_files = sum(1 for x in OUT.rglob("*") if x.is_file())
    print(f"构建完成: {OUT / '罪城档案.exe'} (共 {total_files} 个文件)")


if __name__ == "__main__":
    build()
