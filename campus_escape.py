# -*- coding: utf-8 -*-
"""
《夜课 · 校园逃离》
一个俯视角 2D 恐怖逃离游戏：手电筒动态光照、理智值、会巡逻与追击的"它"、
五块离校通行证碎片，以及天亮前必须走到的校门。

技术栈：tkinter（窗口） + Pillow（全部画面渲染） + pygame.mixer（程序化生成音效）
所有美术与音效均在运行时程序化生成，不依赖任何外部素材文件。
"""

import os
import sys
import math
import random
import array
import wave
import io
import time

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

import pygame
from PIL import Image, ImageDraw, ImageChops, ImageFilter, ImageFont

# 打包成无控制台窗口程序后 sys.stdout 可能不可用，这里做一层安全输出
import builtins as _builtins
_safe_print = _builtins.print


def print(*args, **kwargs):  # noqa: A001  故意遮蔽内建 print
    try:
        _safe_print(*args, **kwargs)
    except Exception:
        pass

# --------------------------------------------------------------------------
# 常量
# --------------------------------------------------------------------------
TS = 28                      # 每格像素
VW, VH = 1024, 600           # 世界视口
HUD_H = 100
CW, CH = VW, VH + HUD_H
FPS = 30

MAP_W, MAP_H = 67, 53

# 瓦片类型
(T_OUT, T_WALL, T_CORR, T_WOOD, T_LAB, T_DESK, T_SHELF, T_LOCKER, T_PIANO,
 T_BED, T_BENCH, T_WINDOW, T_DOOR, T_GRASS, T_PATH, T_TREE, T_FENCE, T_GATE,
 T_STAIR, T_WATER, T_SPEC, T_STATUE, T_BOX) = range(23)

BLOCKING = {T_OUT, T_WALL, T_DESK, T_SHELF, T_LOCKER, T_PIANO, T_BED,
            T_BENCH, T_WINDOW, T_TREE, T_FENCE, T_SPEC, T_STATUE, T_BOX}
SIGHT_BLOCK = {T_OUT, T_WALL, T_WINDOW, T_TREE, T_FENCE, T_SHELF, T_LOCKER,
               T_SPEC, T_STATUE, T_PIANO, T_BENCH, T_BOX}
SLOWDOWN = {T_WATER: 0.72, T_GRASS: 0.84}

INDOOR_FLOOR = {T_CORR, T_WOOD, T_LAB, T_DOOR, T_STAIR, T_WATER}

# 颜色
C_BG = (6, 7, 11)
C_AMBIENT = (16, 19, 30)
C_TORCH = (255, 244, 214)
C_ITEMGLOW = (255, 214, 120)
C_HUD_BG = (10, 11, 16)
C_TEXT = (206, 210, 222)
C_DIM = (122, 126, 140)
C_WARN = (226, 92, 76)
C_GOOD = (126, 200, 148)

# 瓦片底色按"夜晚亮度"绘制，显示前用这条曲线提亮，
# 这样手电照到的地方才真正"亮"，而黑暗处依旧压得很低。
LIFT_LUT = [min(255, int(255 * (v / 255.0) ** 0.45)) for v in range(256)] * 3

TITLE = "夜课 · 校园逃离"
SUBTITLE = "NIGHT STUDY  /  CAMPUS ESCAPE"

# --------------------------------------------------------------------------
# 字体
# --------------------------------------------------------------------------
_FONT_CACHE = {}
_FONT_PATHS = [
    r"C:\Windows\Fonts\msyhbd.ttc",
    r"C:\Windows\Fonts\msyh.ttc",
    r"C:\Windows\Fonts\simhei.ttf",
    r"C:\Windows\Fonts\simsun.ttc",
    "/System/Library/Fonts/PingFang.ttc",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
]


def load_font(size, bold=False):
    key = (size, bold)
    if key in _FONT_CACHE:
        return _FONT_CACHE[key]
    cands = _FONT_PATHS[:]
    if not bold:
        cands = [p for p in cands if "bd" not in os.path.basename(p)] + cands
    for p in cands:
        if os.path.exists(p):
            try:
                f = ImageFont.truetype(p, size)
                _FONT_CACHE[key] = f
                return f
            except Exception:
                pass
    f = ImageFont.load_default()
    _FONT_CACHE[key] = f
    return f


# --------------------------------------------------------------------------
# 程序化音效
# --------------------------------------------------------------------------
def _lowpass(xs, k=3):
    if k <= 1:
        return xs
    out = []
    acc = 0.0
    q = [0.0] * k
    for v in xs:
        q.append(v)
        acc += q.pop(0)
        out.append(acc / k)
    return out


def _wav(samples, rate=22050):
    a = array.array("h", [int(max(-1.0, min(1.0, s)) * 32000) for s in samples])
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(a.tobytes())
    buf.seek(0)
    return buf


def _gen_heartbeat(rate=22050):
    n = int(rate * 0.85)
    out = [0.0] * n
    for off, amp in ((0.0, 1.0), (0.26, 0.62)):
        s = int(off * rate)
        for i in range(n - s):
            t = i / rate
            env = math.exp(-t * 13.0)
            out[s + i] += amp * env * (math.sin(2 * math.pi * 52 * t) * 0.85
                                       + math.sin(2 * math.pi * 31 * t) * 0.5)
    return out


def _gen_drone(rate=22050):
    n = int(rate * 9.0)
    out = []
    for i in range(n):
        t = i / rate
        lfo = 0.55 + 0.45 * math.sin(2 * math.pi * t / 9.0)
        v = (math.sin(2 * math.pi * 41.0 * t) * 0.40
             + math.sin(2 * math.pi * 43.7 * t) * 0.34
             + math.sin(2 * math.pi * 82.3 * t) * 0.13
             + math.sin(2 * math.pi * 27.5 * t) * 0.30)
        noise = (random.random() * 2 - 1) * 0.030
        out.append((v * 0.55 + noise) * lfo)
    return _lowpass(out, 4)


def _gen_wind(rate=22050):
    n = int(rate * 7.0)
    out = []
    prev = 0.0
    for i in range(n):
        t = i / rate
        lfo = 0.35 + 0.65 * abs(math.sin(2 * math.pi * t / 5.3))
        w = random.random() * 2 - 1
        prev = prev * 0.965 + w * 0.035
        out.append(prev * 5.2 * lfo * 0.5)
    return out


def _gen_stinger(rate=22050):
    n = int(rate * 1.5)
    out = []
    for i in range(n):
        t = i / rate
        atk = min(1.0, t / 0.012)
        env = atk * math.exp(-t * 2.4)
        v = (math.sin(2 * math.pi * 1180 * t) * 0.30
             + math.sin(2 * math.pi * 1257 * t) * 0.30
             + math.sin(2 * math.pi * 1783 * t) * 0.22
             + math.sin(2 * math.pi * 233 * t) * 0.30)
        nz = (random.random() * 2 - 1) * math.exp(-t * 9.0) * 0.55
        out.append((v + nz) * env * 0.72)
    return out


def _gen_step(rate=22050):
    n = int(rate * 0.17)
    out = []
    for i in range(n):
        t = i / rate
        env = math.exp(-t * 34.0)
        out.append((random.random() * 2 - 1) * env * 0.5)
    return _lowpass(out, 6)


def _gen_pickup(rate=22050):
    n = int(rate * 0.55)
    out = []
    for i in range(n):
        t = i / rate
        f = 620 + 420 * min(1.0, t / 0.10)
        env = math.exp(-t * 6.5)
        out.append((math.sin(2 * math.pi * f * t) * 0.5
                    + math.sin(2 * math.pi * f * 2 * t) * 0.16) * env * 0.6)
    return out


def _gen_whisper(rate=22050):
    n = int(rate * 1.9)
    out = []
    prev = 0.0
    for i in range(n):
        t = i / rate
        am = 0.5 + 0.5 * math.sin(2 * math.pi * 6.1 * t) * math.sin(2 * math.pi * 1.7 * t)
        env = math.sin(math.pi * min(1.0, t / 1.9))
        w = random.random() * 2 - 1
        prev = prev * 0.90 + w * 0.10
        out.append(prev * 6.0 * am * env * 0.34)
    return out


def _gen_bang(rate=22050):
    n = int(rate * 0.75)
    out = []
    for i in range(n):
        t = i / rate
        env = math.exp(-t * 7.5)
        v = math.sin(2 * math.pi * 88 * t) * 0.6 + (random.random() * 2 - 1) * 0.75
        out.append(v * env * math.exp(-t * 26.0) * 3.2 * 0.5)
    return _lowpass(out, 3)


def _gen_growl(rate=22050):
    n = int(rate * 1.3)
    out = []
    for i in range(n):
        t = i / rate
        vib = 1.0 + 0.10 * math.sin(2 * math.pi * 7.5 * t)
        f = 68 * vib
        saw = 2.0 * ((t * f) % 1.0) - 1.0
        env = min(1.0, t / 0.18) * math.exp(-t * 1.9)
        out.append((saw * 0.42 + math.sin(2 * math.pi * f * t) * 0.4
                    + (random.random() * 2 - 1) * 0.10) * env * 0.6)
    return _lowpass(out, 3)


def _gen_creak(rate=22050):
    n = int(rate * 1.1)
    out = []
    prev = 0.0
    for i in range(n):
        t = i / rate
        f = 320 + 260 * math.sin(2 * math.pi * 2.3 * t)
        env = math.sin(math.pi * min(1.0, t / 1.1)) ** 0.6
        prev = prev * 0.86 + (random.random() * 2 - 1) * 0.14
        out.append((math.sin(2 * math.pi * f * t) * 0.20 + prev * 2.4) * env * 0.30)
    return out


def _gen_win(rate=22050):
    n = int(rate * 3.0)
    out = []
    notes = [(0.0, 392), (0.42, 523), (0.84, 659), (1.40, 784)]
    for i in range(n):
        t = i / rate
        v = 0.0
        for st, f in notes:
            if t >= st:
                dt = t - st
                v += math.sin(2 * math.pi * f * dt) * math.exp(-dt * 1.5) * 0.30
                v += math.sin(2 * math.pi * f * 2 * dt) * math.exp(-dt * 2.2) * 0.08
        out.append(v * 0.6)
    return out


SOUND_RECIPES = {
    "heartbeat": _gen_heartbeat,
    "drone": _gen_drone,
    "wind": _gen_wind,
    "stinger": _gen_stinger,
    "step": _gen_step,
    "pickup": _gen_pickup,
    "whisper": _gen_whisper,
    "bang": _gen_bang,
    "growl": _gen_growl,
    "creak": _gen_creak,
    "win": _gen_win,
}


class Audio:
    """pygame.mixer 优先；不可用时退化为 winsound；再不行则静音。"""

    def __init__(self):
        self.mode = "none"
        self.enabled = True
        self.sounds = {}
        self.pg = None
        self._ch_idx = 0
        self._channels = []
        self._amb = None
        self._built = False
        try:
            import pygame
            pygame.mixer.init(frequency=22050, size=-16, channels=1, buffer=1024)
            pygame.mixer.set_num_channels(10)
            self.pg = pygame
            self.mode = "pygame"
            self._amb = pygame.mixer.Channel(0)
            self._channels = [pygame.mixer.Channel(i) for i in range(1, 9)]
        except Exception:
            try:
                import winsound  # noqa
                self.mode = "winsound"
            except Exception:
                self.mode = "none"
        if self.mode != "none":
            try:
                self._build()
                self._built = True
            except Exception:
                self._built = False

    def _build(self):
        for name, fn in SOUND_RECIPES.items():
            data = _wav(fn())
            if self.mode == "pygame":
                self.sounds[name] = self.pg.mixer.Sound(data)
            else:
                self.sounds[name] = data.read()

    def play(self, name, volume=0.8, loops=0):
        if not (self.enabled and self._built):
            return
        s = self.sounds.get(name)
        if s is None:
            return
        try:
            if self.mode == "pygame":
                import pygame
                snd = s
                snd.set_volume(max(0.0, min(1.0, volume)))
                if loops:
                    self._amb.stop()
                    self._amb.play(snd, loops=-1, fade_ms=1200)
                else:
                    ch = self._channels[self._ch_idx % len(self._channels)]
                    self._ch_idx += 1
                    if not ch.get_busy():
                        ch.play(snd)
                    else:
                        snd.play()
            else:
                import winsound
                winsound.PlaySound(s, winsound.SND_ASYNC | winsound.SND_MEMORY)
        except Exception:
            pass

    def stop_ambient(self):
        if self.mode == "pygame" and self._amb is not None:
            try:
                self._amb.stop()
            except Exception:
                pass

    def toggle(self):
        self.enabled = not self.enabled
        if not self.enabled:
            self.stop_ambient()
        return self.enabled

    def quit(self):
        try:
            if self.mode == "pygame":
                self.pg.mixer.quit()
        except Exception:
            pass


# --------------------------------------------------------------------------
# 图像工具
# --------------------------------------------------------------------------
def paste_clipped(dst, src, x, y):
    W, H = dst.size
    w, h = src.size
    x0, y0 = max(0, x), max(0, y)
    x1, y1 = min(W, x + w), min(H, y + h)
    if x1 <= x0 or y1 <= y0:
        return
    crop = src.crop((x0 - x, y0 - y, x1 - x, y1 - y))
    if crop.mode == "RGBA":
        dst.paste(crop, (x0, y0), crop)
    else:
        dst.paste(crop, (x0, y0))


def radial_gradient(size, color=(255, 255, 255), power=1.0, base=96):
    img = Image.new("L", (base, base), 0)
    px = img.load()
    c = base / 2.0
    for y in range(base):
        for x in range(base):
            d = math.hypot(x - c + 0.5, y - c + 0.5) / c
            v = max(0.0, 1.0 - d)
            px[x, y] = int(255 * (v ** power))
    img = img.resize((size, size), Image.BILINEAR)
    out = Image.new("RGBA", (size, size), tuple(color) + (0,))
    out.putalpha(img)
    return out


def _smoothstep(a, b, x):
    if b <= a:
        return 1.0 if x >= b else 0.0
    t = max(0.0, min(1.0, (x - a) / (b - a)))
    return t * t * (3 - 2 * t)


def cone_sprite(length, half_deg, color=(255, 255, 255), base=140):
    img = Image.new("L", (base, base), 0)
    px = img.load()
    c = base / 2.0
    for y in range(base):
        for x in range(base):
            dx, dy = x - c + 0.5, y - c + 0.5
            d = math.hypot(dx, dy) / c
            if d > 1.0:
                continue
            ang = math.degrees(math.atan2(dy, dx))
            diff = abs((ang + 180) % 360 - 180)
            if diff > half_deg:
                continue
            edge = 1.0 - _smoothstep(half_deg * 0.55, half_deg, diff)
            fall = (1.0 - d) ** 1.05
            near = 0.55 + 0.45 * (1.0 - _smoothstep(0.0, 0.22, d))
            px[x, y] = int(255 * edge * fall * near)
    size = int(length * 2)
    img = img.resize((size, size), Image.BILINEAR)
    img = img.filter(ImageFilter.GaussianBlur(2))
    out = Image.new("RGBA", (size, size), tuple(color) + (0,))
    out.putalpha(img)
    return out


def _noise(w, h, lo, hi, seed=0):
    rng = random.Random(seed)
    img = Image.new("L", (w, h))
    px = img.load()
    for y in range(h):
        for x in range(w):
            px[x, y] = rng.randint(lo, hi)
    return img


# --------------------------------------------------------------------------
# 瓦片与精灵贴图（全部程序化绘制）
# --------------------------------------------------------------------------
class Art:
    VARIANTS = 3

    def __init__(self):
        rng = random.Random(9137)
        self.tiles = {}
        self._build_tiles(rng)
        self.sprites = {}
        self._build_sprites()
        self.fx = {}
        self._build_fx()

    # ---------- 瓦片 ----------
    def _mk(self, base, detail=None, seed=0, rng=None):
        rng = rng or random.Random(seed)
        vs = []
        for v in range(self.VARIANTS):
            img = Image.new("RGB", (TS, TS), base)
            d = ImageDraw.Draw(img)
            n = _noise(TS, TS, 0, 26, seed + v * 77)
            shade = Image.new("RGB", (TS, TS), (0, 0, 0))
            img = ImageChops.add(img, Image.merge("RGB", (n, n, n)).point(lambda p: p // 3), 0.55)
            d = ImageDraw.Draw(img)
            if detail:
                detail(d, v, rng)
            vs.append(img.convert("RGB"))
        return vs

    def _build_tiles(self, rng):
        # 墙：暗色砖
        def wall_detail(d, v, rng):
            d.rectangle([0, 0, TS - 1, TS - 1], outline=(20, 19, 25))
            for row in range(0, TS, 7):
                d.line([(0, row), (TS, row)], fill=(24, 23, 30), width=1)
                off = 0 if (row // 7) % 2 == 0 else 7
                for col in range(off, TS, 14):
                    d.line([(col, row), (col, row + 7)], fill=(24, 23, 30), width=1)
            if v == 1:
                d.rectangle([4, 9, 12, 16], fill=(30, 29, 37))
            if v == 2:
                d.line([(2, 20), (10, 26)], fill=(46, 40, 44), width=1)
        self.tiles[T_WALL] = self._mk((38, 36, 46), wall_detail, 11)

        # 走廊地砖
        def corr_detail(d, v, rng):
            d.rectangle([0, 0, TS - 1, TS - 1], outline=(30, 30, 36))
            d.line([(TS // 2, 0), (TS // 2, TS)], fill=(33, 33, 39))
            d.line([(0, TS // 2), (TS, TS // 2)], fill=(33, 33, 39))
            if v == 2:
                d.ellipse([8, 9, 19, 20], fill=(40, 39, 45))
        self.tiles[T_CORR] = self._mk((48, 48, 56), corr_detail, 23)

        # 木地板
        def wood_detail(d, v, rng):
            for i in range(0, TS, 7):
                d.line([(0, i), (TS, i)], fill=(44, 31, 21))
            off = (v * 9) % TS
            for i in range(0, TS, 7):
                d.line([(off, i), (off, i + 7)], fill=(44, 31, 21))
            if v == 1:
                d.ellipse([10, 11, 20, 19], fill=(52, 36, 24))
        self.tiles[T_WOOD] = self._mk((62, 44, 30), wood_detail, 31)

        # 实验室地砖
        def lab_detail(d, v, rng):
            d.rectangle([0, 0, TS - 1, TS - 1], outline=(52, 60, 58))
            if v == 0:
                d.point([(9, 12), (18, 20), (22, 7)], fill=(70, 82, 78))
        self.tiles[T_LAB] = self._mk((66, 76, 74), lab_detail, 47)

        # 草地
        def grass_detail(d, v, rng):
            for _ in range(16):
                x, y = rng.randint(0, TS - 1), rng.randint(0, TS - 1)
                d.line([(x, y), (x, y - rng.randint(1, 3))], fill=(26, 44, 28))
        self.tiles[T_GRASS] = self._mk((19, 33, 21), grass_detail, 59)

        # 室外小路
        def path_detail(d, v, rng):
            for _ in range(12):
                x, y = rng.randint(1, TS - 3), rng.randint(1, TS - 3)
                d.ellipse([x, y, x + 2, y + 2], fill=(58, 56, 54))
        self.tiles[T_PATH] = self._mk((46, 45, 44), path_detail, 67)

        # 水洼
        def water_detail(d, v, rng):
            d.ellipse([1, 3, TS - 2, TS - 3], fill=(24, 32, 46), outline=(40, 50, 66))
            d.line([(7, 12), (16, 12)], fill=(66, 82, 104))
            d.line([(11, 18), (21, 18)], fill=(52, 66, 88))
        self.tiles[T_WATER] = self._mk((44, 44, 50), water_detail, 71)

        # 楼梯
        def stair_detail(d, v, rng):
            for i in range(0, TS, 5):
                d.rectangle([0, i, TS - 1, i + 3], fill=(52, 50, 58), outline=(32, 31, 38))
        self.tiles[T_STAIR] = self._mk((44, 43, 50), stair_detail, 83)

        # 门洞
        def door_detail(d, v, rng):
            d.rectangle([0, 0, TS - 1, TS - 1], fill=(52, 40, 30))
            d.rectangle([2, 0, TS - 3, TS - 1], fill=(34, 33, 40))
            d.rectangle([4, 1, TS - 5, TS - 2], fill=(58, 56, 64))
        self.tiles[T_DOOR] = self._mk((52, 50, 58), door_detail, 97)

        # 窗户（外墙）
        def window_detail(d, v, rng):
            d.rectangle([0, 0, TS - 1, TS - 1], fill=(38, 36, 46))
            d.rectangle([2, 5, TS - 3, TS - 6], fill=(14, 22, 40), outline=(60, 60, 72))
            d.line([(TS // 2, 5), (TS // 2, TS - 6)], fill=(60, 60, 72))
            if v == 1:
                d.line([(5, 8), (12, 20)], fill=(30, 40, 62))
        self.tiles[T_WINDOW] = self._mk((38, 36, 46), window_detail, 101)

        # 栅栏
        def fence_detail(d, v, rng):
            d.rectangle([0, 0, TS - 1, TS - 1], fill=(20, 33, 22))
            for x in range(3, TS, 7):
                d.rectangle([x, 1, x + 2, TS - 2], fill=(66, 68, 78))
            d.rectangle([0, 6, TS - 1, 8], fill=(56, 58, 68))
            d.rectangle([0, 18, TS - 1, 20], fill=(56, 58, 68))
        self.tiles[T_FENCE] = self._mk((20, 33, 22), fence_detail, 109)

        # 校门（出口）
        def gate_detail(d, v, rng):
            d.rectangle([0, 0, TS - 1, TS - 1], fill=(52, 52, 58))
            d.rectangle([2, 0, TS - 3, TS - 1], outline=(150, 132, 84), width=2)
            for x in range(6, TS - 4, 6):
                d.line([(x, 3), (x, TS - 4)], fill=(122, 108, 74))
        self.tiles[T_GATE] = self._mk((58, 58, 64), gate_detail, 127)

        # 树
        def tree_detail(d, v, rng):
            d.rectangle([0, 0, TS - 1, TS - 1], fill=(19, 33, 21))
            d.rectangle([TS // 2 - 2, TS // 2, TS // 2 + 2, TS - 2], fill=(38, 28, 20))
            for (cx, cy, r) in ((9, 11, 8), (19, 9, 7), (14, 18, 9)):
                d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(15, 30, 19))
            d.ellipse([8, 6, 20, 16], fill=(23, 44, 27))
        self.tiles[T_TREE] = self._mk((19, 33, 21), tree_detail, 131)

        # 越界
        self.tiles[T_OUT] = self._mk((8, 9, 12), None, 137)

        # ---- 家具类：先画地板再叠物件 ----
        def on_floor(base_key, draw_obj):
            out = []
            for v in range(self.VARIANTS):
                floor = self.tiles[base_key][v].copy()
                d = ImageDraw.Draw(floor)
                draw_obj(d, v, rng)
                out.append(floor)
            return out

        def desk(d, v, rng):
            d.rectangle([2, 4, TS - 3, TS - 5], fill=(0, 0, 0))
            d.rectangle([3, 5, TS - 4, TS - 7], fill=(84, 60, 38), outline=(40, 28, 18))
            d.rectangle([5, 7, TS - 6, TS - 10], fill=(104, 76, 48))
            if v == 1:
                d.rectangle([8, 9, 18, 15], fill=(188, 184, 172))
        self.tiles[T_DESK] = on_floor(T_WOOD, desk)

        def shelf(d, v, rng):
            d.rectangle([1, 1, TS - 2, TS - 2], fill=(44, 30, 20), outline=(22, 15, 10))
            for y in (5, 12, 19):
                d.rectangle([3, y, TS - 4, y + 5], fill=(26, 18, 13))
                for i, x in enumerate(range(3, TS - 5, 3)):
                    col = [(110, 60, 58), (62, 78, 108), (96, 92, 66), (74, 96, 74)][(i + v + y) % 4]
                    d.rectangle([x, y, x + 2, y + 5], fill=col)
        self.tiles[T_SHELF] = on_floor(T_WOOD, shelf)

        def locker(d, v, rng):
            d.rectangle([1, 1, TS - 2, TS - 2], fill=(58, 70, 82), outline=(28, 34, 42))
            d.line([(TS // 2, 2), (TS // 2, TS - 3)], fill=(34, 42, 52))
            for x in (6, TS // 2 + 5):
                d.rectangle([x, 6, x + 5, 8], fill=(40, 50, 60))
                d.rectangle([x + 1, 14, x + 3, 18], fill=(196, 196, 200))
        self.tiles[T_LOCKER] = on_floor(T_CORR, locker)

        def piano(d, v, rng):
            d.polygon([(2, 6), (TS - 3, 3), (TS - 3, TS - 6), (2, TS - 3)], fill=(16, 15, 20))
            d.polygon([(4, 8), (TS - 6, 6), (TS - 6, 12), (4, 14)], fill=(30, 29, 36))
            d.rectangle([5, TS - 9, TS - 7, TS - 6], fill=(206, 202, 190))
            for x in range(6, TS - 8, 3):
                d.rectangle([x, TS - 9, x + 1, TS - 6], fill=(24, 23, 28))
        self.tiles[T_PIANO] = on_floor(T_WOOD, piano)

        def bed(d, v, rng):
            d.rectangle([2, 2, TS - 3, TS - 3], fill=(150, 152, 156), outline=(70, 72, 78))
            d.rectangle([4, 4, TS - 5, 11], fill=(196, 198, 200))
            d.rectangle([4, 13, TS - 5, TS - 5], fill=(126, 132, 142))
        self.tiles[T_BED] = on_floor(T_LAB, bed)

        def bench(d, v, rng):
            d.rectangle([1, 6, TS - 2, TS - 7], fill=(96, 100, 104), outline=(40, 42, 46))
            d.rectangle([3, 8, TS - 4, TS - 9], fill=(126, 130, 134))
            if v == 0:
                d.ellipse([8, 9, 14, 15], fill=(96, 158, 132))
        self.tiles[T_BENCH] = on_floor(T_LAB, bench)

        def spec(d, v, rng):
            d.rectangle([3, 3, TS - 4, TS - 4], fill=(52, 62, 60), outline=(24, 30, 30))
            d.rectangle([5, 5, TS - 6, TS - 6], fill=(126, 152, 142))
            d.ellipse([9, 9, 18, 18], fill=(168, 176, 150))
            d.ellipse([11, 11, 15, 16], fill=(88, 70, 74))
        self.tiles[T_SPEC] = on_floor(T_LAB, spec)

        def statue(d, v, rng):
            d.ellipse([7, 16, 21, 26], fill=(58, 58, 64))
            d.rectangle([11, 6, 17, 18], fill=(150, 150, 158))
            d.ellipse([10, 2, 18, 10], fill=(172, 172, 180))
            d.point([(12, 5), (16, 5)], fill=(20, 20, 24))
        self.tiles[T_STATUE] = on_floor(T_GRASS, statue)

        def box(d, v, rng):
            d.rectangle([3, 5, TS - 4, TS - 3], fill=(92, 68, 42), outline=(40, 28, 18))
            d.line([(3, 12), (TS - 4, 12)], fill=(58, 42, 26))
            d.line([(TS // 2, 5), (TS // 2, TS - 3)], fill=(58, 42, 26))
        self.tiles[T_BOX] = on_floor(T_CORR, box)

    # ---------- 角色与道具精灵 ----------
    def _build_sprites(self):
        S = TS
        # 玩家
        img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.ellipse([7, 20, 21, 27], fill=(0, 0, 0, 120))
        d.rectangle([10, 11, 18, 22], fill=(46, 58, 92))
        d.rectangle([9, 13, 11, 20], fill=(38, 48, 78))
        d.rectangle([17, 13, 19, 20], fill=(38, 48, 78))
        d.ellipse([10, 3, 18, 12], fill=(214, 186, 160))
        d.polygon([(9, 5), (19, 5), (18, 2), (10, 2)], fill=(28, 26, 34))
        d.point([(12, 8)], fill=(30, 28, 34))
        d.point([(16, 8)], fill=(30, 28, 34))
        self.sprites["player"] = img

        # 玩家朝向指示（手电筒）
        t = Image.new("RGBA", (S, S), (0, 0, 0, 0))
        d = ImageDraw.Draw(t)
        d.rectangle([18, 13, 26, 16], fill=(70, 70, 78))
        d.rectangle([25, 12, 27, 17], fill=(210, 210, 190))
        self.sprites["torch"] = t

        # 通行证碎片
        frag = Image.new("RGBA", (S, S), (0, 0, 0, 0))
        d = ImageDraw.Draw(frag)
        d.polygon([(8, 6), (21, 4), (23, 20), (10, 22), (6, 14)],
                  fill=(226, 214, 178, 255), outline=(120, 106, 74, 255))
        d.line([(10, 10), (19, 9)], fill=(120, 106, 74, 255))
        d.line([(10, 14), (19, 13)], fill=(120, 106, 74, 255))
        d.polygon([(8, 6), (13, 5), (11, 22), (6, 14)], fill=(198, 184, 148, 255))
        self.sprites["frag"] = frag

        # 电池
        bat = Image.new("RGBA", (S, S), (0, 0, 0, 0))
        d = ImageDraw.Draw(bat)
        d.rectangle([10, 8, 19, 22], fill=(196, 168, 48, 255), outline=(70, 58, 18, 255))
        d.rectangle([12, 5, 17, 8], fill=(120, 120, 128, 255))
        d.rectangle([10, 12, 19, 15], fill=(52, 46, 20, 255))
        self.sprites["battery"] = bat

        # 纸条
        note = Image.new("RGBA", (S, S), (0, 0, 0, 0))
        d = ImageDraw.Draw(note)
        d.rectangle([7, 8, 21, 21], fill=(206, 198, 172, 255), outline=(96, 90, 74, 255))
        for y in range(11, 20, 3):
            d.line([(9, y), (19, y)], fill=(110, 104, 88, 255))
        self.sprites["note"] = note

    # ---------- 光效与后处理 ----------
    def _build_fx(self):
        self.fx["amb"] = radial_gradient(330, (76, 84, 118), power=1.4)
        self.fx["item"] = radial_gradient(300, C_ITEMGLOW, power=1.5)
        self.fx["glow_frag"] = radial_gradient(116, C_ITEMGLOW, power=1.7)
        self.fx["glow_battery"] = radial_gradient(76, (150, 205, 120), power=1.85)
        self.fx["glow_note"] = radial_gradient(62, (168, 164, 142), power=1.95)
        self.fx["base_cone"] = cone_sprite(250, 27, C_TORCH)
        self._cone_cache = {}
        self._cone_keys = []

        self.fx["vignette"] = self._make_vignette()
        self.fx["grain"] = [self._make_grain(s) for s in (5, 91, 233)]

        # 惊吓脸
        self.fx["scare"] = self._make_scare()

    _CONE_SCALES = (0.72, 0.86, 1.0)

    def cone(self, angle_deg, scale=1.0):
        a = int(round(angle_deg / 12.0)) % 30
        sb = min(range(3), key=lambda i: abs(self._CONE_SCALES[i] - scale))
        key = (a, sb)
        c = self._cone_cache.get(key)
        if c is not None:
            return c
        img = self.fx["base_cone"]
        s = self._CONE_SCALES[sb]
        if s != 1.0:
            w = max(8, int(img.width * s))
            img = img.resize((w, w), Image.BILINEAR)
        img = img.rotate(-a * 12.0, resample=Image.BICUBIC)
        if len(self._cone_cache) >= 18:
            old = self._cone_keys.pop(0)
            self._cone_cache.pop(old, None)
        self._cone_cache[key] = img
        self._cone_keys.append(key)
        return img

    def _make_vignette(self):
        img = Image.new("L", (VW // 3, VH // 3), 0)
        d = ImageDraw.Draw(img)
        w, h = img.size
        d.ellipse([-w * 0.22, -h * 0.30, w * 1.22, h * 1.30], fill=255)
        img = img.filter(ImageFilter.GaussianBlur(w * 0.16))
        img = img.resize((VW, VH), Image.BILINEAR)
        out = Image.new("RGBA", (VW, VH), (0, 0, 0, 0))
        inv = ImageChops.invert(img).point(lambda p: int(p * 0.72))
        out.putalpha(inv)
        return out

    def _make_grain(self, seed):
        n = _noise(VW // 2, VH // 2, 196, 255, seed)
        n = n.resize((VW, VH), Image.NEAREST)
        return Image.merge("RGB", (n, n, n))

    def _make_scare(self):
        w, h = CW, CH
        img = Image.new("RGB", (w, h), (4, 4, 6))
        d = ImageDraw.Draw(img)
        cx, cy = w // 2, int(h * 0.52)
        d.ellipse([cx - 210, cy - 260, cx + 210, cy + 250], fill=(186, 180, 172))
        d.ellipse([cx - 210, cy - 260, cx + 210, cy + 250], outline=(58, 52, 54), width=5)
        d.pieslice([cx - 230, cy - 330, cx + 230, cy + 60], 180, 360, fill=(12, 12, 16))
        for i in range(-9, 10):
            d.line([(cx + i * 17, cy - 300), (cx + i * 21 + 6, cy - 40)], fill=(10, 10, 14), width=7)
        d.ellipse([cx - 128, cy - 96, cx - 30, cy + 6], fill=(14, 12, 14))
        d.ellipse([cx + 30, cy - 96, cx + 128, cy + 6], fill=(14, 12, 14))
        d.ellipse([cx - 100, cy - 74, cx - 62, cy - 34], fill=(226, 220, 210))
        d.ellipse([cx + 62, cy - 74, cx + 100, cy - 34], fill=(226, 220, 210))
        d.polygon([(cx - 92, cy + 92), (cx + 92, cy + 92), (cx + 44, cy + 214), (cx - 44, cy + 214)],
                  fill=(16, 12, 14))
        for x in range(cx - 84, cx + 84, 22):
            d.polygon([(x, cy + 92), (x + 14, cy + 92), (x + 7, cy + 126)], fill=(196, 192, 182))
        for _ in range(700):
            x = random.randint(0, w - 1)
            y = random.randint(0, h - 1)
            d.point([(x, y)], fill=(random.randint(0, 60),) * 3)
        img = img.filter(ImageFilter.GaussianBlur(0.6))
        return img


# --------------------------------------------------------------------------
# 地图
# --------------------------------------------------------------------------
ROOMS = [
    (4, 4, 6, 6, "配电室", "utility"),
    (12, 4, 18, 6, "广播室", "utility"),
    (20, 4, 28, 6, "档案室", "storage"),
    (34, 4, 42, 6, "值班室", "office"),
    (44, 4, 50, 6, "储物间", "storage"),
    (56, 4, 62, 6, "旧器材室", "storage"),

    (4, 12, 6, 16, "东侧楼梯间", "stairs"),
    (12, 12, 18, 16, "高一(3)班", "classroom"),
    (20, 12, 28, 16, "高二(1)班", "classroom"),
    (34, 12, 50, 16, "图书馆", "library"),
    (56, 12, 62, 16, "教师办公室", "office"),

    (4, 22, 6, 26, "卫生间", "utility"),
    (12, 22, 18, 26, "化学实验室", "lab"),
    (20, 22, 28, 26, "生物标本室", "specimen"),
    (34, 22, 50, 26, "音乐教室", "music"),
    (56, 22, 62, 26, "美术教室", "art"),

    (4, 32, 6, 36, "锅炉房通道", "stairs"),
    (12, 32, 18, 36, "校史陈列室", "museum"),
    (20, 32, 28, 36, "体育器材室", "storage"),
    (34, 32, 42, 36, "会议室", "office"),
    (44, 32, 50, 36, "舞蹈室", "dance"),
    (56, 32, 62, 36, "门卫室", "guard"),
]

BATTERY_SPOTS = [(16, 9), (36, 19), (58, 9), (9, 24), (24, 30), (46, 29),
                 (60, 19), (14, 24), (30, 14), (52, 34), (38, 34), (59, 34),
                 (20, 44), (31, 42)]

NOTE_SPOTS = [(16, 13), (15, 5), (24, 14), (40, 15), (59, 14), (15, 24),
              (42, 24), (15, 34), (38, 35), (60, 34)]

NOTES = [
    "「23:30 熄灯锁门，请勿留校。——总务处」",
    "「英语老师说月考考到第五单元。后面的话我睡着了，没听见。」",
    "「校规第七条：夜间不得独自留校。我不是自愿的，我是睡过头的。」",
    "「生物标本室晚上比白天吓人十倍，路过时千万别往里看。」",
    "「学长的经验：想出去就认准南边操场，校门就在跑道尽头。」",
    "「音乐教室的钢琴上刻着『想回家』。我想在旁边刻『想睡觉』。」",
    "「别在走廊上跑——值周老师留的纸条，虽然现在一个人都没有。」",
    "「体育老师把操场的钥匙藏进了门卫室。可他今晚根本没来上班。」",
    "「如果你在读这张纸条，说明你也被锁在里面了。别慌，往南走。」",
    "「锅炉房那条近道直通操场。那里的路灯从来没亮过，记得带手电。」",
]

PLAYER_START = (15, 14)


class GameMap:
    def __init__(self, seed=20261226):
        self.rng = random.Random(seed)
        self.w, self.h = MAP_W, MAP_H
        self.g = [[T_OUT] * MAP_W for _ in range(MAP_H)]
        self.rooms = []
        self.gate_tiles = []
        self._build()

    # --- 构建 ---
    def _build(self):
        g = self.g
        rng = self.rng

        # 1) 室外底面
        for y in range(39, 52):
            for x in range(2, 65):
                g[y][x] = T_GRASS

        # 2) 建筑内部先全部填墙
        for y in range(3, 39):
            for x in range(3, 64):
                g[y][x] = T_WALL

        # 3) 走廊
        for x in range(4, 63):
            for y in (8, 9, 10, 18, 19, 20, 28, 29, 30):
                g[y][x] = T_CORR
        for y in range(4, 38):
            for x in (8, 9, 10, 30, 31, 32, 52, 53, 54):
                g[y][x] = T_CORR

        # 4) 房间
        for (x0, y0, x1, y1, name, kind) in ROOMS:
            floor = T_WOOD
            if kind in ("lab", "specimen", "utility", "guard"):
                floor = T_LAB
            elif kind in ("stairs",):
                floor = T_STAIR
            elif kind == "dance":
                floor = T_LAB
            for y in range(y0, y1 + 1):
                for x in range(x0, x1 + 1):
                    g[y][x] = floor
            self.rooms.append({"x0": x0, "y0": y0, "x1": x1, "y1": y1,
                               "name": name, "kind": kind, "floor": floor,
                               "cx": (x0 + x1) / 2.0, "cy": (y0 + y1) / 2.0})

        # 5) 门洞
        for r in self.rooms:
            self._punch_doors(r)

        # 6) 家具
        for r in self.rooms:
            self._furnish(r)

        # 7) 走廊装饰：水洼
        for _ in range(46):
            x = rng.randint(4, 62)
            y = rng.choice([8, 9, 10, 18, 19, 20, 28, 29, 30] + list(range(4, 38)))
            if g[y][x] == T_CORR:
                g[y][x] = T_WATER

        # 8) 外墙窗户
        for x in range(6, 62, 5):
            if g[3][x] == T_WALL:
                g[3][x] = T_WINDOW
        for y in range(6, 37, 5):
            if g[y][3] == T_WALL:
                g[y][3] = T_WINDOW
            if g[y][63] == T_WALL:
                g[y][63] = T_WINDOW

        # 9) 出入口 & 室外路网
        for y in range(37, 44):
            for x in range(30, 33):
                g[y][x] = T_PATH if y >= 39 else T_CORR
        g[38][30] = g[38][31] = g[38][32] = T_DOOR
        for x in range(8, 34):
            g[43][x] = T_PATH
            g[44][x] = T_PATH
        for y in range(43, 52):
            for x in range(9, 12):
                g[y][x] = T_PATH

        # 操场跑道
        for x in range(20, 63):
            g[45][x] = T_PATH
            g[49][x] = T_PATH
        for y in range(45, 50):
            g[y][20] = T_PATH
            g[y][62] = T_PATH

        # 校门
        for x in range(2, 65):
            if g[51][x] != T_OUT:
                g[51][x] = T_FENCE
        for x in range(9, 12):
            g[51][x] = T_GATE
            self.gate_tiles.append((x, 51))
        for y in (0, 1, 2, 52):
            for x in range(0, MAP_W):
                g[y][x] = T_TREE
        for x in range(0, MAP_W):
            if x < 2 or x > 65:
                for y in range(3, 52):
                    g[y][x] = T_TREE
        for x in range(2, 65):
            g[52][x] = T_TREE
            g[0][x] = T_TREE

        # 雕像 & 水洼
        g[47][41] = T_STATUE
        for _ in range(40):
            x = rng.randint(3, 64)
            y = rng.randint(40, 50)
            if g[y][x] == T_GRASS and not self._near_path(x, y, 2):
                g[y][x] = T_WATER if rng.random() < 0.3 else T_GRASS

        # 树木（避开道路 3 格）
        for _ in range(210):
            x = rng.randint(3, 64)
            y = rng.randint(40, 50)
            if g[y][x] == T_GRASS and not self._near_path(x, y, 3):
                g[y][x] = T_TREE

        # 保证连通：清理挡住关键路径的树
        self._ensure_open()

    def _near_path(self, x, y, r):
        for dy in range(-r, r + 1):
            for dx in range(-r, r + 1):
                nx, ny = x + dx, y + dy
                if 0 <= nx < MAP_W and 0 <= ny < MAP_H:
                    if self.g[ny][nx] in (T_PATH, T_GATE, T_DOOR):
                        return True
        return False

    def _punch_doors(self, r):
        g = self.g
        x0, y0, x1, y1 = r["x0"], r["y0"], r["x1"], r["y1"]
        cands = []
        for x in range(x0, x1 + 1):
            if y1 + 1 < MAP_H and g[y1 + 1][x] == T_WALL and y1 + 2 < MAP_H and g[y1 + 2][x] in INDOOR_FLOOR:
                cands.append((x, y1 + 1))
            if y0 - 1 >= 0 and g[y0 - 1][x] == T_WALL and y0 - 2 >= 0 and g[y0 - 2][x] in INDOOR_FLOOR:
                cands.append((x, y0 - 1))
        for y in range(y0, y1 + 1):
            if x1 + 1 < MAP_W and g[y][x1 + 1] == T_WALL and x1 + 2 < MAP_W and g[y][x1 + 2] in INDOOR_FLOOR:
                cands.append((x1 + 1, y))
            if x0 - 1 >= 0 and g[y][x0 - 1] == T_WALL and x0 - 2 >= 0 and g[y][x0 - 2] in INDOOR_FLOOR:
                cands.append((x0 - 1, y))
        if not cands:
            return
        self.rng.shuffle(cands)
        chosen = [cands[0]]
        if len(cands) > 3 and self.rng.random() < 0.6:
            far = max(cands[1:], key=lambda c: abs(c[0] - chosen[0][0]) + abs(c[1] - chosen[0][1]))
            chosen.append(far)
        for (cx, cy) in chosen:
            g[cy][cx] = T_DOOR
            r.setdefault("doors", []).append((cx, cy))

    def _furnish(self, r):
        g = self.g
        x0, y0, x1, y1, kind = r["x0"], r["y0"], r["x1"], r["y1"], r["kind"]
        ix0, iy0, ix1, iy1 = x0 + 1, y0 + 1, x1 - 1, y1 - 1
        iw, ih = ix1 - ix0 + 1, iy1 - iy0 + 1
        rng = self.rng
        mid_y = (iy0 + iy1) // 2

        # 楼梯间：整间铺台阶，够宽才堆杂物
        if kind == "stairs":
            for y in range(y0, y1 + 1):
                for x in range(x0, x1 + 1):
                    g[y][x] = T_STAIR
            if iw >= 2 and ih >= 3:
                for y in range(iy0, iy1 + 1):
                    g[y][ix0] = T_BOX
            return

        if iw < 1 or ih < 1:
            return

        # 一格高的小房间：只摆两端，中间留通道
        if ih == 1:
            if kind in ("utility", "storage"):
                if iw >= 5:
                    g[iy0][ix0] = T_BOX
                    g[iy0][ix1] = T_LOCKER
                elif iw >= 2:
                    g[iy0][ix0] = T_BOX
            elif kind in ("office", "guard"):
                for x in range(ix0, ix1 + 1, 2):
                    g[iy0][x] = T_DESK
            return

        # 一格宽的窄房间：不放家具
        if iw == 1:
            return

        if kind in ("classroom", "office"):
            for y in range(iy0, iy1 + 1, 2):
                for x in range(ix0, ix1 + 1, 2):
                    g[y][x] = T_DESK
            if kind == "office" and ih >= 3:
                for x in range(ix0, ix1 + 1, 2):
                    g[iy0][x] = T_LOCKER
        elif kind == "library":
            for x in range(ix0, ix1 + 1, 3):
                for y in range(iy0, iy1 + 1):
                    if y != mid_y:
                        g[y][x] = T_SHELF
        elif kind == "storage":
            for x in range(ix0, ix1 + 1, 2):
                g[iy0][x] = T_LOCKER
                g[iy1][x] = T_BOX
            for y in range(iy0 + 1, iy1):
                for x in range(ix0 + 1, ix1):
                    if x % 2 == 0 and y % 2 == 0 and rng.random() < 0.5:
                        g[y][x] = T_BOX
        elif kind == "lab":
            for y in range(iy0, iy1 + 1, 2):
                for x in range(ix0, ix1):
                    g[y][x] = T_BENCH
        elif kind in ("specimen", "museum"):
            for y in range(iy0, iy1 + 1):
                for x in range(ix0, ix1 + 1):
                    if x % 2 == 0 and y % 2 == 0:
                        g[y][x] = T_SPEC if kind == "specimen" else T_BOX
        elif kind == "music":
            g[iy0][ix0] = T_PIANO
            if iw >= 2:
                g[iy0][ix0 + 1] = T_PIANO
            for y in range(iy0 + 1, iy1 + 1, 2):
                for x in range(ix0 + 3, ix1 + 1, 3):
                    g[y][x] = T_DESK
        elif kind == "art":
            for y in range(iy0, iy1 + 1):
                for x in range(ix0, ix1 + 1):
                    if x % 2 == 0 and y % 2 == 0:
                        g[y][x] = T_STATUE
        elif kind == "dance":
            for x in range(ix0, ix1 + 1, 2):
                g[iy0][x] = T_WINDOW
        elif kind == "guard":
            g[mid_y][ix0 + 1] = T_DESK
            if ih >= 3:
                for x in range(ix0, ix1 + 1, 2):
                    g[iy0][x] = T_LOCKER
        elif kind == "utility":
            for x in range(ix0, ix1 + 1, 2):
                g[iy0][x] = T_BOX
                g[iy1][x] = T_LOCKER

    # --- 查询 ---
    def tile(self, tx, ty):
        if 0 <= tx < MAP_W and 0 <= ty < MAP_H:
            return self.g[ty][tx]
        return T_OUT

    def blocked(self, tx, ty):
        return self.tile(tx, ty) in BLOCKING

    def sight_blocked(self, tx, ty):
        return self.tile(tx, ty) in SIGHT_BLOCK

    def room_at(self, tx, ty):
        for r in self.rooms:
            if r["x0"] <= tx <= r["x1"] and r["y0"] <= ty <= r["y1"]:
                return r
        if self.tile(tx, ty) == T_GATE:
            return {"name": "校门口"}
        if 39 <= ty <= 51:
            return {"name": "操场"}
        if self.tile(tx, ty) in (T_CORR, T_WATER, T_DOOR):
            return {"name": "走廊"}
        return {"name": "校外"}

    def los(self, x0, y0, x1, y1):
        dx, dy = x1 - x0, y1 - y0
        n = int(max(abs(dx), abs(dy)) * 3) + 1
        for i in range(1, n):
            t = i / n
            tx = int((x0 + dx * t) // TS)
            ty = int((y0 + dy * t) // TS)
            if self.sight_blocked(tx, ty):
                return False
        return True

    def bfs(self, sx, sy, tx, ty):
        if self.blocked(tx, ty):
            return None
        start = (int(sx), int(sy))
        goal = (int(tx), int(ty))
        if start == goal:
            return [goal]
        from collections import deque
        q = deque([start])
        prev = {start: None}
        while q:
            cx, cy = q.popleft()
            if (cx, cy) == goal:
                break
            for nx, ny in ((cx + 1, cy), (cx - 1, cy), (cx, cy + 1), (cx, cy - 1)):
                if 0 <= nx < MAP_W and 0 <= ny < MAP_H and (nx, ny) not in prev:
                    if not self.blocked(nx, ny):
                        prev[(nx, ny)] = (cx, cy)
                        q.append((nx, ny))
        if goal not in prev:
            return None
        path = []
        cur = goal
        while cur is not None:
            path.append(cur)
            cur = prev[cur]
        path.reverse()
        return path

    def reachable_set(self, sx, sy):
        from collections import deque
        seen = {(sx, sy)}
        q = deque([(sx, sy)])
        while q:
            cx, cy = q.popleft()
            for nx, ny in ((cx + 1, cy), (cx - 1, cy), (cx, cy + 1), (cx, cy - 1)):
                if 0 <= nx < MAP_W and 0 <= ny < MAP_H and (nx, ny) not in seen:
                    if not self.blocked(nx, ny):
                        seen.add((nx, ny))
                        q.append((nx, ny))
        return seen

    def _ensure_open(self):
        """保证出生点能到达校门；不通就清掉挡路的树/水。"""
        targets = [PLAYER_START] + self.gate_tiles
        for _ in range(6):
            reach = self.reachable_set(*PLAYER_START)
            bad = [t for t in targets if t not in reach]
            if not bad:
                return True
            for (tx, ty) in bad:
                path = self._carve_hint(reach, (tx, ty))
                if path:
                    for (px, py) in path:
                        t = self.g[py][px]
                        if t in (T_TREE, T_WATER, T_STATUE, T_FENCE):
                            self.g[py][px] = T_PATH if ty >= 39 else T_CORR
                    reach = self.reachable_set(*PLAYER_START)
        return all(t in self.reachable_set(*PLAYER_START) for t in targets)

    def _carve_hint(self, reach, target):
        """从 reach 里找离 target 最近的点，走直线连过去。"""
        best = min(reach, key=lambda p: abs(p[0] - target[0]) + abs(p[1] - target[1]))
        cells = []
        x, y = best
        tx, ty = target
        while (x, y) != (tx, ty):
            if x < tx:
                x += 1
            elif x > tx:
                x -= 1
            elif y < ty:
                y += 1
            elif y > ty:
                y -= 1
            cells.append((x, y))
        return cells


# --------------------------------------------------------------------------
# 世界（纯逻辑，可在无界面下运行）
# --------------------------------------------------------------------------
class Actor:
    __slots__ = ("x", "y", "r", "facing", "speed")

    def __init__(self, tx, ty, r=8):
        self.x = tx * TS + TS / 2.0
        self.y = ty * TS + TS / 2.0
        self.r = r
        self.facing = 0.0
        self.speed = 0.0


DIFF = {
    "normal":   {"time": 900.0, "fear": 1.0, "battery": 0.75, "label": "轻松"},
    "nightmare": {"time": 600.0, "fear": 1.45, "battery": 1.0, "label": "赶时间"},
}

AMBIENT_LINES = [
    "某处的门被风猛地关上了。",
    "走廊的声控灯闪了一下，又灭了。",
    "夜风翻动课桌上没写完的卷子，沙沙作响。",
    "小卖部冰柜的嗡嗡声在空楼里格外清楚。",
    "你听见自己的脚步声，在空走廊里回响得很大。",
    "广播滋啦响了一声，又归于安静——只是电流声。",
    "安全出口的绿灯在黑暗里亮着，是今晚唯一的光。",
    "楼道窗户没关严，夜风一直往里灌。",
    "远处操场的旗杆被风吹得叮当作响。",
    "你想起英语作业还压在课桌里——算了，明天再说。",
]


class World:
    def __init__(self, difficulty="normal", seed=20261226):
        self.diff = DIFF[difficulty]
        self.dkey = difficulty
        self.map = GameMap(seed)
        self.rng = random.Random(seed ^ 0x5f3a)

        self.player = Actor(*PLAYER_START, r=8)

        self.items = []
        for (tx, ty) in BATTERY_SPOTS:
            self.items.append({"kind": "battery", "tx": tx, "ty": ty, "taken": False})
        for i, (tx, ty) in enumerate(NOTE_SPOTS):
            self.items.append({"kind": "note", "tx": tx, "ty": ty, "idx": i, "taken": False})
        # 清理落在墙里的道具
        for it in self.items:
            if self.map.blocked(it["tx"], it["ty"]):
                self._nudge(it)

        self.batteries_taken = 0
        self.battery = 100.0
        self.stamina = 100.0
        self.fear = 0.0
        self.torch = True
        self.crouch = False
        self.time_left = self.diff["time"]
        self.elapsed = 0.0
        self.state = "play"          # play / dead / win
        self.death = ""
        self.death_kind = ""

        self.msgs = []               # (text, born, life, color)
        self.explored = bytearray(MAP_W * MAP_H)
        self.shake = 0.0
        self.flicker = 1.0
        self.flick_t = 0.0
        self.event_t = 6.0
        self.step_t = 0.0
        self.beat_t = 0.0
        self.drone_t = 0.0
        self.wind_t = 0.0
        self.room_name = ""
        self.room_t = 0.0
        self.scare_t = 0.0
        self.notes_read = set()
        self.sprint_lock = 0.0

        self.say("英语晚自习你睡了过去，再睁眼已是凌晨 2 点——全校停电，空无一人。", 8.0, C_TEXT)
        self.say("赶在天亮前，从操场南端的校门溜出去，回寝室睡觉。", 7.0, C_TEXT)
        self.say("鼠标移动 · Shift 奔跑 · Ctrl 蹲下 · F 手电 · Tab 地图 · M 静音", 9.0, C_DIM)

    # ---------- 工具 ----------
    def _nudge(self, it):
        for r in range(1, 6):
            for dy in range(-r, r + 1):
                for dx in range(-r, r + 1):
                    nx, ny = it["tx"] + dx, it["ty"] + dy
                    if 0 <= nx < MAP_W and 0 <= ny < MAP_H and not self.map.blocked(nx, ny):
                        it["tx"], it["ty"] = nx, ny
                        return

    def say(self, text, life=4.5, color=None):
        self.msgs.append({"text": text, "t": 0.0, "life": life,
                          "color": color or C_TEXT})
        if len(self.msgs) > 4:
            self.msgs.pop(0)

    def collides(self, x, y, r):
        for ox, oy in ((-r, -r), (r, -r), (-r, r), (r, r), (0, -r), (0, r), (-r, 0), (r, 0)):
            tx = int((x + ox) // TS)
            ty = int((y + oy) // TS)
            if self.map.blocked(tx, ty):
                return True
        return False

    def tile_speed(self, x, y):
        return SLOWDOWN.get(self.map.tile(int(x // TS), int(y // TS)), 1.0)

    def px(self, tx):
        return tx * TS + TS / 2.0

    # ---------- 主更新 ----------
    def step(self, dt, keys, audio=None, move_vec=None):
        if self.state != "play":
            self.scare_t = max(0.0, self.scare_t - dt)
            return

        self.elapsed += dt
        self.time_left -= dt
        if self.time_left <= 0:
            self.time_left = 0
            self.die("天亮了。值周老师推开教学楼大门，和你面面相觑。", "time", audio)
            return

        p = self.player
        # ---- 输入 ----
        mx = my = 0.0
        if move_vec is not None:
            # 鼠标跟随：方向向量由 App 提供（光标处于死区时为零向量）
            mx, my = move_vec
        if mx == 0.0 and my == 0.0:
            # 键盘作为备用操作（selftest / guitest 也走此分支）
            if "w" in keys or "Up" in keys:
                my -= 1
            if "s" in keys or "Down" in keys:
                my += 1
            if "a" in keys or "Left" in keys:
                mx -= 1
            if "d" in keys or "Right" in keys:
                mx += 1
        sprint = ("Shift_L" in keys or "Shift_R" in keys) and self.stamina > 1.0
        self.crouch = ("Control_L" in keys or "Control_R" in keys)

        moving = (mx != 0 or my != 0)
        if moving:
            L = math.hypot(mx, my)
            mx /= L
            my /= L
        base = 120.0
        if self.crouch:
            base = 64.0
            sprint = False
        if sprint and moving:
            base = 182.0
        spd = base * self.tile_speed(p.x, p.y)
        p.speed = spd if moving else 0.0

        if moving:
            p.facing = math.atan2(my, mx)
            nx = p.x + mx * spd * dt
            if not self.collides(nx, p.y, p.r):
                p.x = nx
            ny = p.y + my * spd * dt
            if not self.collides(p.x, ny, p.r):
                p.y = ny

        # 体力
        if sprint and moving:
            self.stamina = max(0.0, self.stamina - 23.0 * dt)
            self.sprint_lock = 0.9
        else:
            self.sprint_lock = max(0.0, self.sprint_lock - dt)
            if self.sprint_lock <= 0:
                self.stamina = min(100.0, self.stamina + (9.0 if moving else 15.0) * dt)

        # 手电
        if self.torch and self.battery > 0:
            self.battery = max(0.0, self.battery - self.diff["battery"] * dt)
            if self.battery <= 0:
                self.torch = False
                self.say("手电没电了。黑暗贴了上来。", 4.0, C_WARN)
                if audio:
                    audio.play("creak", 0.5)
            elif self.battery < 18 and self.rng.random() < dt * 1.6:
                self.say("手电筒的光开始不稳定地闪动……", 2.2, C_DIM)

        # 探索
        ptx, pty = int(p.x // TS), int(p.y // TS)
        rad = 6 if self.torch else 3
        for dy in range(-rad, rad + 1):
            for dx in range(-rad, rad + 1):
                if dx * dx + dy * dy <= rad * rad:
                    tx, ty = ptx + dx, pty + dy
                    if 0 <= tx < MAP_W and 0 <= ty < MAP_H:
                        self.explored[ty * MAP_W + tx] = 1

        rn = self.map.room_at(ptx, pty).get("name", "")
        if rn != self.room_name:
            self.room_name = rn
            self.room_t = 2.6

        # ---- 道具 ----
        for it in self.items:
            if it["taken"]:
                continue
            ix, iy = self.px(it["tx"]), self.px(it["ty"])
            if abs(ix - p.x) < 17 and abs(iy - p.y) < 17:
                it["taken"] = True
                self._take(it, audio)

        # ---- 校门 ----
        if self.map.tile(ptx, pty) == T_GATE:
            self.state = "win"
            if audio:
                audio.stop_ambient()
                audio.play("win", 0.8)
            return

        # ---- 理智（深夜独自待在漆黑的校园里，越想越怕）----
        dark = not (self.torch and self.battery > 0)
        gain = 1.1 * self.diff["fear"] if dark else -5.0
        self.fear = max(0.0, min(100.0, self.fear + gain * dt))
        if self.fear >= 100.0:
            self.die("无边的黑暗和死寂压垮了你。你缩在墙角不敢动弹，一直熬到了天亮。",
                     "fear", audio)
            return

        # ---- 音效节拍 ----
        if audio:
            self.beat_t -= dt
            if self.beat_t <= 0:
                if self.fear > 62:
                    audio.play("heartbeat", min(0.9, 0.35 + self.fear / 140.0))
                    self.beat_t = 0.62
                elif self.fear > 34:
                    audio.play("heartbeat", 0.30)
                    self.beat_t = 1.05
                else:
                    self.beat_t = 0.5
            self.drone_t -= dt
            if self.drone_t <= 0:
                audio.play("drone", 0.30 + (self.fear / 100.0) * 0.22, loops=1)
                self.drone_t = 9.0
            self.wind_t -= dt
            if self.wind_t <= 0 and pty >= 39:
                audio.play("wind", 0.30)
                self.wind_t = 7.0
            if moving:
                self.step_t -= dt * (1.7 if sprint else 1.0)
                if self.step_t <= 0:
                    audio.play("step", 0.24 if not self.crouch else 0.10)
                    self.step_t = 0.42

        # ---- 随机氛围事件 ----
        self.event_t -= dt
        if self.event_t <= 0:
            self.event_t = self.rng.uniform(14.0, 30.0)
            self._ambient_event(audio)

        # ---- 闪烁 / 震动 ----
        self.flick_t -= dt
        if self.flick_t <= 0:
            self.flick_t = self.rng.uniform(0.05, 0.35)
            if self.battery < 20:
                self.flicker = self.rng.uniform(0.45, 1.0)
            else:
                self.flicker = self.rng.uniform(0.88, 1.0)
        self.shake = max(0.0, self.shake - dt * 3.2)
        self.scare_t = max(0.0, self.scare_t - dt)

        for m in self.msgs:
            m["t"] += dt
        self.msgs = [m for m in self.msgs if m["t"] < m["life"]]

    def _take(self, it, audio):
        if it["kind"] == "battery":
            self.batteries_taken += 1
            self.battery = min(100.0, self.battery + 46.0)
            if not self.torch:
                self.torch = True
            if audio:
                audio.play("pickup", 0.6)
            self.say("找到一节电池。手电重新亮了起来。", 3.0, C_GOOD)
        else:
            if it["idx"] not in self.notes_read:
                self.notes_read.add(it["idx"])
                self.say(NOTES[it["idx"] % len(NOTES)], 6.5, (186, 178, 156))
            if audio:
                audio.play("creak", 0.4)

    def _ambient_event(self, audio):
        r = self.rng.random()
        if r < 0.40:
            self.say(self.rng.choice(AMBIENT_LINES), 4.0, C_DIM)
            if audio:
                audio.play("whisper", 0.34)
        elif r < 0.62:
            if audio:
                audio.play("bang", 0.55)
            self.shake = 0.35
            self.say("砰——！风把哪扇门狠狠带上了，吓得你一激灵。", 3.4, C_DIM)
        elif r < 0.82:
            if audio:
                audio.play("creak", 0.42)
        else:
            if audio:
                audio.play("creak", 0.30)
            self.say("墙里的水管咕噜响了两声，又安静了下去。", 3.6, C_DIM)

    def die(self, text, kind, audio):
        if self.state != "play":
            return
        self.state = "dead"
        self.death = text
        self.death_kind = kind
        self.scare_t = 0.0
        if audio:
            audio.stop_ambient()
            audio.play("growl", 0.7)


# --------------------------------------------------------------------------
# 渲染
# --------------------------------------------------------------------------
class Renderer:
    def __init__(self, art, gmap):
        self.art = art
        self.map = gmap
        self.big = self._render_map()
        self.bw, self.bh = self.big.size
        self.grain_i = 0
        self.grain_t = 0.0
        self.minimap = self._render_minimap()

    def _render_map(self):
        img = Image.new("RGB", (MAP_W * TS, MAP_H * TS), (8, 9, 12))
        tiles = self.art.tiles
        rng = random.Random(4242)
        for y in range(MAP_H):
            for x in range(MAP_W):
                t = self.map.g[y][x]
                vs = tiles.get(t)
                if not vs:
                    vs = tiles[T_OUT]
                img.paste(vs[rng.randrange(len(vs))], (x * TS, y * TS))
        return img

    def _render_minimap(self):
        mm = Image.new("RGB", (MAP_W, MAP_H), (6, 7, 10))
        px = mm.load()
        for y in range(MAP_H):
            for x in range(MAP_W):
                t = self.map.g[y][x]
                if t in (T_WALL, T_WINDOW, T_OUT):
                    px[x, y] = (40, 42, 52)
                elif t == T_FENCE:
                    px[x, y] = (54, 58, 66)
                elif t == T_TREE:
                    px[x, y] = (14, 24, 16)
                elif t == T_GATE:
                    px[x, y] = (196, 168, 76)
                elif t in (T_GRASS, T_WATER):
                    px[x, y] = (18, 28, 20)
                elif t == T_PATH:
                    px[x, y] = (46, 44, 42)
                else:
                    px[x, y] = (66, 62, 58)
                if t in BLOCKING and t not in (T_WALL, T_WINDOW, T_OUT, T_TREE, T_FENCE):
                    px[x, y] = (52, 46, 42)
        return mm.resize((MAP_W * 3, MAP_H * 3), Image.NEAREST)

    # ---- 世界画面 ----
    def draw_world(self, w, show_map=False):
        art = self.art
        p = w.player
        cx = p.x - VW / 2.0
        cy = p.y - VH / 2.0
        if w.shake > 0:
            s = w.shake * 9
            cx += random.uniform(-s, s)
            cy += random.uniform(-s, s)
        cx = max(0, min(self.bw - VW, cx))
        cy = max(0, min(self.bh - VH, cy))
        ix, iy = int(cx), int(cy)

        frame = self.big.crop((ix, iy, ix + VW, iy + VH)).convert("RGB").point(LIFT_LUT)

        # ---- 光照贴图 ----
        light = Image.new("RGB", (VW, VH), C_AMBIENT)
        px_s, py_s = p.x - ix, p.y - iy

        amb = art.fx["amb"]
        ar = amb.width // 2
        paste_clipped(light, amb, int(px_s - ar), int(py_s - ar))

        # 道具微光
        glowmap = {"frag": art.fx["glow_frag"],
                   "battery": art.fx["glow_battery"],
                   "note": art.fx["glow_note"]}
        for it in w.items:
            if it["taken"]:
                continue
            sx, sy = it["tx"] * TS + TS / 2 - ix, it["ty"] * TS + TS / 2 - iy
            if -60 < sx < VW + 60 and -60 < sy < VH + 60:
                g2 = glowmap[it["kind"]]
                gr = g2.width // 2
                paste_clipped(light, g2, int(sx - gr), int(sy - gr))

        # 手电锥光
        flick = 1.0
        if w.torch and w.battery > 0:
            ang = math.degrees(p.facing)
            cone = art.cone(ang, 0.72 + 0.28 * w.flicker)
            cr = cone.width // 2
            paste_clipped(light, cone, int(px_s - cr), int(py_s - cr))
            flick = 0.62 + 0.38 * w.flicker

        if flick < 0.985:
            lv = int(255 * flick)
            light = ImageChops.multiply(light, Image.new("RGB", (VW, VH), (lv, lv, lv)))

        frame = ImageChops.multiply(frame, light)

        # ---- 精灵（受光后再叠一层自发光，保证看得清） ----
        frame = frame.convert("RGBA")

        # 道具
        for it in w.items:
            if it["taken"]:
                continue
            sx, sy = it["tx"] * TS + TS / 2 - ix, it["ty"] * TS + TS / 2 - iy
            if -TS < sx < VW + TS and -TS < sy < VH + TS:
                if it["kind"] == "frag":
                    spr = art.sprites["frag"]
                    bob = math.sin(w.elapsed * 3 + it["tx"]) * 2
                    paste_clipped(frame, spr, int(sx - TS / 2), int(sy - TS / 2 + bob))
                elif it["kind"] == "battery":
                    paste_clipped(frame, art.sprites["battery"],
                                  int(sx - TS / 2), int(sy - TS / 2))
                else:
                    paste_clipped(frame, art.sprites["note"], int(sx - TS / 2), int(sy - TS / 2))

        # 玩家
        pspr = art.sprites["player"]
        paste_clipped(frame, pspr, int(px_s - TS / 2), int(py_s - TS / 2))
        if w.torch and w.battery > 0:
            t = art.sprites["torch"].rotate(-math.degrees(p.facing), expand=True,
                                            resample=Image.BICUBIC)
            paste_clipped(frame, t, int(px_s - t.width / 2), int(py_s - t.height / 2))

        frame = frame.convert("RGB")

        # ---- 后处理 ----
        if w.fear > 38:
            k = min(0.42, (w.fear - 38) / 150.0)
            red = ImageChops.multiply(frame, Image.new("RGB", frame.size, (255, 74, 66)))
            frame = Image.blend(frame, red, k)

        self.grain_t += 1
        if self.grain_t % 3 == 0:
            self.grain_i = (self.grain_i + 1) % len(art.fx["grain"])
        frame = ImageChops.multiply(frame, art.fx["grain"][self.grain_i])

        paste_clipped(frame, art.fx["vignette"], 0, 0)

        return frame, (ix, iy)

    def _light_at(self, light, x, y):
        try:
            xi, yi = int(x), int(y)
            if 0 <= xi < light.width and 0 <= yi < light.height:
                return sum(light.getpixel((xi, yi))) // 3
        except Exception:
            pass
        return 0

    # ---- HUD ----
    def draw_hud(self, img, w):
        d = ImageDraw.Draw(img, "RGBA")
        y0 = VH
        d.rectangle([0, y0, CW, CH], fill=C_HUD_BG)
        d.line([(0, y0), (CW, y0)], fill=(38, 40, 50), width=2)

        f16 = load_font(16)
        f13 = load_font(13)
        f22 = load_font(22, bold=True)
        f18 = load_font(18, bold=True)

        # 纸条
        notes_got = len(w.notes_read)
        notes_total = len(NOTE_SPOTS)
        d.text((18, y0 + 12), "捡到的纸条", font=f13, fill=C_DIM)
        for i in range(notes_total):
            x = 18 + i * 16
            got = i < notes_got
            d.rectangle([x, y0 + 33, x + 12, y0 + 53],
                        fill=(226, 214, 178) if got else (34, 36, 44),
                        outline=(120, 106, 74) if got else (58, 60, 70))
        d.text((18, y0 + 64), "%d / %d" % (notes_got, notes_total), font=f18,
               fill=C_GOOD if notes_got >= notes_total else C_TEXT)

        # 电量
        bx = 190
        d.text((bx, y0 + 12), "手电电量", font=f13, fill=C_DIM)
        d.rectangle([bx, y0 + 32, bx + 150, y0 + 50], outline=(70, 72, 84), width=2)
        d.rectangle([bx + 150, y0 + 37, bx + 156, y0 + 45], fill=(70, 72, 84))
        bw = int(146 * max(0.0, w.battery) / 100.0)
        col = C_GOOD if w.battery > 45 else ((226, 186, 74) if w.battery > 18 else C_WARN)
        if bw > 0:
            d.rectangle([bx + 2, y0 + 34, bx + 2 + bw, y0 + 48], fill=col)
        d.text((bx, y0 + 58), ("开着" if w.torch and w.battery > 0 else "关闭") +
               ("  [F]" if True else ""), font=f13,
               fill=C_DIM)

        # 体力
        sx = 372
        d.text((sx, y0 + 12), "体力", font=f13, fill=C_DIM)
        d.rectangle([sx, y0 + 32, sx + 130, y0 + 46], outline=(70, 72, 84), width=2)
        sw = int(126 * w.stamina / 100.0)
        if sw > 0:
            d.rectangle([sx + 2, y0 + 34, sx + 2 + sw, y0 + 44], fill=(110, 168, 200))
        d.text((sx, y0 + 52), "Shift 奔跑 · Ctrl 潜行", font=f13, fill=C_DIM)

        # 理智
        fx = 534
        d.text((fx, y0 + 12), "理智", font=f13, fill=C_DIM)
        d.rectangle([fx, y0 + 32, fx + 150, y0 + 50], outline=(70, 72, 84), width=2)
        fw = int(146 * w.fear / 100.0)
        if fw > 0:
            pulse = 0.75 + 0.25 * math.sin(w.elapsed * (3 + w.fear / 14.0))
            fc = (int(226 * pulse), int(58 * pulse), int(52 * pulse))
            d.rectangle([fx + 2, y0 + 34, fx + 2 + fw, y0 + 48], fill=fc)
        st = "平稳" if w.fear < 30 else ("不安" if w.fear < 55 else ("惊惧" if w.fear < 80 else "崩溃边缘"))
        d.text((fx, y0 + 58), st, font=f13, fill=C_WARN if w.fear > 55 else C_DIM)

        # 时间
        tx = 716
        m, s = divmod(int(w.time_left), 60)
        d.text((tx, y0 + 12), "距离天亮", font=f13, fill=C_DIM)
        low = w.time_left < 90
        d.text((tx, y0 + 28), "%02d:%02d" % (m, s), font=f22,
               fill=C_WARN if low else C_TEXT)
        d.text((tx, y0 + 62), DIFF[w.dkey]["label"] + "难度", font=f13, fill=C_DIM)

        # 位置 & 状态
        d.text((868, y0 + 12), "位置", font=f13, fill=C_DIM)
        d.text((868, y0 + 30), w.room_name or "—", font=f18, fill=C_TEXT)
        d.text((868, y0 + 60), "目标：从校门溜出去", font=f13, fill=C_DIM)

        # 字幕
        self._draw_msgs(img, w, d)

    def _draw_msgs(self, img, w, d):
        f = load_font(17)
        y = VH - 30
        for m in reversed(w.msgs[-3:]):
            age = m["t"] / m["life"]
            alpha = 255
            if age < 0.12:
                alpha = int(255 * age / 0.12)
            elif age > 0.72:
                alpha = int(255 * (1 - age) / 0.28)
            alpha = max(0, min(255, alpha))
            if alpha <= 4:
                continue
            txt = m["text"]
            bb = d.textbbox((0, 0), txt, font=f)
            twd = bb[2] - bb[0]
            x = (VW - twd) // 2
            c = m["color"]
            d.rectangle([x - 12, y - 4, x + twd + 12, y + 24],
                        fill=(6, 7, 10, int(alpha * 0.62)))
            d.text((x, y), txt, font=f, fill=tuple(c) + (alpha,))
            y -= 30

        if w.room_t > 0:
            w.room_t -= 1.0 / FPS
            f2 = load_font(26, bold=True)
            a = int(255 * min(1.0, w.room_t / 1.2))
            txt = w.room_name
            bb = d.textbbox((0, 0), txt, font=f2)
            x = (VW - (bb[2] - bb[0])) // 2
            d.text((x + 1, 27), txt, font=f2, fill=(0, 0, 0, a))
            d.text((x, 26), txt, font=f2, fill=(226, 220, 200, a))

    def draw_minimap(self, img, w):
        mm = self.minimap.copy()
        mask = Image.new("L", (MAP_W, MAP_H), 0)
        mp = mask.load()
        ex = w.explored
        for y in range(MAP_H):
            base = y * MAP_W
            for x in range(MAP_W):
                if ex[base + x]:
                    mp[x, y] = 255
        mask = mask.resize((MAP_W * 3, MAP_H * 3), Image.NEAREST)
        dark = Image.new("RGB", mm.size, (5, 6, 9))
        shown = Image.composite(mm, dark, mask)
        d = ImageDraw.Draw(shown)
        # 玩家
        pxm = int(w.player.x / TS * 3)
        pym = int(w.player.y / TS * 3)
        d.ellipse([pxm - 4, pym - 4, pxm + 4, pym + 4], fill=(120, 220, 255),
                  outline=(255, 255, 255))
        # 校门（探索到后才在图上标出）
        gate_seen = [g for g in self.map.gate_tiles if ex[g[1] * MAP_W + g[0]]]
        if gate_seen:
            gx = sum(g[0] for g in gate_seen) / len(gate_seen) * 3 + 1.5
            gy = sum(g[1] for g in gate_seen) / len(gate_seen) * 3 + 1.5
            d.ellipse([gx - 5, gy - 5, gx + 5, gy + 5],
                      outline=(126, 200, 148), width=2)

        box = (VW - mm.width - 18, 18)
        d2 = ImageDraw.Draw(img)
        d2.rectangle([box[0] - 7, box[1] - 7, box[0] + mm.width + 6, box[1] + mm.height + 22],
                     fill=(8, 9, 13), outline=(70, 72, 84))
        img.paste(shown, box)
        d2.text((box[0], box[1] + mm.height + 5), "校园平面图  [Tab]",
                font=load_font(13), fill=C_DIM)


# --------------------------------------------------------------------------
# 应用
# --------------------------------------------------------------------------
_KEY_MAP = {
    pygame.K_w: "w", pygame.K_a: "a", pygame.K_s: "s", pygame.K_d: "d",
    pygame.K_UP: "Up", pygame.K_DOWN: "Down",
    pygame.K_LEFT: "Left", pygame.K_RIGHT: "Right",
    pygame.K_LSHIFT: "Shift_L", pygame.K_RSHIFT: "Shift_R",
    pygame.K_LCTRL: "Control_L", pygame.K_RCTRL: "Control_R",
    pygame.K_TAB: "Tab",
}


class App:
    def __init__(self):
        pygame.display.init()
        self.disp = pygame.display.set_mode((CW, CH))
        pygame.display.set_caption(TITLE)
        self.clock = pygame.time.Clock()

        self.audio = Audio()
        self.art = Art()
        try:
            ico = self.art.sprites["frag"].resize((32, 32), Image.LANCZOS)
            self._icon = pygame.image.fromstring(ico.tobytes(), (32, 32), "RGBA")
            pygame.display.set_icon(self._icon)
        except Exception:
            pass

        self.keys = set()
        self.screen = "menu"
        self.sel = 0
        self.difficulty = "normal"
        self.world = None
        self.rend = None
        self.frame = None
        self.running = True
        self.last = time.perf_counter()
        self.jumpscare = 0.0
        self.menu_t = 0.0
        self.bg_menu = self._menu_bg()

    # ---------- 菜单背景 ----------
    def _menu_bg(self):
        img = Image.new("RGB", (CW, CH), (5, 6, 9))
        d = ImageDraw.Draw(img)
        rng = random.Random(7)
        # 走廊透视
        vx, vy = CW // 2, int(CH * 0.46)
        for i in range(26):
            t = i / 26.0
            w = int(40 + (CW * 0.9) * (1 - t))
            h = int(30 + (CH * 1.1) * (1 - t))
            c = int(10 + 26 * t)
            d.rectangle([vx - w // 2, vy - h // 2, vx + w // 2, vy + h // 2],
                        outline=(c, c, c + 6))
        for i in range(9):
            x = int(vx - 380 + i * 95)
            d.line([(x, CH), (vx + (x - vx) // 5, vy)], fill=(22, 22, 28), width=3)
        # 走廊尽头的安全出口指示灯
        d.rectangle([vx - 14, vy - 8, vx + 14, vy + 6], fill=(26, 78, 50))
        d.rectangle([vx - 12, vy - 6, vx + 12, vy + 4], outline=(96, 190, 128))
        img = img.filter(ImageFilter.GaussianBlur(1.1))
        for _ in range(2600):
            x, y = rng.randint(0, CW - 1), rng.randint(0, CH - 1)
            d.point([(x, y)], fill=(rng.randint(0, 26),) * 3)
        vg = self.art.fx["vignette"]
        tmp = img.convert("RGBA")
        paste_clipped(tmp, vg, 0, 0)
        return tmp.convert("RGB")

    # ---------- 输入 ----------
    def poll_keys(self):
        ks = pygame.key.get_pressed()
        out = set()
        for k, name in _KEY_MAP.items():
            if ks[k]:
                out.add(name)
        return out

    # ---------- 鼠标跟随 ----------
    MOUSE_DEADZONE = 28.0

    def _mouse_move_vec(self):
        """返回主角指向鼠标光标的单位方向向量。

        相机与 Renderer.draw_world 保持同一套钳制逻辑，
        因此能把光标的屏幕坐标换算成世界方向。
        光标离主角足够近（死区内）时返回零向量，主角停下。
        """
        w = self.world
        if w is None or w.state != "play":
            return None
        p = w.player
        camx = max(0.0, min(MAP_W * TS - VW, p.x - VW / 2.0))
        camy = max(0.0, min(MAP_H * TS - VH, p.y - VH / 2.0))
        msx, msy = pygame.mouse.get_pos()
        dx = msx - (p.x - camx)
        dy = msy - (p.y - camy)
        dist = math.hypot(dx, dy)
        if dist < self.MOUSE_DEADZONE:
            return (0.0, 0.0)
        return (dx / dist, dy / dist)

    def handle_events(self):
        for ev in pygame.event.get():
            if ev.type == pygame.QUIT:
                self.running = False
                return
            if ev.type == pygame.KEYDOWN:
                self.on_key(ev.key)
            elif ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
                self.on_click(*ev.pos)
            elif ev.type == pygame.MOUSEMOTION and self.screen == "menu":
                i = self._menu_item_at(*ev.pos)
                if i >= 0:
                    self.sel = i

    def _menu_item_at(self, mx, my):
        if not (CW // 2 - 200 <= mx <= CW // 2 + 200):
            return -1
        for i in range(len(self.MENU_ITEMS)):
            y = 268 + i * 54
            if y - 10 <= my <= y + 36:
                return i
        return -1

    def on_click(self, mx, my):
        if self.screen == "menu":
            i = self._menu_item_at(mx, my)
            if i >= 0:
                self.sel = i
                self.activate(i)
        elif self.screen == "help":
            self.screen = "menu"
        elif self.screen == "paused":
            self.screen = "playing"
            self.last = time.perf_counter()
        elif self.screen in ("dead", "win"):
            if my > CH - 110:
                self.start(self.difficulty)
            else:
                self.to_menu()

    def on_key(self, k):
        if self.screen == "menu":
            n = len(self.MENU_ITEMS)
            if k in (pygame.K_UP, pygame.K_w):
                self.sel = (self.sel - 1) % n
            elif k in (pygame.K_DOWN, pygame.K_s):
                self.sel = (self.sel + 1) % n
            elif k in (pygame.K_RETURN, pygame.K_SPACE, pygame.K_KP_ENTER):
                self.activate(self.sel)
            elif k == pygame.K_ESCAPE:
                self.running = False
        elif self.screen == "help":
            if k in (pygame.K_ESCAPE, pygame.K_RETURN, pygame.K_SPACE, pygame.K_BACKSPACE):
                self.screen = "menu"
        elif self.screen == "playing":
            if k == pygame.K_ESCAPE:
                self.screen = "paused"
            elif k == pygame.K_f:
                w = self.world
                if w.battery > 0:
                    w.torch = not w.torch
                    w.say("手电筒" + ("打开" if w.torch else "关闭") + "。", 1.8, C_DIM)
                else:
                    w.say("电池耗尽了。", 2.0, C_WARN)
            elif k == pygame.K_m:
                on = self.audio.toggle()
                if on and self.world.state == "play":
                    self.audio.play("drone", 0.30, loops=1)
                self.world.say("音效已" + ("开启" if on else "静音"), 2.0, C_DIM)
        elif self.screen == "paused":
            if k in (pygame.K_ESCAPE, pygame.K_RETURN, pygame.K_SPACE):
                self.screen = "playing"
                self.last = time.perf_counter()
            elif k == pygame.K_q:
                self.to_menu()
        elif self.screen in ("dead", "win"):
            if k in (pygame.K_RETURN, pygame.K_SPACE, pygame.K_KP_ENTER):
                self.start(self.difficulty)
            elif k == pygame.K_ESCAPE:
                self.to_menu()

    MENU_ITEMS = ["开始游戏 · 轻松", "开始游戏 · 赶时间", "操作说明", "退出"]

    def activate(self, i):
        if i == 0:
            self.start("normal")
        elif i == 1:
            self.start("nightmare")
        elif i == 2:
            self.screen = "help"
        else:
            self.quit()

    def to_menu(self):
        self.screen = "menu"
        self.world = None
        self.rend = None
        self.audio.stop_ambient()
        self.keys.clear()

    def start(self, diff):
        self.difficulty = diff
        self.world = World(diff)
        self.rend = Renderer(self.art, self.world.map)
        self.screen = "playing"
        self.keys.clear()
        self.last = time.perf_counter()
        self.audio.stop_ambient()
        self.audio.play("drone", 0.30, loops=1)

    def quit(self):
        self.running = False
        try:
            self.audio.quit()
        except Exception:
            pass
        try:
            pygame.quit()
        except Exception:
            pass

    # ---------- 主循环 ----------
    def run(self):
        while self.running:
            now = time.perf_counter()
            dt = min(0.06, now - self.last)
            self.last = now
            self.menu_t += dt

            self.handle_events()
            if not self.running:
                break
            self.keys = self.poll_keys() if self.screen == "playing" else set()

            if self.screen == "playing":
                self.world.step(dt, self.keys, self.audio, self._mouse_move_vec())
                if self.world.state == "dead":
                    if self.world.scare_t > 0:
                        self.jumpscare = self.world.scare_t
                    else:
                        self.screen = "dead"
                elif self.world.state == "win":
                    self.screen = "win"

            self.render()
            self.blit()
            self.clock.tick(FPS)
        self.quit()

    def blit(self):
        img = self.frame
        if img is None:
            return
        data = img.tobytes()
        surf = pygame.image.frombuffer(data, img.size, "RGB")
        self.disp.blit(surf, (0, 0))
        pygame.display.flip()

    def render(self):
        if self.screen == "menu":
            img = self.bg_menu.copy()
            self._draw_menu(img)
        elif self.screen == "help":
            img = self.bg_menu.copy()
            self._draw_help(img)
        elif self.screen == "playing" or self.screen == "paused":
            w = self.world
            frame, off = self.rend.draw_world(w, show_map=("Tab" in self.keys))
            canvas = Image.new("RGB", (CW, CH), C_BG)
            canvas.paste(frame, (0, 0))
            self.rend.draw_hud(canvas, w)
            if "Tab" in self.keys:
                self.rend.draw_minimap(canvas, w)
            if self.screen == "paused":
                self._dim(canvas)
                self._center_text(canvas, "已暂停", "按 Esc 继续 · 按 Q 返回主菜单", C_TEXT)
            img = canvas
        elif self.screen == "dead":
            img = self._draw_end(False)
        elif self.screen == "win":
            img = self._draw_end(True)
        else:
            img = Image.new("RGB", (CW, CH), C_BG)

        if self.jumpscare > 0:
            self.jumpscare -= 1.0 / FPS
            sc = self.art.fx["scare"]
            k = max(0.0, min(1.0, self.jumpscare / 0.85))
            jx = random.randint(-14, 14)
            jy = random.randint(-10, 10)
            base = img.copy()
            base.paste(sc, (jx, jy))
            img = Image.blend(img, base, min(1.0, 0.35 + k))

        self.frame = img

    def _dim(self, img, k=0.72):
        black = Image.new("RGB", img.size, (0, 0, 0))
        img.paste(Image.blend(img, black, k), (0, 0))

    def _center_text(self, img, big, small, color):
        d = ImageDraw.Draw(img)
        f1 = load_font(52, bold=True)
        f2 = load_font(19)
        bb = d.textbbox((0, 0), big, font=f1)
        d.text(((CW - (bb[2] - bb[0])) // 2, CH // 2 - 70), big, font=f1, fill=color)
        bb = d.textbbox((0, 0), small, font=f2)
        d.text(((CW - (bb[2] - bb[0])) // 2, CH // 2 + 12), small, font=f2, fill=C_DIM)

    # ---------- 各屏 ----------
    def _draw_menu(self, img):
        d = ImageDraw.Draw(img, "RGBA")
        d.rectangle([0, 0, CW, CH], fill=(0, 0, 0, 150))
        f_t = load_font(64, bold=True)
        f_s = load_font(17)
        d.text((0, 0), "", font=f_s)
        title = TITLE
        bb = d.textbbox((0, 0), title, font=f_t)
        tw = bb[2] - bb[0]
        ty = 78
        d.text(((CW - tw) // 2 + 3, ty + 3), title, font=f_t, fill=(0, 0, 0))
        pulse = 0.72 + 0.28 * math.sin(self.menu_t * 1.7)
        d.text(((CW - tw) // 2, ty), title, font=f_t,
               fill=(int(214 * pulse + 20), int(206 * pulse + 16), int(190 * pulse + 14)))
        bb = d.textbbox((0, 0), SUBTITLE, font=f_s)
        d.text(((CW - (bb[2] - bb[0])) // 2, ty + 82), SUBTITLE, font=f_s, fill=C_DIM)

        f_i = load_font(24)
        y = 268
        for i, label in enumerate(self.MENU_ITEMS):
            on = (i == self.sel)
            txt = ("▶  " + label) if on else ("    " + label)
            bb = d.textbbox((0, 0), txt, font=f_i)
            wdt = bb[2] - bb[0]
            x = (CW - wdt) // 2
            if on:
                d.rectangle([x - 20, y - 7, x + wdt + 20, y + 34],
                            fill=(226, 92, 76, 44), outline=(226, 92, 76, 170))
            d.text((x, y), txt, font=f_i,
                   fill=(236, 228, 210) if on else (140, 142, 154))
            y += 54

        f_h = load_font(14)
        tips = "英语晚自习睡过头，醒来已是凌晨 2 点。全校停电——赶在天亮前溜回寝室。"
        bb = d.textbbox((0, 0), tips, font=f_h)
        d.text(((CW - (bb[2] - bb[0])) // 2, CH - 74), tips, font=f_h, fill=(96, 98, 110))
        d.text(((CW - 320) // 2, CH - 44), "↑↓ 选择 · Enter 确认 · 全程程序化生成的画面与音效",
               font=f_h, fill=(70, 72, 84))

    def _draw_help(self, img):
        d = ImageDraw.Draw(img, "RGBA")
        d.rectangle([0, 0, CW, CH], fill=(0, 0, 0, 196))
        f_t = load_font(34, bold=True)
        f_b = load_font(18)
        f_s = load_font(15)
        d.text((70, 46), "操作说明", font=f_t, fill=(232, 224, 206))
        rows = [
            ("鼠标", "主角跟随光标移动，光标靠近主角时停下"),
            ("W A S D / 方向键", "移动（备用）"),
            ("Shift", "奔跑（消耗体力，空荡的校园里脚步声很响）"),
            ("Ctrl", "蹲下慢走（安静，但走得很慢）"),
            ("F", "开关手电筒（耗电；一直待在黑暗里会越来越慌）"),
            ("Tab", "按住查看校园平面图（只显示你探索过的区域）"),
            ("Esc", "暂停 / 返回"),
            ("M", "音效开关"),
        ]
        y = 112
        for k, v in rows:
            d.rectangle([70, y, 250, y + 30], outline=(70, 72, 84), fill=(16, 17, 22))
            d.text((80, y + 5), k, font=f_b, fill=(196, 200, 214))
            d.text((266, y + 6), v, font=f_s, fill=C_DIM)
            y += 38

        y += 8
        d.text((70, y), "目标", font=f_t, fill=(232, 224, 206))
        y += 46
        for line in [
            "· 英语晚自习你睡了过去，醒来已是凌晨 2 点：全校停电，空无一人。",
            "· 摸黑穿过教学楼，找到操场南端的校门，在天亮前溜出去回寝室。",
            "· 没有怪物，不用害怕——只是黑得有点过分，安静得有点过分。",
            "· 电池很稀缺，整张地图只有 14 节，省着点用。",
            "· 一直待在黑暗里，慌会越积越多；攒满了你就再也迈不开腿。",
            "· 按住 Tab 看平面图，探索到校门后会在图上标出绿圈。",
            "· 路上的纸条有的写着近道——比如锅炉房那条通向操场的路。",
        ]:
            d.text((74, y), line, font=f_s, fill=(150, 152, 164))
            y += 27
        d.text((70, CH - 52), "按 Esc 返回主菜单", font=f_b, fill=C_WARN)

    def _draw_end(self, win):
        img = Image.new("RGB", (CW, CH), C_BG)
        d = ImageDraw.Draw(img, "RGBA")
        w = self.world
        if win:
            d.rectangle([0, 0, CW, CH], fill=(8, 12, 10))
            f = load_font(58, bold=True)
            txt = "你 逃 出 来 了"
            bb = d.textbbox((0, 0), txt, font=f)
            d.text(((CW - (bb[2] - bb[0])) // 2, 118), txt, font=f, fill=(196, 226, 200))
        else:
            d.rectangle([0, 0, CW, CH], fill=(10, 5, 5))
            f = load_font(58, bold=True)
            txt = "你 没 能 走 出 去"
            bb = d.textbbox((0, 0), txt, font=f)
            d.text(((CW - (bb[2] - bb[0])) // 2, 118), txt, font=f, fill=(226, 92, 76))

        f2 = load_font(20)
        body = (
            "校门在身后轻轻合拢。凌晨的风一吹，你彻底清醒了。\n"
            "你回头看了一眼黑黢黢的教学楼，裹紧外套，快步朝寝室走去。\n\n"
            "第二天英语课，你是全班睡得最清醒的那个人。\n"
            "没有人知道，昨晚的校园里发生过一场一个人的大逃亡。"
            if win else
            (w.death if w else "") + "\n\n"
            "第二天的晨会照常进行。\n"
            "你被值周老师请去办公室喝了一杯茶，\n"
            "还附赠一篇 800 字的《关于晚自习睡着被锁在教学楼的反思》。"
        )
        y = 220
        for line in body.split("\n"):
            bb = d.textbbox((0, 0), line, font=f2)
            d.text(((CW - (bb[2] - bb[0])) // 2, y), line, font=f2,
                   fill=(178, 178, 186) if win else (166, 148, 148))
            y += 32

        f3 = load_font(17)
        if w:
            m, s = divmod(int(w.elapsed), 60)
            stats = "用时 %02d:%02d   ·   纸条 %d/%d   ·   电池 %d/%d   ·   %s难度" % (
                m, s, len(w.notes_read), len(NOTE_SPOTS),
                w.batteries_taken, len(BATTERY_SPOTS), DIFF[w.dkey]["label"])
            bb = d.textbbox((0, 0), stats, font=f3)
            d.text(((CW - (bb[2] - bb[0])) // 2, CH - 128), stats, font=f3, fill=C_DIM)
        d2 = "Enter 再试一次        Esc 返回主菜单"
        bb = d.textbbox((0, 0), d2, font=f3)
        d.text(((CW - (bb[2] - bb[0])) // 2, CH - 78), d2, font=f3, fill=(196, 190, 176))
        return img


# --------------------------------------------------------------------------
# 自检（无界面）
# --------------------------------------------------------------------------
def selftest():
    print("[selftest] 开始")
    ok = True
    t0 = time.time()
    gm = GameMap()
    print("[selftest] 地图生成 %.2fs" % (time.time() - t0))

    reach = gm.reachable_set(*PLAYER_START)
    print("[selftest] 出生点可达格数: %d / %d" % (len(reach), MAP_W * MAP_H))

    for i, s in enumerate(BATTERY_SPOTS):
        r = s in reach
        if not r:
            print("[selftest] 电池%d %s 不可达 瓦片=%d" % (i + 1, s, gm.tile(*s)))
        ok &= r
    for i, s in enumerate(NOTE_SPOTS):
        r = s in reach
        if not r:
            print("[selftest] 纸条%d %s 不可达 瓦片=%d" % (i + 1, s, gm.tile(*s)))
        ok &= r
    gate_ok = any(g in reach for g in gm.gate_tiles)
    print("[selftest] 校门可达=%s (%s)" % (gate_ok, gm.gate_tiles))
    ok &= gate_ok

    # 寻路
    path = gm.bfs(PLAYER_START[0], PLAYER_START[1], BATTERY_SPOTS[5][0], BATTERY_SPOTS[5][1])
    print("[selftest] 出生点→远处电池 路径长度=%s" % (len(path) if path else None))
    ok &= bool(path)
    path2 = gm.bfs(PLAYER_START[0], PLAYER_START[1], gm.gate_tiles[1][0], gm.gate_tiles[1][1])
    print("[selftest] 出生点→校门 路径长度=%s" % (len(path2) if path2 else None))
    ok &= bool(path2)

    # 门洞数量
    doors = sum(1 for y in range(MAP_H) for x in range(MAP_W) if gm.g[y][x] == T_DOOR)
    print("[selftest] 门洞数量=%d" % doors)
    ok &= doors >= 20

    # 世界逻辑空跑
    w = World("normal")
    print("[selftest] World 创建完成，道具=%d" % len(w.items))
    keys = set()
    seq = [set(["d"]), set(["s"]), set(["d", "Shift_L"]), set(["a"]), set(["w"]),
           set(["Control_L", "s"]), set()]
    t0 = time.time()
    for i in range(900):
        w.step(1.0 / 30, seq[i % len(seq)], None)
        if w.state != "play":
            print("[selftest] 第 %d 帧结束: state=%s (%s)" % (i, w.state, w.death_kind))
            break
    print("[selftest] 900 帧逻辑耗时 %.2fs" % (time.time() - t0))
    print("[selftest] 玩家位置=(%.0f,%.0f) 状态=%s 慌=%.1f" %
          (w.player.x, w.player.y, w.state, w.fear))

    # 黑暗慌张测试：一直待在完全黑暗中，慌值应涨满导致失败
    w2 = World("nightmare")
    w2.torch = False
    w2.battery = 0.0
    broke_at = -1
    for i in range(3000):
        w2.step(1.0 / 30, set(), None)
        if w2.state != "play":
            broke_at = i
            break
    print("[selftest] 黑暗慌张测试 → state=%s kind=%s 第%d帧 fear=%.0f" %
          (w2.state, w2.death_kind, broke_at, w2.fear))
    ok &= (w2.state == "dead" and w2.death_kind == "fear")

    # 拾取测试（items[0] 现在是电池）
    w3 = World("normal")
    w3.battery = 20.0
    it = w3.items[0]
    w3.player.x = it["tx"] * TS + TS / 2
    w3.player.y = it["ty"] * TS + TS / 2
    w3.step(1.0 / 30, set(), None)
    print("[selftest] 电池拾取 → battery=%.1f taken=%s" % (w3.battery, it["taken"]))
    ok &= it["taken"] and w3.battery > 60

    # 校门即出口测试：踩上校门应直接获胜
    wg = World("normal")
    gtx, gty = wg.map.gate_tiles[0]
    wg.player.x = gtx * TS + TS / 2
    wg.player.y = gty * TS + TS / 2
    wg.step(1.0 / 30, set(), None)
    print("[selftest] 踩上校门 → state=%s" % wg.state)
    ok &= wg.state == "win"

    # 美术
    t0 = time.time()
    art = Art()
    print("[selftest] 美术资源生成 %.2fs（%d 类瓦片 / %d 精灵 / %d 特效）" %
          (time.time() - t0, len(art.tiles), len(art.sprites), len(art.fx)))

    t0 = time.time()
    rend = Renderer(art, gm)
    print("[selftest] 大地图渲染 %.2fs → %s" % (time.time() - t0, rend.big.size))

    w4 = World("normal")
    t0 = time.time()
    frame, off = rend.draw_world(w4)
    n = 8
    for _ in range(n):
        frame, off = rend.draw_world(w4)
    print("[selftest] 单帧渲染 %.1f ms（不含 HUD）" % ((time.time() - t0) / n * 1000))
    hud = Image.new("RGB", (CW, CH), C_BG)
    hud.paste(frame, (0, 0))
    rend.draw_hud(hud, w4)
    rend.draw_minimap(hud, w4)
    print("[selftest] HUD + 小地图 完成")

    # 音效
    t0 = time.time()
    for name, fn in SOUND_RECIPES.items():
        data = _wav(fn())
        assert len(data.read()) > 1000, name
    print("[selftest] %d 段程序化音效生成 %.2fs" % (len(SOUND_RECIPES), time.time() - t0))

    print("[selftest] 结果: %s" % ("全部通过 ✅" if ok else "存在问题 ❌"))
    return 0 if ok else 1


def guitest(frames=90):
    """真实开窗口跑若干帧后自动关闭，验证显示与渲染管线（全程静音）。"""
    import traceback
    errs = []
    app = App()
    mode = app.audio.mode
    app.audio.enabled = False
    app.start("normal")
    seq = [("d",), ("s",), ("w",), ("a",), ("Shift_L",), ("Control_L",), ()]
    for i in range(frames):
        try:
            app.handle_events()
            app.keys = set(seq[i % len(seq)])
            app.menu_t += 1.0 / FPS
            app.world.step(1.0 / FPS, app.keys, app.audio)
            if app.world.state == "dead":
                app.screen = "dead"
            app.render()
            app.blit()
        except Exception:
            errs.append("帧 %d:\n%s" % (i, traceback.format_exc()))
            break
    if not errs:
        app.world.death = "（自检用死亡文本）"
        for scr in ("dead", "win", "paused", "help", "menu"):
            try:
                if scr == "dead":
                    app.world.state = "dead"
                elif scr == "win":
                    app.world.state = "win"
                app.screen = scr
                app.render()
                app.blit()
            except Exception:
                errs.append("界面 %s:\n%s" % (scr, traceback.format_exc()))
    app.quit()
    if errs:
        print("[guitest] 失败:\n" + "\n----\n".join(errs))
        return 1
    print("[guitest] %d 帧 + 5 个界面渲染全部通过 OK  音频后端=%s" % (frames, mode))
    return 0


def main():
    if "--selftest" in sys.argv:
        sys.exit(selftest())
    if "--guitest" in sys.argv:
        n = 90
        i = sys.argv.index("--guitest")
        if i + 1 < len(sys.argv) and sys.argv[i + 1].isdigit():
            n = int(sys.argv[i + 1])
        sys.exit(guitest(n))
    App().run()


if __name__ == "__main__":
    main()
