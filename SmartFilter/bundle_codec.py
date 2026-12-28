"""PoE2 1.0 Bundle (.bundle.bin / _.index.bin) 编解码与原子增量写回模块。"""

from __future__ import annotations

import os
import struct
from dataclasses import dataclass
from pathlib import Path

import ooz

BUNDLE_GRANULARITY = 262144  # 256 KiB
MURMUR64A_SEED = 0x1337B33F
_MURMUR_M = 0xC6A4A7935BD1E995
_MURMUR_R = 47
_U64_MASK = 0xFFFFFFFFFFFFFFFF


def murmur64a(data: bytes, seed: int = MURMUR64A_SEED) -> int:
    """标准 MurmurHash64A（用于 PoE2 _.index.bin 虚拟路径哈希）。"""
    length = len(data)
    h = (seed ^ ((length * _MURMUR_M) & _U64_MASK)) & _U64_MASK

    nblocks = length // 8
    for i in range(nblocks):
        (k,) = struct.unpack_from("<Q", data, i * 8)
        k = (k * _MURMUR_M) & _U64_MASK
        k ^= k >> _MURMUR_R
        k = (k * _MURMUR_M) & _U64_MASK
        h ^= k
        h = (h * _MURMUR_M) & _U64_MASK

    rem = length & 7
    if rem:
        tail_off = nblocks * 8
        val = 0
        for i in range(rem - 1, -1, -1):
            val = (val << 8) | data[tail_off + i]
        h ^= val
        h = (h * _MURMUR_M) & _U64_MASK

    h ^= h >> _MURMUR_R
    h = (h * _MURMUR_M) & _U64_MASK
    h ^= h >> _MURMUR_R
    return h


def decompress_bundle(raw: bytes) -> bytes:
    """解压 PoE2 Bundle 原始字节（兼容 Kraken 压缩块与无压缩原样块）。"""
    if len(raw) < 60:
        raise ValueError(f"Bundle 数据过短（{len(raw)} 字节）")

    uncomp_sz, _total_payload, head_payload = struct.unpack_from("<III", raw, 0)
    (
        _enc_type,
        _unk1,
        uncomp_sz2,
        _total_payload2,
        chunk_count,
        gran,
    ) = struct.unpack_from("<IIQQII", raw, 12)

    expected_uncomp = uncomp_sz2 if uncomp_sz2 else uncomp_sz
    if expected_uncomp == 0 and chunk_count == 0:
        return b""

    chunk_sizes = struct.unpack_from(f"<{chunk_count}I", raw, 60)
    pos = 12 + head_payload
    rem = expected_uncomp
    parts: list[bytes] = []

    for csz in chunk_sizes:
        want = min(gran, rem)
        chunk = raw[pos : pos + csz]
        if len(chunk) != csz:
            raise ValueError(
                f"Bundle 块截断：期望 {csz} 字节，实际剩余 {len(chunk)} 字节"
            )
        pos += csz
        if csz == want:
            parts.append(chunk)
        else:
            parts.append(ooz.decompress(chunk, want))
        rem -= want

    out = b"".join(parts)
    if len(out) != expected_uncomp:
        raise ValueError(
            f"Bundle 解压长度不匹配：期望 {expected_uncomp}，实际 {len(out)}"
        )
    return out


OODLE_MERMAID_RAW_HEADER = b"\xCC\x0A"


def pack_uncompressed_bundle(data: bytes) -> bytes:
    """将原始字节打包为合法 Oodle Mermaid 无压缩块帧格式 PoE2 Bundle（通过游戏原生 OodleLZ_Decompress）。"""
    uncomp_sz = len(data)
    gran = BUNDLE_GRANULARITY

    chunk_sizes: list[int] = []
    framed_chunks: list[bytes] = []
    if uncomp_sz > 0:
        for off in range(0, uncomp_sz, gran):
            chunk = data[off : off + gran]
            framed = OODLE_MERMAID_RAW_HEADER + chunk
            framed_chunks.append(framed)
            chunk_sizes.append(len(framed))

    payload = b"".join(framed_chunks)
    total_payload = len(payload)
    chunk_count = len(chunk_sizes)
    head_payload = 48 + chunk_count * 4
    enc_type = 9
    unk1 = 1

    header_prefix = struct.pack("<III", uncomp_sz, total_payload, head_payload)
    header_meta = struct.pack(
        "<IIQQII", enc_type, unk1, uncomp_sz, total_payload, chunk_count, gran
    )
    reserved = b"\x00" * 16
    chunk_table = (
        struct.pack(f"<{chunk_count}I", *chunk_sizes) if chunk_count else b""
    )
    return header_prefix + header_meta + reserved + chunk_table + payload


@dataclass
class BundleIndex:
    """_.index.bin 解压后的结构化视图（尾部路径表原样透传）。"""

    bundles: list[tuple[str, int]]
    files: dict[int, tuple[int, int, int]]
    file_order: list[int]
    tail_bytes: bytes


def load_bundle_index(index_path: Path) -> BundleIndex:
    """读取并解析 Bundles2/_.index.bin。"""
    index_path = Path(index_path)
    raw = decompress_bundle(index_path.read_bytes())
    if len(raw) < 16:
        raise ValueError(
            f"索引文件 {index_path} 解压后为空或无效（{len(raw)} 字节）。"
            "如果这是官网独立版，请点「直接选 _.index.bin / Content.ggpk」选中 Content.ggpk。"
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
        file_hash, bundle_idx, file_offset, file_size = struct.unpack_from(
            "<QIII", raw, pos
        )
        pos += 20
        files[file_hash] = (bundle_idx, file_offset, file_size)
        file_order.append(file_hash)

    tail_bytes = raw[pos:]
    return BundleIndex(
        bundles=bundles,
        files=files,
        file_order=file_order,
        tail_bytes=tail_bytes,
    )


def _serialize_bundle_index(idx: BundleIndex) -> bytes:
    """将 BundleIndex 序列化为未压缩的索引载荷。"""
    parts: list[bytes] = [struct.pack("<I", len(idx.bundles))]
    for name, uncomp_size in idx.bundles:
        encoded = name.encode("utf-8")
        parts.append(struct.pack("<I", len(encoded)))
        parts.append(encoded)
        parts.append(struct.pack("<I", uncomp_size))

    parts.append(struct.pack("<I", len(idx.file_order)))
    for file_hash in idx.file_order:
        bundle_idx, file_offset, file_size = idx.files[file_hash]
        parts.append(
            struct.pack("<QIII", file_hash, bundle_idx, file_offset, file_size)
        )

    parts.append(idx.tail_bytes)
    return b"".join(parts)


def read_virtual_file(poe_dir: Path, idx: BundleIndex, virtual_path: str) -> bytes:
    """根据虚拟路径从 PoE2 Bundles2 中读取并解压指定文件。"""
    poe_dir = Path(poe_dir)
    file_hash = murmur64a(virtual_path.lower().encode("utf-8"))
    if file_hash not in idx.files:
        raise KeyError(f"虚拟路径不在索引中: {virtual_path}")

    bundle_idx, file_offset, file_size = idx.files[file_hash]
    bundle_name, _ = idx.bundles[bundle_idx]
    bundle_path = poe_dir / "Bundles2" / f"{bundle_name}.bundle.bin"
    bundle_data = decompress_bundle(bundle_path.read_bytes())
    return bundle_data[file_offset : file_offset + file_size]


def write_patched_index(
    poe_dir: Path,
    idx: BundleIndex,
    bundle_rel_name: str,
    file_payloads: dict[str, bytes],
) -> Path:
    """将修改后的虚拟文件打包为独立 Bundle，校验后原子替换 _.index.bin。"""
    poe_dir = Path(poe_dir)
    bundles_root = poe_dir / "Bundles2"
    rel_name = bundle_rel_name.replace("\\", "/")
    if rel_name.endswith(".bundle.bin"):
        rel_name = rel_name[: -len(".bundle.bin")]

    # 1. 拼接所有载荷并写入独立的无压缩 Bundle（先写 tmp 再原子替换）
    combined = bytearray()
    offsets: dict[str, tuple[int, int]] = {}
    for vpath, payload in file_payloads.items():
        off = len(combined)
        combined.extend(payload)
        offsets[vpath] = (off, len(payload))

    bundle_path = bundles_root / f"{rel_name}.bundle.bin"
    bundle_path.parent.mkdir(parents=True, exist_ok=True)
    bundle_tmp = bundle_path.with_suffix(".bin.tmp")
    bundle_tmp.write_bytes(pack_uncompressed_bundle(bytes(combined)))
    os.replace(bundle_tmp, bundle_path)

    # 2. 构造更新后的索引副本（不原地破坏原 idx）
    new_bundles = list(idx.bundles)
    new_files = dict(idx.files)
    new_order = list(idx.file_order)

    target_bundle_idx: int | None = None
    for i, (bname, _bsz) in enumerate(new_bundles):
        if bname == rel_name:
            target_bundle_idx = i
            new_bundles[i] = (rel_name, len(combined))
            break
    if target_bundle_idx is None:
        target_bundle_idx = len(new_bundles)
        new_bundles.append((rel_name, len(combined)))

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

    # 3. 写入 _.index.bin.tmp 并回读校验 100% 字节级一致
    index_path = bundles_root / "_.index.bin"
    tmp_index_path = bundles_root / "_.index.bin.tmp"
    tmp_index_path.write_bytes(
        pack_uncompressed_bundle(_serialize_bundle_index(patched_idx))
    )

    try:
        verified_idx = load_bundle_index(tmp_index_path)
        for vpath, expected_payload in file_payloads.items():
            actual_payload = read_virtual_file(poe_dir, verified_idx, vpath)
            if actual_payload != expected_payload:
                raise RuntimeError(f"回读校验失败（字节不一致）: {vpath}")
    except Exception:
        if tmp_index_path.exists():
            tmp_index_path.unlink(missing_ok=True)
        raise

    # 4. 校验通过，原子替换 _.index.bin
    os.replace(tmp_index_path, index_path)
    return index_path
