"""Pure-Python antialiased PNG icon generator for DevPulse AI (iOS & PWA icons)."""
from __future__ import annotations

import math
import struct
import zlib
from pathlib import Path


def write_png(path: Path, width: int, height: int, rgba_rows: list[bytes]) -> None:
    def chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

    raw = b"".join(b"\x00" + row for row in rgba_rows)
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    png = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", zlib.compress(raw, level=9))
        + chunk(b"IEND", b"")
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(png)


def clamp(v: float, lo: float = 0.0, hi: float = 255.0) -> int:
    return int(max(lo, min(hi, round(v))))


def blend(bg: tuple[float, float, float], fg: tuple[float, float, float], alpha: float) -> tuple[float, float, float]:
    a = max(0.0, min(1.0, alpha))
    return (
        bg[0] * (1.0 - a) + fg[0] * a,
        bg[1] * (1.0 - a) + fg[1] * a,
        bg[2] * (1.0 - a) + fg[2] * a,
    )


def render_icon(size: int, out_path: Path) -> None:
    rows: list[bytes] = []
    cx = (size - 1) / 2.0
    cy = (size - 1) / 2.0
    scale = size / 100.0

    for y in range(size):
        row = bytearray(size * 4)
        ny = (y - cy) / scale  # -50..50
        for x in range(size):
            nx = (x - cx) / scale  # -50..50
            dist = math.hypot(nx, ny)

            # Deep obsidian gradient background with subtle cyan-emerald aura
            t = (nx + ny + 100.0) / 200.0
            bg = (
                9.0 + 10.0 * (1.0 - t),
                12.0 + 14.0 * t,
                20.0 + 18.0 * (1.0 - abs(t - 0.5) * 2.0),
            )
            glow = math.exp(-((dist / 36.0) ** 2))
            bg = blend(bg, (32.0, 128.0, 178.0), glow * 0.28)

            # Gradient color across diagonal (Sky-400 -> Emerald-400)
            gt = max(0.0, min(1.0, (nx + ny + 70.0) / 140.0))
            grad_col = (
                56.0 * (1.0 - gt) + 52.0 * gt,
                189.0 * (1.0 - gt) + 211.0 * gt,
                248.0 * (1.0 - gt) + 153.0 * gt,
            )

            col = bg

            # Outer radar ring (r = 34)
            ring1 = abs(dist - 34.0)
            if ring1 < 2.2:
                a = max(0.0, 1.0 - ring1 / 2.2) * 0.42
                col = blend(col, grad_col, a)

            # Inner radar ring (r = 21.5)
            ring2 = abs(dist - 21.5)
            if ring2 < 2.0:
                a = max(0.0, 1.0 - ring2 / 2.0) * 0.72
                col = blend(col, grad_col, a)

            # 4-point AI spark star in center (superellipse |x|^0.55 + |y|^0.55 <= r^0.55)
            star_metric = (abs(nx) ** 0.58) + (abs(ny) ** 0.58)
            star_radius = 23.5 ** 0.58
            edge = (star_radius - star_metric) * 1.9
            if edge > -1.0:
                star_alpha = max(0.0, min(1.0, (edge + 0.5)))
                col = blend(col, grad_col, star_alpha * 0.96)
                # Bright white core highlight
                if dist < 6.0:
                    core_a = max(0.0, 1.0 - dist / 6.0) * 0.55
                    col = blend(col, (245.0, 252.0, 255.0), core_a)

            # Small verification dot at top-right radar orbit (angle -45 deg, r=34)
            dx = nx - 24.0
            dy = ny + 24.0
            dot_d = math.hypot(dx, dy)
            if dot_d < 5.5:
                dot_a = max(0.0, min(1.0, (4.8 - dot_d) * 1.4))
                col = blend(col, (52.0, 211.0, 153.0), dot_a)

            idx = x * 4
            row[idx] = clamp(col[0])
            row[idx + 1] = clamp(col[1])
            row[idx + 2] = clamp(col[2])
            row[idx + 3] = 255
        rows.append(bytes(row))

    write_png(out_path, size, size, rows)


if __name__ == "__main__":
    base = Path(__file__).resolve().parent.parent / "frontend" / "icons"
    render_icon(180, base / "apple-touch-icon.png")
    render_icon(192, base / "icon-192.png")
    render_icon(512, base / "icon-512.png")
    print("Icons generated successfully in", base)
