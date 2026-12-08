"""Compressed PNG and SVG asset generator (zero external dependencies)."""

from __future__ import annotations

import functools
import struct
import zlib


def _png_chunk(chunk_type: bytes, data: bytes) -> bytes:
    chunk = chunk_type + data
    return struct.pack(">I", len(data)) + chunk + struct.pack(">I", zlib.crc32(chunk) & 0xFFFFFFFF)


def _build_rgba_png(width: int, height: int, row_builder) -> bytes:
    """Create a zlib-compressed RGBA PNG binary."""
    raw = bytearray()
    for y in range(height):
        raw.append(0)  # filter type 0
        raw.extend(row_builder(y, width, height))
    compressed = zlib.compress(bytes(raw), level=9)
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", ihdr)
        + _png_chunk(b"IDAT", compressed)
        + _png_chunk(b"IEND", b"")
    )


def _icon_row(y: int, w: int, h: int) -> bytes:
    row = bytearray()
    pad = max(2, w // 10)
    for x in range(w):
        # Emerald-teal gradient badge with gold ladder bar accent
        if x < pad or x >= w - pad or y < pad or y >= h - pad:
            r, g, b, a = 15, 23, 42, 255  # #0f172a
        else:
            # Ladder bars in gold/emerald
            nx = (x - pad) / max(1, w - 2 * pad)
            ny = (y - pad) / max(1, h - 2 * pad)
            if (0.20 <= nx <= 0.35 and ny >= 0.55) or (0.42 <= nx <= 0.57 and ny >= 0.38) or (0.64 <= nx <= 0.79 and ny >= 0.20):
                r, g, b, a = 245, 158, 11, 255  # #f59e0b gold
            else:
                r = int(6 + 10 * ny)
                g = int(95 + 45 * (1 - ny))
                b = int(70 + 30 * nx)
                a = 255
        row.extend((r, g, b, a))
    return bytes(row)


def _og_row(y: int, w: int, h: int) -> bytes:
    row = bytearray()
    ny = y / max(1, h - 1)
    # Smooth gradient backdrop with emerald/gold left accent bar
    r_bg = int(12 + 12 * ny)
    g_bg = int(42 + 40 * (1 - ny))
    b_bg = int(56 + 32 * ny)
    accent_bar = bytes((245, 158, 11, 255)) * 28  # left gold bar
    emerald_step = bytes((16, 185, 129, 255)) * 12
    body_pixel = bytes((r_bg, g_bg, b_bg, 255))
    if 180 <= y <= 460:
        # Clean stylized growth bars on right side
        left = accent_bar + emerald_step + body_pixel * (w - 40 - 300)
        bar1 = bytes((16, 185, 129, 255)) * 50 if y >= 340 else body_pixel * 50
        bar2 = bytes((52, 211, 153, 255)) * 50 if y >= 270 else body_pixel * 50
        bar3 = bytes((245, 158, 11, 255)) * 50 if y >= 200 else body_pixel * 50
        gap = body_pixel * 25
        right_pad = body_pixel * 100
        return left + bar1 + gap + bar2 + gap + bar3 + right_pad
    return accent_bar + emerald_step + body_pixel * (w - 40)


@functools.lru_cache(maxsize=4)
def get_favicon_32_png() -> bytes:
    return _build_rgba_png(32, 32, _icon_row)


@functools.lru_cache(maxsize=4)
def get_apple_touch_png() -> bytes:
    return _build_rgba_png(180, 180, _icon_row)


@functools.lru_cache(maxsize=4)
def get_og_image_png() -> bytes:
    return _build_rgba_png(1200, 630, _og_row)


FAVICON_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" role="img" aria-label="VaultStep Logo">
  <rect width="64" height="64" rx="14" fill="#0f172a"/>
  <rect x="12" y="36" width="10" height="16" rx="2" fill="#10b981"/>
  <rect x="27" y="26" width="10" height="26" rx="2" fill="#34d399"/>
  <rect x="42" y="14" width="10" height="38" rx="2" fill="#f59e0b"/>
</svg>
"""
