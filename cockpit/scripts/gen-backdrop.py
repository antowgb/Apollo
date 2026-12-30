#!/usr/bin/env python3
"""Fond d'Apollo : le trou noir du shader, porté en numpy, et des anneaux HUD."""
import math
import os
import cairo
import numpy as np

W, H = 3072, 1728
CX, CY = 1536, 850
SCALE = 0.78
OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "assets/backdrop.png")
EMERALD = np.array([0x70, 0xE6, 0xBD]) / 255.0
CYAN = (0x4C / 255, 0xD6 / 255, 0xFF / 255)


def fract(x):
    return x - np.floor(x)


def hash21(x, y):
    x, y = fract(x * 123.34), fract(y * 456.21)
    d = x * (x + 45.32) + y * (y + 45.32)
    return fract((x + d) * (y + d))


def noise(x, y):
    ix, iy, fx, fy = np.floor(x), np.floor(y), fract(x), fract(y)
    ux, uy = fx * fx * (3 - 2 * fx), fy * fy * (3 - 2 * fy)
    a, b = hash21(ix, iy), hash21(ix + 1, iy)
    c, d = hash21(ix, iy + 1), hash21(ix + 1, iy + 1)
    return (a + (b - a) * ux) * (1 - uy) + (c + (d - c) * ux) * uy


def fbm(x, y):
    v, a = 0.0, 0.5
    for _ in range(3):
        v = v + a * noise(x, y)
        x, y, a = x * 2.05, y * 2.05, a * 0.5
    return v


def smoothstep(e0, e1, x):
    t = np.clip((x - e0) / (e1 - e0), 0, 1)
    return t * t * (3 - 2 * t)


def black_hole():
    px, py = np.meshgrid(np.arange(W), np.arange(H))
    cux = (px - CX) / H / SCALE
    cuy = (CY - py) / H / SCALE
    cr, sr = 0.990216, -0.139543
    x, y = cux * cr - cuy * sr, cux * sr + cuy * cr
    r = np.hypot(x, y)
    dx, dy = x, (y + 0.012) * 5.8
    rd = np.hypot(dx, dy)
    t = 4.0
    swirl = 1.75 / np.maximum(rd, 0.16) - t * 0.36
    cs, sn = np.cos(swirl), np.sin(swirl)
    plasma = fbm((dx * cs - dy * sn) * 4.2, (dx * sn + dy * cs) * 4.2)
    ang = np.arctan2(y, x) - t * 0.198 + 1.4 / np.maximum(r, 0.18)
    halo = fbm(r * 7.5, ang * 2.2)
    doppler = np.clip(1 + 0.08 * (-x / np.maximum(r, 0.24)), 0.92, 1.08)
    horizon = smoothstep(0.198, 0.212, r)
    ring = np.exp(-(((r - 0.211) * 48) ** 2)) * (0.86 + 0.08 * doppler)
    top = smoothstep(-0.02, 0.09, y) * np.exp(-(((r - 0.256) * 11.5) ** 2))
    bot = smoothstep(0.02, -0.09, y) * np.exp(-(((r - 0.250) * 12) ** 2)) * 0.78
    arches = (top + bot) * (0.58 + 0.55 * halo) * doppler * horizon
    core = np.exp(-(((rd - 0.37) * 6.8) ** 2))
    outer = np.exp(-(((rd - 0.54) * 3.4) ** 2)) * 0.28
    energy = (core * (0.58 + 0.72 * plasma) + outer * plasma) * doppler
    front = smoothstep(0.03, -0.02, y) * smoothstep(-0.12, -0.04, y)
    energy *= (horizon + (1 - horizon) * front) * smoothstep(0.16, 0.24, rd)

    warm = EMERALD + (np.array([1.0, 0.96, 0.90]) - EMERALD) * 0.62
    deep = EMERALD * 0.82

    def mix(k):
        return deep + (warm - deep) * np.clip(k, 0, 1)[..., None]

    col = np.array([0.008, 0.009, 0.014]) + mix(arches * 0.75) * (arches * 1.15)[..., None]
    col = col + warm * (ring * 0.92)[..., None] + mix(core * doppler * 0.85) * (energy * 1.25)[..., None]
    col = col * 0.82

    rng = np.random.default_rng(42)
    for _ in range(420):
        sx, sy = int(rng.integers(2, W - 3)), int(rng.integers(2, H - 3))
        if np.hypot(sx - CX, sy - CY) > 0.22 * H * SCALE:
            size = 2 if rng.random() < 0.85 else 3
            col[sy:sy + size, sx:sx + size] += rng.uniform(0.12, 0.6)

    col = np.clip((col * (2.51 * col + 0.03)) / (col * (2.43 * col + 0.59) + 0.14), 0, 1)
    return np.clip(col, 0, 1) ** 0.95


def hud(ctx):
    def arc(radius, a0, a1, width, color, alpha, dash=None):
        ctx.set_source_rgba(*color, alpha)
        ctx.set_line_width(width)
        ctx.set_dash(dash or [])
        ctx.new_path()
        ctx.arc(CX, CY, radius, math.radians(a0), math.radians(a1))
        ctx.stroke()

    arc(400, 0, 360, 2, CYAN, 0.22)
    arc(430, 0, 360, 14, CYAN, 0.07, [3, 9])
    for a0, a1 in [(-160, -115), (-65, -20), (20, 65), (115, 160)]:
        arc(462, a0, a1, 7, CYAN, 0.38)
        arc(478, a0 + 6, a1 - 6, 2, CYAN, 0.55)
    arc(520, 0, 360, 2, CYAN, 0.13, [2, 14])
    arc(575, -40, 40, 2, CYAN, 0.28)
    arc(575, 140, 220, 2, CYAN, 0.28)
    ctx.set_dash([])
    for i in range(180):
        a = math.radians(i * 2)
        long = i % 15 == 0
        r0, r1 = 488, 508 if long else 498
        ctx.set_source_rgba(*CYAN, 0.45 if long else 0.18)
        ctx.set_line_width(2)
        ctx.move_to(CX + r0 * math.cos(a), CY + r0 * math.sin(a))
        ctx.line_to(CX + r1 * math.cos(a), CY + r1 * math.sin(a))
        ctx.stroke()
    # Lignes de liaison vers les colonnes et équerres aux coins.
    ctx.set_source_rgba(*CYAN, 0.22)
    ctx.set_line_width(2)
    for side in (-1, 1):
        ctx.move_to(CX + side * 575, CY)
        ctx.line_to(CX + side * 640, CY)
        ctx.line_to(CX + side * 690, CY - 50)
        ctx.line_to(CX + side * 760, CY - 50)
        ctx.stroke()
    for x, y, sx, sy in [(40, 170, 1, 1), (W - 40, 170, -1, 1), (40, H - 30, 1, -1), (W - 40, H - 30, -1, -1)]:
        ctx.move_to(x, y + 60 * sy)
        ctx.line_to(x, y)
        ctx.line_to(x + 60 * sx, y)
        ctx.stroke()


def main():
    rgb = (black_hole() * 255).astype(np.uint32)
    buf = np.ascontiguousarray((255 << 24) | (rgb[..., 0] << 16) | (rgb[..., 1] << 8) | rgb[..., 2], dtype=np.uint32)
    surface = cairo.ImageSurface.create_for_data(memoryview(buf), cairo.FORMAT_ARGB32, W, H)
    hud(cairo.Context(surface))
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    surface.write_to_png(OUT)
    print(f"{OUT} ({W}x{H})")


if __name__ == "__main__":
    main()
