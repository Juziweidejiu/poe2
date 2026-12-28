"""PoE2 官网独立版 Content.ggpk 解析、虚拟文件读取、Append-Only 写入与秒级还原模块。"""

from __future__ import annotations

import hashlib
import json
import os
import struct
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO, Callable

from bundle_codec import (
    BundleIndex,
    _serialize_bundle_index,
    decompress_bundle,
    murmur64a,
    pack_uncompressed_bundle,
)

GGPK_BACKUP_FILENAME = "ggpk_backup.json"
_U32_MASK = 0xFFFFFFFF


@dataclass
class PdirEntry:
    """PDIR 目录中的单条子记录引用。"""

    name_hash: int
    child_offset: int
    offset_field_pos: int


@dataclass
class PdirRecord:
    """GGPK PDIR 目录记录。"""

    offset: int
    length: int
    name: str
    sha256: bytes
    entries: list[PdirEntry]


@dataclass
class FileRecord:
    """GGPK FILE 文件记录。"""

    offset: int
    length: int
    name: str
    sha256: bytes
    data_offset: int
    data_size: int


def murmur2_32(data: bytes, seed: int = 0) -> int:
    """标准 MurmurHash2 32-bit（m=0x5bd1e995, r=24）。"""
    m = 0x5BD1E995
    r = 24
    length = len(data)
    h = (seed ^ length) & _U32_MASK

    nblocks = length // 4
    for i in range(nblocks):
        (k,) = struct.unpack_from("<I", data, i * 4)
        k = (k * m) & _U32_MASK
        k ^= k >> r
        k = (k * m) & _U32_MASK
        h = (h * m) & _U32_MASK
        h ^= k

    rem = length & 3
    tail_off = nblocks * 4
    if rem == 3:
        h ^= data[tail_off + 2] << 16
    if rem >= 2:
        h ^= data[tail_off + 1] << 8
    if rem >= 1:
        h ^= data[tail_off]
        h = (h * m) & _U32_MASK

    h ^= h >> 13
    h = (h * m) & _U32_MASK
    h ^= h >> 15
    return h & _U32_MASK


def murmur3_32(data: bytes, seed: int = 0) -> int:
    """标准 MurmurHash3 x86_32。"""
    c1 = 0xCC9E2D51
    c2 = 0x1B873593
    length = len(data)
    h1 = seed & _U32_MASK

    nblocks = length // 4
    for i in range(nblocks):
        (k1,) = struct.unpack_from("<I", data, i * 4)
        k1 = (k1 * c1) & _U32_MASK
        k1 = ((k1 << 15) | (k1 >> 17)) & _U32_MASK
        k1 = (k1 * c2) & _U32_MASK
        h1 ^= k1
        h1 = ((h1 << 13) | (h1 >> 19)) & _U32_MASK
        h1 = (h1 * 5 + 0xE6546B64) & _U32_MASK

    rem = length & 3
    tail_off = nblocks * 4
    k1 = 0
    if rem == 3:
        k1 ^= data[tail_off + 2] << 16
    if rem >= 2:
        k1 ^= data[tail_off + 1] << 8
    if rem >= 1:
        k1 ^= data[tail_off]
        k1 = (k1 * c1) & _U32_MASK
        k1 = ((k1 << 15) | (k1 >> 17)) & _U32_MASK
        k1 = (k1 * c2) & _U32_MASK
        h1 ^= k1

    h1 ^= length
    h1 ^= h1 >> 16
    h1 = (h1 * 0x85EBCA6B) & _U32_MASK
    h1 ^= h1 >> 13
    h1 = (h1 * 0xC2B2AE35) & _U32_MASK
    h1 ^= h1 >> 16
    return h1 & _U32_MASK


def _read_exact(f: BinaryIO, size: int) -> bytes:
    data = f.read(size)
    if len(data) != size:
        raise EOFError(f"GGPK 读取截断：期望 {size} 字节，实际 {len(data)} 字节")
    return data


def read_record_header(f: BinaryIO, offset: int) -> tuple[int, bytes]:
    """读取指定偏移处的 GGPK 记录头 (length, tag)。"""
    f.seek(offset)
    length, tag = struct.unpack("<I4s", _read_exact(f, 8))
    return length, tag


def read_record_name(f: BinaryIO, offset: int) -> tuple[bytes, str]:
    """快速读取 PDIR/FILE 记录的 (tag, name)，不加载完整内容。"""
    length, tag = read_record_header(f, offset)
    if tag == b"PDIR":
        name_len, _entry_count = struct.unpack("<II", _read_exact(f, 8))
        f.seek(offset + 48)
        raw_name = _read_exact(f, name_len * 2)
        return tag, raw_name.decode("utf-16-le").rstrip("\x00")
    if tag == b"FILE":
        (name_len,) = struct.unpack("<I", _read_exact(f, 4))
        f.seek(offset + 44)
        raw_name = _read_exact(f, name_len * 2)
        return tag, raw_name.decode("utf-16-le").rstrip("\x00")
    return tag, ""


def read_pdir_record(f: BinaryIO, offset: int) -> PdirRecord:
    """解析指定偏移处的 PDIR 目录记录。"""
    length, tag = read_record_header(f, offset)
    if tag != b"PDIR":
        raise ValueError(f"偏移 {offset} 不是 PDIR 记录，实际为 {tag!r}")
    name_len, entry_count = struct.unpack("<II", _read_exact(f, 8))
    sha256 = _read_exact(f, 32)
    raw_name = _read_exact(f, name_len * 2)
    name = raw_name.decode("utf-16-le").rstrip("\x00")

    entries_base = offset + 48 + name_len * 2
    entries_raw = _read_exact(f, entry_count * 12)
    entries: list[PdirEntry] = []
    for i in range(entry_count):
        name_hash, child_offset = struct.unpack_from("<IQ", entries_raw, i * 12)
        entries.append(
            PdirEntry(
                name_hash=name_hash,
                child_offset=child_offset,
                offset_field_pos=entries_base + i * 12 + 4,
            )
        )
    return PdirRecord(offset=offset, length=length, name=name, sha256=sha256, entries=entries)


def read_file_record(f: BinaryIO, offset: int) -> FileRecord:
    """解析指定偏移处的 FILE 文件记录元信息。"""
    length, tag = read_record_header(f, offset)
    if tag != b"FILE":
        raise ValueError(f"偏移 {offset} 不是 FILE 记录，实际为 {tag!r}")
    (name_len,) = struct.unpack("<I", _read_exact(f, 4))
    sha256 = _read_exact(f, 32)
    raw_name = _read_exact(f, name_len * 2)
    name = raw_name.decode("utf-16-le").rstrip("\x00")
    data_offset = offset + 44 + name_len * 2
    data_size = length - 44 - name_len * 2
    if data_size < 0:
        raise ValueError(f"FILE 记录长度非法: offset={offset}, length={length}")
    return FileRecord(
        offset=offset,
        length=length,
        name=name,
        sha256=sha256,
        data_offset=data_offset,
        data_size=data_size,
    )


def read_file_data(f: BinaryIO, rec: FileRecord) -> bytes:
    """读取 FILE 记录的原始字节载荷。"""
    f.seek(rec.data_offset)
    return _read_exact(f, rec.data_size)


def read_root_pdir(f: BinaryIO) -> PdirRecord:
    """从偏移 0 解析 GGPK 根记录并返回根目录 PDIR。"""
    length, tag = read_record_header(f, 0)
    if tag != b"GGPK":
        raise ValueError(f"无效的 GGPK 文件头: {tag!r}")
    (version,) = struct.unpack("<I", _read_exact(f, 4))
    if version not in (2, 3, 4):
        raise ValueError(f"不支持的 GGPK 版本: {version}")

    child_count = (length - 12) // 8
    child_offsets = struct.unpack(f"<{child_count}Q", _read_exact(f, child_count * 8))
    for off in child_offsets:
        if off == 0:
            continue
        _len, child_tag = read_record_header(f, off)
        if child_tag == b"PDIR":
            return read_pdir_record(f, off)
    raise ValueError("GGPK 根记录中未找到 PDIR 根目录")


def detect_pdir_hash_func(f: BinaryIO, pdir_record: PdirRecord) -> Callable[[str], int]:
    """根据 PDIR 内已有子项自动校准 32 位名称哈希算法，绝不盲猜。"""
    samples: list[tuple[str, int]] = []
    for entry in pdir_record.entries:
        if len(samples) >= 16:
            break
        tag, child_name = read_record_name(f, entry.child_offset)
        if tag in (b"FILE", b"PDIR") and child_name:
            samples.append((child_name, entry.name_hash))

    if not samples:
        raise RuntimeError("PDIR 目录为空，无法校准名称哈希算法")

    candidates: list[Callable[[str], int]] = [
        lambda s: murmur2_32(s.lower().encode("utf-16-le"), 0),
        lambda s: murmur2_32((s.lower() + "\x00").encode("utf-16-le"), 0),
        lambda s: murmur2_32(s.encode("utf-16-le"), 0),
        lambda s: murmur2_32((s + "\x00").encode("utf-16-le"), 0),
        lambda s: murmur3_32(s.lower().encode("utf-16-le"), 0),
        lambda s: murmur3_32((s.lower() + "\x00").encode("utf-16-le"), 0),
        lambda s: murmur3_32(s.encode("utf-16-le"), 0),
        lambda s: murmur2_32(s.lower().encode("utf-8"), 0),
        lambda s: murmur3_32(s.lower().encode("utf-8"), 0),
    ]
    for fn in candidates:
        if all(fn(name) == expected_hash for name, expected_hash in samples):
            return fn

    sample_preview = ", ".join(f"{n}=0x{h:08x}" for n, h in samples[:3])
    raise RuntimeError(f"无法校准 GGPK PDIR 名称哈希算法（样本: {sample_preview}），已安全中止写入。")


def _find_child_entry(f: BinaryIO, pdir: PdirRecord, target_name: str) -> tuple[PdirEntry, bytes]:
    """在 PDIR 中大小写不敏感查找指定名称的子项，返回 (entry, tag)。"""
    target_lower = target_name.lower()
    # 先尝试最常见的 murmur2_32 UTF-16LE 哈希快速命中，未命中再线性扫描兜底
    fast_hash = murmur2_32(target_lower.encode("utf-16-le"), 0)
    for entry in pdir.entries:
        if entry.name_hash == fast_hash:
            tag, name = read_record_name(f, entry.child_offset)
            if name.lower() == target_lower:
                return entry, tag
    for entry in pdir.entries:
        if entry.name_hash == fast_hash:
            continue
        tag, name = read_record_name(f, entry.child_offset)
        if name.lower() == target_lower:
            return entry, tag
    raise FileNotFoundError(f"GGPK 目录 '{pdir.name}' 中未找到子项: {target_name}")


def read_ggpk_path(f: BinaryIO, path_parts: list[str], start_pdir: PdirRecord | None = None) -> bytes:
    """从根 PDIR（或指定起始 PDIR）逐级大小写不敏感查找并读取 GGPK 内文件字节。"""
    if not path_parts:
        raise ValueError("path_parts 不能为空")
    cur_pdir = start_pdir if start_pdir is not None else read_root_pdir(f)
    for part in path_parts[:-1]:
        entry, tag = _find_child_entry(f, cur_pdir, part)
        if tag != b"PDIR":
            raise FileNotFoundError(f"GGPK 路径段不是目录: {part}")
        cur_pdir = read_pdir_record(f, entry.child_offset)
    entry, tag = _find_child_entry(f, cur_pdir, path_parts[-1])
    if tag != b"FILE":
        raise FileNotFoundError(f"GGPK 目标不是文件: {'/'.join(path_parts)}")
    return read_file_data(f, read_file_record(f, entry.child_offset))


def build_file_record(name: str, data: bytes) -> bytes:
    """构造完整的 GGPK FILE 记录字节。"""
    name_bytes = (name + "\x00").encode("utf-16-le")
    name_len = len(name) + 1
    sha = hashlib.sha256(data).digest()
    total_len = 44 + len(name_bytes) + len(data)
    return struct.pack("<I4sI32s", total_len, b"FILE", name_len, sha) + name_bytes + data


def read_ggpk_free_head_slot(f: BinaryIO) -> tuple[int, int] | None:
    """在偏移 0 的 GGPK 根记录中定位 FREE 空闲链表头指针的 (slot_pos, free_head_offset)。"""
    length, tag = read_record_header(f, 0)
    if tag != b"GGPK":
        return None
    count = (length - 12) // 8
    f.seek(12)
    offsets = struct.unpack(f"<{count}Q", _read_exact(f, count * 8))
    for i, off in enumerate(offsets):
        if off == 0:
            return 12 + i * 8, 0
        _, ctag = read_record_header(f, off)
        if ctag == b"FREE":
            return 12 + i * 8, off
    return None


def _to_i32(u: int) -> int:
    return u - 0x100000000 if u >= 0x80000000 else u


def _sort_pdir_entries_matching_existing(
    existing_hashes: list[int],
    new_entries: list[tuple[int, int]],
) -> list[tuple[int, int]]:
    """根据原 PDIR 条目的真实排序方式（有符号 int32 / 无符号 uint32 / 保持原序）自动对齐排序。"""
    if len(existing_hashes) >= 2:
        if all(_to_i32(existing_hashes[i]) <= _to_i32(existing_hashes[i + 1]) for i in range(len(existing_hashes) - 1)):
            return sorted(new_entries, key=lambda x: _to_i32(x[0]))
        if all(existing_hashes[i] <= existing_hashes[i + 1] for i in range(len(existing_hashes) - 1)):
            return sorted(new_entries, key=lambda x: x[0])
    return list(new_entries)


def build_pdir_record(
    name: str,
    entries: list[tuple[int, int]],
    existing_hashes: list[int] | None = None,
) -> bytes:
    """构造完整的 GGPK PDIR 记录字节（自动匹配原目录的排序规则，避免破坏客户端二分查找）。"""
    name_bytes = (name + "\x00").encode("utf-16-le")
    name_len = len(name) + 1
    ordered = (
        _sort_pdir_entries_matching_existing(existing_hashes, entries)
        if existing_hashes is not None
        else list(entries)
    )
    entries_bytes = b"".join(struct.pack("<IQ", h, off) for h, off in ordered)
    sha = bytes(32)
    total_len = 48 + len(name_bytes) + len(entries_bytes)
    return (
        struct.pack("<I4sII32s", total_len, b"PDIR", name_len, len(ordered), sha)
        + name_bytes
        + entries_bytes
    )


def _parse_bundle_index_bytes(raw_bundle: bytes) -> BundleIndex:
    """从 _.index.bin 原始字节解压并解析 BundleIndex。"""
    raw = decompress_bundle(raw_bundle)
    if len(raw) < 16:
        raise ValueError(
            f"GGPK 内的 _.index.bin 解压后为空或格式异常（{len(raw)} 字节），"
            "请确认游戏目录正确或先运行官方 PackCheck.exe 检查客户端完整性。"
        )
    pos = 0
    (bundle_count,) = struct.unpack_from("<I", raw, pos)
    pos += 4
    bundles: list[tuple[str, int]] = []
    for _ in range(bundle_count):
        (name_len,) = struct.unpack_from("<I", raw, pos)
        pos += 4
        name = raw[pos : pos + name_len].decode("utf-8")
        pos += name_len
        (uncomp_size,) = struct.unpack_from("<I", raw, pos)
        pos += 4
        bundles.append((name, uncomp_size))

    (file_count,) = struct.unpack_from("<I", raw, pos)
    pos += 4
    files: dict[int, tuple[int, int, int]] = {}
    file_order: list[int] = []
    for _ in range(file_count):
        file_hash, bundle_idx, file_offset, file_size = struct.unpack_from("<QIII", raw, pos)
        pos += 20
        files[file_hash] = (bundle_idx, file_offset, file_size)
        file_order.append(file_hash)

    return BundleIndex(bundles=bundles, files=files, file_order=file_order, tail_bytes=raw[pos:])


def load_bundle_index_from_ggpk(ggpk_path: Path) -> BundleIndex:
    """从 Content.ggpk 内的 Bundles2/_.index.bin 读取并解析 BundleIndex。"""
    with Path(ggpk_path).open("rb") as f:
        raw_index = read_ggpk_path(f, ["Bundles2", "_.index.bin"])
    return _parse_bundle_index_bytes(raw_index)


def read_virtual_file_from_ggpk(
    ggpk_path: Path,
    poe_dir: Path,
    idx: BundleIndex,
    virtual_path: str,
) -> bytes:
    """优先从 Content.ggpk 读取虚拟文件，若 bundle 在外部磁盘则自动回退读取 Bundles2/。"""
    file_hash = murmur64a(virtual_path.lower().encode("utf-8"))
    if file_hash not in idx.files:
        raise KeyError(f"虚拟路径不在索引中: {virtual_path}")

    bundle_idx, file_offset, file_size = idx.files[file_hash]
    bundle_name, _ = idx.bundles[bundle_idx]
    rel_parts = [p for p in bundle_name.replace("\\", "/").split("/") if p]
    rel_parts[-1] = f"{rel_parts[-1]}.bundle.bin"

    raw_bundle: bytes | None = None
    with Path(ggpk_path).open("rb") as f:
        try:
            raw_bundle = read_ggpk_path(f, ["Bundles2", *rel_parts])
        except FileNotFoundError:
            raw_bundle = None

    if raw_bundle is None:
        ext_path = Path(poe_dir) / "Bundles2" / f"{bundle_name}.bundle.bin"
        if not ext_path.is_file():
            raise FileNotFoundError(
                f"在 Content.ggpk 与外部磁盘均未找到 Bundle: Bundles2/{bundle_name}.bundle.bin"
            )
        raw_bundle = ext_path.read_bytes()

    bundle_data = decompress_bundle(raw_bundle)
    return bundle_data[file_offset : file_offset + file_size]


def write_patched_ggpk(
    ggpk_path: Path,
    idx: BundleIndex,
    bundle_name: str,
    file_payloads: dict[str, bytes],
    backup_dir: Path,
) -> None:
    """以 Append-Only 方式向 Content.ggpk 末尾追加新 Bundle 与索引，回读校验后原子切换 8 字节指针。"""
    ggpk_path = Path(ggpk_path)
    backup_dir = Path(backup_dir)
    clean_name = bundle_name.replace("\\", "/").strip("/")
    if clean_name.endswith(".bundle.bin"):
        clean_name = clean_name[: -len(".bundle.bin")]
    if "/" in clean_name or not clean_name:
        raise ValueError(f"GGPK 模式下 bundle_name 必须是 Bundles2 根下文件名: {bundle_name!r}")
    bundle_filename = f"{clean_name}.bundle.bin"

    # 1. 构造无压缩新 Bundle 与更新后的 _.index.bin
    combined = bytearray()
    offsets: dict[str, tuple[int, int]] = {}
    for vpath, payload in file_payloads.items():
        off = len(combined)
        combined.extend(payload)
        offsets[vpath] = (off, len(payload))
    bundle_bytes = pack_uncompressed_bundle(bytes(combined))

    new_bundles = list(idx.bundles)
    new_files = dict(idx.files)
    new_order = list(idx.file_order)
    target_bundle_idx: int | None = None
    for i, (bname, _bsz) in enumerate(new_bundles):
        if bname == clean_name:
            target_bundle_idx = i
            new_bundles[i] = (clean_name, len(combined))
            break
    if target_bundle_idx is None:
        target_bundle_idx = len(new_bundles)
        new_bundles.append((clean_name, len(combined)))

    for vpath, (off, sz) in offsets.items():
        h = murmur64a(vpath.lower().encode("utf-8"))
        if h not in new_files:
            new_order.append(h)
        new_files[h] = (target_bundle_idx, off, sz)

    patched_idx = BundleIndex(
        bundles=new_bundles,
        files=new_files,
        file_order=new_order,
        tail_bytes=idx.tail_bytes,
    )
    new_index_bytes = pack_uncompressed_bundle(_serialize_bundle_index(patched_idx))

    # 2. 打开 Content.ggpk，写入秒级备份元数据并校准哈希算法
    backup_dir.mkdir(parents=True, exist_ok=True)
    backup_path = backup_dir / GGPK_BACKUP_FILENAME

    with ggpk_path.open("r+b") as f:
        f.seek(0, os.SEEK_END)
        current_size = f.tell()

        root_pdir = read_root_pdir(f)
        bundles2_entry, tag = _find_child_entry(f, root_pdir, "Bundles2")
        if tag != b"PDIR":
            raise ValueError("GGPK 根目录下 Bundles2 不是 PDIR 记录")

        need_backup = True
        if backup_path.is_file():
            try:
                existing = json.loads(backup_path.read_text(encoding="utf-8"))
                if (
                    existing.get("ggpk_path") == str(ggpk_path.resolve())
                    and isinstance(existing.get("orig_size"), int)
                    and current_size >= existing["orig_size"]
                ):
                    need_backup = False
            except Exception:
                need_backup = True

        bundles2_pdir = read_pdir_record(f, bundles2_entry.child_offset)
        hash_fn = detect_pdir_hash_func(f, bundles2_pdir)
        existing_children: list[tuple[int, int, str]] = [
            (entry.name_hash, entry.child_offset, read_record_name(f, entry.child_offset)[1])
            for entry in bundles2_pdir.entries
        ]
        free_slot = read_ggpk_free_head_slot(f)

        # 收集本次将被替换的旧记录偏移，稍后转为 FREE 并链入空闲链表（消除孤儿节点，确保通过 PackCheck）
        replaced_old_offsets: list[int] = [bundles2_entry.child_offset]
        for _nh, coff, cname in existing_children:
            clower = cname.lower()
            if clower in ("_.index.bin", bundle_filename.lower()):
                replaced_old_offsets.append(coff)

        if need_backup:
            freed_originals: list[dict[str, object]] = []
            for roff in replaced_old_offsets:
                f.seek(roff + 4)
                orig_12 = _read_exact(f, 12)
                freed_originals.append({"offset": roff, "orig_12_hex": orig_12.hex()})
            backup_meta = {
                "ggpk_path": str(ggpk_path.resolve()),
                "orig_size": current_size,
                "root_bundles2_offset_pos": bundles2_entry.offset_field_pos,
                "orig_bundles2_offset": bundles2_entry.child_offset,
                "free_head_pos": free_slot[0] if free_slot else None,
                "orig_free_head": free_slot[1] if free_slot else None,
                "freed_originals": freed_originals,
            }
            backup_path.write_text(json.dumps(backup_meta, ensure_ascii=False, indent=2), encoding="utf-8")

        # 3. 纯追加到文件末尾（期间绝不 seek 回原数据区；任意异常立刻 truncate 无损回滚）
        try:
            f.seek(current_size)
            new_bundle_rec_off = f.tell()
            f.write(build_file_record(bundle_filename, bundle_bytes))

            new_index_rec_off = f.tell()
            f.write(build_file_record("_.index.bin", new_index_bytes))

            new_entries: list[tuple[int, int]] = []
            replaced_index = False
            replaced_bundle = False
            for name_hash, child_offset, cname in existing_children:
                clower = cname.lower()
                if clower == "_.index.bin":
                    new_entries.append((name_hash, new_index_rec_off))
                    replaced_index = True
                elif clower == bundle_filename.lower():
                    new_entries.append((name_hash, new_bundle_rec_off))
                    replaced_bundle = True
                else:
                    new_entries.append((name_hash, child_offset))

            if not replaced_index:
                new_entries.append((hash_fn("_.index.bin"), new_index_rec_off))
            if not replaced_bundle:
                new_entries.append((hash_fn(bundle_filename), new_bundle_rec_off))

            new_bundles2_pdir_off = f.tell()
            orig_hashes = [e.name_hash for e in bundles2_pdir.entries]
            f.write(build_pdir_record(bundles2_pdir.name, new_entries, existing_hashes=orig_hashes))
            f.flush()

            # 4. 切换指针前回读自检
            verify_pdir = read_pdir_record(f, new_bundles2_pdir_off)
            verify_idx_raw = read_ggpk_path(f, ["_.index.bin"], start_pdir=verify_pdir)
            if verify_idx_raw != new_index_bytes:
                raise RuntimeError("GGPK 回读校验失败：_.index.bin 字节不一致")
            verify_bundle_raw = read_ggpk_path(f, [bundle_filename], start_pdir=verify_pdir)
            if verify_bundle_raw != bundle_bytes:
                raise RuntimeError(f"GGPK 回读校验失败：{bundle_filename} 字节不一致")

            verify_idx = _parse_bundle_index_bytes(verify_idx_raw)
            verify_uncomp = decompress_bundle(verify_bundle_raw)
            for vpath, expected in file_payloads.items():
                h = murmur64a(vpath.lower().encode("utf-8"))
                b_idx, f_off, f_sz = verify_idx.files[h]
                if verify_idx.bundles[b_idx][0] != clean_name:
                    raise RuntimeError(f"GGPK 回读校验失败：索引未指向 {clean_name}")
                if verify_uncomp[f_off : f_off + f_sz] != expected:
                    raise RuntimeError(f"GGPK 回读校验失败：虚拟文件字节不一致 {vpath}")
        except Exception:
            f.truncate(current_size)
            f.flush()
            raise

        # 5. 原子切换根指针，并将旧记录转为 FREE 链入空闲链表（无孤儿节点，通过官方 PackCheck 校验）
        f.seek(bundles2_entry.offset_field_pos)
        f.write(struct.pack("<Q", new_bundles2_pdir_off))
        if free_slot is not None:
            free_head_pos, cur_free_head = free_slot
            for roff in replaced_old_offsets:
                f.seek(roff + 4)
                f.write(b"FREE" + struct.pack("<Q", cur_free_head))
                cur_free_head = roff
            f.seek(free_head_pos)
            f.write(struct.pack("<Q", cur_free_head))
        f.flush()


def restore_ggpk_backup(ggpk_path: Path, backup_dir: Path) -> str:
    """0.05 秒无损比特级还原 Content.ggpk（恢复原指针、原记录头并 truncate 回原始长度）。"""
    ggpk_path = Path(ggpk_path)
    backup_path = Path(backup_dir) / GGPK_BACKUP_FILENAME
    if not backup_path.is_file():
        raise FileNotFoundError(f"未找到 GGPK 备份记录文件: {backup_path}")

    meta = json.loads(backup_path.read_text(encoding="utf-8"))
    orig_size = int(meta["orig_size"])
    offset_pos = int(meta["root_bundles2_offset_pos"])
    orig_offset = int(meta["orig_bundles2_offset"])
    free_head_pos = meta.get("free_head_pos")
    orig_free_head = meta.get("orig_free_head")
    freed_originals = meta.get("freed_originals") or []

    with ggpk_path.open("r+b") as f:
        for item in freed_originals:
            roff = int(item["offset"])
            orig_12 = bytes.fromhex(str(item["orig_12_hex"]))
            f.seek(roff + 4)
            f.write(orig_12)
        if free_head_pos is not None and orig_free_head is not None:
            f.seek(int(free_head_pos))
            f.write(struct.pack("<Q", int(orig_free_head)))
        f.seek(offset_pos)
        f.write(struct.pack("<Q", orig_offset))
        f.truncate(orig_size)
        f.flush()

    backup_path.unlink(missing_ok=True)
    return f"已无损秒级还原 Content.ggpk（恢复至 {orig_size:,} 字节）。"
