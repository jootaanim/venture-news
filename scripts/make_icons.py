"""앱·사이트 아이콘 생성(외부 라이브러리 없이 순수 파이썬).

디자인(후보 06, 29CM 스타일 흑백 모노그램): 검정 바탕 + 흰 기하학 'VC' + 주황(#ff4800) 밑줄.
글자는 글꼴 없이 도형으로 그린다(V = 다각형, C = 끝이 반듯한 고리).
좌표는 안드로이드 적응형 아이콘 캔버스(108단위, 보이는 영역 18~90, 안전 영역 반지름 33) 기준이고,
전체를 (54,54) 기준 SCALE 배로 줄여 안전 영역 안에 넣는다.
같은 도형을 android/app/src/main/res/drawable/ic_fg.xml 에도 벡터로 넣는다(값을 바꾸면 둘 다 고칠 것).

실행: py scripts/make_icons.py
"""
import math
import struct
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

BG = (0, 0, 0)
WHITE, ORANGE = (255, 255, 255), (255, 72, 0)
SCALE = 0.9
Y0, Y1 = 34.5, 62.5                      # 글자 위·아래
V = [(25, Y0), (33, Y0), (38.5, Y0 + 17.1), (44, Y0), (52, Y0), (43, Y1), (34, Y1)]
C = (69, 48.5, 14, 8, 42)                # 중심 x, y, 바깥 반지름, 두께, 트인 각(±도)
BAR = (33, 68.5, 75, 73.5)               # 주황 밑줄 x0, y0, x1, y1


def sd_polygon(px, py, pts):
    d = float("inf")
    inside = False
    n = len(pts)
    for i in range(n):
        ax, ay = pts[i]
        bx, by = pts[i - 1]
        ex, ey = bx - ax, by - ay
        wx, wy = px - ax, py - ay
        t = max(0.0, min(1.0, (wx * ex + wy * ey) / (ex * ex + ey * ey)))
        d = min(d, math.hypot(wx - ex * t, wy - ey * t))
        if (ay > py) != (by > py) and px < ax + (py - ay) * ex / ey:
            inside = not inside
    return -d if inside else d


def sd_c(px, py, cx, cy, r, th, gap):
    dx, dy = px - cx, py - cy
    h = math.hypot(dx, dy)
    ring = abs(h - (r - th / 2)) - th / 2
    a = abs(math.degrees(math.atan2(dy, dx)))
    g = gap
    wedge = h * math.sin(math.radians(min(g - a, 90))) if a < g else -h * math.sin(math.radians(min(a - g, 90)))
    return max(ring, wedge)


def sd_rect(px, py, x0, y0, x1, y1, r=0.0):
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    hx, hy = (x1 - x0) / 2 - r, (y1 - y0) / 2 - r
    qx, qy = abs(px - cx) - hx, abs(py - cy) - hy
    return math.hypot(max(qx, 0), max(qy, 0)) + min(max(qx, qy), 0) - r


def cov(d, px_size):
    return min(max(0.5 - d / px_size, 0.0), 1.0)


def render(n, view0, view1, shape):
    unit = (view1 - view0) / n
    rows = []
    for j in range(n):
        row = bytearray([0])
        for i in range(n):
            u = view0 + (i + 0.5) * unit
            v = view0 + (j + 0.5) * unit
            # 도형 좌표로 되돌림(SCALE 배 축소의 역)
            gu, gv, gunit = 54 + (u - 54) / SCALE, 54 + (v - 54) / SCALE, unit / SCALE
            c = list(BG)
            f = max(cov(sd_polygon(gu, gv, V), gunit), cov(sd_c(gu, gv, *C), gunit))
            c = [c[k] + (WHITE[k] - c[k]) * f for k in range(3)]
            f = cov(sd_rect(gu, gv, *BAR), gunit)
            c = [c[k] + (ORANGE[k] - c[k]) * f for k in range(3)]
            alpha = 1.0
            if shape == "rounded":
                alpha = cov(sd_rect(u, v, view0, view0, view1, view1, (view1 - view0) * 0.225), unit)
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
        (site / "maskable-512.png", 512, 0, 108, "square"),
        (site / "apple-touch-icon.png", 180, 18, 90, "square"),
        (res / "mipmap-xxxhdpi" / "ic_launcher.png", 192, 18, 90, "rounded"),
        (res / "mipmap-xxhdpi" / "ic_launcher.png", 144, 18, 90, "rounded"),
        (res / "mipmap-xhdpi" / "ic_launcher.png", 96, 18, 90, "rounded"),
        (ROOT / "docs" / "app-icon-1024.png", 1024, 18, 90, "rounded"),
    ]
    for path, n, a, b, shape in jobs:
        write_png(path, render(n, a, b, shape), n)
        print(path.relative_to(ROOT), n)


if __name__ == "__main__":
    main()
