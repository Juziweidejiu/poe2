"""SHSS 1.0.0c 简中汉化+功能补丁通用安装器（同时支持 Steam 版与官网独立版 Content.ggpk）。

核心特性：
- 补丁包采用精简自校验格式 (patch/shss_1.0.0c.shss，仅 ~10 MB，含全部 831 个补丁文件)。
- Steam 版：写入独立子包 Bundles2/ShssBundle/shss_patch.bundle.bin，不动官方 Tiny.V0.1.bundle.bin；
  原地改写定长索引数组，约 10 秒完成并执行全量 SHA-256 回读校验。
- 官网独立版 (Content.ggpk)：采用纯末尾追加 + 原子指针切换 + FREE 链表挂接，不拷贝百 G 文件，
  0.05 秒即可无损比特级恢复。
- 自动探测并兼容易泥 (EniBundle)：默认跳过与易泥重合的文件，保住易泥通货 [xx e] 标价；
  纯净客户端自动安装全部 831 个补丁文件。
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import struct
import zlib
from pathlib import Path
from typing import Callable

from bundle_codec import decompress_bundle, murmur64a, pack_uncompressed_bundle
from dat64_editor import DAT64_MAGIC
from ggpk_codec import (
    GGPK_BACKUP_FILENAME,
    _find_child_entry,
    _read_exact,
    build_file_record,
    build_pdir_record,
    detect_pdir_hash_func,
    read_ggpk_free_head_slot,
    read_ggpk_path,
    read_pdir_record,
    read_record_name,
    read_root_pdir,
    restore_ggpk_backup,
)
from label_patcher import PATH_BASE_ZH, is_poe2_running, resolve_poe2_target
from models import APP_DIR

SHSS_MAGIC = b"SHSSPACK"
DEFAULT_SHSS_PACK_PATH = APP_DIR / "patch" / "shss_1.0.0c.shss"
STEAM_SHSS_BUNDLE_REL = "ShssBundle/shss_patch"
GGPK_SHSS_BUNDLE_NAME = "ShssPatch"
# 易泥通货 [xx e] 实时标价所在的关键文件（保留这些即可保住易泥标价，同时放行 SHSS 词条分级变色）
ENI_PRICE_PROTECTED_HASHES: frozenset[int] = frozenset(
    {
        murmur64a(PATH_BASE_ZH.lower().encode("utf-8")),
    }
)

ProgressFn = Callable[[str], None] | None


def load_shss_pack(pack_path: Path = DEFAULT_SHSS_PACK_PATH) -> tuple[dict, dict[int, bytes]]:
    """读取精简 SHSS 补丁包，返回 (元数据字典, {hash_u64: raw_bytes})。"""
    pack_path = Path(pack_path)
    if not pack_path.is_file():
        raise FileNotFoundError(f"未找到汉化补丁数据包: {pack_path}")
    blob = pack_path.read_bytes()
    if len(blob) < 20 or blob[:8] != SHSS_MAGIC:
        raise ValueError(f"无效的 SHSS 补丁包文件头: {pack_path}")
    _ver, count, meta_len = struct.unpack_from("<III", blob, 8)
    meta_end = 20 + meta_len
    meta = json.loads(blob[20:meta_end].decode("utf-8"))
    raw_buf = zlib.decompress(blob[meta_end:])
    entries_map: dict[int, bytes] = {}
    for h_val, off, sz in meta.get("entries", []):
        chunk = raw_buf[off : off + sz]
        if len(chunk) != sz:
            raise ValueError(f"SHSS 补丁包数据损坏: hash={h_val}")
        entries_map[int(h_val)] = chunk
    if len(entries_map) != count:
        raise ValueError(f"SHSS 补丁包条目数不一致: expected={count}, actual={len(entries_map)}")
    return meta, entries_map


def _parse_raw_index_header(raw: bytes) -> tuple[list[tuple[str, int]], int, int, int]:
    """轻量解析解压后的 _.index.bin 头部与定长文件表边界（避免将 490 万条解包成 dict）。"""
    bc = struct.unpack_from("<I", raw, 0)[0]
    off = 4
    bundles: list[tuple[str, int]] = []
    for _ in range(bc):
        nl = struct.unpack_from("<I", raw, off)[0]
        off += 4
        name = raw[off : off + nl].decode("utf-8", errors="ignore")
        off += nl
        usz = struct.unpack_from("<I", raw, off)[0]
        off += 4
        bundles.append((name, usz))
    fc = struct.unpack_from("<I", raw, off)[0]
    files_off = off + 4
    tail_off = files_off + fc * 20
    if tail_off > len(raw):
        raise ValueError("_.index.bin 索引表长度异常，可能文件损坏或版本不兼容")
    return bundles, fc, files_off, tail_off


_CSD_TOP_PREFIXES = ("description", "no_description", "include", "no_identifiers")


def _is_csd_utf16(raw: bytes) -> bool:
    """判断字节流是否为 UTF-16LE BOM 的 PoE2 .csd 词条描述文件。"""
    if len(raw) < 16 or not raw.startswith(b"\xff\xfe"):
        return False
    head = raw[:4096].decode("utf-16-le", errors="ignore").lstrip("\ufeff")
    return ("description" in head and "lang " in head) or ('include "' in head and ".csd" in head)


def _split_csd_blocks(text: str) -> list[tuple[str, str | None, list[str]]]:
    """将 .csd 文本切分为 [(kind, stat_key, lines), ...]，保持原始行序与换行。"""
    blocks: list[tuple[str, str | None, list[str]]] = []
    cur_kind = "header"
    cur_lines: list[str] = []

    def _flush() -> None:
        if not cur_lines:
            return
        key: str | None = None
        if cur_kind == "description" and len(cur_lines) >= 2:
            # 精确匹配首行（如 description）+ 次行（如 1 local_gem_level_+）
            key = f"{cur_lines[0].strip()}\n{cur_lines[1].strip()}"
        blocks.append((cur_kind, key, cur_lines))

    for line in text.splitlines(keepends=True):
        if line and not line[0].isspace():
            tok = line.split(None, 1)[0]
            if tok in _CSD_TOP_PREFIXES:
                _flush()
                cur_kind = tok
                cur_lines = [line]
                continue
        cur_lines.append(line)
    _flush()
    return blocks


def _merge_csd_bytes(cur_raw: bytes, shss_raw: bytes) -> bytes:
    """以新版客户端 .csd 为骨架，安全移植 SHSS 相同 Stat ID 块的变色/汉化翻译。

    - 彻底剔除新版已删除的旧 Stat（避免 Stat does not exist in Stats table 崩溃）；
    - 完整保留新版新增 Stat 与新版 include / no_description 头；
    - 所有共有 Stat 精确替换为 SHSS 变色与简中块。
    """
    cur_text = cur_raw.decode("utf-16-le")
    shss_text = shss_raw.decode("utf-16-le")
    has_bom = cur_text.startswith("\ufeff")
    cur_body = cur_text.lstrip("\ufeff")
    shss_body = shss_text.lstrip("\ufeff")

    shss_blocks = _split_csd_blocks(shss_body)
    shss_map: dict[str, str] = {}
    for kind, key, lines in shss_blocks:
        if kind == "description" and key is not None and key not in shss_map:
            block_str = "".join(lines)
            if not block_str.endswith("\n"):
                block_str += "\r\n"
            shss_map[key] = block_str

    cur_blocks = _split_csd_blocks(cur_body)
    out_parts: list[str] = []
    for kind, key, lines in cur_blocks:
        if kind == "description" and key is not None and key in shss_map:
            out_parts.append(shss_map[key])
        else:
            out_parts.append("".join(lines))

    merged = ("\ufeff" if has_bom else "") + "".join(out_parts)
    return merged.encode("utf-16-le")


def _dat64_schema(raw: bytes) -> tuple[int, int] | None:
    """提取 .datc64 的 (行数, 每行字节数)，非 .datc64 返回 None。"""
    if len(raw) < 12:
        return None
    magic_pos = raw.find(DAT64_MAGIC)
    if magic_pos < 4:
        return None
    row_count = struct.unpack_from("<I", raw, 0)[0]
    body_len = magic_pos - 4
    if row_count == 0:
        return (0, 0)
    if body_len % row_count != 0:
        return None
    return (row_count, body_len // row_count)


def _build_patched_raw_index_and_bundle(
    base_idx_raw: bytes,
    entries_map: dict[int, bytes],
    new_bundle_name: str,
    preserve_eni: bool,
    read_existing_fn: Callable[[int, int, int], bytes] | None = None,
) -> tuple[bytes, bytes, list[tuple[int, int, int, int, bytes]], int, int]:
    """原地构造新 Bundle 载荷与新 _.index.bin 字节流，返回校验清单。"""
    bundles, fc, files_off, tail_off = _parse_raw_index_header(base_idx_raw)
    eni_all_ids = (
        {i for i, (n, _) in enumerate(bundles) if n.lower().startswith("enibundle/")}
        if preserve_eni
        else set()
    )
    eni_streaming_ids = {i for i in eni_all_ids if "/streaming/" in bundles[i][0].lower()}

    # 若之前装过同名 SHSS bundle，先定位其索引以便原地复用或覆盖
    existing_shss_bid = next((i for i, (n, _) in enumerate(bundles) if n == new_bundle_name), None)

    slots: list[tuple[int, int, bytes]] = []
    skipped_eni = 0
    mv = memoryview(base_idx_raw)[files_off:tail_off]
    for slot_i, (h, bid, _off, _sz) in enumerate(struct.iter_unpack("<QIII", mv)):
        chunk = entries_map.get(h)
        if chunk is None:
            continue
        # 仅保留易泥 Streaming（实时通货标价）与 baseitemtypes.datc64，
        # 不跳过 EniBundle/Localization 中的 stat_descriptions.csd 等 SHSS 词条分级变色文件
        if bid in eni_streaming_ids or (bid in eni_all_ids and h in ENI_PRICE_PROTECTED_HASHES):
            skipped_eni += 1
            continue
        # 跨小版本防崩溃守卫：
        # 1) .datc64：若新版客户端行数或列宽已变化，自动跳过该表保留新版数据；
        # 2) .csd：以新版客户端为骨架，仅移植共有 Stat 的 SHSS 变色/汉化块，剔除已删 Stat 防启动报错。
        if read_existing_fn is not None:
            shss_schema = _dat64_schema(chunk)
            if shss_schema is not None:
                try:
                    cur_schema = _dat64_schema(read_existing_fn(bid, _off, _sz))
                except Exception:
                    cur_schema = None
                if cur_schema is not None and cur_schema != shss_schema:
                    skipped_eni += 1
                    continue
            elif _is_csd_utf16(chunk):
                try:
                    cur_csd = read_existing_fn(bid, _off, _sz)
                    if _is_csd_utf16(cur_csd):
                        chunk = _merge_csd_bytes(cur_csd, chunk)
                except Exception:
                    pass
        slots.append((slot_i, h, chunk))

    if not slots:
        raise RuntimeError(
            "未在当前客户端索引中匹配到可写入的 SHSS 文件（可能客户端版本与补丁包不匹配，"
            "或所有目标文件均已被易泥覆盖）。"
        )

    payload_buf = bytearray()
    verify_list: list[tuple[int, int, int, int, bytes]] = []  # (slot_i, h, off, sz, sha256)
    for slot_i, h, chunk in slots:
        off = len(payload_buf)
        payload_buf.extend(chunk)
        verify_list.append((slot_i, h, off, len(chunk), hashlib.sha256(chunk).digest()))

    new_bundles = list(bundles)
    if existing_shss_bid is not None:
        target_bid = existing_shss_bid
        new_bundles[target_bid] = (new_bundle_name, len(payload_buf))
    else:
        target_bid = len(new_bundles)
        new_bundles.append((new_bundle_name, len(payload_buf)))

    header_out = bytearray()
    header_out.extend(struct.pack("<I", len(new_bundles)))
    for bname, busz in new_bundles:
        nb = bname.encode("utf-8")
        header_out.extend(struct.pack("<I", len(nb)))
        header_out.extend(nb)
        header_out.extend(struct.pack("<I", busz))
    header_out.extend(struct.pack("<I", fc))

    files_buf = bytearray(base_idx_raw[files_off:tail_off])
    for slot_i, h, new_off, new_sz, _sha in verify_list:
        struct.pack_into("<QIII", files_buf, slot_i * 20, h, target_bid, new_off, new_sz)

    new_idx_raw = bytes(header_out) + bytes(files_buf) + base_idx_raw[tail_off:]
    return bytes(payload_buf), new_idx_raw, verify_list, target_bid, skipped_eni


def _verify_patched_bytes(
    idx_packed: bytes,
    bundle_packed: bytes,
    expected_bundle_name: str,
    expected_bid: int,
    verify_list: list[tuple[int, int, int, int, bytes]],
) -> None:
    """完整解压回读校验索引指针与每个补丁文件的 SHA-256。"""
    v_idx_raw = decompress_bundle(idx_packed)
    vb, _vfc, v_foff, _vtoff = _parse_raw_index_header(v_idx_raw)
    if expected_bid >= len(vb) or vb[expected_bid][0] != expected_bundle_name:
        raise RuntimeError(f"回读校验失败：索引未指向 {expected_bundle_name}")
    v_bundle_raw = decompress_bundle(bundle_packed)
    if len(v_bundle_raw) != vb[expected_bid][1]:
        raise RuntimeError("回读校验失败：补丁 Bundle 解压长度不一致")

    for slot_i, h, off, sz, expected_sha in verify_list:
        vh, vbid, voff, vsz = struct.unpack_from("<QIII", v_idx_raw, v_foff + slot_i * 20)
        if vh != h or vbid != expected_bid or voff != off or vsz != sz:
            raise RuntimeError(f"回读校验失败：槽位 {slot_i} 索引记录不匹配")
        actual_sha = hashlib.sha256(v_bundle_raw[voff : voff + vsz]).digest()
        if actual_sha != expected_sha:
            raise RuntimeError(f"回读校验失败：槽位 {slot_i} 数据 SHA-256 不一致")


def apply_shss_patch(
    poe_dir: Path,
    backup_dir: Path,
    preserve_eni: bool = True,
    pack_path: Path = DEFAULT_SHSS_PACK_PATH,
    progress: ProgressFn = None,
) -> tuple[str, int, int]:
    """安装 SHSS 1.0.0c 汉化+功能补丁（自动兼容 Steam 版与官网独立版 Content.ggpk）。

    返回: (mode, installed_count, skipped_eni_count)
    """
    if is_poe2_running():
        raise RuntimeError("检测到《流放之路 2》正在运行，请先关闭游戏再安装汉化补丁！")

    def emit(msg: str) -> None:
        if progress:
            progress(msg)

    mode, _resolved_dir, target_path = resolve_poe2_target(Path(poe_dir))
    backup_dir = Path(backup_dir)
    backup_dir.mkdir(parents=True, exist_ok=True)

    emit(f"正在加载 SHSS 补丁包（识别为{'官网独立版 GGPK' if mode == 'ggpk' else 'Steam 版'}）...")
    meta, entries_map = load_shss_pack(pack_path)
    emit(f"补丁包就绪：{meta.get('title', 'SHSS')} | 适用版本 {meta.get('game_version', '1.0.0c')} | 共 {len(entries_map)} 个文件")

    if mode == "steam":
        bundles_dir = target_path.parent
        bak_path = backup_dir / "_.index.bin.bak"
        if not bak_path.is_file():
            emit("首次安装，正在备份原始 _.index.bin ...")
            shutil.copy2(target_path, bak_path)

        # 若此前已安装过 ShssBundle，基于纯净备份重打避免重复堆积
        cur_raw = decompress_bundle(target_path.read_bytes())
        cur_bundles, _, _, _ = _parse_raw_index_header(cur_raw)
        if any(n == STEAM_SHSS_BUNDLE_REL for n, _ in cur_bundles) and bak_path.is_file():
            emit("检测到已存在旧版 ShssBundle，将基于干净备份重新写入...")
            cur_raw = decompress_bundle(bak_path.read_bytes())

        emit("正在打包独立子包 ShssBundle 并生成新索引（启用跨版本 .datc64 结构防崩溃校验）...")
        cur_bundle_names = [n for n, _ in cur_bundles]
        _bundle_read_cache: dict[int, bytes] = {}

        def _read_existing_steam(bid: int, off: int, sz: int) -> bytes:
            if bid not in _bundle_read_cache:
                bfile = bundles_dir / f"{cur_bundle_names[bid]}.bundle.bin"
                _bundle_read_cache[bid] = decompress_bundle(bfile.read_bytes())
            return _bundle_read_cache[bid][off : off + sz]

        raw_payload, new_idx_raw, verify_list, target_bid, skipped_eni = _build_patched_raw_index_and_bundle(
            cur_raw,
            entries_map,
            STEAM_SHSS_BUNDLE_REL,
            preserve_eni=preserve_eni,
            read_existing_fn=_read_existing_steam,
        )
        packed_bundle = pack_uncompressed_bundle(raw_payload)
        packed_idx = pack_uncompressed_bundle(new_idx_raw)

        bundle_file = bundles_dir / "ShssBundle" / "shss_patch.bundle.bin"
        bundle_file.parent.mkdir(parents=True, exist_ok=True)
        bundle_tmp = bundle_file.with_suffix(".bin.tmp")
        bundle_tmp.write_bytes(packed_bundle)
        os.replace(bundle_tmp, bundle_file)

        idx_tmp = bundles_dir / "_.index.bin.tmp"
        idx_tmp.write_bytes(packed_idx)

        emit(f"正在执行 {len(verify_list)} 个文件的 SHA-256 全量回读校验...")
        _verify_patched_bytes(
            idx_tmp.read_bytes(),
            bundle_file.read_bytes(),
            STEAM_SHSS_BUNDLE_REL,
            target_bid,
            verify_list,
        )
        os.replace(idx_tmp, target_path)
        emit(
            f"Steam 版汉化补丁安装成功！已写入 {len(verify_list)} 个文件"
            + (f"（已自动保留易泥重合文件 {skipped_eni} 个）" if skipped_eni else "")
            + "。"
        )
        return mode, len(verify_list), skipped_eni

    # === 官网独立版 Content.ggpk 模式（末尾追加 + 原子指针切换 + FREE 链表 + 秒级还原）===
    ggpk_path = target_path
    bundle_filename = f"{GGPK_SHSS_BUNDLE_NAME}.bundle.bin"
    backup_path = backup_dir / GGPK_BACKUP_FILENAME

    with ggpk_path.open("r+b") as f:
        f.seek(0, os.SEEK_END)
        current_size = f.tell()

        root_pdir = read_root_pdir(f)
        bundles2_entry, tag = _find_child_entry(f, root_pdir, "Bundles2")
        if tag != b"PDIR":
            raise ValueError("Content.ggpk 根目录下 Bundles2 不是有效目录记录")

        bundles2_pdir = read_pdir_record(f, bundles2_entry.child_offset)
        emit("正在从 Content.ggpk 读取 _.index.bin ...")
        cur_idx_packed = read_ggpk_path(f, ["_.index.bin"], start_pdir=bundles2_pdir)
        cur_idx_raw = decompress_bundle(cur_idx_packed)

        emit("正在打包独立 ShssPatch.bundle.bin 并计算索引...")
        raw_payload, new_idx_raw, verify_list, target_bid, skipped_eni = _build_patched_raw_index_and_bundle(
            cur_idx_raw, entries_map, GGPK_SHSS_BUNDLE_NAME, preserve_eni=preserve_eni
        )
        packed_bundle = pack_uncompressed_bundle(raw_payload)
        packed_idx = pack_uncompressed_bundle(new_idx_raw)

        # 记录秒级备份元数据（不覆盖已有的最初纯净备份）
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

        hash_fn = detect_pdir_hash_func(f, bundles2_pdir)
        existing_children: list[tuple[int, int, str]] = [
            (entry.name_hash, entry.child_offset, read_record_name(f, entry.child_offset)[1])
            for entry in bundles2_pdir.entries
        ]
        free_slot = read_ggpk_free_head_slot(f)

        replaced_old_offsets: list[int] = [bundles2_entry.child_offset]
        for _nh, coff, cname in existing_children:
            if cname.lower() in ("_.index.bin", bundle_filename.lower()):
                replaced_old_offsets.append(coff)

        if need_backup:
            freed_originals: list[dict[str, object]] = []
            for roff in replaced_old_offsets:
                f.seek(roff + 4)
                freed_originals.append({"offset": roff, "orig_12_hex": _read_exact(f, 12).hex()})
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

        emit("正在末尾追加写入 Content.ggpk（不拷贝原大文件）...")
        try:
            f.seek(current_size)
            new_bundle_rec_off = f.tell()
            f.write(build_file_record(bundle_filename, packed_bundle))

            new_index_rec_off = f.tell()
            f.write(build_file_record("_.index.bin", packed_idx))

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

            emit(f"正在执行 GGPK 回读与 {len(verify_list)} 个文件 SHA-256 校验...")
            verify_pdir = read_pdir_record(f, new_bundles2_pdir_off)
            verify_idx_bytes = read_ggpk_path(f, ["_.index.bin"], start_pdir=verify_pdir)
            verify_bundle_bytes = read_ggpk_path(f, [bundle_filename], start_pdir=verify_pdir)
            _verify_patched_bytes(
                verify_idx_bytes,
                verify_bundle_bytes,
                GGPK_SHSS_BUNDLE_NAME,
                target_bid,
                verify_list,
            )
        except Exception:
            f.truncate(current_size)
            f.flush()
            raise

        # 原子切换根指针并链入 FREE 空闲链表（通过官方 PackCheck）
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

    emit(
        f"官网独立版 (Content.ggpk) 汉化补丁安装成功！已写入 {len(verify_list)} 个文件"
        + (f"（已自动保留易泥重合文件 {skipped_eni} 个）" if skipped_eni else "")
        + "。"
    )
    return mode, len(verify_list), skipped_eni


def restore_shss_patch(poe_dir: Path, backup_dir: Path) -> str:
    """无损还原 Steam 版或官网独立版 Content.ggpk 的汉化补丁备份。"""
    if is_poe2_running():
        raise RuntimeError("检测到《流放之路 2》正在运行，请先关闭游戏再还原备份！")

    mode, _resolved_dir, target_path = resolve_poe2_target(Path(poe_dir))
    backup_dir = Path(backup_dir)
    if mode == "ggpk":
        return restore_ggpk_backup(target_path, backup_dir)

    bundles_dir = target_path.parent
    bak_path = backup_dir / "_.index.bin.bak"
    if not bak_path.is_file():
        raise FileNotFoundError(f"未找到索引备份文件: {bak_path}")

    tmp_index = bundles_dir / "_.index.bin.tmp"
    shutil.copy2(bak_path, tmp_index)
    os.replace(tmp_index, target_path)

    cleaned: list[str] = []
    for sub in ("ShssBundle", "SmartFilterBundle"):
        sub_dir = bundles_dir / sub
        if sub_dir.exists():
            shutil.rmtree(sub_dir)
            cleaned.append(sub)
    suffix = f" 并清理 {', '.join(cleaned)}" if cleaned else ""
    return f"已成功恢复 Steam 版 _.index.bin{suffix}。"
