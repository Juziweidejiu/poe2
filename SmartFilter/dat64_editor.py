"""PoE2 .datc64 表只读解析与 Append-Only 安全字符串编辑模块。"""

from __future__ import annotations

import struct

DAT64_MAGIC = b"\xbb" * 8


class Dat64Table:
    """PoE2 .datc64 二进制表（采用 Append-Only 模式改写字符串，绝不覆写原数据区）。"""

    def __init__(self, buf: bytearray, row_count: int, row_len: int, sep: int) -> None:
        self._buf = buf
        self.row_count = row_count
        self.row_len = row_len
        self._sep = sep

    @classmethod
    def from_bytes(cls, buf: bytes) -> "Dat64Table":
        if len(buf) < 12:
            raise ValueError(f".datc64 数据过短（{len(buf)} 字节）")

        (row_count,) = struct.unpack_from("<I", buf, 0)
        sep = cls._find_separator(buf, row_count)
        row_len = 0 if row_count == 0 else (sep - 4) // row_count
        return cls(bytearray(buf), row_count, row_len, sep)

    @staticmethod
    def _find_separator(buf: bytes, row_count: int) -> int:
        search_from = 4
        while True:
            pos = buf.find(DAT64_MAGIC, search_from)
            if pos == -1:
                raise ValueError(".datc64 未找到 8 字节魔数分隔符 (0xBB * 8)")
            if row_count == 0:
                if pos == 4:
                    return pos
            elif (pos - 4) % row_count == 0:
                return pos
            search_from = pos + 1

    def read_string(self, row: int, col_off: int) -> str:
        """读取指定行、指定字节偏移列（<Q 相对指针）对应的 UTF-16LE 字符串。"""
        if not (0 <= row < self.row_count):
            raise IndexError(f"行号越界: {row} (总行数 {self.row_count})")
        if not (0 <= col_off <= self.row_len - 8):
            raise ValueError(f"列偏移越界: {col_off} (行宽 {self.row_len})")

        ptr_pos = 4 + row * self.row_len + col_off
        (rel_off,) = struct.unpack_from("<Q", self._buf, ptr_pos)
        start = self._sep + rel_off
        buf_len = len(self._buf)
        if start >= buf_len:
            return ""

        end = start
        while end + 1 < buf_len and (self._buf[end] != 0 or self._buf[end + 1] != 0):
            end += 2
        return bytes(self._buf[start:end]).decode("utf-16-le", errors="replace")

    def set_string(self, row: int, col_off: int, new_text: str) -> None:
        """Append-Only 追加新 UTF-16LE 字符串到文件末尾并更新行内 <Q 偏移指针。"""
        if not (0 <= row < self.row_count):
            raise IndexError(f"行号越界: {row} (总行数 {self.row_count})")
        if not (0 <= col_off <= self.row_len - 8):
            raise ValueError(f"列偏移越界: {col_off} (行宽 {self.row_len})")

        encoded = new_text.encode("utf-16-le") + b"\x00\x00"
        new_rel = len(self._buf) - self._sep
        self._buf.extend(encoded)
        ptr_pos = 4 + row * self.row_len + col_off
        struct.pack_into("<Q", self._buf, ptr_pos, new_rel)

    def to_bytes(self) -> bytes:
        return bytes(self._buf)
