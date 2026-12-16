"""앱·사이트 아이콘 생성(외부 라이브러리 없이 순수 파이썬).

디자인: 짙은 흑색 그라데이션 바탕 + 둥근 막대 3개(오른쪽으로 갈수록 높고 밝음 = 출자 규모 성장)
+ 주황 점(#ff4800, 사이트 포인트 색 = 새 공고 알림).
좌표는 안드로이드 적응형 아이콘 캔버스(108단위, 보이는 영역 18~90, 안전 영역 반지름 33) 기준.
같은 도형을 android/app/src/main/res/drawable/ic_fg.xml 에도 벡터로 넣는다.

실행: py scripts/make_icons.py
"""
import math
import struct
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

BG_TOP, BG_BOT = (44, 44, 46), (8, 8, 9)
WHITE, ORANGE = (255, 255, 255), (255, 72, 0)
# (x, 위쪽 y, 아래쪽 y, 폭, 불투명도)
BARS = [(29, 60, 74, 10, 0.50), (44, 50, 74, 10, 0.78), (59, 40, 74, 10, 1.0)]
DOT = (72, 35, 5.5)


def sd_round_bar(px, py, x, top, bot, w):
    """끝이 반원인 세로 막대까지의 부호 거리."""
    r = w / 2
    cx = x + r
    cy = min(max(py, top + r), bot - r)
    return math.hypot(px - cx, py - cy) - r


def sd_round_rect(px, py, x0, y0, x1, y1, r):
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    hx, hy = (x1 - x0) / 2 - r, (y1 - y0) / 2 - r
    qx, qy = abs(px - cx) - hx, abs(py - cy) - hy
    return math.hypot(max(qx, 0), max(qy, 0)) + min(max(qx, qy), 0) - r


def cov(d, px_size):
    """부호 거리 -> 화소 덮임 비율(경계 부드럽게)."""
    return min(max(0.5 - d / px_size, 0.0), 1.0)


def render(n, view0, view1, shape):
    """view0~view1(캔버스 단위)을 n×n 화소로. shape: 'square'(꽉 참) | 'rounded'(둥근 사각, 바깥 투명)."""
    unit = (view1 - view0) / n
    rows = []
    for j in range(n):
        row = bytearray([0])
        for i in range(n):
            u = view0 + (i + 0.5) * unit
            v = view0 + (j + 0.5) * unit
            t = min(max((u * 0.35 + v) / (108 * 1.35), 0), 1)  # 대각 그라데이션
            c = [BG_TOP[k] + (BG_BOT[k] - BG_TOP[k]) * t for k in range(3)]
            for x, top, bot, w, a in BARS:
                f = cov(sd_round_bar(u, v, x, top, bot, w), unit) * a
                c = [c[k] + (WHITE[k] - c[k]) * f for k in range(3)]
            f = cov(math.hypot(u - DOT[0], v - DOT[1]) - DOT[2], unit)
            c = [c[k] + (ORANGE[k] - c[k]) * f for k in range(3)]
            alpha = 1.0
            if shape == "rounded":
                alpha = cov(sd_round_rect(u, v, view0, view0, view1, view1, (view1 - view0) * 0.225), unit)
            row += bytes([round(c[0]), round(c[1]), round(c[2]), round(alpha * 255)])
        rows.append(bytes(row))
    return rows


def write_png(path, rows, n):
    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", n, n, 8, 6, 0, 0, 0))
                     + chunk(b"IDAT", zlib.compress(b"".join(rows), 9)) + chunk(b"IEND", b""))


def main():
    site = ROOT / "site" / "icons"
    res = ROOT / "android" / "app" / "src" / "main" / "res"
    jobs = [
        (site / "icon-192.png", 192, 18, 90, "rounded"),
        (site / "icon-512.png", 512, 18, 90, "rounded"),
        (site / "maskable-512.png", 512, 0, 108, "square"),   # 마스크용: 안전 영역 밖까지 바탕
        (site / "apple-touch-icon.png", 180, 18, 90, "square"),  # iOS가 모서리를 깎는다
        (res / "mipmap-xxxhdpi" / "ic_launcher.png", 192, 18, 90, "rounded"),  # Android 7 이하
        (res / "mipmap-xxhdpi" / "ic_launcher.png", 144, 18, 90, "rounded"),
        (res / "mipmap-xhdpi" / "ic_launcher.png", 96, 18, 90, "rounded"),
        (ROOT / "docs" / "app-icon-1024.png", 1024, 18, 90, "rounded"),
    ]
    for path, n, a, b, shape in jobs:
        write_png(path, render(n, a, b, shape), n)
        print(path.relative_to(ROOT), n)


if __name__ == "__main__":
    main()
