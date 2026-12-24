#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
《罪城档案 · ViceArchive》核心原生存档加解密、全领域结构化解析与字节级保真写入引擎
支持两种运行模式:
  1. Electron 常驻 JSON-RPC 服务模式: python gta6_engine.py --stdio
  2. 独立命令行自检测试模式:       python gta6_engine.py --selftest
"""

import argparse
import base64
import ctypes
import datetime
import hashlib
import json
import math
import os
import re
import shutil
import struct
import subprocess
import sys
import traceback
from pathlib import Path

ENGINE_DIR = Path(__file__).resolve().parent
SRC_DIR = ENGINE_DIR.parent
APP_ROOT = SRC_DIR.parent
DICT_PATH = SRC_DIR / "data" / "gta6_dict.json"
WEAPON_TREES_PATH = SRC_DIR / "data" / "gta6_weapon_trees.json"
VEH_MODS_PATH = SRC_DIR / "data" / "gta6_veh_mods.json"


def _discover_local_install() -> tuple[Path, Path, Path]:
    """自动探测本机 GTA 6 主程序、VODKA 运行目录与隔离备份目录（无需硬编码个人盘符或账号 ID）"""
    env_exe = os.environ.get("GTA6_EXE", "").strip()
    env_vodka = os.environ.get("GTA6_VODKA_DIR", "").strip()
    env_bak = os.environ.get("VICEARCHIVE_BACKUP_DIR", "").strip()

    # 1. 隔离备份目录：优先复用父级已有的「存档备份」目录，否则落入 %LOCALAPPDATA%\ViceArchive\Backups
    backup_dir: Path | None = Path(env_bak) if env_bak else None
    exe_seed_str = os.environ.get("VICEARCHIVE_EXE_DIR", "").strip()
    seeds = [Path(exe_seed_str)] if (exe_seed_str and Path(exe_seed_str).is_dir()) else []
    seeds.append(ENGINE_DIR)
    if backup_dir is None:
        for sd in seeds:
            cur = sd
            for _ in range(6):
                cur = cur.parent
                cand = cur / "存档备份"
                if cand.is_dir():
                    backup_dir = cand
                    break
            if backup_dir is not None:
                break
    if backup_dir is None:
        local_app = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        backup_dir = Path(local_app) / "ViceArchive" / "Backups"

    # 2. 主程序与 VODKA 目录自动探测
    exe_hit: Path | None = Path(env_exe) if (env_exe and Path(env_exe).is_file()) else None
    vodka_hit: Path | None = Path(env_vodka) if (env_vodka and Path(env_vodka).is_dir()) else None

    if exe_hit is None or vodka_hit is None:
        search_bases: list[Path] = []
        # 检查程序所在目录上层及所有本机固定磁盘的常见游戏目录
        cur = ENGINE_DIR
        for _ in range(5):
            cur = cur.parent
            search_bases.append(cur)
        for drv in "CDEFGH":
            dp = Path(f"{drv}:\\")
            if not dp.exists():
                continue
            for sub in ("Program Files", "Program Files (x86)", "Games", "GTA6"):
                sp = dp / sub
                if not sp.is_dir():
                    continue
                search_bases.append(sp)
                try:
                    for c1 in sp.iterdir():
                        if c1.is_dir():
                            search_bases.append(c1)
                            if "gta" in c1.name.lower() or len(c1.name) <= 16:
                                try:
                                    for c2 in c1.iterdir():
                                        if c2.is_dir():
                                            search_bases.append(c2)
                                except Exception:
                                    pass
                except Exception:
                    pass

        seen_b: set[Path] = set()
        for base in search_bases:
            if base in seen_b or not base.is_dir():
                continue
            seen_b.add(base)
            try:
                if exe_hit is None and (base / "game_scarlett_master.exe").is_file():
                    exe_hit = base / "game_scarlett_master.exe"
                for sub in base.iterdir():
                    if not sub.is_dir():
                        continue
                    if exe_hit is None and (sub / "game_scarlett_master.exe").is_file():
                        exe_hit = sub / "game_scarlett_master.exe"
                    if vodka_hit is None and sub.name.upper().startswith("VODKA") and (sub / "data").is_dir():
                        vodka_hit = sub
            except Exception:
                continue
            if exe_hit is not None and vodka_hit is not None:
                break

    if exe_hit is None:
        exe_hit = Path("game_scarlett_master.exe")
    if vodka_hit is None:
        vodka_hit = exe_hit.parent.parent / "VODKA"
    return exe_hit, vodka_hit, backup_dir


DEFAULT_GAME_EXE, DEFAULT_VODKA_DIR, DEFAULT_BACKUP_ROOT = _discover_local_install()
DEFAULT_SAVES_ROOT = DEFAULT_VODKA_DIR / "data"
DEFAULT_CARDS_DIR = DEFAULT_VODKA_DIR / "mods" / "menyooStuff" / "Cards"
DEFAULT_MENYOO_INI = DEFAULT_VODKA_DIR / "mods" / "menyooStuff" / "menyooConfig.ini"

LUCIA_PED_U32 = 0xD058819F  # 3495461279 (signed: -799506017)
JASON_PED_U32 = 0x072B3FF4  # 120274932
CASH_ITEM_U32 = 0x7C407083  # 2084597891 CURRENCY_CASH
CASH_ALT_U32 = 0x69E6CD7E   # 1776733566 CASH

# Code[03] CSavegameInvV2 官方四账户与银行阶位哈希 (story000.rpf/9db3b26141d4e80c.zmt)
INV_ROOT_CAT_U32 = 0x48C58E62
CHARACTER_CAT_U32 = 0x4F31C2D3
SLOTID_BANKS_U32 = 0xC83AE766
SLOTID_CURRENCY_U32 = 0xCE548CF5
SLOTID_TIER_INNER_U32 = 0x58DD14DA
SLOTID_SAFE_MOUNT_U32 = 0x7802A00F
WALLET_CONT_U32 = 0x7B78A969       # CURRENCY_CONTAINER_WALLET (随身主钱包)
WALLET_INNER_U32 = 0xED7F9A66      # 主钱包内层槽 -> 0xF8248DC6 ($20,000)
POCKET_CONT_U32 = 0x36961915       # 随身零钱袋 -> 0xF8248DC6 ($20,000)
BANK_CHECKING_U32 = 0x33D93B8C     # BANK_CHECKING (BuckMe 支票账户)
BANK_SAVINGS_U32 = 0x3CC125DE      # BANK_SAVINGS (BuckMe 手机银行储蓄)
BANK_FROZEN_U32 = 0xB26AD4A1       # BANK_FROZEN (第一章剧情银行冻结锁)
SAFE_CONT_U32 = 0xBAD2E902         # 安全屋实体保险箱
SAFE_INNER_STD_U32 = 0xF03AF3B9    # 保险箱标准现金格 -> 0xF8248DC6 ($20,000)
SAFE_INNER_VAULT_U32 = 0xFC1A7563  # 保险箱弹性金库格 -> 0xCE548CF5 (-1 动态)
STASH_BAG_U32 = 0x8C703474         # ITEM_STASH_BAG (藏匿现金袋)

SAFE_SLOT_HARD_CAP = 25_000_000    # 单叶槽防 32 位有符号溢出安全硬上限 ($25M/槽)

# 官方 24 个 CURRENCY_CASH 叶槽原版上限表 (-1 表示容器动态无固定单槽锁)
OFFICIAL_CASH_SLOT_CAPS: dict[int, int] = {
    0x5A709045: 5_000,
    0x937A1270: 5_000,
    0x5EB6DF7C: 10_000,
    0x006854CF: 15_000,
    0xF8248DC6: 20_000,
    0x294D4374: 30_000,
    0x45E7F673: 45_000,
    0x9DB6EA77: 50_000,
    0x81CC2559: 85_000,
    0x788D0627: 95_000,
    0x3F3827B5: 100_000,
    0xDB7E8E1C: 100_000,
    0x9E5F7B71: 400_000,
    0xA4373F43: 400_000,
    0xBF05C3C8: 450_000,
    0x8D339A67: 500_000,
    0x3AFC3978: 1_000_000,
    0x33AFF5CF: 1_500_000,
    0x5CCC9F66: 1_500_000,
    0x153116CE: 4_000_000,
    0x3CFF7C31: 5_000_000,
    0xCE548CF5: -1,
    0x8CB0EE3F: -1,
    0x89B0CC4E: -1,
}

# BuckMe 手机银行储蓄 5 阶官方升级容器 -> 叶槽 -> 阶位原版容量 (累计最高 $2,000,000)
SAVINGS_TIER_CHAIN = [
    (1, 0xCFEFDCF1, 0x937A1270, 5_000, "第 1 阶基础储蓄 ($5,000)"),
    (2, 0xB84A2DA6, 0x788D0627, 95_000, "第 2 阶进阶储蓄 (+$95,000)"),
    (3, 0xA61B8949, 0xA4373F43, 400_000, "第 3 阶白银储蓄 (+$400,000)"),
    (4, 0x6AB81283, 0x8D339A67, 500_000, "第 4 阶黄金储蓄 (+$500,000)"),
    (5, 0x88E64EDF, 0x3AFC3978, 1_000_000, "第 5 阶黑卡储蓄 (+$1,000,000)"),
]

# BuckMe 支票账户 5 阶核心升级容器 + 附加支线容器 (核心 5 阶累计最高 $2,005,000)
CHECKING_TIER_CHAIN = [
    (1, 0x26457C8E, 0x006854CF, 15_000, "第 1 阶基础支票 ($15,000)"),
    (2, 0x33894998, 0x81CC2559, 85_000, "第 2 阶进阶支票 (+$85,000)"),
    (3, 0x00FC0216, 0x9E5F7B71, 400_000, "第 3 阶商业支票 (+$400,000)"),
    (4, 0xDB44180C, 0x33AFF5CF, 1_500_000, "第 4 阶尊享支票 (+$1,500,000)"),
    (5, 0xD087F6E2, 0x5A709045, 5_000, "第 5 阶透支支票 (+$5,000)"),
]
CHECKING_EXTRA_CONTAINER_SLOTS: dict[int, tuple[int, int]] = {
    0x2A9493CC: (0x937A1270, 5_000),
    0x21E5FEAD: (0x5EB6DF7C, 10_000),
    0xE414830B: (0x5EB6DF7C, 10_000),
    0x11085CF2: (0x5EB6DF7C, 10_000),
    0x82B8AEE0: (0x3F3827B5, 100_000),
}
SAFE_CONTAINER_SLOTS: dict[int, tuple[int, int]] = {
    0xF03AF3B9: (0xF8248DC6, 20_000),
    0x48E6D5C4: (0x294D4374, 30_000),
    0xF18F47A8: (0x9DB6EA77, 50_000),
    0x095DDB79: (0x9DB6EA77, 50_000),
    0x34F499C1: (0xBF05C3C8, 450_000),
    0xFC1A7563: (0xCE548CF5, -1),
}

# Code[28] CUnlockManager 银行与改车工坊持久化解锁哈希
CODE28_BANK_UNLOCK_HASHES = [
    0x5C8BC9A8, 0x43A5885A, 0xA18DFE8C, 0x2D9346E8, 0x79D515FE,
    0xBEA2814C, 0x7355B3AD, 0xBED5A563, 0x461C3E5C,
]
CODE28_WORKSHOP_UNLOCK_HASHES = [0x3DA6786C, 0x3EB4E114, 0x2498FA9A]

CODE03_SUBTABLES = [
    (1, "$0xfc8f2620"),
    (2, "$0x6ebbccb1"),
    (3, "$0xc500ddf4"),
    (4, "$0x9098d12e"),
    (5, "$0x1085013f"),
]


# ===========================================================================
# 1. 基础哈希、三道有符号 JOAAT 校验和与裸 LZ4 Block 编解码
# ===========================================================================
def joaat32_str(s: str) -> int:
    h = 0
    for b in s.lower().encode("utf-8"):
        h = (h + b) & 0xFFFFFFFF
        h = (h + ((h << 10) & 0xFFFFFFFF)) & 0xFFFFFFFF
        h ^= (h >> 6)
    h = (h + ((h << 3) & 0xFFFFFFFF)) & 0xFFFFFFFF
    h ^= (h >> 11)
    h = (h + ((h << 15) & 0xFFFFFFFF)) & 0xFFFFFFFF
    return h


def joaat_signed(data: bytes, seed: int = 0) -> int:
    """RAGE 存档专用有符号字节 JOAAT (RVA 0x04dd1900: movsx eax, byte ptr [rcx])"""
    h = seed & 0xFFFFFFFF
    for b in data:
        sb = b - 256 if b >= 128 else b
        h = (h + sb) & 0xFFFFFFFF
        h = (h + ((h << 10) & 0xFFFFFFFF)) & 0xFFFFFFFF
        h ^= (h >> 6)
    h = (h + ((h << 3) & 0xFFFFFFFF)) & 0xFFFFFFFF
    h ^= (h >> 11)
    h = (h + ((h << 15) & 0xFFFFFFFF)) & 0xFFFFFFFF
    return h


def compute_asav_header_checksum(hdr_0x170: bytes) -> int:
    if len(hdr_0x170) != 0x170:
        raise ValueError("ASAV 明文头长度必须为 368 字节 (0x170)")
    tmp = bytearray(hdr_0x170)
    tmp[0x160:0x164] = b"\x00\x00\x00\x00"
    return joaat_signed(bytes(tmp), seed=0x4BF672ED)


def compute_blob1_self_checksum(b1: bytes) -> int:
    if len(b1) != 0x128:
        raise ValueError("存档头校验文件 1 长度必须为 296 字节 (0x128)")
    h = joaat_signed(b1[0x10:0x18], 0)
    h = joaat_signed(b1[0x24:0x124], h)
    h = joaat_signed(b1[0x18:0x1C], h)
    h = joaat_signed(b1[0x1C:0x20], h)
    h = joaat_signed(b1[0x20:0x24], h)
    h = joaat_signed(b1[0x08:0x0C], h)
    return h


def lz4_decompress_block(src: bytes, expected_len: int) -> bytes:
    out = bytearray(expected_len)
    sp = 0
    dp = 0
    slen = len(src)
    while sp < slen:
        token = src[sp]
        sp += 1
        lit_len = token >> 4
        if lit_len == 15:
            while True:
                b = src[sp]
                sp += 1
                lit_len += b
                if b != 255:
                    break
        if lit_len:
            out[dp : dp + lit_len] = src[sp : sp + lit_len]
            sp += lit_len
            dp += lit_len
        if sp >= slen:
            break
        offset = src[sp] | (src[sp + 1] << 8)
        sp += 2
        match_len = (token & 0x0F) + 4
        if match_len == 19:
            while True:
                b = src[sp]
                sp += 1
                match_len += b
                if b != 255:
                    break
        mpos = dp - offset
        if offset >= match_len:
            out[dp : dp + match_len] = out[mpos : mpos + match_len]
            dp += match_len
        else:
            for _ in range(match_len):
                out[dp] = out[mpos]
                dp += 1
                mpos += 1
    if dp != expected_len:
        raise ValueError(f"LZ4 解压长度不匹配: {dp} != {expected_len}")
    return bytes(out)


def lz4_compress_block(src: bytes) -> bytes:
    n = len(src)
    out = bytearray()
    if n < 16:
        out.append((15 if n >= 15 else n) << 4)
        if n >= 15:
            out.append(n - 15)
        out.extend(src)
        return bytes(out)

    ht = [-1] * 65536
    anchor = 0
    ip = 0
    limit = n - 12
    match_limit = n - 5
    mv = memoryview(src)

    while ip < limit:
        seq = src[ip] | (src[ip + 1] << 8) | (src[ip + 2] << 16) | (src[ip + 3] << 24)
        h = ((seq * 2654435761) & 0xFFFFFFFF) >> 16
        ref = ht[h]
        ht[h] = ip
        if ref >= 0 and (ip - ref) <= 65535 and src[ref : ref + 4] == src[ip : ip + 4]:
            lit_len = ip - anchor
            offset = ip - ref
            mlen = 4
            max_m = match_limit - ip
            while mlen + 8 <= max_m and mv[ref + mlen : ref + mlen + 8] == mv[ip + mlen : ip + mlen + 8]:
                mlen += 8
            while mlen < max_m and src[ref + mlen] == src[ip + mlen]:
                mlen += 1

            ml_code = mlen - 4
            out.append(((15 if lit_len >= 15 else lit_len) << 4) | (15 if ml_code >= 15 else ml_code))
            if lit_len >= 15:
                rem = lit_len - 15
                while rem >= 255:
                    out.append(255)
                    rem -= 255
                out.append(rem)
            if lit_len:
                out.extend(mv[anchor:ip])
            out.append(offset & 0xFF)
            out.append((offset >> 8) & 0xFF)
            if ml_code >= 15:
                rem = ml_code - 15
                while rem >= 255:
                    out.append(255)
                    rem -= 255
                out.append(rem)

            ip += mlen
            anchor = ip
            if ip < limit:
                prev = ip - 2
                s2 = src[prev] | (src[prev + 1] << 8) | (src[prev + 2] << 16) | (src[prev + 3] << 24)
                ht[((s2 * 2654435761) & 0xFFFFFFFF) >> 16] = prev
        else:
            ip += 1

    lit_len = n - anchor
    out.append((15 if lit_len >= 15 else lit_len) << 4)
    if lit_len >= 15:
        rem = lit_len - 15
        while rem >= 255:
            out.append(255)
            rem -= 255
        out.append(rem)
    if lit_len:
        out.extend(mv[anchor:n])
    return bytes(out)


# ===========================================================================
# 2. Rockstar parGen JSON 保真序列化器 (保留 %.6f 浮点格式)
# ===========================================================================
def pargen_dumps(obj) -> str:
    """将 Python 对象严格序列化为 Rockstar parGen JSON 格式 (紧凑无空格，浮点数保留 %.6f 或科学计数法原貌)"""
    out = []

    def _emit(v):
        if v is None:
            out.append("null")
        elif v is True:
            out.append("true")
        elif v is False:
            out.append("false")
        elif isinstance(v, int):
            out.append(str(v))
        elif isinstance(v, float):
            if math.isnan(v) or math.isinf(v):
                out.append("0.000000")
            elif abs(v) >= 1e16 or (v != 0.0 and abs(v) < 1e-6):
                out.append(json.dumps(v))
            else:
                out.append(f"{v:.6f}")
        elif isinstance(v, str):
            out.append(json.dumps(v, ensure_ascii=False))
        elif isinstance(v, list):
            out.append("[")
            for idx, item in enumerate(v):
                if idx > 0:
                    out.append(",")
                _emit(item)
            out.append("]")
        elif isinstance(v, dict):
            out.append("{")
            for idx, (k, val) in enumerate(v.items()):
                if idx > 0:
                    out.append(",")
                out.append(json.dumps(str(k), ensure_ascii=False))
                out.append(":")
                _emit(val)
            out.append("}")
        else:
            out.append(json.dumps(v, ensure_ascii=False))

    _emit(obj)
    return "".join(out)


# ===========================================================================
# 3. 原生 PE 映射与密码学/车辆 CRC 桥接 (game_scarlett_master.exe)
# ===========================================================================
class Slice16(ctypes.Structure):
    _fields_ = [("ptr", ctypes.c_uint64), ("len", ctypes.c_uint32), ("cap", ctypes.c_uint32)]


class TableDesc(ctypes.Structure):
    _fields_ = [("ptr", ctypes.c_uint64), ("cnt", ctypes.c_uint64)]


class NativeSaveCipher:
    _instance = None

    def __init__(self, exe_path: Path = DEFAULT_GAME_EXE):
        if not exe_path.exists():
            raise FileNotFoundError(f"未找到 GTA 6 主程序: {exe_path}")
        self.exe_path = exe_path
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.VirtualAlloc.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_uint32, ctypes.c_uint32]
        kernel32.VirtualAlloc.restype = ctypes.c_void_p
        kernel32.LoadLibraryA.argtypes = [ctypes.c_char_p]
        kernel32.LoadLibraryA.restype = ctypes.c_void_p
        kernel32.GetProcAddress.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
        kernel32.GetProcAddress.restype = ctypes.c_void_p
        ucrt = ctypes.WinDLL("ucrtbase")
        p_aligned_malloc = kernel32.GetProcAddress(ucrt._handle, b"_aligned_malloc")
        p_aligned_free = kernel32.GetProcAddress(ucrt._handle, b"_aligned_free")

        with open(exe_path, "rb") as f:
            hdr = f.read(0x1000)
            pe = struct.unpack_from("<I", hdr, 0x3C)[0]
            nsec = struct.unpack_from("<H", hdr, pe + 6)[0]
            optsz = struct.unpack_from("<H", hdr, pe + 20)[0]
            img_base = struct.unpack_from("<Q", hdr, pe + 24 + 24)[0]
            size_of_image = struct.unpack_from("<I", hdr, pe + 24 + 56)[0]
            imp_rva, _ = struct.unpack_from("<II", hdr, pe + 24 + 112 + 8)
            rel_rva, rel_sz = struct.unpack_from("<II", hdr, pe + 24 + 112 + 40)
            base = kernel32.VirtualAlloc(None, size_of_image, 0x3000, 0x40)
            ctypes.memmove(base, hdr, len(hdr))
            so = pe + 24 + optsz
            for i in range(nsec):
                vsz, va, rsz, roff = struct.unpack_from("<IIII", hdr, so + i * 40 + 8)
                if rsz > 0:
                    f.seek(roff)
                    nread = min(rsz, vsz if vsz else rsz)
                    ctypes.memmove(base + va, f.read(nread), nread)

        delta = base - img_base
        rel_buf = ctypes.string_at(base + rel_rva, rel_sz)
        p = 0
        while p + 8 <= len(rel_buf):
            page_rva, blk_sz = struct.unpack_from("<II", rel_buf, p)
            if blk_sz < 8:
                break
            for ent in struct.unpack_from(f"<{(blk_sz - 8)//2}H", rel_buf, p + 8):
                if (ent >> 12) == 10:
                    addr = base + page_rva + (ent & 0xFFF)
                    ctypes.c_uint64.from_address(addr).value = (
                        ctypes.c_uint64.from_address(addr).value + delta
                    ) & 0xFFFFFFFFFFFFFFFF
            p += blk_sz

        def read_cstr(addr):
            out = bytearray()
            k = 0
            while True:
                b = ctypes.c_uint8.from_address(addr + k).value
                if b == 0:
                    break
                out.append(b)
                k += 1
            return bytes(out)

        off = imp_rva
        while True:
            ilt, _, _, name_rva, iat = struct.unpack_from("<IIIII", ctypes.string_at(base + off, 20), 0)
            if ilt == 0 and name_rva == 0:
                break
            hmod = kernel32.LoadLibraryA(read_cstr(base + name_rva))
            if hmod:
                t_rva = ilt if ilt else iat
                idx = 0
                while True:
                    entry = ctypes.c_uint64.from_address(base + t_rva + idx * 8).value
                    if entry == 0:
                        break
                    if not (entry & (1 << 63)):
                        proc = kernel32.GetProcAddress(hmod, read_cstr(base + (entry & 0x7FFFFFFF) + 2))
                        if proc:
                            ctypes.c_uint64.from_address(base + iat + idx * 8).value = proc
                    idx += 1
            off += 20

        if ctypes.c_uint64.from_address(base + 0x067E2038).value == 0:
            ctypes.c_uint64.from_address(base + 0x067E2038).value = 0x2B992DDFA232

        # 铁律 1: .text 未打补丁前先调用 0x05601240 通过代码段完整性自检
        r1 = ctypes.CFUNCTYPE(ctypes.c_uint32)(base + 0x05601240)()
        if r1 != 0x21A4EEC3:
            raise RuntimeError(f"引擎代码段自检未通过: 0x{r1:x}")

        alloc_stub = b"\x48\x85\xd2\x75\x05\xba\x10\x00\x00\x00\x48\xb8" + struct.pack("<Q", p_aligned_malloc) + b"\xff\xe0"
        free_stub = b"\x48\xb8" + struct.pack("<Q", p_aligned_free) + b"\xff\xe0"
        ctypes.memmove(base + 0x0003A10, alloc_stub, len(alloc_stub))
        ctypes.memmove(base + 0x0003AB0, free_stub, len(free_stub))

        r2 = ctypes.CFUNCTYPE(ctypes.c_uint32)(base + 0x05643E40)()
        if r2 != 0x3F1BA1A4:
            raise RuntimeError(f"引擎只读数据段与白盒表自检未通过: 0x{r2:x}")

        for fn_rva, tbl_rva, stub_rva in ((0x05B55B90, 0x07BDC018, 0x05B55B10), (0x056C9600, 0x0AAD3D68, 0x0575AC0)):
            td = TableDesc(0, 0)
            ctypes.CFUNCTYPE(None, ctypes.POINTER(TableDesc))(base + fn_rva)(ctypes.byref(td))
            ctypes.CFUNCTYPE(None, ctypes.c_uint64, ctypes.POINTER(TableDesc))(base + 0x01B952E0)(base + tbl_rva, ctypes.byref(td))
            ctypes.memmove(base + stub_rva, b"\xc3", 1)

        cipher_ptr = ctypes.c_uint64(0)
        ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint64))(base + 0x05CD3FB0)(ctypes.byref(cipher_ptr))
        ctypes.c_uint64.from_address(base + 0x079F7530).value = cipher_ptr.value

        self.base = base
        self.cipher = cipher_ptr.value
        self.fn_cbc_dec = ctypes.CFUNCTYPE(ctypes.c_uint8, ctypes.c_uint64, ctypes.POINTER(Slice16))(base + 0x028D42F0)
        self.fn_unpad = ctypes.CFUNCTYPE(ctypes.c_uint32, ctypes.c_uint64, ctypes.POINTER(Slice16))(base + 0x028D4360)
        self.fn_cbc_enc = ctypes.CFUNCTYPE(ctypes.c_uint8, ctypes.c_uint64, ctypes.POINTER(Slice16))(base + 0x028D4390)
        self.fn_pad = ctypes.CFUNCTYPE(ctypes.c_uint32, ctypes.c_uint64, ctypes.POINTER(Slice16))(base + 0x028D4420)
        self.fn_sign = ctypes.CFUNCTYPE(ctypes.c_uint8, ctypes.c_uint64, ctypes.POINTER(Slice16))(base + 0x028D4480)
        self.fn_verify = ctypes.CFUNCTYPE(ctypes.c_uint8, ctypes.c_uint64, ctypes.POINTER(Slice16))(base + 0x028D4530)
        self.fn_veh_crc = ctypes.CFUNCTYPE(ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_uint32)(base + 0x007E0400)

    @classmethod
    def get(cls, exe_path: Path = DEFAULT_GAME_EXE) -> "NativeSaveCipher":
        if cls._instance is None:
            cls._instance = cls(exe_path)
        return cls._instance

    def compute_vehicle_blob_crc(self, raw_bytes: bytes) -> int:
        buf = ctypes.create_string_buffer(raw_bytes, len(raw_bytes))
        return int(self.fn_veh_crc(0, ctypes.addressof(buf), len(raw_bytes)) & 0xFFFFFFFF)

    def decrypt_save_dir(self, save_ver_dir: Path) -> tuple[bytes, bytes, bytes]:
        f0 = save_ver_dir / "0"
        f1 = save_ver_dir / "1"
        if not f0.is_file() or not f1.is_file():
            raise FileNotFoundError(f"存档目录缺少文件 0 或 1: {save_ver_dir}")
        b0 = f0.read_bytes()
        b1 = f1.read_bytes()
        if b0[:4] != b"ASAV":
            raise ValueError("文件 0 不是有效的 ASAV v2 存档容器")
        if struct.unpack_from("<I", b0, 0x160)[0] != compute_asav_header_checksum(b0[:0x170]):
            raise ValueError("ASAV 明文头校验和 (0x160) 未通过")
        if struct.unpack_from("<I", b1, 0x08)[0] != joaat_signed(b0, 0):
            raise ValueError("存档头校验文件 1 (+0x08) 全文件校验和未通过")
        if struct.unpack_from("<I", b1, 0x0C)[0] != compute_blob1_self_checksum(b1):
            raise ValueError("存档头校验文件 1 (+0x0C) 自校验和未通过")

        work = bytearray(b0)
        cbuf = (ctypes.c_uint8 * len(work)).from_buffer(work)
        addr = ctypes.addressof(cbuf)

        sl_ver = Slice16(addr, len(work) - 0x20, len(work))
        if self.fn_verify(self.cipher, ctypes.byref(sl_ver)) != 1:
            raise ValueError("存档尾部 32 字节 TFIT 数字签名验证未通过")

        enc_len = len(work) - 0x170 - 0x20
        sl_dec = Slice16(addr + 0x170, enc_len, len(work) - 0x170)
        if self.fn_cbc_dec(self.cipher, ctypes.byref(sl_dec)) != 1:
            raise ValueError("存档白盒 AES-CBC 解密失败")

        removed = self.fn_unpad(self.cipher, ctypes.byref(sl_dec))
        comp_len = enc_len - removed
        if 0x170 + comp_len != struct.unpack_from("<I", b0, 0x18)[0]:
            raise ValueError("压缩块长度与头部记录不符")
        raw_len = struct.unpack_from("<I", b0, 0x1C)[0] - 0x170
        jsav = lz4_decompress_block(bytes(work[0x170 : 0x170 + comp_len]), raw_len)
        return b0, b1, jsav

    def encrypt_and_write_save_dir(self, jsav: bytes, save_ver_dir: Path, new_title: str | None = None) -> None:
        orig_b0 = (save_ver_dir / "0").read_bytes()
        orig_b1 = (save_ver_dir / "1").read_bytes()
        comp = lz4_compress_block(jsav)
        if lz4_decompress_block(comp, len(jsav)) != jsav:
            raise RuntimeError("LZ4 压缩回读自检未通过，已中止写入")

        pad_needed = 16 - (len(comp) & 0x0F)
        total_len = 0x170 + len(comp) + pad_needed + 0x20
        hdr = bytearray(orig_b0[:0x170])
        if new_title is not None:
            t_bytes = new_title.strip()[:120].encode("utf-16le")
            t_buf = t_bytes + b"\x00" * (0x100 - len(t_bytes))
            hdr[0x028:0x128] = t_buf[:0x100]

        struct.pack_into("<I", hdr, 0x018, 0x170 + len(comp))
        struct.pack_into("<I", hdr, 0x01C, 0x170 + len(jsav))
        struct.pack_into("<Q", hdr, 0x168, total_len)
        struct.pack_into("<I", hdr, 0x160, compute_asav_header_checksum(bytes(hdr)))

        new_b0 = bytearray(total_len)
        new_b0[:0x170] = hdr
        new_b0[0x170 : 0x170 + len(comp)] = comp
        cbuf = (ctypes.c_uint8 * len(new_b0)).from_buffer(new_b0)
        addr = ctypes.addressof(cbuf)

        sl_pad = Slice16(addr + 0x170, len(comp), len(new_b0) - 0x170)
        added = self.fn_pad(self.cipher, ctypes.byref(sl_pad))
        if added != pad_needed:
            raise RuntimeError("PKCS7 填充长度异常")

        sl_enc = Slice16(addr + 0x170, len(comp) + added, len(new_b0) - 0x170)
        if self.fn_cbc_enc(self.cipher, ctypes.byref(sl_enc)) != 1:
            raise RuntimeError("白盒 AES-CBC 加密失败")

        sl_sig = Slice16(addr, len(new_b0) - 0x20, len(new_b0))
        if self.fn_sign(self.cipher, ctypes.byref(sl_sig)) != 1:
            raise RuntimeError("32 字节 TFIT 签名生成失败")

        new_b0_bytes = bytes(new_b0)
        new_b1 = bytearray(orig_b1)
        if new_title is not None:
            t_bytes = new_title.strip()[:120].encode("utf-16le")
            t_buf = t_bytes + b"\x00" * (0x100 - len(t_bytes))
            new_b1[0x024:0x124] = t_buf[:0x100]

        struct.pack_into("<I", new_b1, 0x04, len(new_b0_bytes))
        struct.pack_into("<I", new_b1, 0x08, joaat_signed(new_b0_bytes, 0))
        struct.pack_into("<I", new_b1, 0x1C, 0x170 + len(comp))
        struct.pack_into("<I", new_b1, 0x20, 0x170 + len(jsav))
        struct.pack_into("<I", new_b1, 0x0C, compute_blob1_self_checksum(bytes(new_b1)))

        (save_ver_dir / "0").write_bytes(new_b0_bytes)
        (save_ver_dir / "1").write_bytes(bytes(new_b1))

        # 铁律 2: 独立磁盘重读解密 + 签名校验 + 字节全等核验
        chk_b0, _, check_jsav = self.decrypt_save_dir(save_ver_dir)
        if check_jsav != jsav:
            raise RuntimeError("磁盘写入后回读明文 JSAV 不一致")
        if new_title is not None:
            read_title = chk_b0[0x28:0x128].decode("utf-16le", "ignore").split("\x00", 1)[0].strip()
            if read_title != new_title.strip()[:120]:
                raise RuntimeError("磁盘写入后存档标题回读不一致")


# ===========================================================================
# 4. JSAV v3 块目录解析与重建
# ===========================================================================
def parse_jsav_blocks(jsav: bytes):
    magic, ver, n_code, n_script = struct.unpack_from("<4sIII", jsav, 0)
    if magic != b"JSAV" or ver != 3:
        raise ValueError(f"不支持的 JSAV 版本头: {magic!r} v{ver}")
    entries = [struct.unpack_from("<IQII", jsav, 0x10 + i * 20) for i in range(n_code + n_script)]
    blobs = [jsav[off : off + ln] for (_, _, off, ln) in entries]
    hashes_vers = [(h, v) for (h, v, _, _) in entries]
    return n_code, n_script, hashes_vers, blobs


def rebuild_jsav_from_blobs(n_code: int, n_script: int, hashes_vers: list, blobs: list[bytes]) -> bytes:
    body = bytearray()
    body.extend(b'{"CodeSaveBlocks":[\r\n')
    new_dir = []
    for idx in range(n_code):
        if idx > 0:
            body.extend(b",\r\n")
        boff = 0x680 + len(body)
        bdata = blobs[idx]
        json.loads(bdata.decode("utf-8"))
        body.extend(bdata)
        new_dir.append((hashes_vers[idx][0], hashes_vers[idx][1], boff, len(bdata)))
    body.extend(b'],\r\n"ScriptSaveBlocks":[\r\n')
    for idx in range(n_code, n_code + n_script):
        if idx > n_code:
            body.extend(b",\r\n")
        boff = 0x680 + len(body)
        bdata = blobs[idx]
        json.loads(bdata.decode("utf-8"))
        body.extend(bdata)
        new_dir.append((hashes_vers[idx][0], hashes_vers[idx][1], boff, len(bdata)))
    body.extend(b"]\r\n}")
    pad_zeros = 16 - ((0x680 + len(body)) % 16)
    body.extend(b"\x00" * pad_zeros)

    hdr_buf = bytearray(0x680)
    struct.pack_into("<4sIII", hdr_buf, 0, b"JSAV", 3, n_code, n_script)
    for idx, (bh, bv, boff, bln) in enumerate(new_dir):
        struct.pack_into("<IQII", hdr_buf, 0x10 + idx * 20, bh, bv, boff, bln)
    return bytes(hdr_buf) + bytes(body)


def find_plate_offset_in_veh_blob(blob_bytes: bytes) -> tuple[int, str]:
    """定位 Code[16] 车辆二进制改装块中的 8 字节 ASCII 车牌偏移与当前文本"""
    for m in re.finditer(rb"\x00\x00\x00\x00([A-Z0-9 ][A-Z0-9 ]{7})", blob_bytes[0x18:]):
        raw8 = m.group(1)
        s = raw8.decode("ascii", "ignore")
        if sum(c.isdigit() for c in s) >= 1 and sum(c.isalpha() for c in s) >= 1:
            return 0x18 + m.start(1), s
    for m in re.finditer(rb"[A-Z0-9][A-Z0-9 ]{6,7}", blob_bytes[0x18:]):
        s = m.group(0).decode("ascii", "ignore")
        if sum(c.isdigit() for c in s) >= 2 and sum(c.isalpha() for c in s) >= 2:
            off = 0x18 + m.start(0)
            raw8 = blob_bytes[off : off + 8].decode("ascii", "ignore")
            if len(raw8) == 8 and all(32 <= ord(ch) <= 90 for ch in raw8):
                return off, raw8
    return -1, ""


# ===========================================================================
# 4B. Code[03] 父子 GUID 库存树不变量校验与四账户/存款阶位引擎
# ===========================================================================
def read_menyoo_cash_cap_config() -> dict:
    """只读检测本机 VODKA mods/menyooStuff/menyooConfig.ini 中的运行时上限覆盖配置"""
    info = {
        "present": False,
        "path": str(DEFAULT_MENYOO_INI),
        "keepCustomCaps": False,
        "customCashCap": 25_000_000,
        "customSavingsCap": 0,
        "lockCash": False,
    }
    if not DEFAULT_MENYOO_INI.is_file():
        return info
    try:
        info["present"] = True
        for raw_ln in DEFAULT_MENYOO_INI.read_text(encoding="utf-8", errors="ignore").splitlines():
            ln = raw_ln.strip()
            if not ln or ln.startswith("#") or ln.startswith(";") or "=" not in ln:
                continue
            k, v = [x.strip() for x in ln.split("=", 1)]
            kl, vl = k.lower(), v.lower()
            if kl == "keep_custom_cash_caps":
                info["keepCustomCaps"] = vl in ("true", "1", "yes")
            elif kl == "lock_cash":
                info["lockCash"] = vl in ("true", "1", "yes")
            elif kl == "custom_cash_cap":
                info["customCashCap"] = max(1_000, min(SAFE_SLOT_HARD_CAP, int(v)))
            elif kl == "custom_savings_cap":
                iv = int(v)
                info["customSavingsCap"] = 0 if iv <= 0 else max(1_000, min(SAFE_SLOT_HARD_CAP, iv))
    except Exception:
        pass
    return info


def verify_code03_container_invariants(cont: dict) -> None:
    """严格核验 Code[03] 单个容器的 SoA 列等长、GUID 唯一性、父节点引用完整性与 $0xabb1e011 连续前序 DFS 树不变量"""
    it_tbl = cont["$0xfc8f2620"]
    n_it = len(it_tbl["$0xb4bfeab1"].get("$data", []))
    for col in ("$0xc5730137", "$0xbe8e255c", "$0x12ae4287", "$0xe3fead7a"):
        if len(it_tbl[col].get("$data", [])) != n_it:
            raise RuntimeError(f"Code[03] $0xfc8f2620 列 {col} 长度与 GUID 列不一致")
    if "$0x63b44f39" in it_tbl and len(it_tbl["$0x63b44f39"]) != n_it:
        raise RuntimeError("Code[03] $0xfc8f2620 装备标记列 $0x63b44f39 长度不一致")

    abb = [x & 0xFFFFFFFF for x in cont["$0xabb1e011"].get("$data", [])]
    d55 = cont["$0xd558e4da"].get("$data", [])
    guid_of: dict[int, int] = {}
    pguid_of: dict[int, int | None] = {}
    seen_guids: set[int] = set()

    for tag, st_key in CODE03_SUBTABLES:
        st = cont[st_key]
        guids = st["$0xb4bfeab1"].get("$data", [])
        pidxs = st["$0xc5730137"].get("$data", [])
        if len(guids) != len(pidxs):
            raise RuntimeError(f"Code[03] 子表 {st_key} GUID 与父索引长度不一致")
        for r, g in enumerate(guids):
            if g in seen_guids:
                raise RuntimeError(f"Code[03] 检测到重复 GUID: {g}")
            seen_guids.add(g)
            packed = (r << 4) | tag
            guid_of[packed] = g
            pidx = pidxs[r]
            if not (0 <= pidx < len(d55)):
                raise RuntimeError(f"Code[03] 子表 {st_key}[{r}] 父索引越界: {pidx}")
            pguid_of[packed] = d55[pidx]

    if len(abb) != len(guid_of) or set(abb) != set(guid_of.keys()):
        raise RuntimeError("Code[03] $0xabb1e011 节点集合与五张子表总行数不一致")

    pos_of_guid = {guid_of[p]: idx for idx, p in enumerate(abb)}
    stack: list[int] = []
    closed: set[int] = set()
    for idx, p in enumerate(abb):
        g = guid_of[p]
        pg = pguid_of[p]
        if pg is None or pg == g:
            closed.update(stack)
            stack = [g]
        else:
            if pg not in pos_of_guid or pos_of_guid[pg] >= idx:
                raise RuntimeError(f"Code[03] 节点 {g} 出现在其父节点 {pg} 之前")
            if pg in closed:
                raise RuntimeError(f"Code[03] 父节点 {pg} 的子树在 $0xabb1e011 中不连续 (idx={idx})")
            while stack and stack[-1] != pg:
                closed.add(stack.pop())
            if not stack:
                raise RuntimeError(f"Code[03] 父节点 {pg} 不在当前 DFS 祖先栈中")
            stack.append(g)


def _format_code03_hash(u32: int, sample_arr: list[int]) -> int:
    u = u32 & 0xFFFFFFFF
    if any(x < 0 for x in sample_arr) and u >= 0x80000000:
        return u - 0x100000000
    return u


def _alloc_unique_code03_guid(cont: dict) -> int:
    used: set[int] = set(cont["$0xd558e4da"].get("$data", []))
    for _, st_key in CODE03_SUBTABLES:
        used.update(cont[st_key]["$0xb4bfeab1"].get("$data", []))
    cand = 0x3656494345010001
    while cand in used or cand == 0:
        cand += 1
    return cand


def code03_remove_leaf_item_row(cont: dict, r_del: int) -> None:
    """从 $0xfc8f2620 安全移除一个无子节点的叶行（如 BANK_FROZEN），并同步重映射 $0xabb1e011"""
    it_tbl = cont["$0xfc8f2620"]
    guids = it_tbl["$0xb4bfeab1"]["$data"]
    del_guid = guids[r_del]
    d55 = cont["$0xd558e4da"].get("$data", [])

    # 确保没有任何其他节点以 del_guid 为父节点
    for tag, st_key in CODE03_SUBTABLES:
        st = cont[st_key]
        st_guids = st["$0xb4bfeab1"].get("$data", [])
        st_pidxs = st["$0xc5730137"].get("$data", [])
        for r, pidx in enumerate(st_pidxs):
            if tag == 1 and r == r_del:
                continue
            if 0 <= pidx < len(d55) and d55[pidx] == del_guid and st_guids[r] != del_guid:
                raise RuntimeError(f"拒绝删除仍包含子节点的容器行 #{r_del}")

    for col in ("$0xb4bfeab1", "$0xc5730137", "$0xbe8e255c", "$0x12ae4287", "$0xe3fead7a"):
        it_tbl[col]["$data"].pop(r_del)
    if "$0x63b44f39" in it_tbl:
        it_tbl["$0x63b44f39"].pop(r_del)

    abb_arr = cont["$0xabb1e011"]["$data"]
    uses_neg = any(x < 0 for x in abb_arr)
    target_packed = (r_del << 4) | 1
    new_abb = []
    for raw_v in abb_arr:
        u = raw_v & 0xFFFFFFFF
        if u == target_packed:
            continue
        if (u & 0xF) == 1 and (u >> 4) > r_del:
            u = (((u >> 4) - 1) << 4) | 1
        new_abb.append(u - 0x100000000 if (uses_neg and u >= 0x80000000) else u)
    cont["$0xabb1e011"]["$data"] = new_abb


def code03_insert_item_row(
    cont: dict,
    parent_guid: int,
    cat_u32: int,
    slot_u32: int,
    qty: int = 1,
    equipped: bool = False,
) -> tuple[int, int]:
    """向 $0xfc8f2620 插入新子节点，并在 $0xabb1e011 中精确挂载于父节点连续 DFS 子树末尾，返回 (rowIndex, newGuid)"""
    d55 = cont["$0xd558e4da"].setdefault("$data", [])
    if parent_guid in d55:
        pidx = d55.index(parent_guid)
    else:
        d55.append(parent_guid)
        pidx = len(d55) - 1

    it_tbl = cont["$0xfc8f2620"]
    abb_arr = cont["$0xabb1e011"].setdefault("$data", [])

    # 先构建插入前的 packed -> guid / parent_guid 映射以定位父子树末尾
    guid_of: dict[int, int] = {}
    pguid_of: dict[int, int | None] = {}
    for tag, st_key in CODE03_SUBTABLES:
        st = cont[st_key]
        st_g = st["$0xb4bfeab1"].get("$data", [])
        st_p = st["$0xc5730137"].get("$data", [])
        for r, g in enumerate(st_g):
            pk = (r << 4) | tag
            guid_of[pk] = g
            pguid_of[pk] = d55[st_p[r]] if 0 <= st_p[r] < len(d55) else None

    parent_pos = next((idx for idx, raw_v in enumerate(abb_arr) if guid_of.get(raw_v & 0xFFFFFFFF) == parent_guid), -1)
    if parent_pos < 0:
        raise RuntimeError(f"在 Code[03] $0xabb1e011 中未找到父节点 GUID {parent_guid}")

    def _has_ancestor(pk: int, target_g: int) -> bool:
        cur = pguid_of.get(pk)
        seen = set()
        while cur is not None and cur not in seen:
            if cur == target_g:
                return True
            seen.add(cur)
            # 找 cur 对应的 packed
            parent_pk = next((k for k, gv in guid_of.items() if gv == cur), None)
            if parent_pk is None:
                break
            nxt = pguid_of.get(parent_pk)
            if nxt == cur:
                break
            cur = nxt
        return False

    ins_pos = parent_pos + 1
    while ins_pos < len(abb_arr) and _has_ancestor(abb_arr[ins_pos] & 0xFFFFFFFF, parent_guid):
        ins_pos += 1

    new_guid = _alloc_unique_code03_guid(cont)
    cats_arr = it_tbl["$0xbe8e255c"].setdefault("$data", [])
    slots_arr = it_tbl["$0x12ae4287"].setdefault("$data", [])
    it_tbl["$0xb4bfeab1"].setdefault("$data", []).append(new_guid)
    it_tbl["$0xc5730137"].setdefault("$data", []).append(pidx)
    cats_arr.append(_format_code03_hash(cat_u32, cats_arr))
    slots_arr.append(_format_code03_hash(slot_u32, slots_arr))
    it_tbl["$0xe3fead7a"].setdefault("$data", []).append(int(qty))
    if "$0x63b44f39" in it_tbl:
        it_tbl["$0x63b44f39"].append(bool(equipped))

    r_new = len(it_tbl["$0xb4bfeab1"]["$data"]) - 1
    packed_new = (r_new << 4) | 1
    abb_arr.insert(ins_pos, packed_new)
    return r_new, new_guid


def code03_remove_descendants_of_guid(cont: dict, root_guid: int) -> int:
    """自底向上递归移除指定节点（如武器行 GUID）在 $0xfc8f2620 中的全部配件子节点，保持 $0xabb1e011 先序 DFS 完好"""
    removed = 0
    while True:
        d55 = cont["$0xd558e4da"].get("$data", [])
        it_tbl = cont["$0xfc8f2620"]
        guids = it_tbl["$0xb4bfeab1"].get("$data", [])
        pidxs = it_tbl["$0xc5730137"].get("$data", [])
        parent_of: dict[int, int | None] = {}
        has_child_in_any: set[int] = set()
        for r, g in enumerate(guids):
            pg = d55[pidxs[r]] if 0 <= pidxs[r] < len(d55) else None
            parent_of[g] = pg
        for _, st_key in CODE03_SUBTABLES:
            st = cont[st_key]
            for g, pidx in zip(st["$0xb4bfeab1"].get("$data", []), st["$0xc5730137"].get("$data", [])):
                if 0 <= pidx < len(d55) and d55[pidx] != g:
                    has_child_in_any.add(d55[pidx])

        def _is_descendant(g: int) -> bool:
            cur = parent_of.get(g)
            seen = set()
            while cur is not None and cur not in seen:
                if cur == root_guid:
                    return True
                seen.add(cur)
                nxt = parent_of.get(cur)
                if nxt == cur:
                    break
                cur = nxt
            return False

        leaf_del = next((r for r, g in enumerate(guids) if g != root_guid and _is_descendant(g) and g not in has_child_in_any), -1)
        if leaf_del < 0:
            break
        code03_remove_leaf_item_row(cont, leaf_del)
        removed += 1
    return removed


def code03_install_weapon_tree(cont: dict, parent_guid: int, tree_nodes: list[dict]) -> int:
    """按 story000.rpf/9db3b26141d4e80c.zmt 官方 _0x6B6CD5A2 树递归为新武器挂载全套原厂配件节点"""
    added = 0
    for nd in tree_nodes:
        item_u = int(nd["item"]) & 0xFFFFFFFF
        slot_u = int(nd["slot"]) & 0xFFFFFFFF
        if not item_u or not slot_u:
            continue
        _, child_guid = code03_insert_item_row(
            cont,
            parent_guid=parent_guid,
            cat_u32=item_u,
            slot_u32=slot_u,
            qty=int(nd.get("qty", 1) or 1),
            equipped=bool(nd.get("eq", True)),
        )
        added += 1
        if nd.get("kids"):
            added += code03_install_weapon_tree(cont, child_guid, nd["kids"])
    return added


def parse_protagonist_finances(cont: dict, cidx: int, who: str, c28_unlocks: set[int], menyoo_cfg: dict) -> dict:
    """从 Code[03] 父子 GUID 树精确解析单个主角的四大官方金融账户、当前解锁阶位上限与 BANK_FROZEN 状态"""
    d55 = cont["$0xd558e4da"].get("$data", [])
    it_tbl = cont["$0xfc8f2620"]
    guids = it_tbl["$0xb4bfeab1"].get("$data", [])
    pidxs = it_tbl["$0xc5730137"].get("$data", [])
    cats = [x & 0xFFFFFFFF for x in it_tbl["$0xbe8e255c"].get("$data", [])]
    slots = [x & 0xFFFFFFFF for x in it_tbl["$0x12ae4287"].get("$data", [])]
    qtys = [int(x) for x in it_tbl["$0xe3fead7a"].get("$data", [])]

    node_by_guid: dict[int, tuple[int, int, int, int, int | None]] = {}
    children_by_pguid: dict[int, list[int]] = {}
    for r, g in enumerate(guids):
        pg = d55[pidxs[r]] if 0 <= pidxs[r] < len(d55) else None
        node_by_guid[g] = (r, cats[r], slots[r], qtys[r], pg)
        if pg is not None and pg != g:
            children_by_pguid.setdefault(pg, []).append(r)

    # 也纳入 $0x1085013f[0] (character 根节点)
    ch_root_guids = cont["$0x1085013f"]["$0xb4bfeab1"].get("$data", [])
    char_guid = ch_root_guids[0] if ch_root_guids else None
    inv_root_guid = guids[0] if guids else None

    def _find_rows_by_cat(target_cat: int, parent_g: int | None = None) -> list[int]:
        res = []
        for r, cu in enumerate(cats):
            if cu == target_cat:
                if parent_g is None:
                    res.append(r)
                else:
                    pg = d55[pidxs[r]] if 0 <= pidxs[r] < len(d55) else None
                    if pg == parent_g:
                        res.append(r)
        return res

    def _cash_children_of(container_row: int) -> list[dict]:
        cg = guids[container_row]
        out_rows = []
        for cr in children_by_pguid.get(cg, []):
            if cats[cr] in (CASH_ITEM_U32, CASH_ALT_U32):
                su = slots[cr]
                vcap = OFFICIAL_CASH_SLOT_CAPS.get(su, 20_000)
                out_rows.append({
                    "rowIndex": cr,
                    "slotU32": su,
                    "slotHex": f"0x{su:08x}",
                    "amount": qtys[cr],
                    "vanillaCap": vcap,
                })
        return out_rows

    bank_frozen_rows = _find_rows_by_cat(BANK_FROZEN_U32)
    bank_frozen = len(bank_frozen_rows) > 0
    claimed_cash_rows: set[int] = set()

    # 1) 随身主钱包 (CURRENCY_CONTAINER_WALLET 0x7b78a969 -> 0xed7f9a66 -> 0xf8248dc6 $20,000)
    wal_rows = _find_rows_by_cat(WALLET_CONT_U32)
    wal_leafs = []
    wal_inners = []
    for wr in wal_rows:
        for ir in children_by_pguid.get(guids[wr], []):
            wal_inners.append(ir)
            for cinfo in _cash_children_of(ir):
                claimed_cash_rows.add(cinfo["rowIndex"])
                wal_leafs.append(cinfo)
    wal_amt = sum(x["amount"] for x in wal_leafs)
    wal_vcap = sum(x["vanillaCap"] for x in wal_leafs if x["vanillaCap"] > 0) or (20_000 if wal_rows else 0)

    # 2) 随身零钱袋 (POCKET_CONT 0x36961915 -> 0xf8248dc6 $20,000)
    poc_rows = _find_rows_by_cat(POCKET_CONT_U32)
    poc_leafs = []
    for pr in poc_rows:
        for cinfo in _cash_children_of(pr):
            claimed_cash_rows.add(cinfo["rowIndex"])
            poc_leafs.append(cinfo)
    poc_amt = sum(x["amount"] for x in poc_leafs)
    poc_vcap = sum(x["vanillaCap"] for x in poc_leafs if x["vanillaCap"] > 0) or (20_000 if poc_rows else 0)

    # 3) BuckMe 手机支票账户 (BANK_CHECKING 0x33d93b8c -> 5 核心阶位最高 $2,005,000)
    chk_rows = _find_rows_by_cat(BANK_CHECKING_U32)
    chk_tier_map = {t_cont: (t_idx, t_slot, t_cap, t_name) for t_idx, t_cont, t_slot, t_cap, t_name in CHECKING_TIER_CHAIN}
    chk_slots_detail = []
    chk_unlocked_core = set()
    for cr in chk_rows:
        for tr in children_by_pguid.get(guids[cr], []):
            tcat = cats[tr]
            cash_kids = _cash_children_of(tr)
            for ck in cash_kids:
                claimed_cash_rows.add(ck["rowIndex"])
            if tcat in chk_tier_map:
                t_idx, def_slot, def_cap, t_name = chk_tier_map[tcat]
                chk_unlocked_core.add(t_idx)
                chk_slots_detail.append({
                    "tier": t_idx,
                    "tierContainerRow": tr,
                    "tierContainerHex": f"0x{tcat:08x}",
                    "slotHex": f"0x{def_slot:08x}",
                    "name": t_name,
                    "amount": sum(x["amount"] for x in cash_kids),
                    "vanillaCap": def_cap,
                    "cashRows": [x["rowIndex"] for x in cash_kids],
                })
            elif tcat in CHECKING_EXTRA_CONTAINER_SLOTS or cash_kids:
                def_slot, def_cap = CHECKING_EXTRA_CONTAINER_SLOTS.get(tcat, (cash_kids[0]["slotU32"] if cash_kids else SLOTID_CURRENCY_U32, cash_kids[0]["vanillaCap"] if cash_kids else 10_000))
                chk_slots_detail.append({
                    "tier": 0,
                    "tierContainerRow": tr,
                    "tierContainerHex": f"0x{tcat:08x}",
                    "slotHex": f"0x{def_slot:08x}",
                    "name": f"支票扩展槽 (0x{tcat:08x})",
                    "amount": sum(x["amount"] for x in cash_kids),
                    "vanillaCap": def_cap,
                    "cashRows": [x["rowIndex"] for x in cash_kids],
                })
    chk_slots_detail.sort(key=lambda x: (x["tier"] if x["tier"] > 0 else 99, x["tierContainerRow"]))
    chk_amt = sum(x["amount"] for x in chk_slots_detail)
    chk_vcap = sum(x["vanillaCap"] for x in chk_slots_detail if x["vanillaCap"] > 0)
    chk_slot_cnt = max(1, len(chk_slots_detail)) if chk_rows else 0

    # 4) BuckMe 手机银行储蓄 (BANK_SAVINGS 0x3cc125de -> 5 阶累计最高 $2,000,000)
    sav_rows = _find_rows_by_cat(BANK_SAVINGS_U32)
    sav_tier_map = {t_cont: (t_idx, t_slot, t_cap, t_name) for t_idx, t_cont, t_slot, t_cap, t_name in SAVINGS_TIER_CHAIN}
    sav_slots_detail = []
    sav_unlocked_core = set()
    for sr in sav_rows:
        for tr in children_by_pguid.get(guids[sr], []):
            tcat = cats[tr]
            cash_kids = _cash_children_of(tr)
            for ck in cash_kids:
                claimed_cash_rows.add(ck["rowIndex"])
            if tcat in sav_tier_map:
                t_idx, def_slot, def_cap, t_name = sav_tier_map[tcat]
                sav_unlocked_core.add(t_idx)
                sav_slots_detail.append({
                    "tier": t_idx,
                    "tierContainerRow": tr,
                    "tierContainerHex": f"0x{tcat:08x}",
                    "slotHex": f"0x{def_slot:08x}",
                    "name": t_name,
                    "amount": sum(x["amount"] for x in cash_kids),
                    "vanillaCap": def_cap,
                    "cashRows": [x["rowIndex"] for x in cash_kids],
                })
            elif cash_kids:
                sav_slots_detail.append({
                    "tier": 0,
                    "tierContainerRow": tr,
                    "tierContainerHex": f"0x{tcat:08x}",
                    "slotHex": cash_kids[0]["slotHex"],
                    "name": f"储蓄扩展槽 (0x{tcat:08x})",
                    "amount": sum(x["amount"] for x in cash_kids),
                    "vanillaCap": max(0, cash_kids[0]["vanillaCap"]),
                    "cashRows": [x["rowIndex"] for x in cash_kids],
                })
    sav_slots_detail.sort(key=lambda x: (x["tier"] if x["tier"] > 0 else 99, x["tierContainerRow"]))
    sav_amt = sum(x["amount"] for x in sav_slots_detail)
    sav_vcap = sum(x["vanillaCap"] for x in sav_slots_detail if x["vanillaCap"] > 0)
    sav_slot_cnt = max(1, len(sav_slots_detail)) if sav_rows else 0

    # 5) 安全屋保险箱与藏匿袋 (SAFE_CONT 0xbad2e902 & ITEM_STASH_BAG 0x8c703474 + 其余未归类现金叶)
    safe_rows = _find_rows_by_cat(SAFE_CONT_U32)
    safe_slots_detail = []
    has_dynamic_vault = False
    for sfr in safe_rows:
        for ir in children_by_pguid.get(guids[sfr], []):
            icat = cats[ir]
            cash_kids = _cash_children_of(ir)
            for ck in cash_kids:
                claimed_cash_rows.add(ck["rowIndex"])
            if icat in SAFE_CONTAINER_SLOTS or cash_kids:
                def_slot, def_cap = SAFE_CONTAINER_SLOTS.get(icat, (cash_kids[0]["slotU32"] if cash_kids else 0xF8248DC6, cash_kids[0]["vanillaCap"] if cash_kids else 20_000))
                if def_cap == -1:
                    has_dynamic_vault = True
                safe_slots_detail.append({
                    "tierContainerRow": ir,
                    "tierContainerHex": f"0x{icat:08x}",
                    "slotHex": f"0x{def_slot:08x}",
                    "name": "安全屋标准保险箱格 ($20,000)" if icat == SAFE_INNER_STD_U32 else ("安全屋弹性金库扩展格" if def_cap == -1 else f"安全屋金库格 (0x{icat:08x})"),
                    "amount": sum(x["amount"] for x in cash_kids),
                    "vanillaCap": def_cap,
                    "cashRows": [x["rowIndex"] for x in cash_kids],
                })
    # 扫描任何剩余未归类的 CURRENCY_CASH 行（例如直接放在藏匿袋 STASH_BAG 中）
    for r, cu in enumerate(cats):
        if cu in (CASH_ITEM_U32, CASH_ALT_U32) and r not in claimed_cash_rows:
            claimed_cash_rows.add(r)
            su = slots[r]
            vcap = OFFICIAL_CASH_SLOT_CAPS.get(su, 20_000)
            if vcap == -1:
                has_dynamic_vault = True
            safe_slots_detail.append({
                "tierContainerRow": -1,
                "tierContainerHex": "0x8c703474",
                "slotHex": f"0x{su:08x}",
                "name": f"藏匿袋现金格 (0x{su:08x})",
                "amount": qtys[r],
                "vanillaCap": vcap,
                "cashRows": [r],
            })
    safe_amt = sum(x["amount"] for x in safe_slots_detail)
    safe_fixed_vcap = sum(x["vanillaCap"] for x in safe_slots_detail if x["vanillaCap"] > 0)
    safe_slot_cnt = max(1, len(safe_slots_detail)) if (safe_rows or safe_slots_detail) else 0

    accounts = [
        {
            "key": "wallet",
            "name": "随身主钱包",
            "sub": "紫色消费图标 · 随身折叠皮夹 (0x7b78a969 → 0xf8248dc6)",
            "initialized": bool(wal_rows),
            "amount": wal_amt,
            "vanillaCap": wal_vcap,
            "maxVanillaCap": 20_000,
            "safeHardCap": SAFE_SLOT_HARD_CAP if wal_rows else 0,
            "unlockedTiers": 1 if wal_rows else 0,
            "totalTiers": 1,
            "atCap": bool(wal_rows and wal_vcap > 0 and wal_amt >= wal_vcap),
            "overVanillaCap": bool(wal_rows and wal_vcap > 0 and wal_amt > wal_vcap),
            "frozen": False,
            "slots": [
                {
                    "name": "随身主钱包现金格",
                    "slotHex": "0xf8248dc6",
                    "amount": wal_amt,
                    "vanillaCap": wal_vcap,
                }
            ] if wal_rows else [],
        },
        {
            "key": "pocket",
            "name": "随身零钱袋",
            "sub": "右上角绿钞图标 · 便利店与街头直付零钱 (0x36961915 → 0xf8248dc6)",
            "initialized": bool(poc_rows),
            "amount": poc_amt,
            "vanillaCap": poc_vcap,
            "maxVanillaCap": 20_000,
            "safeHardCap": SAFE_SLOT_HARD_CAP if poc_rows else 0,
            "unlockedTiers": 1 if poc_rows else 0,
            "totalTiers": 1,
            "atCap": bool(poc_rows and poc_vcap > 0 and poc_amt >= poc_vcap),
            "overVanillaCap": bool(poc_rows and poc_vcap > 0 and poc_amt > poc_vcap),
            "frozen": False,
            "slots": [
                {
                    "name": "随身零钱现金格",
                    "slotHex": "0xf8248dc6",
                    "amount": poc_amt,
                    "vanillaCap": poc_vcap,
                }
            ] if poc_rows else [],
        },
        {
            "key": "checking",
            "name": "BuckMe 手机支票账户",
            "sub": "手机银行活期支票 · 购车/改车行刷卡结算 (BANK_CHECKING · 0x33d93b8c)",
            "initialized": bool(chk_rows),
            "amount": chk_amt,
            "vanillaCap": chk_vcap,
            "maxVanillaCap": 2_005_000,
            "safeHardCap": chk_slot_cnt * SAFE_SLOT_HARD_CAP,
            "unlockedTiers": len(chk_unlocked_core),
            "totalTiers": 5,
            "atCap": bool(chk_rows and chk_vcap > 0 and chk_amt >= chk_vcap),
            "overVanillaCap": bool(chk_rows and chk_vcap > 0 and chk_amt > chk_vcap),
            "frozen": bank_frozen,
            "slots": chk_slots_detail,
        },
        {
            "key": "savings",
            "name": "BuckMe 手机银行储蓄",
            "sub": "手机银行独立存款账户 · 5 阶存款额度体系 (BANK_SAVINGS · 0x3cc125de)",
            "initialized": bool(sav_rows),
            "amount": sav_amt,
            "vanillaCap": sav_vcap,
            "maxVanillaCap": 2_000_000,
            "safeHardCap": sav_slot_cnt * SAFE_SLOT_HARD_CAP,
            "unlockedTiers": len(sav_unlocked_core),
            "totalTiers": 5,
            "atCap": bool(sav_rows and sav_vcap > 0 and sav_amt >= sav_vcap),
            "overVanillaCap": bool(sav_rows and sav_vcap > 0 and sav_amt > sav_vcap),
            "frozen": bank_frozen,
            "slots": sav_slots_detail,
        },
        {
            "key": "safe",
            "name": "安全屋保险箱与藏匿袋",
            "sub": "右上角绿钱袋图标 · 安全屋床头金库与藏匿袋 (0xbad2e902 / 0x8c703474)",
            "initialized": bool(safe_rows or safe_slots_detail),
            "amount": safe_amt,
            "vanillaCap": safe_fixed_vcap or (20_000 if safe_rows else 0),
            "maxVanillaCap": max(20_000, safe_fixed_vcap),
            "hasDynamicVault": has_dynamic_vault,
            "safeHardCap": safe_slot_cnt * SAFE_SLOT_HARD_CAP,
            "unlockedTiers": len(safe_slots_detail),
            "totalTiers": max(2, len(safe_slots_detail)),
            "atCap": bool((safe_rows or safe_slots_detail) and not has_dynamic_vault and safe_fixed_vcap > 0 and safe_amt >= safe_fixed_vcap),
            "overVanillaCap": False if has_dynamic_vault else bool(safe_fixed_vcap > 0 and safe_amt > safe_fixed_vcap),
            "frozen": False,
            "slots": safe_slots_detail,
        },
    ]

    c28_bank_cnt = sum(1 for h in CODE28_BANK_UNLOCK_HASHES if h in c28_unlocks)
    total_cash = sum(a["amount"] for a in accounts)
    total_vanilla_cap = sum(a["vanillaCap"] for a in accounts if a["initialized"] and a["vanillaCap"] > 0)

    return {
        "owner": who,
        "containerIndex": cidx,
        "hasRoot": inv_root_guid is not None and char_guid is not None,
        "bankInitialized": bool(chk_rows or sav_rows),
        "bankFrozen": bank_frozen,
        "bankFrozenRowCount": len(bank_frozen_rows),
        "code28BankUnlockCount": c28_bank_cnt,
        "code28BankUnlockTotal": len(CODE28_BANK_UNLOCK_HASHES),
        "allBankTiersUnlocked": len(sav_unlocked_core) >= 5 and len(chk_unlocked_core) >= 5,
        "totalCash": total_cash,
        "totalVanillaCap": total_vanilla_cap,
        "menyooRuntime": menyoo_cfg,
        "accounts": accounts,
    }


def apply_code28_bank_unlocks(c28_root: dict) -> None:
    """在 Code[28] CUnlockManager 中写入全部 9 项 BuckMe 银行持久化解锁与 3 项改车工坊解锁哈希"""
    arr = c28_root.setdefault("$0x78807d00", [])
    existing = {str(x.get("$data", "")).lower() for x in arr if isinstance(x, dict)}
    for h in CODE28_BANK_UNLOCK_HASHES + CODE28_WORKSHOP_UNLOCK_HASHES:
        hx = f"0x{h:08x}"
        if hx not in existing:
            arr.append({"$data": hx})
            existing.add(hx)


def unfreeze_protagonist_bank_in_code03(cont: dict) -> int:
    """移除主角容器中的所有 BANK_FROZEN (0xb26ad4a1) 冻结标记行，返回移除行数"""
    it_tbl = cont["$0xfc8f2620"]
    cats = [x & 0xFFFFFFFF for x in it_tbl["$0xbe8e255c"].get("$data", [])]
    frozen_rows = [r for r, cu in enumerate(cats) if cu == BANK_FROZEN_U32]
    for r_del in reversed(frozen_rows):
        code03_remove_leaf_item_row(cont, r_del)
    return len(frozen_rows)


def unlock_protagonist_bank_tiers_in_code03(cont: dict) -> None:
    """在存档 Code[03] 中为主角持久化开通并补齐 BuckMe 支票全部 5 阶 ($2,005,000) 与手机储蓄全部 5 阶 ($2,000,000) 容器"""
    it_tbl = cont["$0xfc8f2620"]
    guids = it_tbl["$0xb4bfeab1"].get("$data", [])
    if not guids:
        raise RuntimeError("主角库存容器缺少根节点，无法挂载银行阶位")
    inv_root_guid = guids[0]

    def _ensure_bank_root(bank_cat_u32: int) -> int:
        cats_now = [x & 0xFFFFFFFF for x in it_tbl["$0xbe8e255c"].get("$data", [])]
        found_r = next((r for r, cu in enumerate(cats_now) if cu == bank_cat_u32), -1)
        if found_r >= 0:
            return it_tbl["$0xb4bfeab1"]["$data"][found_r]
        _, new_g = code03_insert_item_row(cont, inv_root_guid, bank_cat_u32, SLOTID_BANKS_U32, qty=1, equipped=False)
        return new_g

    chk_guid = _ensure_bank_root(BANK_CHECKING_U32)
    sav_guid = _ensure_bank_root(BANK_SAVINGS_U32)

    def _existing_child_cats(parent_g: int) -> set[int]:
        d55_now = cont["$0xd558e4da"].get("$data", [])
        p_arr = it_tbl["$0xc5730137"].get("$data", [])
        c_arr = it_tbl["$0xbe8e255c"].get("$data", [])
        out_s = set()
        for r, pidx in enumerate(p_arr):
            if 0 <= pidx < len(d55_now) and d55_now[pidx] == parent_g:
                out_s.add(c_arr[r] & 0xFFFFFFFF)
        return out_s

    chk_have = _existing_child_cats(chk_guid)
    for _, t_cont, _, _, _ in CHECKING_TIER_CHAIN:
        if t_cont not in chk_have:
            code03_insert_item_row(cont, chk_guid, t_cont, SLOTID_TIER_INNER_U32, qty=1, equipped=False)
            chk_have.add(t_cont)

    sav_have = _existing_child_cats(sav_guid)
    for _, t_cont, _, _, _ in SAVINGS_TIER_CHAIN:
        if t_cont not in sav_have:
            code03_insert_item_row(cont, sav_guid, t_cont, SLOTID_TIER_INNER_U32, qty=1, equipped=False)
            sav_have.add(t_cont)


def set_protagonist_account_balance_in_code03(
    cont: dict,
    acct_key: str,
    target_amount: int,
    allow_runtime_cap: bool = False,
) -> None:
    """将目标美金总额按官方叶槽容量顺序安全分配写入指定账户（自动在已解锁的空容器下创建 CURRENCY_CASH 叶行，严防 32 位溢出）"""
    if target_amount < 0:
        raise ValueError("账户金额不能为负数")

    def _scan_tree():
        d55_now = cont["$0xd558e4da"].get("$data", [])
        it_tbl = cont["$0xfc8f2620"]
        gs = it_tbl["$0xb4bfeab1"].get("$data", [])
        ps = it_tbl["$0xc5730137"].get("$data", [])
        cs = [x & 0xFFFFFFFF for x in it_tbl["$0xbe8e255c"].get("$data", [])]
        ss = [x & 0xFFFFFFFF for x in it_tbl["$0x12ae4287"].get("$data", [])]
        kids: dict[int, list[int]] = {}
        for r, g in enumerate(gs):
            pg = d55_now[ps[r]] if 0 <= ps[r] < len(d55_now) else None
            if pg is not None and pg != g:
                kids.setdefault(pg, []).append(r)
        return it_tbl, gs, cs, ss, kids

    it_tbl, gs, cs, ss, kids = _scan_tree()

    # 收集该账户下所有可用于分配现金的 (parent_container_guid, leaf_slot_u32, vanilla_cap, order_rank)
    buckets: list[tuple[int, int, int, int]] = []

    if acct_key == "wallet":
        for wr, cu in enumerate(cs):
            if cu == WALLET_CONT_U32:
                inners = [ir for ir in kids.get(gs[wr], []) if cs[ir] == WALLET_INNER_U32]
                if not inners:
                    ir_new, in_g = code03_insert_item_row(cont, gs[wr], WALLET_INNER_U32, SLOTID_TIER_INNER_U32, qty=1)
                    it_tbl, gs, cs, ss, kids = _scan_tree()
                    buckets.append((in_g, 0xF8248DC6, 20_000, 1))
                else:
                    for ir in inners:
                        buckets.append((gs[ir], 0xF8248DC6, 20_000, 1))

    elif acct_key == "pocket":
        for pr, cu in enumerate(cs):
            if cu == POCKET_CONT_U32:
                buckets.append((gs[pr], 0xF8248DC6, 20_000, 1))

    elif acct_key == "checking":
        chk_rank = {t_cont: (t_idx, t_slot, t_cap) for t_idx, t_cont, t_slot, t_cap, _ in CHECKING_TIER_CHAIN}
        for cr, cu in enumerate(cs):
            if cu == BANK_CHECKING_U32:
                for tr in kids.get(gs[cr], []):
                    tcat = cs[tr]
                    if tcat in chk_rank:
                        rk, sl, cp = chk_rank[tcat]
                        buckets.append((gs[tr], sl, cp, rk))
                    elif tcat in CHECKING_EXTRA_CONTAINER_SLOTS:
                        sl, cp = CHECKING_EXTRA_CONTAINER_SLOTS[tcat]
                        buckets.append((gs[tr], sl, cp, 50))

    elif acct_key == "savings":
        sav_rank = {t_cont: (t_idx, t_slot, t_cap) for t_idx, t_cont, t_slot, t_cap, _ in SAVINGS_TIER_CHAIN}
        for sr, cu in enumerate(cs):
            if cu == BANK_SAVINGS_U32:
                for tr in kids.get(gs[sr], []):
                    tcat = cs[tr]
                    if tcat in sav_rank:
                        rk, sl, cp = sav_rank[tcat]
                        buckets.append((gs[tr], sl, cp, rk))

    elif acct_key == "safe":
        for sfr, cu in enumerate(cs):
            if cu == SAFE_CONT_U32:
                for ir in kids.get(gs[sfr], []):
                    icat = cs[ir]
                    if icat in SAFE_CONTAINER_SLOTS:
                        sl, cp = SAFE_CONTAINER_SLOTS[icat]
                        rk = 1 if cp > 0 else 90  # 优先装入有明确固定上限的标准格，超出部分再进弹性金库格
                        buckets.append((gs[ir], sl, cp, rk))
    else:
        raise ValueError(f"未知的金融账户标识: {acct_key}")

    if not buckets:
        raise ValueError(f"当前角色尚未初始化账户 '{acct_key}'（若为银行账户，请先点击「开通并解锁 5 阶上限」）")

    buckets.sort(key=lambda x: x[3])

    # 计算单槽最大允许写入额
    slot_limits = []
    for _, _, vcap, _ in buckets:
        if allow_runtime_cap or vcap < 0:
            slot_limits.append(SAFE_SLOT_HARD_CAP)
        else:
            slot_limits.append(vcap)

    max_allowed_total = sum(slot_limits)
    if target_amount > max_allowed_total:
        if not allow_runtime_cap:
            raise ValueError(
                f"金额 ${target_amount:,} 超出当前存档已解锁原版上限 ${max_allowed_total:,}！"
                f"请先解锁全 5 阶银行上限（最高 $2,000,000）或开启运行时扩展上限模式（单槽安全上限 $25,000,000）。"
            )
        raise ValueError(f"金额 ${target_amount:,} 超出防 32 位负数溢出安全总上限 ${max_allowed_total:,}")

    remaining = int(target_amount)
    for idx, (p_guid, leaf_slot_u32, _, _) in enumerate(buckets):
        alloc = min(remaining, slot_limits[idx])
        remaining -= alloc
        # 重新扫描定位 p_guid 下的现有 CURRENCY_CASH 叶行
        it_tbl, gs, cs, ss, kids = _scan_tree()
        p_row = next((r for r, g in enumerate(gs) if g == p_guid), -1)
        cash_rows = [cr for cr in kids.get(p_guid, []) if cs[cr] in (CASH_ITEM_U32, CASH_ALT_U32)] if p_row >= 0 else []
        if cash_rows:
            it_tbl["$0xe3fead7a"]["$data"][cash_rows[0]] = alloc
            for extra_cr in cash_rows[1:]:
                it_tbl["$0xe3fead7a"]["$data"][extra_cr] = 0
        elif alloc > 0:
            code03_insert_item_row(cont, p_guid, CASH_ITEM_U32, leaf_slot_u32, qty=alloc, equipped=False)


# ===========================================================================
# 5. 全方位存档业务会话管理器 (ViceArchiveEngine)
# ===========================================================================
class ViceArchiveEngine:
    def __init__(self, exe_path: Path = DEFAULT_GAME_EXE, backup_root: Path = DEFAULT_BACKUP_ROOT):
        self.exe_path = exe_path
        self.backup_root = backup_root
        self.backup_root.mkdir(parents=True, exist_ok=True)
        self.dict = json.loads(DICT_PATH.read_text(encoding="utf-8"))
        self.weapon_trees = json.loads(WEAPON_TREES_PATH.read_text(encoding="utf-8")) if WEAPON_TREES_PATH.is_file() else {}
        self.veh_mods_meta = json.loads(VEH_MODS_PATH.read_text(encoding="utf-8")) if VEH_MODS_PATH.is_file() else {}
        self.extra_roots: list[Path] = []
        self._build_fast_indexes()

        # 当前已打开的存档缓存
        self.cur_dir: Path | None = None
        self.cur_b0: bytes = b""
        self.cur_b1: bytes = b""
        self.cur_jsav: bytes = b""
        self.cur_n_code: int = 0
        self.cur_n_script: int = 0
        self.cur_hv: list = []
        self.cur_blobs: list[bytes] = []

    def _build_fast_indexes(self):
        self.veh_by_j32 = {}
        self.veh_by_k64 = {}
        self.veh_by_lbl = {}
        for v in self.dict["vehicles"]:
            self.veh_by_j32[v["joaat"] & 0xFFFFFFFF] = v
            self.veh_by_k64[int(v["key64"], 16)] = v
            if v["label"]:
                self.veh_by_lbl[v["label"] & 0xFFFFFFFF] = v

        self.weap_by_u32 = {w["hash"] & 0xFFFFFFFF: w for w in self.dict["weapons"]}
        self.item_by_u32 = {it["hash"] & 0xFFFFFFFF: it for it in self.dict["items"]}
        self.ward_by_u32 = {}
        for wi in self.dict["wardrobe"]:
            self.ward_by_u32[wi["hash"] & 0xFFFFFFFF] = wi
            if wi.get("cat_hash"):
                self.ward_by_u32.setdefault(wi["cat_hash"] & 0xFFFFFFFF, wi)
        self.folders = {int(k): v for k, v in self.dict["folders"].items()}
        self.att_slots = {int(k): v for k, v in self.dict.get("attachment_slots", {}).items()}
        self.extra_labels = {int(k): v for k, v in self.dict["extra_labels"].items()}
        self.stats_meta = {int(k): v for k, v in self.dict["stats"].items()}
        self.outfits_meta = {int(k): v for k, v in self.dict["outfits"].items()}
        self.radios_by_s32 = {r["s32"]: r for r in self.dict["radios"]}
        self.tattoos_by_u32 = {}
        for t in self.dict.get("tattoos", []):
            if t.get("hash"):
                self.tattoos_by_u32[t["hash"] & 0xFFFFFFFF] = t
            if t.get("catHash"):
                self.tattoos_by_u32.setdefault(t["catHash"] & 0xFFFFFFFF, t)

    @staticmethod
    def _translate_veh_mod_name(nm: str) -> str:
        s = nm
        repls = [
            ("Respray Interior Swatch", "内饰主色 #"),
            ("Respray Exterior", "车身主漆"),
            ("Respray Wheel Rim Accent Type", "轮毂漆面质感"),
            ("Respray Wheel Rim", "轮毂涂装"),
            ("Trim Paint Type Metallic", "金属质感饰条漆面"),
            ("Trim Paint Color", "饰条配色"),
            ("Rim Universal", "通用定制轮毂"),
            ("Rim Muscle", "肌肉车轮毂"),
            ("Rim Sport", "运动型轮毂"),
            ("Sports", "运动款"),
            ("Brake Disc Standard", "标准通风刹车盘"),
            ("Brake Disc", "高性能刹车盘"),
            ("Brake Caliper 2-Piston", "双活塞制动卡钳"),
            ("Brake Caliper 4-Piston", "四活塞制动卡钳"),
            ("Brake Caliper", "定制制动卡钳"),
            ("Front Rear License Plate Law Enforcement Classic", "经典款前后车牌板"),
            ("Front Rear License Plate", "前后车牌板"),
            ("License Plate Mount", "标准牌照底座"),
            ("Plate Frame", "定制车牌框"),
            (" Color Pure Black", " · 纯黑"),
            (" Color Black", " · 曜石黑"),
            (" Color White", " · 珍珠白"),
            (" Type Gloss", " · 高光亮面"),
            (" Type Matte", " · 哑光磨砂"),
            (" Chassis", " 原厂底盘总成"),
            ("Tire ", "轮胎 · "),
        ]
        for k, v in repls:
            s = s.replace(k, v)
        return s

    def parse_veh_installed_mods(self, raw_v: bytes) -> list[dict]:
        """解析 Code[16] 车辆二进制块偏移 0x26 (mod_count) 与 0x2A 起始的 32 位改装件哈希数组"""
        if len(raw_v) < 0x30:
            return []
        mod_cnt = struct.unpack_from("<I", raw_v, 0x26)[0]
        if mod_cnt == 0 or mod_cnt > 260 or 0x2A + mod_cnt * 4 > len(raw_v):
            return []
        out_mods = []
        for idx in range(mod_cnt):
            boff = 0x2A + idx * 4
            mu = struct.unpack_from("<I", raw_v, boff)[0]
            if mu == 0:
                continue
            mmeta = self.veh_mods_meta.get(str(mu))
            if mmeta:
                zh_nm = self._translate_veh_mod_name(mmeta["name"])
                out_mods.append({
                    "slotIndex": idx,
                    "byteOffset": boff,
                    "hash": mu,
                    "hex": f"0x{mu:08x}",
                    "name": zh_nm,
                    "en": mmeta["en"],
                    "category": mmeta["cat"],
                })
        return out_mods

    def resolve_any_hash(self, u32: int) -> str:
        u = u32 & 0xFFFFFFFF
        if u == 0:
            return "全局 / 默认"
        if u in self.stats_meta:
            return self.stats_meta[u]["name"]
        if u in self.weap_by_u32:
            return self.weap_by_u32[u]["name"]
        if u in self.veh_by_j32:
            return self.veh_by_j32[u]["name"]
        if u in self.veh_by_lbl:
            return self.veh_by_lbl[u]["name"]
        if u in self.item_by_u32:
            return self.item_by_u32[u]["name"]
        if u in self.ward_by_u32:
            return self.ward_by_u32[u]["name"]
        if u in self.extra_labels:
            return self.extra_labels[u]
        if u == LUCIA_PED_U32 or u == joaat32_str("LUCIA"):
            return "露西亚 (Lucia)"
        if u == JASON_PED_U32 or u == joaat32_str("JASON"):
            return "杰森 (Jason)"
        return ""

    def check_game_running(self) -> str:
        try:
            p = subprocess.run(
                ["tasklist", "/FI", "IMAGENAME eq game_scarlett_master.exe", "/NH"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="ignore",
                timeout=3,
            )
            if "game_scarlett_master.exe" in (p.stdout or "").lower():
                return "running"
            return "idle"
        except Exception:
            return "unknown"

    def scan_saves(self, extra_dir: str | None = None) -> dict:
        if extra_dir:
            ep = Path(extra_dir).resolve()
            if ep.exists() and ep not in self.extra_roots:
                self.extra_roots.append(ep)

        roots = []
        if DEFAULT_SAVES_ROOT.exists():
            roots.append(DEFAULT_SAVES_ROOT)
        elif (DEFAULT_VODKA_DIR / "data").exists():
            roots.append(DEFAULT_VODKA_DIR / "data")
        for r in self.extra_roots:
            if r not in roots:
                roots.append(r)

        seen_ver_dirs = set()
        groups_map: dict[str, dict] = {}

        for root in roots:
            # 若用户直接选了包含 0 和 1 的版本目录
            candidates = []
            if (root / "0").is_file() and (root / "1").is_file():
                candidates.append(root / "0")
            else:
                candidates.extend(root.rglob("0"))

            for f0 in candidates:
                ver_dir = f0.parent.resolve()
                # 排除我们自己的外部备份目录
                if self.backup_root.resolve() in ver_dir.parents:
                    continue
                f1 = ver_dir / "1"
                if not f1.is_file() or ver_dir in seen_ver_dirs:
                    continue
                seen_ver_dirs.add(ver_dir)

                try:
                    b0 = f0.read_bytes()
                    b1 = f1.read_bytes()
                    if len(b0) < 0x190 or b0[:4] != b"ASAV" or len(b1) != 0x128:
                        continue
                    hdr_ok = struct.unpack_from("<I", b0, 0x160)[0] == compute_asav_header_checksum(b0[:0x170])
                    b1_ok = (
                        struct.unpack_from("<I", b1, 0x08)[0] == joaat_signed(b0, 0)
                        and struct.unpack_from("<I", b1, 0x0C)[0] == compute_blob1_self_checksum(b1)
                    )
                    title = b0[0x28:0x128].decode("utf-16le", "ignore").split("\x00", 1)[0].strip()
                    slot_id = b0[0x128:0x158].decode("ascii", "ignore").split("\x00", 1)[0].strip()
                    comp_pct = struct.unpack_from("<f", b0, 0x158)[0]
                    comp_pct = round(comp_pct, 1) if 0.0 <= comp_pct <= 100.0 else 0.0
                    raw_len = struct.unpack_from("<I", b0, 0x1C)[0] - 0x170
                    mtime_ms = int(f0.stat().st_mtime * 1000)
                    sha = hashlib.sha256(b0).hexdigest()
                    slot_folder = ver_dir.parent
                    account_root = slot_folder.parent if "~" in slot_folder.name else ver_dir.parent
                    gkey = str(account_root)
                    if gkey not in groups_map:
                        groups_map[gkey] = {
                            "account": account_root.name,
                            "dir": gkey,
                            "latestTime": mtime_ms,
                            "slots": [],
                        }
                    g = groups_map[gkey]
                    g["latestTime"] = max(g["latestTime"], mtime_ms)
                    slot_tag = slot_id or slot_folder.name.split("~")[0]
                    is_story = bool(raw_len >= 100000 and slot_tag.upper().startswith("SARC"))
                    is_auto = "自动保存" in title or "AUTOSAVE" in title.upper() or slot_tag.endswith("0015")
                    g["slots"].append({
                        "verDir": str(ver_dir),
                        "verName": ver_dir.name,
                        "slotFolder": slot_folder.name,
                        "slotId": slot_tag,
                        "isStory": is_story,
                        "isAuto": is_auto,
                        "title": title or "未命名存档",
                        "completionPct": comp_pct,
                        "mtime": mtime_ms,
                        "fileSize": len(b0),
                        "jsavSize": raw_len,
                        "checksumOk": bool(hdr_ok and b1_ok),
                        "hash": sha,
                    })
                except Exception:
                    continue

        groups = list(groups_map.values())
        for g in groups:
            g["slots"].sort(key=lambda s: (0 if s["isStory"] else 1, -s["mtime"]))
        groups.sort(key=lambda g: g["latestTime"], reverse=True)
        total = sum(len(g["slots"]) for g in groups)
        return {
            "groups": groups,
            "total": total,
            "game": self.check_game_running(),
            "defaultHint": str(DEFAULT_SAVES_ROOT),
        }

    def list_backups(self, current_hash: str = "") -> list[dict]:
        items = []
        if not self.backup_root.exists():
            return items
        for sub in self.backup_root.iterdir():
            if not sub.is_dir():
                continue
            f0 = sub / "0"
            f1 = sub / "1"
            if not f0.is_file() or not f1.is_file():
                continue
            try:
                b0 = f0.read_bytes()
                if len(b0) < 0x170 or b0[:4] != b"ASAV":
                    continue
                sha = hashlib.sha256(b0).hexdigest()
                title = b0[0x28:0x128].decode("utf-16le", "ignore").split("\x00", 1)[0].strip()
                slot_id = b0[0x128:0x158].decode("ascii", "ignore").split("\x00", 1)[0].strip()
                meta_file = sub / "vice_backup_meta.json"
                meta = json.loads(meta_file.read_text(encoding="utf-8")) if meta_file.is_file() else {}
                btime = meta.get("backupTime") or int(f0.stat().st_mtime * 1000)
                stime = meta.get("sourceTime") or int(f0.stat().st_mtime * 1000)
                kind = meta.get("kind") or ("原始基准备份" if "orig" in sub.name.lower() else "存档快照备份")
                note = meta.get("note", "")
                items.append({
                    "id": sub.name,
                    "dir": str(sub),
                    "slotId": slot_id or sub.name.split("_")[0],
                    "title": title or sub.name,
                    "kind": kind,
                    "note": note,
                    "time": btime,
                    "sourceTime": stime,
                    "size": len(b0),
                    "hash": sha,
                    "isCurrent": bool(current_hash and sha == current_hash),
                })
            except Exception:
                continue
        items.sort(key=lambda x: x["time"], reverse=True)
        return items

    def create_backup(self, save_ver_dir: Path, kind: str = "手动完整备份", note: str = "") -> dict:
        ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:18]
        slot_name = save_ver_dir.parent.name.split("~")[0]
        dst = self.backup_root / f"{slot_name}_{save_ver_dir.name}_{ts}"
        dst.mkdir(parents=True, exist_ok=True)
        for fn in ("0", "1", "blobs", "manifest"):
            src = save_ver_dir / fn
            if src.is_file():
                shutil.copy2(src, dst / fn)
        f0 = save_ver_dir / "0"
        now_ms = int(datetime.datetime.now().timestamp() * 1000)
        meta = {
            "backupTime": now_ms,
            "sourceTime": int(f0.stat().st_mtime * 1000) if f0.exists() else now_ms,
            "sourceDir": str(save_ver_dir),
            "kind": kind,
            "note": note,
        }
        (dst / "vice_backup_meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        return {"backupDir": str(dst), "id": dst.name}

    def restore_backup(self, backup_id: str) -> dict:
        if not self.cur_dir:
            raise RuntimeError("请先选择一个目标存档槽位后再执行还原")
        bdir = (self.backup_root / backup_id).resolve()
        if not bdir.is_dir() or self.backup_root.resolve() not in bdir.parents:
            raise ValueError("无效的备份目录")
        # 还原前先验证备份本身的密码学签名与校验和!
        cipher = NativeSaveCipher.get(self.exe_path)
        cipher.decrypt_save_dir(bdir)
        # 备份当前磁盘进度
        self.create_backup(self.cur_dir, kind="还原前自动保护备份", note=f"即将还原至 {backup_id}")
        for fn in ("0", "1", "blobs", "manifest"):
            src = bdir / fn
            if src.is_file():
                shutil.copy2(src, self.cur_dir / fn)
        return self.load_save(str(self.cur_dir))

    def get_card_base64(self, kind: str, filename: str) -> str:
        if not filename or "/" in filename or "\\" in filename or ".." in filename:
            return ""
        sub = "vehicles" if kind == "vehicle" else "weapons"
        p = DEFAULT_CARDS_DIR / sub / filename
        if not p.is_file():
            return ""
        return "data:image/png;base64," + base64.b64encode(p.read_bytes()).decode("ascii")

    def _nearest_landmark(self, x: float, y: float, z: float) -> str:
        best_name = "雷奥奈达自由探索区"
        best_d2 = 1e18
        for loc in self.dict["locations"]:
            dx = x - loc["x"]
            dy = y - loc["y"]
            d2 = dx * dx + dy * dy
            if d2 < best_d2:
                best_d2 = d2
                best_name = f"{loc['name']} ({loc['category']})"
        dist_m = int(math.sqrt(best_d2))
        return f"{best_name} · 约 {dist_m}m" if dist_m > 40 else best_name

    def load_save(self, save_ver_dir_str: str) -> dict:
        save_dir = Path(save_ver_dir_str).resolve()
        cipher = NativeSaveCipher.get(self.exe_path)
        b0, b1, jsav = cipher.decrypt_save_dir(save_dir)
        n_code, n_script, hv, blobs = parse_jsav_blocks(jsav)

        self.cur_dir = save_dir
        self.cur_b0 = b0
        self.cur_b1 = b1
        self.cur_jsav = jsav
        self.cur_n_code = n_code
        self.cur_n_script = n_script
        self.cur_hv = hv
        self.cur_blobs = blobs

        sha = hashlib.sha256(b0).hexdigest()
        title = b0[0x28:0x128].decode("utf-16le", "ignore").split("\x00", 1)[0].strip()
        slot_id = b0[0x128:0x158].decode("ascii", "ignore").split("\x00", 1)[0].strip()
        comp_pct = struct.unpack_from("<f", b0, 0x158)[0]
        comp_pct = round(float(comp_pct), 2) if 0.0 <= comp_pct <= 100.0 else 0.0
        mtime_ms = int((save_dir / "0").stat().st_mtime * 1000)

        # --- 1. Code[02]: 世界时钟、日历、四季循环与官方天气覆写 (由主程序 0x2880cb0/0x2880d50 严格证实) ---
        c2 = json.loads(blobs[2].decode("utf-8"))["$0x7a47cb05"]["$0x765fb4e3"]
        world_clock = {
            "hour": int(c2.get("$0xc8893d05", 12)),
            "minute": int(c2.get("$0xfb8c5018", 0)),
            "second": int(c2.get("$0xae65d6cb", 0)),
            "day": int(c2.get("$0xdbcb068b", 1)),
            "month": int(c2.get("$0xbb64a995", 7)),
            "year": int(c2.get("$0x9ebbbabf", 2019)),
            "paused": bool(c2.get("$0xe8471315", 0)),
            "msPerGameMin": int(c2.get("$0xa3808255", 0)),
            "seasonHash": int(c2.get("$0xd0186cd3", 0x6A4FDBC9)) & 0xFFFFFFFF,
            "weatherOverride": int(c2.get("$0xab38329c", 0)) & 0xFFFFFFFF,
            "weatherIntensity": round(float(c2.get("$0x8cccf0f3", 0.0)), 3),
        }

        # --- 2. Code[10]: 当前主角、世界坐标、生命与护甲 ---
        c10 = json.loads(blobs[10].decode("utf-8"))["$0x7a47cb05"]["$0xe528fe31"]
        active_ped_u32 = c10.get("$0x4e97df33", LUCIA_PED_U32) & 0xFFFFFFFF
        pos = c10.get("$0x0c928991", {"$x": 0.0, "$y": 0.0, "$z": 0.0})
        px, py, pz = float(pos.get("$x", 0.0)), float(pos.get("$y", 0.0)), float(pos.get("$z", 0.0))
        player_state = {
            "activeProtagonist": "lucia" if active_ped_u32 == LUCIA_PED_U32 else "jason",
            "activePedHash": active_ped_u32,
            "x": round(px, 4),
            "y": round(py, 4),
            "z": round(pz, 4),
            "landmark": self._nearest_landmark(px, py, pz),
            "health": float(c10.get("$0x0834e1d0", 180.0)),
            "armor": float(c10.get("$0x4802abf7", 100.0)),
        }

        # --- 3. Code[30] & Code[37]: 双主角 37 项 RPG 属性 + 持久化体型代谢与穿搭套装 ---
        c30_list = json.loads(blobs[30].decode("utf-8"))["$0x7a47cb05"]["$0x22a87829"]["$0xdad204f6"]
        c37_list = json.loads(blobs[37].decode("utf-8"))["$0x7a47cb05"]["$0x9653b39d"]["$0x32fe6867"]

        rpg_by_char = {}
        for idx, entry in enumerate(c30_list):
             h_str = entry.get("$0xacec22be", {}).get("$data", "")
             who = "lucia" if h_str.lower() == "0x2fe5af54" or idx == 0 else "jason"
             rpg_by_char[who] = {
                 "c30Index": idx,
                 "attrs": list(entry.get("$0x749dbb9e", {}).get("$data", [])),
                 "weightOffset": float(entry.get("$0x177caa16", 0.0)),
             }

        appear_by_char = {}
        for idx, entry in enumerate(c37_list):
            k_str = entry.get("$key", "").lower()
            who = "lucia" if k_str == "0xd058819f" else "jason"
            metab = entry.get("$0x86a96822", {})
            outfits_raw = entry.get("$0x80f2b967", [])
            saved_outfits = []
            for oidx, o in enumerate(outfits_raw):
                oh_str = o.get("$0x65121749", {}).get("$data", "0x00000000")
                oh_u32 = int(oh_str, 16) & 0xFFFFFFFF
                ometa = self.outfits_meta.get(oh_u32, {})
                pieces = o.get("$0xebacf18c", [])
                resolved_pieces = []
                for p in pieces:
                    if not isinstance(p, dict):
                        continue
                    ph_str = p.get("$0x063fa3f2", {}).get("$data", "") if isinstance(p.get("$0x063fa3f2"), dict) else ""
                    if ph_str.lower().startswith("0x"):
                        phu = int(ph_str, 16) & 0xFFFFFFFF
                        pw = self.ward_by_u32.get(phu)
                        resolved_pieces.append({
                            "slotKey": p.get("$key", ""),
                            "hash": phu,
                            "name": pw["name"] if pw else (self.extra_labels.get(phu) or ph_str),
                            "slotZh": pw["slot_zh"] if pw else "服饰部件",
                        })
                if oh_u32 == 0 and not resolved_pieces:
                    continue
                saved_outfits.append({
                    "index": oidx,
                    "hashHex": oh_str,
                    "name": ometa.get("name") or f"自定义穿搭 #{oidx + 1:02d}",
                    "pieceCount": len(resolved_pieces),
                    "pieces": resolved_pieces,
                })
            # 提取已应用的纹身记录 (扫描 $0x05d6ce7c / $0x5e8a4ee1 / $0xcabbe057)
            applied_tattoos = []
            seen_tat = set()
            for raw_hx in re.findall(r"0x[0-9a-fA-F]{8}", json.dumps([entry.get("$0x05d6ce7c", []), entry.get("$0x5e8a4ee1", []), entry.get("$0xcabbe057", [])])):
                tu = int(raw_hx, 16) & 0xFFFFFFFF
                if tu in self.tattoos_by_u32 and tu not in seen_tat:
                    seen_tat.add(tu)
                    tm = self.tattoos_by_u32[tu]
                    applied_tattoos.append({
                        "hash": tu,
                        "hex": f"0x{tu:08x}",
                        "name": tm["name"],
                        "en": tm["en"],
                        "zone": tm["zone"],
                    })
            appear_by_char[who] = {
                "c37Index": idx,
                "fat": round(float(metab.get("$0x2fd8f0da", 0.0)), 4),
                "fatSecondary": round(float(metab.get("$0xc769678b", 0.0)), 4),
                "muscle": round(float(metab.get("$0xb7389809", 0.0)), 4),
                "physiqueTone": round(float(metab.get("$0x0a320cad", 0.0)), 4),
                "energyPool": int(metab.get("$0x7f35453e", 1000)),
                "staminaPool": int(metab.get("$0x00621e80", 2000)),
                "wornSlotCount": len(entry.get("$0x05d6ce7c", [])),
                "tattoos": applied_tattoos,
                "outfits": saved_outfits,
            }

        # --- 4. Code[16] + Code[03] + Script[16]: 载具库、双主角钱包、背包弹药、武器库、衣柜单品 ---
        c16_arr = json.loads(blobs[16].decode("utf-8"))["$0x7a47cb05"]["$0x7e56d644"]["$0x74b31be3"]
        veh_blobs_map = {}
        persisted_blobs_list = []
        for vidx, v in enumerate(c16_arr):
            bid_u32 = v["$0x1b60404d"] & 0xFFFFFFFF
            bid_s32 = struct.unpack("<i", struct.pack("<I", bid_u32))[0]
            crc_u32 = v["$0x5405a4f4"] & 0xFFFFFFFF
            raw_v = bytes(x & 0xFF for x in v["$0x08ccb621"]["$data"])
            preset_u32, veh_j32 = struct.unpack_from("<II", raw_v, 0x10)
            poff, plate_str = find_plate_offset_in_veh_blob(raw_v)
            vmeta = self.veh_by_j32.get(veh_j32, {})
            inst_mods = self.parse_veh_installed_mods(raw_v)
            info = {
                "c16Index": vidx,
                "blobIdS32": bid_s32,
                "blobIdU32": bid_u32,
                "crcHex": f"0x{crc_u32:08x}",
                "presetHex": f"0x{preset_u32:08x}",
                "vehJoaat": veh_j32,
                "vehId": vmeta.get("id", f"0x{veh_j32:08x}"),
                "name": vmeta.get("name", f"未知载具 (0x{veh_j32:08x})"),
                "en": vmeta.get("en", ""),
                "labelU32": vmeta.get("label", 0),
                "card": vmeta.get("card", ""),
                "plate": plate_str.rstrip() if plate_str else "",
                "plateRaw8": plate_str,
                "hasPlate": poff >= 0,
                "byteLen": len(raw_v),
                "installedMods": inst_mods,
            }
            veh_blobs_map[bid_s32] = info
            persisted_blobs_list.append(info)

        s16 = json.loads(blobs[n_code + 16].decode("utf-8"))["$0x24d043f2"]["$0x39f9d084"]["$0x45a134ec"]
        act_list = s16.get("$0x0e889caa", [])
        active_world_uid = act_list[0]["$0xfc9de891"] if act_list else 0
        veh_coords_by_uid = {}
        for pos_ent in s16.get("$0xe2508dec", []):
            vuid = pos_ent.get("$0xfc9de891")
            vp = pos_ent.get("$0x0c928991", {})
            veh_coords_by_uid[vuid] = {
                "x": round(float(vp.get("$x", 0.0)), 2),
                "y": round(float(vp.get("$y", 0.0)), 2),
                "z": round(float(vp.get("$z", 0.0)), 2),
                "heading": round(float(pos_ent.get("$0xe8abc762", 0.0)), 3),
            }

        recent_unregistered = []
        for ridx, r in enumerate(s16.get("$0x464def97", [])):
            m64 = int(r["$0xfb5833a9"]["$data"], 16)
            bid_s32 = r["$0x044dcf59"]
            uid_s32 = r["$0xfc9de891"]
            if m64 == 0 and bid_s32 == 0:
                continue
            vmeta = self.veh_by_k64.get(m64, {})
            binfo = veh_blobs_map.get(bid_s32, {})
            if not binfo and not vmeta:
                continue
            recent_unregistered.append({
                "recentIndex": ridx,
                "uid": uid_s32,
                "blobIdS32": bid_s32,
                "name": binfo.get("name") or vmeta.get("name") or f"未登记载具 (0x{m64:016x})",
                "vehId": binfo.get("vehId") or vmeta.get("id", ""),
                "labelU32": binfo.get("labelU32") or vmeta.get("label", 0),
                "card": binfo.get("card") or vmeta.get("card", ""),
                "plate": binfo.get("plate", ""),
                "hasPlate": binfo.get("hasPlate", False),
                "installedMods": binfo.get("installedMods", []),
                "coords": veh_coords_by_uid.get(uid_s32),
            })

        c3_containers = json.loads(blobs[3].decode("utf-8"))["$0x7a47cb05"]["$0xd3f59a5e"]["$0x789bdd41"]
        c28_root = json.loads(blobs[28].decode("utf-8"))["$0x7a47cb05"]["$0x940e954d"]
        c28_unlocks = {
            int(str(x.get("$data", "0x0")), 16) & 0xFFFFFFFF
            for x in c28_root.get("$0x78807d00", [])
            if isinstance(x, dict) and str(x.get("$data", "")).lower().startswith("0x")
        }
        menyoo_cfg = read_menyoo_cash_cap_config()

        wallets = {"lucia": [], "jason": []}
        finances = {}
        inventory_items = []
        weapons_list = []
        wardrobe_list = []
        personal_vehicles = []

        for cidx, who, who_zh in ((0, "lucia", "露西亚"), (1, "jason", "杰森")):
            ch = c3_containers[cidx]
            finances[who] = parse_protagonist_finances(ch, cidx, who, c28_unlocks, menyoo_cfg)

            # 4a. 个人载具表 ($0x6ebbccb1)
            pv_tbl = ch["$0x6ebbccb1"]
            pv_slots = pv_tbl["$0xc5730137"].get("$data", [])
            for i in range(len(pv_slots)):
                folder = pv_tbl["$0x12ae4287"]["$data"][i]
                cat_u32 = pv_tbl["$0xbe8e255c"]["$data"][i] & 0xFFFFFFFF
                bid_s32 = pv_tbl["$0xd65b1f97"]["$data"][i]
                uid_s32 = pv_tbl["$0x851442d9"]["$data"][i]
                flags = pv_tbl["$0x28ce0fff"]["$data"][i]
                eq = bool(pv_tbl["$0x63b44f39"][i])
                radio_s32 = pv_tbl["$0x6a775761"]["$data"][i]
                binfo = veh_blobs_map.get(bid_s32, {})
                vmeta = self.veh_by_lbl.get(cat_u32, {})
                personal_vehicles.append({
                    "containerIndex": cidx,
                    "rowIndex": i,
                    "owner": "lucia" if folder == 576059957 else ("jason" if folder == 134948307 else who),
                    "folder": folder,
                    "folderName": self.folders.get(folder & 0xFFFFFFFF, f"车库 ({folder})"),
                    "slot": pv_slots[i],
                    "labelU32": cat_u32,
                    "blobIdS32": bid_s32,
                    "uid": uid_s32,
                    "flags": flags,
                    "isRegistered": bool(flags & 0x20),
                    "isActive": bool(eq or (flags & 0x800)),
                    "radioS32": radio_s32,
                    "radioName": self.radios_by_s32.get(radio_s32, {}).get("name", f"电台 ({radio_s32})"),
                    "name": binfo.get("name") or vmeta.get("name") or f"载具 (0x{cat_u32:08x})",
                    "vehId": binfo.get("vehId") or vmeta.get("id", ""),
                    "card": binfo.get("card") or vmeta.get("card", ""),
                    "plate": binfo.get("plate", ""),
                    "hasPlate": binfo.get("hasPlate", False),
                    "installedMods": binfo.get("installedMods", []),
                    "garageCap": 20,
                    "coords": veh_coords_by_uid.get(uid_s32),
                })

            # 预先识别挂在武器 GUID ($0xc500ddf4) 下的全部枪械配件子节点，避免混入背包列表并供武器详情直接展示
            d55_ch = ch["$0xd558e4da"].get("$data", [])
            wp_tbl = ch["$0xc500ddf4"]
            wp_guids = wp_tbl["$0xb4bfeab1"].get("$data", [])
            wp_guid_set = set(wp_guids)
            it_tbl = ch["$0xfc8f2620"]
            it_guids = it_tbl["$0xb4bfeab1"].get("$data", [])
            it_slots = it_tbl["$0xc5730137"].get("$data", [])
            it_cats = it_tbl["$0xbe8e255c"].get("$data", [])
            it_folders = it_tbl["$0x12ae4287"].get("$data", [])
            it_qtys = it_tbl["$0xe3fead7a"].get("$data", [])
            it_eqs = it_tbl.get("$0x63b44f39", [])

            it_parent_guid: dict[int, int | None] = {}
            for r_i, g_i in enumerate(it_guids):
                pidx_i = it_slots[r_i] if r_i < len(it_slots) else -1
                it_parent_guid[g_i] = d55_ch[pidx_i] if 0 <= pidx_i < len(d55_ch) else None

            def _weapon_ancestor_of(g_node: int) -> int | None:
                cur = it_parent_guid.get(g_node)
                seen = set()
                while cur is not None and cur not in seen:
                    if cur in wp_guid_set:
                        return cur
                    seen.add(cur)
                    nxt = it_parent_guid.get(cur)
                    if nxt == cur:
                        break
                    cur = nxt
                return None

            weap_attachments_by_guid: dict[int, list[dict]] = {}
            weapon_component_rows: set[int] = set()
            for r_i, g_i in enumerate(it_guids):
                wg = _weapon_ancestor_of(g_i)
                if wg is not None:
                    weapon_component_rows.add(r_i)
                    cu = it_cats[r_i] & 0xFFFFFFFF
                    fu = it_folders[r_i] & 0xFFFFFFFF
                    known_slot = self.att_slots.get(fu, "")
                    known_item = self.extra_labels.get(cu) or self.resolve_any_hash(cu)
                    cur_atts = weap_attachments_by_guid.setdefault(wg, [])
                    is_named = bool(known_item or known_slot)
                    disp_name = known_item or (f"原厂{known_slot}" if known_slot else f"原厂模块组件 #{len(cur_atts) + 1}")
                    cur_atts.append({
                        "rowIndex": r_i,
                        "hash": cu,
                        "hex": f"0x{cu:08x}",
                        "slotHex": f"0x{fu:08x}",
                        "slotName": known_slot or "枪械内部模块",
                        "name": disp_name,
                        "named": is_named,
                    })

            for i in range(len(it_cats)):
                if i in weapon_component_rows:
                    continue
                cat_u32 = it_cats[i] & 0xFFFFFFFF
                folder_u32 = it_folders[i] & 0xFFFFFFFF
                qty = int(it_qtys[i])
                eq = bool(it_eqs[i]) if i < len(it_eqs) else False
                folder_name = self.folders.get(folder_u32, f"收纳格 0x{folder_u32:08x}")

                if cat_u32 in (CASH_ITEM_U32, CASH_ALT_U32):
                    is_main = folder_u32 == 0xF8248DC6
                    vcap = OFFICIAL_CASH_SLOT_CAPS.get(folder_u32, 20_000)
                    wallets[who].append({
                        "containerIndex": cidx,
                        "rowIndex": i,
                        "isMain": is_main,
                        "folderU32": folder_u32,
                        "label": self.folders.get(folder_u32, folder_name),
                        "amount": qty,
                        "vanillaCap": vcap,
                        "safeHardCap": SAFE_SLOT_HARD_CAP,
                    })
                    continue

                imeta = self.item_by_u32.get(cat_u32)
                wmeta = self.ward_by_u32.get(cat_u32)
                known_bag_folder = folder_u32 in (0xB0117842, 0xDFB35A06, 0xD140C7B7, 0xE2F17C38, 0xD7E2D44A, 0x086F81E5)
                if imeta:
                    sc_map = imeta.get("slot_caps", {})
                    raw_sc = sc_map.get(str(folder_u32))
                    if raw_sc is not None and raw_sc > 0:
                        item_max_cap = int(raw_sc)
                    elif folder_u32 == 0xD140C7B7 and imeta["category"] in ("食品与零食", "饮品与能量", "酒类饮品"):
                        item_max_cap = max(2, qty)
                    else:
                        item_max_cap = int(imeta.get("max_cap", 10) or 10)
                    inventory_items.append({
                        "containerIndex": cidx,
                        "owner": who,
                        "ownerName": who_zh,
                        "rowIndex": i,
                        "hash": cat_u32,
                        "hex": f"0x{cat_u32:08x}",
                        "name": imeta["name"],
                        "en": imeta["en"],
                        "category": imeta["category"],
                        "desc": imeta["desc"],
                        "folderU32": folder_u32,
                        "folderName": folder_name,
                        "qty": qty,
                        "maxCap": item_max_cap,
                        "equipped": eq,
                        "editable": True,
                    })
                elif known_bag_folder or qty > 1:
                    lbl = self.extra_labels.get(cat_u32) or (wmeta["name"] if wmeta else f"物品 0x{cat_u32:08x}")
                    cat_tag = "弹药补给" if folder_u32 == 0xB0117842 else ("食品与零食" if folder_u32 == 0xD140C7B7 else "其他携带品")
                    fallback_cap = 100 if folder_u32 == 0xB0117842 else (2 if folder_u32 == 0xD140C7B7 else max(10, qty))
                    inventory_items.append({
                        "containerIndex": cidx,
                        "owner": who,
                        "ownerName": who_zh,
                        "rowIndex": i,
                        "hash": cat_u32,
                        "hex": f"0x{cat_u32:08x}",
                        "name": lbl,
                        "en": "",
                        "category": cat_tag,
                        "desc": folder_name,
                        "folderU32": folder_u32,
                        "folderName": folder_name,
                        "qty": qty,
                        "maxCap": fallback_cap,
                        "equipped": eq,
                        "editable": True,
                    })

            # 4c. 武器军械库表 ($0xc500ddf4)
            wp_tbl = ch["$0xc500ddf4"]
            wp_cats = wp_tbl["$0xbe8e255c"].get("$data", [])
            wp_folders = wp_tbl["$0x12ae4287"].get("$data", [])
            wp_wear = wp_tbl["$0x73d707b5"].get("$data", [])
            wp_wheel = wp_tbl["$0xc0251e62"].get("$data", [])
            for i in range(len(wp_cats)):
                wu32 = wp_cats[i] & 0xFFFFFFFF
                fu32 = wp_folders[i] & 0xFFFFFFFF
                wear = int(wp_wear[i]) if i < len(wp_wear) else 0
                wslot = int(wp_wheel[i]) if i < len(wp_wheel) else 4294967295
                wguid = wp_guids[i] if i < len(wp_guids) else 0
                wmeta = self.weap_by_u32.get(wu32, {})
                is_unarmed = wu32 in (1435859023, 2703273851)
                atts = weap_attachments_by_guid.get(wguid, [])
                weapons_list.append({
                    "containerIndex": cidx,
                    "owner": who,
                    "ownerName": who_zh,
                    "rowIndex": i,
                    "hash": wu32,
                    "hex": f"0x{wu32:08x}",
                    "name": wmeta.get("name") or self.extra_labels.get(wu32) or f"武器 0x{wu32:08x}",
                    "en": wmeta.get("en", ""),
                    "category": wmeta.get("category", "特殊装备与工具"),
                    "maker": wmeta.get("maker", ""),
                    "damage": wmeta.get("damage", ""),
                    "magazine": wmeta.get("magazine", ""),
                    "card": wmeta.get("card", ""),
                    "folderU32": fu32,
                    "folderName": self.folders.get(fu32, f"容器 0x{fu32:08x}"),
                    "wear": wear,
                    "wheelSlot": -1 if wslot == 4294967295 else wslot,
                    "attachments": atts,
                    "hasDefaultTree": str(wu32) in self.weapon_trees,
                    "locked": is_unarmed,
                })

            # 4d. 衣柜服饰表 ($0x9098d12e)
            wd_tbl = ch["$0x9098d12e"]
            wd_cats = wd_tbl["$0xbe8e255c"].get("$data", [])
            wd_folders = wd_tbl["$0x12ae4287"].get("$data", [])
            wd_eqs = wd_tbl.get("$0x63b44f39", [])
            for i in range(len(wd_cats)):
                cu32 = wd_cats[i] & 0xFFFFFFFF
                fu32 = wd_folders[i] & 0xFFFFFFFF
                eq = bool(wd_eqs[i]) if i < len(wd_eqs) else False
                wmeta = self.ward_by_u32.get(cu32)
                is_sys_folder = fu32 in (0x2D09B655, 0x20F5CBCB) and wmeta is None
                if is_sys_folder:
                    continue
                wardrobe_list.append({
                    "containerIndex": cidx,
                    "owner": who,
                    "ownerName": who_zh,
                    "rowIndex": i,
                    "hash": cu32,
                    "hex": f"0x{cu32:08x}",
                    "name": wmeta["name"] if wmeta else (self.extra_labels.get(cu32) or f"服饰部件 0x{cu32:08x}"),
                    "en": wmeta["en"] if wmeta else "",
                    "slot": wmeta["slot"] if wmeta else "other",
                    "slotZh": wmeta["slot_zh"] if wmeta else self.folders.get(fu32, "其他装束"),
                    "folderName": self.folders.get(fu32, f"衣柜分区 0x{fu32:08x}"),
                    "equipped": eq,
                    "editable": wmeta is not None,
                })

        # 确保钱包列表把主钱包排第一
        for who in ("lucia", "jason"):
            wallets[who].sort(key=lambda w: (0 if w["isMain"] else 1, w["rowIndex"]))

        # --- 5. Code[36]: 生涯统计与记录 (提取可读已命名统计项) ---
        c36 = json.loads(blobs[36].decode("utf-8"))["$0x7a47cb05"]["$0x0635cbd9"]
        d_metric = c36["$0x50983a95"].get("$data", [])
        d_target = c36["$0x592f1d24"].get("$data", [])
        d_scope = c36["$0xe93457ea"].get("$data", [])

        STAT_TABLES = [
            ("$0x085ee24c", "int32", "整数"),
            ("$0x0d49085d", "float", "浮点"),
            ("$0x77096582", "bool", "开关"),
            ("$0x40ee3695", "uint32", "无符号整数"),
            ("$0x97232209", "int64", "长整数"),
        ]
        stats_entries = []
        for tkey, dtype, dtype_zh in STAT_TABLES:
            stbl = c36.get(tkey, {})
            m_arr = stbl.get("$0x92f37a48", {}).get("$data", [])
            t_arr = stbl.get("$0x4d20ff5b", {}).get("$data", [])
            s_arr = stbl.get("$0x46be9d78", {}).get("$data", [])
            v_raw = stbl.get("$0x450ce2f0", {})
            v_arr = v_raw.get("$data", []) if isinstance(v_raw, dict) else (v_raw if isinstance(v_raw, list) else [])
            for r in range(min(len(m_arr), len(v_arr))):
                mi, ti, si = m_arr[r], t_arr[r], s_arr[r]
                mh = d_metric[mi] & 0xFFFFFFFF if mi < len(d_metric) else 0
                th = d_target[ti] & 0xFFFFFFFF if ti < len(d_target) else 0
                sh = d_scope[si] & 0xFFFFFFFF if si < len(d_scope) else 0
                m_meta = self.stats_meta.get(mh)
                t_name = self.resolve_any_hash(th)
                if not m_meta and not (th and t_name and t_name != "全局 / 默认"):
                    continue
                val = v_arr[r]
                # 优先收录有非零值或全局汇总指标，控制前端极速流畅展示 (上限 800 条精品命名统计)
                if val in (0, 0.0, False) and th != 0 and len(stats_entries) > 450:
                    continue
                m_label = m_meta["name"] if m_meta else f"指标 0x{mh:08x}"
                cat = m_meta["category"] if m_meta else "综合生涯记录"
                scope_label = self.resolve_any_hash(sh) or (f"作用域 #{si}" if si else "全局")
                full_label = m_label if (th == 0 or not t_name) else f"{m_label} · {t_name}"
                stats_entries.append({
                    "id": f"{tkey}:{r}",
                    "tableKey": tkey,
                    "rowIndex": r,
                    "dtype": dtype,
                    "dtypeZh": dtype_zh,
                    "category": cat,
                    "name": full_label,
                    "scope": scope_label,
                    "value": round(val, 4) if isinstance(val, float) else val,
                })
                if len(stats_entries) >= 900:
                    break
            if len(stats_entries) >= 900:
                break

        # --- 5.5 世界进度、商店目录解锁、区域通缉热度与章节任务状态 (Code[04/05/25/26/33] & Script[27]) ---
        c4_flags = json.loads(blobs[4].decode("utf-8"))["$0x7a47cb05"]["$0x6df5d2cf"]["$0xd681b464"].get("$data", [])
        c5_flags = json.loads(blobs[5].decode("utf-8"))["$0x7a47cb05"]["$0x7f587594"]["$0xd681b464"].get("$data", [])
        lucia_shop_unlocked = sum(1 for x in c4_flags if x != 0)
        jason_shop_unlocked = sum(1 for x in c5_flags if x != 0)

        c25_arr = json.loads(blobs[25].decode("utf-8"))["$0x7a47cb05"]["$0xba7a26ca"].get("$0x86ed7191", [])
        crime_active_records = sum(len(x.get("$0x9147ec30", [])) + len(x.get("$0xee18971a", [])) for x in c25_arr)

        REGION_NAMES_ZH = {
            "0xea84802d": "罪恶城大都会核心区 (Vice-Dale)",
            "0xc8273e65": "雷奥奈达礁岛群 (Leonida Keys)",
            "0x6c280b76": "大草河沼泽自然区 (Grassrivers)",
            "0xb428ba6e": "盖尔霍恩港工业湾 (Port Gellhorn)",
            "0x3fc3768f": "罪恶海滩与大洋大道 (Vice Beach)",
            "0xe00726aa": "安布罗西亚内陆镇 (Ambrosia)",
            "0x1616dfbd": "凯利郡与北郊走廊 (Kelly County)",
            "0xd7847595": "卡拉加国家山脉 (Mount Kalaga)",
        }
        c33_arr = json.loads(blobs[33].decode("utf-8"))["$0x7a47cb05"]["$0xf3b0a9d2"].get("$0x67035813", [])
        regional_heat = []
        for idx_r, r_ent in enumerate(c33_arr):
            rk = str(r_ent.get("$0x0c43340f", {}).get("$data", "")).lower()
            rval = int(r_ent.get("$0xb6929ed2", 0))
            regional_heat.append({
                "index": idx_r,
                "keyHex": rk,
                "name": REGION_NAMES_ZH.get(rk, f"雷奥奈达辖区 #{idx_r + 1} ({rk})"),
                "heatValue": rval,
            })

        s27_map: dict[int, int] = {}
        if self.cur_n_script > 27:
            try:
                s27_list = json.loads(blobs[n_code + 27].decode("utf-8"))["$0x24d043f2"]["$0x5299e475"]["$0x45a134ec"].get("$0x7ed0c5af", [])
                for se in s27_list:
                    mh = int(str(se.get("$0xea0ddfb4", {}).get("$data", "0x0")), 16) & 0xFFFFFFFF
                    s27_map[mh] = int(se.get("$0x56a4ee91", 0))
            except Exception:
                pass

        missions_progress = []
        completed_missions_cnt = 0
        for m in self.dict.get("missions", []):
            st = s27_map.get(m["idHash"] & 0xFFFFFFFF) or s27_map.get(m["scriptHash"] & 0xFFFFFFFF) or 0
            if st >= 1:
                completed_missions_cnt += 1
            missions_progress.append({
                **m,
                "state": st,  # 0=未解锁/未记录, 1=已触发/章节推进, 2=已完成归档
            })

        CHAR_ROSTER_ZH = {
            "0x072b3ff4": "杰森 · 杜瓦尔 (Jason Duval)",
            "0xd058819f": "露西亚 · 卡米诺斯 (Lucia Caminos)",
            "0x2913c629": "布莱恩 · 赫德 (Brian Heder · 礁岛房东)",
            "0x715d2c95": "唐尼 (Donnie · 佩利肯谷同伴)",
            "0x25dab739": "卡尔 · 汉普顿 (Cal Hampton)",
            "0x15546557": "德雷 · 权 (Dre'Quan Priest)",
            "0x1a9a4962": "波比 · 艾克 (Boobie Ike)",
            "0x2b393413": "劳尔 · 巴蒂斯塔 (Raul Bautista)",
        }
        c26_arr = json.loads(blobs[26].decode("utf-8"))["$0x7a47cb05"]["$0xe576e2f2"].get("$0xb75e2e50", [])
        story_roster = []
        for ce in c26_arr:
            ck = str(ce.get("$key", "")).lower()
            story_roster.append({
                "keyHex": ck,
                "name": CHAR_ROSTER_ZH.get(ck, f"剧情角色档案 ({ck})"),
                "flags": int(ce.get("$0x67d26872", 0)),
                "owner": int(ce.get("$0x8c060170", 0)),
            })

        world_progress = {
            "completionPct": comp_pct,
            "shops": {
                "luciaUnlocked": lucia_shop_unlocked,
                "luciaTotal": len(c4_flags),
                "jasonUnlocked": jason_shop_unlocked,
                "jasonTotal": len(c5_flags),
                "allUnlocked": (lucia_shop_unlocked >= len(c4_flags) and jason_shop_unlocked >= len(c5_flags)) if (c4_flags and c5_flags) else False,
            },
            "heat": {
                "crimeRecordCount": crime_active_records,
                "totalRegionalHeat": sum(x["heatValue"] for x in regional_heat),
                "regions": regional_heat,
            },
            "missions": {
                "recordedCount": completed_missions_cnt,
                "totalCatalog": len(missions_progress),
                "list": missions_progress,
            },
            "roster": story_roster,
        }

        # --- 6. 82 个底层 JSAV 数据块清单 ---
        raw_blocks_meta = []
        for idx in range(n_code + n_script):
            is_code = idx < n_code
            b_idx = idx if is_code else idx - n_code
            kind = "Code" if is_code else "Script"
            bh, bv = hv[idx]
            desc = self.dict["blocks"].get(f"{kind}:{b_idx}", f"{'引擎核心数据块' if is_code else '脚本持久化状态块'} #{b_idx:02d}")
            raw_blocks_meta.append({
                "globalIndex": idx,
                "kind": kind,
                "index": b_idx,
                "hashHex": f"0x{bh:08x}",
                "version": bv,
                "size": len(blobs[idx]),
                "desc": desc,
            })

        lucia_cash_total = finances["lucia"]["totalCash"]
        jason_cash_total = finances["jason"]["totalCash"]
        lucia_wal_acct = next((a for a in finances["lucia"]["accounts"] if a["key"] == "wallet"), None)
        jason_wal_acct = next((a for a in finances["jason"]["accounts"] if a["key"] == "wallet"), None)

        return {
            "source": str(save_dir),
            "verName": save_dir.name,
            "slotFolder": save_dir.parent.name,
            "slotId": slot_id,
            "title": title,
            "completionPct": comp_pct,
            "time": mtime_ms,
            "fileSize": len(b0),
            "jsavSize": len(jsav),
            "hash": sha,
            "game": self.check_game_running(),
            "summary": {
                "completionPct": comp_pct,
                "luciaCash": lucia_cash_total,
                "jasonCash": jason_cash_total,
                "luciaVanillaCap": finances["lucia"]["totalVanillaCap"],
                "jasonVanillaCap": finances["jason"]["totalVanillaCap"],
                "luciaBankFrozen": finances["lucia"]["bankFrozen"],
                "luciaMainWallet": lucia_wal_acct["amount"] if lucia_wal_acct else 0,
                "jasonMainWallet": jason_wal_acct["amount"] if jason_wal_acct else 0,
                "pvCount": len(personal_vehicles),
                "recentVehCount": len(recent_unregistered),
                "weaponCount": sum(1 for w in weapons_list if not w["locked"]),
                "itemCount": len(inventory_items),
                "wardrobeCount": len(wardrobe_list),
            },
            "clock": world_clock,
            "player": player_state,
            "wallets": wallets,
            "finances": finances,
            "rpg": rpg_by_char,
            "appearance": appear_by_char,
            "inventory": inventory_items,
            "weapons": weapons_list,
            "wardrobe": wardrobe_list,
            "vehicles": {
                "personal": personal_vehicles,
                "recent": recent_unregistered,
                "blobs": persisted_blobs_list,
                "activeWorldUid": active_world_uid,
                "garageCap": 20,
            },
            "worldProgress": world_progress,
            "stats": stats_entries,
            "rawBlocks": raw_blocks_meta,
            "backups": self.list_backups(sha),
        }

    def get_raw_block_json(self, global_index: int) -> dict:
        if not self.cur_blobs or not (0 <= global_index < len(self.cur_blobs)):
            raise ValueError("无效的数据块索引")
        raw_str = self.cur_blobs[global_index].decode("utf-8")
        parsed = json.loads(raw_str)
        pretty = json.dumps(parsed, ensure_ascii=False, indent=2)
        return {"globalIndex": global_index, "prettyJson": pretty, "byteLen": len(self.cur_blobs[global_index])}

    def export_plaintext_jsav(self, out_path_str: str) -> dict:
        if not self.cur_jsav:
            raise RuntimeError("请先加载一个存档")
        out_p = Path(out_path_str).resolve()
        out_p.write_bytes(self.cur_jsav)
        return {"path": str(out_p), "size": len(self.cur_jsav)}

    def import_plaintext_jsav(self, in_path_str: str) -> dict:
        if not self.cur_dir:
            raise RuntimeError("请先加载目标存档槽位")
        raw = Path(in_path_str).resolve().read_bytes()
        n_code, n_script, hv, blobs = parse_jsav_blocks(raw)
        rebuilt = rebuild_jsav_from_blobs(n_code, n_script, hv, blobs)
        self.create_backup(self.cur_dir, kind="导入明文 JSAV 前自动备份", note=Path(in_path_str).name)
        NativeSaveCipher.get(self.exe_path).encrypt_and_write_save_dir(rebuilt, self.cur_dir)
        return self.load_save(str(self.cur_dir))

    # =======================================================================
    # 6. 核心：应用全部暂存更改并自动备份 + 加密签名 + 磁盘回读核验
    # =======================================================================
    def apply_changes(self, changes: dict) -> dict:
        if not self.cur_dir or not self.cur_blobs:
            raise RuntimeError("当前未加载任何存档")
        if not changes:
            raise ValueError("没有待保存的更改")

        cipher = NativeSaveCipher.get(self.exe_path)
        mod_blobs = list(self.cur_blobs)
        dirty_blocks: dict[int, dict] = {}

        def get_block_obj(gidx: int) -> dict:
            if gidx not in dirty_blocks:
                dirty_blocks[gidx] = json.loads(mod_blobs[gidx].decode("utf-8"))
            return dirty_blocks[gidx]

        new_title: str | None = None
        deferred_bank_unfreeze: list[str] = []
        deferred_bank_unlock_tiers: list[str] = []
        deferred_account_edits: list[tuple[str, str, object]] = []
        deferred_weapon_swaps: list[tuple[int, int, int]] = []
        mutated_code03_containers: set[int] = set()

        # 第一阶段：执行所有基于原始行号的原地修改（确保行索引在树增删前 100% 精确对齐）
        for key, val in changes.items():
            parts = key.split(":")
            domain = parts[0]

            # 金融树结构化变更推迟到第二阶段统一按 GUID 树执行
            if domain == "bank_unfreeze":
                if val:
                    deferred_bank_unfreeze.append(parts[1])
                continue
            elif domain == "bank_unlock_tiers":
                if val:
                    deferred_bank_unlock_tiers.append(parts[1])
                continue
            elif domain == "account":
                deferred_account_edits.append((parts[1], parts[2], val))
                continue

            # 1) 存档显示标题
            if domain == "title":
                new_title = str(val).strip()
                if not new_title:
                    raise ValueError("存档标题不能为空")

            # 2) 单槽钱包现金 (兼容单叶槽直改，强制防 32 位负数溢出上限 <= $25,000,000): wallet:<containerIdx>:<rowIdx>
            elif domain == "wallet":
                cidx, ridx = int(parts[1]), int(parts[2])
                amt = int(val)
                if amt < 0 or amt > SAFE_SLOT_HARD_CAP:
                    raise ValueError(f"单槽现金数额超出防溢出安全范围 (0 ~ ${SAFE_SLOT_HARD_CAP:,})")
                c3 = get_block_obj(3)["$0x7a47cb05"]["$0xd3f59a5e"]["$0x789bdd41"][cidx]
                c3["$0xfc8f2620"]["$0xe3fead7a"]["$data"][ridx] = amt
                mutated_code03_containers.add(cidx)

            # 3) 玩家状态与坐标: player:<field>
            elif domain == "player":
                fld = parts[1]
                c10 = get_block_obj(10)["$0x7a47cb05"]["$0xe528fe31"]
                if fld == "activeProtagonist":
                    c10["$0x4e97df33"] = LUCIA_PED_U32 if val == "lucia" else JASON_PED_U32
                elif fld == "health":
                    c10["$0x0834e1d0"] = max(100.0, min(250.0, float(val)))
                elif fld == "armor":
                    c10["$0x4802abf7"] = max(0.0, min(150.0, float(val)))
                elif fld == "coords":
                    tx, ty, tz = float(val["x"]), float(val["y"]), float(val["z"])
                    c10["$0x0c928991"]["$x"] = tx
                    c10["$0x0c928991"]["$y"] = ty
                    c10["$0x0c928991"]["$z"] = tz
                    if val.get("bringVehicle"):
                        s16 = get_block_obj(self.cur_n_code + 16)["$0x24d043f2"]["$0x39f9d084"]["$0x45a134ec"]
                        act = s16.get("$0x0e889caa", [])
                        if act:
                            auid = act[0]["$0xfc9de891"]
                            pos_list = s16.setdefault("$0xe2508dec", [])
                            found_pos = False
                            for pe in pos_list:
                                if pe.get("$0xfc9de891") == auid:
                                    pe["$0x0c928991"] = {"$x": tx + 3.8, "$y": ty + 2.2, "$z": tz}
                                    found_pos = True
                                    break
                            if not found_pos and auid > 0:
                                pos_list.append({
                                    "$0x0c928991": {"$x": tx + 3.8, "$y": ty + 2.2, "$z": tz},
                                    "$0xe8abc762": 0.0,
                                    "$0xfc9de891": auid,
                                })

            # 4) 世界时钟、日历、四季循环与官方天气覆写: clock:<field> (严格对齐主程序 0x2880cb0/0x2880d50)
            elif domain == "clock":
                fld = parts[1]
                c2 = get_block_obj(2)["$0x7a47cb05"]["$0x765fb4e3"]
                c22 = get_block_obj(22)["$0x7a47cb05"]["$0x5399d3f4"]
                CLOCK_MAP = {
                    "hour": "$0xc8893d05",
                    "minute": "$0xfb8c5018",
                    "second": "$0xae65d6cb",
                    "day": "$0xdbcb068b",
                    "month": "$0xbb64a995",
                    "year": "$0x9ebbbabf",
                }
                if fld in CLOCK_MAP:
                    hk = CLOCK_MAP[fld]
                    c2[hk] = int(val)
                    if hk in c22:
                        c22[hk] = int(val)
                elif fld == "paused":
                    c2["$0xe8471315"] = 1 if bool(val) else 0
                elif fld == "msPerGameMin":
                    c2["$0xa3808255"] = max(0, int(val))
                elif fld in ("seasonHash", "weatherCurr"):
                    c2["$0xd0186cd3"] = int(val) & 0xFFFFFFFF
                elif fld == "weatherOverride":
                    c2["$0xab38329c"] = int(val) & 0xFFFFFFFF
                elif fld == "weatherIntensity":
                    c2["$0x8cccf0f3"] = max(0.0, min(1.0, float(val)))

            # 5) RPG 属性等级: rpg:<c30Index>:<attrIdx> 或 weightOffset (槽位 0..3 自动同步至引擎镜像槽 30..33)
            elif domain == "rpg":
                c30_idx = int(parts[1])
                sub = parts[2]
                c30_ent = get_block_obj(30)["$0x7a47cb05"]["$0x22a87829"]["$0xdad204f6"][c30_idx]
                if sub == "weightOffset":
                    c30_ent["$0x177caa16"] = float(val)
                else:
                    aidx = int(sub)
                    arr_attr = c30_ent["$0x749dbb9e"]["$data"]
                    arr_attr[aidx] = int(val)
                    if 0 <= aidx <= 3 and len(arr_attr) > aidx + 30:
                        arr_attr[aidx + 30] = int(val)

            # 6) 角色体型与代谢: metab:<c37Index>:<field>
            elif domain == "metab":
                c37_idx = int(parts[1])
                fld = parts[2]
                metab = get_block_obj(37)["$0x7a47cb05"]["$0x9653b39d"]["$0x32fe6867"][c37_idx]["$0x86a96822"]
                if fld == "fat":
                    fv = max(-1.0, min(1.0, float(val)))
                    metab["$0x2fd8f0da"] = fv
                    metab["$0xc769678b"] = fv
                elif fld == "muscle":
                    mv = max(-0.6, min(1.2, float(val)))
                    metab["$0xb7389809"] = mv
                elif fld == "physiqueTone":
                    metab["$0x0a320cad"] = float(val)
                elif fld == "energyPool":
                    metab["$0x7f35453e"] = int(val)
                elif fld == "staminaPool":
                    metab["$0x00621e80"] = int(val)

            # 7) 背包物品与弹药数量: item:<containerIdx>:<rowIdx>
            elif domain == "item":
                cidx, ridx = int(parts[1]), int(parts[2])
                qty = int(val)
                if qty < 1 or qty > 999_999:
                    raise ValueError("物品与弹药数量须在 1 ~ 999,999 之间")
                c3 = get_block_obj(3)["$0x7a47cb05"]["$0xd3f59a5e"]["$0x789bdd41"][cidx]
                c3["$0xfc8f2620"]["$0xe3fead7a"]["$data"][ridx] = qty

            # 8) 武器军械库编辑: weapon:<containerIdx>:<rowIdx> (换枪型号推迟至第二阶段同步重建原厂配件子树)
            elif domain == "weapon":
                cidx, ridx = int(parts[1]), int(parts[2])
                wp_tbl = get_block_obj(3)["$0x7a47cb05"]["$0xd3f59a5e"]["$0x789bdd41"][cidx]["$0xc500ddf4"]
                if "folderU32" in val:
                    f_arr = wp_tbl["$0x12ae4287"]["$data"]
                    f_arr[ridx] = _format_code03_hash(int(val["folderU32"]) & 0xFFFFFFFF, f_arr)
                if "wear" in val:
                    wp_tbl["$0x73d707b5"]["$data"][ridx] = max(0, min(255, int(val["wear"])))
                if "hash" in val:
                    deferred_weapon_swaps.append((cidx, ridx, int(val["hash"]) & 0xFFFFFFFF))
                mutated_code03_containers.add(cidx)

            # 9) 衣柜单品替换与穿戴: wardrobe:<containerIdx>:<rowIdx>
            elif domain == "wardrobe":
                cidx, ridx = int(parts[1]), int(parts[2])
                wd_tbl = get_block_obj(3)["$0x7a47cb05"]["$0xd3f59a5e"]["$0x789bdd41"][cidx]["$0x9098d12e"]
                if "hash" in val:
                    wd_tbl["$0xbe8e255c"]["$data"][ridx] = int(val["hash"]) & 0xFFFFFFFF
                if "equipped" in val and "$0x63b44f39" in wd_tbl:
                    wd_tbl["$0x63b44f39"][ridx] = bool(val["equipped"])

            # 10) 个人载具改装车牌编辑 (原生重算 RVA 0x007e0400 CRC!): plate:<blobIdS32>
            elif domain == "plate":
                bid_s32 = int(parts[1])
                bid_u32 = bid_s32 & 0xFFFFFFFF
                new_plate = re.sub(r"[^A-Z0-9 ]", "", str(val).upper())[:8].ljust(8, " ")
                c16_arr = get_block_obj(16)["$0x7a47cb05"]["$0x7e56d644"]["$0x74b31be3"]
                target_v = next((v for v in c16_arr if (v["$0x1b60404d"] & 0xFFFFFFFF) == bid_u32), None)
                if not target_v:
                    raise ValueError(f"未找到载具改装数据块 {bid_s32}")
                raw_arr = target_v["$0x08ccb621"]["$data"]
                raw_bytes = bytearray(x & 0xFF for x in raw_arr)
                poff, _ = find_plate_offset_in_veh_blob(bytes(raw_bytes))
                if poff < 0:
                    raise ValueError("该载具改装数据块不包含标准 8 字节车牌字段")
                raw_bytes[poff : poff + 8] = new_plate.encode("ascii")
                new_crc = cipher.compute_vehicle_blob_crc(bytes(raw_bytes))
                # 按存档原 char_array 有符号/无符号习惯写回 (-128..127 若原数组存在负数，否则 0..255)
                has_neg = any(x < 0 for x in raw_arr)
                if has_neg:
                    target_v["$0x08ccb621"]["$data"] = [b - 256 if b >= 128 else b for b in raw_bytes]
                else:
                    target_v["$0x08ccb621"]["$data"] = list(raw_bytes)
                target_v["$0x5405a4f4"] = new_crc

            # 10.5) 个人载具 0x2A 改装件槽位编辑 (原生重算 RVA 0x007e0400 CRC!): veh_mod:<blobIdS32>:<slotIndex>
            elif domain == "veh_mod":
                bid_s32 = int(parts[1])
                slot_idx = int(parts[2])
                new_mod_u32 = int(val) & 0xFFFFFFFF
                bid_u32 = bid_s32 & 0xFFFFFFFF
                c16_arr = get_block_obj(16)["$0x7a47cb05"]["$0x7e56d644"]["$0x74b31be3"]
                target_v = next((v for v in c16_arr if (v["$0x1b60404d"] & 0xFFFFFFFF) == bid_u32), None)
                if not target_v:
                    raise ValueError(f"未找到载具改装数据块 {bid_s32}")
                raw_arr = target_v["$0x08ccb621"]["$data"]
                raw_bytes = bytearray(x & 0xFF for x in raw_arr)
                mod_cnt = struct.unpack_from("<I", raw_bytes, 0x26)[0] if len(raw_bytes) >= 0x30 else 0
                boff = 0x2A + slot_idx * 4
                if not (0 <= slot_idx < mod_cnt and boff + 4 <= len(raw_bytes)):
                    raise ValueError("载具改装槽位超出有效数组范围")
                struct.pack_into("<I", raw_bytes, boff, new_mod_u32)
                target_v["$0x5405a4f4"] = cipher.compute_vehicle_blob_crc(bytes(raw_bytes))
                has_neg = any(x < 0 for x in raw_arr)
                target_v["$0x08ccb621"]["$data"] = [b - 256 if b >= 128 else b for b in raw_bytes] if has_neg else list(raw_bytes)

            # 11) 个人载具属性/激活/电台/车型编辑: pv:<containerIdx>:<rowIdx>
            elif domain == "pv":
                cidx, ridx = int(parts[1]), int(parts[2])
                pv_tbl = get_block_obj(3)["$0x7a47cb05"]["$0xd3f59a5e"]["$0x789bdd41"][cidx]["$0x6ebbccb1"]
                if "folder" in val:
                    pv_tbl["$0x12ae4287"]["$data"][ridx] = int(val["folder"])
                if "radioS32" in val:
                    pv_tbl["$0x6a775761"]["$data"][ridx] = int(val["radioS32"])
                if "flags" in val:
                    pv_tbl["$0x28ce0fff"]["$data"][ridx] = int(val["flags"])
                if val.get("setActive"):
                    target_uid = pv_tbl["$0x851442d9"]["$data"][ridx]
                    n_pv = len(pv_tbl["$0xc5730137"]["$data"])
                    for k in range(n_pv):
                        if k == ridx:
                            pv_tbl["$0x63b44f39"][k] = True
                            pv_tbl["$0x28ce0fff"]["$data"][k] = (pv_tbl["$0x28ce0fff"]["$data"][k] | 0x820)
                        else:
                            pv_tbl["$0x63b44f39"][k] = False
                            pv_tbl["$0x28ce0fff"]["$data"][k] = (pv_tbl["$0x28ce0fff"]["$data"][k] & ~0x800)
                    s16 = get_block_obj(self.cur_n_code + 16)["$0x24d043f2"]["$0x39f9d084"]["$0x45a134ec"]
                    if s16.get("$0x0e889caa"):
                        s16["$0x0e889caa"][0]["$0xfc9de891"] = target_uid
                if "newVehId" in val:
                    nvid = str(val["newVehId"])
                    nj32 = joaat32_str(nvid)
                    vmeta = self.veh_by_j32.get(nj32)
                    if not vmeta or not vmeta.get("label"):
                        raise ValueError(f"车型 {nvid} 缺少有效库存目录哈希")
                    pv_tbl["$0xbe8e255c"]["$data"][ridx] = vmeta["label"] & 0xFFFFFFFF
                    bid_s32 = pv_tbl["$0xd65b1f97"]["$data"][ridx]
                    bid_u32 = bid_s32 & 0xFFFFFFFF
                    c16_arr = get_block_obj(16)["$0x7a47cb05"]["$0x7e56d644"]["$0x74b31be3"]
                    tv = next((v for v in c16_arr if (v["$0x1b60404d"] & 0xFFFFFFFF) == bid_u32), None)
                    if tv:
                        raw_arr = tv["$0x08ccb621"]["$data"]
                        raw_bytes = bytearray(x & 0xFF for x in raw_arr)
                        struct.pack_into("<I", raw_bytes, 0x14, nj32)
                        tv["$0x5405a4f4"] = cipher.compute_vehicle_blob_crc(bytes(raw_bytes))
                        has_neg = any(x < 0 for x in raw_arr)
                        tv["$0x08ccb621"]["$data"] = [b - 256 if b >= 128 else b for b in raw_bytes] if has_neg else list(raw_bytes)

            # 12) 最近驾驶未登记车辆一键转正替换个人载具: replace_pv:<pvRowIdx>
            elif domain == "replace_pv":
                pv_idx = int(parts[1])
                rec_idx = int(val.get("recentIndex", 0))
                s16 = get_block_obj(self.cur_n_code + 16)["$0x24d043f2"]["$0x39f9d084"]["$0x45a134ec"]
                rec_list = s16.get("$0x464def97", [])
                if not (0 <= rec_idx < len(rec_list)):
                    raise ValueError("最近驾驶的未登记车辆索引无效")
                src_rec = rec_list[rec_idx]
                src_uid = src_rec["$0xfc9de891"]
                src_bid_s32 = src_rec["$0x044dcf59"]
                src_bid_u32 = src_bid_s32 & 0xFFFFFFFF
                src_m64 = int(src_rec["$0xfb5833a9"]["$data"], 16)

                c16_root = get_block_obj(16)["$0x7a47cb05"]["$0x7e56d644"]
                vehs_arr = c16_root["$0x74b31be3"]
                src_blob_ent = next((v for v in vehs_arr if (v["$0x1b60404d"] & 0xFFFFFFFF) == src_bid_u32), None)
                if not src_blob_ent:
                    raise ValueError(f"在 Code[16] 中未找到最近驾驶车辆改装块 {src_bid_s32}")

                raw_v = bytes(x & 0xFF for x in src_blob_ent["$0x08ccb621"]["$data"])
                _, veh_j32 = struct.unpack_from("<II", raw_v, 0x10)
                vmeta = self.veh_by_j32.get(veh_j32) or self.veh_by_k64.get(src_m64)
                if not vmeta or not vmeta.get("label"):
                    raise ValueError("该车型缺少 catalog label 哈希")

                pv_tbl = get_block_obj(3)["$0x7a47cb05"]["$0xd3f59a5e"]["$0x789bdd41"][0]["$0x6ebbccb1"]
                old_bid_s32 = pv_tbl["$0xd65b1f97"]["$data"][pv_idx]
                old_bid_u32 = old_bid_s32 & 0xFFFFFFFF
                old_uid = pv_tbl["$0x851442d9"]["$data"][pv_idx]
                was_active = bool(pv_tbl["$0x63b44f39"][pv_idx])

                pv_tbl["$0xbe8e255c"]["$data"][pv_idx] = vmeta["label"] & 0xFFFFFFFF
                pv_tbl["$0xd65b1f97"]["$data"][pv_idx] = src_bid_s32
                pv_tbl["$0x851442d9"]["$data"][pv_idx] = src_uid
                pv_tbl["$0x28ce0fff"]["$data"][pv_idx] |= 0x20

                c16_root["$0x74b31be3"] = [v for v in vehs_arr if (v["$0x1b60404d"] & 0xFFFFFFFF) != old_bid_u32]
                if was_active and s16.get("$0x0e889caa"):
                    s16["$0x0e889caa"][0]["$0xfc9de891"] = src_uid
                    for b_ent in s16.get("$0x7babc747", []):
                        if b_ent.get("$0xfc9de891") == old_uid:
                            b_ent["$0xfc9de891"] = src_uid
                s16["$0x464def97"] = [r for i, r in enumerate(rec_list) if i != rec_idx]
                s16["$0xe2508dec"] = [p for p in s16.get("$0xe2508dec", []) if p.get("$0xfc9de891") != old_uid]

            # 13) 生涯统计记录编辑: stat:<tableKey>:<rowIndex>
            elif domain == "stat":
                tkey, ridx = parts[1], int(parts[2])
                stbl = get_block_obj(36)["$0x7a47cb05"]["$0x0635cbd9"][tkey]
                v_container = stbl["$0x450ce2f0"]
                v_arr = v_container["$data"] if isinstance(v_container, dict) else v_container
                if tkey == "$0x77096582":
                    v_arr[ridx] = bool(val)
                elif tkey == "$0x0d49085d":
                    v_arr[ridx] = float(val)
                else:
                    v_arr[ridx] = int(val)

            # 14) 商店目录全量解锁 (Code[04] 1,624 项 + Code[05] 1,453 项 + Code[28]): unlock_shops:all
            elif domain == "unlock_shops":
                if val:
                    c4_d = get_block_obj(4)["$0x7a47cb05"]["$0x6df5d2cf"]["$0xd681b464"]["$data"]
                    for k in range(len(c4_d)):
                        if c4_d[k] == 0:
                            c4_d[k] = 14
                    c5_d = get_block_obj(5)["$0x7a47cb05"]["$0x7f587594"]["$0xd681b464"]["$data"]
                    for k in range(len(c5_d)):
                        if c5_d[k] == 0:
                            c5_d[k] = 14
                    apply_code28_bank_unlocks(get_block_obj(28)["$0x7a47cb05"]["$0x940e954d"])

            # 15) 洗清五类犯罪档案与八大辖区警方/帮派态势热度 (Code[25] + Code[33]): clear_heat:all
            elif domain == "clear_heat":
                if val:
                    c25_list = get_block_obj(25)["$0x7a47cb05"]["$0xba7a26ca"].get("$0x86ed7191", [])
                    for cent in c25_list:
                        cent["$0x9147ec30"] = []
                        cent["$0xee18971a"] = []
                    c33_list = get_block_obj(33)["$0x7a47cb05"]["$0xf3b0a9d2"].get("$0x67035813", [])
                    for rent in c33_list:
                        rent["$0xb6929ed2"] = 0

            # 16) 底层 JSAV 82 块直接 JSON 修改: raw_block:<globalIdx>
            elif domain == "raw_block":
                gidx = int(parts[1])
                parsed_custom = json.loads(str(val))
                dirty_blocks[gidx] = parsed_custom

            else:
                raise ValueError(f"未知的修改操作类型: {key}")

        # 第二阶段：按「银行解冻 → 补齐 5 阶存款/支票上限容器 → 多槽位智能分账写入」顺序执行金融树操作
        for who in deferred_bank_unfreeze:
            cidx = 0 if who == "lucia" else 1
            cont = get_block_obj(3)["$0x7a47cb05"]["$0xd3f59a5e"]["$0x789bdd41"][cidx]
            unfreeze_protagonist_bank_in_code03(cont)
            mutated_code03_containers.add(cidx)
            c28_root = get_block_obj(28)["$0x7a47cb05"]["$0x940e954d"]
            apply_code28_bank_unlocks(c28_root)

        for who in deferred_bank_unlock_tiers:
            cidx = 0 if who == "lucia" else 1
            cont = get_block_obj(3)["$0x7a47cb05"]["$0xd3f59a5e"]["$0x789bdd41"][cidx]
            unlock_protagonist_bank_tiers_in_code03(cont)
            mutated_code03_containers.add(cidx)
            c28_root = get_block_obj(28)["$0x7a47cb05"]["$0x940e954d"]
            apply_code28_bank_unlocks(c28_root)

        for who, acct_key, raw_spec in deferred_account_edits:
            cidx = 0 if who == "lucia" else 1
            cont = get_block_obj(3)["$0x7a47cb05"]["$0xd3f59a5e"]["$0x789bdd41"][cidx]
            if isinstance(raw_spec, dict):
                target_amt = int(raw_spec.get("amount", 0))
                allow_rt = bool(raw_spec.get("allowRuntimeCap", False))
            else:
                target_amt = int(raw_spec)
                allow_rt = False
            set_protagonist_account_balance_in_code03(cont, acct_key, target_amt, allow_runtime_cap=allow_rt)
            mutated_code03_containers.add(cidx)

        # 执行武器型号更换：自动剥离旧枪配件子树并按官方 9db3b26141d4e80c.zmt 递归装配新枪原厂默认配件树
        for cidx, ridx, new_wu32 in deferred_weapon_swaps:
            cont = get_block_obj(3)["$0x7a47cb05"]["$0xd3f59a5e"]["$0x789bdd41"][cidx]
            wp_tbl = cont["$0xc500ddf4"]
            wp_cats = wp_tbl["$0xbe8e255c"]["$data"]
            old_wu32 = wp_cats[ridx] & 0xFFFFFFFF
            if old_wu32 == new_wu32:
                continue
            wguid = wp_tbl["$0xb4bfeab1"]["$data"][ridx]
            code03_remove_descendants_of_guid(cont, wguid)
            wp_cats[ridx] = _format_code03_hash(new_wu32, wp_cats)
            default_tree = self.weapon_trees.get(str(new_wu32), [])
            if default_tree:
                code03_install_weapon_tree(cont, wguid, default_tree)
            disc_list = cont.setdefault("$0x62edb0ef", [])
            hx_new = f"0x{new_wu32:08x}"
            if not any(str(x.get("$data", "")).lower() == hx_new for x in disc_list if isinstance(x, dict)):
                disc_list.append({"$data": hx_new})
            mutated_code03_containers.add(cidx)

        # 铁律：凡触碰 Code[03] 的主角容器，序列化前必须 100% 通过连续前序 DFS 树与 GUID 不变量核验
        if 3 in dirty_blocks:
            c3_list = dirty_blocks[3]["$0x7a47cb05"]["$0xd3f59a5e"]["$0x789bdd41"]
            for cidx in sorted(mutated_code03_containers | {0, 1}):
                verify_code03_container_invariants(c3_list[cidx])

        # 将所有已修改的块通过 pargen_dumps 保真序列化为 UTF-8 字节; 未修改块 100% 保持原始字节流
        for gidx, bobj in dirty_blocks.items():
            mod_blobs[gidx] = pargen_dumps(bobj).encode("utf-8")

        new_jsav = rebuild_jsav_from_blobs(self.cur_n_code, self.cur_n_script, self.cur_hv, mod_blobs)

        # 写入前自动创建完整外部备份
        self.create_backup(self.cur_dir, kind="保存前自动备份", note=f"共 {len(changes)} 项修改")
        cipher.encrypt_and_write_save_dir(new_jsav, self.cur_dir, new_title=new_title)
        return self.load_save(str(self.cur_dir))


# ===========================================================================
# 7. JSON-RPC stdio 守护循环与独立无损自检
# ===========================================================================
def run_stdio_server():
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    engine = ViceArchiveEngine()
    # 预热原生密码学引擎，后续全部毫秒级响应
    init_err = ""
    try:
        NativeSaveCipher.get(engine.exe_path)
    except Exception as e:
        init_err = str(e)

    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        req_id = None
        try:
            req = json.loads(line)
            req_id = req.get("id")
            action = req.get("action")
            payload = req.get("payload")

            if action == "ping":
                res = {"ready": not bool(init_err), "initError": init_err, "game": engine.check_game_running()}
            elif action == "status":
                res = engine.check_game_running()
            elif action == "scan":
                res = engine.scan_saves(payload)
            elif action == "open":
                res = engine.load_save(payload)
            elif action == "reload":
                if not engine.cur_dir:
                    raise RuntimeError("尚未打开任何存档")
                res = engine.load_save(str(engine.cur_dir))
            elif action == "save":
                res = engine.apply_changes(payload)
            elif action == "backup":
                if not engine.cur_dir:
                    raise RuntimeError("请先加载存档")
                engine.create_backup(engine.cur_dir, kind="手动完整备份")
                cur_sha = hashlib.sha256((engine.cur_dir / "0").read_bytes()).hexdigest()
                res = engine.list_backups(cur_sha)
            elif action == "restore":
                res = engine.restore_backup(payload)
            elif action == "rawBlock":
                res = engine.get_raw_block_json(int(payload))
            elif action == "exportJsav":
                res = engine.export_plaintext_jsav(payload)
            elif action == "importJsav":
                res = engine.import_plaintext_jsav(payload)
            elif action == "card":
                res = engine.get_card_base64(payload["kind"], payload["file"])
            else:
                raise ValueError(f"不支持的引擎指令: {action}")

            resp = {"id": req_id, "ok": True, "value": res}
        except Exception as e:
            resp = {"id": req_id, "ok": False, "error": str(e), "trace": traceback.format_exc()}

        sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
        sys.stdout.flush()


def run_isolated_selftest():
    """在临时隔离目录拷贝一份真实存档副本，执行全领域读写、车牌 CRC、签名与回读自检，绝不触碰玩家原存档"""
    import tempfile

    print("=== [Selftest] 初始化 ViceArchiveEngine 与原生密码学层 ===")
    engine = ViceArchiveEngine()
    scan = engine.scan_saves()
    print(f"扫描到存档分组: {len(scan['groups'])} 组, 共 {scan['total']} 个槽位版本 | 游戏状态: {scan['game']}")
    assert scan["total"] >= 1, "未扫描到任何存档"

    latest_slot = scan["groups"][0]["slots"][0]
    src_ver_dir = Path(latest_slot["verDir"])
    print(f"选取基准存档只读拷贝测试: {src_ver_dir} ({latest_slot['title']})")

    with tempfile.TemporaryDirectory(prefix="vice_archive_test_") as tmpdir:
        tmp_root = Path(tmpdir)
        engine.backup_root = tmp_root / "isolated_backups"
        engine.backup_root.mkdir()
        test_slot_dir = tmp_root / src_ver_dir.parent.name / src_ver_dir.name
        test_slot_dir.mkdir(parents=True)
        for fn in ("0", "1", "blobs", "manifest"):
            if (src_ver_dir / fn).is_file():
                shutil.copy2(src_ver_dir / fn, test_slot_dir / fn)

        orig_hash = hashlib.sha256((test_slot_dir / "0").read_bytes()).hexdigest()
        data = engine.load_save(str(test_slot_dir))
        l_fin = data["finances"]["lucia"]
        j_fin = data["finances"]["jason"]
        print(
            f"加载成功: 露西亚总资产=${data['summary']['luciaCash']:,} (当前原版总上限=${l_fin['totalVanillaCap']:,}, 银行冻结={l_fin['bankFrozen']}), "
            f"杰森总资产=${data['summary']['jasonCash']:,} (当前原版总上限=${j_fin['totalVanillaCap']:,}), "
            f"个人载具={data['summary']['pvCount']}, 武器={data['summary']['weaponCount']}, "
            f"物品弹药={data['summary']['itemCount']}, 衣柜={data['summary']['wardrobeCount']}"
        )
        for acct in l_fin["accounts"]:
            print(
                f"  [露西亚账户] {acct['name']}: ${acct['amount']:,} / 原版上限 ${acct['vanillaCap']:,} "
                f"(阶位 {acct['unlockedTiers']}/{acct['totalTiers']}, 触顶={acct['atCap']}, 冻结={acct['frozen']})"
            )

        # 验证物品真实携带上限解析
        sample_ammo = [it for it in data["inventory"] if it["category"] == "弹药补给"][:4]
        for sa in sample_ammo:
            assert sa.get("maxCap", 0) > 0, f"弹药缺少真实上限: {sa}"
            print(f"  [弹药携带上限核验] {sa['ownerName']} · {sa['name']}: 当前 {sa['qty']} / 官方携带上限 {sa['maxCap']}")

        # 构造涵盖四账户存款上限解锁、银行解冻、多阶分账填满、四季与官方天气覆写、武器原厂配件树重建、车辆 0x2A 改装件与世界解锁的综合修改事务
        test_changes = {
            "title": data["title"] + " [ViceArchive自检]",
            "bank_unfreeze:lucia": True,
            "bank_unlock_tiers:lucia": True,
            "account:lucia:wallet": {"amount": 20_000, "allowRuntimeCap": False},
            "account:lucia:pocket": {"amount": 20_000, "allowRuntimeCap": False},
            "account:lucia:checking": {"amount": 2_005_000, "allowRuntimeCap": False},
            "account:lucia:savings": {"amount": 2_000_000, "allowRuntimeCap": False},
            "account:lucia:safe": {"amount": 20_000, "allowRuntimeCap": False},
            "account:jason:wallet": {"amount": 20_000, "allowRuntimeCap": False},
            "account:jason:pocket": {"amount": 15_000, "allowRuntimeCap": False},
            "player:health": 200.0,
            "player:armor": 150.0,
            "clock:hour": 18,
            "clock:minute": 30,
            "clock:seasonHash": 0x91F6D955,  # SUMMER
            "clock:weatherOverride": joaat32_str("SUNNY"),
            "clock:weatherIntensity": 0.65,
            "rpg:0:0": 100,
            "rpg:0:19": 100,
            "metab:1:fat": -0.55,
            "unlock_shops:all": True,
            "clear_heat:all": True,
        }
        if data["inventory"]:
            it0 = data["inventory"][0]
            test_changes[f"item:{it0['containerIndex']}:{it0['rowIndex']}"] = it0["maxCap"]
        plated_pv = next((v for v in data["vehicles"]["personal"] if v["hasPlate"]), None)
        if plated_pv:
            test_changes[f"plate:{plated_pv['blobIdS32']}"] = "VICE 666"
            if plated_pv.get("installedMods") and engine.dict.get("veh_mod_presets"):
                m0 = plated_pv["installedMods"][0]
                alt_mod = next((pm for pm in engine.dict["veh_mod_presets"] if pm["hash"] != m0["hash"]), None)
                if alt_mod:
                    test_changes[f"veh_mod:{plated_pv['blobIdS32']}:{m0['slotIndex']}"] = alt_mod["hash"]
        # 测试武器更换 + 原厂配件子树重建 + 先序 DFS 不变量
        target_weap_u32 = next((int(k) for k in engine.weapon_trees if int(k) in engine.weap_by_u32 and engine.weap_by_u32[int(k)].get("playable", True)), 0)
        swappable_wp = next((w for w in data["weapons"] if not w["locked"] and w["hash"] != target_weap_u32), None)
        if swappable_wp and target_weap_u32:
            test_changes[f"weapon:{swappable_wp['containerIndex']}:{swappable_wp['rowIndex']}"] = {"hash": target_weap_u32, "wear": 0}

        updated = engine.apply_changes(test_changes)
        up_lfin = updated["finances"]["lucia"]
        up_jfin = updated["finances"]["jason"]
        assert updated["title"].endswith("[ViceArchive自检]")
        assert up_lfin["bankFrozen"] is False, "露西亚 BANK_FROZEN 未解除!"
        assert up_lfin["code28BankUnlockCount"] == 9, f"Code[28] 银行解锁未写满 9 项: {up_lfin['code28BankUnlockCount']}"
        assert up_lfin["allBankTiersUnlocked"] is True, "露西亚 5 阶银行上限未全解锁!"
        up_sav = next(a for a in up_lfin["accounts"] if a["key"] == "savings")
        up_chk = next(a for a in up_lfin["accounts"] if a["key"] == "checking")
        up_poc = next(a for a in up_lfin["accounts"] if a["key"] == "pocket")
        assert up_sav["vanillaCap"] == 2_000_000 and up_sav["amount"] == 2_000_000, f"储蓄 5 阶金额或上限不符: {up_sav}"
        assert [s["amount"] for s in up_sav["slots"]] == [5_000, 95_000, 400_000, 500_000, 1_000_000], f"储蓄 5 阶逐槽分账不符: {up_sav['slots']}"
        assert up_chk["vanillaCap"] == 2_005_000 and up_chk["amount"] == 2_005_000, f"支票 5 阶金额或上限不符: {up_chk}"
        assert up_poc["amount"] == 20_000, f"随身零钱新建现金叶行回读不符: {up_poc}"
        assert up_jfin["totalCash"] == 35_000, f"杰森双钱包回读不符: {up_jfin['totalCash']}"
        print(
            f"银行解冻 + 5 阶存款上限解锁 + 逐槽无溢出分账回读 100% 通过: "
            f"露西亚储蓄=${up_sav['amount']:,}/${up_sav['vanillaCap']:,} (5 槽={[s['amount'] for s in up_sav['slots']]}), "
            f"支票=${up_chk['amount']:,}/${up_chk['vanillaCap']:,}, 零钱=${up_poc['amount']:,}"
        )
        assert updated["clock"]["hour"] == 18 and updated["clock"]["minute"] == 30
        assert updated["clock"]["seasonHash"] == 0x91F6D955, "四季循环哈希回读不符!"
        assert updated["clock"]["weatherOverride"] == joaat32_str("SUNNY"), "官方天气覆写回读不符!"
        assert updated["player"]["health"] == 200.0 and updated["player"]["armor"] == 150.0, "生命 200 / 护甲 150 回读不符!"
        assert updated["rpg"]["lucia"]["attrs"][0] == 100 and updated["rpg"]["lucia"]["attrs"][30] == 100, "RPG 镜像槽位 #30 未自动同步!"
        assert updated["worldProgress"]["shops"]["allUnlocked"] is True, "3,077 项商店目录未全量解锁!"
        assert updated["worldProgress"]["heat"]["totalRegionalHeat"] == 0, "八大区域通缉热度未清零!"
        print(
            f"v2.0 扩展校验全部通过: 总完成度={updated['completionPct']}%, 季节=SUMMER, 天气=SUNNY, "
            f"护甲=150, RPG镜像同步=100, 商店解锁={updated['worldProgress']['shops']['luciaUnlocked'] + updated['worldProgress']['shops']['jasonUnlocked']}/3077, 区域热度=0"
        )
        if swappable_wp and target_weap_u32:
            up_wp = next(w for w in updated["weapons"] if w["containerIndex"] == swappable_wp["containerIndex"] and w["rowIndex"] == swappable_wp["rowIndex"])
            assert up_wp["hash"] == target_weap_u32 and len(up_wp["attachments"]) >= 1, f"武器配件树重建失败: {up_wp}"
            print(f"武器更换 + 原厂默认配件子树重建 + 先序 DFS 校验通过: {up_wp['name']} (挂载组件数={len(up_wp['attachments'])})")
        if plated_pv:
            up_pv = next(v for v in updated["vehicles"]["personal"] if v["blobIdS32"] == plated_pv["blobIdS32"])
            assert up_pv["plate"] == "VICE 666", f"车牌回读不匹配: {up_pv['plate']}"
            print(f"车牌 + 0x2A 车辆改装件编辑 + 原生 RVA 0x007e0400 CRC 重算回读通过: '{up_pv['plate']}' (已解析改装件={len(up_pv['installedMods'])}项)")

        # 测试从自动备份一键还原回原始字节哈希
        assert len(updated["backups"]) >= 1
        restored = engine.restore_backup(updated["backups"][0]["id"])
        assert restored["hash"] == orig_hash, "备份还原后 SHA-256 与原始存档不一致!"
        print("备份自动创建、加密签名回读校验、一键无损还原 SHA-256 全等核验 100% 通过!")

    # 确认玩家真实存档一字节未动
    assert hashlib.sha256((src_ver_dir / "0").read_bytes()).hexdigest() == orig_hash
    print("=== [Selftest] 全部通过，玩家真实存档零触碰 ===")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--stdio", action="store_true", help="启动 JSON-RPC stdio 守护进程")
    ap.add_argument("--selftest", action="store_true", help="执行隔离副本全功能自检")
    args = ap.parse_args()
    if args.stdio:
        run_stdio_server()
    elif args.selftest:
        run_isolated_selftest()
    else:
        ap.print_help()
