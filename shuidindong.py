# -*- coding: utf-8 -*-
"""
水叮咚 · 喝水提醒（Windows 桌面版 · 单文件源码）

界面与提醒逻辑参考了这些成熟产品：
  · Shui（喝了么）：柔光渐变卡片 + 大杯型一键打卡
  · Water Reminder (WinUI3)：圆环水位、安静时段、稍后提醒、连续达标
  · Simple Drink Water Reminder：达成目标后自动停止打扰
  · 萌宠提醒 / Bubu：小尺寸桌面卡片、开机自启、轻打扰

v2 变化：
  · 任务栏按钮 + 右下角托盘图标，右键可管理（记一杯/暂停/立即提醒/自启/退出）
  · 设置面板整页可拖动
  · 每杯默认 200ml，"离开电脑自动暂停"默认关闭
  · 两段式提醒：间隔前 5 分钟先轻柔提醒 → 喝了就取消整点；选"稍后 1 分钟"1 分钟后再弹；
    一路稍后到整点则全屏置顶强制提醒，点"我喝了"立即结束，点关闭需确认 5 次

依赖 Pillow；打包后为绿色单文件 exe，无需安装 Python。
"""

import os
import sys
import json
import math
import traceback
import colorsys
import time
import zlib
import queue
import random
import ctypes
import threading
import subprocess
import tempfile
from datetime import date, datetime, timedelta

import base64
import io
import tkinter as tk
from tkinter import filedialog
from PIL import Image, ImageDraw, ImageFont, ImageChops, ImageGrab, ImageFilter, ImageOps

APP_NAME = "水叮咚"
APP_TITLE = "水叮咚 · 喝水提醒"
DATA_DIR_NAME = "ShuiDingDong"

KEY = "#010203"
WAKE_HANDLE = None      # 单实例唤醒事件（第二次启动 exe 时用它把已有主页面叫出来）
KEY_RGB = (1, 2, 3)
RS = 2  # 超采样倍率

try:
    ctypes.windll.shcore.SetProcessDpiAwareness(1)
except Exception:
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass


def _dpi():
    try:
        dc = ctypes.windll.user32.GetDC(0)
        dpi = ctypes.windll.gdi32.GetDeviceCaps(dc, 88)
        ctypes.windll.user32.ReleaseDC(0, dc)
        return int(dpi) or 96
    except Exception:
        return 96


SCALE = max(1.0, min(1.8, _dpi() / 96.0))

FONTS_DIR = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
FONT_CACHE = {}


def fnt(size, bold=False):
    key = (round(size * RS), bold)
    if key in FONT_CACHE:
        return FONT_CACHE[key]
    names = (["msyhbd.ttc", "msyh.ttc", "segoeuib.ttf", "arialbd.ttf"] if bold
             else ["msyh.ttc", "segoeui.ttf", "arial.ttf"])
    font = None
    for n in names:
        try:
            font = ImageFont.truetype(os.path.join(FONTS_DIR, n), key[0])
            break
        except Exception:
            continue
    if font is None:
        font = ImageFont.load_default()
    FONT_CACHE[key] = font
    return font


# ---------------- 配色
CARD_TOP = (246, 250, 255)
CARD_BOT = (219, 236, 252)
ACCENT = (41, 128, 240)
ACCENT_DK = (20, 88, 186)
ACCENT_SOFT = (229, 242, 255)
TEXT = (18, 50, 76)
MUTED = (86, 116, 142)
TRACK = (204, 225, 244)
BORDER = (188, 217, 242)
GOOD = (48, 188, 152)

# ---------------- 浅色 / 夜间主题
NIGHT = False                 # 全局主题开关，绘图时统一走 nc() 映射
ON_ACCENT = (250, 252, 255)   # 蓝底按钮上的字：浅色主题近似纯白，夜间也不必变暗

NIGHT_MAP = {
    # 白 / 近白表面（卡片浮在更暗的页面底色之上）
    (255, 255, 255): (40, 52, 68),
    (255, 255, 255, 255): (40, 52, 68, 255),
    (246, 250, 255): (17, 23, 32),             # 页面底色（顶）
    (219, 236, 252): (26, 34, 46),             # 页面底色（底）
    (228, 240, 252): (56, 72, 92),             # 按钮 hover 圆
    (104, 134, 162): (140, 160, 184),          # 页脚浅字
    (240, 250, 244): (240, 250, 244),          # 隐藏页「测试视力保护」浅绿底（日夜一致）
    (40, 118, 92): (40, 118, 92),              # 同上文字
    (250, 252, 255): (238, 244, 252),          # ON_ACCENT
    (250, 252, 255, 255): (238, 244, 252, 255),
    (204, 225, 244, 255): (46, 58, 76, 255),   # TRACK（带透明度）
    (41, 128, 240, 255): (72, 148, 248, 255),
    (48, 188, 152, 255): (60, 196, 158, 255),
    (254, 255, 255): (238, 244, 252),
    (244, 250, 255): (28, 38, 50),
    (244, 249, 255): (28, 38, 50),
    (242, 248, 255): (30, 40, 54),
    (240, 248, 255): (32, 42, 56),
    (240, 247, 255): (32, 42, 56),
    # 淡蓝底 / 卡片
    (236, 246, 255): (34, 44, 58),
    (235, 244, 253): (36, 48, 64),
    (236, 244, 253): (36, 48, 64),
    (234, 245, 255): (34, 44, 58),
    (233, 245, 255): (34, 44, 58),
    (233, 244, 255): (34, 44, 58),
    (232, 243, 255): (38, 50, 68),
    (232, 243, 253): (38, 50, 68),
    (232, 241, 250): (38, 50, 68),
    (232, 245, 255): (34, 44, 58),
    (238, 246, 254): (36, 46, 60),
    (230, 243, 255): (38, 50, 68),
    (226, 240, 255): (40, 52, 70),
    (229, 242, 255): (44, 58, 80),             # ACCENT_SOFT
    (224, 238, 252): (40, 52, 68),
    (224, 238, 250): (40, 52, 68),
    (226, 238, 250): (40, 52, 68),
    (238, 248, 241): (40, 56, 48),             # 视力保护胶囊底
    (255, 236, 236): (58, 40, 44),
    (255, 246, 246): (54, 38, 42),
    (255, 244, 240): (56, 42, 38),
    # 描边 / 分隔
    (205, 227, 248): (60, 78, 102),
    (206, 228, 250, 255): (64, 82, 106, 255),
    (204, 225, 244): (46, 58, 76),             # TRACK
    (200, 223, 246): (58, 76, 100),
    (199, 223, 246): (58, 76, 100),
    (188, 217, 242): (62, 80, 104),            # BORDER
    (193, 220, 245): (60, 78, 102),
    (195, 222, 248): (60, 78, 102),
    (176, 208, 240): (72, 92, 118),
    (170, 206, 240): (74, 94, 120),
    (176, 210, 240): (72, 92, 118),
    (178, 210, 241): (74, 94, 120),
    (213, 232, 250): (54, 72, 96),
    (208, 231, 252): (16, 24, 36),             # CARD_BOT
    (200, 228, 208): (66, 96, 78),
    (196, 220, 206): (70, 96, 82),
    (206, 226, 212): (72, 98, 84),
    (200, 222, 208): (72, 98, 84),
    (150, 200, 176): (84, 130, 108),
    (240, 205, 205): (96, 70, 74),
    # 文字
    (18, 50, 76): (228, 238, 248),             # TEXT
    (24, 48, 78): (222, 232, 244),
    (24, 52, 88): (226, 236, 248),
    (32, 62, 92): (218, 230, 244),
    (44, 74, 104): (206, 220, 236),
    (110, 140, 166): (152, 172, 194),          # MUTED
    (130, 156, 180): (144, 166, 190),
    (138, 164, 188): (148, 170, 194),
    (140, 166, 190): (146, 168, 192),
    (104, 134, 162): (152, 174, 198),
    (104, 134, 162): (158, 178, 202),
    (150, 176, 198): (156, 176, 200),
    (150, 178, 204): (156, 180, 206),
    (132, 158, 182): (162, 184, 208),
    (162, 184, 206): (164, 186, 210),
    (222, 239, 255): (44, 58, 78),
    # 强调色
    (41, 128, 240): (72, 148, 248),            # ACCENT
    (28, 112, 226): (76, 150, 248),
    (20, 88, 186): (112, 172, 255),            # ACCENT_DK
    (48, 188, 152): (60, 196, 158),            # GOOD
    (40, 122, 78): (86, 210, 158),
    (196, 78, 78): (230, 124, 124),
    (198, 120, 90): (218, 146, 110),
    (96, 162, 235): (96, 168, 240),
    (150, 195, 243): (110, 172, 238),
    (233, 242, 251): (44, 56, 72),
    # 阴影（夜间压成中性黑）
    (48, 92, 146, 66): (0, 0, 0, 78),
    (48, 92, 146, 56): (0, 0, 0, 64),
    (112, 176, 240, 235): (44, 104, 170, 235),   # 折叠杯里的水
    (206, 232, 255, 255): (120, 180, 240, 255),
    (78, 152, 232, 210): (110, 175, 245, 210),
    (20, 152, 190, 190): (12, 74, 104, 190),
}

# 日间（选过主题色 TINT）：固定蓝族常量 -> active_palette 槽位名。
# 弹窗 / 悬浮态的矢量元素不必逐行改，统一在 nc() 里按这张表取主题色槽位；
# 绿(达标)、红(警告)等非蓝族颜色不在表内，保留原色。
DAY_SLOT_MAP = {
    # 主色两档
    (41, 128, 240): "accent", (28, 112, 226): "accent", (96, 162, 235): "accent",
    (150, 195, 243): "accent", (20, 88, 186): "dk",
    # 软底 / 卡片浅底
    (229, 242, 255): "soft", (236, 246, 255): "soft", (235, 244, 253): "soft",
    (236, 244, 253): "soft", (234, 245, 255): "soft", (233, 245, 255): "soft",
    (233, 244, 255): "soft", (232, 243, 255): "soft", (232, 243, 253): "soft",
    (232, 241, 250): "soft", (232, 245, 255): "soft", (238, 246, 254): "soft",
    (230, 243, 255): "soft", (226, 240, 255): "soft", (244, 250, 255): "soft",
    (244, 249, 255): "soft", (242, 248, 255): "soft", (240, 248, 255): "soft",
    (240, 247, 255): "soft", (213, 232, 250): "soft", (218, 228, 240): "soft",
    (236, 243, 251): "soft", (235, 245, 253): "soft", (238, 243, 251): "soft",
    (234, 244, 254): "soft", (214, 235, 255): "soft", (214, 235, 250): "soft",
    (228, 240, 252): "soft", (236, 247, 255): "soft",
    (235, 245, 255): "soft", (236, 245, 255): "soft", (236, 245, 254): "soft",
    (242, 249, 255): "soft", (230, 242, 255): "soft", (228, 240, 254): "soft",
    (228, 239, 250): "soft", (233, 242, 251): "soft", (208, 231, 252): "bot",
    # 轨道
    (204, 225, 244): "track",
    # 边框 / 分隔
    (205, 227, 248): "border", (200, 223, 246): "border", (199, 223, 246): "border",
    (188, 217, 242): "border", (193, 220, 245): "border", (195, 222, 248): "border",
    (176, 208, 240): "border", (170, 206, 240): "border", (176, 210, 240): "border",
    (178, 210, 241): "border", (224, 238, 252): "border", (224, 238, 250): "border",
    (226, 238, 250): "border", (201, 224, 247): "border", (194, 222, 248): "border",
    (196, 224, 246): "border", (206, 228, 250): "border", (226, 238, 250): "border",
    (167, 206, 241): "border", (180, 212, 242): "border", (186, 215, 242): "border",
    (186, 214, 240): "border", (190, 216, 242): "border", (214, 231, 248): "border",
    (206, 228, 247): "border", (228, 239, 253): "border",
    # 主文字
    (18, 50, 76): "text", (24, 48, 78): "text", (24, 52, 88): "text",
    (32, 62, 92): "text", (44, 74, 104): "text",
    # 次要文字
    (86, 116, 142): "muted",
    (110, 140, 166): "muted", (130, 156, 180): "muted", (138, 164, 188): "muted",
    (140, 166, 190): "muted", (104, 134, 162): "muted", (150, 176, 198): "muted",
    (150, 178, 204): "muted", (132, 158, 182): "muted", (162, 184, 206): "muted",
    (150, 176, 200): "muted",
    (176, 196, 214): "muted", (90, 114, 136): "muted",
    # 白表面
    (255, 255, 255): "top",
    # 页面底色两档
    (246, 250, 255): "top", (219, 236, 252): "bot",
}


def nc(c):
    """按当前主题翻译颜色；未登记的颜色按明暗走一个兜底规则"""
    if c is None:
        return c
    if isinstance(c, str):
        return c
    key = tuple(c)
    a = key[3] if len(key) > 3 else None
    # 日间且选过主题色：固定蓝族常量按槽位表换成主题色；表外颜色（绿/红/白透明等）原样返回
    if not NIGHT:
        if TINT is not None:
            slot = DAY_SLOT_MAP.get(key[:3])
            if slot:
                out = active_palette()[slot]
                return out + (a,) if a is not None else out
        return c
    r, g, b = key[0], key[1], key[2]
    # 夜间若用户调过整体色调：主色两档（默认蓝族）跟随所选 TINT 派生，不再固定夜间蓝
    npl = night_palette() if NIGHT else None
    if npl is not None:
        main_keys = {(41, 128, 240), (28, 112, 226), (96, 162, 235)}
        dk_keys = {(20, 88, 186)}
        k3 = key[:3]
        # 已经是当前主题派生出来的任意槽位原色（_pk 取出后传入）：原样保留，
        # 不能再落到下方兜底被翻浅 / 压灰。
        if k3 in {tuple(v) for v in npl.values()}:
            return c
        if k3 in main_keys:
            out = npl["accent"]
            return out + (a,) if a is not None else out
        if k3 in dk_keys:
            out = npl["dk"]
            return out + (a,) if a is not None else out
        # 其余蓝族固定色：按槽位表取夜间派生的深底 / 软底 / 轨道 / 边框 / 文字；
        # 白表面（含彩柱上的白勾/白字）保持 NIGHT_MAP 原色，不压成深卡片色。
        slot = DAY_SLOT_MAP.get(k3)
        if slot and slot in npl and k3 != (255, 255, 255):
            out = npl[slot]
            return out + (a,) if a is not None else out
    if key in NIGHT_MAP:
        return NIGHT_MAP[key]
    mx, mn = max(r, g, b), min(r, g, b)
    if mn >= 225 and a is not None and a < 250:   # 水面高光 / 气泡：半透明白
        out = (196, 220, 248)
    elif mn >= 225:                      # 近白
        out = (30, 40, 54)
    elif mx >= 200:                      # 淡底 / 浅描边
        out = (46, 60, 78)
    elif b >= r + 45 and b >= g + 30:    # 蓝色系
        if npl is not None:
            out = npl["accent"] if mx < 160 else npl["dk"]
        else:
            out = (74, 148, 244) if mx < 160 else (66, 88, 114)
    elif mx <= 110:                      # 深色文字
        out = (222, 232, 246)
    else:
        out = (152, 172, 194)
    return out + (a,) if a is not None else out


# ---- 日/夜 两套底色 + 「整体色调」：色盘随便选一个色，全套 UI 跟着走
THEME = 0                        # 0 日间  1 夜间
THEME_NAMES = ("日间", "夜间")
TINT = None                      # 日间色调（RGB），None = 默认蓝、原样不动
_TINT_CACHE = (None, None)
TINT_PRESETS = ["#FF6900", "#F9CEDE", "#86D295", "#E0A800"]
HEX_DAY = (41, 128, 240)          # 默认日间蓝，色盘「恢复默认」也回这个
HEX_DAY_HEX = "#%02X%02X%02X" % HEX_DAY   # 固定排在预设第一位，不可删除


def set_theme(i):
    """只切日/夜（色调由色盘单独调，两者互不影响）"""
    global THEME, NIGHT
    THEME = 1 if int(i) == 1 else 0
    NIGHT = (THEME == 1)


def set_tint(rgb):
    """色盘调色：传 RGB 三元组就整套换色，传 None 回到默认蓝"""
    global TINT
    TINT = None if rgb is None else tuple(int(c) for c in rgb)


def _rel_l(c):
    """相对亮度（WCAG），用于对比度兜底"""
    def f(v):
        v = v / 255.0
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    return 0.2126 * f(c[0]) + 0.7152 * f(c[1]) + 0.0722 * f(c[2])


def _ensure_contrast(c, target=3.6, bg=(255, 255, 255)):
    """和底色对比不够就一路压深，直到看得清（黄/浅粉这类高明度色常用得上）"""
    h, l, s = colorsys.rgb_to_hls(*[x / 255.0 for x in c])
    cur = tuple(int(round(min(255, max(0, x)))) for x in c)
    for _ in range(16):
        lb, lc = _rel_l(bg), _rel_l(cur)
        ratio = (max(lb, lc) + 0.05) / (min(lb, lc) + 0.05)
        if ratio >= target:
            break
        l = l * 0.90
        cur = tuple(int(round(x * 255)) for x in colorsys.hls_to_rgb(h, l, s))
    return cur


_PAL_CACHE = (None, None)


def active_palette():
    """当前日间配色全套。TINT=None 返回默认蓝；否则从所选色相派生与蓝色同结构的色阶
    （浅底 / 软底 / 轨道 / 边框 / 亮主色 / 深色 / 正文 / 次要字），各档按白底或白字对比兜底。"""
    global _PAL_CACHE
    if TINT is None:
        return dict(top=CARD_TOP, bot=CARD_BOT, soft=ACCENT_SOFT, track=TRACK,
                    border=BORDER, accent=ACCENT, dk=ACCENT_DK, text=TEXT,
                    muted=MUTED, on=ON_ACCENT, hue=0)
    if _PAL_CACHE[0] == TINT:
        return _PAL_CACHE[1]
    h = colorsys.rgb_to_hls(*[c / 255.0 for c in TINT])[0]

    # 主色保留用户在色盘里挑的颜色本身，不再为白字压深；彩底上的字色按底色亮度自动
    # （亮底用近黑字，暗底用白字）。深色档由主色压深派生，专供白底彩字。
    accent = tuple(int(c) for c in TINT)
    on = (38, 44, 52) if _rel_l(accent) >= 0.40 else ON_ACCENT
    dk = tuple(int(round(x * 0.74)) for x in accent)
    dk = _ensure_contrast(dk, 4.5)                        # 白底彩字对比兜底

    # 背景 / 卡片 / 软底 / 轨道 / 边框 / 文字灰阶固定用默认浅色基准，不随所选色相派生
    # 染色（与夜间对称）；只有主色两档（accent / dk）与彩底字色 on 换成所选颜色。
    pal = dict(
        top=CARD_TOP, bot=CARD_BOT, soft=ACCENT_SOFT, track=TRACK, border=BORDER,
        accent=accent, dk=dk,
        text=TEXT, muted=MUTED,
        on=on,
        hue=int(round(h * 255)) % 256,
    )
    _PAL_CACHE = (TINT, pal)
    return pal


def tint_primary():
    """主色两档：(亮, 深)。环、进度条、按钮字用它"""
    pal = active_palette()
    return pal["accent"], pal["dk"]


def current_on():
    """彩底按钮上的字色：按当前主色亮度自动切近黑 / 白，日夜间同一套规则。"""
    pal = night_palette() if NIGHT else None
    if pal is not None:
        return (38, 44, 52) if _rel_l(pal["accent"]) >= 0.40 else ON_ACCENT
    return active_palette()["on"]


def tint_hue():
    """目标色相（PIL 的 HSV 通道是 0-255）"""
    return active_palette()["hue"]


def tint_palette():
    """兼容旧调用：返回 (浅面, 主色, 次要, 主文字)"""
    if TINT is None:
        return None
    pal = active_palette()
    return (pal["bot"], pal["accent"], pal["dk"], pal["text"])


_NPAL_CACHE = (None, None)

# 夜间固定冷灰黑基准：背景 / 卡片 / 软底 / 轨道 / 边框 / 文字灰阶不随所选色相染色，
# 不管挑什么颜色，夜间外壳都保持这套黑灰；只有主色两档（accent / dk）换成所选颜色。
_NIGHT_BASE = dict(
    top=(17, 23, 32), bot=(26, 34, 46), soft=(38, 50, 68),
    track=(46, 58, 76), border=(62, 80, 104),
    text=(228, 238, 248), muted=(152, 172, 194),
)


def night_palette():
    """夜间配色：主色两档（圆环弧 / 进度条 / 柱身 / 强调文字）直接用色盘挑的 TINT 原色，
    白 / 黑 / 纯灰也按选色本身，不再给中性灰保底；背景、卡片、按钮、轨道、边框、文字
    灰阶固定用夜间冷灰黑基准，不按所选色相派生染色。TINT=None 返回 None（默认蓝）。"""
    global _NPAL_CACHE
    if TINT is None:
        return None
    if _NPAL_CACHE[0] == TINT:
        return _NPAL_CACHE[1]
    # 主色就用选色本身；深色档由主色压深派生，专供深底浅字对比。
    accent = tuple(int(c) for c in TINT)
    dk = tuple(int(round(x * 0.74)) for x in accent)
    dk = _ensure_contrast(dk, 4.5)

    pal = dict(accent=accent, dk=dk, **_NIGHT_BASE)
    _NPAL_CACHE = (TINT, pal)
    return pal


def themed(img):
    """位图 HSV 后处理已停用：强调色替换统一由颜色翻译层 nc() 在矢量绘制时完成。
    再对位图做分档换色会把连续背景渐变压成几段纯色硬分界、并误染背景底色，故这里直通原图。"""
    return img


def hex_rgb(h):
    """'#RRGGBB' → (r,g,b)；空值/不合法返回 None"""
    try:
        if not h:
            return None
        h = str(h).strip().lstrip("#")
        if len(h) != 6:
            return None
        return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))
    except Exception:
        return None


def set_night(on):
    """兼容旧调用：True=夜间主题，False=日间蓝"""
    global NIGHT
    NIGHT = bool(on)


# 单击小水滴时随机说一句；强制提醒「先不喝了」的 10 次确认也取自这里
# （内容参考卫健委/疾控/科普中国等公开科普，共 100 条）
PHRASES = [
    "水是生命之源，先喝一口再忙。",
    "补水到位，新陈代谢才转得动。",
    "晨起一杯温水，血液没那么黏稠。",
    "少量多次地喝，别等口渴才想起。",
    "喝够水，皮肤不容易干。",
    "轻度脱水就会犯困、头痛、注意力差。",
    "饭前适量喝水，帮助消化。",
    "足量饮水能软化粪便，预防便秘。",
    "多喝白开水，尿路结石更少找上门。",
    "饭前一杯水，帮你少吃一点。",
    "水能帮身体把代谢废物冲出去。",
    "天热出汗多，更要及时补水。",
    "水是身体调温的天然空调。",
    "血容量够了，心脏能轻松一点。",
    "睡前小口喝水，别一次灌一大杯。",
    "感冒时多喝水，有助排出病菌。",
    "尿酸偏高的人，更要多喝白开水。",
    "白开水零糖零添加，身体负担最小。",
    "把奶茶换成白开水，一天就少几百大卡。",
    "一上午不喝水，脑子会变钝。",
    "喝水是最便宜的健康习惯。",
    "看尿液颜色，浅柠檬色说明水够了。",
    "运动后补水，小口慢喝别猛灌。",
    "每小时几口，比一次灌一大杯管用。",
    "水分够了，关节和器官才润滑。",
    "水参与营养运输，喝够才有劲。",
    "觉得口渴时，其实已经轻度缺水了。",
    "成年人每天直接饮水 1500～1700 毫升。",
    "喝口水，让大脑缓一缓再继续。",
    "这一杯下去，身体会谢谢你。",
    "空调房里待久了，水分流失比想象得多。",
    "嘴唇发干、说话费劲，都是缺水的信号。",
    "天气转凉也别少喝，干燥一样会脱水。",
    "久坐办公，每小时起身喝两口水。",
    "喝水能稀释胃酸，烧心时别只想着吃药。",
    "高蛋白饮食的人，更要喝够水。",
    "喝酒后多喝白开水，第二天没那么难受。",
    "浓茶和咖啡都不能替代白开水。",
    "水喝够了，口气会淡一些。",
    "口气重、舌苔厚，先想想今天喝够没。",
    "水分足、血流顺，手脚没那么凉。",
    "晨起小口喝完半杯温水，比一口闷舒服。",
    "中午犯困，先补水再考虑咖啡。",
    "少喝含糖饮料，白开水最省事。",
    "一杯水约 200 毫升，三杯就是半天的量。",
    "洗澡前后各喝几口，别让身体干着。",
    "夏天户外作业，随身带水比什么都实在。",
    "出汗特别多时补点淡盐水，别只喝白水。",
    "上火时多喝水，比猛吃清热药温和。",
    "便秘先试试多喝水加走动。",
    "水分参与体温调节，中暑风险更低。",
    "水喝得够，声音不容易沙哑。",
    "老师、主播这类用嗓多的人，更要常喝。",
    "长期喝水少，肾脏的负担会更重。",
    "水能帮肾脏把废物稀释掉。",
    "尿液颜色深，就是身体提醒你补一杯。",
    "白天喝够，晚上就不用刻意少喝。",
    "睡前两小时少喝，减少起夜。",
    "起夜多的人，把喝水量挪到白天。",
    "服药时用温水送服，不要干吞。",
    "感冒发烧出汗，补水比补药更要紧。",
    "发烧时少量多次补水，别一次灌。",
    "腹泻后先补水和电解质。",
    "喝酒前先喝一杯水，身体舒服些。",
    "加班熬夜时，桌上放杯水最容易做到。",
    "开会讲话多，手边备口水。",
    "唱K、讲课前润润嗓子。",
    "运动前两小时先喝上 300 毫升左右。",
    "跑步中途每 15 分钟补几口。",
    "健身别只喝运动饮料，白开水也要喝。",
    "减脂期饭前喝水，饱腹感来得快。",
    "想控制体重，先把饮料换成白开水。",
    "一天八杯水不是死规定，看尿色更准。",
    "水温 20～40 度最舒服，太冰刺激肠胃。",
    "冰水喝多了，胃会不舒服。",
    "胃不好的人，小口喝温水。",
    "孕妇更需要补水，别等渴了才喝。",
    "哺乳期喝水太少，奶量会受影响。",
    "老人渴觉迟钝，要主动提醒自己喝。",
    "给孩子备个水杯，比催着喝更管用。",
    "皮肤干燥，外面抹霜，里面靠水。",
    "空调加暖气，房间干燥，水要跟上。",
    "秋冬皮肤发痒，先把水喝够。",
    "尿酸高或有过痛风，每天 2000 毫升起步。",
    "有过结石病史，水量要长期跟上。",
    "水喝够，运动后的恢复也快一些。",
    "肌肉酸痛时补水，代谢废物排得快。",
    "头痛查不出原因，先看看是不是缺水。",
    "容易偏头痛的人，规律补水能少犯几次。",
    "紧张的时候深呼吸、喝口水，人会稳一点。",
    "喝水能让注意力维持得更久一些。",
    "开车犯困，靠边休息再补点水。",
    "长途开车，副驾常备一瓶水。",
    "水是大脑的润滑剂，别让它干着转。",
    "午后一杯水，比第二杯咖啡更健康。",
    "泡茶也算补水，但别泡得太浓。",
    "汤、粥、水果也补水，但不能全替代白开水。",
    "每天第一件事，先喝一杯水。",
    "打卡一杯，比喊口号有用。",
    "喝完这杯，再奖励自己五分钟休息。",
]


# ---------------- 存储
def data_dir():
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    d = os.path.join(base, DATA_DIR_NAME)
    os.makedirs(d, exist_ok=True)
    return d


CFG_PATH = os.path.join(data_dir(), "config.json")
LOG_PATH = os.path.join(data_dir(), "records.json")
ERR_PATH = os.path.join(data_dir(), "error.log")

DEFAULT_CFG = {
    "goal": 1500,
    "interval": 60,
    "glass": 100,
    "ranges": [["09:00", "18:00"]],
    "sound": True,
    "idle_pause": False,
    # 达标后是否停止：三类提醒各自独立，默认都停
    "stop_at_goal_force": True,
    "stop_at_goal_pre": True,
    "stop_at_goal_nudge": True,
    "eye_care": True,
    "fold_bubbles": True,
    "snooze_badge": True,     # 延迟后再提醒的悬浮标签，默认打开
    "autostart_want": True,
    "force_enabled": True,    # 强制提醒（全屏打断）开关，默认开
    "pre_enabled": True,      # 提前提醒开关，默认开
    "nudge_enabled": True,     # 悬浮抖动提醒开关，默认开
    "pre_min": 5,
    "pre_card": 15,
    "nudge_secs": 3,          # 旧字段（保留，仅做迁移用）
    "nudge_jump_secs": 2,     # 跳动提示：文字气泡停留秒数
    "nudge_shake_secs": 5,    # 抖动提示：文字气泡停留秒数
    "tap_secs": 8,
    "eye_min": 60,
    "eye_idle_min": 30,
    "nudge_idx": 2,           # 默认「随机 15~25 分钟」
    "nudge_interval": 0,
    "nudge_text": "",
    "night": False,
    "theme": 0,               # 0 日间 1 夜间
    "tint": None,             # 日间整体色调 "#RRGGBB"，None = 默认蓝
    "tint_presets": ["#FF6900", "#F9CEDE", "#86D295", "#E0A800"],
    "pos": None,
    "bub_pos": None,           # 悬浮水滴位置 [x, y]，重启后回原位
    "bub_fold": None,          # 水滴贴边折叠态 "left"/"right"/None
    "ver": 15,
}

# 悬浮抖动提醒的 10 个档位（+ 一遍循环）：前四档随机，其余固定分钟
NUDGE_OPTS = ["随机 5~10 分钟", "随机 8~15 分钟", "随机 15~25 分钟", "随机 25~35 分钟",
              "5 分钟", "10 分钟", "15 分钟", "20 分钟", "25 分钟", "30 分钟"]
NUDGE_RAND = [(5, 10), (8, 15), (15, 25), (25, 35)]
NUDGE_FIXED = [5, 10, 15, 20, 25, 30]
NUDGE_N = 10


def nudge_idx_of(cfg):
    """取当前档位下标（老配置里只有 nudge_interval，按最近值迁移）"""
    try:
        if "nudge_idx" in cfg:
            return max(0, min(NUDGE_N - 1, int(cfg["nudge_idx"])))
        ni = int(cfg.get("nudge_interval", 0) or 0)
        if ni <= 0:
            return 2
        if ni in NUDGE_FIXED:
            return 4 + NUDGE_FIXED.index(ni)
        near = min(range(len(NUDGE_FIXED)), key=lambda i: abs(NUDGE_FIXED[i] - ni))
        return 4 + near
    except Exception:
        return 2


def res_path(name):
    """打包成单文件 exe 后，资源在临时解包目录 _MEIPASS 里"""
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, name)


def log_err(where, exc):
    try:
        # 日志不无限膨胀：超过 256KB 就只保留尾部约 128KB
        try:
            if os.path.exists(ERR_PATH) and os.path.getsize(ERR_PATH) > 256 * 1024:
                with open(ERR_PATH, "r", encoding="utf-8", errors="ignore") as f:
                    lines = f.readlines()
                with open(ERR_PATH, "w", encoding="utf-8") as f:
                    f.writelines(lines[-4000:])
        except Exception:
            pass
        with open(ERR_PATH, "a", encoding="utf-8") as f:
            f.write("[%s] %s: %s\n" % (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), where, exc))
    except Exception:
        pass


def log_crash(exc_type, exc_value, exc_tb):
    """全局未捕获崩溃钩子：把完整堆栈写进 error.log，避免弹窗一闪而过没法回看。"""
    try:
        tb = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
        try:
            if os.path.exists(ERR_PATH) and os.path.getsize(ERR_PATH) > 256 * 1024:
                with open(ERR_PATH, "r", encoding="utf-8", errors="ignore") as f:
                    lines = f.readlines()
                with open(ERR_PATH, "w", encoding="utf-8") as f:
                    f.writelines(lines[-4000:])
        except Exception:
            pass
        with open(ERR_PATH, "a", encoding="utf-8") as f:
            f.write("[%s] 未捕获崩溃:\n%s\n" % (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), tb))
    except Exception:
        pass


def log_note(msg):
    """临时调试：把跳动提醒链路的关键节点写进 error.log，便于回看定位。"""
    try:
        with open(ERR_PATH, "a", encoding="utf-8") as f:
            f.write("[%s] nudge: %s\n" % (datetime.now().strftime("%H:%M:%S"), msg))
    except Exception:
        pass


# ---------------- 进程守护：用「计划任务」每半小时检查一次，被杀就自动拉起
# 好处：不常驻第三个进程；任务管理器里全部结束掉，一分钟内也会自己回来。
# 只有设置页「关闭本次运行」会写入 stopped.flag，守护任务看到它就彻底停手。
STOPPED_FLAG = os.path.join(data_dir(), "stopped.flag")
LEGACY_QUIT_FLAG = os.path.join(data_dir(), "quit.flag")


# ---------------- 语录库：气泡、提醒弹窗、强制确认都从这里取句
DEFAULT_PHRASES = list(PHRASES)
PHRASES_FILE = os.path.join(data_dir(), "phrases.json")


def load_phrases():
    """优先读用户自己的语录库；文件不存在或为空就用内置 100 句"""
    try:
        with open(PHRASES_FILE, "r", encoding="utf-8") as f:
            items = json.load(f).get("items", [])
        items = [str(s).strip() for s in items if str(s).strip()]
        if items:
            return items
    except Exception:
        pass
    return list(DEFAULT_PHRASES)


def save_phrases():
    try:
        with open(PHRASES_FILE, "w", encoding="utf-8") as f:
            json.dump({"items": PHRASES}, f, ensure_ascii=False, indent=1)
    except Exception as e:
        log_err("save_phrases", e)


PHRASES = load_phrases()
NO_WIN = 0x08000000  # CREATE_NO_WINDOW
GUARD_TASK = "SDDDeskHelperMonitor"        # 计划任务名（中性，不在任务名里出现产品名）
LEGACY_GUARD_TASKS = ("水叮咚守护", "DeskHelperMonitor")  # 旧版任务名，升级后顺手清掉


def _exe_cmd():
    """拉起自己用的命令行（打包后是 exe，开发时是 python + py）"""
    if getattr(sys, "frozen", False):
        return [sys.executable]
    return [sys.executable, os.path.abspath(__file__)]


def _short_path(p):
    """路径里有空格时，取 8.3 短路径，好塞进计划任务的一整串命令里"""
    try:
        if " " not in p:
            return p
        buf = ctypes.create_unicode_buffer(1024)
        if ctypes.windll.kernel32.GetShortPathNameW(p, buf, 1024):
            return buf.value
    except Exception:
        pass
    return p


def guard_script_path():
    """旧版守护 ps1 的残留路径（只用于清理，新方案不再生成 ps1）"""
    if getattr(sys, "frozen", False):
        base = os.path.dirname(os.path.abspath(sys.executable))
    else:
        base = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base, "水叮咚守护.ps1")


def ensure_guard_task():
    """注册/更新每半小时跑一次的计划任务（只在打包成 exe 后做）。

    任务直接调本 exe 的 --ensure（GUI 子系统、无控制台），不再经过 powershell/ps1：
    旧方案由计划任务拉起 powershell 控制台进程，-WindowStyle Hidden 只能在进程起来后
    隐藏自身，控制台宿主在创建到隐藏之间会闪现一帧黑框。
    主程序在跑就立刻退出；只有真被关掉、且用户没关自启，才拉起主程序（--auto）。"""
    if not getattr(sys, "frozen", False):
        return
    try:
        exe = _short_path(os.path.abspath(sys.executable))
        cmd = '"%s" --ensure' % exe
        subprocess.run(["schtasks", "/Create", "/F", "/SC", "MINUTE", "/MO", "30",
                        "/TN", GUARD_TASK, "/TR", cmd],
                       creationflags=NO_WIN,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       timeout=10)
        # 清掉旧版本遗留的旧任务名与守护 ps1（新方案不再使用）
        for old in LEGACY_GUARD_TASKS:
            try:
                subprocess.run(["schtasks", "/Delete", "/F", "/TN", old],
                               creationflags=NO_WIN,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               timeout=10)
            except Exception:
                pass
        try:
            gp = guard_script_path()
            if os.path.exists(gp):
                os.remove(gp)
        except Exception:
            pass
    except Exception as e:
        log_err("guard_task", e)


def remove_guard_task():
    if not getattr(sys, "frozen", False):
        return
    for name in (GUARD_TASK, *LEGACY_GUARD_TASKS):
        try:
            subprocess.run(["schtasks", "/Delete", "/F", "/TN", name],
                           creationflags=NO_WIN,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           timeout=10)
        except Exception:
            pass


def guard_tick():
    """--ensure：守护心跳，由计划任务每半小时直接调本 exe（GUI 子系统，无控制台，不弹黑框）。
    - exe 文件已被删/移动：自删计划任务 + 开机快捷方式，不再空跑；
    - 用户主动关闭过（stopped.flag）：不管；
    - 用户关闭了开机自启（autostart_want=False）：不管；
    - 主程序在跑（互斥体占用）：安静退出；
    - 否则把主程序以 --auto 拉起来。"""
    if not getattr(sys, "frozen", False):
        return
    exe = os.path.abspath(sys.executable)
    if not os.path.exists(exe):
        # 本体都不在了：清掉任务和开机快捷方式，避免空拉起
        remove_guard_task()
        try:
            lnk = os.path.join(os.environ.get("APPDATA", ""),
                               "Microsoft", "Windows", "Start Menu", "Programs",
                               "Startup", "水叮咚.lnk")
            if os.path.exists(lnk):
                os.remove(lnk)
        except Exception:
            pass
        return
    if os.path.exists(STOPPED_FLAG):
        return
    try:
        if not bool(load_json(CFG_PATH, DEFAULT_CFG).get("autostart_want", True)):
            return
    except Exception:
        pass
    try:
        k32 = ctypes.windll.kernel32
        h = k32.CreateMutexW(None, False, "Local\\ShuiDingDong_Main")
        busy = (k32.GetLastError() == 183)
        try:
            k32.CloseHandle(h)
        except Exception:
            pass
        if busy:
            return
    except Exception:
        pass
    try:
        subprocess.Popen([exe, "--auto"], creationflags=NO_WIN, close_fds=True)
    except Exception as e:
        log_err("guard_launch", e)


def _same_exe(pid):
    """确认这个 pid 跑的就是自己这个 exe，避免 pid 复用时误杀别人"""
    try:
        k32 = ctypes.windll.kernel32
        h = k32.OpenProcess(0x1000, False, int(pid))  # QUERY_LIMITED_INFORMATION
        if not h:
            return False
        buf = ctypes.create_unicode_buffer(1024)
        size = ctypes.c_ulong(1024)
        ok = k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size))
        k32.CloseHandle(h)
        if not ok:
            return False
        return (os.path.normcase(os.path.basename(buf.value))
                == os.path.normcase(os.path.basename(sys.executable)))
    except Exception:
        return False


def _kill_quiet(pid):
    try:
        if not _same_exe(pid):
            return
        k32 = ctypes.windll.kernel32
        h = k32.OpenProcess(0x0001, False, int(pid))  # PROCESS_TERMINATE
        if h:
            k32.TerminateProcess(h, 0)
            k32.CloseHandle(h)
    except Exception:
        pass


def load_json(path, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            obj = json.load(f)
        if isinstance(default, dict):
            base = dict(default)
            base.update({k: v for k, v in obj.items() if k in base})
            return base
        return obj
    except FileNotFoundError:
        return default
    except Exception as e:
        # 读到坏文件：先留一份现场（同名 .bad，只留最新一份），别让下次保存把它悄悄覆盖掉
        try:
            if os.path.exists(path):
                import shutil
                shutil.copy2(path, path + ".bad")
                log_err("json_bad", "文件损坏，已另存 %s（%s）" % (os.path.basename(path), e))
        except Exception:
            pass
        return default


def save_json(path, obj):
    tmp = path + ".tmp"
    for attempt in range(2):
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(obj, f, ensure_ascii=False, indent=2)
            os.replace(tmp, path)
            return
        except Exception as e:
            if attempt == 0:
                time.sleep(0.3)      # 文件被杀软/同步盘短暂占用，稍等重试一次
                continue
            log_err("save_json", e)
            try:
                if os.path.exists(tmp):
                    os.remove(tmp)
            except Exception:
                pass


# ---------------- 绘图
def make_card(w, h, r, top, bot):
    top, bot = nc(top), nc(bot)
    gw, gh = int(w * RS), int(h * RS)
    grad = Image.new("RGB", (gw, gh), top)
    d = ImageDraw.Draw(grad)
    for y in range(gh):
        t = y / max(1, gh - 1)
        d.line([(0, y), (gw, y)],
               fill=(int(top[0] + (bot[0] - top[0]) * t),
                     int(top[1] + (bot[1] - top[1]) * t),
                     int(top[2] + (bot[2] - top[2]) * t)))
    mask = Image.new("L", (gw, gh), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, gw - 1, gh - 1], radius=int(r * RS), fill=255)
    out = Image.new("RGBA", (gw, gh), (0, 0, 0, 0))
    out.paste(grad, (0, 0), mask)
    return out


class P:
    def __init__(self, base):
        self.img = base.copy()
        self.d = ImageDraw.Draw(self.img)
        self.hits = {}

    def rr(self, box, r, fill=None, outline=None, width=1, raw=False):
        r = min(r, (box[2] - box[0]) / 2, (box[3] - box[1]) / 2)
        self.d.rounded_rectangle([box[0] * RS, box[1] * RS, box[2] * RS, box[3] * RS],
                                 radius=r * RS,
                                 fill=fill if raw else nc(fill),
                                 outline=outline if raw else nc(outline),
                                 width=max(1, int(round(width * RS))) if outline else 0)

    def ell(self, cx, cy, rx, ry=None, fill=None, outline=None, width=1):
        ry = rx if ry is None else ry
        self.d.ellipse([(cx - rx) * RS, (cy - ry) * RS, (cx + rx) * RS, (cy + ry) * RS],
                       fill=nc(fill), outline=nc(outline),
                       width=max(1, int(round(width * RS))) if outline else 0)

    def line(self, pts, color, width=1):
        self.d.line([(x * RS, y * RS) for x, y in pts], fill=nc(color),
                    width=max(1, int(round(width * RS))))

    def text(self, x, y, s, size, color, anchor="mm", bold=False):
        self.d.text((x * RS, y * RS), s, font=fnt(size, bold), fill=nc(color), anchor=anchor)

    def tlen(self, s, size, bold=False):
        return self.d.textlength(s, font=fnt(size, bold)) / RS

    def ring(self, cx, cy, r_mid, width, a0, a1, color, cap=True):
        r = r_mid + width / 2
        col = nc(color)
        self.d.arc([(cx - r) * RS, (cy - r) * RS, (cx + r) * RS, (cy + r) * RS],
                   a0, a1, fill=col, width=max(1, int(round(width * RS))))
        if cap:
            for a in (a0, a1):
                rad = math.radians(a)
                x, y = cx + r_mid * math.cos(rad), cy + r_mid * math.sin(rad)
                rr = width / 2
                self.d.ellipse([(x - rr) * RS, (y - rr) * RS, (x + rr) * RS, (y + rr) * RS], fill=col)

    def drop(self, cx, cy, size, color):
        r = size * 0.58
        col = nc(color)
        self.d.ellipse([(cx - r) * RS, (cy + size * 0.24 - r) * RS,
                        (cx + r) * RS, (cy + size * 0.24 + r) * RS], fill=col)
        self.d.polygon([(cx * RS, (cy - size) * RS),
                        ((cx - r * 0.95) * RS, (cy + size * 0.36) * RS),
                        ((cx + r * 0.95) * RS, (cy + size * 0.36) * RS)], fill=col)

    def check(self, cx, cy, size, color, width=1.8):
        self.d.line([((cx - size * 0.42) * RS, (cy + size * 0.02) * RS),
                     ((cx - size * 0.1) * RS, (cy + size * 0.34) * RS),
                     ((cx + size * 0.46) * RS, (cy - size * 0.34) * RS)],
                    fill=nc(color), width=max(1, int(round(width * RS))), joint="curve")

    def hit(self, name, box):
        self.hits[name] = box

    def result(self, w, h):
        return self.img.resize((int(round(w * SCALE)), int(round(h * SCALE))), Image.LANCZOS)


def to_photo(img):
    a = img.getchannel("A").point(lambda v: 255 if v >= 118 else 0)
    out = Image.new("RGB", img.size, KEY_RGB)
    out.paste(img.convert("RGB"), (0, 0), a)
    # 交给 Tk 原生 PhotoImage 的 base64 PNG：打包成 exe 后不依赖 PIL._imagingtk
    buf = io.BytesIO()
    out.save(buf, "PNG")
    return tk.PhotoImage(data=base64.b64encode(buf.getvalue()))


class _SIZE(ctypes.Structure):
    _fields_ = [("cx", ctypes.c_long), ("cy", ctypes.c_long)]


class _POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


class _RECT(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                ("right", ctypes.c_long), ("bottom", ctypes.c_long)]


class _BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", ctypes.c_uint32), ("biWidth", ctypes.c_int32), ("biHeight", ctypes.c_int32),
                ("biPlanes", ctypes.c_uint16), ("biBitCount", ctypes.c_uint16),
                ("biCompression", ctypes.c_uint32), ("biSizeImage", ctypes.c_uint32),
                ("biXPelsPerMeter", ctypes.c_int32), ("biYPelsPerMeter", ctypes.c_int32),
                ("biClrUsed", ctypes.c_uint32), ("biClrImportant", ctypes.c_uint32)]


class _BITMAPINFO(ctypes.Structure):
    _fields_ = [("bmiHeader", _BITMAPINFOHEADER), ("bmiColors", ctypes.c_uint32 * 3)]


class _BLENDFUNCTION(ctypes.Structure):
    _fields_ = [("BlendOp", ctypes.c_ubyte), ("BlendFlags", ctypes.c_ubyte),
                ("SourceConstantAlpha", ctypes.c_ubyte), ("AlphaFormat", ctypes.c_ubyte)]


_LAYERED_READY = set()
_LAYERED_FAIL_LOGGED = set()      # 同一窗口分层失败只记一次日志，避免刷屏


def _hwnd_of(win):
    # winfo_id() 在 Tk/Windows 上返回的是内部 TkChild 子窗口句柄；
    # WS_EX_LAYERED 分层位和 UpdateLayeredWindow 必须作用在顶层窗口上才生效，
    # 设在子窗口上不透明合成，顶层仍露出近黑底色（黑方块/黑边）。向上取到根顶层。
    hwnd = win.winfo_id()
    try:
        user32 = ctypes.windll.user32
        user32.GetAncestor.restype = ctypes.c_void_p
        user32.GetAncestor.argtypes = [ctypes.c_void_p, ctypes.c_uint]
        root = user32.GetAncestor(hwnd, 2)  # GA_ROOT
        return root or hwnd
    except Exception:
        return hwnd


def _exclude_taskbar(win):
    """加 WS_EX_TOOLWINDOW，让悬浮小窗不出现在任务栏按钮区（否则会带 Tk 默认羽毛图标占位）。"""
    try:
        u = ctypes.windll.user32
        hwnd = _hwnd_of(win)
        u.GetWindowLongPtrW.restype = ctypes.c_void_p
        u.GetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int]
        u.SetWindowLongPtrW.restype = ctypes.c_void_p
        u.SetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p]
        st = int(u.GetWindowLongPtrW(hwnd, -20) or 0)
        u.SetWindowLongPtrW(hwnd, -20, st | 0x00000080)  # WS_EX_TOOLWINDOW
        u.SetWindowPos.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int, ctypes.c_int,
                                   ctypes.c_int, ctypes.c_int, ctypes.c_uint]
        u.SetWindowPos(hwnd, None, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010 | 0x0020)
    except Exception as e:
        log_err("exclude_taskbar", e)


def win_round_region(win, w, h, r=22):
    """把窗口本身裁成圆角矩形（不是矩形再抠角）：分层没生效时也绝不会露黑角"""
    try:
        hwnd = _hwnd_of(win)
        rgn = ctypes.windll.gdi32.CreateRoundRectRgn(-1, -1, int(w) + 1, int(h) + 1,
                                                     int(r) * 2, int(r) * 2)
        ctypes.windll.user32.SetWindowRgn(hwnd, rgn, True)
        return True
    except Exception as e:
        log_err("region", e)
        return False


def win_clear_region(win):
    """分层窗口能画出真半透明了，就撤掉区域，让圆角带抗锯齿"""
    try:
        ctypes.windll.user32.SetWindowRgn(_hwnd_of(win), None, True)
    except Exception:
        pass


def apply_layered(win, img, alpha=255, move=False, fresh=False):
    """把 RGBA 图片直接铺到窗口上（Windows 分层窗口），边缘是真正的半透明，不会有锯齿。
    返回 True 表示成功；失败时调用方回退到原来的抠色方案。
    fresh=True 时无条件重写分层位并 FRAMECHANGED 刷新：窗口刚重建/句柄复用时，
    残留的分层位并不代表真正的分层就绪状态，直接 UpdateLayeredWindow 会报 87。"""
    try:
        user32 = ctypes.windll.user32
        gdi32 = ctypes.windll.gdi32
        user32.GetDC.restype = ctypes.c_void_p
        user32.GetWindowLongPtrW.restype = ctypes.c_void_p
        user32.GetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int]
        user32.SetWindowLongPtrW.restype = ctypes.c_void_p
        user32.SetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p]
        user32.GetWindowRect.argtypes = [ctypes.c_void_p, ctypes.POINTER(_RECT)]
        user32.ReleaseDC.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        user32.UpdateLayeredWindow.restype = ctypes.c_int
        user32.UpdateLayeredWindow.argtypes = [ctypes.c_void_p, ctypes.c_void_p,
                                               ctypes.POINTER(_POINT), ctypes.POINTER(_SIZE),
                                               ctypes.c_void_p, ctypes.POINTER(_POINT),
                                               ctypes.c_ulong, ctypes.POINTER(_BLENDFUNCTION),
                                               ctypes.c_ulong]
        gdi32.CreateCompatibleDC.restype = ctypes.c_void_p
        gdi32.CreateCompatibleDC.argtypes = [ctypes.c_void_p]
        gdi32.CreateDIBSection.restype = ctypes.c_void_p
        gdi32.CreateDIBSection.argtypes = [ctypes.c_void_p, ctypes.POINTER(_BITMAPINFO),
                                           ctypes.c_uint, ctypes.POINTER(ctypes.c_void_p),
                                           ctypes.c_void_p, ctypes.c_uint]
        gdi32.SelectObject.restype = ctypes.c_void_p
        gdi32.SelectObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        gdi32.DeleteObject.argtypes = [ctypes.c_void_p]
        gdi32.DeleteDC.argtypes = [ctypes.c_void_p]

        hwnd = _hwnd_of(win)
        # 不按 hwnd 缓存「已设过分层」：Toplevel 销毁后 hwnd 可能被系统回收复用，
        # 旧缓存会让新窗口跳过 WS_EX_LAYERED 设置，导致第二次打开整块黑屏。
        # 每次都读当前扩展样式，缺分层位才补。
        style = int(user32.GetWindowLongPtrW(hwnd, -20) or 0)
        if fresh or not (style & 0x00080000):
            def _frame():
                try:
                    user32.SetWindowPos.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int, ctypes.c_int,
                                                    ctypes.c_int, ctypes.c_int, ctypes.c_uint]
                    user32.SetWindowPos(hwnd, None, 0, 0, 0, 0,
                                        0x0002 | 0x0001 | 0x0004 | 0x0010 | 0x0020)
                    # NOZORDER|NOSIZE|NOACTIVATE|NOOWNERZORDER|FRAMECHANGED
                except Exception:
                    pass
            if fresh:
                # 文档：一旦对分层窗口调用过 SetLayeredWindowAttributes（Tk 色键底层就是它），
                # 后续 UpdateLayeredWindow 会一直失败，必须先清掉分层位再重新设置才解锁。
                user32.SetWindowLongPtrW(hwnd, -20, style & ~0x80000)
                _frame()
            user32.SetWindowLongPtrW(hwnd, -20, style | 0x80000)  # WS_EX_LAYERED
            # 改完扩展样式必须 FRAMECHANGED 生效，否则 UpdateLayeredWindow 会报 87
            _frame()
            _LAYERED_READY.add(hwnd)

        w, h = img.size
        r, g, b, a = img.split()
        data = Image.merge("RGBA", (ImageChops.multiply(b, a),
                                    ImageChops.multiply(g, a),
                                    ImageChops.multiply(r, a), a)).tobytes()

        bmi = _BITMAPINFO()
        bmi.bmiHeader.biSize = ctypes.sizeof(_BITMAPINFOHEADER)
        bmi.bmiHeader.biWidth = w
        bmi.bmiHeader.biHeight = -h
        bmi.bmiHeader.biPlanes = 1
        bmi.bmiHeader.biBitCount = 32
        bmi.bmiHeader.biCompression = 0
        bits = ctypes.c_void_p()
        dc_screen = user32.GetDC(0)
        dc_mem = gdi32.CreateCompatibleDC(dc_screen)
        hbmp = gdi32.CreateDIBSection(dc_mem, ctypes.byref(bmi), 0, ctypes.byref(bits), None, 0)
        old_bmp = gdi32.SelectObject(dc_mem, hbmp)
        ctypes.memmove(bits, data, len(data))

        src = _POINT(0, 0)
        size = _SIZE(w, h)
        blend = _BLENDFUNCTION(0, 0, int(alpha), 1)  # AC_SRC_OVER / AC_SRC_ALPHA
        if move:
            # 只有在需要“搬窗口”时才把位置传给 UpdateLayeredWindow（它带 SETPOSITION 会挪窗）
            rect = _RECT()
            user32.GetWindowRect(hwnd, ctypes.byref(rect))
            dst = _POINT(rect.left, rect.top)
            ok = user32.UpdateLayeredWindow(hwnd, dc_screen, ctypes.byref(dst), ctypes.byref(size),
                                            dc_mem, ctypes.byref(src), 0, ctypes.byref(blend), 2)
        else:
            # 常规重绘：位置传 NULL，只换位图，窗口纹丝不动（否则每次重画都触发一次 SETPOSITION）
            ok = user32.UpdateLayeredWindow(hwnd, dc_screen, None, ctypes.byref(size),
                                            dc_mem, ctypes.byref(src), 0, ctypes.byref(blend), 2)
        try:
            # 必须先把旧位图选回去，否则 DeleteObject 会失败（句柄泄漏 → 越用越卡）
            gdi32.SelectObject(dc_mem, old_bmp)
            gdi32.DeleteObject(hbmp)
            gdi32.DeleteDC(dc_mem)
            user32.ReleaseDC(0, dc_screen)
        except Exception as e:
            log_err("layered_cleanup", e)
        if not ok:
            err = ctypes.windll.kernel32.GetLastError()
            if hwnd not in _LAYERED_FAIL_LOGGED:
                _LAYERED_FAIL_LOGGED.add(hwnd)
                log_err("layered", "ULW 返回0 err=%d hwnd=%s size=%dx%d style=%#x mode=%s"
                        % (err, hwnd, w, h, style, img.mode))
            try:
                # 失败时撤掉分层样式，否则窗口会整块空白（Tk 的绘制在分层窗口上不显示）
                style2 = int(user32.GetWindowLongPtrW(hwnd, -20) or 0)
                user32.SetWindowLongPtrW(hwnd, -20, style2 & ~0x80000)
                _LAYERED_READY.discard(hwnd)
                # 光改样式不生效，必须再来一次 FRAMECHANGED，否则窗口还是分层状态，
                # Tk 的抠色键会被忽略 → 四角露出近黑的 KEY 色（就是那种黑角）
                try:
                    user32.SetWindowPos(hwnd, None, 0, 0, 0, 0,
                                        0x0002 | 0x0001 | 0x0004 | 0x0010 | 0x0020)
                except Exception:
                    pass
                # 撤掉分层样式会同时废掉 Tk 的抠色键，这里重新设一遍把色键恢复回来
                try:
                    win.wm_attributes("-transparentcolor", "")
                    win.wm_attributes("-transparentcolor", KEY)
                except Exception:
                    pass
                # 双保险：窗口本身裁成圆角，就算色键没生效也不会出现黑角
                win_round_region(win, w, h)
            except Exception:
                pass
        return bool(ok)
    except Exception as e:
        log_err("layered", e)
        return False


def parse_hm(s):
    try:
        h, m = s.split(":")
        return int(h) * 60 + int(m)
    except Exception:
        return 540


def fmt_hm(minutes):
    minutes %= 1440
    return "%02d:%02d" % (minutes // 60, minutes % 60)


# ---------------- 系统能力
class LASTINPUTINFO(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]


def idle_seconds():
    try:
        lii = LASTINPUTINFO()
        lii.cbSize = ctypes.sizeof(LASTINPUTINFO)
        if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(lii)):
            return 0
        now = ctypes.windll.kernel32.GetTickCount64()
        return max(0, (now - lii.dwTime) / 1000.0)
    except Exception:
        return 0


class _RECT(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                ("right", ctypes.c_long), ("bottom", ctypes.c_long)]


class _MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_uint), ("rcMonitor", _RECT),
                ("rcWork", _RECT), ("dwFlags", ctypes.c_uint)]


def cursor_work_area():
    """鼠标所在那块屏的可用区域（不含任务栏）：(x, y, w, h)；失败返回 None"""
    try:
        from ctypes import wintypes
        pt = wintypes.POINT()
        ctypes.windll.user32.GetCursorPos(ctypes.byref(pt))
        hmon = ctypes.windll.user32.MonitorFromPoint(pt, 2)   # 2 = 最近的显示器
        if not hmon:
            return None
        mi = _MONITORINFO()
        mi.cbSize = ctypes.sizeof(_MONITORINFO)
        if not ctypes.windll.user32.GetMonitorInfoW(hmon, ctypes.byref(mi)):
            return None
        r = mi.rcWork
        return r.left, r.top, r.right - r.left, r.bottom - r.top
    except Exception:
        return None


def startup_lnk():
    d = os.path.join(os.environ.get("APPDATA", ""),
                     r"Microsoft\Windows\Start Menu\Programs\Startup")
    return os.path.join(d, "水叮咚.lnk")


def autostart_on():
    return os.path.exists(startup_lnk())


def set_autostart(enable):
    lnk = startup_lnk()
    if not enable:
        try:
            if os.path.exists(lnk):
                os.remove(lnk)
            return True
        except Exception as e:
            log_err("del_autostart", e)
            return False
    if getattr(sys, "frozen", False):
        # 开机自启走 --auto 安静启动：只挂悬浮水滴，不展开主页；也避免和守护
        # 心跳实例竞争时，迟到的实例按「双击唤出主页」逻辑把主进程吵醒。
        target, args = sys.executable, "--auto"
        workdir = os.path.dirname(sys.executable)
    else:
        exe = sys.executable
        pyw = os.path.join(os.path.dirname(exe), "pythonw.exe")
        target = pyw if os.path.exists(pyw) else exe
        args = '"%s"' % os.path.abspath(__file__)
        workdir = os.path.dirname(os.path.abspath(__file__))
    ps = ("$W = New-Object -ComObject WScript.Shell\n"
          "$s = $W.CreateShortcut('%s')\n"
          "$s.TargetPath = '%s'\n"
          "$s.Arguments = '%s'\n"
          "$s.WorkingDirectory = '%s'\n"
          "$s.Description = '%s'\n"
          "$s.WindowStyle = 7\n"
          "$s.Save()\n") % (lnk.replace("'", "''"), target.replace("'", "''"),
                            args.replace("'", "''"), workdir.replace("'", "''"), APP_TITLE)
    try:
        f = tempfile.NamedTemporaryFile("w", suffix=".ps1", delete=False, encoding="utf-8-sig")
        f.write(ps)
        f.close()
        subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", f.name],
                       creationflags=0x08000000, timeout=20)
        os.unlink(f.name)
    except Exception as e:
        log_err("set_autostart", e)
    return os.path.exists(lnk)


def beep():
    try:
        import winsound
        winsound.PlaySound("SystemExclamation", winsound.SND_ALIAS | winsound.SND_ASYNC)
    except Exception:
        try:
            ctypes.windll.user32.MessageBeep(0x40)
        except Exception:
            pass


# ---------------- 系统托盘图标（通知区域，右下角常驻，右键可管理）
WM_TRAY = 0x8000 + 1
WM_RBUTTONUP = 0x0205
WM_LBUTTONUP = 0x0202
WM_LBUTTONDBLCLK = 0x0203


class TrayIcon:
    def __init__(self, app):
        self.app = app
        self.queue = queue.Queue()
        self.hwnd = None
        self.nid = None
        self._proc = None
        self._class = None
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        try:
            from ctypes import wintypes as wt
            user32 = ctypes.windll.user32
            kernel32 = ctypes.windll.kernel32
            LRESULT = ctypes.c_ssize_t
            WPARAM = ctypes.c_size_t
            LPARAM = ctypes.c_ssize_t
            WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wt.HWND, wt.UINT, WPARAM, LPARAM)

            class GUID(ctypes.Structure):
                _fields_ = [("Data1", wt.DWORD), ("Data2", wt.WORD), ("Data3", wt.WORD),
                            ("Data4", ctypes.c_byte * 8)]

            class NOTIFYICONDATAW(ctypes.Structure):
                _fields_ = [("cbSize", wt.DWORD), ("hWnd", wt.HWND), ("uID", wt.UINT),
                            ("uFlags", wt.UINT), ("uCallbackMessage", wt.UINT), ("hIcon", wt.HICON),
                            ("szTip", wt.WCHAR * 128), ("dwState", wt.DWORD), ("dwStateMask", wt.DWORD),
                            ("szInfo", wt.WCHAR * 256), ("uVersion", wt.UINT), ("szInfoTitle", wt.WCHAR * 64),
                            ("dwInfoFlags", wt.DWORD), ("guidItem", GUID), ("hBalloonIcon", wt.HICON)]

            class WNDCLASSW(ctypes.Structure):
                _fields_ = [("style", wt.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int),
                            ("cbWndExtra", ctypes.c_int), ("hInstance", wt.HINSTANCE), ("hIcon", wt.HICON),
                            ("hCursor", wt.HANDLE), ("hbrBackground", wt.HBRUSH),
                            ("lpszMenuName", wt.LPCWSTR), ("lpszClassName", wt.LPCWSTR)]

            def wndproc(hwnd, msg, wparam, lparam):
                try:
                    if msg == WM_TRAY:
                        m = lparam & 0xFFFF
                        if m == WM_RBUTTONUP:
                            self.queue.put("menu")
                        elif m in (WM_LBUTTONUP, WM_LBUTTONDBLCLK):
                            self.queue.put("show")
                        return 0
                    return user32.DefWindowProcW(hwnd, msg, wparam, lparam)
                except Exception as e:
                    log_err("wndproc", e)
                    return 0

            user32.DefWindowProcW.restype = LRESULT
            user32.DefWindowProcW.argtypes = [wt.HWND, wt.UINT, WPARAM, LPARAM]
            user32.CreateWindowExW.restype = wt.HWND
            user32.CreateWindowExW.argtypes = [wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD,
                                               ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                               wt.HWND, wt.HANDLE, wt.HINSTANCE, wt.LPVOID]

            self._proc = WNDPROC(wndproc)
            hinst = kernel32.GetModuleHandleW(None)
            cls = "ShuiDingDongTray_%d" % os.getpid()
            self._class = cls
            wc = WNDCLASSW()
            wc.style = 0
            wc.lpfnWndProc = self._proc
            wc.hInstance = hinst
            wc.lpszClassName = cls
            user32.RegisterClassW(ctypes.byref(wc))

            HWND_MESSAGE = wt.HWND(-3)
            self.hwnd = user32.CreateWindowExW(0, cls, "ShuiDingDongTray", 0, 0, 0, 0, 0,
                                               HWND_MESSAGE, None, hinst, None)

            hicon = None
            ico = res_path("icon.ico")
            if os.path.exists(ico):
                user32.LoadImageW.restype = wt.HICON
                user32.LoadImageW.argtypes = [wt.HINSTANCE, wt.LPCWSTR, wt.UINT, ctypes.c_int,
                                              ctypes.c_int, wt.UINT]
                hicon = user32.LoadImageW(None, ico, 1, 0, 0, 0x10 | 0x40)  # LOADFROMFILE|DEFAULTSIZE
            if not hicon:
                try:
                    shell32e = ctypes.windll.shell32
                    shell32e.ExtractIconExW.restype = wt.UINT
                    large = wt.HICON()
                    small = wt.HICON()
                    n = shell32e.ExtractIconExW(sys.executable, 0, ctypes.byref(large),
                                                ctypes.byref(small), 1)
                    hicon = small if n else large
                except Exception as e:
                    log_err("tray_icon", e)
                    hicon = 0
            if not hicon:
                log_err("tray_icon", "无法加载图标，托盘图标会是空白（ico=%s）" % ico)

            nid = NOTIFYICONDATAW()
            nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
            nid.hWnd = self.hwnd
            nid.uID = 1
            nid.uFlags = 0x1 | 0x2 | 0x4  # MESSAGE | ICON | TIP
            nid.uCallbackMessage = WM_TRAY
            nid.hIcon = hicon
            nid.szTip = "水叮咚 · 喝水提醒（右键管理）"
            self.nid = nid
            shell32 = ctypes.windll.shell32
            shell32.Shell_NotifyIconW.restype = wt.BOOL
            shell32.Shell_NotifyIconW.argtypes = [wt.DWORD, ctypes.POINTER(NOTIFYICONDATAW)]
            ok = shell32.Shell_NotifyIconW(0, ctypes.byref(nid))  # NIM_ADD
            if not ok:
                log_err("tray", "Shell_NotifyIconW FAILED hicon=%s" % hicon)

            msg = wt.MSG()
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) != 0:
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))
        except Exception as e:
            log_err("tray", e)

    def remove(self):
        try:
            if self.nid:
                ctypes.windll.shell32.Shell_NotifyIconW(2, ctypes.byref(self.nid))  # NIM_DELETE
            if self.hwnd:
                ctypes.windll.user32.PostMessageW(self.hwnd, 0x0012, 0, 0)  # WM_QUIT
        except Exception as e:
            log_err("tray_remove", e)


# ---------------- 主程序
class App:
    W, H = 344, 540

    def __init__(self):
        first_run = not os.path.exists(CFG_PATH)
        self.cfg = load_json(CFG_PATH, DEFAULT_CFG)
        # 老版本设置迁移
        try:
            with open(CFG_PATH, "r", encoding="utf-8") as f:
                raw = json.load(f)
            if isinstance(raw, dict):
                ver = int(raw.get("ver", 0))
                if ver < 2:
                    if int(raw.get("glass", 250)) == 250:
                        self.cfg["glass"] = 200
                    if raw.get("idle_pause") is True or "idle_pause" not in raw:
                        self.cfg["idle_pause"] = False
                if ver < 3 and "ranges" not in raw:
                    s = raw.get("start", "09:00")
                    e = raw.get("end", "22:00")
                    self.cfg["ranges"] = [[s, e]]
                if ver < 4:
                    # 4.0 的新默认：每杯 100ml、时段 09-12 / 13-18；
                    # 只改还是旧默认值的情况，用户自己改过的不动
                    if int(self.cfg.get("glass", 100)) == 200:
                        self.cfg["glass"] = 100
                    old_rs = [[["08:30", "12:00"], ["13:30", "22:00"]],
                              [["09:00", "22:00"]], [["09:00", "12:00"], ["13:30", "22:00"]]]
                    try:
                        if self.cfg.get("ranges") in old_rs:
                            self.cfg["ranges"] = [["09:00", "12:00"], ["13:00", "18:00"]]
                    except Exception:
                        pass
                if ver < 9:
                    # 9.0 起视力保护默认开启（用户之后仍可在设置里关掉）
                    self.cfg["eye_care"] = True
                if ver < 10:
                    # 10 起开机自启默认打开（只补这一次，之后仍可在设置里关掉）
                    self.cfg["force_autostart"] = True
                    # 间隔时间默认恢复成 60 分钟
                    self.cfg["interval"] = 60
                if ver < 11:
                    # 11 起视力保护重新默认打开
                    self.cfg["eye_care"] = True
                if ver < 12:
                    # 12 起自启改成「启动项丢了会自动补」
                    self.cfg["autostart_want"] = True
                if ver < 13:
                    # 13 起抖动提醒文字默认只停 3 秒（还停在旧默认 8 秒的才改）
                    if int(raw.get("nudge_secs", 8) or 8) == 8:
                        self.cfg["nudge_secs"] = 3
                if ver < 14:
                    # 14 起：文字气泡停留拆成「跳动」和「抖动」两个值，默认 2 秒 / 8 秒
                    self.cfg["nudge_jump_secs"] = 2
                    self.cfg["nudge_shake_secs"] = 8
                    self.cfg["theme"] = 1 if self.cfg.get("night") else 0
                if ver < 15:
                    # 15 起不再用「几套主题」，改成 日/夜 开关 + 色盘调整套色调
                    self.cfg["theme"] = 1 if self.cfg.get("night") else 0
                    self.cfg["tint"] = None
                if ver < 17:
                    # 17 起抖动档位多了「随机 15~25」「随机 25~35」两档，随机档从 2 个变 4 个：
                    # 旧下标 2~7（固定 5~30 分钟）整体后移 2 位；旧默认（随机 8~15）挪到新默认
                    old_i = raw.get("nudge_idx", None)
                    try:
                        if old_i is not None:
                            old_i = int(old_i)
                            if old_i == 1:
                                self.cfg["nudge_idx"] = 2       # 旧默认 → 新默认「随机 15~25 分钟」
                            elif old_i >= 2:
                                self.cfg["nudge_idx"] = min(9, old_i + 2)
                    except Exception:
                        pass
                if ver < 16:
                    # 16 起：每日目标默认 1500（仍停在旧默认 1300 的才改）；
                    # 「达标后停止提醒」拆成强制 / 提前 / 抖动三处，默认都开
                    if int(raw.get("goal", 1500) or 1500) == 1300:
                        self.cfg["goal"] = 1500
                    self.cfg["stop_at_goal_force"] = True
                    self.cfg["stop_at_goal_pre"] = True
                    self.cfg["stop_at_goal_nudge"] = True
        except Exception:
            pass
        self.cfg.setdefault("nudge_jump_secs", 2)
        self.cfg.setdefault("nudge_shake_secs", 5)
        self.cfg.setdefault("force_enabled", True)
        self.cfg.setdefault("pre_enabled", True)
        self.cfg.setdefault("nudge_enabled", True)
        self.cfg.setdefault("stop_at_goal_force", True)
        self.cfg.setdefault("stop_at_goal_pre", True)
        self.cfg.setdefault("stop_at_goal_nudge", True)
        self.cfg.setdefault("theme", 1 if self.cfg.get("night") else 0)
        self.cfg.setdefault("tint", None)
        if not isinstance(self.cfg.get("tint_presets"), list) or not self.cfg.get("tint_presets"):
            self.cfg["tint_presets"] = ["#FF6900", "#F9CEDE", "#86D295", "#E0A800"]
        else:
            # 旧版预设黄太浅、白底发糊：老配置里的旧黄一并换成加深后的金黄
            self.cfg["tint_presets"] = ["#E0A800" if str(p).upper() == "#F9E27D" else p
                                        for p in self.cfg["tint_presets"]]
        if str(self.cfg.get("tint") or "").upper() == "#F9E27D":
            self.cfg["tint"] = "#E0A800"
        self.cfg["ver"] = 17
        self._fix_ranges()
        self.data = load_json(LOG_PATH, None)
        if not isinstance(self.data, dict) or "date" not in self.data:
            self.data = {"date": str(date.today()), "intake": 0, "log": [], "history": {}}

        now = time.time()
        self.cycle_start = now
        self.snooze_until = 0.0
        self.forced_shown = False
        self.force_back = None
        self.force_card = None
        self.force_origin = (0, 0)
        self._dim_base = None
        self.force_count = 5
        self.confirm_card = None
        self.confirm_action = None
        self.confirm_count = 5
        self.paused_until = 0.0
        self.muted_date = None
        self.popup = None
        self.popup_deadline = 0.0
        self.hover = None
        self.last_key = None
        self.bubble_win = None
        self.settings = None
        self.color_panel = None
        self.tray = None

        # 小水滴：单击说一句好处、双击开主页；贴边折叠
        self.fold = None
        self.fold_zone = 34
        self.tip_win = None
        self.amount_tip = None
        self._wave_phase = 0.0
        self._fold_timer = None
        self.phrase_last = -1
        self.popup_phrase_last = -1
        self.popup_phrase = ""
        self._last_click = 0
        self._click_timer = None

        # 「喝一口」：每次记 30ml，顺延提醒 10 分钟（10 分钟冷却）
        self.sip_delay_ts = 0.0
        self.tip_hit = None
        self.tip_timer = None
        self.toast_win = None
        self.toast_timer = None

        # 视力保护：开启后每小时全屏提示 60 秒
        self.eye_win = None
        self.eye_deadline = 0.0
        self.eye_last = time.time()
        self.eye_timer = None
        self.eye_hits = {}
        self.eye_count = 0
        self._eye_box = None

        self.root = tk.Tk()
        self.root.withdraw()
        self.root.title(APP_TITLE)
        # 隐藏的 Tk 主窗口默认带一枚 Tk 羽毛图标，会在任务栏留一个按钮；
        # 加 WS_EX_TOOLWINDOW 把它排除出任务栏（本程序全部走悬浮小窗，不需要任务栏入口）。
        try:
            _u = ctypes.windll.user32
            _u.GetWindowLongPtrW.restype = ctypes.c_void_p
            _u.GetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int]
            _u.SetWindowLongPtrW.restype = ctypes.c_void_p
            _u.SetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p]
            _rh = self.root.winfo_id()
            _st = int(_u.GetWindowLongPtrW(_rh, -20) or 0)
            _u.SetWindowLongPtrW(_rh, -20, _st | 0x00000080)  # WS_EX_TOOLWINDOW
            _u.SetWindowPos.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int, ctypes.c_int,
                                        ctypes.c_int, ctypes.c_int, ctypes.c_uint]
            _u.SetWindowPos(_rh, None, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010 | 0x0020)
        except Exception as e:
            log_err("root_taskbar", e)
        # 任何 Tk 回调里抛异常都只记日志，不让整个进程退出
        self.root.report_callback_exception = self._tk_exception

        self._roll_date()

        set_theme(int(self.cfg.get("theme", 1 if self.cfg.get("night") else 0) or 0))
        set_tint(hex_rgb(self.cfg.get("tint")))
        _bt, _bb = self._main_bg()
        self.base_main = make_card(self.W, self.H, 26, _bt, _bb)
        self.main = self._new_window(self.W, self.H)
        self.main.withdraw()
        self.main.bind("<ButtonPress-1>", self.on_press)
        self.main.bind("<B1-Motion>", self.on_drag)
        self.main.bind("<ButtonRelease-1>", self.on_release)
        self.main.bind("<Motion>", self.on_motion)
        self.main.bind("<Leave>", lambda e: self._set_hover(None))
        self.main.bind("<Button-3>", self.on_right)

        self.bw = 64
        self._hotkey_hit = False
        self._start_hotkey()
        self.base_bub = None

        self._place_main()
        self.draw_main(force=True)
        if getattr(sys, "frozen", False) and (first_run or self.cfg.get("autostart_want", True)):
            # 首次运行 / 用户想要自启：启动项丢了就自动补回来（exe 换路径也会跟着修）
            if not autostart_on():
                threading.Thread(target=lambda: set_autostart(True), daemon=True).start()
            self.cfg["force_autostart"] = False      # 只补一次，之后以设置里的开关为准
        self.tray = None          # 不做托盘图标，管理全部走右键菜单
        self.save()
        self.minimize()          # 默认收起为右侧小水滴，点一下再展开主页面
        self._schedule_nudge()   # 每 8~15 分钟随机抖一下 + 说话框
        self.root.after(1000, self._tick)

    # -------- 任务栏图标（主卡片无边框，所以用一个小窗口挂任务栏按钮）
    def _init_taskbar(self):
        try:
            self.task_win = tk.Toplevel(self.root)
            self.task_win.title(APP_TITLE)
            ico = res_path("icon.ico")
            try:
                if os.path.exists(ico):
                    self.task_win.iconbitmap(ico)
                elif getattr(sys, "frozen", False):
                    self.task_win.iconbitmap(sys.executable)
            except Exception as e:
                log_err("taskbar_icon", e)
            self.task_win.geometry("300x80+-6000+-6000")
            self.task_win.protocol("WM_DELETE_WINDOW", self.quit)
            self._task_ready = False
            self.task_win.bind("<Map>", self._task_map)
            self.root.after(700, self._task_iconify)
        except Exception as e:
            log_err("taskbar", e)

    def _task_iconify(self):
        try:
            if self.task_win and self.task_win.winfo_exists():
                self.task_win.iconify()
                self._task_ready = True
        except Exception as e:
            log_err("taskbar_iconify", e)

    def _task_map(self, e):
        if not getattr(self, "_task_ready", False):
            return
        try:
            if self.task_win.state() == "normal":
                self.restore()
                self.root.after(200, self._task_iconify)
        except Exception:
            pass

    # -------- 窗口
    # -------- 绘制工具：优先真半透明（分层窗口），失败回退抠色
    def _label_of(self, win):
        return getattr(win, "_label", None) or getattr(win, "label", None)

    def _paint(self, win, img, apply_tint=True):
        raw = img                         # 原始图：重试/待画都存它，保证只上一次色（多次上色会越染越重）
        win._apply_tint = apply_tint      # 补画/重试沿用同一开关，避免色盘图被二次染色
        img = themed(img) if apply_tint else img   # 色盘的 SV/色相条是全彩色，整体过 themed 会被误染色，故跳过
        lab = self._label_of(win)
        # 先把刚设的 geometry 落定，否则分层窗口会按旧的 winfo_x 贴回去（动画看起来不动）
        try:
            win.update_idletasks()
        except Exception:
            pass
        mapped = False
        try:
            mapped = bool(win.winfo_ismapped())
        except Exception:
            pass
        if not mapped:
            # 还没显示：先存下这张图，等窗口真正显示出来再画。
            # 否则会先贴一张“抠色图”，等分层生效时四角露出近黑的 KEY 色。
            win._pending_img = raw
            self._arm_paint(win)
            return
        # 窗口映射后再补 WS_EX_TOOLWINDOW：建窗即刻改会被 Tk 初始化覆盖，导致悬浮窗出现在任务栏
        if not getattr(win, "_excl_tb", False):
            _exclude_taskbar(win)
            win._excl_tb = True
        # 分层窗口和 Tk 的 -transparentcolor 色键互斥，先撤掉色键再试真透明
        if mapped:
            try:
                if win.wm_attributes("-transparentcolor"):
                    win.wm_attributes("-transparentcolor", "")
            except Exception:
                pass
            # 内容没变就什么都不做：每秒重画、鼠标划过都会走到这里，
            # 每次都重贴一遍位图会让整张卡片闪一下（看起来像“跳动”）
            try:
                sig = (img.size, zlib.crc32(img.tobytes()))
            except Exception:
                sig = None
            if (sig is not None and sig == getattr(win, "_paint_sig", None)
                    and getattr(win, "_layer_ok", False)
                    and int(win.winfo_width()) == img.size[0]
                    and int(win.winfo_height()) == img.size[1]):
                return
            if not getattr(win, "_layer_ok", False):
                # 首帧/回退时：窗口先裁成圆角，别让矩形角露在黑底上
                win_round_region(win, img.size[0], img.size[1])
            if apply_layered(win, img, fresh=not getattr(win, "_layer_ok", False)):
                win._layer_ok = True
                win._paint_sig = sig
                win_clear_region(win)      # 真透明生效了，恢复带抗锯齿的圆角
                try:
                    if lab is not None:
                        lab.configure(image="")
                    win._img_ref = None
                    win._pending_img = None
                except Exception:
                    pass
                return
        # 没映射好 / 分层失败：先走色键图片顶上，映射后再自动转成真透明。
        # 回退时重新裁圆角：之前分层成功撤掉过窗口区域，这里不补会让圆角外露出近黑 KEY 色（黑角）。
        try:
            win_round_region(win, img.size[0], img.size[1])
        except Exception:
            pass
        try:
            win.wm_attributes("-transparentcolor", KEY)
        except Exception:
            pass
        ph = to_photo(img)
        if lab is not None:
            try:
                lab.configure(image=ph)
            except Exception:
                pass
        win._img_ref = ph
        # 分层没成功（含首帧时序 87）：无论是否已映射，都排一次延迟重试，
        # 不能让窗口永久卡在色键兜底（露近黑 KEY 角）。
        win._pending_img = raw
        self._arm_paint(win)

    def _arm_paint(self, win):
        """窗口还没映射：只留一个 120ms 的补画任务。收起状态下每秒重绘也只排一次，
        不会像以前那样一叠一叠地攒回调，唤出时一下子抽出十几帧（看起来像在一次一次下载内容）"""
        if getattr(win, "_paint_job", None):
            return
        def later():
            win._paint_job = None
            try:
                if not win.winfo_exists():
                    return
                img = getattr(win, "_pending_img", None)
                if img is not None and win.winfo_ismapped():
                    self._paint(win, img, getattr(win, "_apply_tint", True))
            except Exception:
                pass
        try:
            win._paint_job = win.after(120, later)
        except Exception:
            pass

    def _flush_paint(self, win):
        """窗口刚显示出来（<Map>）：把待画的那一张补上"""
        try:
            if not win.winfo_exists():
                return
            img = getattr(win, "_pending_img", None)
            if img is not None and win.winfo_ismapped():
                self._paint(win, img, getattr(win, "_apply_tint", True))
        except Exception:
            pass

    def _new_window(self, w, h, key=True):
        top = tk.Toplevel(self.root)
        top.overrideredirect(True)
        top.configure(bg=KEY)
        if key:
            top.wm_attributes("-transparentcolor", KEY)
        top.wm_attributes("-topmost", True)
        lab = tk.Label(top, bg=KEY, bd=0, highlightthickness=0, padx=0, pady=0)
        lab.place(x=0, y=0, width=int(w * SCALE), height=int(h * SCALE))
        top._label = lab
        top.bind("<Map>", lambda e: self._flush_paint(top), add="+")
        _exclude_taskbar(top)
        return top

    def _place_main(self):
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        pos = self.cfg.get("pos")
        if pos and isinstance(pos, list) and len(pos) == 2:
            x, y = int(pos[0]), int(pos[1])
        else:
            x, y = sw - int(self.W * SCALE) - 26, 72
        x = max(0, min(x, sw - int(self.W * SCALE)))
        y = max(0, min(y, sh - int(self.H * SCALE) - 10))
        self.main.geometry("%dx%d+%d+%d" % (int(self.W * SCALE), int(self.H * SCALE), x, y))

    # -------- 数据
    def _tk_exception(self, exc, val, tb):
        """Tk 回调异常兜底：写 error.log，进程继续跑"""
        try:
            import traceback as _tb
            log_err("tk_callback", Exception("".join(_tb.format_exception(exc, val, tb))))
        except Exception:
            pass

    def _roll_date(self):
        today = str(date.today())
        if self.data["date"] != today:
            old = self.data["date"]
            self.data.setdefault("history", {})[old] = int(self.data.get("intake", 0))
            # 全部记录都留着，不再只保留最近 60 天
            self.data.update({"date": today, "intake": 0, "log": []})
            self.muted_date = None
            self.save()

    def save(self):
        save_json(LOG_PATH, self.data)
        save_json(CFG_PATH, self.cfg)

    def add(self, ml):
        self.data["intake"] = int(self.data.get("intake", 0)) + int(ml)
        self.data.setdefault("log", []).append({"t": datetime.now().strftime("%H:%M"), "ml": int(ml)})
        self.save()
        self.draw_main(force=True)

    def undo(self):
        lg = self.data.get("log", [])
        if not lg:
            return
        last = lg.pop()
        self.data["intake"] = max(0, int(self.data.get("intake", 0)) - int(last["ml"]))
        self.save()
        self.draw_main(force=True)

    def streak(self):
        goal = self.cfg["goal"]
        hist = dict(self.data.get("history", {}))
        hist[str(date.today())] = self.data.get("intake", 0)
        n = 0
        day = date.today()
        if hist.get(str(day), 0) < goal:
            day -= timedelta(days=1)
        while hist.get(str(day), 0) >= goal:
            n += 1
            day -= timedelta(days=1)
        return n

    def last7(self):
        goal = max(1, self.cfg["goal"])
        hist = dict(self.data.get("history", {}))
        out = []
        for i in range(6, -1, -1):
            d = date.today() - timedelta(days=i)
            ml = self.data.get("intake", 0) if i == 0 else hist.get(str(d), 0)
            out.append((d, ml, min(1.0, ml / goal), i == 0))
        return out

    # -------- 状态
    # -------- 提醒时段（支持多段，允许跨夜）
    def _fix_ranges(self):
        rs = self.cfg.get("ranges")
        good = []
        if isinstance(rs, list):
            for it in rs:
                try:
                    s, e = str(it[0]), str(it[1])
                    s, e = fmt_hm(parse_hm(s)), fmt_hm(parse_hm(e))
                    if parse_hm(s) == parse_hm(e):
                        continue
                    good.append([s, e])
                except Exception:
                    continue
        if not good:
            good = [["09:00", "12:00"], ["13:00", "18:00"]]
        self.cfg["ranges"] = good[:4]
        self.cfg.pop("start", None)
        self.cfg.pop("end", None)

    def ranges(self):
        return self.cfg.get("ranges") or [["09:00", "12:00"], ["13:00", "18:00"]]

    def window_open(self):
        now = datetime.now()
        cur = now.hour * 60 + now.minute
        for s, e in self.ranges():
            sm, em = parse_hm(s), parse_hm(e)
            if sm <= em:
                if sm <= cur < em:
                    return True
            else:  # 跨夜，如 22:00-02:00
                if cur >= sm or cur < em:
                    return True
        return False

    def next_range_text(self):
        cur = datetime.now()
        mins = cur.hour * 60 + cur.minute
        starts = sorted(parse_hm(s) for s, _ in self.ranges())
        for st in starts:
            if st > mins:
                return fmt_hm(st)
        return fmt_hm(starts[0]) if starts else "09:00"

    def goal_reached(self):
        return int(self.data.get("intake", 0)) >= int(self.cfg["goal"])

    def stop_force(self):
        """达标后是否不再强制提醒（可在强制提醒设置里单独关掉）"""
        return bool(self.cfg.get("stop_at_goal_force", True)) and self.goal_reached()

    def stop_pre(self):
        """达标后是否不再提前提醒（可在提前提醒设置里单独关掉）"""
        return bool(self.cfg.get("stop_at_goal_pre", True)) and self.goal_reached()

    def stop_nudge(self):
        """达标后是否不再悬浮抖动提醒（可在悬浮抖动设置里单独关掉）"""
        return bool(self.cfg.get("stop_at_goal_nudge", True)) and self.goal_reached()

    def pre_loop_active(self):
        """提前提醒还要不要继续弹（开关打开且没被达标停掉）"""
        return bool(self.cfg.get("pre_enabled", True)) and not self.stop_pre()

    def force_effective(self):
        """强制提醒是否真的会打断（开关打开且没被达标停掉）"""
        return bool(self.cfg.get("force_enabled", True)) and not self.stop_force()

    def status(self):
        if self.muted_date == date.today():
            return ("今天已关闭提醒", "muted")
        if self.paused_until > time.time():
            return ("已暂停 · %s 恢复" % datetime.fromtimestamp(self.paused_until).strftime("%H:%M"), "paused")
        if not self.window_open():
            return ("时段外 · %s 开始" % self.next_range_text(), "range")
        if self.stop_force() and self.stop_pre() and self.stop_nudge():
            return ("今日目标达成，提醒休息", "done")
        if self.goal_reached():
            # 只停了其中一部分：其余提醒照常走
            return ("今日目标达成 · 仍在提醒", "ok")
        return ("下次强制提醒", "ok")

    def can_fire(self):
        if self.status()[1] != "ok":
            return False
        if self.cfg["idle_pause"] and idle_seconds() > 600:
            return False
        return True

    # -------- 两段式提醒时间
    def pre_offset(self):
        """提前几分钟先提醒一次（默认 5，间隔太短时自动收缩）"""
        m = int(self.cfg.get("pre_min", 5) or 5)
        return min(max(1, int(self.cfg["interval"]) - 1), max(1, m))

    def pre_ts(self):
        return self.cycle_start + (self.cfg["interval"] - self.pre_offset()) * 60

    def official_ts(self):
        return self.cycle_start + self.cfg["interval"] * 60

    def next_prompt_ts(self):
        now = time.time()
        if now < self.official_ts():
            return min(max(self.pre_ts(), self.snooze_until), self.official_ts())
        return self.official_ts()

    # -------- 主卡片
    def _main_bg(self):
        """主页卡片背景两端色：日间直接取当前 pal 的 top/bot 平滑渐变，避免 themed 按明度
        分段把渐变压成几段平涂色带（换彩主题时出现明显上下分层）；夜间沿用固定底色。"""
        if not NIGHT:
            pal = active_palette()
            return pal["top"], pal["bot"]
        return CARD_TOP, CARD_BOT

    def draw_main(self, force=False):
        if not self.main.winfo_exists():
            return
        st = self.status()
        if self.force_back is not None:
            st = ("该喝水了 · 强制提醒中", "force")
        remain = max(0, int(self.next_prompt_ts() - time.time()))
        remain_txt = "%02d:%02d" % (remain // 60, remain % 60)
        if remain <= 0 and self.popup and self.popup.winfo_exists():
            remain_txt = "待确认"
        intake = int(self.data.get("intake", 0))
        goal = int(self.cfg["goal"])
        ratio = min(1.0, intake / max(1, goal))
        key = (intake, remain_txt, st, self.hover, goal, len(self.data.get("log", [])),
               int(max(0, self.snooze_until - time.time())),
               int(time.time()) if self.force_back is None else "F")
        if key == self.last_key and not force:
            return
        self.last_key = key

        p = P(self.base_main)
        W, H = self.W, self.H
        pal = None if NIGHT else active_palette()
        npl = night_palette() if NIGHT else None
        def _pk(name, fallback):
            if pal is not None:
                return pal.get(name) or fallback
            if npl is not None and name in npl:
                return npl.get(name) or fallback
            return fallback
        p.rr((0.5, 0.5, W - 0.5, H - 0.5), 26, outline=_pk("border", BORDER), width=1)

        # 顶部
        p.ell(34, 34, 17, fill=_pk("soft", ACCENT_SOFT))
        p.drop(34, 34, 11.5, _pk("accent", ACCENT))
        p.text(58, 26, APP_NAME, 15.5, _pk("text", TEXT), "lm", True)
        p.text(58, 46, "今天已喝 %d 次" % len(self.data.get("log", [])), 8.6, _pk("muted", MUTED), "lm")

        hov = self.hover
        for nm, cx in (("night", 232), ("color", 262), ("min", 292), ("close", 322)):
            if hov == nm:
                p.ell(cx, 34, 12, fill=_pk("soft", (228, 240, 252)))
            p.hit(nm, (cx - 14, 20, cx + 14, 48))
        # 日 / 夜 切换：太阳 ↔ 月牙图标（与最小化、关闭同尺寸同间距）
        _icol = _pk("dk", ACCENT_DK) if hov == "night" else _pk("muted", MUTED)
        if NIGHT:
            # 月亮：标准月牙（两圆相减，中间镂空是真透明）+ 一颗小星，一眼能看懂
            try:
                from PIL import ImageDraw as _ID
                _r = 2
                _b = int(22 * _r)
                msk = Image.new("L", (_b, _b), 0)
                dm = _ID.Draw(msk)
                _c = _b / 2.0
                dm.ellipse([_c - 8.0 * _r, _c - 8.0 * _r, _c + 8.0 * _r, _c + 8.0 * _r], fill=255)
                dm.ellipse([_c - 3.2 * _r, _c - 9.8 * _r, _c + 12.8 * _r, _c + 6.2 * _r], fill=0)
                # 小星：四角星
                sx, sy, sr = _c + 6.4 * _r, _c - 6.6 * _r, 2.6 * _r
                dm.polygon([(sx, sy - sr), (sx + sr * 0.30, sy - sr * 0.30), (sx + sr, sy),
                            (sx + sr * 0.30, sy + sr * 0.30), (sx, sy + sr),
                            (sx - sr * 0.30, sy + sr * 0.30), (sx - sr, sy),
                            (sx - sr * 0.30, sy - sr * 0.30)], fill=255)
                _tone = Image.new("RGBA", (_b, _b), (238, 245, 255, 255))
                px, py = int(232 * RS) - _b // 2, int(34 * RS) - _b // 2
                p.img.paste(_tone, (px, py), msk)
            except Exception:
                log_err("night_icon", None)
        else:
            p.ell(232, 34, 4.6, fill=_icol)
            for k in range(8):
                ang = math.radians(k * 45)
                p.line([(232 + 6.6 * math.cos(ang), 34 + 6.6 * math.sin(ang)),
                        (232 + 9.0 * math.cos(ang), 34 + 9.0 * math.sin(ang))], _icol, 1.4)
        # 色盘按钮：一圈六色 + 白心，一眼看出是调色
        try:
            _pc = 9.2
            _pb = int(_pc * 2 * RS) + 2
            _pimg = Image.new("RGBA", (_pb, _pb), (0, 0, 0, 0))
            _pd = ImageDraw.Draw(_pimg)
            for k in range(6):
                cc = colorsys.hsv_to_rgb(k / 6.0, 0.78, 1.0)
                _pd.pieslice([1, 1, _pb - 1, _pb - 1], k * 60 - 90, (k + 1) * 60 - 90,
                             fill=(int(cc[0] * 255), int(cc[1] * 255), int(cc[2] * 255), 255))
            _top = _pk("top", (246, 250, 255))
            _pd.ellipse([_pb * 0.287, _pb * 0.287, _pb * 0.713, _pb * 0.713],
                        fill=(_top[0], _top[1], _top[2], 255))
            p.img.paste(_pimg, (int(262 * RS) - _pb // 2, int(34 * RS) - _pb // 2), _pimg)
            if hov == "color":
                p.ell(262, 34, 11, outline=_pk("dk", ACCENT_DK), width=1.2)
        except Exception:
            log_err("color_icon", None)
        p.line([(286, 34), (298, 34)], _pk("muted", MUTED) if hov != "min" else _pk("dk", ACCENT_DK), 1.4)
        p.line([(317, 29), (327, 39)], _pk("muted", MUTED) if hov != "close" else _pk("dk", ACCENT_DK), 1.4)
        p.line([(327, 29), (317, 39)], _pk("muted", MUTED) if hov != "close" else _pk("dk", ACCENT_DK), 1.4)

        # 延迟倒计时放左上角（只有点了「稍后」才有）；强制倒计时用下面的细进度条表示
        now_t = time.time()
        sno = int(max(0, self.snooze_until - now_t))
        # 视力保护倒计时固定在第一颗（左上角最上），延迟胶囊在它下面，不互换位置
        eye_show = bool(self.cfg.get("eye_care") and self.eye_win is None
                        and self.force_back is None)
        if eye_show:
            emin = int(self.cfg.get("eye_min", 60) or 60)
            esec = max(0, int(emin * 60 - (now_t - float(getattr(self, "eye_last", now_t)))))
            t3 = "视力保护 %02d:%02d" % (esec // 60, esec % 60)
            pw3 = p.tlen(t3, 8.6, True) + 24
            p.rr((18, 60, 18 + pw3, 84), 12,
                 fill=_pk("soft", (233, 244, 255)), outline=_pk("border", (199, 223, 246)), width=1)
            p.text(18 + pw3 / 2.0, 72, t3, 8.6, _pk("dk", ACCENT_DK), "mm", True)
        if sno > 0:
            t2 = "延迟 %02d:%02d" % (sno // 60, sno % 60)
            pw2 = p.tlen(t2, 8.6, True) + 24
            dy0 = 88 if eye_show else 60
            p.rr((18, dy0, 18 + pw2, dy0 + 24), 12,
                 fill=_pk("soft", (236, 244, 253)), outline=_pk("border", (200, 223, 246)), width=1)
            p.text(18 + pw2 / 2.0, dy0 + 12, t2, 8.6, _pk("dk", ACCENT_DK), "mm", True)

        # 圆环（白色表盘 + 进度弧）
        cx, cy, r_out, rw = W / 2, 200, 76, 13
        r_mid = r_out - rw / 2
        p.ell(cx, cy, r_out + 8, fill=_pk("top", (255, 255, 255)))
        p.ell(cx, cy, r_out + 8, outline=_pk("border", (224, 238, 250)), width=1)
        p.ell(cx, cy, r_out, outline=_pk("track", TRACK), width=rw)
        if ratio > 0.999:
            p.ell(cx, cy, r_mid, outline=_pk("accent", ACCENT), width=rw)
        elif ratio > 0.002:
            p.ring(cx, cy, r_mid, rw, 270, 270 + 360 * ratio, _pk("accent", ACCENT))

        # 环内
        num = str(intake)
        w_num = p.tlen(num, 33, True)
        w_unit = p.tlen("ml", 11)
        x0 = cx - (w_num + 5 + w_unit) / 2
        p.text(x0, cy - 14, num, 33, _pk("text", TEXT), "lm", True)
        p.text(x0 + w_num + 5, cy - 6, "ml", 11, _pk("muted", MUTED), "lm")
        p.text(cx, cy + 22, "目标 %d ml" % goal, 9.5, _pk("muted", MUTED))
        left = max(0, goal - intake)
        p.text(cx, cy + 44, ("还差 %d ml" % left) if left else "今日已达标", 10,
               _pk("accent", ACCENT) if left else GOOD, "mm", True)

        # 快捷打卡：100 / 200 / 自定义
        pw, gap, y1, y2 = 93.0, 10.0, 298, 340
        for i, (ml, label) in enumerate(((100, "＋100 ml"), (200, "＋200 ml"), (0, "自定义"))):
            x1 = 18 + i * (pw + gap)
            name = "add%d" % ml if ml else "custom"
            p.rr((x1, y1, x1 + pw, y2), 14, fill=_pk("soft", (230, 243, 255)) if hov == name else _pk("top", (255, 255, 255)),
                 outline=_pk("border", (195, 222, 248)), width=1)
            p.text(x1 + pw / 2, (y1 + y2) / 2 - 1, label, 12 if ml else 11, _pk("dk", ACCENT_DK), "mm", True)
            p.hit(name, (x1, y1, x1 + pw, y2))

        # 状态描述（「下次提醒」后面跟的是距离强制提醒的倒计时；延迟时间在左上角胶囊）
        st_txt = st[0]
        if st[1] == "ok" and self.force_back is None:
            fleft = max(0, int(self.official_ts() - time.time()))
            st_txt = "%s  %02d:%02d" % (st[0], fleft // 60, fleft % 60)
        p.text(18, 356, st_txt, 9.5, _pk("muted", MUTED) if st[1] in ("ok", "range") else _pk("dk", ACCENT_DK), "lm")
        # 强制提醒倒计时：一条进度条，越走越短（走完就进强制提醒）
        total = max(1.0, self.cfg["interval"] * 60.0)
        frac = max(0.0, min(1.0, (self.official_ts() - now_t) / total))
        p.rr((18, 376, W - 18, 384), 4, fill=_pk("track", TRACK))
        if frac > 0.02 and self.force_back is None:
            p.rr((18, 376, 18 + (W - 36) * frac, 384), 4, fill=_pk("accent", ACCENT))

        if hov == "undo":
            p.rr((278, 345, 330, 368), 10, fill=_pk("soft", (235, 244, 253)))
        p.text(326, 356, "撤回一次", 9, _pk("muted", (150, 176, 198)) if hov != "undo" else _pk("dk", ACCENT_DK), "rm")
        p.hit("undo", (278, 345, 330, 368))

        # 近 7 天小面板（主页只留数据，操作全部走右键菜单）
        bars = self.last7()
        p.rr((14.5, 396.5, W - 14.5, 525.5), 16, fill=_pk("top", (255, 255, 255)),
             outline=_pk("border", (224, 238, 250)), width=1)
        p.text(26, 414, "近 7 天", 9, _pk("muted", MUTED), "lm")
        all_x = 26 + p.tlen("近 7 天", 9) + 8
        all_w = p.tlen("全部记录 ›", 8.4)
        p.text(all_x, 414, "全部记录 ›", 8.4,
               _pk("dk", ACCENT_DK) if hov in ("hist", "histgo") else _pk("muted", (150, 178, 204)), "lm")
        # 鼠标进卡片就变色；但只有点「全部记录 ›」这行字才进历史页
        p.hit("histgo", (all_x - 8, 402, all_x + all_w + 10, 426))
        p.hit("hist", (14, 396, W - 14, 525))
        s = self.streak()
        met = sum(1 for _, _, rt, _ in bars if rt >= 1)
        if s:
            tip, tip_col = "连续达标 %d 天" % s, _pk("dk", ACCENT_DK)
        elif met:
            tip, tip_col = "近 7 天达标 %d 天" % met, _pk("dk", ACCENT_DK)
        else:
            tip, tip_col = "还没有达标记录", _pk("muted", MUTED)
        p.text(W - 26, 414, tip, 9, tip_col, "rm", True)
        p.text(W - 26, 432, "本周达标  %d/7 天" % met, 8.2,
               _pk("dk", ACCENT_DK) if met else _pk("muted", (162, 184, 206)), "rm")

        bw, start_x, base_y, max_h = 26.0, 26.0, 505.0, 55.0
        gap2 = (W - 2 * start_x - bw * 7) / 6
        for i, (d, ml, rt, is_today) in enumerate(bars):
            x1 = start_x + i * (bw + gap2)
            hgt = max(5.0, max_h * rt)
            p.rr((x1, base_y - max_h, x1 + bw, base_y), 6, fill=_pk("soft", (238, 246, 254)))
            if ml > 0:
                # 柱身统一当前主题色，不再用深浅区分达标 / 未达标
                p.rr((x1, base_y - hgt, x1 + bw, base_y), 6, fill=_pk("accent", ACCENT))
            if rt >= 1:
                # 达标：在柱顶打小勾
                p.check(x1 + bw / 2, base_y - hgt + 10, 8.0, (255, 255, 255), 1.6)
            p.text(x1 + bw / 2, base_y + 10, str(d.day), 7.5,
                   _pk("dk", ACCENT_DK) if is_today else _pk("muted", (132, 158, 182)), "mm", is_today)

        p.text(W / 2, 524, "", 8.6, _pk("muted", (104, 134, 162)), "mm")

        self._paint(self.main, p.result(W, H))
        self._photo = None
        self.hits = p.hits

    # -------- 交互
    def _hit(self, x, y):
        for name, (x1, y1, x2, y2) in getattr(self, "hits", {}).items():
            if x1 <= x <= x2 and y1 <= y <= y2:
                return name
        return None

    def _set_hover(self, name):
        if name != self.hover:
            self.hover = name
            if self.main.winfo_exists():
                self.draw_main(force=True)

    def on_motion(self, e):
        name = self._hit(e.x / SCALE, e.y / SCALE)
        if name not in ("min", "close", "undo", "custom", "hist", "histgo",
                        "night", "color") and not (name and name.startswith("add")):
            name = None
        self._set_hover(name)
        self.main.configure(cursor="hand2" if name else "")

    def on_press(self, e):
        self._press = (e.x_root, e.y_root, self.main.winfo_x(), self.main.winfo_y())
        self._moved = False

    def on_drag(self, e):
        if not hasattr(self, "_press"):
            return
        dx, dy = e.x_root - self._press[0], e.y_root - self._press[1]
        if abs(dx) + abs(dy) > 3:
            self._moved = True
        if self._moved:
            self.main.geometry("+%d+%d" % (self._press[2] + dx, self._press[3] + dy))

    def on_release(self, e):
        if getattr(self, "_moved", False):
            self.cfg["pos"] = [self.main.winfo_x(), self.main.winfo_y()]
            self.save()
            return
        self.click(self._hit(e.x / SCALE, e.y / SCALE))

    def on_right(self, e):
        m = tk.Menu(self.root, tearoff=0)
        m.add_command(label="设置…", command=self.open_settings)
        try:
            m.tk_popup(e.x_root, e.y_root)
        finally:
            try:
                m.grab_release()
            except Exception:
                pass

    def _set_auto(self, enable):
        set_autostart(enable)
        if self.settings and self.settings.win.winfo_exists():
            self.settings.render()

    def resume(self):
        self.paused_until = 0
        self.muted_date = None
        self.cycle_start = time.time()
        self.snooze_until = 0
        self.forced_shown = False
        self.draw_main(force=True)

    def click(self, name):
        if not name:
            return
        if name == "custom":
            self.open_amount(self.main, self.cfg["glass"], self.main_amount_ok)
            return
        if name.startswith("add"):
            self.restart_cycle()              # 主页记水 = 强制倒计时重新开始
            self.add(int(name[3:]))
            if self.data["intake"] >= self.cfg["goal"] and self.cfg["sound"]:
                threading.Thread(target=beep, daemon=True).start()
        elif name == "undo":
            self.undo()
        elif name == "histgo":
            self.open_history()
        elif name == "hist":
            pass                      # 卡片只是悬停变色，点了不进历史页
        elif name == "min":
            self.minimize()
        elif name == "night":
            self.cycle_theme()
            return
        elif name == "color":
            self.open_color_panel()
            return
        elif name == "close":
            self.minimize()      # 关闭按钮只是收起成小水滴，不退出
        self.draw_main(force=True)

    def cycle_theme(self):
        """主页右上角：日间 ⇄ 夜间（整体色调由旁边的色盘单独调，互不影响）"""
        set_theme(0 if NIGHT else 1)
        self.cfg["theme"] = THEME
        self.cfg["night"] = NIGHT
        self.save()
        _bt, _bb = self._main_bg()
        self.base_main = make_card(self.W, self.H, 26, _bt, _bb)
        self.draw_main(force=True)
        try:
            if self.bubble_win and self.bubble_win.winfo_exists():
                self.draw_bubble(force=True)
        except Exception:
            pass
        try:
            if getattr(self, "settings", None) and self.settings.win.winfo_exists():
                self.settings.render()
        except Exception:
            pass
        try:
            if getattr(self, "color_panel", None) and self.color_panel.win.winfo_exists():
                self.color_panel.render()
        except Exception:
            pass
        for attr in ("hidden_ui", "history_ui"):
            try:
                ui = getattr(self, attr, None)
                if ui and ui.win.winfo_exists():
                    ui.render()
            except Exception:
                pass

    def restart_cycle(self):
        """重新开始一轮强制倒计时（主页点了喝水之后调用）"""
        self.cycle_start = time.time()
        self.snooze_until = 0
        self.forced_shown = False

    def main_amount_ok(self, ml):
        self.restart_cycle()
        self.add(max(1, min(2000, int(ml))))   # 单次最多 2000 ml
        if self.data["intake"] >= self.cfg["goal"] and self.cfg["sound"]:
            threading.Thread(target=beep, daemon=True).start()
        self.draw_main(force=True)

    # -------- 自定义毫升输入
    def open_amount(self, anchor, default, on_ok):
        try:
            if getattr(self, "amount_win", None) and self.amount_win.winfo_exists():
                self.amount_win.destroy()
        except Exception:
            pass
        W, H = 300, 226
        win = self._new_window(W, H)
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        try:
            ax, ay = anchor.winfo_x(), anchor.winfo_y()
            aw, ah_ = anchor.winfo_width(), anchor.winfo_height()
        except Exception:
            ax, ay, aw, ah_ = (sw - 300) // 2, (sh - 226) // 2, 300, 226
        x = max(8, min(sw - int(W * SCALE) - 8, ax + (aw - int(W * SCALE)) // 2))
        y = max(8, min(sh - int(H * SCALE) - 8, ay + (ah_ - int(H * SCALE)) // 2))
        win.geometry("%dx%d+%d+%d" % (int(W * SCALE), int(H * SCALE), x, y))
        self.amount_win = win
        self._am_hover = None
        self._am_hits = {}

        sv = tk.StringVar(value=str(int(default)))
        entry = tk.Entry(win, textvariable=sv, bd=0, relief="flat", bg="#FFFFFF",
                         fg="#1458BA", justify="center",
                         font=("Microsoft YaHei UI", int(13 * SCALE)), insertbackground="#2980F0")
        entry.place(x=int(30 * SCALE), y=int(88 * SCALE),
                    width=int(240 * SCALE), height=int(30 * SCALE))
        entry.focus_set()
        entry.select_range(0, "end")

        def _clamp_input(*_a):
            s = sv.get().strip()
            if s == "":
                return
            if not s.isdigit():
                sv.set("".join(ch for ch in s if ch.isdigit()))
                entry.icursor("end")
                return
            if len(s) > 1 and s.startswith("0"):
                sv.set(s.lstrip("0") or "0")
                entry.icursor("end")
                return
            if int(s) > 2000:                      # 超过 2000 直接顶到 2000
                sv.set("2000")
                entry.icursor("end")
        sv.trace_add("write", _clamp_input)

        def draw(hover=None):
            p = P(make_card(W, H, 22, (255, 255, 255), (236, 246, 255)))
            p.rr((0.5, 0.5, W - 0.5, H - 0.5), 22, outline=BORDER, width=1)
            p.ell(40, 34, 15, fill=ACCENT_SOFT)
            p.drop(40, 34, 9, ACCENT)
            p.text(64, 26, "这次喝了多少", 15, TEXT, "lm", True)
            p.text(64, 46, "填实际喝下的毫升数", 8.6, MUTED, "lm")
            p.rr((24, 84, W - 24, 122), 12, fill=(255, 255, 255),
                 outline=(199, 223, 246), width=1)
            for i, ml in enumerate((100, 200, 300, 500)):
                bx1 = 24 + i * 64
                box = (bx1, 132, bx1 + 60, 164)
                key = "q%d" % ml
                p.rr(box, 11, fill=(230, 243, 255) if hover == key else (244, 250, 255),
                     outline=(205, 227, 248), width=1)
                p.text(bx1 + 30, 148, str(ml), 9.6, ACCENT_DK, "mm", True)
                self._am_hits[key] = box
            b1 = (24, 176, 144, 210)
            b2 = (156, 176, W - 24, 210)
            p.rr(b1, 13, fill=(236, 243, 251) if hover == "cancel" else (244, 249, 255),
                 outline=(205, 227, 248), width=1)
            p.text(84, 193, "取消", 10, ACCENT_DK, "mm", True)
            p.rr(b2, 13, fill=(28, 112, 226) if hover == "ok" else ACCENT)
            p.text(228, 193, "确定", 10.5, current_on(), "mm", True)
            self._am_hits["cancel"] = b1
            self._am_hits["ok"] = b2
            ph = to_photo(p.result(W, H))
            win._label.configure(image=ph)
            win._img_ref = ph

        def on_motion(e):
            x2, y2 = e.x / SCALE, e.y / SCALE
            h = None
            for k, b in self._am_hits.items():
                if b[0] <= x2 <= b[2] and b[1] <= y2 <= b[3]:
                    h = k
            win.configure(cursor="hand2" if h else "")
            if h != self._am_hover:
                self._am_hover = h
                draw(h)

        def close():
            try:
                win.destroy()
            except Exception:
                pass
            self.amount_win = None

        def ok(_=None):
            try:
                v = int(float(sv.get().strip() or default))
            except Exception:
                v = int(default)
            v = max(1, min(2000, v))
            close()
            try:
                on_ok(v)
            except Exception as e:
                log_err("amount_ok", e)

        def on_click(e):
            x2, y2 = e.x / SCALE, e.y / SCALE
            for k, b in self._am_hits.items():
                if b[0] <= x2 <= b[2] and b[1] <= y2 <= b[3]:
                    if k == "ok":
                        ok()
                    elif k == "cancel":
                        close()
                    else:
                        sv.set(k[1:])
                        entry.focus_set()
                        entry.select_range(0, "end")
                    return

        win._label.bind("<Motion>", on_motion)
        win._label.bind("<Button-1>", on_click)
        win.bind("<Return>", ok)
        win.bind("<Escape>", lambda e: close())
        draw(None)
        win.lift()
        return win

    def pause(self, minutes):
        self.paused_until = time.time() + minutes * 60
        self.draw_main(force=True)

    def _new_bubble(self):
        top = tk.Toplevel(self.root)
        top.overrideredirect(True)
        top.configure(bg=KEY)
        top.wm_attributes("-topmost", True)
        lab = tk.Label(top, bg=KEY, bd=0, highlightthickness=0, padx=0, pady=0)
        lab.place(x=0, y=0, width=int(self.bw * SCALE), height=int(self.bw * SCALE))
        top._label = lab
        # 鼠标悬停后必须「停住不动 2 秒」才显示「已喝 / 目标」，一动就收
        top.bind("<Enter>", self._hover_enter)
        top.bind("<Motion>", self._hover_motion)
        top.bind("<Leave>", self._hover_leave)
        # 悬浮态右键菜单已迁入设置页「悬浮态设置」，右键不再弹内容
        return top

    def _bub_right(self, e):
        """圆圈态 / 折叠态的右键菜单：只有一个「折叠态气泡」开关"""
        if not (self.bubble_win and self.bubble_win.winfo_exists()):
            return
        self._hover_leave()
        self.hide_tip()
        self._bub_menu_close()
        items = (("fold_bubbles", "折叠态气泡", True),
                 ("snooze_badge", "延迟提醒标签", True),
                 ("nudge_jump", "跳动提醒", True))
        W, H = 168, 120
        win = self._new_window(W, H, key=False)
        p = P(make_card(W, H, 12, (255, 255, 255), (232, 243, 253)))
        p.rr((0.5, 0.5, W - 0.5, H - 0.5), 12, outline=(176, 208, 240), width=1)
        for i, (key, label, dflt) in enumerate(items):
            cy = 22 + i * 40
            on = bool(self.cfg.get(key, dflt))
            p.rr((14, cy - 8, 30, cy + 8), 4, fill=(255, 255, 255), outline=(176, 208, 240), width=1)
            if on:
                p.check(22, cy, 7.0, ACCENT, 1.8)
            p.text(38, cy, label, 9.6, TEXT, "lm")
            p.hit("bm_%s" % key, (8, cy - 14, W - 8, cy + 14))
        p.line([(12, 82), (W - 12, 82)], (226, 238, 250), 0.8)
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        b = self.bubble_win
        ww, wh = int(W * SCALE), int(H * SCALE)
        x = min(max(6, e.x_root - ww + 16), sw - ww - 6)
        y = min(max(6, e.y_root - 8), sh - wh - 6)
        win.geometry("%dx%d+%d+%d" % (ww, wh, x, y))
        win.bind("<Button-1>", lambda ev: self._bub_menu_click(ev, win))
        win.bind("<Leave>", lambda ev: self.root.after(600, self._bub_menu_auto))
        self.bub_menu = win
        win.update_idletasks()
        cv, _ = self._framed(p.result(W, H), m=0)
        self._paint(win, cv)
        win.lift()
        self._menu_leave_at = time.time()

    def _bub_menu_click(self, e, win):
        x, y = e.x / SCALE, e.y / SCALE
        if not (0 <= x <= 168 and 0 <= y <= 120):
            return
        items = (("fold_bubbles", True), ("snooze_badge", True), ("nudge_jump", True))
        key = None
        dflt = True
        for i, (k, d) in enumerate(items):
            cy = 22 + i * 40
            if cy - 14 <= y <= cy + 14:
                key, dflt = k, d
                break
        if key is None:
            return
        self.cfg[key] = not bool(self.cfg.get(key, dflt))
        self.save()
        self._bub_menu_close()
        if key == "fold_bubbles" and self.fold:
            self.draw_bubble(force=True)
        elif key == "nudge_jump":
            self._schedule_nudge()
        elif key == "snooze_badge":
            if not self.cfg[key]:
                self.hide_snooze_badge()
            elif self.snooze_until and self.snooze_until > time.time():
                self.show_snooze_badge()

    def _bub_menu_auto(self):
        w = getattr(self, "bub_menu", None)
        if w and w.winfo_exists():
            try:
                px, py = self.root.winfo_pointerxy()
                if w.winfo_rootx() <= px <= w.winfo_rootx() + w.winfo_width() \
                        and w.winfo_rooty() <= py <= w.winfo_rooty() + w.winfo_height():
                    return
            except Exception:
                pass
            self._bub_menu_close()

    def _bub_menu_close(self):
        try:
            w = getattr(self, "bub_menu", None)
            if w and w.winfo_exists():
                w.destroy()
        except Exception:
            pass
        self.bub_menu = None

    def _hover_enter(self, _e=None):
        """鼠标进入圆圈 / 折叠态：像说明提示一样立刻浮出喝水量"""
        self.show_amount_tip()

    def _hover_motion(self, _e=None):
        """在范围内移动不收起，没有了就补一个（不动声色地保持显示）"""
        if not (getattr(self, "amount_tip", None) and self.amount_tip.winfo_exists()):
            self.show_amount_tip()

    def _hover_leave(self, _e=None):
        self.hide_amount_tip()

    def show_amount_tip(self):
        """圆圈态 / 折叠态悬浮小提示：今日 500 / 2000 ml"""
        self._amount_job = None
        try:
            if getattr(self, "amount_tip", None) and self.amount_tip.winfo_exists():
                self.amount_tip.destroy()
        except Exception:
            pass
        self.amount_tip = None
        if not (self.bubble_win and self.bubble_win.winfo_exists()):
            return
        # 鼠标已经移开就不再弹
        b = self.bubble_win
        x, y = self.root.winfo_pointerxy()
        if not (b.winfo_rootx() <= x <= b.winfo_rootx() + b.winfo_width()
                and b.winfo_rooty() <= y <= b.winfo_rooty() + b.winfo_height()):
            return
        now = int(self.data.get("intake", 0))
        goal = int(self.cfg["goal"])
        txt = "今日 %d / %d ml" % (now, goal)
        p0 = P(Image.new("RGBA", (1, 1)))
        W = int(p0.tlen(txt, 9.4)) + 30
        H = 30
        win = self._new_window(W, H, key=False)
        p = P(make_card(W, H, 11, (255, 255, 255), (232, 243, 255)))
        p.rr((0.5, 0.5, W - 0.5, H - 0.5), 11, outline=(176, 210, 240), width=1)
        p.text(W / 2.0, H / 2.0, txt, 9.4, ACCENT_DK, "mm", True)
        bx, by = b.winfo_x(), b.winfo_y()
        bw, bh = b.winfo_width(), b.winfo_height()
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        ww, wh = int(W * SCALE), int(H * SCALE)

        # 已经挂着的提醒卡片 / 强制卡 / 确认卡：小提示不能压上去
        blocked = []
        for nm in ("tip_win", "toast_win", "force_card", "confirm_card", "popup"):
            w2 = getattr(self, nm, None)
            try:
                if w2 and w2.winfo_exists():
                    blocked.append((w2.winfo_x(), w2.winfo_y(),
                                    w2.winfo_x() + w2.winfo_width(),
                                    w2.winfo_y() + w2.winfo_height()))
            except Exception:
                pass

        def clash(x0, y0, m=4):
            for r in blocked:
                if not (x0 + ww + m < r[0] or x0 - m > r[2]
                        or y0 + wh + m < r[1] or y0 - m > r[3]):
                    return True
            return False

        # 卡片在上方挡着时，小提示挪到它上面那一层
        tops = [r[1] for r in blocked
                if not (bx + bw < r[0] or bx > r[2])]
        y_up = (min(tops) - wh - 8) if tops else (by - wh - 18)
        bots = [r[3] for r in blocked
                if not (bx + bw < r[0] or bx > r[2])]
        y_dn = (max(bots) + 8) if bots else (by + bh + 18)

        # 默认就在小水滴正上方居中（不压左右两侧的任何东西）；
        # 上方放不下就依次退到上方更靠外、下方、左右，仍然避开已有卡片
        cand = [(bx + (bw - ww) // 2, by - wh - 18),          # 正上方（默认）
                (bx + (bw - ww) // 2, y_up),                  # 卡片上沿之上
                (bx - ww - 12, by + (bh - wh) // 2),          # 左
                (bx + bw + 12, by + (bh - wh) // 2),          # 右
                (bx + (bw - ww) // 2, by + bh + 18),          # 紧贴下
                (bx + (bw - ww) // 2, y_dn)]                  # 卡片下沿之下
        pick = None
        for x2, y2 in cand:
            x2 = max(6, min(sw - ww - 6, x2))
            y2 = max(6, min(sh - wh - 6, y2))
            if not clash(x2, y2):
                pick = (x2, y2)
                break
        if pick is None:                                        # 实在没地方，挑压得最少的
            best = None
            for x2, y2 in cand:
                x2 = max(6, min(sw - ww - 6, x2))
                y2 = max(6, min(sh - wh - 6, y2))
                area = 0
                for r in blocked:
                    ox = min(x2 + ww, r[2]) - max(x2, r[0])
                    oy = min(y2 + wh, r[3]) - max(y2, r[1])
                    if ox > 0 and oy > 0:
                        area += ox * oy
                if best is None or area < best[0]:
                    best = (area, x2, y2)
            pick = (best[1], best[2])
        x2, y2 = pick
        win.geometry("%dx%d+%d+%d" % (ww, wh, x2, y2))
        self.amount_tip = win
        win.update_idletasks()
        cv, _ = self._framed(p.result(W, H), m=0)
        self._paint(win, cv)
        win.lift()
        win.after(120, lambda: self._paint(win, cv) if win.winfo_exists() else None)

    def hide_amount_tip(self):
        try:
            win = getattr(self, "amount_tip", None)
            if win and win.winfo_exists():
                win.destroy()
        except Exception:
            pass
        self.amount_tip = None

    # -------- 点「稍后 1 分钟」后的延迟倒计时（挂在圆圈/折叠态下面）
    def show_snooze_badge(self):
        self.hide_snooze_badge()
        if not bool(self.cfg.get("snooze_badge", True)):
            return
        b = self.bubble_win
        if not (b and b.winfo_exists()):
            return
        W, H = 132, 32
        win = self._new_window(W, H, key=False)
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        ww, wh = int(W * SCALE), int(H * SCALE)
        bx, by = b.winfo_x(), b.winfo_y()
        bw, bh = b.winfo_width(), b.winfo_height()
        x = min(max(6, bx + (bw - ww) // 2), sw - ww - 6)
        y = min(max(6, by + bh + 8), sh - wh - 6)
        win.geometry("%dx%d+%d+%d" % (ww, wh, x, y))
        self.snooze_badge = win
        win.lift()
        self._snooze_tick()

    def _snooze_tick(self):
        win = getattr(self, "snooze_badge", None)
        if not (win and win.winfo_exists()):
            return
        left = int(max(0, getattr(self, "snooze_until", 0) - time.time()))
        if left <= 0:
            self.hide_snooze_badge()
            return
        W, H = 132, 32
        p = P(make_card(W, H, 12, (255, 255, 255), (234, 245, 255)))
        p.rr((0.5, 0.5, W - 0.5, H - 0.5), 12, outline=(178, 210, 241), width=1)
        p.ell(20, H / 2.0, 8, fill=(226, 240, 255))
        p.drop(20, H / 2.0, 5.2, ACCENT)
        p.text(34, H / 2.0, "延迟 %d:%02d 后再提醒" % (left // 60, left % 60), 8.4,
               (44, 74, 104), "lm", True)
        cv, _ = self._framed(p.result(W, H), m=0)
        self._paint(win, cv)
        win.lift()
        win.after(500, self._snooze_tick)

    def hide_snooze_badge(self):
        w = getattr(self, "snooze_badge", None)
        try:
            if w and w.winfo_exists():
                w.destroy()
        except Exception:
            pass
        self.snooze_badge = None

    # -------- 收起 / 展开
    def minimize(self):
        self.main.withdraw()
        first = self.bubble_win is None or not self.bubble_win.winfo_exists()
        if first:
            self.bubble_win = self._new_bubble()
            self.bubble_win.bind("<ButtonPress-1>", self._bub_press)
            self.bubble_win.bind("<B1-Motion>", self._bub_drag)
            self.bubble_win.bind("<ButtonRelease-1>", self._bub_release)
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        if first or not getattr(self, "_bub_restored", False):
            # 仅启动首次 / 水滴刚新建时，按上次保存的位置与折叠态摆放；
            # 主页展开后再收起，沿用水滴当前位置，不再重置到右侧中间。
            self._bub_restored = True
            cf = self.cfg.get("bub_fold")
            if cf in ("left", "right"):
                self.fold = cf
            cp = self.cfg.get("bub_pos")
            bx0, by0 = (int(cp[0]), int(cp[1])) if (cp and isinstance(cp, list) and len(cp) == 2) else (None, None)
            w, h = self._bub_dim()
            if self.fold == "right":
                bx, by = sw - w, (by0 if by0 is not None else sh // 2)
            elif self.fold == "left":
                bx, by = 0, (by0 if by0 is not None else sh // 2)
            elif bx0 is not None:
                bx, by = bx0, by0
            else:
                bx, by = sw - w - 14, sh // 2
            if self.fold:
                # 贴边折叠条：x 直接顶到屏幕边，不留间隙；y 限制在屏内
                bx = 0 if self.fold == "left" else sw - w
                by = max(4, min(by, sh - h - 4))
            else:
                bx = max(0, min(bx, sw - w - 2))
                by = max(4, min(by, sh - h - 44))
            self.bubble_win.geometry("%dx%d+%d+%d" % (w, h, bx, by))
        self.bubble_win._layer_ok = False
        self.bubble_win._paint_sig = None
        self.bubble_win.deiconify()
        self.bubble_win.lift()
        self.root.update_idletasks()
        self.draw_bubble(force=True)

    def _bub_dim(self):
        """小水滴窗口尺寸：圆圈是正方形，贴边折叠是一根竖条"""
        return (self.FOLD_W, self.FOLD_H) if self.fold else (self.bw, self.bw)

    def draw_bubble(self, force=False):
        if not (self.bubble_win and self.bubble_win.winfo_exists()):
            return
        if self.fold:
            self.draw_fold()
            self._fold_anim_start()
            return
        self._fold_anim_stop()
        ratio = min(1.0, self.data.get("intake", 0) / max(1, self.cfg["goal"]))
        S, k = self.bw, RS
        img = Image.new("RGBA", (S * k, S * k), (0, 0, 0, 0))
        c = S / 2.0 * k
        R = (S / 2.0 - 3.8) * k

        # 投影：单独一层高斯模糊，边缘过渡柔和，不会有分层色阶
        sh = Image.new("RGBA", img.size, (0, 0, 0, 0))
        ImageDraw.Draw(sh).ellipse([c - R - 1.4 * k, c - R + 0.2 * k, c + R + 1.4 * k, c + R + 3.0 * k],
                                   fill=nc((48, 92, 146, 66)))
        sh.putalpha(sh.getchannel("A").filter(ImageFilter.GaussianBlur(1.9 * k)))
        img.alpha_composite(sh)

        d = ImageDraw.Draw(img)
        # 白色圆底
        d.ellipse([c - R, c - R, c + R, c + R], fill=nc((255, 255, 255, 255)),
                  outline=nc((206, 228, 250, 255)), width=max(1, int(k)))
        # 进度环（圆头端点）
        rw = 6.0 * k
        r_mid = R - rw / 2 - 3.0 * k
        box = [c - r_mid - rw / 2, c - r_mid - rw / 2, c + r_mid + rw / 2, c + r_mid + rw / 2]
        d.ellipse(box, outline=nc(TRACK + (255,)), width=int(rw))
        if ratio > 0.999:
            d.ellipse(box, outline=nc(ACCENT + (255,)), width=int(rw))
        elif ratio > 0.004:
            a0, a1 = 270, 270 + 360 * ratio
            d.arc(box, a0, a1, fill=nc(ACCENT + (255,)), width=int(rw))
            for a in (a0, a1):
                rad = math.radians(a)
                px, py = c + r_mid * math.cos(rad), c + r_mid * math.sin(rad)
                d.ellipse([px - rw / 2, py - rw / 2, px + rw / 2, py + rw / 2],
                          fill=nc(ACCENT + (255,)))
        # 中间小水滴
        ds = 9.8 * k
        rr = ds * 0.58
        col = nc(ACCENT if ratio < 1 else GOOD)
        d.ellipse([c - rr, c + ds * 0.24 - rr, c + rr, c + ds * 0.24 + rr], fill=col + (255,))
        d.polygon([(c, c - ds), (c - rr * 0.95, c + ds * 0.36), (c + rr * 0.95, c + ds * 0.36)],
                  fill=col + (255,))
        if ratio >= 1:
            bx, by = c + R * 0.66, c - R * 0.66
            d.ellipse([bx - 5.5 * k, by - 5.5 * k, bx + 5.5 * k, by + 5.5 * k],
                      fill=nc(GOOD) + (255,))
            w2 = max(1, int(1.4 * k))
            d.line([(bx - 2.6 * k, by + 0.1 * k), (bx - 0.6 * k, by + 2.2 * k),
                    (bx + 2.8 * k, by - 2.2 * k)], fill=nc(ON_ACCENT + (255,)),
                   width=w2, joint="curve")

        self._put_bubble(img, force=force)

    def _put_bubble(self, img, force=False):
        self._bub_src = img
        w, h = self._bub_dim()
        win = self.bubble_win
        if win:
            target = img.resize((int(w * SCALE), int(h * SCALE)), Image.LANCZOS)
            try:
                # 只改尺寸，位置保持调用方设定的值（否则刚设置的坐标会被旧 winfo_x 覆盖）
                win.geometry("%dx%d" % (int(w * SCALE), int(h * SCALE)))
                win.update_idletasks()
                win._label.place(x=0, y=0, width=int(w * SCALE), height=int(h * SCALE))
            except Exception:
                pass
        else:
            target = img
        self._bimg = themed(target)       # 小水滴也跟主题同色（每次从原图上色，不叠加）
        try:
            bsig = (self._bimg.size, zlib.crc32(self._bimg.tobytes()))
        except Exception:
            bsig = None
        if (not force and bsig is not None and bsig == getattr(win, "_paint_sig", None)
                and getattr(win, "_layer_ok", False)
                and win.winfo_width() == self._bimg.size[0]
                and win.winfo_height() == self._bimg.size[1]):
            return                      # 小水滴的图没变，不重贴（每秒一次的静态重绘会闪）
        ok_layer = apply_layered(win, self._bimg, fresh=force)
        if ok_layer:
            win._layer_ok = True
            win._paint_sig = bsig
            self._bphoto = None
            self.bubble_win._label.configure(image="")
        else:
            try:
                self.bubble_win.wm_attributes("-transparentcolor", KEY)
            except Exception:
                pass
            self._bphoto = to_photo(self._bimg)
            self.bubble_win._label.configure(image=self._bphoto)

    def draw_fold(self, ratio=None):
        """贴边折叠：窄竖条里是一杯水 —— 液位随今日饮水量上升，水面轻微晃动"""
        if not (self.bubble_win and self.bubble_win.winfo_exists()):
            return
        if ratio is None:
            ratio = min(1.0, self.data.get("intake", 0) / max(1, self.cfg["goal"]))
        SW, SH, k = self.FOLD_W, self.FOLD_H, RS
        px, py = SW * k, SH * k
        img = Image.new("RGBA", (px, py), (0, 0, 0, 0))
        box = [0, 0, (SW - 1) * k, (SH - 1) * k]
        cx = SW / 2.0 * k
        phase = getattr(self, "_wave_phase", 0.0)

        # 外圈柔和投影
        sh = Image.new("RGBA", img.size, (0, 0, 0, 0))
        ImageDraw.Draw(sh).rounded_rectangle(
            [box[0] + 1 * k, box[1] + 2 * k, box[2] + 0.5 * k, box[3] + 0.5 * k],
            radius=8 * k, fill=nc((48, 92, 146, 56)))
        sh.putalpha(sh.getchannel("A").filter(ImageFilter.GaussianBlur(1.4 * k)))
        img.alpha_composite(sh)

        # 杯体：淡蓝玻璃底
        body = Image.new("RGBA", img.size, (0, 0, 0, 0))
        bd = ImageDraw.Draw(body)
        bd.rounded_rectangle(box, radius=8 * k, fill=nc((244, 250, 255, 255)),
                             outline=nc((206, 228, 250, 255)), width=max(1, int(k)))

        # 水面区域（水滴下方到底部）
        y_top = 30 * k           # 液位最高点
        y_bot = (SH - 5) * k     # 杯底
        level = y_bot - (y_bot - y_top) * max(0.0, min(1.0, ratio))
        water = Image.new("RGBA", img.size, (0, 0, 0, 0))
        wd = ImageDraw.Draw(water)
        pts = []
        steps = 26
        amp = 1.15 * k if ratio > 0.02 else 0.0
        for i in range(steps + 1):
            x = box[0] + (box[2] - box[0]) * i / float(steps)
            yy = level + amp * math.sin(i / float(steps) * math.pi * 2.2 + phase)
            pts.append((x, yy))
        pts.append((box[2], y_bot))
        pts.append((box[0], y_bot))
        if ratio > 0.002:
            wd.polygon(pts, fill=nc((112, 176, 240, 235)))
            # 水面高光
            wd.line([(p[0], p[1]) for p in pts[:steps + 1]],
                    fill=nc((206, 232, 255, 255)), width=max(1, int(1.2 * k)))
            # 水里的小气泡：持续、不规则地往上浮（右键菜单可关掉气泡，水波照常）
            if self.cfg.get("fold_bubbles", True):
                if not getattr(self, "_fbubs", None):
                    self._fbubs = []
                    for _ in range(7):
                        self._fbubs.append([random.uniform(0.2, 0.8), random.uniform(0.02, 0.9),
                                            random.uniform(0.45, 1.0), random.uniform(0.022, 0.055),
                                            random.uniform(0.5, 1.4), random.uniform(0, 6.28)])
                t = getattr(self, "_fold_t", 0.0)
                for fb in self._fbubs:
                    fb[1] += fb[3]
                    by = y_bot - (y_bot - level) * fb[1]
                    if by <= level + 0.5:            # 到液面就消失，再从杯底重新出发
                        fb[1] = 0.02
                        fb[0] = random.uniform(0.2, 0.8)
                        fb[2] = random.uniform(0.45, 1.0)
                        fb[3] = random.uniform(0.022, 0.055)
                        fb[4] = random.uniform(0.5, 1.4)
                        fb[5] = random.uniform(0, 6.28)
                        continue
                    bx = (SW * 0.5 + (fb[0] - 0.5) * SW * 0.78
                          + fb[4] * math.sin(t * 1.7 + fb[5])) * k
                    br = fb[2] * k
                    # 越接近液面越淡（完全到达液面即消失）
                    fade = max(0.0, min(1.0, (by - level) / (14.0 * k)))
                    a1 = int(90 * fade) + 8
                    a2 = int(126 * fade) + 8
                    wd.ellipse([bx - br, by - br, bx + br, by + br],
                               fill=nc((255, 255, 255, a1)))
                    wd.ellipse([bx - br * 0.55, by - br * 0.7, bx + br * 0.25, by - br * 0.05],
                               fill=nc((255, 255, 255, a2)))

        # 用圆角矩形做遮罩，水只在杯体内
        mask = Image.new("L", img.size, 0)
        ImageDraw.Draw(mask).rounded_rectangle(
            [box[0] + k, box[1] + k, box[2] - k, box[3] - k], radius=7 * k, fill=255)
        water.putalpha(Image.composite(water.getchannel("A"), Image.new("L", img.size, 0), mask))
        body.alpha_composite(water)
        img.alpha_composite(body)

        # 达标线：目标水位处的虚线刻度
        gd = ImageDraw.Draw(img)
        gy = y_top
        gx = box[0] + 3.4 * k
        while gx < box[2] - 3.2 * k:
            gd.line([(gx, gy), (min(gx + 2.6 * k, box[2] - 3.2 * k), gy)],
                    fill=nc((78, 152, 232, 210)), width=max(1, int(0.7 * k)))
            gx += 4.6 * k

        # 顶部水滴符号（保留）
        d = ImageDraw.Draw(img)
        col = nc(ACCENT if ratio < 0.999 else GOOD)
        ds = 6.0 * k
        rr = ds * 0.58
        cy = 14 * k
        d.ellipse([cx - rr, cy + ds * 0.24 - rr, cx + rr, cy + ds * 0.24 + rr], fill=col + (255,))
        d.polygon([(cx, cy - ds), (cx - rr * 0.95, cy + ds * 0.36), (cx + rr * 0.95, cy + ds * 0.36)],
                  fill=col + (255,))
        self._put_bubble(img)

    def _fold_anim(self):
        """折叠态水面晃动：每 150ms 重画一次，展开后自动停"""
        self._fold_timer = None
        if not self.fold:
            return
        self._wave_phase = (getattr(self, "_wave_phase", 0.0) + 0.28) % (math.pi * 2)
        self._fold_t = getattr(self, "_fold_t", 0.0) + 0.15
        self.draw_fold()
        self._fold_timer = self.root.after(150, self._fold_anim)

    def _fold_anim_start(self):
        if getattr(self, "_fold_timer", None):
            return
        self._fold_timer = self.root.after(150, self._fold_anim)

    def _fold_anim_stop(self):
        try:
            if getattr(self, "_fold_timer", None):
                self.root.after_cancel(self._fold_timer)
        except Exception:
            pass
        self._fold_timer = None

    # -------- 单击说一句喝水的好处
    def show_tip(self):
        if not PHRASES:
            return
        self.hide_tip()
        i = random.randrange(len(PHRASES))
        if i == self.phrase_last and len(PHRASES) > 1:
            i = (i + 1 + random.randrange(len(PHRASES) - 1)) % len(PHRASES)
        self.phrase_last = i
        txt = PHRASES[i]
        W = 366
        BW = 78                       # 右侧「喝一口」按钮宽
        tw_text = W - BW - 8 - 15 - 20 - 18
        p0 = P(Image.new("RGBA", (1, 1)))
        lines, cur = [], ""
        for ch in txt:
            if p0.tlen(cur + ch, 12.6) > tw_text:
                lines.append(cur)
                cur = ch
            else:
                cur += ch
        if cur:
            lines.append(cur)
        H = max(88, 44 + len(lines) * 22 + 12)

        win = self._new_window(W, H, key=False)
        win.bind("<Button-1>", self._tip_click)
        win.bind("<Button-3>", lambda e: self.hide_tip())
        win.bind("<Motion>", self._tip_motion)
        win.bind("<Leave>", lambda e: self.hide_info_tip())
        self.tip_win = win
        self.tip_w, self.tip_h = W, H
        self.tip_bw = BW
        self.tip_lines = lines
        self.tip_deadline = time.time() + max(2, int(self.cfg.get("tap_secs", 8) or 8))

        bx, by = self.bubble_win.winfo_x(), self.bubble_win.winfo_y()
        bwid = self.bubble_win.winfo_width()
        bhei = self.bubble_win.winfo_height()
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        ww, wh = int(W * SCALE), int(H * SCALE)
        x = bx - ww - 12
        if x < 8:
            x = min(sw - ww - 8, bx + bwid + 12)
        y2 = max(8, min(sh - wh - 20, by + (bhei - wh) // 2))
        win.geometry("%dx%d+%d+%d" % (ww, wh, x, y2))
        win.update_idletasks()
        self._tip_paint()
        win.lift()
        win.after(120, self._tip_paint)
        self._tip_tick()

    def _tip_paint(self):
        win = self.tip_win
        if not (win and win.winfo_exists()):
            return
        W, H = self.tip_w, self.tip_h
        BW = self.tip_bw
        left = max(0, int(math.ceil(self.tip_deadline - time.time())))
        p = P(make_card(W, H, 16, (255, 255, 255), (233, 244, 255)))
        p.rr((0.5, 0.5, W - 0.5, H - 0.5), 16, outline=(167, 206, 241), width=1)
        # 左侧强调竖条
        p.rr((0.5, 16, 6.5, H - 16), 3, fill=ACCENT)

        # 顶部行：水滴徽章 + 标题
        p.ell(32, 25, 10, fill=(212, 236, 255))
        p.drop(32, 25, 6.4, ACCENT)
        p.text(47, 25, "喝水小提醒", 10.2, ACCENT_DK, "lm", True)

        # 顶部右侧：关闭倒计时
        cw2, chh = 50, 24
        p.rr((W - cw2 - 14, 13, W - 14, 13 + chh), 12, fill=(236, 247, 255))
        p.text(W - cw2 / 2.0 - 14, 13 + chh / 2.0, "%d s" % left, 9, ACCENT_DK, "mm", True)

        # 中部：正文（垂直居中于按钮同一条带）
        band_top, band_bot = 44, H - 12
        block = len(self.tip_lines) * 22
        y = (band_top + band_bot) / 2.0 - block / 2.0 + 11
        for ln in self.tip_lines:
            p.text(18, y, ln, 12.6, (24, 48, 78), "lm", True)
            y += 22.0

        # 右侧按钮：平时永远显示「喝一口」；点完的 2 秒内临时闪一下 ×1~×5
        bh = 44
        cy = (band_top + band_bot) / 2.0
        box = (W - BW - 30, cy - bh / 2.0, W - 30, cy + bh / 2.0)
        combo = self.sip_count()
        p.rr(box, 14, fill=GOOD if combo >= 5 else ACCENT)
        flash = getattr(self, "sip_flash_val", 0)
        remain = getattr(self, "sip_flash_until", 0) - time.time()
        if flash and remain > 0:
            p.text(box[0] + BW / 2.0, cy, "×%d" % flash, 18, ON_ACCENT, "mm", True)
        else:
            p.text(box[0] + BW / 2.0, cy, "喝一口", 10.6, ON_ACCENT, "mm", True)
        self.tip_hit = box

        # 按钮右侧的说明小图标
        ix = W - 17
        p.ell(ix, cy, 8, fill=(226, 241, 255), outline=(180, 212, 242), width=1)
        p.text(ix, cy - 0.5, "i", 9.4, ACCENT_DK, "mm", True)
        self.tip_info_box = (ix - 10, cy - 10, ix + 10, cy + 10)

        cv, _ = self._framed(p.result(W, H), m=0)
        self._paint(win, cv)

    def _tip_tick(self):
        win = self.tip_win
        if not (win and win.winfo_exists()):
            return
        if time.time() >= self.tip_deadline:
            self.hide_tip()
            return
        self._tip_paint()
        self.tip_timer = win.after(500, self._tip_tick)

    def _tip_motion(self, e):
        """鼠标移到按钮右边的 ⓘ 上才说明，移开就收"""
        b = getattr(self, "tip_info_box", None)
        if not b:
            return
        x, y = e.x / SCALE, e.y / SCALE
        inside = b[0] <= x <= b[2] and b[1] <= y <= b[3]
        if inside and not (getattr(self, "info_tip", None) and self.info_tip.winfo_exists()):
            self.show_info_tip()
        elif not inside:
            self.hide_info_tip()

    def show_info_tip(self):
        self.hide_info_tip()
        win0 = self.tip_win
        if not (win0 and win0.winfo_exists()):
            return
        l1, l2, l3 = ("点一次记 30 ml，可按需多点", "5 分钟内只顺延一次 10 分钟",
                      "快捷键 Ctrl+Alt+W 也能直接喝一口")
        p0 = P(Image.new("RGBA", (1, 1)))
        W = int(max(p0.tlen(l1, 8.8), p0.tlen(l2, 8.8), p0.tlen(l3, 8.8))) + 26
        H = 70
        win = self._new_window(W, H, key=False)
        p = P(make_card(W, H, 12, (255, 255, 255), (233, 245, 255)))
        p.rr((0.5, 0.5, W - 0.5, H - 0.5), 12, outline=(170, 206, 240), width=1)
        p.text(13, 17, l1, 8.8, (32, 62, 92), "lm")
        p.text(13, 35, l2, 8.8, (32, 62, 92), "lm")
        p.text(13, 53, l3, 8.8, ACCENT_DK, "lm", True)
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        ww, wh = int(W * SCALE), int(H * SCALE)
        x = min(max(8, win0.winfo_x() + win0.winfo_width() - ww), sw - ww - 8)
        y = max(8, win0.winfo_y() - wh - 8)
        win.geometry("%dx%d+%d+%d" % (ww, wh, x, y))
        self.info_tip = win
        win.update_idletasks()
        cv, _ = self._framed(p.result(W, H), m=0)
        self._paint(win, cv)
        win.lift()

    def hide_info_tip(self):
        try:
            w = getattr(self, "info_tip", None)
            if w and w.winfo_exists():
                w.destroy()
        except Exception:
            pass
        self.info_tip = None

    def _tip_click(self, e):
        """点按钮 = 喝一口；点其他地方只是不响应（卡片到时间自己收）"""
        win = self.tip_win
        if not (win and win.winfo_exists()):
            return
        b = self.tip_hit or (0, 0, 0, 0)
        x = (e.x_root - win.winfo_x()) / SCALE
        y = (e.y_root - win.winfo_y()) / SCALE
        if b[0] <= x <= b[2] and b[1] <= y <= b[3]:
            self.drink_sip()

    def sip_count(self):
        """当前 5 分钟连击窗口内的点击次数（0 表示没在连击中）"""
        if time.time() - getattr(self, "sip_combo_start", 0.0) >= 300:
            return 0
        return int(getattr(self, "sip_combo", 0))

    def drink_sip(self):
        """主动喝一口：每次记 30 ml，按钮上显示 ×1~×5 连击

        5 分钟内最多 5 次；第 6 次起只提示「5 分钟后再喝吧」，不再记账。
        点完不清空气泡，提示条一条一条往下叠，不互相覆盖。
        """
        now = time.time()
        if now - getattr(self, "sip_combo_start", 0.0) >= 300:
            self.sip_combo = 0
            self.sip_combo_start = now
        combo = getattr(self, "sip_combo", 0)
        if combo >= 5:
            self.sip_combo_start = self.sip_combo_start or now
            self.sip_flash_val = 0                 # 超了就不闪 ×6，按钮还是「喝一口」
            self.sip_flash_until = 0
            self.draw_bubble(force=True)
            self.toast("5 分钟后再喝吧", 5)
            try:
                self._tip_paint()
            except Exception:
                pass
            return
        combo += 1
        self.sip_combo = combo
        self.sip_flash_val = combo
        self.sip_flash_until = now + 2.0           # ×N 只亮 2 秒，然后直接换回「喝一口」
        self.add(30)                                   # 每次点击都记 30 ml
        cooled = (now - getattr(self, "sip_delay_ts", 0.0)) >= 300
        self.draw_bubble(force=True)
        if cooled:
            self.sip_delay_ts = now
            self.cycle_start += 600                    # 整点/提前提醒整体顺延 10 分钟
            self.forced_shown = False
            self.save()
            self.draw_main(force=True)
            self.toast("已记 30 ml，提醒顺延 10 分钟", combo)
        else:
            left = int(math.ceil((300 - (now - self.sip_delay_ts)) / 60.0))
            self.draw_main(force=True)
            self.toast("已记 30 ml（%d 分钟后可再顺延）" % max(1, left), combo)
        self.tip_deadline = now + max(2, int(self.cfg.get("tap_secs", 8) or 8))   # 点一次就把卡片的自动收起倒计时重新算
        try:
            self._tip_paint()          # 立刻刷新按钮上的 ×N，不等 0.5 秒的定时重绘
        except Exception:
            pass

    def toast(self, text, combo=None):
        """小水滴水滴旁的提示条：1.6 秒后各自消失；多条会一条条往下排，不覆盖"""
        p0 = P(Image.new("RGBA", (1, 1)))
        label = ("×%d  " % combo if combo else "") + text
        W = int(p0.tlen(label, 9.8)) + 58
        H = 34
        if not hasattr(self, "toasts"):
            self.toasts = []
        while len(self.toasts) >= 5:                   # 最多同时留 5 条
            self._drop_toast(self.toasts[0])
        win = self._new_window(W, H, key=False)
        p = P(make_card(W, H, 12, (255, 255, 255), (235, 245, 255)))
        p.rr((0.5, 0.5, W - 0.5, H - 0.5), 12, outline=(170, 206, 240), width=1)
        p.ell(22, H / 2.0, 8.4, fill=GOOD)
        p.check(22, H / 2.0, 7.4, (255, 255, 255), 1.5)
        p.text(36, H / 2.0, label, 9.8, ACCENT_DK, "lm", True)
        bx, by = self.bubble_win.winfo_x(), self.bubble_win.winfo_y()
        bwid = self.bubble_win.winfo_width()
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        ww, wh = int(W * SCALE), int(H * SCALE)
        x = min(max(8, bx - ww - 12), sw - ww - 8)
        y = min(max(8, by + bwid + 8), sh - wh - 8)
        # 喝水小提醒卡片在开着时，把提示条放到卡片正下方，避免压住卡片
        tw_ = getattr(self, "tip_win", None)
        if tw_ and tw_.winfo_exists():
            ty = tw_.winfo_y() + tw_.winfo_height() + 8
            if ty + wh < sh - 8:
                x2 = tw_.winfo_x() + tw_.winfo_width() - ww
                x = min(max(8, x2), sw - ww - 8)
                y = ty
        n_ = [w.winfo_y() + int(H * SCALE) + 6 for w in self.toasts if w.winfo_exists()]
        if n_:
            y = max([y] + n_)
        y = min(y, sh - wh - 8)
        win.geometry("%dx%d+%d+%d" % (ww, wh, x, y))
        win.bind("<Button-1>", lambda e: self._drop_toast(win))
        self.toasts.append(win)
        win.update_idletasks()
        cv, _ = self._framed(p.result(W, H), m=0)
        self._paint(win, cv)
        win.lift()
        win.after(120, lambda: self._paint(win, cv) if win.winfo_exists() else None)
        win.after(2600, lambda: self._drop_toast(win))

    def _drop_toast(self, win):
        try:
            if win and win.winfo_exists():
                win.destroy()
        except Exception:
            pass
        try:
            self.toasts.remove(win)
        except Exception:
            pass

    def hide_toast(self):
        self.toast_timer = None
        for w in list(getattr(self, "toasts", [])):
            self._drop_toast(w)
        try:
            if getattr(self, "toast_win", None) and self.toast_win.winfo_exists():
                self.toast_win.destroy()
        except Exception:
            pass
        self.toast_win = None

    # -------- 全局快捷键 Ctrl+Alt+W = 喝一口
    def _start_hotkey(self):
        """后台线程装低级键盘钩子（不抢系统热键槽位，被别的软件占用也能用）"""
        def worker():
            try:
                from ctypes import wintypes
                user32 = ctypes.windll.user32
                kernel32 = ctypes.windll.kernel32
                ULONG_PTR = ctypes.c_ulonglong if ctypes.sizeof(ctypes.c_void_p) == 8 \
                    else ctypes.c_ulong

                class KBDLLHOOKSTRUCT(ctypes.Structure):
                    _fields_ = [("vkCode", wintypes.DWORD), ("scanCode", wintypes.DWORD),
                                ("flags", wintypes.DWORD), ("time", wintypes.DWORD),
                                ("dwExtraInfo", ULONG_PTR)]

                HOOKPROC = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_int,
                                              ctypes.c_uint, ctypes.POINTER(KBDLLHOOKSTRUCT))

                def proc(code, wparam, lparam):
                    try:
                        if code >= 0 and wparam in (0x0100, 0x0104):   # 按下 / 系统键按下
                            kb = lparam.contents
                            if (kb.vkCode == 0x57
                                    and (user32.GetAsyncKeyState(0x11) & 0x8000)
                                    and (user32.GetAsyncKeyState(0x12) & 0x8000)):
                                self._hotkey_hit = True
                                return 1                                # 吞掉，不再传给别的程序
                    except Exception:
                        pass
                    return user32.CallNextHookEx(None, code, wparam, lparam)

                self._hook_proc = HOOKPROC(proc)          # 存住引用，别被回收
                h = user32.SetWindowsHookExW(13, self._hook_proc, None, 0)
                if not h:
                    log_err("hotkey", Exception("SetWindowsHookEx failed %d"
                                                % ctypes.get_last_error()))
                    return
                msg = wintypes.MSG()
                while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                    user32.TranslateMessage(ctypes.byref(msg))
                    user32.DispatchMessageW(ctypes.byref(msg))
                user32.UnhookWindowsHookEx(h)
            except Exception as e:
                log_err("hotkey", e)
        threading.Thread(target=worker, daemon=True).start()

    def _hotkey_sip(self):
        """快捷键：拉起「喝一口」小卡并记一口，等于点小水滴再点喝一口"""
        if self.force_back is not None or self.eye_win is not None:
            return
        try:
            if not (getattr(self, "tip_win", None) and self.tip_win.winfo_exists()):
                self.show_tip()
        except Exception as e:
            log_err("hotkey_tip", e)
        self.drink_sip()

    def hide_tip(self):
        try:
            self.hide_info_tip()
        except Exception:
            pass
        try:
            if self.tip_timer and self.tip_win and self.tip_win.winfo_exists():
                self.tip_win.after_cancel(self.tip_timer)
        except Exception:
            pass
        self.tip_timer = None
        try:
            if getattr(self, "tip_win", None) and self.tip_win.winfo_exists():
                self.tip_win.destroy()
        except Exception:
            pass
        self.tip_win = None

    def _bub_press(self, e):
        self._bp = (e.x_root, e.y_root, self.bubble_win.winfo_x(), self.bubble_win.winfo_y())
        self._bmoved = False

    def _bub_drag(self, e):
        dx, dy = e.x_root - self._bp[0], e.y_root - self._bp[1]
        if abs(dx) + abs(dy) > 3:
            self._bmoved = True
        if not self._bmoved:
            return
        self.hide_tip()
        sw = self.root.winfo_screenwidth()
        w, h = self._bub_dim()
        x, y = self._bp[2] + dx, self._bp[3] + dy
        mid = getattr(self, "fold_zone", 34)
        # 折叠态被拖离边缘：先恢复成圆圈（尺寸也跟着变），按中心点对齐
        if self.fold == "right" and x < sw - w - mid:
            self.fold = None
            x, y = x + (w - self.bw) / 2, y + (h - self.bw) / 2
            w, h = self._bub_dim()
            self.bubble_win.geometry("%dx%d+%d+%d" % (int(w * SCALE), int(h * SCALE), int(x), int(y)))
            self.draw_bubble(force=True)
            return
        if self.fold == "left" and x > mid:
            self.fold = None
            x, y = x + (w - self.bw) / 2, y + (h - self.bw) / 2
            w, h = self._bub_dim()
            self.bubble_win.geometry("%dx%d+%d+%d" % (int(w * SCALE), int(h * SCALE), int(x), int(y)))
            self.draw_bubble(force=True)
            return
        self.bubble_win.geometry("%dx%d+%d+%d" % (int(w * SCALE), int(h * SCALE), int(x), int(y)))

    def _bub_release(self, e):
        if not getattr(self, "_bmoved", False):
            self._bub_click()
            return
        # 贴边吸附：最边缘 → 折叠成贴边竖条；离开边缘就回到圆圈
        self.root.update_idletasks()
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        x, y = self.bubble_win.winfo_x(), self.bubble_win.winfo_y()
        oldw, oldh = self._bub_dim()
        edge = 10
        if x <= edge:
            self.fold = "left"
        elif x + oldw >= sw - edge:
            self.fold = "right"
        else:
            self.fold = None
        w, h = self._bub_dim()
        if self.fold:
            x = 0 if self.fold == "left" else sw - w
            y = min(max(4, y), sh - h - 4)
        else:
            x = min(max(2, x + (oldw - w) // 2), sw - w - 2)
            y = min(max(4, y + (oldh - h) // 2), sh - h - 44)
        self.bubble_win.geometry("%dx%d+%d+%d" % (int(w * SCALE), int(h * SCALE), int(x), int(y)))
        self.root.update_idletasks()
        self.draw_bubble(force=True)
        self.cfg["bub_fold"] = self.fold
        self.cfg["bub_pos"] = [int(x), int(y)]
        self.save()
        if self.fold:
            self._fold_anim_start()
        else:
            self._fold_anim_stop()

    def _bub_click(self):
        now = time.time()
        if self._last_click and now - self._last_click < 0.42:
            self._last_click = 0
            if self._click_timer:
                try:
                    self.root.after_cancel(self._click_timer)
                except Exception:
                    pass
                self._click_timer = None
            self.restore()
            return
        self._last_click = now
        self._click_timer = self.root.after(260, self._single_click)

    def _single_click(self):
        self._click_timer = None
        self._last_click = 0
        self.show_tip()

    def restore(self):
        self.hide_tip()
        self.hide_amount_tip()
        self._fold_anim_stop()
        self._place_main()
        try:
            self.main.deiconify()
            self.main.update_idletasks()
        except Exception:
            pass
        self.draw_main(force=True)
        self.main.lift()
        self._raise_hidden()
        # 悬浮小水滴不再收起：一直留在桌面上（和主卡重叠就自动让到右下角）
        b = self.bubble_win
        if b and b.winfo_exists():
            try:
                if not b.winfo_ismapped():
                    b.deiconify()
                bw, bh = b.winfo_width(), b.winfo_height()
                sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
                mx, my = self.main.winfo_x(), self.main.winfo_y()
                mw, mh = self.main.winfo_width(), self.main.winfo_height()
                bx, by = b.winfo_x(), b.winfo_y()
                if not (bx + bw <= mx or bx >= mx + mw or by + bh <= my or by >= my + mh):
                    b.geometry("%dx%d+%d+%d" % (bw, bh, sw - bw - 26, sh - bh - 80))
                b.lift()
                b.wm_attributes("-topmost", True)
            except Exception:
                log_err("restore_bubble", None)

    # -------- 桌面小水滴：每 8~15 分钟随机抖一下 + 说话框
    def _schedule_nudge(self, delay=None):
        try:
            if getattr(self, "_nudge_job", None):
                self.root.after_cancel(self._nudge_job)
        except Exception:
            pass
        if delay is None:
            i = nudge_idx_of(self.cfg)
            if i < len(NUDGE_RAND):
                lo, hi = NUDGE_RAND[i]
                delay = random.uniform(lo * 60, hi * 60)     # 随机档
            else:
                delay = NUDGE_FIXED[i - len(NUDGE_RAND)] * 60.0   # 固定分钟档
        self._nudge_job = self.root.after(int(delay * 1000), self._nudge_fire)

    def _nudge_fire(self):
        self._nudge_job = None
        if not self.cfg.get("nudge_enabled", True):
            self._schedule_nudge()
            return
        if self.stop_nudge():
            # 达标后不再抖动提醒（可在「悬浮抖动提醒」设置里单独关掉这条）
            self._schedule_nudge()
            return
        try:
            b = self.bubble_win
            busy = (self.main.state() != "withdrawn" or self.force_back is not None
                    or (self.popup and self.popup.winfo_exists())
                    or self.eye_win is not None)
            if not busy and b and b.winfo_exists() and b.winfo_ismapped():
                self._shake_base = (b.winfo_x(), b.winfo_y())
                self._shake_bubble(b, 0)
                if bool(self.cfg.get("nudge_jump", True)):
                    self.root.after(560, self._nudge_center_show)   # 勾选：跳屏幕中间
                else:
                    self._nudge_mark_home()                          # 记好回位目标
                    hh = self._nudge_hold("shake")
                    self.root.after(560, lambda: self.show_nudge_speech(hh))   # 不勾：原地抖动+说话
        except Exception as e:
            log_err("nudge", e)
        self._schedule_nudge()

    def _shake_bubble(self, b, i=0):
        seq = (0, -6, 5, -4, 3, 0)
        if not (b and b.winfo_exists()) or i >= len(seq):
            return
        bx, by = getattr(self, "_shake_base", (b.winfo_x(), b.winfo_y()))
        try:
            b.geometry("+%d+%d" % (max(0, bx + seq[i]), by))
        except Exception:
            return
        self.root.after(70, lambda: self._shake_bubble(b, i + 1))

    def _bub_geo(self):
        """小水滴当前 (x, y, w, h)；尺寸统一按未缩放单位算"""
        b = self.bubble_win
        return (b.winfo_x(), b.winfo_y(),
                int(round(b.winfo_width() / float(SCALE))),
                int(round(b.winfo_height() / float(SCALE))))

    def _move_bub(self, x, y, size=None):
        b = self.bubble_win
        if not (b and b.winfo_exists()):
            return
        s = self.bw if size is None else size
        try:
            b.geometry("%dx%d+%d+%d" % (int(s * SCALE), int(s * SCALE), int(x), int(y)))
        except Exception:
            pass

    def _bub_squash(self, sx, sy):
        """按 sx/sy 做弹性形变（中心不动），模拟皮球压扁/拉长"""
        b = self.bubble_win
        src = getattr(self, "_bub_src", None)
        if not (b and b.winfo_exists()) or src is None:
            return
        try:
            b.update_idletasks()          # 让刚设的位置生效，否则形变会把水滴钉回旧位置
            cx, cy, w, h = self._bub_geo()
            cx, cy = cx + w / 2.0, cy + h / 2.0
            nw = max(20, int(self.bw * sx))
            nh = max(20, int(self.bw * sy))
            img = src.resize((int(nw * SCALE), int(nh * SCALE)), Image.LANCZOS)
            b.geometry("%dx%d+%d+%d" % (int(nw * SCALE), int(nh * SCALE),
                                        int(cx - nw / 2.0), int(cy - nh / 2.0)))
            self._paint(b, img)
        except Exception:
            log_err("squash", None)

    def _nudge_jump(self):
        """弹性两跳：走两段随机弧线，第三次落到屏幕中间"""
        b = self.bubble_win
        if not (b and b.winfo_exists()):
            return
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        size = self.bw
        tx, ty = (sw - size) / 2.0, (sh - size) / 2.0 - 34
        x0, y0, w0, h0 = self._bub_geo()
        dx, dy = tx - x0, ty - y0
        def _clamp(px, py):
            return (min(max(4, px), sw - size - 4), min(max(4, py), sh - size - 4))
        # 水平方向只朝终点（屏幕中间）走，不向起点外侧横跳：右侧起程就只往左，左侧起程就只往右
        p1 = _clamp(x0 + dx * random.uniform(0.20, 0.45), y0 + dy * random.uniform(0.20, 0.40))
        p2 = _clamp(x0 + dx * random.uniform(0.58, 0.82), y0 + dy * random.uniform(0.62, 0.84))
        seg = ((p1, random.uniform(70, 115), 230),
               (p2, random.uniform(120, 175), 260),
               ((tx, ty), random.uniform(55, 90), 300))
        cur = [x0, y0]

        def run(i):
            if i >= len(seg):
                self._bub_squash(1.0, 1.0)
                self._nudge_center_shake()
                return
            tgt, lift, ms = seg[i]
            ax, ay = cur[0], cur[1]

            def frame(k=0, n=22):
                if not (b and b.winfo_exists()):
                    return
                t = float(k) / n
                e = 1 - (1 - t) ** 3
                nx = ax + (tgt[0] - ax) * e
                ny = ay + (tgt[1] - ay) * e - lift * math.sin(math.pi * t)
                amp = math.sin(math.pi * t)
                self._move_bub(nx, ny)
                self._bub_squash(1.0 + 0.10 * amp, 1.0 - 0.10 * amp)
                if k < n:
                    self.root.after(int(ms / n), lambda: frame(k + 1, n))
                else:
                    cur[0], cur[1] = tgt
                    self._bub_squash(1.18, 0.82)             # 落地压扁
                    self.root.after(110, lambda: (self._bub_squash(1.0, 1.0), run(i + 1)))
            frame()

        run(0)

    def _nudge_jump_back(self, tx, ty, done=None):
        """回程：和去程对称，走三段随机弧线跳回原位（不是直线滑回去）"""
        b = self.bubble_win
        if not (b and b.winfo_exists()):
            return
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        size = self.bw
        x0, y0, _, _ = self._bub_geo()
        tok = getattr(self, "_nudge_token", 0)

        def _clamp(px, py):
            return (min(max(4, px), sw - size - 4), min(max(4, py), sh - size - 4))

        dx, dy = tx - x0, ty - y0
        log_note("jump_back: 起点=(%d,%d) 终点=(%d,%d) dx=%d dy=%d tok=%d"
                 % (int(x0), int(y0), int(tx), int(ty), int(dx), int(dy), tok))
        # 回程水平方向只朝原位走，不向中间外侧横跳：原位在右就只往右，在左就只往左
        p1 = _clamp(x0 + dx * random.uniform(0.20, 0.40), y0 + dy * random.uniform(0.20, 0.40))
        p2 = _clamp(x0 + dx * random.uniform(0.62, 0.84), y0 + dy * random.uniform(0.62, 0.84))
        seg = ((p1, random.uniform(70, 115), 230),
               (p2, random.uniform(120, 175), 260),
               ((tx, ty), random.uniform(55, 90), 300))
        log_note("jump_back: 落点 p1=(%d,%d) p2=(%d,%d)" % (int(p1[0]), int(p1[1]), int(p2[0]), int(p2[1])))
        cur = [x0, y0]

        def run(i):
            if i >= len(seg):
                self._bub_squash(1.0, 1.0)
                log_note("jump_back: 三段走完，触发 done")
                if done:
                    done()
                return
            tgt, lift, ms = seg[i]
            ax, ay = cur[0], cur[1]
            log_note("jump_back: 第%d段 -> (%d,%d) lift=%.0f ms=%d" % (i + 1, int(tgt[0]), int(tgt[1]), lift, ms))

            def frame(k=0, n=22):
                b2 = self.bubble_win
                if not (b2 and b2.winfo_exists()) or tok != getattr(self, "_nudge_token", 0):
                    log_note("jump_back: frame 中断 exists=%s token=%s/%s"
                             % (bool(b2 and b2.winfo_exists()), tok, getattr(self, "_nudge_token", 0)))
                    return
                t = float(k) / n
                e = 1 - (1 - t) ** 3
                nx = ax + (tgt[0] - ax) * e
                ny = ay + (tgt[1] - ay) * e - lift * math.sin(math.pi * t)
                amp = math.sin(math.pi * t)
                self._move_bub(nx, ny)
                self._bub_squash(1.0 + 0.10 * amp, 1.0 - 0.10 * amp)
                if k < n:
                    self.root.after(int(ms / n), lambda: frame(k + 1, n))
                else:
                    cur[0], cur[1] = tgt
                    self._bub_squash(1.18, 0.82)
                    self.root.after(110, lambda: (self._bub_squash(1.0, 1.0), run(i + 1)))
            frame()

        run(0)

    def _glide_bub(self, x1, y1, steps=18, delay=16, done=None):
        """把小水滴沿一段圆弧跳到 (x1, y1)：二次贝塞尔 + 缓出，不是直线平移"""
        b = self.bubble_win
        if not (b and b.winfo_exists()):
            return
        x0, y0, _, _ = self._bub_geo()
        tok = getattr(self, "_nudge_token", 0)
        dx, dy = x1 - x0, y1 - y0
        dist = math.hypot(dx, dy)
        lift = min(150.0, max(42.0, dist * 0.22))      # 弧顶比起点终点连线高这么多
        cxp, cyp = (x0 + x1) / 2.0, (y0 + y1) / 2.0 - lift

        def step(i=1):
            b2 = self.bubble_win
            if not (b2 and b2.winfo_exists()) or tok != getattr(self, "_nudge_token", 0):
                return
            t = i / float(steps)
            t = 1 - (1 - t) ** 3                       # 缓出
            x = (1 - t) ** 2 * x0 + 2 * (1 - t) * t * cxp + t ** 2 * x1
            y = (1 - t) ** 2 * y0 + 2 * (1 - t) * t * cyp + t ** 2 * y1
            self._move_bub(x, y)
            if i < steps:
                self._bv_job = self.root.after(delay, lambda: step(i + 1))
            elif done:
                self.root.after(40, done)
        step(1)

    def _nudge_center_show(self):
        """抖动提醒：折叠态先弹出成圆圈，再跳到屏幕中间说话"""
        b = self.bubble_win
        if not (b and b.winfo_exists()):
            return
        if self.fold or not b.winfo_ismapped():
            self._nudge_unfold_start()
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        x, y, w, h = self._bub_geo()
        self._nudge_token = getattr(self, "_nudge_token", 0) + 1
        try:
            self._nudge_main_at_start = self.main.state()
        except Exception:
            self._nudge_main_at_start = "withdrawn"
        _fb = getattr(self, "_nudge_fold_back", None)
        _fg = getattr(self, "_nudge_fold_geo", None)
        if _fb and _fg:
            # 开头是折叠态：记住折叠条原位置，回位时先回圆圈位再折回去
            self._nudge_origin = {"fold": _fb, "x": _fg[0], "y": _fg[1], "w": _fg[2], "h": _fg[3]}
        else:
            self._nudge_origin = {"fold": self.fold, "x": x, "y": y, "w": w, "h": h}
        if self.fold:
            # 贴着边的折叠条先原地鼓成圆圈（圆心不变），做出「弹出来」的观感
            cx, cy = x + w / 2.0, y + h / 2.0
            nw = self.bw
            nx = min(max(2, cx - nw / 2.0), sw - nw - 2)
            ny = min(max(2, cy - nw / 2.0), sh - nw - 2)
            self._nudge_origin_circle = (nx, ny)
            self.fold = None
            self._fold_anim_stop()
            self._move_bub(nx, ny)
            self.draw_bubble(force=True)
            try:
                b.lift()
            except Exception:
                pass
            self.root.after(260, self._nudge_glide_center)
        else:
            self._nudge_origin_circle = (x, y)
            self._nudge_glide_center()

    def _nudge_glide_center(self):
        b = self.bubble_win
        if not (b and b.winfo_exists()):
            return
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        self._nudge_jump()

    def _nudge_center_shake(self):
        """到屏幕中间后先抖两下，再出那句提醒文字"""
        b = self.bubble_win
        if not (b and b.winfo_exists()):
            return
        self._shake_base = (b.winfo_x(), b.winfo_y())
        self._nudge_shake_step(b, 0)

    def _nudge_shake_step(self, b, i=0):
        seq = (0, -9, 8, -7, 5, -3, 0)                 # 先大后小，收得干净
        if i >= len(seq):
            self.root.after(50, lambda: self.show_nudge_speech(self._nudge_hold("jump")))
            return
        if not (b and b.winfo_exists()):
            return
        bx, by = getattr(self, "_shake_base", (b.winfo_x(), b.winfo_y()))
        self._move_bub(bx + seq[i], by)
        self.root.after(60, lambda: self._nudge_shake_step(b, i + 1))

    def _apply_origin(self, o):
        """把小水滴摆回抖动前的样子（圆圈位置 / 折叠条位置）"""
        b = self.bubble_win
        if not (b and b.winfo_exists()):
            return
        self._nudge_fold_back = None
        if o["fold"]:
            self.fold = o["fold"]
            try:
                b.geometry("%dx%d+%d+%d" % (int(o["w"] * SCALE), int(o["h"] * SCALE),
                                            int(o["x"]), int(o["y"])))
                b.update_idletasks()
            except Exception:
                pass
            self.draw_bubble(force=True)
            try:
                # draw_bubble 内部会按 winfo_x 重设一次几何，这里再钉回原位
                b.geometry("%dx%d+%d+%d" % (int(o["w"] * SCALE), int(o["h"] * SCALE),
                                            int(o["x"]), int(o["y"])))
            except Exception:
                pass
            self._fold_anim_start()
        else:
            self.fold = None
            self._move_bub(o["x"], o["y"])
            self.draw_bubble(force=True)
            self._move_bub(o["x"], o["y"])
        try:
            b.lift()
        except Exception:
            pass

    def _nudge_return_home(self):
        """话说完：先滑回原来的圆圈位置，原来折叠的再折回折叠条"""
        o = getattr(self, "_nudge_origin", None)
        if not o:
            log_note("return_home: 无 origin，直接返回")
            return
        self._nudge_origin = None
        self._nudge_token = getattr(self, "_nudge_token", 0) + 1
        b = self.bubble_win
        if not (b and b.winfo_exists()):
            log_note("return_home: 水滴窗口不存在")
            return
        try:
            mstate = self.main.state()
        except Exception as e:
            mstate = "err:%s" % e
        cx, cy = getattr(self, "_nudge_origin_circle", (o["x"], o["y"]))
        bx, by = b.winfo_x(), b.winfo_y()
        log_note("return_home: main=%s 水滴=(%d,%d) 圆圈目标=(%d,%d) origin=%s"
                 % (mstate, bx, by, int(cx), int(cy), o))
        start_state = getattr(self, "_nudge_main_at_start", "withdrawn")
        if start_state == "withdrawn" and mstate != "withdrawn":
            # 收起态出发、提醒途中主页才被拉出来：直接归位，不再表演动画
            log_note("return_home: 途中拉出主页，直接归位不跳")
            self._apply_origin(o)
            return
        self._nudge_jump_back(cx, cy, done=lambda: self.root.after(220, lambda: self._apply_origin(o)))

    def _nudge_hold(self, kind="shake"):
        """文字气泡停留秒数：kind=jump 跳动提示，shake 抖动提示；下限 1 秒"""
        key = "nudge_jump_secs" if kind == "jump" else "nudge_shake_secs"
        dflt = 2 if kind == "jump" else 8
        try:
            v = int(self.cfg.get(key, dflt) or dflt)
        except Exception:
            v = dflt
        return max(1, min(60, v))

    def show_nudge_speech(self, hold=None):
        b = self.bubble_win
        if not (b and b.winfo_exists()) or not b.winfo_ismapped():
            return
        self.hide_nudge_speech(go_home=False)   # 只清掉上一句，别把水滴叫回家
        txt = (self.cfg.get("nudge_text") or "").strip() or "点我一下，主动喝一口吧"
        p0 = P(Image.new("RGBA", (1, 1)))
        tw = p0.tlen(txt, 10.2)
        BH, TAIL = 48, 20
        hold = max(1, min(60, int(hold))) if hold else self._nudge_hold("shake")
        self._nudge_speech_until = time.time() + hold
        W = max(170, int(tw) + 76 + 62)     # 右侧多留 62 给倒计时胶囊
        H = BH + TAIL
        win = self._new_window(W, H, key=False)

        def build():
            left = max(0, int(round(self._nudge_speech_until - time.time())))
            p = P(Image.new("RGBA", (int(W * RS), int(H * RS)), (0, 0, 0, 0)))
            # 说话框主体（大圆角，留出下方尖角）
            p.rr((0.5, 0.5, W - 0.5, BH), 16, fill=(255, 255, 255),
                 outline=(176, 208, 240), width=1)
            # 水滴小徽章 + 文案
            p.ell(26, BH / 2.0, 9.5, fill=(222, 239, 255))
            p.drop(26, BH / 2.0, 6.2, ACCENT)
            p.text(44, BH / 2.0, txt, 10.2, (24, 52, 88), "lm", True)
            # 右上角：剩余秒数胶囊
            p.rr((W - 14 - 46, BH / 2.0 - 12, W - 14, BH / 2.0 + 12), 12,
                 fill=(236, 247, 255), outline=(196, 224, 246), width=1)
            p.text(W - 14 - 23, BH / 2.0, "%ds" % left, 8.6, ACCENT_DK, "mm", True)
            # 尖角：先铺白填满（盖住主体底边），再补两条边线，避免接缝
            if right_side:
                ax = tipx - 2
                b1 = (ax + 38, BH - 2)
                b2 = (ax + 10, BH - 2)
            else:
                ax = tipx + 2
                b1 = (ax - 38, BH - 2)
                b2 = (ax - 10, BH - 2)
            p.d.polygon([(ax * RS, (H - 2) * RS), (b1[0] * RS, b1[1] * RS),
                         (b2[0] * RS, b2[1] * RS)], fill=nc((255, 255, 255)))
            p.d.polygon([(ax * RS, (H - 2) * RS),
                         (b1[0] * RS, (BH - 11) * RS), (b2[0] * RS, (BH - 11) * RS)],
                        fill=nc((255, 255, 255)))
            p.d.line([(ax * RS, (H - 2) * RS), (b1[0] * RS, b1[1] * RS)], fill=nc((176, 208, 240)),
                     width=max(1, int(round(1 * RS))))
            p.d.line([(ax * RS, (H - 2) * RS), (b2[0] * RS, b2[1] * RS)], fill=nc((176, 208, 240)),
                     width=max(1, int(round(1 * RS))))
            return p.result(W, H)

        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        ww, wh = int(W * SCALE), int(H * SCALE)
        bx, by = b.winfo_x(), b.winfo_y()
        bw, bh = b.winfo_width(), b.winfo_height()
        # 默认放在小水滴左边：尖角在右下，正好戳向小水滴
        tip_dx, tip_dy = (bx + 12, by + 16)
        x = tip_dx - (W - 6)
        y = tip_dy - (H - 3)
        right_side = False
        if x < 6:
            # 左边放不下就放右边，尖角在左下
            right_side = True
            x = bx + bw - 10
            y = tip_dy - (H - 3)
            tipx = 6
        else:
            tipx = W - 6
        x = min(max(6, x), sw - ww - 6)
        y = min(max(6, y), sh - wh - 6)
        win.geometry("%dx%d+%d+%d" % (ww, wh, x, y))
        win.bind("<Button-1>", lambda e: self.hide_nudge_speech())   # 只收起，不跳主页
        self.nudge_speech = win
        self._nudge_speech_build = build
        cv = build()
        self._paint(win, cv)
        win.lift()
        win.wm_attributes("-topmost", True)
        self.root.after(160, lambda: self._paint(win, build()) if win.winfo_exists() else None)

        def tick():
            if not (win.winfo_exists()):
                return
            if time.time() >= self._nudge_speech_until:
                self.hide_nudge_speech()          # 时间到：收起并滑回原位
                return
            self._paint(win, build())
            self._nudge_speech_job = self.root.after(400, tick)

        tick()

    def hide_nudge_speech(self, go_home=True):
        try:
            j = getattr(self, "_nudge_speech_job", None)
            if j:
                self.root.after_cancel(j)
        except Exception:
            pass
        self._nudge_speech_job = None
        w = getattr(self, "nudge_speech", None)
        try:
            if w and w.winfo_exists():
                w.destroy()
        except Exception:
            pass
        self.nudge_speech = None
        if go_home:
            self._nudge_return_home()      # 话说完/被点掉：滑回原位，原来折叠的再折回去

    # -------- 提醒卡片
    def fire(self, force=False):
        if self.force_back is not None:
            return
        if self.popup and self.popup.winfo_exists():
            if not force:
                return
            try:
                self.popup.destroy()
            except Exception:
                pass
            self.popup = None
        if not force and not self.can_fire():
            self.snooze_until = time.time() + 120
            return
        self.show_popup()
        self._schedule_nudge()          # 提醒弹出后，悬浮抖动计时重新算，避免刚提醒又抖
        if self.cfg["sound"]:
            threading.Thread(target=beep, daemon=True).start()

    def _framed(self, card, m=13, blur=15, dy=5, alpha=78):
        """给卡片加一圈柔和阴影，返回 (画布, 卡片左上角偏移)；alpha<=0 时不加阴影"""
        if m <= 0:
            return card, 0
        w, h = card.width + m * 2, card.height + m * 2
        cv = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        if alpha > 0:
            sh = Image.new("RGBA", (w, h), (0, 0, 0, 0))
            sh.paste(Image.new("RGBA", card.size, (12, 44, 84, alpha)), (m, m + dy))
            sh.putalpha(sh.getchannel("A").filter(ImageFilter.GaussianBlur(blur)))
            cv.alpha_composite(sh)
        cv.alpha_composite(card, (m, m))
        return cv, m

    def show_popup(self):
        pw, ph = 396, 210
        self.PM = 0
        ww, wh = pw, ph
        if self.popup and self.popup.winfo_exists():
            self.popup.destroy()
        self.pop_win = (pw, ph)
        # 每次弹窗换一句喝水的好处，且不和上一次重复
        i = random.randrange(len(PHRASES))
        if i == getattr(self, "popup_phrase_last", -1) and len(PHRASES) > 1:
            i = (i + 1) % len(PHRASES)
        self.popup_phrase_last = i
        self.popup_phrase = PHRASES[i]
        self.popup = self._new_window(pw, ph, key=False)
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        area = cursor_work_area()
        if area:
            ax0, ay0, aw0, ah0 = area
            x = ax0 + aw0 - int(ww * SCALE) - 18
            y_end = ay0 + ah0 - int(wh * SCALE) - 46
        else:
            x = sw - int(ww * SCALE) - 18
            y_end = sh - int(wh * SCALE) - 46
        y_start = y_end + 40
        self.popup.geometry("%dx%d+%d+%d" % (int(ww * SCALE), int(wh * SCALE), x, y_start))
        self.popup.bind("<Motion>", self._pop_motion)
        self.popup.bind("<Button-1>", self._pop_click)
        self.popup.bind("<Button-3>", lambda e: self.close_popup(True))

        def anim(i):
            if not (self.popup and self.popup.winfo_exists()):
                return
            t = i / 12.0
            self.popup.geometry("+%d+%d" % (x, int(y_start + (y_end - y_start) * (1 - (1 - t) ** 3))))
            if i < 12:
                self.root.after(10, lambda: anim(i + 1))

        anim(1)
        self.popup_n = int(getattr(self, "popup_n", 0)) + 1   # 本次周期第几次提醒
        self._pop_hold = False
        self._pop_puppy = False
        self._pop_drink_ml = int(self.cfg["glass"])
        self.popup_deadline = time.time() + max(5, int(self.cfg.get("pre_card", 15) or 15))
        self._last_popup_ts = time.time()
        self.popup.lift()
        self.root.update_idletasks()
        self._pop_tick()

    def _pop_tick(self):
        if not (self.popup and self.popup.winfo_exists()):
            return
        self.draw_popup(getattr(self, "_pop_hover", None))
        # 提醒弹窗压在所有悬浮窗上面（小水滴、提示卡、说话气泡、主卡片都让位）
        try:
            self.popup.lift()
            self.popup.wm_attributes("-topmost", True)
        except Exception:
            pass
        if not getattr(self, "_pop_hold", False) and time.time() >= self.popup_deadline:
            # 自动收起：提前阶段会由 close_popup 排到 1 分钟后再弹，到点则由强制接手
            self.close_popup(True)
            return
        self.root.after(500, self._pop_tick)

    def draw_popup(self, hover=None):
        if not (self.popup and self.popup.winfo_exists()):
            return
        pw, ph = self.pop_win
        p = P(make_card(pw, ph, 22, (255, 255, 255), (232, 245, 255)))
        p.rr((0.5, 0.5, pw - 0.5, ph - 0.5), 22, outline=(186, 215, 242), width=1)
        # 左上角：水滴徽章 + 标题「该喝水啦」
        p.ell(36, 32, 14, fill=(222, 239, 255))
        p.drop(36, 32, 8.8, ACCENT)
        p.text(56, 32, "该喝水啦", 12.0, TEXT, "lm", True)

        # 点了某个水量块之后：整张卡里只留「骗人是小狗」+ 两个按钮
        if getattr(self, "_pop_puppy", False):
            p.text(pw / 2, 100, "骗人是小狗", 26, (24, 52, 88), "mm", True)
            gy, gh = 136, 38
            prim = (18, gy, 210, gy + gh)
            p.rr(prim, 14, fill=(28, 112, 226) if hover == "ok" else ACCENT)
            p.text(114, gy + gh / 2, "确认", 11, current_on(), "mm", True)
            ghost = (222, gy, 378, gy + gh)
            p.rr(ghost, 14, fill=(213, 232, 250) if hover == "later" else (232, 243, 253),
                 outline=(193, 220, 245), width=1)
            p.text(300, gy + gh / 2, "延迟 1 分钟", 9.5, ACCENT_DK, "mm", True)
            p.text(pw / 2, ph - 18,
                   "点「确认」才记 %d ml，并重记强制提醒倒计时" % self._pop_drink_ml,
                   7.8, (138, 164, 188), "mm")
            p.rr((pw - 66, 16, pw - 16, 38), 11, fill=(255, 244, 240),
                 outline=(246, 210, 200), width=1)
            p.text(pw - 41, 27, "已暂停", 8.8, (198, 120, 90), "mm", True)
            self.pop_hits = {"ok": self._off(prim), "later": self._off(ghost)}
            cv, m = self._framed(p.result(pw, ph), m=0, blur=1, dy=0, alpha=0)
            self._paint(self.popup, cv)
            self._pop_hover = hover
            return

        # 标题下方原来那句位置：换成一句喝水的好处（每次随机、相邻两次不同）
        txt = getattr(self, "popup_phrase", "")
        if txt:
            probe = P(Image.new("RGBA", (1, 1)))
            lines, cur = [], ""
            for ch in txt:
                if probe.tlen(cur + ch, 18.2) > pw - 44:
                    lines.append(cur)
                    cur = ch
                else:
                    cur += ch
            if cur:
                lines.append(cur)
            lines = lines[:2]
            yy = 62 if len(lines) > 1 else 70
            for ln in lines:
                p.text(24, yy, ln, 18.2, (24, 52, 88), "lm", True)
                yy += 27

        intake = int(self.data.get("intake", 0))
        goal = int(self.cfg["goal"])
        left = max(0, goal - intake)
        p.text(18, 108, "今日 %d / %d ml" % (intake, goal), 9.5, MUTED, "lm")
        p.text(pw - 18, 108, ("还差 %d ml" % left) if left else "今日已达标", 9.5,
               ACCENT_DK if left else GOOD, "rm", True)

        ratio = min(1.0, intake / max(1, goal))
        p.rr((18, 120, pw - 18, 128), 4, fill=(214, 231, 248))
        if ratio > 0.02:
            p.rr((18, 120, 18 + (pw - 36) * ratio, 128), 4, fill=ACCENT)

        gy, gh = 136, 38
        p.text(34, gy + gh / 2, "我喝了", 9.5, TEXT, "mm", True)
        d3 = (54, gy, 129, gy + gh)
        d6 = (133, gy, 210, gy + gh)
        p.rr(d3, 14, fill=(28, 112, 226) if hover == "drink3" else ACCENT)
        p.text(91.5, gy + 13, "大约3口", 9.0, current_on(), "mm", True)
        p.text(91.5, gy + 27, "记100ml", 8.5, current_on(), "mm", True)
        p.rr(d6, 14, fill=(28, 112, 226) if hover == "drink6" else ACCENT)
        p.text(171.5, gy + 13, "大约6口", 9.0, current_on(), "mm", True)
        p.text(171.5, gy + 27, "记200ml", 8.5, current_on(), "mm", True)

        ghost = (222, gy, 378, gy + gh)
        p.rr(ghost, 14, fill=(213, 232, 250) if hover == "snooze" else (232, 243, 253),
             outline=(193, 220, 245), width=1)
        p.text(300, gy + gh / 2, "稍后 1 分钟", 9.5, ACCENT_DK, "mm", True)

        # 右上角：本卡自动收起倒计时（主页另有「强制 / 延迟」两个倒计时）
        if getattr(self, "_pop_hold", False):
            pill_txt, pill_bg, pill_fg = "已暂停", (255, 244, 240), (198, 120, 90)
        else:
            pill_txt, pill_bg, pill_fg = "%d s" % max(0, int(self.popup_deadline - time.time())), (236, 244, 253), ACCENT_DK
        p.rr((pw - 66, 16, pw - 16, 38), 11, fill=pill_bg, outline=(200, 223, 246), width=1)
        p.text(pw - 41, 27, pill_txt, 8.8, pill_fg, "mm", True)

        # 底部：距强制提醒还有多久（提前提醒阶段实时倒数），到点后改成操作提示
        secs_left = int(self.official_ts() - time.time())
        if secs_left > 0:
            if secs_left >= 60:
                foot = "还有 %d 分 %d 秒将进入强制提醒" % (secs_left // 60, secs_left % 60)
                p.text(pw / 2, ph - 18, foot, 8.4, (138, 164, 188), "mm")
            else:
                foot = "还有 %d 秒就进入强制提醒了" % max(0, secs_left)
                p.text(pw / 2, ph - 18, foot, 8.4, (198, 86, 70), "mm", True)
        elif self.cfg.get("force_enabled", True) and not self.stop_force():
            p.text(pw / 2, ph - 18, "就是现在 · 点「确认」记 %d ml，或点「稍后 1 分钟」"
                   % self._pop_drink_ml, 7.8, (198, 86, 70), "mm", True)
        else:
            p.text(pw / 2, ph - 18, "点「确认」记 %d ml，点「稍后 1 分钟」1 分钟后再提醒"
                   % self._pop_drink_ml, 7.8, (138, 164, 188), "mm")

        self.pop_hits = {"drink3": self._off(d3), "drink6": self._off(d6), "snooze": self._off(ghost)}
        cv, m = self._framed(p.result(pw, ph), m=0, blur=1, dy=0, alpha=0)
        self._paint(self.popup, cv)
        self._pop_hover = hover

    def _off(self, box):
        m = getattr(self, "PM", 13)
        return (box[0] + m, box[1] + m, box[2] + m, box[3] + m)

    def _pop_motion(self, e):
        x = (e.x_root - self.popup.winfo_x()) / SCALE
        y = (e.y_root - self.popup.winfo_y()) / SCALE
        h = None
        for name, box in getattr(self, "pop_hits", {}).items():
            if box[0] <= x <= box[2] and box[1] <= y <= box[3]:
                h = name
        self.popup.configure(cursor="hand2" if h else "")
        if h != getattr(self, "_pop_hover", None):
            self.draw_popup(h)

    def _pop_click(self, e):
        x = (e.x_root - self.popup.winfo_x()) / SCALE
        y = (e.y_root - self.popup.winfo_y()) / SCALE
        for name, box in getattr(self, "pop_hits", {}).items():
            if box[0] <= x <= box[2] and box[1] <= y <= box[3]:
                if name in ("drink3", "drink6"):
                    # 卡片原地换成「骗人是小狗」确认版，不再另开窗口；记下所选水量
                    self._pop_drink_ml = 100 if name == "drink3" else 200
                    self._pop_puppy = True
                    self._pop_hold = True                 # 停止 15 秒自动收起
                    self.popup_deadline = time.time() + 86400
                    self.draw_popup(getattr(self, "_pop_hover", None))
                elif name == "ok":
                    self.add(int(self._pop_drink_ml))
                    if self.cfg["sound"]:
                        threading.Thread(target=beep, daemon=True).start()
                    self.close_popup(True, drank=True)
                elif name == "later":
                    self.close_popup(True)
                elif name == "snooze":
                    self.close_popup(True)
                else:
                    self.close_popup(False, mute=True)
                return

    def close_popup(self, snooze=True, drank=False, gap=60, mute=False):
        if self.popup and self.popup.winfo_exists():
            self.popup.destroy()
        self.popup = None
        now = time.time()
        if drank:
            self.cycle_start = now
            self.snooze_until = 0
            self.forced_shown = False
            self._schedule_nudge()      # 喝完后悬浮抖动计时重新算
        elif mute:
            self.muted_date = date.today()
        elif snooze:
            if now < self.official_ts():
                # 还没到强制时间：不管是自动收起还是点了「稍后 1 分钟」，
                # 都排到 gap 秒后再弹一次，一直循环到强制提醒时间到
                left = self.official_ts() - now
                if left <= 25:
                    # 离强制只剩一二十秒，不再叠加小卡，直接等强制接手
                    self.snooze_until = 0
                else:
                    # 下一次不晚于「强制时间前 20 秒」，保证最后一张小卡紧贴在强制之前
                    self.snooze_until = min(now + gap, self.official_ts() - 20)
                    self.show_snooze_badge()
            else:
                if self.forced_shown and not self.force_effective() and self.pre_loop_active():
                    # 到点后没有全屏打断，仍靠小卡循环提醒
                    self.snooze_until = now + gap
                    self.show_snooze_badge()
                else:
                    # 已经到强制时间：交给强制提醒接手，不再自己排延迟
                    self.snooze_until = 0
        self.draw_main(force=True)
        self.draw_bubble(force=True)
        self._reshow_bubble()

    # -------- 喝完那一杯后的单次确认（只点一下就关，同时把强制提醒倒计时重记）
    def show_drink_confirm(self, ml):
        self.close_drink_confirm()
        W, H = 336, 140
        win = self._new_window(W, H, key=False)
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        ww, wh = int(W * SCALE), int(H * SCALE)
        win.geometry("%dx%d+%d+%d" % (ww, wh, max(8, (sw - ww) // 2),
                                      max(8, (sh - wh) // 2)))
        win.bind("<Button-1>", lambda e: self._drink_confirm_click(e))
        self.drink_confirm = win
        self.drink_confirm_ml = ml
        self.drink_confirm_hit = (0, 0, 0, 0)
        self.draw_drink_confirm()
        win.lift()
        win.wm_attributes("-topmost", True)
        self.root.after(160, self.draw_drink_confirm)   # 窗口映射后再补一帧，避免首帧空白

    def draw_drink_confirm(self):
        win = getattr(self, "drink_confirm", None)
        if not (win and win.winfo_exists()):
            return
        W, H = 336, 140
        p = P(make_card(W, H, 24, CARD_TOP, CARD_BOT))
        p.rr((0.5, 0.5, W - 0.5, H - 0.5), 24, outline=BORDER, width=1)
        p.text(W / 2, 50, "骗人是小狗", 24, (24, 48, 78), "mm", True)
        b = (24, 80, W - 24, 118)
        p.rr(b, 15, fill=ACCENT)
        p.text(W / 2, 99, "确认", 11, current_on(), "mm", True)
        self.drink_confirm_hit = b
        cv, _ = self._framed(p.result(W, H), m=0)
        self._paint(win, cv)

    def _drink_confirm_click(self, e):
        win = getattr(self, "drink_confirm", None)
        b = getattr(self, "drink_confirm_hit", None)
        if not (win and win.winfo_exists() and b):
            return
        x = (e.x_root - win.winfo_x()) / SCALE
        y = (e.y_root - win.winfo_y()) / SCALE
        if not (b[0] <= x <= b[2] and b[1] <= y <= b[3]):
            return
        ml = int(getattr(self, "drink_confirm_ml", self.cfg["glass"]))
        self.close_drink_confirm()
        self.add(ml)
        if self.cfg["sound"]:
            threading.Thread(target=beep, daemon=True).start()
        self.close_popup(True, drank=True)

    def close_drink_confirm(self):
        try:
            j = getattr(self, "_drink_conf_job", None)
            if j:
                self.root.after_cancel(j)
        except Exception:
            pass
        self._drink_conf_job = None
        w = getattr(self, "drink_confirm", None)
        try:
            if w and w.winfo_exists():
                w.destroy()
        except Exception:
            pass
        self.drink_confirm = None

    def _reshow_bubble(self):
        """只要程序还在跑，收起弹窗后小水滴（或折叠条）必须仍然在桌面上"""
        try:
            if not (self.bubble_win and self.bubble_win.winfo_exists()):
                return
            if self.main.state() != "withdrawn":
                return
            self.bubble_win.deiconify()
            self.bubble_win.lift()
            self.bubble_win.wm_attributes("-topmost", True)
            # deiconify 后原生窗口可能被系统重建，旧的分层缓存不可信，必须清掉重新分层
            self.bubble_win._layer_ok = False
            self.bubble_win._paint_sig = None
            self.draw_bubble(force=True)
            self.root.after(120, lambda: self.draw_bubble(force=True))
        except Exception as e:
            log_err("reshow_bubble", e)

    # -------- 强制喝水（全屏置顶，确认 5/10 次才能关）
    FW, FH = 470, 366
    CW, CH = 440, 240
    FOLD_W, FOLD_H = 28, 88

    def show_force(self):
        if self.force_back is not None:
            return
        if self.popup and self.popup.winfo_exists():
            self.popup.destroy()
        self.popup = None
        self.forced_shown = True
        self._schedule_nudge()          # 强制提醒弹出后，悬浮抖动计时重新算
        self.force_count = 5
        self.force_amount = int(self.cfg["glass"])
        self._force_hover = None
        try:
            if self.bubble_win and self.bubble_win.winfo_exists():
                self.bubble_win.withdraw()
            self.hide_tip()
            self.hide_amount_tip()
            self._fold_anim_stop()
        except Exception:
            pass
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        back = tk.Toplevel(self.root)
        back.overrideredirect(True)
        back.configure(bg="#0B1B2B")
        back.wm_attributes("-topmost", True)
        back.geometry("%dx%d+0+0" % (sw, sh))
        lab = tk.Label(back, bg="#0B1B2B", bd=0, highlightthickness=0, padx=0, pady=0)
        lab.place(x=0, y=0, width=sw, height=sh)
        back._label = lab
        back.bind("<Button-1>", self._force_click)
        back.bind("<Motion>", self._force_motion)
        back.lift()
        self.force_back = back

        # 遮罩底图：当前桌面压暗 + 冷色，只取一次
        try:
            shot = ImageGrab.grab().convert("RGBA")
            if shot.size != (sw, sh):
                shot = shot.resize((sw, sh), Image.LANCZOS)
        except Exception:
            shot = Image.new("RGBA", (sw, sh), (16, 26, 38, 255))
        veil = Image.new("RGBA", (sw, sh), (12, 24, 38, 112))
        self._dim_base = Image.alpha_composite(shot, veil)
        self.force_card = None
        self._force_hover = None
        self.draw_force()
        self.draw_main(force=True)
        if self.cfg["sound"]:
            threading.Thread(target=beep, daemon=True).start()

    def draw_force(self):
        if not (self.force_back and self.force_back.winfo_exists()):
            return
        W, H = self.FW, self.FH
        self.force_amt_hits = {}
        p = P(make_card(W, H, 26, CARD_TOP, CARD_BOT))
        p.rr((0.5, 0.5, W - 0.5, H - 0.5), 26, outline=BORDER, width=1)

        # 顶部：水滴 + 标签，和主卡片同一套风格
        p.ell(46, 52, 19, fill=ACCENT_SOFT)
        p.drop(46, 52, 10.5, ACCENT)
        p.text(76, 42, "强制喝水提醒", 10.5, ACCENT_DK, "lm", True)
        p.text(76, 62, "到点了，先喝一杯再继续", 8.8, MUTED, "lm")

        mins = max(1, int((time.time() - self.cycle_start) / 60))
        p.text(26, 104, "该喝水了", 25, TEXT, "lm", True)
        p.text(27, 134, "距离上次计时 %d 分钟，先喝一杯再继续吧" % mins, 9.4, MUTED, "lm")

        intake = int(self.data.get("intake", 0))
        goal = int(self.cfg["goal"])
        left = max(0, goal - intake)
        p.text(26, 160, "今日 %d / %d ml" % (intake, goal), 9.8, MUTED, "lm")
        p.text(W - 26, 160, ("还差 %d ml" % left) if left else "今日已达标", 9.8,
               ACCENT_DK if left else GOOD, "rm", True)
        ratio = min(1.0, intake / max(1, goal))
        p.rr((26, 174, W - 26, 182), 4, fill=TRACK)
        if ratio > 0.02:
            p.rr((26, 174, 26 + (W - 52) * ratio, 182), 4, fill=ACCENT)

        # 这次喝多少：− / 数值 / ＋（数值点一下可自己填）
        cxm = W / 2
        pill = (cxm - 92, 194, cxm + 92, 228)
        p.rr(pill, 13, fill=(255, 255, 255), outline=(201, 224, 247), width=1)
        for nm, bx in (("am-", pill[0] + 6), ("am+", pill[2] - 38)):
            p.rr((bx, pill[1] + 5, bx + 32, pill[3] - 5), 10,
                 fill=(228, 241, 255) if self._force_hover == nm else (242, 248, 255),
                 outline=(205, 227, 248), width=1)
            p.text(bx + 16, (pill[1] + pill[3]) / 2, "−" if nm == "am-" else "＋", 13,
                   ACCENT_DK, "mm", True)
            self.force_amt_hits[nm] = (bx, pill[1] + 5, bx + 32, pill[3] - 5)
        p.text(cxm, (pill[1] + pill[3]) / 2 - 1, "%d ml" % self.force_amount, 12,
               TEXT, "mm", True)
        self.force_amt_hits["am"] = (pill[0] + 44, pill[1], pill[2] - 44, pill[3])

        b1 = (24, 238, W - 24, 282)
        p.rr(b1, 15, fill=(28, 112, 226) if self._force_hover == "drink" else ACCENT)
        p.text(W / 2, 260, "我喝了 %d ml" % self.force_amount, 11.5, current_on(), "mm", True)

        b2 = (24, 290, W - 24, 330)
        p.rr(b2, 15, fill=(214, 235, 255) if self._force_hover == "close" else (234, 244, 254),
             outline=(194, 222, 248), width=1)
        p.text(W / 2, 310, "先不喝了，关掉提醒", 10, ACCENT_DK, "mm", True)

        p.text(W / 2, H - 14, "喝水这件事，早点做比补起来轻松", 8, (130, 156, 180), "mm")
        self.force_hits = {"drink": b1, "close": b2}

        cimg = p.result(W, H)
        base = self._dim_base.copy()
        cw, ch = cimg.size
        ox, oy = (base.width - cw) // 2, (base.height - ch) // 2
        self.force_origin = (ox, oy)
        # 二次确认弹窗打开时：背后的强制卡片整体灰度化 + 再压一层暗，按钮彻底不可点
        blocked = self.confirm_card is not None
        if blocked:
            g = cimg.convert("RGB")
            g = g.convert("L").convert("RGB")
            gray = Image.blend(cimg.convert("RGB"), g, 0.72).convert("RGBA")
            cimg = gray
            self.force_hits = {}
            self.force_amt_hits = {}
            self._force_hover = None
        shadow = Image.new("RGBA", (cw + 80, ch + 80), (6, 18, 30, 0))
        shadow.paste(Image.new("RGBA", (cw, ch), (6, 18, 30, 110)), (40, 40))
        shadow.putalpha(shadow.getchannel("A").filter(ImageFilter.GaussianBlur(18)))
        base.alpha_composite(shadow, (ox - 40, oy - 26))
        base.alpha_composite(cimg, (ox, oy))
        if blocked:
            veil = Image.new("RGBA", (cw, ch), (9, 20, 32, 96))
            base.alpha_composite(veil, (ox, oy))
        self._paint(self.force_back, base)

    def _force_motion(self, e):
        if not (self.force_back and self.force_back.winfo_exists()):
            return
        if self.confirm_card is not None:
            try:
                self.force_back.configure(cursor="")
            except Exception:
                pass
            return
        ox, oy = self.force_origin
        x = (e.x_root - ox) / SCALE
        y = (e.y_root - oy) / SCALE
        h = None
        for name, box in getattr(self, "force_hits", {}).items():
            if box[0] <= x <= box[2] and box[1] <= y <= box[3]:
                h = name
        for name, box in getattr(self, "force_amt_hits", {}).items():
            if box[0] <= x <= box[2] and box[1] <= y <= box[3]:
                h = name
        try:
            self.force_back.configure(cursor="hand2" if h else "")
        except Exception:
            pass
        if h != getattr(self, "_force_hover", None):
            self._force_hover = h
            self.draw_force()

    def _force_click(self, e):
        if self.confirm_card is not None:
            # 点在遮罩上：说明确认弹窗被挡在后面了，把它重新顶上来
            self._raise_confirm()
            return
        if not (self.force_back and self.force_back.winfo_exists()):
            return
        ox, oy = self.force_origin
        x = (e.x_root - ox) / SCALE
        y = (e.y_root - oy) / SCALE
        for name, box in getattr(self, "force_amt_hits", {}).items():
            if box[0] <= x <= box[2] and box[1] <= y <= box[3]:
                if name == "am-":
                    self.force_amount = max(50, self.force_amount - 50)
                    self.draw_force()
                elif name == "am+":
                    self.force_amount = min(2000, self.force_amount + 50)
                    self.draw_force()
                else:
                    self.open_amount(self.force_back, self.force_amount, self._force_amt_ok)
                return
        for name, box in getattr(self, "force_hits", {}).items():
            if box[0] <= x <= box[2] and box[1] <= y <= box[3]:
                self.open_confirm(name)
                return

    def _force_amt_ok(self, ml):
        self.force_amount = max(1, min(2000, int(ml)))
        self.draw_force()

    # -------- 强制提醒里的二次确认（喝水 5 次 / 关闭 10 次，位置随机跳动）
    def open_confirm(self, action):
        if self.confirm_card is not None or self.force_back is None:
            return
        self.confirm_action = action
        self.confirm_total = 5 if action == "drink" else 10
        self.confirm_count = self.confirm_total
        self.trick_step = random.randint(1, self.confirm_total)  # 随机一次显示「骗人是小狗」
        # 「先不喝了」的 10 次确认，每次换一句喝水的好处（不重复）
        k = self.confirm_total
        if len(PHRASES) >= k:
            self.benefit_ids = random.sample(range(len(PHRASES)), k)
        else:
            self.benefit_ids = [i % max(1, len(PHRASES)) for i in range(k)]
        self._benefit_last = -1
        self.CM = 0                      # 确认弹窗不要阴影
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        cw, ch = int((self.CW + self.CM * 2) * SCALE), int((self.CH + self.CM * 2) * SCALE)
        card = self._new_window(self.CW, self.CH, key=False)
        # 第一次出现的确认弹窗放在屏幕正中，后续再随机跳动
        x, y = (sw - cw) // 2, (sh - ch) // 2
        card.geometry("%dx%d+%d+%d" % (cw, ch, x, y))
        card.update_idletasks()
        self.confirm_card = card
        self._confirm_last = (x, y)
        self._confirm_geo = (cw, ch, x, y)
        card.bind("<Button-1>", self._confirm_click)
        card.bind("<Motion>", self._confirm_motion)
        card.deiconify()
        card.lift()
        self._confirm_hover = None
        self.draw_force()                # 背后强制卡片立刻变灰、按钮失效
        self._raise_confirm()
        self.draw_confirm()
        self.root.after(50, self._reapply_confirm)

    def _force_top(self, win):
        """把窗口真正推到最顶层（比全屏遮罩更上面）"""
        try:
            hwnd = _hwnd_of(win)
            ctypes.windll.user32.SetWindowPos(hwnd, -1, 0, 0, 0, 0,
                                              0x0001 | 0x0002 | 0x0040)  # NOSIZE|NOMOVE|SHOWWINDOW
        except Exception:
            pass

    def _raise_confirm(self):
        """确认弹窗永远压在强制提醒的遮罩之上，否则点哪里都没反应"""
        c = self.confirm_card
        if not (c and c.winfo_exists()):
            return
        try:
            if self.force_back and self.force_back.winfo_exists():
                # 遮罩本身也是置顶的；先把它放到置顶层的最低，再把确认放最高
                self.force_back.wm_attributes("-topmost", True)
                self._force_top(self.force_back)
        except Exception:
            pass
        try:
            c.wm_attributes("-topmost", True)
        except Exception:
            pass
        self._force_top(c)

    def _pick_confirm_pos(self, cw, ch, sw, sh):
        for _ in range(30):
            x = random.randint(24, max(24, sw - cw - 24))
            y = random.randint(24, max(24, sh - ch - 60))
            if (x, y) != getattr(self, "_confirm_last", (None, None)):
                return x, y
        return x, y

    def _move_confirm(self, cw=None, ch=None, sw=None, sh=None):
        c = self.confirm_card
        if not c:
            return
        sw = sw or self.root.winfo_screenwidth()
        sh = sh or self.root.winfo_screenheight()
        cw = cw or c.winfo_width()
        ch = ch or c.winfo_height()
        x, y = self._pick_confirm_pos(cw, ch, sw, sh)
        self._confirm_last = (x, y)
        self._confirm_geo = (cw, ch, x, y)
        c.geometry("%dx%d+%d+%d" % (cw, ch, x, y))
        try:
            c.update_idletasks()
            c.update()
        except Exception:
            pass
        self._raise_confirm()

    def _reapply_confirm(self):
        c = self.confirm_card
        g = getattr(self, "_confirm_geo", None)
        if not (c and g and c.winfo_exists()):
            return
        try:
            c.geometry("%dx%d+%d+%d" % g)
        except Exception:
            pass

    def draw_confirm(self):
        if not (self.confirm_card and self.confirm_card.winfo_exists()):
            return
        W, H = self.CW, self.CH
        total = getattr(self, "confirm_total", 5)
        step = total - self.confirm_count + 1
        p = P(make_card(W, H, 22, (255, 255, 255), (236, 245, 255)))
        p.rr((0.5, 0.5, W - 0.5, H - 0.5), 22, outline=BORDER, width=1)
        p.ell(44, 46, 16, fill=ACCENT_SOFT)
        p.drop(44, 46, 9.5, ACCENT)
        p.text(70, 38, "再确认一下", 12.0, TEXT, "lm", True)
        p.text(70, 60, "第 %d / %d 次确认" % (step, total), 8.6, MUTED, "lm")

        trick = (step == getattr(self, "trick_step", -1))
        ph_lines = []
        if getattr(self, "confirm_action", None) == "close" and getattr(self, "benefit_ids", None):
            # 「先不喝了」：每次确认换一句喝水的好处，10 次不重复
            idx = self.benefit_ids[min(step - 1, len(self.benefit_ids) - 1)]
            txt = PHRASES[idx]
            probe = P(Image.new("RGBA", (1, 1)))
            cur = ""
            for ch in txt:
                if probe.tlen(cur + ch, 18.6) > W - 56:
                    ph_lines.append(cur)
                    cur = ch
                else:
                    cur += ch
            if cur:
                ph_lines.append(cur)
            ph_lines = ph_lines[:2]

        if ph_lines and trick:
            # 好处照常显示，下面再补一句彩蛋
            if len(ph_lines) == 1:
                p.text(W / 2, 98, ph_lines[0], 12.4, (24, 48, 78), "mm", True)
            else:
                p.text(W / 2, 92, ph_lines[0], 11.6, (24, 48, 78), "mm", True)
                p.text(W / 2, 112, ph_lines[1], 11.6, (24, 48, 78), "mm", True)
            p.text(W / 2, 136, "骗人是小狗", 15, ACCENT_DK, "mm", True)
        elif trick:
            p.text(W / 2, 118, "骗人是小狗", 21, ACCENT_DK, "mm", True)
        elif ph_lines:
            if len(ph_lines) == 1:
                p.text(W / 2, 118, ph_lines[0], 19.6, (24, 48, 78), "mm", True)
            else:
                p.text(W / 2, 99, ph_lines[0], 18.6, (24, 48, 78), "mm", True)
                p.text(W / 2, 133, ph_lines[1], 18.6, (24, 48, 78), "mm", True)
        else:
            p.text(W / 2, 108, "下次不想这么麻烦的话，", 11.5, TEXT, "mm", True)
            p.text(W / 2, 132, "提前 5 分钟把水喝了就好。", 11.5, ACCENT_DK, "mm", True)

        b = (24, 154, W - 24, 198)
        p.rr(b, 14, fill=(28, 112, 226) if self._confirm_hover == "ok" else ACCENT)
        p.text(W / 2, 176, "知道啦，继续（还需 %d 次）" % self.confirm_count, 10.5,
               (255, 255, 255), "mm", True)
        self.confirm_hits = {"ok": (b[0] + self.CM, b[1] + self.CM, b[2] + self.CM, b[3] + self.CM)}

        p.text(W / 2, 218, "连点 %d 次后才会真正执行" % total, 8, (130, 156, 180), "mm")
        cv, _ = self._framed(p.result(W, H), m=self.CM)
        self._paint(self.confirm_card, cv)

    def _confirm_motion(self, e):
        if not (self.confirm_card and self.confirm_card.winfo_exists()):
            return
        x = (e.x_root - self.confirm_card.winfo_x()) / SCALE
        y = (e.y_root - self.confirm_card.winfo_y()) / SCALE
        b = getattr(self, "confirm_hits", {}).get("ok")
        h = "ok" if b and b[0] <= x <= b[2] and b[1] <= y <= b[3] else None
        self.confirm_card.configure(cursor="hand2" if h else "")
        if h != getattr(self, "_confirm_hover", None):
            self._confirm_hover = h
            self.draw_confirm()

    def _confirm_click(self, e):
        b = getattr(self, "confirm_hits", {}).get("ok")
        if not b:
            return
        x = (e.x_root - self.confirm_card.winfo_x()) / SCALE
        y = (e.y_root - self.confirm_card.winfo_y()) / SCALE
        if not (b[0] <= x <= b[2] and b[1] <= y <= b[3]):
            return
        self.confirm_count -= 1
        if self.confirm_count > 0:
            self._move_confirm()
            self.draw_confirm()
            return
        act = self.confirm_action
        amt = int(getattr(self, "force_amount", self.cfg["glass"]))
        self.close_confirm()
        if act == "drink":
            self.add(amt)
            if self.cfg["sound"]:
                threading.Thread(target=beep, daemon=True).start()
            self.close_force(drank=True)
        else:
            self.close_force(drank=False)

    def close_confirm(self):
        try:
            if self.confirm_card and self.confirm_card.winfo_exists():
                self.confirm_card.destroy()
        except Exception:
            pass
        self.confirm_card = None
        self.confirm_action = None
        self.confirm_count = 5
        # 确认弹窗没了：背后的强制卡片恢复原样、按钮重新可点
        self.draw_force()
        # 遮罩重新压回最上层
        try:
            if self.force_back and self.force_back.winfo_exists():
                self.force_back.wm_attributes("-topmost", True)
                self._force_top(self.force_back)
        except Exception:
            pass

    def test_force(self):
        if self.force_back is None:
            self.show_force()

    def close_force(self, drank=False):
        self.close_confirm()
        for w in (self.force_back, self.force_card):
            try:
                if w and w.winfo_exists():
                    w.destroy()
            except Exception:
                pass
        self.force_back = None
        self.force_card = None
        self._dim_base = None
        self.forced_shown = False
        self.force_count = 5
        self.cycle_start = time.time()
        self.snooze_until = 0
        self._schedule_nudge()      # 强制提醒关闭后悬浮抖动计时重新算
        try:
            if self.bubble_win and self.bubble_win.winfo_exists():
                self.bubble_win.deiconify()
                self.bubble_win.lift()
                self.bubble_win._layer_ok = False
                self.bubble_win._paint_sig = None
        except Exception:
            pass
        self.draw_main(force=True)
        self.draw_bubble(force=True)

    # -------- 视力保护：每小时全屏 60 秒，提醒远眺
    EYE_SECONDS = 60

    def show_eye_care(self):
        """全屏视力保护提示，60 秒后自动关闭，也可以点按钮提前关"""
        if self.eye_win is not None:
            return
        if self.cfg.get("sound"):
            threading.Thread(target=beep, daemon=True).start()
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        win = tk.Toplevel(self.root)
        win.overrideredirect(True)
        win.configure(bg="#EAF5EE")
        win.wm_attributes("-topmost", True)
        win.geometry("%dx%d+0+0" % (sw, sh))
        lab = tk.Label(win, bg="#EAF5EE", bd=0, highlightthickness=0, padx=0, pady=0)
        lab.place(x=0, y=0, width=sw, height=sh)
        win._label = lab
        win.bind("<Button-1>", self._eye_click)
        win.lift()
        win.focus_force()
        self.eye_win = win
        self.eye_last = time.time()
        self.eye_deadline = self.eye_last + self.EYE_SECONDS
        self._eye_paint()
        self._eye_tick()

    def _eye_hits(self, sw, sh):
        k = sh / 1080.0
        bw, bh = int(240 * k), int(58 * k)
        cx, cy = sw / 2.0, sh - int(150 * k)
        return (cx - bw / 2.0, cy - bh / 2.0, cx + bw / 2.0, cy + bh / 2.0)

    def _eye_click(self, e):
        box = self._eye_box
        if box and box[0] <= e.x_root <= box[2] and box[1] <= e.y_root <= box[3]:
            self.close_eye()

    def _eye_paint(self):
        win = self.eye_win
        if not (win and win.winfo_exists()):
            return
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        k = sh / 1080.0
        img = Image.new("RGB", (sw, sh), (236, 246, 238))
        d = ImageDraw.Draw(img)

        # 低饱和柔和背景：浅绿 → 米黄 竖向渐变
        top, bot = (231, 244, 236), (247, 242, 228)
        for yy in range(sh):
            t = yy / float(sh - 1)
            d.line([(0, yy), (sw, yy)],
                   fill=(int(top[0] + (bot[0] - top[0]) * t),
                         int(top[1] + (bot[1] - top[1]) * t),
                         int(top[2] + (bot[2] - top[2]) * t)))

        # 两团很淡的色块，避免整屏死板
        soft = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
        ds = ImageDraw.Draw(soft)
        ds.ellipse([-sw * 0.12, -sh * 0.18, sw * 0.46, sh * 0.40], fill=(120, 190, 160, 26))
        ds.ellipse([sw * 0.62, sh * 0.66, sw * 1.16, sh * 1.28], fill=(226, 196, 130, 30))
        soft = soft.filter(ImageFilter.GaussianBlur(int(28 * k)))
        img = Image.alpha_composite(img.convert("RGBA"), soft)
        d = ImageDraw.Draw(img)

        cx = sw / 2.0
        # 顶部小标签
        chip = "视力保护 · 每用眼 1 小时，远眺 60 秒"
        cw = int(d.textlength(chip, font=fnt(9.6)) / 1.0) + int(44 * k)
        ch = int(36 * k)
        d.rounded_rectangle([cx - cw / 2, 58 * k, cx + cw / 2, 58 * k + ch],
                            radius=ch / 2, fill=(255, 255, 255), outline=(196, 220, 206))
        d.text((cx, 58 * k + ch / 2), chip, font=fnt(9.6), fill=(46, 104, 82), anchor="mm")

        # 主标题
        d.text((cx, 200 * k), "该让眼睛歇一会儿了", font=fnt(26, True), fill=(28, 74, 60), anchor="mm")
        d.text((cx, 258 * k),
               "20-20-20 法则：每用眼 20 分钟，看 20 英尺（约 6 米）外至少 20 秒",
               font=fnt(12), fill=(58, 96, 82), anchor="mm")

        # 让人马上照做的一句
        act = "现在抬头：看向 6 米外的固定物体，数 20 秒"
        aw = int(d.textlength(act, font=fnt(11.4, True))) + int(76 * k)
        ah = int(46 * k)
        d.rounded_rectangle([cx - aw / 2, 290 * k, cx + aw / 2, 290 * k + ah],
                            radius=ah / 2, fill=(255, 255, 255), outline=(150, 200, 176), width=2)
        d.text((cx, 290 * k + ah / 2), act, font=fnt(11.4, True), fill=(32, 112, 86), anchor="mm")

        # 关键提醒卡片
        tips = [
            ("绿色壁纸不护眼", "屏幕还是发光像素，蓝光、眩光一点没减少，换壁纸挡不住近视"),
            ("背景选低饱和", "浅绿、浅蓝、米黄、浅灰、暖灰白都行；别用纯白、高饱和亮色和复杂图案"),
            ("亮度跟环境光匹配", "白天适当调亮、晚上调暗，关灯后别玩手机；可开护眼/夜间模式"),
            ("距离与姿势", "屏幕离眼 50 厘米以上，室内光线柔和均匀，避免反光眩光"),
        ]
        cw2 = int(min(sw * 0.74, 900 * k))
        x0 = cx - cw2 / 2.0
        y = 372 * k
        for head, body in tips:
            hh = 92 * k
            d.rounded_rectangle([x0, y, x0 + cw2, y + hh], radius=int(16 * k),
                                fill=(255, 255, 255), outline=(206, 226, 212))
            d.ellipse([x0 + 24 * k, y + hh / 2 - 7 * k, x0 + 38 * k, y + hh / 2 + 7 * k],
                      fill=(46, 138, 108))
            d.text((x0 + 60 * k, y + 30 * k), head, font=fnt(11.4, True), fill=(30, 78, 62), anchor="lm")
            d.text((x0 + 60 * k, y + 62 * k), body, font=fnt(9.6), fill=(92, 124, 110), anchor="lm")
            y += hh + 16 * k

        # 倒计时（右上角）：宽度按文字实际宽度算，不超框
        left = max(0, int(math.ceil(self.eye_deadline - time.time())))
        txt2 = "%d s 后自动关闭" % left
        tw2 = d.textlength(txt2, font=fnt(9.6))
        rw = int(tw2) + int(40 * k)
        rx2 = sw - int(36 * k)
        d.rounded_rectangle([rx2 - rw, 44 * k, rx2, 92 * k], radius=int(24 * k),
                            fill=(255, 255, 255), outline=(200, 222, 208))
        d.text((rx2 - rw / 2.0, 68 * k), txt2, font=fnt(9.6), fill=(58, 106, 88), anchor="mm")

        # 主按钮：我休息好了
        box = self._eye_hits(sw, sh)
        self._eye_box = box
        d.rounded_rectangle(box, radius=int(14 * k), fill=(38, 132, 104))
        d.text(((box[0] + box[2]) / 2, (box[1] + box[3]) / 2), "我休息好了",
               font=fnt(11.4, True), fill=ON_ACCENT, anchor="mm")

        d.text((cx, sh - 78 * k), "真正管用的是定时远眺，不是换一张壁纸",
               font=fnt(8.8), fill=(128, 152, 140), anchor="mm")

        try:
            self._paint(win, img.convert("RGBA"))
        except Exception as e:
            log_err("eye_paint", e)

    def _eye_tick(self):
        win = self.eye_win
        if not (win and win.winfo_exists()):
            return
        if time.time() >= self.eye_deadline:
            self.close_eye()
            return
        self._eye_paint()
        self.eye_timer = win.after(1000, self._eye_tick)

    def close_eye(self):
        try:
            if self.eye_timer and self.eye_win and self.eye_win.winfo_exists():
                self.eye_win.after_cancel(self.eye_timer)
        except Exception:
            pass
        self.eye_timer = None
        try:
            if self.eye_win and self.eye_win.winfo_exists():
                self.eye_win.destroy()
        except Exception:
            pass
        self.eye_win = None
        self.eye_last = time.time()

    # -------- 设置
    def _raise_hidden(self):
        """隐藏页优先级高于其它页面：任何页面被打开后都把它顶回最上层"""
        w = getattr(self, "hidden_ui", None)
        try:
            if w and w.win.winfo_exists() and w.win.winfo_ismapped():
                w.win.lift()
                w.win.wm_attributes("-topmost", True)
        except Exception:
            pass

    def open_color_panel(self):
        """主卡右上角的色盘：选一个色，整套 UI 跟着变"""
        try:
            if getattr(self, "color_panel", None) and self.color_panel.win.winfo_exists():
                self.color_panel.win.lift()
                return
        except Exception:
            pass
        self.color_panel = ColorPanel(self)

    def apply_tint(self, rgb, save=False, quick=False):
        """实时换色调；拖动中 quick=True 只重画主页和色盘，松手再整站刷一遍"""
        set_tint(rgb)
        self.cfg["tint"] = ("#%02X%02X%02X" % tuple(rgb)) if rgb else None
        if save:
            self.save()
        try:
            _bt, _bb = self._main_bg()
            self.base_main = make_card(self.W, self.H, 26, _bt, _bb)
            self.draw_main(force=True)
        except Exception:
            pass
        if quick:
            try:
                if getattr(self, "color_panel", None) and self.color_panel.win.winfo_exists():
                    self.color_panel.render()
            except Exception:
                pass
            return
        try:
            if self.bubble_win and self.bubble_win.winfo_exists():
                self.draw_bubble(force=True)
        except Exception:
            pass
        for attr in ("settings", "hidden_ui", "history_ui"):
            try:
                ui = getattr(self, attr, None)
                if ui and ui.win.winfo_exists():
                    ui.render()
            except Exception:
                pass
        try:
            if getattr(self, "color_panel", None) and self.color_panel.win.winfo_exists():
                self.color_panel.render()
        except Exception:
            pass

    def open_settings(self):
        if self.settings and self.settings.win.winfo_exists():
            self.settings.place_now()       # 就地重画一遍（内容可能变了）
            try:
                self.settings.win.deiconify()
            except Exception:
                pass
            self.settings.win.lift()
            self.settings.win.wm_attributes("-topmost", True)
            self._raise_hidden()
            return
        self.settings = Settings(self)      # 建窗口时在屏幕外画好再搬回来，不闪黑底
        self.settings.win.lift()
        self.settings.win.wm_attributes("-topmost", True)
        self._raise_hidden()

    def open_phrases(self):
        w = getattr(self, "phrases_ui", None)
        if w and w.win.winfo_exists():
            w.win.lift()
            return
        self.phrases_ui = PhrasesManager(self)

    def open_hidden_panel(self):
        """隐藏页面（设置标题连点 5 次）：测试与语录管理都收在这里"""
        w = getattr(self, "hidden_ui", None)
        if w and w.win.winfo_exists():
            w.win.lift()
            return
        self.hidden_ui = HiddenPanel(self)
        try:
            self.hidden_ui.win.lift()
            self.hidden_ui.win.wm_attributes("-topmost", True)
        except Exception:
            pass

    def _nudge_mark_home(self):
        """记下「回原位」的目标（折叠态会记住折叠条原位置，回位时先回圆圈再折回）"""
        b = self.bubble_win
        if not (b and b.winfo_exists()):
            return
        x, y, w, h = self._bub_geo()
        fb = getattr(self, "_nudge_fold_back", None) or self.fold
        fg = getattr(self, "_nudge_fold_geo", None)
        if fb and fg:
            self._nudge_origin = {"fold": fb, "x": fg[0], "y": fg[1], "w": fg[2], "h": fg[3]}
        else:
            self._nudge_origin = {"fold": self.fold, "x": x, "y": y, "w": w, "h": h}
        self._nudge_origin_circle = (x, y)

    def _nudge_unfold_start(self):
        """折叠态下也能抖动提醒：先把贴边折叠条就地展开成圆圈，再开始跳"""
        b = self.bubble_win
        if not (b and b.winfo_exists()):
            return
        try:
            x, y, w, h = self._bub_geo()
        except Exception:
            x, y = b.winfo_x(), b.winfo_y()
            w = h = self.bw
        self._nudge_fold_back = self.fold
        self._nudge_fold_geo = (x, y, w, h)
        self.fold = None
        nw = self.bw
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        # 贴边折叠条展开成圆圈：和屏幕边留出“一个圆圈”的距离，保证整圆都看得见
        if self._nudge_fold_back == "right":
            gx = sw - 2 * nw
        elif self._nudge_fold_back == "left":
            gx = nw
        else:
            gx = x + w / 2.0 - nw / 2.0
        gy = y + h / 2.0 - nw / 2.0
        gx = min(max(2, gx), sw - nw - 2)
        gy = min(max(2, gy), sh - nw - 2)
        try:
            b.geometry("%dx%d+%d+%d" % (int(nw * SCALE), int(nw * SCALE), int(gx), int(gy)))
        except Exception:
            pass
        try:
            b.deiconify()
            b.lift()
        except Exception:
            pass
        self.draw_bubble(force=True)

    def test_nudge(self):
        """测试一下抖动提醒：走正式的圆弧跳中间 → 抖动 → 出文字 → 回原位流程"""
        b = self.bubble_win
        if not (b and b.winfo_exists()):
            return
        if self.fold or not b.winfo_ismapped():
            self._nudge_unfold_start()
            if not (b and b.winfo_exists()):
                return
        if bool(self.cfg.get("nudge_jump", True)):
            self._shake_base = (b.winfo_x(), b.winfo_y())
            self._shake_bubble(b, 0)
            self.root.after(560, self._nudge_center_show)
        else:
            self._nudge_mark_home()          # 折叠态被展开成圆圈了，记住回位目标（含折叠条）
            self._shake_base = (b.winfo_x(), b.winfo_y())
            self._shake_bubble(b, 0)
            hh = self._nudge_hold("shake")
            self.root.after(560, lambda: self.show_nudge_speech(hh))

    def open_history(self):
        w = getattr(self, "history_ui", None)
        if w and w.win.winfo_exists():
            w.win.lift()
            self._force_top(w.win)
            _exclude_taskbar(w.win)
            return
        self.history_ui = HistoryWindow(self)
        try:
            hw = self.history_ui.win
            hw.deiconify()
            hw.lift()
            hw.update_idletasks()
            self._force_top(hw)
            _exclude_taskbar(hw)
        except Exception as e:
            log_err("open_history", e)

    # -------- 心跳
    def poll_tray(self):
        if not self.tray:
            return
        while True:
            try:
                cmd = self.tray.queue.get_nowait()
            except queue.Empty:
                break
            except Exception:
                break
            if cmd == "show":
                if self.main.state() == "withdrawn":
                    self.restore()
                else:
                    self.main.deiconify()
                    self.main.lift()
                    self.main.focus_force()
            elif cmd == "menu":
                self.tray_menu()

    def build_tray_menu(self):
        m = tk.Menu(self.root, tearoff=0)
        m.add_command(label="打开面板", command=self.restore)
        m.add_command(label="记一杯 %d ml" % self.cfg["glass"], command=self._tray_drink)
        m.add_command(label="立即提醒", command=lambda: self.fire(force=True))
        m.add_separator()
        paused = self.paused_until > time.time()
        if paused:
            m.add_command(label="继续提醒", command=self._tray_resume)
        else:
            m.add_command(label="暂停 30 分钟", command=lambda: self.pause(30))
            m.add_command(label="暂停 1 小时", command=lambda: self.pause(60))
        m.add_separator()
        auto = tk.BooleanVar(value=autostart_on())
        m.add_checkbutton(label="开机自动启动", onvalue=True, offvalue=False, variable=auto,
                          command=lambda: self._tray_autostart(auto.get()))
        m.add_command(label="设置…", command=self.open_settings)
        m.add_separator()
        m.add_command(label="退出", command=self.quit)
        self._tray_menu = m
        return m

    def tray_menu(self):
        try:
            m = self.build_tray_menu()
        except Exception as e:
            log_err("tray_menu", e)
            return
        try:
            m.tk_popup(self.root.winfo_pointerx(), self.root.winfo_pointery())
        except Exception as e:
            log_err("tray_popup", e)
        finally:
            try:
                m.grab_release()
            except Exception:
                pass

    def _tray_drink(self):
        self.add(self.cfg["glass"])
        self.cycle_start = time.time()
        self.snooze_until = 0
        self.forced_shown = False
        if self.force_back is not None:
            self.close_force(drank=True)
        if self.popup and self.popup.winfo_exists():
            self.close_popup(drank=True)

    def _tray_resume(self):
        self.paused_until = 0
        self.muted_date = None
        self.cycle_start = time.time()
        self.snooze_until = 0
        self.forced_shown = False
        self.draw_main(force=True)

    def _tray_autostart(self, enable):
        set_autostart(enable)
        if self.settings and self.settings.win.winfo_exists():
            self.settings.render()

    def _tick(self):
        try:
            # 兜底：强制提醒窗口被外部关掉（Alt+F4 / 任务管理器 / 快捷键），但对象引用还在，
            # 主页会一直卡在「该喝水了 · 强制提醒中」、计时也不重置；检测到已销毁就按关闭流程复位。
            if self.force_back is not None and not self.force_back.winfo_exists():
                self.close_force(drank=False)
            if self.confirm_card is not None and not self.confirm_card.winfo_exists():
                self.confirm_card = None
            self.poll_tray()
            self._roll_date()
            now = time.time()
            # 快捷键：Ctrl+Alt+W 记一口
            if getattr(self, "_hotkey_hit", False):
                self._hotkey_hit = False
                self._hotkey_sip()
            # 再点一次 exe：唤醒已有窗口（主页面拉出来）
            try:
                wk = globals().get("WAKE_HANDLE")
                if wk and ctypes.windll.kernel32.WaitForSingleObject(wk, 0) == 0:
                    self.restore()
            except Exception:
                pass
            if self.paused_until and now >= self.paused_until:
                self.paused_until = 0
                self.cycle_start = now
                self.snooze_until = 0
                self.forced_shown = False
            active = self.status()[1] == "ok"
            if self.cfg["idle_pause"] and active and idle_seconds() > 600:
                active = False
            if self.paused_until > now or self.muted_date == date.today() or not active:
                # 暂停 / 静音 / 非活跃时段：不计时，周期起点跟着走
                self.cycle_start = now
                self.snooze_until = 0
                self.forced_shown = False
            elif self.force_back is None:
                if now >= self.official_ts():
                    if not self.forced_shown:
                        if self.force_effective():
                            self.show_force()
                        elif self.pre_loop_active():
                            # 强制已关（或达标后停了强制）：到点只弹普通小卡，不做全屏打断，
                            # 之后继续按「稍后」节拍轻提醒，直到喝水/静音
                            self.forced_shown = True
                            if not (self.popup and self.popup.winfo_exists()):
                                if now - getattr(self, "_last_popup_ts", 0) >= 30:
                                    self.fire()
                                else:
                                    self.snooze_until = now + 60
                        else:
                            # 这一路提醒都停了：本周期不发，直接重新开始计时
                            self.cycle_start = now
                            self.snooze_until = 0
                            self.forced_shown = False
                    elif (self.forced_shown and not self.force_effective()
                          and self.pre_loop_active()
                          and self.snooze_until and now >= self.snooze_until):
                        # 到点之后仍靠小卡提醒的循环（强制提醒没在打断的情况下）
                        if not (self.popup and self.popup.winfo_exists()):
                            self.snooze_until = 0
                            self.fire()
                else:
                    # 延迟到点 → 再弹一次；提前提醒 → 从 pre_ts 起每分钟弹一次，直到强制时间到
                    if self.snooze_until and now >= self.snooze_until:
                        if not (self.popup and self.popup.winfo_exists()):
                            self.snooze_until = 0
                            if self.stop_pre():
                                self.hide_snooze_badge()   # 达标后已停提前提醒：延迟也一并取消
                            else:
                                self.fire()
                    elif (self.cfg.get("pre_enabled", True)
                          and not self.stop_pre()
                          and now >= self.pre_ts()
                          and not self.snooze_until
                          and (self.official_ts() - now) >= max(5, int(self.cfg.get("pre_card", 15) or 15))
                          and not (self.popup and self.popup.winfo_exists())):
                        self.fire()
            try:
                shown = (self.main.state() == "normal")
            except Exception:
                shown = True
            if shown:
                self.draw_main()
            if self.bubble_win and self.bubble_win.winfo_exists():
                self.draw_bubble()
            # 视力保护：开启后每隔 eye_min 全屏 60 秒；人离开超过 eye_idle_min 分钟就暂停计时（回来重新算）
            eye_idle = max(5, int(self.cfg.get("eye_idle_min", 30) or 30)) * 60
            if self.cfg.get("eye_care") and self.eye_win is None and idle_seconds() > eye_idle:
                self.eye_last = now
            if (self.cfg.get("eye_care") and self.eye_win is None
                    and self.force_back is None
                    and not (self.popup and self.popup.winfo_exists())
                    and now - self.eye_last >= int(self.cfg.get("eye_min", 60) or 60) * 60
                    and idle_seconds() <= eye_idle):
                self.show_eye_care()
        except Exception as e:
            log_err("tick", e)
        self.root.after(1000, self._tick)

    def quit(self):
        self.save()
        try:
            # 只有走到这里才写「已关闭」标记，守护任务看到它就不再拉起
            with open(STOPPED_FLAG, "w", encoding="utf-8") as f:
                f.write(datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
        except Exception as e:
            log_err("stopped_flag", e)
        try:
            # 退出后清掉守护计划任务，避免任务条目残留、空拉起
            remove_guard_task()
        except Exception:
            pass
        try:
            # 顺手把旁边的守护脚本也删掉，不留孤儿文件
            gp = guard_script_path()
            if os.path.exists(gp):
                os.remove(gp)
        except Exception:
            pass
        try:
            if self.tray:
                self.tray.remove()
        except Exception:
            pass
        try:
            self.root.destroy()
        except Exception:
            pass


# ---------------- 设置窗口
class Settings:
    W, H = 400, 676

    def __init__(self, app):
        self.app = app
        self.win = tk.Toplevel(app.root)
        self.win.overrideredirect(True)
        self.win.configure(bg=KEY)        # 底色用近黑 KEY：分层没生效时色键能把它抠掉，不露浅色块
        self.win.wm_attributes("-topmost", True)
        self.win.wm_attributes("-transparentcolor", KEY)
        self.label = tk.Label(self.win, bg=KEY, bd=0, highlightthickness=0)
        self.label.place(x=0, y=0, width=int(self.W * SCALE), height=int(self.H * SCALE))
        self.win._label = self.label      # _paint 靠这个属性贴图，缺了就会露黑底
        self.H = self._calc_h()           # 先算真实高度，别等首帧改尺寸（会跳位）
        self.cur_h = None
        self.base = make_card(self.W, self.H, 24, CARD_TOP, CARD_BOT)
        self.hover = None
        self.hits = {}
        self._drag = None
        self._saved_pos = None
        self.centered = True              # 默认居中，拖过之后就按用户拖的位置
        self.label.bind("<ButtonPress-1>", self.on_press)
        self.label.bind("<B1-Motion>", self.on_drag)
        self.label.bind("<ButtonRelease-1>", self.on_click)
        self.label.bind("<Motion>", self.on_motion)
        # 先在屏幕外显示并画好，再搬到中间（移动不重画，避免中间闪一下）
        sw, sh = app.root.winfo_screenwidth(), app.root.winfo_screenheight()
        x = max(10, (sw - int(self.W * SCALE)) // 2)
        y = max(20, (sh - int(self.H * SCALE)) // 2)
        self._saved_pos = (x, y)
        self.win.geometry("%dx%d+-4000+-4000" % (int(self.W * SCALE), int(self.H * SCALE)))
        self.win.deiconify()
        self.win.update_idletasks()
        self.render()
        self.win.geometry("%dx%d+%d+%d" % (int(self.W * SCALE), int(self.H * SCALE), x, y))
        self.win.update_idletasks()

    def place_now(self):
        """把窗口搬到最终位置并重画（分层位图是按窗口左上角贴的，位置变了必须重画）"""
        sw, sh = self.win.winfo_screenwidth(), self.win.winfo_screenheight()
        w, h = int(self.W * SCALE), int(self.H * SCALE)
        if getattr(self, "centered", True) or not self._saved_pos:
            x = max(10, (sw - w) // 2)
            y = max(20, (sh - h) // 2)
        else:
            x, y = self._saved_pos
        self._saved_pos = (x, y)
        self.win.geometry("%dx%d+%d+%d" % (w, h, x, y))
        self.win.update_idletasks()
        self.render()

    def rows(self):
        cfg = self.app.cfg
        return [
            ("interval", "强制提醒间隔", "%d 分钟" % cfg["interval"]),
            ("pre", "提前提醒", "%d 分钟" % int(cfg.get("pre_min", 5) or 5)),
            ("glass", "每杯容量", "%d ml" % cfg["glass"]),
            ("goal", "每日目标", "%d ml" % cfg["goal"]),
            ("nudge", "悬浮抖动提醒", NUDGE_OPTS[nudge_idx_of(cfg)]),
            ("bubble", "悬浮态设置", ""),
            ("eye", "视力保护间隔", "%d 分钟" % int(cfg.get("eye_min", 60) or 60)),
        ]

    def _calc_h(self):
        """设置页高度（按时段数 + 数值行数动态算，构造时就要用，避免首帧改尺寸导致窗口跳位）"""
        n = len(self.app.ranges())
        top = 132 + n * 40 + (38 if n < 4 else 4)
        rows_start = top + 12
        sw_start = rows_start + len(self.rows()) * 40 + 10
        return sw_start + 3 * 40 + 4 + 116

    def render(self):
        W = self.W
        ranges = self.app.ranges()
        n = len(ranges)
        top = 132 + n * 40 + (38 if n < 4 else 4)
        rows_start = top + 12
        ROW, SW = 40, 40
        sw_start = rows_start + len(self.rows()) * ROW + 10
        H = self._calc_h()
        if H != self.cur_h or getattr(self, "_th", None) is not NIGHT:
            self.cur_h = H
            self._th = NIGHT
            self.base = make_card(W, H, 24, CARD_TOP, CARD_BOT)
            if getattr(self, "centered", False):
                sw, sh = self.win.winfo_screenwidth(), self.win.winfo_screenheight()
                x = max(10, (sw - int(W * SCALE)) // 2)
                y = max(20, (sh - int(H * SCALE)) // 2)
            else:
                x, y = self.win.winfo_x(), self.win.winfo_y()
            self.win.geometry("%dx%d+%d+%d" % (int(W * SCALE), int(H * SCALE), x, y))
            self.label.place(x=0, y=0, width=int(W * SCALE), height=int(H * SCALE))
        p = P(self.base)
        p.rr((0.5, 0.5, W - 0.5, H - 0.5), 24, outline=BORDER, width=1)
        p.text(24, 38, "设置", 17, TEXT, "lm", True)
        p.hit("sh_title", (18, 22, 108, 52))
        p.text(24, 62, "改动即时保存 · 数据只存在本机", 9, MUTED, "lm")
        # 关闭按钮：圆底与 ✕ 同心，都是 W-32 / 34
        ccx, ccy = W - 32, 34
        if self.hover == "sh_close":
            p.ell(ccx, ccy, 13, fill=(224, 238, 252))
        else:
            p.ell(ccx, ccy, 13, fill=(235, 244, 253))
        p.hit("sh_close", (ccx - 15, ccy - 15, ccx + 15, ccy + 15))
        p.line([(ccx - 5, ccy - 5), (ccx + 5, ccy + 5)], ACCENT_DK if self.hover == "sh_close" else MUTED, 1.6)
        p.line([(ccx - 5, ccy + 5), (ccx + 5, ccy - 5)], ACCENT_DK if self.hover == "sh_close" else MUTED, 1.6)

        # ---- 提醒时段（多段）
        p.text(24, 92, "提醒时段", 10.2, TEXT, "lm", True)
        p.text(W - 24, 92, "最多 4 段 · 可跨夜", 8.4, (104, 134, 162), "rm")
        for i, (s, e) in enumerate(ranges):
            cy = 132 + i * 40
            p.rr((20, cy - 17, W - 20, cy + 17), 12, fill=(255, 255, 255),
                 outline=(226, 238, 250), width=1)
            p.text(32, cy, "时段%d" % (i + 1), 9.2, TEXT, "lm", True)
            for tag, val, x0 in (("s", s, 82), ("e", e, 200)):
                key = "r%d%s" % (i, tag)
                p.rr((x0, cy - 12, x0 + 24, cy + 12), 8,
                     fill=(232, 243, 255) if self.hover == key + "-" else (242, 248, 255),
                     outline=(205, 227, 248), width=1)
                p.text(x0 + 12, cy, "−", 11, ACCENT_DK, "mm", True)
                p.text(x0 + 51, cy, val, 9.2, TEXT, "mm", True)
                p.rr((x0 + 78, cy - 12, x0 + 102, cy + 12), 8,
                     fill=(232, 243, 255) if self.hover == key + "+" else (242, 248, 255),
                     outline=(205, 227, 248), width=1)
                p.text(x0 + 90, cy, "＋", 11, ACCENT_DK, "mm", True)
                p.hit(key + "-", (x0, cy - 14, x0 + 24, cy + 14))
                p.hit(key + "+", (x0 + 78, cy - 14, x0 + 102, cy + 14))
            p.text(192, cy, "~", 10, MUTED, "mm")
            if len(ranges) > 1:
                col = ACCENT_DK if self.hover == "r%dx" % i else (150, 176, 200)
                p.line([(324, cy - 5), (334, cy + 5)], col, 1.2)
                p.line([(334, cy - 5), (324, cy + 5)], col, 1.2)
                p.hit("r%dx" % i, (316, cy - 14, 342, cy + 14))
        if len(ranges) < 4:
            cy = 132 + len(ranges) * 40
            p.rr((20, cy - 15, W - 20, cy + 15), 11,
                 fill=(236, 246, 255) if self.hover == "radd" else (244, 250, 255),
                 outline=(205, 227, 248), width=1)
            p.text(W / 2, cy, "＋ 添加一个时段", 9.6, ACCENT_DK, "mm", True)
            p.hit("radd", (20, cy - 16, W - 20, cy + 16))
            cy_next = cy + 38
        else:
            cy_next = 132 + len(ranges) * 40 + 4

        # ---- 数值行
        y = sig_rows = top + 12
        rows = self.rows()
        for idx, (key, label, value) in enumerate(rows):
            p.text(24, y, label, 10.5, TEXT, "lm")
            if key in ("interval", "pre", "nudge", "bubble", "eye"):
                lw = p.tlen(label, 10.5)
                bx1 = 24 + lw + 9
                p.rr((bx1, y - 9, bx1 + 38, y + 9), 8,
                     fill=(226, 240, 255) if self.hover == key + "_set" else (244, 249, 255),
                     outline=(206, 228, 247), width=1)
                p.text(bx1 + 19, y, "设置", 7.4, ACCENT_DK, "mm", True)
                p.hit(key + "_set", (bx1, y - 11, bx1 + 38, y + 11))
            if key != "bubble":
                p.rr((W - 170, y - 15, W - 136, y + 15), 9,
                     fill=(232, 243, 255) if self.hover == key + "-" else (242, 248, 255),
                     outline=(199, 223, 246), width=1)
                p.text(W - 153, y, "−", 13, ACCENT_DK, "mm", True)
                fz = 9.5 if len(value) <= 6 else (8.6 if len(value) <= 8 else 7.8)
                p.text(W - 97, y, value, fz, TEXT, "mm", True)
                p.rr((W - 62, y - 15, W - 28, y + 15), 9,
                     fill=(232, 243, 255) if self.hover == key + "+" else (242, 248, 255),
                     outline=(199, 223, 246), width=1)
                p.text(W - 45, y, "＋", 13, ACCENT_DK, "mm", True)
                p.hit(key + "-", (W - 170, y - 17, W - 136, y + 17))
                p.hit(key + "+", (W - 62, y - 17, W - 28, y + 17))
            p.line([(24, y + 20), (W - 24, y + 20)], (232, 241, 250), 0.6)
            y += ROW

        # ---- 开关行
        y += 8
        for key, label in (("sound", "声音提醒"), ("idle_pause", "离开电脑自动暂停"),
                           ("autostart", "开机自动启动")):
            p.text(24, y, label, 10.5, TEXT, "lm")
            on = autostart_on() if key == "autostart" else bool(self.app.cfg[key])
            box = (W - 64, y - 13, W - 18, y + 13)
            p.rr(box, 13, fill=ACCENT if on else (218, 228, 240))
            p.ell(box[2] - 13 if on else box[0] + 13, y, 10, fill=current_on() if on else (255, 255, 255))
            p.hit(key, (box[0] - 10, y - 16, box[2] + 6, y + 16))
            p.line([(24, y + 20), (W - 24, y + 20)], (232, 241, 250), 0.6)
            y += SW

        # ---- 底部按钮：备份数据 / 重置今日 / 默认设置（三等分），最后一行「关闭本次运行」
        by1, by2 = H - 100, H - 64
        bw = (W - 48 - 24) / 3
        bx = [24, 24 + bw + 12, 24 + 2 * (bw + 12)]
        labels = [("backup", "备份数据"), ("reset", "重置今日"), ("default", "默认设置")]
        for i, (key, lab) in enumerate(labels):
            x0, x1 = bx[i], bx[i] + bw
            p.rr((x0, by1, x1, by2), 13,
                 fill=(232, 243, 255) if self.hover == key else (240, 247, 255),
                 outline=(199, 223, 246), width=1)
            p.text((x0 + x1) / 2, (by1 + by2) / 2, lab, 10, ACCENT_DK, "mm", True)
            p.hit(key, (x0, by1, x1, by2))

        cy1, cy2 = H - 56, H - 20
        p.rr((24, cy1, W - 24, cy2), 13,
             fill=(255, 236, 236) if self.hover == "quit" else (255, 246, 246),
             outline=(240, 205, 205), width=1)
        p.text(W / 2, (cy1 + cy2) / 2, "关闭本次运行（退出软件）", 10, (196, 78, 78), "mm", True)
        p.hit("quit", (24, cy1, W - 24, cy2))

        p.text(W / 2, H - 8, "按住拖动可移动窗口 · 改动即时保存", 7.8, (104, 134, 162), "mm")
        self.app._paint(self.win, p.result(W, H))
        self._photo = None
        self.hits = p.hits

    def edit_nudge_text(self):
        """自定义抖动提醒文案（统一样式的卡片窗口）"""
        return NudgeTextDialog(self)
        old = (self.app.cfg.get("nudge_text") or "").strip() or "点我一下，主动喝一口吧"
        win = tk.Toplevel(self.win)
        win.title("抖动提醒文字")
        win.configure(bg="#FFFFFF")
        win.attributes("-topmost", True)
        sw, sh = win.winfo_screenwidth(), win.winfo_screenheight()
        w0, h0 = 380, 176
        win.geometry("%dx%d+%d+%d" % (w0, h0, (sw - w0) // 2, (sh - h0) // 2))
        tk.Label(win, text="小水滴说话框里的那句话", bg="#FFFFFF", fg="#1E3A5F",
                 font=("Microsoft YaHei", 10)).place(x=22, y=18)
        ent = tk.Entry(win, bg="#FFFFFF", fg="#1E3A5F", insertbackground="#1E3A5F",
                       relief="solid", bd=1, font=("Microsoft YaHei", 11))
        ent.place(x=22, y=52, width=336, height=34)
        ent.insert(0, old)
        ent.focus_set()

        def save(_e=None):
            txt = ent.get().strip()[:24] or "点我一下，主动喝一口吧"
            self.app.cfg["nudge_text"] = txt
            self.app.save()
            win.destroy()
            self.render()

        def cancel(_e=None):
            win.destroy()

        tk.Button(win, text="保存", command=save, bg="#1C70E2", fg="#FFFFFF",
                  relief="flat", font=("Microsoft YaHei", 10)).place(x=22, y=118, width=160, height=36)
        tk.Button(win, text="取消", command=cancel, bg="#EDF4FE", fg="#1C70E2",
                  relief="flat", font=("Microsoft YaHei", 10)).place(x=198, y=118, width=160, height=36)
        win.bind("<Return>", save)
        win.bind("<Escape>", cancel)

    def open_backup(self):
        """备份数据：导出 / 导入（统一样式的卡片窗口）"""
        return BackupDialog(self)
        win = tk.Toplevel(self.win)
        win.title("备份数据")
        win.configure(bg="#FFFFFF")
        win.attributes("-topmost", True)
        sw, sh = win.winfo_screenwidth(), win.winfo_screenheight()
        w0, h0 = 400, 210
        win.geometry("%dx%d+%d+%d" % (w0, h0, (sw - w0) // 2, (sh - h0) // 2))
        tk.Label(win, text="导出的 zip 里包含设置、饮水记录、语录",
                 bg="#FFFFFF", fg="#7A90A8", font=("Microsoft YaHei", 9)).place(x=22, y=16)

        def export():
            path = filedialog.asksaveasfilename(
                parent=win, title="导出数据", defaultextension=".zip",
                initialfile="水叮咚备份_%s.zip" % datetime.now().strftime("%Y%m%d"))
            if not path:
                return
            try:
                import zipfile
                with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
                    for fn in ("config.json", "records.json", "phrases.json"):
                        fp = os.path.join(data_dir(), fn)
                        if os.path.exists(fp):
                            z.write(fp, fn)
                log_err("backup_export", Exception("ok %s" % path))
            except Exception as e:
                log_err("backup_export", e)

        def imp():
            path = filedialog.askopenfilename(parent=win, title="导入数据",
                                              filetypes=[("zip", "*.zip"), ("所有文件", "*.*")])
            if not path:
                return
            try:
                import zipfile
                with zipfile.ZipFile(path, "r") as z:
                    for fn in ("config.json", "records.json", "phrases.json"):
                        if fn in z.namelist():
                            with open(os.path.join(data_dir(), fn), "wb") as f:
                                f.write(z.read(fn))
                log_err("backup_import", Exception("ok %s" % path))
            except Exception as e:
                log_err("backup_import", e)
            win.destroy()
            self.win.destroy()
            self.app.quit()

        tk.Button(win, text="导出数据（保存 zip）", command=export, bg="#1C70E2", fg="#FFFFFF",
                  relief="flat", font=("Microsoft YaHei", 10)).place(x=22, y=54, width=356, height=46)
        tk.Button(win, text="导入数据（选 zip，会覆盖当前记录）", command=imp, bg="#EDF4FE", fg="#1C70E2",
                  relief="flat", font=("Microsoft YaHei", 10)).place(x=22, y=114, width=356, height=46)
        tk.Button(win, text="取消", command=win.destroy, bg="#F3F7FC", fg="#7A90A8",
                  relief="flat", font=("Microsoft YaHei", 9)).place(x=22, y=168, width=356, height=30)

    def on_motion(self, e):
        x, y = e.x / SCALE, e.y / SCALE
        h = None
        for name, box in self.hits.items():
            if box[0] <= x <= box[2] and box[1] <= y <= box[3]:
                h = name
        self.label.configure(cursor="hand2" if h else "")
        if h != self.hover:
            self.hover = h
            self.render()


    def on_press(self, e):
        self._drag = [e.x_root, e.y_root, self.win.winfo_x(), self.win.winfo_y(), False]

    def on_drag(self, e):
        if not self._drag:
            return
        dx, dy = e.x_root - self._drag[0], e.y_root - self._drag[1]
        if abs(dx) + abs(dy) > 4:
            self._drag[4] = True
            self.centered = False
            sw, sh = self.win.winfo_screenwidth(), self.win.winfo_screenheight()
            w, h = self.win.winfo_width(), self.win.winfo_height()
            x = max(60 - w, min(sw - 100, self._drag[2] + dx))
            y = max(0, min(sh - 90, self._drag[3] + dy))
            self.win.geometry("+%d+%d" % (x, y))

    def on_click(self, e):
        if self._drag and self._drag[4]:
            return
        x, y = e.x / SCALE, e.y / SCALE
        for name, box in self.hits.items():
            if box[0] <= x <= box[2] and box[1] <= y <= box[3]:
                self.action(name)
                return

    def action(self, name):
        cfg = self.app.cfg
        if name == "sh_title":
            # 隐藏入口：连续点「设置」标题 5 次 → 语录管理
            now = time.time()
            if now - getattr(self, "_title_ts", 0.0) <= 3.0:
                self._title_n = getattr(self, "_title_n", 1) + 1
            else:
                self._title_n = 1
            self._title_ts = now
            if self._title_n >= 5:
                self._title_n = 0
                self.app.open_hidden_panel()
            return
        if name == "sh_close":
            self.win.destroy()
            return
        if name == "quit":
            self.win.destroy()
            self.app.quit()
            return
        if name == "ntext":
            self.edit_nudge_text()
            return
        if name == "interval_set":
            return SubPanel(self, "force")
        if name == "pre_set":
            return SubPanel(self, "pre")
        if name == "nudge_set":
            return SubPanel(self, "nudge")
        if name == "bubble_set":
            return SubPanel(self, "bubble")
        if name == "eye_set":
            return SubPanel(self, "eye")
        if name == "backup":
            self.open_backup()
            return
        if name == "test":
            self.app.fire(force=True)
            return
        if name == "testforce":
            self.app.test_force()
            return
        if name == "testeye":
            self.app.show_eye_care()
            return
        if name == "testnudge":
            self.app.test_nudge()
            return
        if name == "reset":
            self.app.data.update({"intake": 0, "log": []})
            self.app.cycle_start = time.time()
            self.app.snooze_until = 0
            self.app.forced_shown = False
            self.app.save()
            self.app.draw_main(force=True)
            self.app.draw_bubble(force=True)
            return
        if name == "default":
            # 只重置提醒 / 功能项为出厂默认；保留主题、色调、水滴位置、预设色、自启意愿
            keep = {"night", "theme", "tint", "tint_presets", "pos", "bub_pos",
                    "bub_fold", "autostart_want", "ver", "force_autostart",
                    "tint_preset_hidden"}
            for k, v in DEFAULT_CFG.items():
                if k not in keep:
                    cfg[k] = v
            cfg.setdefault("nudge_jump", True)
            self.app.cycle_start = time.time()
            self.app.snooze_until = 0
            self.app.forced_shown = False
            self.app.eye_last = time.time()
            self.app._schedule_nudge()
            self.app.save()
            self.app.draw_main(force=True)
            self.app.draw_bubble(force=True)
            return
        if name == "radd":
            if len(cfg["ranges"]) < 4:
                last = cfg["ranges"][-1]
                s = parse_hm(last[1])
                if s >= 23 * 60:
                    s = 9 * 60
                cfg["ranges"].append([fmt_hm(s), fmt_hm(min(24 * 60 - 1, s + 120))])
            self.app.cycle_start = time.time()
        elif name.startswith("r") and name[1:2].isdigit():
            idx, kind = int(name[1]), name[2]
            rs = cfg["ranges"]
            if idx < len(rs):
                sm, em = parse_hm(rs[idx][0]), parse_hm(rs[idx][1])
                sign = 1 if name.endswith("+") else -1
                if kind == "s":
                    sm = (sm + sign * 15) % 1440
                    if sm == em:
                        sm = (sm + sign * 15) % 1440
                    rs[idx][0] = fmt_hm(sm)
                elif kind == "e":
                    em = (em + sign * 15) % 1440
                    if em == sm:
                        em = (em + sign * 15) % 1440
                    rs[idx][1] = fmt_hm(em)
                elif kind == "x":
                    rs.pop(idx)
                    if not rs:
                        cfg["ranges"] = [["09:00", "22:00"]]
            self.app.cycle_start = time.time()
        elif name in ("sound", "idle_pause", "eye_care"):
            cfg[name] = not cfg[name]
            if name == "eye_care":
                self.app.eye_last = time.time()
                if not cfg[name]:
                    self.app.close_eye()
        elif name == "autostart":
            want = not autostart_on()
            set_autostart(want)
            self.app.cfg["autostart_want"] = want     # 记下用户意愿，启动项丢了也不会被自动补回来
            self.app.save()
            if want:
                self.app.after(0, ensure_guard_task)
            else:
                self.app.after(0, remove_guard_task)
        elif name.endswith("+") or name.endswith("-"):
            sign = 1 if name.endswith("+") else -1
            base = name[:-1]
            if base == "interval":
                cfg["interval"] = max(15, min(240, cfg["interval"] + sign * 5))
                cfg["pre_min"] = min(int(cfg.get("pre_min", 5) or 5), cfg["interval"] - 1)
            elif base == "pre":
                hi = max(1, int(cfg["interval"]) - 1)
                cfg["pre_min"] = max(1, min(hi, int(cfg.get("pre_min", 5) or 5) + sign))
            elif base == "eye":
                cfg["eye_min"] = max(20, min(240, int(cfg.get("eye_min", 60) or 60) + sign * 10))
                if cfg.get("eye_care"):
                    self.app.eye_last = time.time()
            elif base == "glass":
                cfg["glass"] = max(50, min(600, cfg["glass"] + sign * 50))
            elif base == "goal":
                cfg["goal"] = max(500, min(6000, cfg["goal"] + sign * 100))
            elif base == "nudge":
                cfg["nudge_idx"] = (nudge_idx_of(cfg) + sign) % NUDGE_N   # 10 档循环，30 之后再 + 回到第一档
                cfg["nudge_interval"] = 0
                self.app._schedule_nudge()          # 立刻按新间隔重排
            elif base == "nudge_hold_jump":
                cfg["nudge_jump_secs"] = max(1, min(60, int(cfg.get("nudge_jump_secs", 2) or 2) + sign))
            elif base == "nudge_hold_shake":
                cfg["nudge_shake_secs"] = max(1, min(60, int(cfg.get("nudge_shake_secs", 8) or 8) + sign))
            if base == "interval":
                self.app.cycle_start = time.time()
                self.app.snooze_until = 0
                self.app.forced_shown = False
        self.app.save()
        self.app.draw_main(force=True)
        self.render()


class HiddenPanel:
    """隐藏页面（设置标题连点 5 次）：测试按钮 + 语录管理入口"""
    W, H = 360, 470

    def __init__(self, app):
        self.app = app
        self.win = tk.Toplevel(app.root)
        self.win.overrideredirect(True)
        self.win.configure(bg=KEY)        # 底色用近黑 KEY：分层没生效时色键能抠掉，不露浅色块
        self.win.wm_attributes("-topmost", True)
        self.win.wm_attributes("-transparentcolor", KEY)
        self.label = tk.Label(self.win, bg=KEY, bd=0, highlightthickness=0)
        self.label.place(x=0, y=0, width=int(self.W * SCALE), height=int(self.H * SCALE))
        self.win._label = self.label
        sw, sh = app.root.winfo_screenwidth(), app.root.winfo_screenheight()
        self.win.geometry("%dx%d+%d+%d" % (int(self.W * SCALE), int(self.H * SCALE),
                                           max(10, (sw - int(self.W * SCALE)) // 2),
                                           max(20, (sh - int(self.H * SCALE)) // 2)))
        self.base = make_card(self.W, self.H, 24, CARD_TOP, CARD_BOT)
        self.hover = None
        self.hits = {}
        self.label.bind("<Button-1>", self.on_click)
        self.label.bind("<Motion>", self.on_motion)
        # 可拖动：按住标题区移动整张卡；点哪儿都把隐藏页提到最上层
        self.win.bind("<ButtonPress-1>", self._drag_start)
        self.win.bind("<B1-Motion>", self._drag_move)
        self.win.bind("<Button-1>", lambda e: self.win.lift(), add="+")
        self._drag_off = None
        # 先在屏幕外显示并画好，再搬回中间：屏幕外那段没人看见，搬回来是整张现成的卡片
        sw, sh = self.win.winfo_screenwidth(), self.win.winfo_screenheight()
        w, h = int(self.W * SCALE), int(self.H * SCALE)
        self.win.geometry("%dx%d+-4000+-4000" % (w, h))
        self.win.deiconify()
        self.win.update_idletasks()
        self.render()
        self.win.geometry("%dx%d+%d+%d" % (w, h, max(10, (sw - w) // 2), max(20, (sh - h) // 2)))
        self.win.update_idletasks()
        try:
            self.win.lift()
            self.win.wm_attributes("-topmost", True)
        except Exception:
            pass

    def _drag_start(self, e):
        if e.y <= int(76 * SCALE):          # 只在标题区起拖，避免和按钮点击冲突
            self._drag_off = (e.x_root - self.win.winfo_x(), e.y_root - self.win.winfo_y())

    def _drag_move(self, e):
        if not self._drag_off:
            return
        x = e.x_root - self._drag_off[0]
        y = e.y_root - self._drag_off[1]
        self.win.geometry("+%d+%d" % (x, y))

    def render(self):
        W, H = self.W, self.H
        if getattr(self, "_th", None) is not NIGHT:
            self._th = NIGHT
            self.base = make_card(W, H, 24, CARD_TOP, CARD_BOT)
        p = P(self.base)
        p.rr((0.5, 0.5, W - 0.5, H - 0.5), 24, outline=BORDER, width=1)
        p.text(24, 38, "隐藏页面", 15, TEXT, "lm", True)
        p.text(24, 62, "测试用 · 设置标题连点 5 次进入", 8.6, MUTED, "lm")
        ccx, ccy = W - 32, 34
        p.ell(ccx, ccy, 13, fill=(224, 238, 252) if self.hover == "hclose" else (235, 244, 253))
        p.hit("hclose", (ccx - 16, ccy - 16, ccx + 16, ccy + 16))
        p.line([(ccx - 5, ccy - 5), (ccx + 5, ccy + 5)], ACCENT_DK, 1.6)
        p.line([(ccx - 5, ccy + 5), (ccx + 5, ccy - 5)], ACCENT_DK, 1.6)

        items = (("test", "测试提醒", ACCENT, current_on()),
                 ("testforce", "测试强制提醒", (240, 247, 255), ACCENT_DK),
                 ("testeye", "测试视力保护", (240, 250, 244), (40, 118, 92)),
                 ("testnudge", "测试抖动提醒", (240, 247, 255), ACCENT_DK),
                 ("phrases", "语录管理", (240, 247, 255), ACCENT_DK))
        y0 = 96
        for key, txt, bg, fg in items:
            y1, y2 = y0, y0 + 44
            hov = self.hover == key
            p.rr((24, y1, W - 24, y2), 13,
                 fill=(28, 112, 226) if (hov and key == "test") else
                 ((228, 239, 253) if hov else bg),
                 outline=None if key == "test" else (199, 223, 246), width=1)
            p.text(W / 2, (y1 + y2) / 2, txt, 10.2, fg, "mm", True)
            p.hit(key, (24, y1, W - 24, y2))
            y0 += 56

        p.rr((24, H - 62, W - 24, H - 26), 13,
             fill=(255, 236, 236) if self.hover == "hclose2" else (255, 246, 246),
             outline=(240, 205, 205), width=1)
        p.text(W / 2, H - 44, "关闭这个页面", 9.6, (196, 78, 78), "mm", True)
        p.hit("hclose2", (24, H - 62, W - 24, H - 26))

        self.app._paint(self.win, p.result(W, H))

        self._photo = None
        self.hits = p.hits

    def on_motion(self, e):
        x, y = e.x / SCALE, e.y / SCALE
        h = None
        for name, box in self.hits.items():
            if box[0] <= x <= box[2] and box[1] <= y <= box[3]:
                h = name
        self.label.configure(cursor="hand2" if h else "")
        if h != self.hover:
            self.hover = h
            self.render()

    def on_click(self, e):
        x, y = e.x / SCALE, e.y / SCALE
        for name, box in self.hits.items():
            if box[0] <= x <= box[2] and box[1] <= y <= box[3]:
                self.action(name)
                return

    def action(self, name):
        a = self.app
        if name in ("hclose", "hclose2"):
            self.win.destroy()
            return
        if name == "test":
            a.fire(force=True)
        elif name == "testforce":
            a.test_force()
        elif name == "testeye":
            a.show_eye_care()
        elif name == "testnudge":
            a.test_nudge()
        elif name == "phrases":
            a.open_phrases()


class SubPanel:
    """设置行后面的「设置」小按钮打开的子面板（提前提醒 / 悬浮抖动提醒）"""
    W = 392

    def __init__(self, settings, kind):
        self.st = settings
        self.app = settings.app
        self.kind = kind
        if kind == "force":
            self.title = "强制提醒"
            self.sub = "到点仍没喝水时的全屏打断提醒"
            self.specs = []
            self.switches = [("force_enabled", "启用强制提醒", True),
                             ("stop_at_goal_force", "达标后停止提醒", True)]
            self.has_text = False
        elif kind == "pre":
            self.title = "提前提醒"
            self.sub = "强制提醒前先弹小卡，每分钟一次，直到强制时间到"
            self.specs = [("pre_card", "卡片停留", 5, 5, 180, "秒")]
            self.switches = [("pre_enabled", "启用提前提醒", True),
                             ("stop_at_goal_pre", "达标后停止提醒", True)]
            self.has_text = False
        elif kind == "eye":
            self.title = "视力保护"
            self.sub = "全屏护眼的节奏，以及人离开多久算暂停"
            self.specs = [("eye_min", "护眼间隔", 10, 20, 240, "分钟"),
                          ("eye_idle_min", "离开多久停表", 5, 5, 120, "分钟")]
            self.switches = [("eye_care", "启用视力保护", True)]
            self.has_text = False
        elif kind == "bubble":
            self.title = "悬浮态设置"
            self.sub = "小水滴的外观与提醒行为"
            self.specs = []
            self.switches = [("fold_bubbles", "折叠态气泡", True),
                             ("snooze_badge", "延迟提醒标签", True),
                             ("nudge_jump", "跳动提醒", True)]
            self.has_text = False
        else:
            self.title = "悬浮抖动提醒"
            self.sub = "小水滴抖动时的气泡、点一下的卡片，节奏都在这里"
            self.specs = [("nudge_jump_secs", "跳动气泡停留", 1, 2, 60, "秒"),
                          ("nudge_shake_secs", "抖动气泡停留", 1, 8, 60, "秒"),
                          ("tap_secs", "点一下的卡片停留", 1, 2, 60, "秒")]
            self.switches = [("nudge_enabled", "启用悬浮抖动提醒", True),
                             ("stop_at_goal_nudge", "达标后停止提醒", True)]
            self.has_text = True
        r0, rh = 96, 42
        nrows = len(self.specs) + len(self.switches) + (1 if self.has_text else 0)
        self.rows_y = r0
        self.close_y1 = r0 + nrows * rh + 16
        self.H = self.close_y1 + 34 + 16
        self.hover = None
        self.hits = {}
        self.win = tk.Toplevel(settings.win)
        self.win.overrideredirect(True)
        self.win.configure(bg=KEY)
        self.win.wm_attributes("-transparentcolor", KEY)
        self.win.wm_attributes("-topmost", True)
        self.label = tk.Label(self.win, bg=KEY, bd=0, highlightthickness=0)
        self.label.place(x=0, y=0, width=int(self.W * SCALE), height=int(self.H * SCALE))
        self.win._label = self.label
        sw, sh = self.win.winfo_screenwidth(), self.win.winfo_screenheight()
        x = max(10, (sw - int(self.W * SCALE)) // 2 + 40)
        y = max(20, (sh - int(self.H * SCALE)) // 2 + 40)
        self.win.geometry("%dx%d+%d+%d" % (int(self.W * SCALE), int(self.H * SCALE), x, y))
        self.base = make_card(self.W, self.H, 24, CARD_TOP, CARD_BOT)
        self.label.bind("<Button-1>", self.on_click)
        self.label.bind("<Motion>", self.on_motion)
        self.render()

    def val(self, key, step, lo, hi, unit):
        cfg = self.app.cfg
        dflt = DEFAULT_CFG.get(key, lo)
        cur = int(cfg.get(key, dflt) or dflt)
        return "%d %s" % (cur, unit), step, lo, hi

    def render(self):
        W, H = self.W, self.H
        if getattr(self, "_th", None) is not NIGHT:
            self._th = NIGHT
            self.base = make_card(W, H, 24, CARD_TOP, CARD_BOT)
        p = P(self.base)
        p.rr((0.5, 0.5, W - 0.5, H - 0.5), 24, outline=BORDER, width=1)
        p.text(24, 38, self.title, 14, TEXT, "lm", True)
        p.text(24, 64, self.sub, 8.4, MUTED, "lm")
        y = self.rows_y
        for key, label, step, lo, hi, unit in self.specs:
            txt, _, _, _ = self.val(key, step, lo, hi, unit)
            p.text(22, y, label, 10.2, TEXT, "lm")
            p.rr((W - 168, y - 14, W - 136, y + 14), 9,
                 fill=(232, 243, 255) if self.hover == key + "-" else (242, 248, 255),
                 outline=(199, 223, 246), width=1)
            p.text(W - 152, y, "−", 12.5, ACCENT_DK, "mm", True)
            p.text(W - 100, y, txt, 9.2, TEXT, "mm", True)
            p.rr((W - 62, y - 14, W - 30, y + 14), 9,
                 fill=(232, 243, 255) if self.hover == key + "+" else (242, 248, 255),
                 outline=(199, 223, 246), width=1)
            p.text(W - 46, y, "＋", 12.5, ACCENT_DK, "mm", True)
            p.hit(key + "-", (W - 168, y - 16, W - 136, y + 16))
            p.hit(key + "+", (W - 62, y - 16, W - 30, y + 16))
            p.line([(22, y + 21), (W - 22, y + 21)], (232, 241, 250), 0.6)
            y += 42
        for key, label, dflt in self.switches:
            on = bool(self.app.cfg.get(key, dflt))
            p.text(22, y, label, 10.2, TEXT, "lm")
            box = (W - 64, y - 13, W - 18, y + 13)
            p.rr(box, 13, fill=ACCENT if on else (218, 228, 240))
            p.ell(box[2] - 13 if on else box[0] + 13, y, 10,
                  fill=current_on() if on else (255, 255, 255))
            p.hit(key, (box[0] - 10, y - 16, box[2] + 6, y + 16))
            p.line([(22, y + 21), (W - 22, y + 21)], (232, 241, 250), 0.6)
            y += 42
        if self.has_text:
            ntxt = (self.app.cfg.get("nudge_text") or "").strip() or "点我一下，主动喝一口吧"
            p.text(22, y, "抖动提醒文字", 10.2, TEXT, "lm")
            show = ntxt if len(ntxt) <= 9 else ntxt[:8] + "…"
            p.text(W - 96, y, show, 8.4, MUTED, "rm")
            p.rr((W - 84, y - 13, W - 22, y + 13), 9,
                 fill=(226, 240, 255) if self.hover == "ntext" else (242, 249, 255),
                 outline=(199, 223, 246), width=1)
            p.text(W - 53, y, "编辑", 8.8, ACCENT_DK, "mm", True)
            p.hit("ntext", (W - 88, y - 15, W - 22, y + 15))
        # 关闭
        y1, y2 = self.close_y1, self.close_y1 + 34
        p.rr((22, y1, W - 22, y2), 12,
             fill=(232, 243, 255) if self.hover == "cls" else (242, 248, 255),
             outline=(199, 223, 246), width=1)
        p.text(W / 2, (y1 + y2) / 2, "关闭", 9.6, ACCENT_DK, "mm", True)
        p.hit("cls", (22, y1, W - 22, y2))
        p.text(W / 2, H - 10, "改动即时保存", 7.6, (104, 134, 162), "mm")
        self.app._paint(self.win, p.result(W, H))
        self._photo = None
        self.hits = p.hits

    def on_motion(self, e):
        x, y = e.x / SCALE, e.y / SCALE
        h = None
        for name, box in self.hits.items():
            if box[0] <= x <= box[2] and box[1] <= y <= box[3]:
                h = name
        self.label.configure(cursor="hand2" if h else "")
        if h != self.hover:
            self.hover = h
            self.render()

    def on_click(self, e):
        x, y = e.x / SCALE, e.y / SCALE
        for name, box in self.hits.items():
            if box[0] <= x <= box[2] and box[1] <= y <= box[3]:
                self.action(name)
                return

    def action(self, name):
        if name == "cls":
            self.close()
            return
        if name == "ntext":
            NudgeTextDialog(self.st)
            return
        sw_map = {k: d for k, _, d in self.switches}
        if name in sw_map:
            a = self.app
            a.cfg[name] = not bool(a.cfg.get(name, sw_map[name]))
            if name == "eye_care":
                a.eye_last = time.time()
                if not a.cfg[name]:
                    a.close_eye()
            elif name == "nudge_jump":
                a._schedule_nudge()
            elif name == "snooze_badge":
                if not a.cfg[name]:
                    a.hide_snooze_badge()
                elif a.snooze_until and a.snooze_until > time.time():
                    a.show_snooze_badge()
            elif name == "fold_bubbles" and a.fold:
                a.draw_bubble(force=True)
            elif name == "nudge_enabled":
                if a.cfg[name]:
                    a._schedule_nudge()
                else:
                    try:
                        if getattr(a, "_nudge_job", None):
                            a.root.after_cancel(a._nudge_job)
                        a._nudge_job = None
                    except Exception:
                        pass
            elif name.startswith("stop_at_goal_"):
                # 达标后停止：打开且此刻已达标时，正在弹的小卡和延迟都收掉，立即生效
                if a.cfg[name] and a.goal_reached():
                    a.snooze_until = 0
                    a.hide_snooze_badge()
                    if (getattr(a, "popup", None) and a.popup.winfo_exists()
                            and time.time() < a.official_ts()):
                        a.close_popup(snooze=False)
            a.save()
            self.st.render()
            self.render()
            return
        if not (name.endswith("+") or name.endswith("-")):
            return
        sign = 1 if name.endswith("+") else -1
        key = name[:-1]
        for k, label, step, lo, hi, unit in self.specs:
            if k != key:
                continue
            cur = int(self.app.cfg.get(k, lo) or lo)
            self.app.cfg[k] = max(lo, min(hi, cur + sign * step))
        self.app.save()
        self.st.render()
        self.render()

    def close(self):
        try:
            self.win.destroy()
        except Exception:
            pass
        self.st.render()


class ColorPanel:
    """色盘：PS 那种「饱和度-明度方块 + 色带」，选完整套 UI 跟着变"""
    W, H = 388, 466
    SV = (24, 84, 252, 286)          # 方块
    HB = (266, 84, 290, 286)         # 色带

    def __init__(self, app):
        self.app = app
        self.win = tk.Toplevel(app.root)
        self.win.overrideredirect(True)
        self.win.configure(bg=KEY)        # 底色用近黑 KEY，分层没生效时色键能抠掉，不露浅色块
        self.win.wm_attributes("-topmost", True)
        self.win.wm_attributes("-transparentcolor", KEY)
        self.label = tk.Label(self.win, bg=KEY, bd=0, highlightthickness=0)
        self.label.place(x=0, y=0, width=int(self.W * SCALE), height=int(self.H * SCALE))
        self.win._label = self.label
        cur = TINT or HEX_DAY
        hh, ss, vv = colorsys.rgb_to_hsv(*[c / 255.0 for c in cur])
        self.hue, self.s, self.v = hh * 360.0, ss, vv
        self.hover = None
        self.mode = None
        self.hits = {}
        self._sv_cache = (None, None)
        self._hue_cache = None
        self.base = make_card(self.W, self.H, 24, CARD_TOP, CARD_BOT)
        sw, sh = self.win.winfo_screenwidth(), self.win.winfo_screenheight()
        try:                     # 贴着主卡左边显示，主卡在屏幕左侧时改到右边
            mx, my = app.main.winfo_x(), app.main.winfo_y()
        except Exception:
            mx, my = (sw - int(self.W * SCALE)) // 2, 120
        x = mx - int(self.W * SCALE) - 12
        if x < 12:
            x = min(sw - int(self.W * SCALE) - 12, mx + int(344 * SCALE) + 12)
        y = max(12, min(sh - int(self.H * SCALE) - 12, my))
        w, h = int(self.W * SCALE), int(self.H * SCALE)
        # 先在屏幕外显示并画好，再搬回目标位置：避免首帧露出底色/黑角
        self.win.geometry("%dx%d+-4000+-4000" % (w, h))
        self.win.deiconify()
        self.win.update_idletasks()
        self.label.bind("<ButtonPress-1>", self.on_press)
        self.label.bind("<B1-Motion>", self.on_drag)
        self.label.bind("<ButtonRelease-1>", self.on_release)
        self.label.bind("<Motion>", self.on_motion)
        self.label.bind("<Button-3>", self.on_right)
        self.win.bind("<Escape>", lambda e: self.close())
        self.render()
        self.win.geometry("%dx%d+%d+%d" % (w, h, x, y))
        self.win.update_idletasks()
        try:
            self.win.lift()
            self.win.wm_attributes("-topmost", True)
        except Exception:
            pass

    # ---- 颜色换算
    def rgb(self):
        r, g, b = colorsys.hsv_to_rgb(self.hue / 360.0, self.s, self.v)
        return (int(round(r * 255)), int(round(g * 255)), int(round(b * 255)))

    def hexs(self):
        return "#%02X%02X%02X" % self.rgb()

    def presets(self):
        out = [HEX_DAY_HEX]          # 默认蓝固定第一，右键不可删
        hidden = {str(x).strip().upper() for x in (self.app.cfg.get("tint_preset_hidden") or [])}
        for h in (self.app.cfg.get("tint_presets") or []):
            hx = str(h).strip().upper()
            if hx and hx.startswith("#") and len(hx) == 7 and hx not in out and hx not in hidden:
                out.append(hx)
        for h in TINT_PRESETS:
            hu = h.upper()
            if hu not in out and hu not in hidden:
                out.append(hu)
        return out[:16]

    def _remove_preset(self, hx):
        """右键删除预设；默认蓝固定不可删。自定义从清单移除，内置记入隐藏清单。"""
        hx = hx.upper()
        if hx == HEX_DAY_HEX:
            return
        lst = [str(x).upper() for x in (self.app.cfg.get("tint_presets") or [])]
        if hx in lst:
            lst = [x for x in lst if x != hx]
            self.app.cfg["tint_presets"] = lst
        hidden = {str(x).strip().upper() for x in (self.app.cfg.get("tint_preset_hidden") or [])}
        if hx in {h.upper() for h in TINT_PRESETS} and hx not in hidden:
            hidden.add(hx)
            self.app.cfg["tint_preset_hidden"] = sorted(hidden)
        self.app.save()
        self.render()

    # ---- 两张渐变图
    def _sv_image(self):
        w, h = int((self.SV[2] - self.SV[0]) * RS), int((self.SV[3] - self.SV[1]) * RS)
        key = (round(self.hue, 1), w, h)
        if self._sv_cache[0] == key and self._sv_cache[1] is not None:
            return self._sv_cache[1]
        hue_rgb = tuple(int(c * 255) for c in colorsys.hsv_to_rgb(self.hue / 360.0, 1, 1))
        white = Image.new("RGB", (w, h), (255, 255, 255))
        black = Image.new("RGB", (w, h), (0, 0, 0))
        hue_img = Image.new("RGB", (w, h), hue_rgb)
        # 水平方向：左白(饱和 0) → 右纯彩(饱和 1)；垂直方向：上彩(明度 1) → 下黑(明度 0)
        vert = Image.linear_gradient("L").resize((w, h))            # 上 0 / 下 255
        horiz = ImageOps.invert(Image.linear_gradient("L").rotate(-90, expand=True).resize((w, h)))
        sat = Image.composite(hue_img, white, horiz)               # 左白 右彩
        img = Image.composite(black, sat, vert)                    # 上彩 下黑
        mask = Image.new("L", (w, h), 0)
        ImageDraw.Draw(mask).rounded_rectangle([0, 0, w - 1, h - 1], 6 * RS, fill=255)
        img = img.convert("RGBA")
        img.putalpha(mask)
        self._sv_cache = (key, img)
        return img

    def _hue_image(self):
        w, h = int((self.HB[2] - self.HB[0]) * RS), int((self.HB[3] - self.HB[1]) * RS)
        if self._hue_cache is not None:
            return self._hue_cache
        img = Image.new("RGB", (w, h))
        d = ImageDraw.Draw(img)
        for i in range(h):
            cc = colorsys.hsv_to_rgb((i / float(max(1, h - 1))), 0.92, 1.0)
            d.line([(0, i), (w, i)], fill=(int(cc[0] * 255), int(cc[1] * 255), int(cc[2] * 255)))
        mask = Image.new("L", (w, h), 0)
        ImageDraw.Draw(mask).rounded_rectangle([0, 0, w - 1, h - 1], 5 * RS, fill=255)
        img = img.convert("RGBA")
        img.putalpha(mask)
        self._hue_cache = img
        return img

    # ---- 画
    def render(self):
        W, H = self.W, self.H
        # 色盘面板外壳跟随当前主题；SV 方块 / 色相条是全彩色，不能整体过 themed（会被误染色）
        pal = None if NIGHT else active_palette()

        def C(key, default):
            return pal[key] if pal else default

        p = P(make_card(self.W, self.H, 24, C("top", CARD_TOP), C("bot", CARD_BOT)))
        p.rr((0.5, 0.5, W - 0.5, H - 0.5), 24, outline=C("border", BORDER), width=1)
        p.text(24, 36, "整体色调", 14, C("text", TEXT), "lm", True)
        p.text(24, 60, "在方块里拖动选深浅，在色带里选色相；改完立刻生效", 8.2, C("muted", MUTED), "lm")
        # 右上角 ×
        p.line([(W - 32, 30), (W - 22, 40)], C("dk", ACCENT_DK) if self.hover == "x" else C("muted", MUTED), 1.4)
        p.line([(W - 22, 30), (W - 32, 40)], C("dk", ACCENT_DK) if self.hover == "x" else C("muted", MUTED), 1.4)
        p.hit("x", (W - 40, 22, W - 14, 48))

        p.img.paste(self._sv_image(), (int(self.SV[0] * RS), int(self.SV[1] * RS)),
                    self._sv_image())
        p.rr((self.SV[0] - 0.5, self.SV[1] - 0.5, self.SV[2] + 0.5, self.SV[3] + 0.5), 6,
             outline=C("border", (186, 214, 240)), width=1)
        p.img.paste(self._hue_image(), (int(self.HB[0] * RS), int(self.HB[1] * RS)),
                    self._hue_image())
        p.rr((self.HB[0] - 0.5, self.HB[1] - 0.5, self.HB[2] + 0.5, self.HB[3] + 0.5), 5,
             outline=C("border", (186, 214, 240)), width=1)

        cur = self.rgb()
        p.rr((302, 84, 354, 136), 12, fill=cur, outline=C("border", (186, 214, 240)), width=1, raw=True)
        p.text(328, 150, self.hexs(), 8.4, C("text", TEXT), "mm", True)
        p.text(328, 166, "当前", 7.4, C("muted", MUTED), "mm")

        # 方块里的取色点 + 色带上的刻度
        sx = self.SV[0] + self.s * (self.SV[2] - self.SV[0])
        sy = self.SV[1] + (1 - self.v) * (self.SV[3] - self.SV[1])
        p.ell(sx, sy, 5.0, fill=cur, outline=(255, 255, 255), width=1.8)
        p.ell(sx, sy, 5.0, outline=(30, 52, 74), width=0.7)
        hy = self.HB[1] + (self.hue / 360.0) * (self.HB[3] - self.HB[1])
        p.line([(self.HB[0] - 3, hy), (self.HB[2] + 3, hy)], (255, 255, 255), 2.6)
        p.line([(self.HB[0] - 3, hy), (self.HB[2] + 3, hy)], (30, 52, 74), 0.8)

        p.text(24, 306, "预设色", 9.6, C("text", TEXT), "lm", True)
        p.text(74, 306, "点一下直接用；「存为预设色」把当前色加进来", 7.6, C("muted", MUTED), "lm")
        for i, hx in enumerate(self.presets()):
            row, col = divmod(i, 8)
            x1 = 24 + col * 32
            y1 = 322 + row * 32
            p.rr((x1, y1, x1 + 26, y1 + 26), 8, fill=hex_rgb(hx) or cur, outline=C("border", (190, 216, 242)), width=1, raw=True)
            if hx.upper() == self.hexs():
                p.check(x1 + 13, y1 + 13, 9.5, (255, 255, 255), 1.8)
            p.hit("p%d" % i, (x1, y1, x1 + 26, y1 + 26))

        y1, y2 = 392, 426
        p.rr((24, y1, 186, y2), 12,
             fill=C("bot", (226, 240, 255)) if self.hover == "save" else C("soft", (242, 248, 255)),
             outline=C("border", (199, 223, 246)), width=1)
        p.text(105, (y1 + y2) / 2, "存为预设色", 9.4, C("dk", ACCENT_DK), "mm", True)
        p.hit("save", (24, y1, 186, y2))
        p.rr((202, y1, 364, y2), 12, fill=C("dk", ACCENT_DK) if self.hover == "ok" else C("accent", ACCENT))
        p.text(283, (y1 + y2) / 2, "完成", 9.8, current_on(), "mm", True)
        p.hit("ok", (202, y1, 364, y2))

        p.text(24, 446, "松手即保存，下次打开还是这个色", 7.4, C("muted", MUTED), "lm")
        p.text(W - 24, 446, "恢复默认蓝", 7.8, C("dk", ACCENT_DK) if self.hover == "reset" else C("muted", MUTED), "rm")
        p.hit("reset", (W - 104, 436, W - 18, 456))

        self.app._paint(self.win, p.result(W, H), apply_tint=False)
        self.hits = p.hits

    # ---- 鼠标
    def _in(self, box, x, y):
        return box[0] <= x <= box[2] and box[1] <= y <= box[3]

    def on_press(self, e):
        x, y = e.x / SCALE, e.y / SCALE
        if self._in(self.SV, x, y):
            self.mode = "sv"
            self._pick(x, y)
            return
        if self._in(self.HB, x, y):
            self.mode = "hue"
            self._pick(x, y)
            return
        self.mode = None
        for name, box in self.hits.items():
            if self._in(box, x, y):
                self.action(name)
                return

    def on_right(self, e):
        x, y = e.x / SCALE, e.y / SCALE
        for name, box in self.hits.items():
            if self._in(box, x, y) and name.startswith("p"):
                idx = int(name[1:])
                lst = self.presets()
                if idx < len(lst):
                    self._remove_preset(lst[idx])
                return

    def on_drag(self, e):
        if self.mode:
            self._pick(e.x / SCALE, e.y / SCALE)

    def on_release(self, e):
        if self.mode:
            self.mode = None
            self.app.apply_tint(self.rgb(), save=True)

    def on_motion(self, e):
        x, y = e.x / SCALE, e.y / SCALE
        h = None
        for name, box in self.hits.items():
            if self._in(box, x, y):
                h = name
        self.label.configure(cursor="hand2" if h else ("" if not (
            self._in(self.SV, x, y) or self._in(self.HB, x, y)) else "crosshair"))
        if h != self.hover:
            self.hover = h
            self.render()

    def _pick(self, x, y):
        if self.mode == "sv":
            w = self.SV[2] - self.SV[0]
            hh = self.SV[3] - self.SV[1]
            self.s = max(0.0, min(1.0, (x - self.SV[0]) / w))
            self.v = max(0.0, min(1.0, 1 - (y - self.SV[1]) / hh))
        else:
            hh = self.HB[3] - self.HB[1]
            self.hue = max(0.0, min(359.9, (y - self.HB[1]) / hh * 360.0))
        now = time.time()
        if self.mode and now - getattr(self, "_last_pick", 0) < 0.028:
            return
        self._last_pick = now
        self.app.apply_tint(self.rgb(), quick=bool(self.mode))

    def action(self, name):
        if name == "x":
            self.close()
            return
        if name == "ok":
            self.app.apply_tint(self.rgb(), save=True)
            self.close()
            return
        if name == "reset":
            self.app.apply_tint(None, save=True)
            hh, ss, vv = colorsys.rgb_to_hsv(*[c / 255.0 for c in HEX_DAY])
            self.hue, self.s, self.v = hh * 360.0, ss, vv
            self.render()
            return
        if name == "save":
            hx = self.hexs()
            if hx != HEX_DAY_HEX:
                lst = self.app.cfg.get("tint_presets") or []
                lst = [str(x).upper() for x in lst]
                if hx not in lst:
                    lst.append(hx)
                self.app.cfg["tint_presets"] = lst[-16:]
                hidden = [str(x).upper() for x in (self.app.cfg.get("tint_preset_hidden") or []) if str(x).upper() != hx]
                self.app.cfg["tint_preset_hidden"] = hidden
            self.app.save()
            self.render()
            return
        if name.startswith("p"):
            hx = self.presets()[int(name[1:])]
            rgb = hex_rgb(hx)
            if rgb:
                hh, ss, vv = colorsys.rgb_to_hsv(*[c / 255.0 for c in rgb])
                self.hue, self.s, self.v = hh * 360.0, ss, vv
                self.app.apply_tint(rgb, save=True)

    def close(self):
        try:
            self.win.destroy()
        except Exception:
            pass
        if getattr(self.app, "color_panel", None) is self:
            self.app.color_panel = None


class NudgeTextDialog:
    """抖动提醒文字编辑（和设置同一套卡片风格）"""
    W, H = 392, 240

    def __init__(self, settings):
        self.st = settings
        self.app = settings.app
        self.win = tk.Toplevel(settings.win)
        self.win.overrideredirect(True)
        self.win.configure(bg=KEY)
        self.win.wm_attributes("-transparentcolor", KEY)
        self.win.wm_attributes("-topmost", True)
        self.label = tk.Label(self.win, bg=KEY, bd=0, highlightthickness=0)
        self.label.place(x=0, y=0, width=int(self.W * SCALE), height=int(self.H * SCALE))
        self.win._label = self.label
        sw, sh = self.win.winfo_screenwidth(), self.win.winfo_screenheight()
        self.win.geometry("%dx%d+%d+%d" % (int(self.W * SCALE), int(self.H * SCALE),
                                           max(10, (sw - int(self.W * SCALE)) // 2),
                                           max(20, (sh - int(self.H * SCALE)) // 2)))
        self.hover = None
        self.hits = {}
        self.base = make_card(self.W, self.H, 24, CARD_TOP, CARD_BOT)
        self.ent = tk.Entry(self.win, bg="#FFFFFF", fg="#1E3A5F", insertbackground="#1E3A5F",
                            relief="flat", bd=0, font=("Microsoft YaHei", 11))
        self.ent.place(x=int(28 * SCALE), y=int(90 * SCALE),
                       width=int((self.W - 56) * SCALE), height=int(34 * SCALE))
        self.ent.insert(0, (self.app.cfg.get("nudge_text") or "").strip()
                        or "点我一下，主动喝一口吧")
        self.ent.bind("<Return>", lambda e: self.save())
        self.win.bind("<Escape>", lambda e: self.close())
        self.label.bind("<Button-1>", self.on_click)
        self.label.bind("<Motion>", self.on_motion)
        self.render()
        self.win.after(80, self._focus)

    def _focus(self):
        try:
            self.win.focus_force()
            self.ent.focus_set()
            self.ent.icursor("end")
        except Exception:
            pass

    def render(self):
        W, H = self.W, self.H
        p = P(self.base)
        p.rr((0.5, 0.5, W - 0.5, H - 0.5), 24, outline=BORDER, width=1)
        p.text(24, 38, "抖动提醒文字", 14, TEXT, "lm", True)
        p.text(24, 64, "小水滴说话框里的那句话（最多 24 字）", 8.4, MUTED, "lm")
        p.rr((20, 84, W - 20, 134), 12, fill=(255, 255, 255), outline=(205, 227, 248), width=1)
        # 按钮
        p.rr((20, 152, 190, 190), 12,
             fill=(230, 242, 255) if self.hover == "cancel" else (240, 248, 255),
             outline=(199, 223, 246), width=1)
        p.text(105, 171, "取消", 10, ACCENT_DK, "mm", True)
        p.hit("cancel", (20, 152, 190, 190))
        p.rr((202, 152, W - 20, 190), 12,
             fill=(28, 112, 226) if self.hover == "save" else ACCENT)
        p.text((202 + W - 20) / 2.0, 171, "保存", 10, current_on(), "mm", True)
        p.hit("save", (202, 152, W - 20, 190))
        p.text(W / 2, H - 18, "回车保存 · Esc 取消", 7.8, (104, 134, 162), "mm")
        # 本窗含真实 tk.Entry，输入内容需 Tk 自己绘制，故不走分层窗口
        self._photo = to_photo(p.result(W, H))
        self.label.configure(image=self._photo)
        self.hits = p.hits

    def on_motion(self, e):
        x, y = e.x / SCALE, e.y / SCALE
        h = None
        for name, box in self.hits.items():
            if box[0] <= x <= box[2] and box[1] <= y <= box[3]:
                h = name
        self.label.configure(cursor="hand2" if h else "")
        if h != self.hover:
            self.hover = h
            self.render()

    def on_click(self, e):
        x, y = e.x / SCALE, e.y / SCALE
        for name, box in self.hits.items():
            if box[0] <= x <= box[2] and box[1] <= y <= box[3]:
                if name == "save":
                    self.save()
                else:
                    self.close()
                return

    def save(self):
        txt = self.ent.get().strip()[:24] or "点我一下，主动喝一口吧"
        self.app.cfg["nudge_text"] = txt
        self.app.save()
        self.close()
        if self.st.win.winfo_exists():
            self.st.render()

    def close(self):
        try:
            self.win.destroy()
        except Exception:
            pass


class BackupDialog:
    """备份数据（导出 / 导入），和设置同一套卡片风格"""
    W, H = 392, 316

    def __init__(self, settings):
        self.st = settings
        self.app = settings.app
        self.note_text = "备份里含 设置 / 饮水记录 / 语录"
        self.win = tk.Toplevel(settings.win)
        self.win.overrideredirect(True)
        self.win.configure(bg=KEY)
        self.win.wm_attributes("-transparentcolor", KEY)
        self.win.wm_attributes("-topmost", True)
        self.label = tk.Label(self.win, bg=KEY, bd=0, highlightthickness=0)
        self.label.place(x=0, y=0, width=int(self.W * SCALE), height=int(self.H * SCALE))
        self.win._label = self.label
        sw, sh = self.win.winfo_screenwidth(), self.win.winfo_screenheight()
        self.win.geometry("%dx%d+%d+%d" % (int(self.W * SCALE), int(self.H * SCALE),
                                           max(10, (sw - int(self.W * SCALE)) // 2),
                                           max(20, (sh - int(self.H * SCALE)) // 2)))
        self.hover = None
        self.hits = {}
        self.base = make_card(self.W, self.H, 24, CARD_TOP, CARD_BOT)
        self.label.bind("<Button-1>", self.on_click)
        self.label.bind("<Motion>", self.on_motion)
        self.render()

    def render(self):
        W, H = self.W, self.H
        p = P(self.base)
        p.rr((0.5, 0.5, W - 0.5, H - 0.5), 24, outline=BORDER, width=1)
        p.text(24, 38, "备份数据", 14, TEXT, "lm", True)
        p.text(24, 64, "换电脑 / 重装前先导出一份", 8.4, MUTED, "lm")

        p.rr((20, 84, W - 20, 132), 13,
             fill=(28, 112, 226) if self.hover == "exp" else ACCENT)
        p.text(W / 2, 108, "导出数据（保存为 zip）", 10.2, current_on(), "mm", True)
        p.hit("exp", (20, 84, W - 20, 132))

        p.rr((20, 142, W - 20, 190), 13,
             fill=(228, 240, 254) if self.hover == "imp" else (240, 248, 255),
             outline=(199, 223, 246), width=1)
        p.text(W / 2, 166, "导入数据（选择 zip，覆盖当前）", 10.2, ACCENT_DK, "mm", True)
        p.hit("imp", (20, 142, W - 20, 190))

        p.text(24, 210, self.note_text, 8.2, (140, 166, 190), "lm")
        p.text(24, 228, "导入后请退出软件再重新打开", 8.2, (140, 166, 190), "lm")

        p.rr((20, H - 60, W - 20, H - 24), 12,
             fill=(255, 236, 236) if self.hover == "cls" else (255, 246, 246),
             outline=(240, 205, 205), width=1)
        p.text(W / 2, H - 42, "关闭", 9.8, (196, 78, 78), "mm", True)
        p.hit("cls", (20, H - 60, W - 20, H - 24))
        self.app._paint(self.win, p.result(W, H))
        self._photo = None
        self.hits = p.hits

    def on_motion(self, e):
        x, y = e.x / SCALE, e.y / SCALE
        h = None
        for name, box in self.hits.items():
            if box[0] <= x <= box[2] and box[1] <= y <= box[3]:
                h = name
        self.label.configure(cursor="hand2" if h else "")
        if h != self.hover:
            self.hover = h
            self.render()

    def on_click(self, e):
        x, y = e.x / SCALE, e.y / SCALE
        for name, box in self.hits.items():
            if box[0] <= x <= box[2] and box[1] <= y <= box[3]:
                if name == "exp":
                    self.export()
                elif name == "imp":
                    self.impor()
                else:
                    self.win.destroy()
                return

    def export(self):
        path = filedialog.asksaveasfilename(
            parent=self.win, title="导出数据", defaultextension=".zip",
            initialfile="水叮咚备份_%s.zip" % datetime.now().strftime("%Y%m%d"))
        if not path:
            return
        try:
            import zipfile
            with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
                for fn in ("config.json", "records.json", "phrases.json"):
                    fp = os.path.join(data_dir(), fn)
                    if os.path.exists(fp):
                        z.write(fp, fn)
            self.note_text = "已导出：%s" % os.path.basename(path)
        except Exception as e:
            log_err("backup_export", e)
            self.note_text = "导出失败，已写 error.log"
        self.render()

    def impor(self):
        path = filedialog.askopenfilename(parent=self.win, title="导入数据",
                                          filetypes=[("zip", "*.zip"), ("所有文件", "*.*")])
        if not path:
            return
        try:
            import zipfile
            # 覆盖前先把现有数据打包留一份，避免导入坏包直接冲掉旧记录
            old = [fn for fn in ("config.json", "records.json", "phrases.json")
                   if os.path.exists(os.path.join(data_dir(), fn))]
            if old:
                bak = os.path.join(data_dir(),
                                   "导入前备份_%s.zip" % datetime.now().strftime("%Y%m%d-%H%M%S"))
                with zipfile.ZipFile(bak, "w", zipfile.ZIP_DEFLATED) as z:
                    for fn in old:
                        z.write(os.path.join(data_dir(), fn), fn)
            with zipfile.ZipFile(path, "r") as z:
                names = set(z.namelist())
                for fn in ("config.json", "records.json", "phrases.json"):
                    if fn in names:
                        with open(os.path.join(data_dir(), fn), "wb") as f:
                            f.write(z.read(fn))
            self.note_text = "已导入：%s（重启软件后生效）" % os.path.basename(path)
        except Exception as e:
            log_err("backup_import", e)
            self.note_text = "导入失败，已写 error.log"
        self.render()


class PhrasesManager:
    """语录管理（隐藏入口：设置标题连点 5 次）"""

    W, H = 486, 626

    def __init__(self, app):
        self.app = app
        self.win = tk.Toplevel(app.root)
        self.win.overrideredirect(True)
        self.win.configure(bg="#F3F8FE")
        self.win.attributes("-topmost", True)
        sw, sh = app.root.winfo_screenwidth(), app.root.winfo_screenheight()
        x = max(10, (sw - self.W) // 2)
        y = max(10, (sh - self.H) // 2)
        self.win.geometry("%dx%d+%d+%d" % (self.W, self.H, x, y))

        outer = tk.Frame(self.win, bg="#F3F8FE", highlightthickness=1,
                         highlightbackground="#C6DDF5")
        outer.place(x=0, y=0, width=self.W, height=self.H)

        head = tk.Frame(outer, bg="#F3F8FE", height=62)
        head.pack(fill="x", padx=0, pady=0)
        head.pack_propagate(False)
        tk.Label(head, text="语录管理", bg="#F3F8FE", fg="#12324C",
                 font=("Microsoft YaHei", 13, "bold")).place(x=20, y=14)
        self.cnt = tk.Label(head, text="", bg="#F3F8FE", fg="#6E8CA6",
                            font=("Microsoft YaHei", 8))
        self.cnt.place(x=20, y=40)
        close = tk.Label(head, text="✕", bg="#E4EFFC", fg="#1458BA",
                         font=("Microsoft YaHei", 11), cursor="hand2", width=3)
        close.place(x=self.W - 52, y=14, height=28)
        close.bind("<Button-1>", lambda e: self.close())
        for w in (head,):
            w.bind("<ButtonPress-1>", self.press)
            w.bind("<B1-Motion>", self.drag)

        addf = tk.Frame(outer, bg="#F3F8FE")
        addf.pack(fill="x", padx=18, pady=(4, 10))
        self.entry = tk.Entry(addf, bg="#FFFFFF", fg="#12324C", insertbackground="#12324C",
                             relief="flat", highlightthickness=1,
                             highlightbackground="#C7DFF6", highlightcolor="#2B80F0",
                             font=("Microsoft YaHei", 10))
        self.entry.pack(side="left", fill="x", expand=True, ipady=6)
        self.entry.bind("<Return>", lambda e: self.add())
        btn = tk.Button(addf, text="添加", command=self.add, bg="#2B80F0", fg="#FFFFFF",
                        activebackground="#1C70E2", activeforeground="#FFFFFF",
                        relief="flat", bd=0, cursor="hand2",
                        font=("Microsoft YaHei", 9, "bold"), width=6)
        btn.pack(side="left", padx=(8, 0), ipady=6)

        body = tk.Frame(outer, bg="#FFFFFF")
        body.pack(fill="both", expand=True, padx=18, pady=(0, 10))
        self.canvas = tk.Canvas(body, bg="#FFFFFF", highlightthickness=0, bd=0,
                                yscrollincrement=26)
        sb = tk.Scrollbar(body, command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.inner = tk.Frame(self.canvas, bg="#FFFFFF")
        self.inner.bind("<Configure>", self._on_inner)
        self.canvas.create_window((0, 0), window=self.inner, anchor="nw", width=self.W - 62)
        self.canvas.bind("<MouseWheel>", self._wheel)
        self.win.bind("<MouseWheel>", self._wheel)

        tk.Label(outer, text="气泡、提醒弹窗、强制确认都从这里的句子取句 · 至少保留 1 条",
                 bg="#F3F8FE", fg="#8FA9C2", font=("Microsoft YaHei", 8)).pack(pady=(0, 10))
        self.refresh()

    def _on_inner(self, _e=None):
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))

    def _wheel(self, e):
        step = int(-e.delta / 120) * 3 or (1 if e.delta < 0 else -1)
        self.canvas.yview_scroll(step, "units")
        return "break"

    def _bind_wheel(self, w=None):
        """整页都能滚（滚轮落在行、空白、按钮上都不卡）"""
        w = w or self.win
        try:
            w.bind("<MouseWheel>", self._wheel)
        except Exception:
            pass
        for ch in w.winfo_children():
            self._bind_wheel(ch)

    def press(self, e):
        self._drag = [e.x_root, e.y_root, self.win.winfo_x(), self.win.winfo_y()]

    def drag(self, e):
        if not getattr(self, "_drag", None):
            return
        dx, dy = e.x_root - self._drag[0], e.y_root - self._drag[1]
        self.win.geometry("+%d+%d" % (self._drag[2] + dx, self._drag[3] + dy))

    def refresh(self):
        for w in self.inner.winfo_children():
            w.destroy()
        self.cnt.configure(text="共 %d 条 · 新增会立刻生效" % len(PHRASES))
        for i, t in enumerate(PHRASES):
            row = tk.Frame(self.inner, bg="#FFFFFF")
            row.pack(fill="x", pady=(0, 1))
            tk.Label(row, text="%02d" % (i + 1), bg="#FFFFFF", fg="#A6BDD2",
                     font=("Microsoft YaHei", 8), width=3, anchor="w").pack(side="left")
            lb = tk.Label(row, text=t, bg="#FFFFFF", fg="#12324C", justify="left",
                          wraplength=self.W - 130, anchor="w",
                          font=("Microsoft YaHei", 9))
            lb.pack(side="left", fill="x", expand=True, pady=4)
            lb.bind("<MouseWheel>", self._wheel)
            del_btn = tk.Label(row, text="删除", bg="#F1F7FE", fg="#B05A5A",
                               font=("Microsoft YaHei", 8), cursor="hand2", padx=6, pady=2)
            del_btn.pack(side="right", padx=(4, 6))
            del_btn.bind("<Button-1>", lambda e, idx=i: self.delete(idx))
            tk.Frame(self.inner, bg="#EEF4FB", height=1).pack(fill="x")
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))
        self._bind_wheel()

    def add(self):
        t = self.entry.get().strip()
        if not t:
            return
        if t in PHRASES:
            self.cnt.configure(text="这句已经在库里了")
            return
        PHRASES.append(t)
        save_phrases()
        self.entry.delete(0, "end")
        self.refresh()
        self.canvas.yview_moveto(1.0)

    def delete(self, idx):
        if len(PHRASES) <= 1:
            self.cnt.configure(text="至少保留 1 条")
            return
        if 0 <= idx < len(PHRASES):
            PHRASES.pop(idx)
            save_phrases()
            self.refresh()

    def close(self):
        self.win.destroy()


class HistoryWindow:
    """饮水记录（日历 + 柱状图）：点主页「近 7 天」面板打开"""
    W, H = 470, 586
    WEEK = "一二三四五六日"

    def __init__(self, app):
        self.app = app
        self.month = date.today().replace(day=1)
        self.sel = date.today()
        self.win = app._new_window(self.W, self.H, key=False)
        self.win._tag = "history"
        sw, sh = app.root.winfo_screenwidth(), app.root.winfo_screenheight()
        w, h = int(self.W * SCALE), int(self.H * SCALE)
        self.win.geometry("%dx%d+%d+%d" % (w, h, max(10, (sw - w) // 2),
                                           max(10, (sh - h) // 2)))
        lab = getattr(self.win, "_label", None) or self.win
        lab.bind("<ButtonPress-1>", self._press)
        lab.bind("<B1-Motion>", self._drag)
        lab.bind("<ButtonRelease-1>", self._release)
        lab.bind("<Button-3>", lambda e: self.close())
        self._press = None
        self._moved = False
        self.win.geometry("%dx%d+-4000+-4000" % (w, h))
        self.win.deiconify()
        self.win.update_idletasks()
        self.render()
        self.win.geometry("%dx%d+%d+%d" % (w, h, max(10, (sw - w) // 2), max(10, (sh - h) // 2)))
        self.win.update_idletasks()

    # ---- 数据
    def data_map(self):
        hist = dict(self.app.data.get("history", {}))
        hist[str(date.today())] = int(self.app.data.get("intake", 0))
        goal = max(1, int(self.app.cfg["goal"]))
        return hist, goal

    def rows(self):
        hist, goal = self.data_map()
        out = []
        for k in sorted(hist.keys(), reverse=True):
            try:
                d = date.fromisoformat(k)
            except Exception:
                continue
            out.append((d, int(hist[k]), goal))
        return out

    # ---- 绘制
    def render(self):
        W, H = self.W, self.H
        hist, goal = self.data_map()
        allx = self.rows()
        met_all = sum(1 for _, ml, g in allx if ml >= g)
        avg = int(sum(ml for _, ml, _ in allx) / len(allx)) if allx else 0

        p = P(make_card(W, H, 22, CARD_TOP, CARD_BOT))
        p.rr((0.5, 0.5, W - 0.5, H - 0.5), 22, outline=BORDER, width=1)
        p.ell(34, 34, 15, fill=ACCENT_SOFT)
        p.drop(34, 34, 9, ACCENT)
        p.text(58, 26, "饮水记录", 15, TEXT, "lm", True)
        p.text(58, 46, "共 %d 天 · 达标 %d 天 · 日均 %d ml" % (len(allx), met_all, avg),
               8.6, MUTED, "lm")
        ccx, ccy = W - 32, 34
        p.ell(ccx, ccy, 13, fill=(235, 244, 253))
        p.hit("close", (ccx - 16, ccy - 16, ccx + 16, ccy + 16))
        p.line([(ccx - 5, ccy - 5), (ccx + 5, ccy + 5)], MUTED, 1.6)
        p.line([(ccx - 5, ccy + 5), (ccx + 5, ccy - 5)], MUTED, 1.6)

        # 月份切换
        p.rr((18, 80, W - 18, 128), 14, fill=(255, 255, 255), outline=(226, 238, 250), width=1)
        for nm, cx, ch in (("prev", 40, "‹"), ("next", W - 40, "›")):
            p.ell(cx, 104, 13, fill=(236, 246, 255))
            p.text(cx, 103, ch, 14, ACCENT_DK, "mm", True)
            p.hit(nm, (cx - 16, 90, cx + 16, 118))
        p.text(W / 2, 99, "%d 年 %d 月" % (self.month.year, self.month.month), 13, TEXT, "mm", True)
        first = self.month
        nxt = date(first.year + (first.month == 12), (first.month % 12) + 1, 1)
        ndays = (nxt - first).days
        m_days = sum(1 for i in range(ndays)
                     if int(hist.get(str(date(first.year, first.month, i + 1)), 0)) > 0)
        m_met = sum(1 for i in range(ndays)
                    if int(hist.get(str(date(first.year, first.month, i + 1)), 0)) >= goal)
        p.text(W / 2, 116, "本月喝了 %d 天 · 达标 %d 天" % (m_days, m_met), 7.8, MUTED, "mm")

        # 星期表头 + 日期格
        x0, cell_w = 18.0, (W - 36) / 7.0
        for i, wch in enumerate("一二三四五六日"):
            p.text(x0 + cell_w * (i + 0.5), 146, wch, 8.2, MUTED, "mm")
        lead = first.weekday()
        rows = int(math.ceil((lead + ndays) / 7.0))
        y_start, cell_h = 158.0, 58.0
        today = date.today()
        for idx in range(rows * 7):
            day = idx - lead + 1
            cx = x0 + cell_w * (idx % 7)
            cy = y_start + cell_h * (idx // 7)
            if not (1 <= day <= ndays):
                continue
            d = date(first.year, first.month, day)
            ml = int(hist.get(str(d), 0))
            ratio = min(1.0, ml / goal)
            future = d > today
            is_today = d == today
            box = (cx + 2, cy + 2, cx + cell_w - 2, cy + cell_h - 2)
            if future:
                p.rr(box, 10, fill=(246, 248, 250), outline=(232, 238, 243), width=1)
            else:
                p.rr(box, 10, fill=(255, 255, 255),
                     outline=ACCENT if d == self.sel else (228, 239, 250),
                     width=1.4 if d == self.sel else 1)
                p.hit("d_" + str(d), box)
            p.text(cx + 9, cy + 13, str(day), 8.6,
                   (190, 203, 214) if future else (TEXT if is_today else (90, 114, 136)),
                   "lm", is_today)
            base = cy + cell_h - 9
            maxh = 33.0
            p.rr((cx + cell_w / 2 - 7.5, base - maxh, cx + cell_w / 2 + 7.5, base), 5,
                 fill=(238, 241, 244) if future else (236, 245, 254))
            if ml > 0 and not future:
                hgt = max(6.0, maxh * ratio)
                col = GOOD if ratio >= 1 else (ACCENT if is_today else (112, 172, 238))
                p.rr((cx + cell_w / 2 - 7.5, base - hgt, cx + cell_w / 2 + 7.5, base), 3, fill=col)
                if ratio >= 1:
                    p.check(cx + cell_w - 12, cy + 14, 5.6, GOOD, 1.6)

        # 选中那天的详情
        sd = self.sel
        ml = int(hist.get(str(sd), 0))
        if ml <= 0:
            detail = "%s 周%s · 没有记录" % (sd.strftime("%Y-%m-%d"), self.WEEK[sd.weekday()])
        else:
            detail = "%s 周%s · %d / %d ml · %s" % (
                sd.strftime("%Y-%m-%d"), self.WEEK[sd.weekday()], ml, goal,
                "已达标" if ml >= goal else "还差 %d ml" % (goal - ml))
        p.text(W / 2, H - 46, detail, 9.2, ACCENT_DK, "mm", True)

        # 图例
        ly = H - 22
        lx = 26
        for col, txt in ((GOOD, "达标"), (ACCENT, "有记录"), ((238, 246, 254), "无记录")):
            p.rr((lx, ly - 5, lx + 12, ly + 5), 3, fill=col)
            p.text(lx + 18, ly, txt, 8.2, MUTED, "lm")
            lx += 18 + p.tlen(txt, 8.2) + 18
        p.text(W - 24, ly, "点日期看当天 · 记录全部保留", 7.8, (104, 134, 162), "rm")

        self.app._paint(self.win, p.result(W, H))
        self._photo = None
        self._img_ref = self._photo
        self.hits = p.hits

    # ---- 交互
    def _press(self, e):
        self._press = (e.x_root, e.y_root, self.win.winfo_x(), self.win.winfo_y())
        self._moved = False

    def _drag(self, e):
        if not self._press:
            return
        dx = e.x_root - self._press[0]
        dy = e.y_root - self._press[1]
        if abs(dx) + abs(dy) > 3:
            self._moved = True
        if self._moved:
            self.win.geometry("+%d+%d" % (self._press[2] + dx, self._press[3] + dy))

    def _release(self, e):
        moved = self._moved
        self._press = None
        self._moved = False
        if moved:
            return
        self.click(e)

    def click(self, e):
        x, y = e.x / SCALE, e.y / SCALE
        for name, box in getattr(self, "hits", {}).items():
            if box[0] <= x <= box[2] and box[1] <= y <= box[3]:
                if name == "close":
                    self.close()
                elif name == "prev":
                    self._shift(-1)
                elif name == "next":
                    self._shift(1)
                elif name.startswith("d_"):
                    try:
                        d = date.fromisoformat(name[2:])
                        if d > date.today():
                            return
                        self.sel = d
                    except Exception:
                        pass
                    self.render()
                return

    def _shift(self, n):
        y, m = self.month.year, self.month.month + n
        if m < 1:
            y, m = y - 1, 12
        elif m > 12:
            y, m = y + 1, 1
        # 保留当前选中的日号；目标月天数不足则回退到月末；落到未来则退回今天
        last = date(y + (m == 12), (m % 12) + 1, 1) - timedelta(days=1)
        cand = date(y, m, min(self.sel.day, last.day))
        if cand > date.today():
            cand = date.today()
        self.month = date(y, m, 1)
        self.sel = cand
        self.render()

    def close(self):
        self.win.destroy()
        try:
            self.app.history_ui = None
        except Exception:
            pass


def main():
    sys.excepthook = log_crash        # 未捕获崩溃完整落盘，便于回看
    if getattr(sys, "frozen", False) and "--ensure" not in sys.argv:
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass and not os.path.exists(os.path.join(meipass, "_tcl_data", "auto.tcl")):
            # 本次单文件解压不完整（Tcl 库被隔离/未解出）：不初始化 Tk 弹致命框，
            # 重拉一个干净实例；环境变量标记保证只重试一次，避免死循环。
            if not os.environ.get("SDD_RESTARTED"):
                os.environ["SDD_RESTARTED"] = "1"
                try:
                    subprocess.Popen([sys.executable] + sys.argv[1:],
                                     creationflags=NO_WIN, close_fds=True)
                except Exception as e:
                    log_err("relaunch", e)
                return
    auto = "--auto" in sys.argv        # 由计划任务拉起
    if auto:
        # 用户从设置页「关闭本次运行」过 → 任务拉起也立刻退出，不再打扰
        if os.path.exists(STOPPED_FLAG):
            return
    elif "--ensure" in sys.argv:
        guard_tick()
        return
    else:
        # 手动启动 = 重新开启守护（清掉上次「关闭本次运行」留下的标记）
        for f in (STOPPED_FLAG, LEGACY_QUIT_FLAG):
            try:
                if os.path.exists(f):
                    os.remove(f)
            except Exception:
                pass
    try:
        k32 = ctypes.windll.kernel32
        k32.CreateMutexW(None, False, "Local\\ShuiDingDong_Main")
        if k32.GetLastError() == 183:
            # 已经在跑：手动再点一次 exe 就把那边的主页面唤出来，然后本次安静退出
            if not auto:
                try:
                    ev = k32.OpenEventW(0x0002, False, "Local\\ShuiDingDong_Wake")
                    if ev:
                        k32.SetEvent(ev)
                        k32.CloseHandle(ev)
                except Exception:
                    pass
            return
        global WAKE_HANDLE
        WAKE_HANDLE = k32.CreateEventW(None, False, False, "Local\\ShuiDingDong_Wake")
    except Exception:
        WAKE_HANDLE = None
    app = App()
    if not auto:
        ensure_guard_task()   # 每半小时检查一次：被任务管理器全部结束掉也会自动回来
    app.root.mainloop()


if __name__ == "__main__":
    main()
