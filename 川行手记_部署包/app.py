from __future__ import annotations

import base64
import hashlib
import hmac
import html
import io
import json
import math
import os
import random
import ssl
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import unquote, urlparse

import streamlit as st
import streamlit.components.v1 as components
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont, ImageOps

try:  # pg8000 是纯 Python 驱动，Supabase / 任意 Postgres 都能连
    import pg8000.dbapi as pglib
except Exception:  # 没装也能跑，只是退回本地文件
    pglib = None

# ---------------------------------------------------------------- paths & config
ROOT = Path(__file__).resolve().parent
ASSETS = ROOT / "assets"
GEO = ASSETS / "geo"
CITY_GEO = GEO / "cities"
DATA_FILE = ROOT / "data.json"
USERS_FILE = ROOT / "users.json"
PROVINCE_GEO_FILE = GEO / "510000_full.json"
SEED_PHOTO = ASSETS / "jiuzhaigou.jpg"

# 登录 cookie（刷新浏览器 / 新开标签页也保持登录）
AUTH_KEY_FILE = ROOT / ".auth_key"
COOKIE_NAME = "scx_auth"
COOKIE_MAX_AGE = 30 * 24 * 3600  # 30 天

GREEN = "#2F8F62"
GREEN_RGB = (47, 143, 98)
RED = "#CE5B45"
RED_RGB = (206, 91, 69)
INK_RGB = (58, 74, 71)
LAND_RGB = (250, 242, 229)

MAP_WIDTH = 1200
S = 2  # 超采样倍数

# 城市页可选的视野；成都默认看中心城区，能看清一串市区景点
CITY_VIEWS: dict[str, dict[str, tuple[float, float, float, float]]] = {
    "成都市": {"中心城区": (103.970, 30.585, 104.150, 30.755)},
}

CITY_SHORT = {
    "阿坝藏族羌族自治州": "阿坝州",
    "甘孜藏族自治州": "甘孜州",
    "凉山彝族自治州": "凉山州",
}

# 真实经纬度（经度, 纬度）。DeepSeek 指令里没有这一层，但只靠随机坐标图钉必然乱飞。
CITY_SPOTS: dict[str, list[tuple[str, float, float]]] = {
    "成都市": [
        ("宽窄巷子", 104.0552, 30.6699),
        ("春熙路", 104.0810, 30.6570),
        ("太古里", 104.0836, 30.6536),
        ("人民公园", 104.0558, 30.6577),
        ("武侯祠", 104.0475, 30.6466),
        ("锦里", 104.0438, 30.6428),
        ("大熊猫繁育研究基地", 104.1456, 30.7356),
        ("东郊记忆", 104.1280, 30.6590),
        ("都江堰景区", 103.6175, 31.0028),
        ("青城山", 103.5730, 30.9015),
        ("西岭雪山", 103.1700, 30.7500),
        ("洛带古镇", 104.3290, 30.6410),
    ],
    "自贡市": [("自贡恐龙博物馆", 104.7700, 29.4000), ("燊海井", 104.7600, 29.3600)],
    "攀枝花市": [("二滩国家森林公园", 101.7000, 26.7000), ("米易梯田", 102.1000, 26.9000)],
    "泸州市": [("张坝桂圆林", 105.4500, 28.8800), ("尧坝古镇", 105.6200, 28.6500)],
    "德阳市": [("三星堆博物馆", 104.2000, 31.0000), ("绵竹年画村", 104.1800, 31.3000)],
    "绵阳市": [("越王楼", 104.7300, 31.4700), ("富乐山", 104.7600, 31.4900), ("九皇山", 104.6800, 31.9800)],
    "广元市": [("剑门关", 105.5600, 32.2200), ("皇泽寺", 105.8200, 32.4400)],
    "遂宁市": [("广德寺", 105.5700, 30.5100), ("中国死海", 105.3500, 30.6000)],
    "内江市": [("张大千纪念馆", 105.0600, 29.5900)],
    "乐山市": [("乐山大佛", 103.7690, 29.5470), ("峨眉山", 103.3300, 29.6000), ("苏稽古镇", 103.6100, 29.5900)],
    "南充市": [("阆中古城", 105.9700, 31.5600), ("凌云山", 106.1000, 30.8000)],
    "眉山市": [("三苏祠", 103.8300, 30.0500), ("瓦屋山", 103.0300, 29.6800)],
    "宜宾市": [("蜀南竹海", 104.8000, 28.4000), ("李庄古镇", 104.8000, 28.7800)],
    "广安市": [("邓小平故里", 106.6000, 30.5000)],
    "达州市": [("真佛山", 107.5000, 30.9000)],
    "雅安市": [("碧峰峡", 102.9700, 30.0700), ("上里古镇", 103.0300, 30.1800)],
    "巴中市": [("光雾山", 106.9000, 32.6000)],
    "资阳市": [("安岳石刻", 105.3400, 30.1000)],
    "阿坝藏族羌族自治州": [
        ("九寨沟", 103.9180, 33.2600),
        ("黄龙景区", 103.8250, 32.7550),
        ("四姑娘山", 102.9000, 31.1000),
        ("达古冰川", 102.8000, 32.2200),
        ("桃坪羌寨", 103.4500, 31.5600),
    ],
    "甘孜藏族自治州": [
        ("稻城亚丁", 100.3000, 28.7000),
        ("海螺沟", 101.9800, 29.6000),
        ("泸定桥", 102.2300, 29.9100),
    ],
    "凉山彝族自治州": [("泸沽湖", 100.8000, 27.7000), ("邛海", 102.2700, 27.8300)],
}

# 主要江河的走向（近似折线，用于地图底纹，不作导航用途）
RIVERS: list[tuple[str, list[tuple[float, float]]]] = [
    ("金沙江", [(97.5, 33.3), (98.2, 32.3), (98.8, 31.4), (99.1, 30.3), (99.2, 29.3),
             (99.6, 28.4), (100.3, 27.6), (100.9, 26.8), (101.5, 26.5)]),
    ("雅砻江", [(97.8, 33.6), (98.9, 32.6), (99.8, 31.7), (100.4, 30.8), (100.9, 30.0),
             (101.2, 29.0), (101.4, 28.0), (101.6, 27.0)]),
    ("岷江", [(103.5, 32.8), (103.7, 32.0), (103.8, 31.4), (103.6, 31.0), (103.8, 30.6),
           (103.8, 30.1), (103.7, 29.6), (104.0, 29.1), (104.6, 28.8)]),
    ("大渡河", [(101.9, 30.2), (102.2, 29.9), (102.4, 29.4), (102.7, 29.3),
             (103.1, 29.3), (103.7, 29.4)]),
    ("嘉陵江", [(105.9, 32.6), (105.8, 32.4), (105.9, 31.9), (106.0, 31.6),
             (106.1, 31.3), (106.1, 30.8), (106.3, 30.4)]),
    ("涪江", [(104.4, 32.6), (104.6, 32.1), (104.7, 31.8), (104.8, 31.5),
           (105.1, 31.1), (105.4, 30.7), (105.6, 30.5)]),
    ("沱江", [(104.0, 31.6), (104.2, 31.2), (104.5, 30.7), (104.6, 30.3),
           (104.7, 29.9), (105.0, 29.6), (105.4, 28.9)]),
    ("长江", [(104.6, 28.8), (105.0, 28.85), (105.4, 28.87), (105.8, 28.8)]),
]

CITY_RIVERS: dict[str, list[tuple[str, list[tuple[float, float]]]]] = {
    "成都市": [
        ("岷江", [(103.58, 31.10), (103.62, 30.98), (103.68, 30.86), (103.74, 30.74),
               (103.80, 30.60), (103.82, 30.46), (103.79, 30.36), (103.86, 30.24),
               (103.92, 30.12)]),
        ("锦江", [(103.62, 31.00), (103.72, 30.92), (103.82, 30.84), (103.92, 30.76),
               (104.00, 30.70), (104.07, 30.66), (104.10, 30.58), (104.06, 30.48),
               (103.98, 30.38), (103.90, 30.24)]),
    ],
}

# 陆地板块的暖色纸感分层，让全域图不再“白花花”
TINTS = [(250, 240, 225), (242, 229, 211), (252, 245, 232), (237, 223, 204)]

CSS = """
<style>
:root {
  --ink: #27373A;
  --muted: #75817D;
  --cream: #FFFCF5;
  --paper: #F5EDDF;
  --line: #E7DAC6;
  --green: #2F8F62;
  --red: #CE5B45;
}
.stApp {
  background-color: #F5EDDF;
  background-image:
    radial-gradient(circle at 8% 4%, rgba(255,255,255,.7), transparent 28%),
    radial-gradient(circle at 94% 92%, rgba(255,255,255,.45), transparent 30%),
    radial-gradient(rgba(153,128,94,.05) 1px, transparent 1px);
  background-size: auto, auto, 22px 22px;
  color: #27373A;
  font-family: "Microsoft YaHei", "PingFang SC", "Hiragino Sans GB", "Noto Sans SC", sans-serif;
}
[data-testid="stHeader"], [data-testid="stToolbar"], [data-testid="stDecoration"], [data-testid="stStatusWidget"] {
  display: none !important;
}
.block-container { max-width: 1200px; padding-top: 1.1rem; padding-bottom: 2.4rem; }
h1, h2, h3, h4, p { letter-spacing: .01em; }

/* ---------- top bar ---------- */
.topbar {
  display: flex; align-items: center; justify-content: space-between; gap: 1rem;
  padding-bottom: 1rem; border-bottom: 1px solid rgba(180,157,124,.35); margin-bottom: 1.1rem;
}
.brand { display: flex; align-items: center; gap: .7rem; font-weight: 700; color: var(--ink); }
.brand-mark {
  width: 36px; height: 36px; border-radius: 11px; display: grid; place-items: center;
  background: #2C3B3B; color: #FFF9EC;
  font-family: "KaiTi", "STKaiti", serif; font-size: 1.16rem;
  box-shadow: 0 6px 14px rgba(44,59,59,.18);
}
.brand-name { font-family: "KaiTi", "STKaiti", "Songti SC", serif; font-size: 1.36rem; letter-spacing: .10em; }
.brand-sub { font-size: .64rem; color: #9A8972; letter-spacing: .22em; margin-top: 1px; }
.topbar-note {
  font-size: .68rem; letter-spacing: .16em; color: #9A8972;
  border: 1px solid rgba(180,157,124,.55); padding: .34rem .75rem; border-radius: 999px;
  background: rgba(255,252,245,.65); white-space: nowrap;
}

.lead { font-size: .92rem; color: #6B7873; margin: -.15rem 0 .85rem; }
.lead b { color: #2F8F62; font-weight: 600; }

/* ---------- clickable province map ---------- */
.st-key-map_shell { position: relative; gap: 0 !important; }
.st-key-map_shell img { border-radius: 18px; display: block; }
.st-key-map_hits {
  position: absolute !important; inset: 0 !important; display: block !important;
  z-index: 5; pointer-events: none; gap: 0 !important;
}
.st-key-map_hits > div, .st-key-map_hits [data-testid="stElementContainer"] {
  margin: 0 !important; padding: 0 !important; gap: 0 !important;
}
.st-key-map_hits [data-testid="stButton"] { height: 100% !important; display: flex !important; }
.st-key-map_hits button {
  opacity: 0; width: 100%; height: 100% !important; min-height: 0; padding: 0;
  border: 0 !important; background: transparent !important; box-shadow: none !important;
  border-radius: 12px; font-size: .72rem; font-weight: 700; color: #6D583D;
  transition: opacity .15s ease;
}
.st-key-map_hits button:hover, .st-key-map_hits button:focus-visible {
  opacity: 1; background: rgba(255,250,238,.78) !important;
  border: 1.5px solid #C8684F !important;
}
.map-caption { font-size: .70rem; color: #9A8972; letter-spacing: .04em; margin: .55rem 0 0; }
.map-caption b { color: #2F8F62; font-weight: 600; }

/* ---------- stat cards (buttons) ---------- */
.st-key-stat_all button, .st-key-stat_green button, .st-key-stat_red button {
  width: 100%; height: 92px; border-radius: 14px;
  background: rgba(255,252,245,.92) !important;
  border: 1px solid var(--line) !important;
  box-shadow: 0 8px 18px rgba(86,66,42,.06) !important;
  padding: 12px 16px !important; display: flex; justify-content: flex-start;
  transition: transform .16s ease, box-shadow .16s ease;
}
.st-key-stat_all button:hover, .st-key-stat_green button:hover, .st-key-stat_red button:hover {
  transform: translateY(-1px); box-shadow: 0 12px 24px rgba(86,66,42,.10) !important;
}
.st-key-stat_all button p, .st-key-stat_green button p, .st-key-stat_red button p {
  display: flex; flex-direction: column; align-items: flex-start; gap: 2px;
  margin: 0; line-height: 1.1; font-size: .72rem; color: #94836C; font-weight: 400;
}
.st-key-stat_all button p strong, .st-key-stat_green button p strong, .st-key-stat_red button p strong {
  font-size: 1.85rem; font-weight: 700; color: #2B3C3C;
}
.st-key-stat_green button p strong { color: var(--green); }
.st-key-stat_red button p strong { color: var(--red); }

/* ---------- buttons ---------- */
.stButton > button, [data-testid="stBaseButton-secondary"] {
  border-radius: 999px; border: 1px solid #E1D3BE; background: #FFFCF6; color: var(--ink);
  font-weight: 600; padding: .52rem 1.15rem; box-shadow: 0 5px 14px rgba(86,66,42,.07);
  transition: transform .16s ease, box-shadow .16s ease, border-color .16s ease;
}
.stButton > button:hover { transform: translateY(-1px); border-color: #CBB695; color: var(--ink); }
.stButton > button[kind="primary"], [data-testid="stBaseButton-primary"] {
  background: #2C3B3B; color: #FFF9EC; border-color: #2C3B3B;
  box-shadow: 0 10px 22px rgba(44,59,59,.20);
}

/* ---------- city page ---------- */
.city-title {
  font-family: "KaiTi", "STKaiti", "Songti SC", serif;
  font-size: clamp(1.7rem, 2.6vw, 2.25rem); font-weight: 700; color: #223233;
  line-height: 1.2; margin: 0;
}
.city-sub { font-size: .78rem; color: #75817D; margin-top: .18rem; }
.city-head { display: flex; align-items: flex-end; justify-content: space-between; gap: 1rem; margin-bottom: .9rem; }
.crumb { font-size: .68rem; letter-spacing: .14em; color: #9A8972; margin-bottom: .2rem; }

.map-card {
  background: #FFFCF6; border: 1px solid #E8DAC6; border-radius: 20px;
  padding: 13px; box-shadow: 0 20px 44px rgba(86,66,42,.10);
}
.st-key-city_map_card {
  background: #FFFCF6; border: 1px solid #E8DAC6; border-radius: 20px;
  padding: 13px; box-shadow: 0 20px 44px rgba(86,66,42,.10); gap: .35rem !important;
}
.st-key-city_map_card img { border-radius: 14px; display: block; }
.map-bar { display: flex; align-items: flex-start; justify-content: space-between; gap: 1rem; padding: 2px 4px 10px; }
.map-kicker { font-size: .60rem; letter-spacing: .20em; color: #A18F76; }
.map-title { font-family: "KaiTi", "STKaiti", serif; font-size: 1.12rem; font-weight: 700; color: #2A3A3A; margin-top: 1px; }
.legend { display: flex; gap: .8rem; font-size: .68rem; color: #75817D; white-space: nowrap; padding-top: .35rem; }
.legend span { display: inline-flex; align-items: center; gap: .32rem; }
.legend i { width: 8px; height: 8px; border-radius: 50%; display: inline-block; }
.map-card img { width: 100%; display: block; border-radius: 14px; }
.map-foot { font-size: .66rem; color: #A18F76; line-height: 1.7; padding: 9px 4px 1px; }

.side-title { font-family: "KaiTi", "STKaiti", serif; font-size: 1.42rem; font-weight: 700; color: #2A3A3A; margin: 0 0 .2rem; }
.side-sub { font-size: .78rem; color: #75817D; margin-bottom: .7rem; }
.side-tip {
  font-size: .72rem; line-height: 1.75; color: #8B7A62;
  background: rgba(255,252,245,.7); border: 1px dashed #DFCDB4;
  border-radius: 12px; padding: .6rem .75rem; margin-top: .6rem;
}
.filter-label { font-size: .64rem; letter-spacing: .14em; color: #9A8972; margin: .9rem 0 .22rem; }

.section-head { display: flex; align-items: flex-end; justify-content: space-between; gap: 1rem; margin: 1.8rem 0 .8rem; border-bottom: 1px solid rgba(180,157,124,.35); padding-bottom: .6rem; }
.section-head h2 { font-family: "KaiTi", "STKaiti", serif; font-size: 1.35rem; color: #2A3A3A; margin: 0; }
.section-count { font-size: .70rem; color: #9A8972; letter-spacing: .08em; }

/* ---------- note cards ---------- */
.note-card {
  position: relative; background: #FFFCF6; border: 1px solid #EADCC8; border-radius: 18px;
  padding: 18px 18px 13px; box-shadow: 0 12px 28px rgba(86,66,42,.07);
  margin-bottom: 1rem; overflow: hidden;
}
.note-card::before { content: ""; position: absolute; left: 0; right: 0; top: 0; height: 4px; background: var(--accent); opacity: .92; }
.note-head { display: flex; align-items: flex-start; justify-content: space-between; gap: .7rem; }
.note-head h3 { font-size: 1.08rem; font-weight: 700; color: #27373A; margin: .1rem 0 0; line-height: 1.35; }
.badge {
  display: inline-flex; align-items: center; gap: .26rem;
  font-size: .64rem; font-weight: 700; letter-spacing: .06em;
  padding: .16rem .5rem; border-radius: 999px; margin-bottom: .26rem;
}
.badge.green { background: #E5F3EA; color: #277A53; border: 1px solid #C9E4D3; }
.badge.red { background: #FBE7E1; color: #B94F3B; border: 1px solid #F1CDC4; }
.note-time { font-size: .64rem; color: #A18F76; white-space: nowrap; padding-top: .12rem; }
.note-photo {
  width: 100%; height: 200px; background-size: cover; background-position: center;
  border-radius: 12px; margin: .7rem 0 .6rem; display: block; background-color: #EFE5D5;
}
.note-desc { font-size: .86rem; line-height: 1.9; color: #45534F; white-space: pre-wrap; margin: .2rem 0 .6rem; }
.note-foot { display: flex; align-items: center; gap: .4rem; font-size: .64rem; color: #A18F76; border-top: 1px dashed #EADCC8; padding-top: .55rem; }
.pin-dot { width: 6px; height: 6px; border-radius: 50%; background: var(--accent); display: inline-block; }
.empty {
  border: 1.5px dashed #DCCAB2; border-radius: 16px; background: rgba(255,252,245,.55);
  padding: 1.8rem 1.4rem; text-align: center; color: #8B7B66; font-size: .86rem; line-height: 1.85;
}
.empty strong { display: block; font-family: "KaiTi", "STKaiti", serif; font-size: 1.1rem; color: #5F5040; margin-bottom: .2rem; }

.footer-note { font-size: .66rem; color: #A99A85; line-height: 1.8; margin-top: 1.4rem; }

/* ---------- top bar account ---------- */
.topbar { padding-right: 196px; }
.st-key-topbar_wrap { position: relative; gap: 0 !important; }
.st-key-topbar_actions {
  position: absolute !important; right: 0; top: .3rem; z-index: 6;
  display: flex !important; flex-direction: row !important; gap: .4rem !important;
  width: auto !important;
}
.st-key-topbar_actions [data-testid="stElementContainer"] { width: auto !important; }
.st-key-topbar_actions button {
  height: 34px; padding: .2rem .85rem !important; font-size: .72rem !important;
  box-shadow: none !important; white-space: nowrap;
}

/* ---------- my page ---------- */
.me-head { display: flex; align-items: center; gap: .95rem; margin: .45rem 0 1.05rem; }
.me-avatar {
  width: 56px; height: 56px; border-radius: 17px; background: #2C3B3B; color: #FFF9EC;
  display: grid; place-items: center; font-family: "KaiTi", "STKaiti", serif; font-size: 1.55rem;
  box-shadow: 0 10px 22px rgba(44,59,59,.20);
}
.me-stats { display: flex; gap: .8rem; margin-bottom: .4rem; }
.me-stats > div {
  flex: 1; background: rgba(255,252,245,.92); border: 1px solid var(--line);
  border-radius: 14px; padding: 12px 16px; display: flex; flex-direction: column; gap: 2px;
  box-shadow: 0 8px 18px rgba(86,66,42,.06);
}
.me-stats strong { font-size: 1.5rem; line-height: 1.2; color: #2B3C3C; }
.me-stats span { font-size: .72rem; color: #94836C; }

/* ---------- photo dialog ---------- */
.photo-meta { margin-top: .8rem; }
.photo-meta h3 { font-size: 1.2rem; color: #27373A; margin: .35rem 0 .5rem; }
.photo-meta p { font-size: .9rem; line-height: 1.9; color: #45534F; margin: 0 0 .7rem; white-space: pre-wrap; }
section[role="dialog"] img { border-radius: 14px; max-height: 58vh; object-fit: contain; }

/* ---------- widgets ---------- */
[data-testid="stSelectbox"] div[data-baseweb="select"] > div,
[data-testid="stTextInput"] input, [data-testid="stNumberInput"] input,
[data-testid="stTextArea"] textarea {
  background: #FFFCF6 !important; border-radius: 12px !important; border-color: #E1D3BE !important;
}
textarea { line-height: 1.8 !important; }
[data-testid="stFileUploaderDropzone"] { background: #FFFCF6; border: 1.5px dashed #D9C7AE; border-radius: 14px; }
div[role="radiogroup"] { display: flex; gap: .55rem; flex-wrap: wrap; }
div[role="radiogroup"] label {
  background: #FFFCF6; border: 1px solid #E1D3BE; border-radius: 999px;
  padding: .38rem 1rem; cursor: pointer; transition: all .16s ease;
}
div[role="radiogroup"] label:has(input:checked) { background: #2C3B3B; border-color: #2C3B3B; color: #FFF9EC; }
div[role="radiogroup"] label p { color: inherit; margin: 0; }
div[role="dialog"] { background: #FBF4E8 !important; border-radius: 20px !important; }

@media (max-width: 760px) {
  .topbar-note { display: none; }
  .note-photo { height: 190px; }
  .st-key-map_hits button { font-size: .62rem; }
}
</style>
"""

# ---------------------------------------------------------------- geo helpers
@st.cache_data(show_spinner=False)
def load_geo(path_str: str, mtime: float) -> dict:
    return json.loads(Path(path_str).read_text(encoding="utf-8"))


def province_geo() -> dict:
    return load_geo(str(PROVINCE_GEO_FILE), PROVINCE_GEO_FILE.stat().st_mtime)


def district_geo(adcode: int) -> dict | None:
    for folder in (GEO, CITY_GEO):
        path = folder / f"{adcode}_full.json"
        if path.exists():
            return load_geo(str(path), path.stat().st_mtime)
    return None


def feature_polygons(feature: dict) -> list[list[list[tuple[float, float]]]]:
    geom = feature.get("geometry") or {}
    coords = geom.get("coordinates") or []
    if geom.get("type") == "Polygon":
        return [[[(float(p[0]), float(p[1])) for p in ring] for ring in coords]]
    if geom.get("type") == "MultiPolygon":
        return [[[(float(p[0]), float(p[1])) for p in ring] for ring in poly] for poly in coords]
    return []


def polygons_bbox(polygons: list[list[list[tuple[float, float]]]]):
    xs, ys = [], []
    for poly in polygons:
        for ring in poly:
            for lon, lat in ring:
                xs.append(lon)
                ys.append(lat)
    if not xs:
        return (0.0, 0.0, 0.0, 0.0)
    return (min(xs), min(ys), max(xs), max(ys))


def _in_ring(lon: float, lat: float, ring: list[tuple[float, float]]) -> bool:
    inside = False
    n = len(ring)
    for i in range(n):
        x1, y1 = ring[i]
        x2, y2 = ring[(i + 1) % n]
        if (y1 > lat) != (y2 > lat):
            hit = x1 + (lat - y1) * (x2 - x1) / (y2 - y1 + 1e-12)
            if lon < hit:
                inside = not inside
    return inside


def point_in_polygons(lon: float, lat: float, polygons: list[list[list[tuple[float, float]]]]) -> bool:
    for poly in polygons:
        if not poly or not _in_ring(lon, lat, poly[0]):
            continue
        if any(_in_ring(lon, lat, hole) for hole in poly[1:]):
            continue
        return True
    return False


def polygon_area(polygons) -> float:
    area = 0.0
    for poly in polygons:
        ring = poly[0]
        for i in range(len(ring) - 1):
            x1, y1 = ring[i]
            x2, y2 = ring[i + 1]
            area += x1 * y2 - x2 * y1
    return abs(area) / 2


class Projector:
    """经纬度到像素：用中心纬度修正经度，保证形状不变形。"""

    def __init__(self, bbox, width: int, height: int, pad: float = 0.0):
        lon0, lat0, lon1, lat1 = bbox
        self.k = math.cos(math.radians((lat0 + lat1) / 2))
        sx = max((lon1 - lon0) * self.k, 1e-9)
        sy = max(lat1 - lat0, 1e-9)
        self.scale = min((width - 2 * pad) / sx, (height - 2 * pad) / sy)
        self.width, self.height = width, height
        self.mid_lon = (lon0 + lon1) / 2
        self.mid_lat = (lat0 + lat1) / 2

    def xy(self, lon: float, lat: float) -> tuple[float, float]:
        x = self.width / 2 + (lon - self.mid_lon) * self.k * self.scale
        y = self.height / 2 - (lat - self.mid_lat) * self.scale
        return x, y


def canvas_height(bbox, width: int) -> int:
    lon0, lat0, lon1, lat1 = bbox
    k = math.cos(math.radians((lat0 + lat1) / 2))
    sx = max((lon1 - lon0) * k, 1e-9)
    sy = max(lat1 - lat0, 1e-9)
    return max(320, round(width * sy / sx))


@st.cache_data(show_spinner=False)
def province_features() -> list[dict]:
    data = province_geo()
    out = []
    for feat in data.get("features", []):
        props = feat.get("properties") or {}
        polys = feature_polygons(feat)
        center = props.get("center") or [0, 0]
        out.append(
            {
                "name": props.get("name", ""),
                "short": CITY_SHORT.get(props.get("name", ""), props.get("name", "").replace("市", "")),
                "adcode": int(props.get("adcode", 0)),
                "polys": polys,
                "bbox": polygons_bbox(polys),
                "center": (float(center[0]), float(center[1]),
                           float(props.get("centroid", [center[0], center[1]])[0]),
                           float(props.get("centroid", [center[0], center[1]])[1])),
                "area": polygon_area(polys),
            }
        )
    return out


@st.cache_data(show_spinner=False)
def district_features(adcode: int) -> list[dict]:
    data = district_geo(adcode)
    if not data:
        return []
    out = []
    for feat in data.get("features", []):
        props = feat.get("properties") or {}
        polys = feature_polygons(feat)
        center = props.get("center") or [0, 0]
        out.append(
            {
                "name": props.get("name", ""),
                "polys": polys,
                "bbox": polygons_bbox(polys),
                "center": (float(center[0]), float(center[1])),
                "area": polygon_area(polys),
            }
        )
    return out


@st.cache_data(show_spinner=False)
def all_county_polys() -> list[list[list[tuple[float, float]]]]:
    """全省所有区县的边界，用于省图的细分线。"""
    out: list[list[list[tuple[float, float]]]] = []
    for feat in province_features():
        data = district_geo(feat["adcode"])
        if not data:
            continue
        for sub in data.get("features", []):
            out.extend(feature_polygons(sub))
    return out


# ---------------------------------------------------------------- font
FONT_CANDIDATES = [
    "C:/Windows/Fonts/msyhbd.ttc",
    "C:/Windows/Fonts/msyh.ttc",
    "C:/Windows/Fonts/simhei.ttf",
    "C:/Windows/Fonts/simsun.ttc",
    str(ASSETS / "fonts" / "ZCOOLKuaiLe-Regular.ttf"),
    "/System/Library/Fonts/PingFang.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
]


@st.cache_resource(show_spinner=False)
def _font_path() -> str:
    for path in FONT_CANDIDATES:
        if Path(path).exists():
            return path
    return ""


def load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    path = _font_path()
    if path:
        try:
            return ImageFont.truetype(path, size=size)
        except OSError:
            pass
    return ImageFont.load_default()


# ---------------------------------------------------------------- paper texture
def _textured(width: int, height: int, tones, seed: int) -> Image.Image:
    rnd = random.Random(seed)
    img = Image.new("RGB", (width, height), tones[0])
    d = ImageDraw.Draw(img)
    for _ in range(9):
        cx = rnd.randint(-int(width * .15), int(width * 1.15))
        cy = rnd.randint(-int(height * .15), int(height * 1.15))
        rx = rnd.randint(int(width * .12), int(width * .38))
        ry = rnd.randint(int(height * .10), int(height * .32))
        d.ellipse((cx - rx, cy - ry, cx + rx, cy + ry), fill=rnd.choice(tones))
    img = img.filter(ImageFilter.GaussianBlur(max(16, width // 45)))
    noise = Image.effect_noise((width, height), 24).convert("L")
    img = Image.blend(img, Image.merge("RGB", (noise, noise, noise)), 0.05)
    return img


def paper_blue(width: int, height: int) -> Image.Image:
    return _textured(width, height, [(191, 217, 225), (202, 226, 232), (180, 209, 219), (211, 231, 237)], 11)


def paper_cream(width: int, height: int) -> Image.Image:
    return _textured(width, height, [(250, 242, 229), (247, 239, 224), (252, 245, 234), (245, 235, 219)], 23)


# ---------------------------------------------------------------- map drawing
def _poly_points(projector: Projector, ring):
    return [(int(x), int(y)) for x, y in (projector.xy(lon, lat) for lon, lat in ring)]


def _fill_polygons(img: Image.Image, projector: Projector, polygons, color) -> None:
    d = ImageDraw.Draw(img)
    for poly in polygons:
        d.polygon(_poly_points(projector, poly[0]), fill=color)
        for hole in poly[1:]:
            d.polygon(_poly_points(projector, hole), fill=color)


def _stroke_polygons(img: Image.Image, projector: Projector, polygons, color, width: int) -> None:
    d = ImageDraw.Draw(img)
    for poly in polygons:
        for ring in poly:
            pts = _poly_points(projector, ring)
            if len(pts) > 2:
                d.line(pts + [pts[0]], fill=color, width=max(1, width), joint="curve")


def _land_mask(size, projector: Projector, polygons) -> Image.Image:
    mask = Image.new("L", size, 0)
    d = ImageDraw.Draw(mask)
    for poly in polygons:
        d.polygon(_poly_points(projector, poly[0]), fill=255)
        for hole in poly[1:]:
            d.polygon(_poly_points(projector, hole), fill=0)
    return mask


def _land_with_shadow(img: Image.Image, projector: Projector, polygons, fill=LAND_RGB):
    w, h = img.size
    mask = _land_mask(img.size, projector, polygons)
    shadow = mask.filter(ImageFilter.GaussianBlur(max(5, w // 220)))
    img.paste(Image.new("RGB", (w, h), (52, 86, 98)), (0, max(2, w // 260)), shadow)
    img.paste(Image.new("RGB", (w, h), fill), (0, 0), mask)


class LabelPlacer:
    def __init__(self):
        self.rects: list[tuple[float, float, float, float]] = []

    def hit(self, box) -> bool:
        for x0, y0, x1, y1 in self.rects:
            if box[0] < x1 and box[2] > x0 and box[1] < y1 and box[3] > y0:
                return True
        return False

    def place(self, box, tries: int = 3) -> bool:
        if not self.hit(box):
            self.rects.append(box)
            return True
        return False


def _text_box(draw, text, font, cx, cy, anchor="mm"):
    left, top, right, bottom = draw.textbbox((cx, cy), text, font=font, anchor=anchor)
    return left, top, right, bottom


def _draw_label(canvas: Image.Image, draw: ImageDraw.ImageDraw, text: str, cx: float, cy: float,
                font, color, placer: LabelPlacer | None = None) -> None:
    box = _text_box(draw, text, font, cx, cy)
    pad = int(font.size * 0.25)
    padded = (box[0] - pad, box[1] - pad, box[2] + pad, box[3] + pad)
    if placer is not None:
        shifted = padded
        for i in range(4):
            if not placer.hit(shifted):
                break
            shifted = (shifted[0], shifted[1] - (padded[3] - padded[1] + 4), shifted[2], shifted[3] - (padded[3] - padded[1] + 4))
        if placer.hit(shifted):
            return
        placer.rects.append(shifted)
        dy = shifted[1] - padded[1]
        cy = cy + dy
    draw.text((cx, cy), text, font=font, fill=color, anchor="mm")


def _plate(img: Image.Image, text: str, xy, font) -> None:
    d = ImageDraw.Draw(img)
    box = d.textbbox((0, 0), text, font=font)
    w = box[2] - box[0] + int(font.size * 1.4)
    h = box[3] - box[1] + int(font.size * 0.9)
    x, y = xy
    d.rounded_rectangle([x, y, x + w, y + h], radius=h // 2, fill=(255, 252, 245), outline=(214, 199, 176), width=1)
    d.text((x + w / 2, y + h / 2), text, font=font, fill=(122, 106, 82), anchor="mm")


def _dash_line(draw, a, b, fill, width: int, dash: float, gap: float) -> None:
    x0, y0 = a
    x1, y1 = b
    length = math.hypot(x1 - x0, y1 - y0)
    if length <= 0:
        return
    ux, uy = (x1 - x0) / length, (y1 - y0) / length
    t = 0.0
    while t < length:
        end = min(t + dash, length)
        draw.line([(x0 + ux * t, y0 + uy * t), (x0 + ux * end, y0 + uy * end)], fill=fill, width=width)
        t = end + gap


def _graticule(img: Image.Image, proj: Projector, bbox) -> None:
    """经纬网：先画在水面上，陆地会盖住它，只在蓝色区域露出，像纸质地图。"""
    d = ImageDraw.Draw(img)
    span = max(bbox[2] - bbox[0], bbox[3] - bbox[1])
    step = next((s for s in (2.0, 1.0, 0.5, 0.2, 0.05, 0.02) if span / s >= 4), 0.02)
    color = (168, 194, 203)
    dash, gap = 9 * S, 7 * S
    lon = math.ceil(bbox[0] / step) * step
    while lon <= bbox[2] + 1e-9:
        x, _ = proj.xy(lon, bbox[1])
        _dash_line(d, (x, 0), (x, img.size[1]), color, max(1, int(0.9 * S)), dash, gap)
        lon += step
    lat = math.ceil(bbox[1] / step) * step
    while lat <= bbox[3] + 1e-9:
        _, y = proj.xy(bbox[0], lat)
        _dash_line(d, (0, y), (img.size[0], y), color, max(1, int(0.9 * S)), dash, gap)
        lat += step


def _land_grain(canvas: Image.Image, proj: Projector, polys, alpha: float = 0.20) -> None:
    mask = _land_mask(canvas.size, proj, polys)
    tex = paper_cream(*canvas.size)
    canvas.paste(Image.blend(canvas, tex, alpha), (0, 0), mask)
    # 撒一点纸纤维斑点，让大块陆地不至于太平
    d = ImageDraw.Draw(canvas)
    w, h = canvas.size
    rnd = random.Random(7)
    dot = max(1, int(0.7 * S))
    for _ in range(5200):
        x = rnd.randrange(dot, w - dot)
        y = rnd.randrange(dot, h - dot)
        if mask.getpixel((x, y)) > 40:
            d.rectangle([x, y, x + dot, y + dot], fill=(208, 190, 162))


def _smooth(points, rounds: int = 2):
    pts = list(points)
    for _ in range(rounds):
        out = [pts[0]]
        for i in range(len(pts) - 1):
            p, q = pts[i], pts[i + 1]
            out.append((0.75 * p[0] + 0.25 * q[0], 0.75 * p[1] + 0.25 * q[1]))
            out.append((0.25 * p[0] + 0.75 * q[0], 0.25 * p[1] + 0.75 * q[1]))
        out.append(pts[-1])
        pts = out
    return pts


def _draw_rivers(canvas: Image.Image, proj: Projector, polys, rivers, width_px: int) -> None:
    if not rivers:
        return
    line = Image.new("L", canvas.size, 0)
    d = ImageDraw.Draw(line)
    for _, points in rivers:
        pix = _smooth([proj.xy(lon, lat) for lon, lat in points])
        if len(pix) > 1:
            d.line([(int(x), int(y)) for x, y in pix], fill=255, width=max(1, width_px), joint="curve")
    line = ImageChops.multiply(line, _land_mask(canvas.size, proj, polys))
    line = line.filter(ImageFilter.GaussianBlur(max(0.8, width_px // 5)))
    line = line.point(lambda v: int(v * 0.58))
    canvas.paste(Image.new("RGB", canvas.size, (126, 172, 192)), (0, 0), line)


def _scale_bar(canvas: Image.Image, proj: Projector, font) -> None:
    d = ImageDraw.Draw(canvas)
    w, h = canvas.size
    km_per_px = 111.32 / proj.scale
    candidates = (1, 2, 5, 10, 20, 25, 50, 100, 200, 500)
    limit = w - 90 * S
    km = min(candidates, key=lambda c: abs(c / km_per_px - 120 * S))
    while candidates.index(km) > 0 and km / km_per_px > limit:
        km = candidates[candidates.index(km) - 1]
    px = min(km / km_per_px, limit)
    x1 = w - 30 * S
    y = h - 34 * S
    x0 = x1 - px
    ink = (104, 122, 117)
    d.line([(x0, y), (x1, y)], fill=ink, width=max(1, int(1.3 * S)))
    for x in (x0, x1, (x0 + x1) / 2):
        d.line([(x, y - 4 * S), (x, y + 4 * S)], fill=ink, width=max(1, int(1.2 * S)))
    d.text(((x0 + x1) / 2, y - 11 * S), f"{km} 公里", font=font, fill=ink, anchor="mb")


def _compass(canvas: Image.Image, font) -> None:
    d = ImageDraw.Draw(canvas)
    x, y = canvas.size[0] - 34 * S, 36 * S
    ink = (104, 122, 117)
    d.line([(x, y + 12 * S), (x, y - 12 * S)], fill=ink, width=max(1, int(1.4 * S)))
    d.polygon([(x, y - 21 * S), (x - 5 * S, y - 10 * S), (x + 5 * S, y - 10 * S)], fill=(178, 98, 82))
    d.text((x, y + 16 * S), "N", font=font, fill=ink, anchor="mt")


# ---------------------------------------------------------------- province map
@st.cache_data(show_spinner=False, max_entries=4)
def draw_province_map(width: int = MAP_WIDTH) -> tuple[bytes, list[dict]]:
    features = province_features()
    lon0 = min(f["bbox"][0] for f in features)
    lat0 = min(f["bbox"][1] for f in features)
    lon1 = max(f["bbox"][2] for f in features)
    lat1 = max(f["bbox"][3] for f in features)
    pad_x = (lon1 - lon0) * 0.05
    pad_y = (lat1 - lat0) * 0.04
    bbox = (lon0 - pad_x, lat0 - pad_y * 2.4, lon1 + pad_x, lat1 + pad_y)

    W = width
    H = canvas_height(bbox, W)
    Wp, Hp = W * S, H * S
    proj = Projector(bbox, Wp, Hp, pad=int(12 * S))

    canvas = paper_blue(Wp, Hp)
    _graticule(canvas, proj, bbox)
    all_polys = [p for f in features for p in f["polys"]]
    _land_with_shadow(canvas, proj, all_polys)
    _land_grain(canvas, proj, all_polys)

    tints = TINTS
    for i, feat in enumerate(sorted(features, key=lambda f: f["area"], reverse=True)):
        _fill_polygons(canvas, proj, feat["polys"], tints[i % len(tints)])

    county_polys = all_county_polys()
    if county_polys:
        _stroke_polygons(canvas, proj, county_polys, (201, 184, 158), max(1, int(0.8 * S)))

    _draw_rivers(canvas, proj, all_polys, RIVERS, int(2.3 * S))

    for feat in features:
        _stroke_polygons(canvas, proj, feat["polys"], (132, 152, 144), max(1, int(1.6 * S)))

    # 市州名
    name_font = load_font(int(15.5 * S))
    placer = LabelPlacer()
    for feat in features:
        lon, lat = feat["center"][0], feat["center"][1]
        cx, cy = proj.xy(lon, lat)
        _draw_label(canvas, ImageDraw.Draw(canvas), feat["short"], cx, cy, name_font, (58, 74, 71), placer)

    _scale_bar(canvas, proj, load_font(int(9.5 * S)))
    _compass(canvas, load_font(int(10.5 * S)))
    _plate(canvas, "四川省 · 21 个市州", (int(16 * S), int(Hp - 40 * S)), load_font(int(11.5 * S)))

    hits = []
    for feat in features:
        x0, y0 = proj.xy(feat["bbox"][0], feat["bbox"][3])
        x1, y1 = proj.xy(feat["bbox"][2], feat["bbox"][1])
        l, r = sorted((x0 / S, x1 / S))
        t, b = sorted((y0 / S, y1 / S))
        fw, fh = r - l, b - t
        # 收缩到板块中间，避免一个大框盖住邻居
        l, r = l + fw * 0.19, r - fw * 0.19
        t, b = t + fh * 0.19, b - fh * 0.19
        width_pct = max(3.0, (r - l) / W * 100)
        height_pct = max(2.4, (b - t) / H * 100)
        cx_pct = (l + r) / 2 / W * 100
        cy_pct = (t + b) / 2 / H * 100
        hits.append(
            {
                "adcode": feat["adcode"],
                "name": feat["name"],
                "short": feat["short"],
                "area": feat["area"],
                "left": cx_pct - width_pct / 2,
                "top": cy_pct - height_pct / 2,
                "width": width_pct,
                "height": height_pct,
            }
        )
    hits.sort(key=lambda h: h["area"], reverse=True)

    out = canvas.resize((W, H), Image.LANCZOS)
    buf = io.BytesIO()
    out.save(buf, format="JPEG", quality=89, optimize=True)
    return buf.getvalue(), hits


# ---------------------------------------------------------------- pins
def _pin_shapes(cx: float, cy: float, r: float):
    ccy = cy - 1.62 * r
    circle = (cx - r, ccy - r, cx + r, ccy + r)
    tri = [(cx - 0.62 * r, ccy + 0.5 * r), (cx, cy), (cx + 0.62 * r, ccy + 0.5 * r)]
    return circle, tri


def _draw_pin_shape(draw, cx, cy, r, color, alpha=255):
    circle, tri = _pin_shapes(cx, cy, r)
    fill = (color[0], color[1], color[2], alpha) if len(color) == 3 else color
    draw.ellipse(circle, fill=fill)
    draw.polygon([(int(x), int(y)) for x, y in tri], fill=fill)


def _draw_pin_body(overlay: Image.Image, cx: float, cy: float, r: float, rgb) -> None:
    d = ImageDraw.Draw(overlay)
    # 投影阴影
    _draw_pin_shape(d, cx, cy + 3.2 * S / 2, r + 1.5 * S, (45, 60, 60, 60))
    # 白边
    _draw_pin_shape(d, cx, cy, r + 2.0 * S, (255, 252, 245, 250))
    # 钉身
    _draw_pin_shape(d, cx, cy, r, (rgb[0], rgb[1], rgb[2], 255))


def _draw_pin_chip(overlay: Image.Image, cx: float, cy: float, r: float, rgb, label: str,
                   count: int, chip_font, placer: LabelPlacer) -> None:
    d = ImageDraw.Draw(overlay)
    text = label if count <= 1 else f"{label} · {count}"
    tw = d.textlength(text, font=chip_font)
    cw = tw + 14 * S
    ch = 21 * S
    ccy = cy - 1.62 * r
    bx = min(max(cx - cw / 2, 6 * S), overlay.size[0] - cw - 6 * S)
    by = ccy - r - 7 * S - ch
    box = (bx, by, bx + cw, by + ch)
    for _ in range(4):
        if not placer.hit(box):
            break
        box = (box[0], box[1] - ch - 4 * S, box[2], box[3] - ch - 4 * S)
    if placer.hit(box):
        return
    placer.rects.append(box)
    d.rounded_rectangle(
        [int(box[0]), int(box[1]), int(box[2]), int(box[3])],
        radius=int(ch / 2),
        fill=(255, 252, 245, 242),
        outline=(rgb[0], rgb[1], rgb[2], 235),
        width=max(1, int(1.3 * S)),
    )
    d.text(((box[0] + box[2]) / 2, (box[1] + box[3]) / 2), text,
           font=chip_font, fill=(52, 66, 62, 255), anchor="mm")


def _group_pins(posts: list[dict]) -> list[dict]:
    groups: dict[tuple[str, str], list[dict]] = {}
    for post in posts:
        key = (post.get("spot", ""), post.get("type", "种草"))
        groups.setdefault(key, []).append(post)
    return [
        {
            "spot": spot,
            "type": kind,
            "count": len(items),
            "lon": sum(float(p["lon"]) for p in items) / len(items),
            "lat": sum(float(p["lat"]) for p in items) / len(items),
        }
        for (spot, kind), items in groups.items()
    ]


def _cluster_pins(groups: list[dict], proj: Projector, threshold: float) -> list[dict]:
    clusters: list[dict] = []
    for g in groups:
        x, y = proj.xy(g["lon"], g["lat"])
        placed = False
        for c in clusters:
            dx, dy = c["x"] - x, c["y"] - y
            if math.hypot(dx, dy) < threshold:
                c["items"].append(g)
                c["x"] = sum(proj.xy(i["lon"], i["lat"])[0] for i in c["items"]) / len(c["items"])
                c["y"] = sum(proj.xy(i["lon"], i["lat"])[1] for i in c["items"]) / len(c["items"])
                placed = True
                break
        if not placed:
            clusters.append({"x": x, "y": y, "items": [g]})
    return clusters


def _draw_pins(canvas: Image.Image, proj: Projector, posts: list[dict],
               core_bbox: tuple[float, float, float, float] | None = None) -> Image.Image:
    if not posts:
        return canvas
    groups = _group_pins(posts)
    clusters = _cluster_pins(groups, proj, threshold=24 * S)
    overlay = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    chip_font = load_font(int(11.5 * S))
    placer = LabelPlacer()

    pins = []
    for cluster in clusters:
        kinds = sorted({g["type"] for g in cluster["items"]}, key=lambda k: k != "种草")
        spots = {g["spot"] for g in cluster["items"]}
        if len(spots) == 1:
            label = next(iter(spots))
        else:
            in_core = bool(core_bbox) and (
                core_bbox[0] <= cluster["x"] <= core_bbox[2]
                and core_bbox[1] <= cluster["y"] <= core_bbox[3]
            )
            label = "中心城区" if in_core else "多处景点"
        for idx, kind in enumerate(kinds):
            count = sum(g["count"] for g in cluster["items"] if g["type"] == kind)
            offset = 0.0 if len(kinds) == 1 else (-13 * S if idx == 0 else 13 * S)
            pins.append(
                {
                    "x": cluster["x"] + offset,
                    "y": cluster["y"],
                    "rgb": GREEN_RGB if kind == "种草" else RED_RGB,
                    "label": label,
                    "count": count,
                }
            )

    body_r = 12.5 * S
    for pin in pins:
        placer.rects.append(
            (pin["x"] - body_r - 3 * S, pin["y"] - 2.7 * body_r, pin["x"] + body_r + 3 * S, pin["y"] + 3 * S)
        )
    for pin in sorted(pins, key=lambda p: p["y"]):
        _draw_pin_body(overlay, pin["x"], pin["y"], body_r, pin["rgb"])
    for pin in sorted(pins, key=lambda p: p["y"], reverse=True):
        _draw_pin_chip(overlay, pin["x"], pin["y"], body_r, pin["rgb"],
                       pin["label"], pin["count"], chip_font, placer)

    return Image.alpha_composite(canvas.convert("RGBA"), overlay).convert("RGB")


# ---------------------------------------------------------------- city map
def _city_feature(adcode: int) -> dict | None:
    for feat in province_features():
        if feat["adcode"] == adcode:
            return feat
    return None


def _view_bbox(city: dict, view: str) -> tuple[float, float, float, float]:
    if view in CITY_VIEWS.get(city["name"], {}):
        return CITY_VIEWS[city["name"]][view]
    lon0, lat0, lon1, lat1 = city["bbox"]
    px = (lon1 - lon0) * 0.06
    py = (lat1 - lat0) * 0.06
    return (lon0 - px, lat0 - py, lon1 + px, lat1 + py)


def _post_signature(posts: list[dict]) -> tuple:
    return tuple(
        sorted(
            (p.get("spot", ""), p.get("type", ""), round(float(p.get("lon", 0)), 5), round(float(p.get("lat", 0)), 5))
            for p in posts
        )
    )


@st.cache_data(show_spinner=False, max_entries=24)
def draw_city_map(adcode: int, view: str, posts_sig: tuple, width: int = MAP_WIDTH) -> bytes:
    city = _city_feature(adcode)
    if city is None:
        return b""
    posts = [dict(zip(("spot", "type", "lon", "lat"), row)) for row in posts_sig]

    bbox = _view_bbox(city, view)
    W = width
    H = canvas_height(bbox, W)
    Wp, Hp = W * S, H * S
    proj = Projector(bbox, Wp, Hp, pad=int(14 * S))

    districts = district_features(adcode)

    if view == "全域":
        canvas = paper_blue(Wp, Hp)
        _graticule(canvas, proj, bbox)
        _land_with_shadow(canvas, proj, city["polys"])
    else:
        canvas = paper_cream(Wp, Hp)
        _graticule(canvas, proj, bbox)
        _fill_polygons(canvas, proj, city["polys"], LAND_RGB)
    _land_grain(canvas, proj, city["polys"], alpha=0.30 if view != "全域" else 0.24)

    tints = TINTS
    if districts:
        for i, dist in enumerate(sorted(districts, key=lambda d: d["area"], reverse=True)):
            _fill_polygons(canvas, proj, dist["polys"], tints[i % len(tints)])

    _draw_rivers(canvas, proj, city["polys"], CITY_RIVERS.get(city["name"], []), int(1.9 * S))

    if districts:
        for dist in districts:
            _stroke_polygons(canvas, proj, dist["polys"], (154, 168, 158), max(1, int(1.05 * S)))

    if view == "全域":
        _stroke_polygons(canvas, proj, city["polys"], (122, 143, 135), max(1, int(2.4 * S)))

    # 区县名（太小的区县不标，避免中心城区挤成一团）
    if districts:
        dfont = load_font(int(10.5 * S))
        dplacer = LabelPlacer()
        min_w = 110 if view == "全域" else 58
        min_h = 46 if view == "全域" else 26
        for dist in sorted(districts, key=lambda d: d["area"], reverse=True):
            x0, y0 = proj.xy(dist["bbox"][0], dist["bbox"][3])
            x1, y1 = proj.xy(dist["bbox"][2], dist["bbox"][1])
            if (abs(x1 - x0) / S < min_w) or (abs(y1 - y0) / S < min_h):
                continue
            cx, cy = proj.xy(dist["center"][0], dist["center"][1])
            if not (40 < cx < Wp - 40 and 40 < cy < Hp - 40):
                continue
            _draw_label(canvas, ImageDraw.Draw(canvas), dist["name"], cx, cy, dfont, (150, 133, 108), dplacer)

    core = CITY_VIEWS.get(city["name"], {}).get("中心城区")
    core_px = None
    if core:
        x0, y0 = proj.xy(core[0], core[3])
        x1, y1 = proj.xy(core[2], core[1])
        core_px = (min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))
    canvas = _draw_pins(canvas, proj, posts, core_px)
    _scale_bar(canvas, proj, load_font(int(9.5 * S)))
    _compass(canvas, load_font(int(10.5 * S)))
    _plate(canvas, f"{city['short']} · GPS 钉图", (int(16 * S), int(Hp - 38 * S)), load_font(int(11 * S)))

    out = canvas.resize((W, H), Image.LANCZOS)
    buf = io.BytesIO()
    out.save(buf, format="JPEG", quality=91, optimize=True)
    return buf.getvalue()


# ---------------------------------------------------------------- database (Postgres / Supabase)
def _db_url() -> str | None:
    """从 Streamlit secrets 或环境变量读连接串；没有就退回本地文件，保证本地/云端都能跑。"""
    try:
        url = st.secrets["database"]["url"]
        if url:
            return str(url)
    except Exception:
        pass
    return os.environ.get("DATABASE_URL") or os.environ.get("POSTGRES_URL") or None


def db_enabled() -> bool:
    return pglib is not None and bool(_db_url())


def _db_connect():
    url = _db_url()
    if not url:
        raise RuntimeError("no database url")
    parsed = urlparse(url)
    kwargs = dict(
        user=unquote(parsed.username or ""),
        password=unquote(parsed.password or ""),
        host=parsed.hostname or "localhost",
        port=parsed.port or 5432,
        database=(parsed.path or "/").lstrip("/") or "postgres",
        timeout=30,
    )
    # Supabase 等云端强制 SSL；失败时降级尝试明文（兼容本地 pg）
    try:
        return pglib.connect(ssl_context=ssl.create_default_context(), **kwargs)
    except Exception:
        return pglib.connect(**kwargs)


def _db_ensure_tables(cur) -> None:
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS travel_posts (
            id TEXT PRIMARY KEY,
            city TEXT,
            city_adcode INTEGER,
            spot TEXT,
            type TEXT,
            note_desc TEXT,
            lon DOUBLE PRECISION,
            lat DOUBLE PRECISION,
            img_base64 TEXT,
            img_mime TEXT,
            img_pos TEXT,
            created_at TEXT,
            author TEXT
        )
        """
    )
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS travel_users (
            name TEXT PRIMARY KEY,
            salt TEXT NOT NULL,
            hash TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """
    )


def _db_load_posts() -> list[dict]:
    conn = _db_connect()
    try:
        cur = conn.cursor()
        _db_ensure_tables(cur)
        cur.execute(
            "SELECT id, city, city_adcode, spot, type, note_desc, lon, lat, "
            "img_base64, img_mime, img_pos, created_at, author FROM travel_posts"
        )
        cols = ["id", "city", "city_adcode", "spot", "type", "desc", "lon", "lat",
                "img_base64", "img_mime", "img_pos", "created_at", "author"]
        out = []
        for row in cur.fetchall():
            item = dict(zip(cols, row))
            try:
                item["lon"], item["lat"] = float(item["lon"]), float(item["lat"])
            except (TypeError, ValueError):
                continue
            if not (math.isfinite(item["lon"]) and math.isfinite(item["lat"])):
                continue
            out.append(item)
        conn.commit()
        return out
    finally:
        conn.close()


def _db_sync_posts(posts: list[dict]) -> None:
    conn = _db_connect()
    try:
        cur = conn.cursor()
        _db_ensure_tables(cur)
        keep = [str(p.get("id")) for p in posts]
        if keep:
            marks = ",".join(["%s"] * len(keep))
            cur.execute(f"DELETE FROM travel_posts WHERE id NOT IN ({marks})", tuple(keep))
        else:
            cur.execute("DELETE FROM travel_posts")
        for p in posts:
            cur.execute(
                "INSERT INTO travel_posts (id, city, city_adcode, spot, type, note_desc, lon, lat, "
                "img_base64, img_mime, img_pos, created_at, author) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) "
                "ON CONFLICT (id) DO UPDATE SET city=EXCLUDED.city, city_adcode=EXCLUDED.city_adcode, "
                "spot=EXCLUDED.spot, type=EXCLUDED.type, note_desc=EXCLUDED.note_desc, lon=EXCLUDED.lon, "
                "lat=EXCLUDED.lat, img_base64=EXCLUDED.img_base64, img_mime=EXCLUDED.img_mime, "
                "img_pos=EXCLUDED.img_pos, created_at=EXCLUDED.created_at, author=EXCLUDED.author",
                (
                    str(p.get("id")),
                    p.get("city"),
                    p.get("city_adcode"),
                    p.get("spot"),
                    p.get("type"),
                    p.get("desc"),
                    float(p.get("lon")),
                    float(p.get("lat")),
                    p.get("img_base64"),
                    p.get("img_mime"),
                    p.get("img_pos"),
                    p.get("created_at"),
                    p.get("author"),
                ),
            )
        conn.commit()
    finally:
        conn.close()


def _db_load_users() -> dict:
    conn = _db_connect()
    try:
        cur = conn.cursor()
        _db_ensure_tables(cur)
        cur.execute("SELECT name, salt, hash, created_at FROM travel_users")
        return {name: {"salt": salt, "hash": hsh, "created_at": ca}
                for name, salt, hsh, ca in cur.fetchall()}
    finally:
        conn.close()


def _db_sync_users(users: dict) -> None:
    conn = _db_connect()
    try:
        cur = conn.cursor()
        _db_ensure_tables(cur)
        keep = list(users.keys())
        if keep:
            marks = ",".join(["%s"] * len(keep))
            cur.execute(f"DELETE FROM travel_users WHERE name NOT IN ({marks})", tuple(keep))
        else:
            cur.execute("DELETE FROM travel_users")
        for name, rec in users.items():
            cur.execute(
                "INSERT INTO travel_users (name, salt, hash, created_at) VALUES (%s,%s,%s,%s) "
                "ON CONFLICT (name) DO UPDATE SET salt=EXCLUDED.salt, hash=EXCLUDED.hash, "
                "created_at=EXCLUDED.created_at",
                (name, rec.get("salt"), rec.get("hash"), rec.get("created_at")),
            )
        conn.commit()
    finally:
        conn.close()


# ---------------------------------------------------------------- auth cookie（刷新浏览器也保持登录）
def _auth_secret() -> bytes:
    """签名密钥：优先 Streamlit secrets[auth][secret]（云端必填），否则本地 .auth_key。"""
    try:
        s = st.secrets["auth"]["secret"]
        if s:
            return str(s).encode("utf-8")
    except Exception:
        pass
    if AUTH_KEY_FILE.exists():
        try:
            data = AUTH_KEY_FILE.read_bytes()
            if data:
                return data
        except OSError:
            pass
    key = os.urandom(32)
    try:
        AUTH_KEY_FILE.write_bytes(key)
    except OSError:
        pass
    return key


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _make_token(username: str) -> str:
    expiry = int((datetime.now() + timedelta(seconds=COOKIE_MAX_AGE)).timestamp())
    payload = f"{username}|{expiry}"
    sig = hmac.new(_auth_secret(), payload.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{_b64url(payload.encode('utf-8'))}.{sig}"


def _verify_token(raw: str) -> str | None:
    """校验 cookie token：HMAC 签名正确且未过期才返回用户名，否则 None。"""
    try:
        payload_b64, sig = raw.split(".", 1)
        payload = _b64url_decode(payload_b64).decode("utf-8")
        username, expiry_s = payload.rsplit("|", 1)
        if int(expiry_s) < int(datetime.now().timestamp()):
            return None
        expect = hmac.new(_auth_secret(), f"{username}|{expiry_s}".encode("utf-8"),
                          hashlib.sha256).hexdigest()
        if hmac.compare_digest(sig, expect):
            return username
    except Exception:
        return None
    return None


def read_login_cookie() -> str | None:
    """从浏览器 cookie 还原登录用户名：校验 HMAC 签名 + 过期时间。"""
    try:
        cookies = getattr(getattr(st, "context", None), "cookies", None)
        if cookies is None:
            return None
        raw = cookies.get(COOKIE_NAME)
        if not raw:
            return None
    except Exception:
        return None
    return _verify_token(raw)


def _inject_cookie(js: str) -> None:
    components.html(f"<script>{js}</script>", height=0, width=0)


def set_login_cookie(username: str) -> None:
    token = _make_token(username)
    _inject_cookie(
        f'document.cookie = "{COOKIE_NAME}={token}; path=/; max-age={COOKIE_MAX_AGE}; SameSite=Lax";'
    )


def clear_login_cookie() -> None:
    _inject_cookie(f'document.cookie = "{COOKIE_NAME}=; path=/; max-age=0; SameSite=Lax";')


def restore_session_from_cookie() -> None:
    """每个会话开始时调用：还没登录但 cookie 有效就自动恢复，解决刷新退回未登录。"""
    if st.session_state.get("user"):
        return
    name = read_login_cookie()
    if name:
        st.session_state["user"] = name


# ---------------------------------------------------------------- data（DB 优先，无库回退 JSON）
def load_posts() -> list[dict]:
    if db_enabled():
        try:
            return _db_load_posts()
        except Exception as exc:
            st.warning(f"数据库读取出错，临时改用本地文件：{exc}")
    if not DATA_FILE.exists():
        return []
    try:
        raw = json.loads(DATA_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not isinstance(raw, list):
        return []
    ok = []
    for item in raw:
        try:
            lon = float(item["lon"])
            lat = float(item["lat"])
        except (KeyError, TypeError, ValueError):
            continue
        if not (math.isfinite(lon) and math.isfinite(lat)):
            continue
        item["lon"], item["lat"] = lon, lat
        ok.append(item)
    return ok


def save_posts(posts: list[dict]) -> None:
    if db_enabled():
        try:
            _db_sync_posts(posts)
            return
        except Exception as exc:
            st.warning(f"数据库写入出错，已临时存到本地文件：{exc}")
    DATA_FILE.write_text(json.dumps(posts, ensure_ascii=False, indent=2), encoding="utf-8")


# ---------------------------------------------------------------- users（DB 优先，无库回退 JSON）
def load_users() -> dict:
    if db_enabled():
        try:
            return _db_load_users()
        except Exception as exc:
            st.warning(f"数据库读取出错，临时改用本地文件：{exc}")
    if not USERS_FILE.exists():
        return {}
    try:
        raw = json.loads(USERS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return raw if isinstance(raw, dict) else {}


def save_users(users: dict) -> None:
    if db_enabled():
        try:
            _db_sync_users(users)
            return
        except Exception as exc:
            st.warning(f"数据库写入出错，已临时存到本地文件：{exc}")
    USERS_FILE.write_text(json.dumps(users, ensure_ascii=False, indent=2), encoding="utf-8")


def hash_password(password: str, salt: str) -> str:
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt), 60000).hex()


def current_user() -> str | None:
    return st.session_state.get("user")


def my_posts() -> list[dict]:
    user = current_user()
    if not user:
        return []
    return [p for p in load_posts() if p.get("author") == user]


def posts_of(city_name: str) -> list[dict]:
    return [p for p in load_posts() if p.get("city") == city_name]


def count_marks(posts: list[dict]) -> tuple[int, int]:
    green = sum(1 for p in posts if p.get("type") == "种草")
    red = sum(1 for p in posts if p.get("type") == "避雷")
    return green, red


def fmt_time(iso_text: str) -> str:
    try:
        dt = datetime.fromisoformat(iso_text)
    except (TypeError, ValueError):
        return "刚刚"
    seconds = (datetime.now() - dt).total_seconds()
    if seconds < 60:
        return "刚刚"
    if seconds < 3600:
        return f"{int(seconds // 60)} 分钟前"
    if seconds < 86400:
        return f"{int(seconds // 3600)} 小时前"
    if seconds < 7 * 86400:
        return f"{int(seconds // 86400)} 天前"
    return dt.strftime("%Y-%m-%d")


def encode_image(source, max_side: int = 1280, quality: int = 86) -> tuple[str, str]:
    if isinstance(source, (str, Path)):
        img = Image.open(source)
    else:
        img = Image.open(io.BytesIO(source.getvalue()))
    img = ImageOps.exif_transpose(img)
    if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
        img = img.convert("RGBA")
        bg = Image.new("RGB", img.size, (255, 252, 245))
        bg.paste(img, mask=img.split()[-1])
        img = bg
    else:
        img = img.convert("RGB")
    img.thumbnail((max_side, max_side), Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=quality, optimize=True)
    return base64.b64encode(buf.getvalue()).decode("ascii"), "image/jpeg"


# ---------------------------------------------------------------- html bits
def esc(text: object) -> str:
    return html.escape(str(text), quote=True)


def note_card(post: dict) -> str:
    is_green = post.get("type") == "种草"
    accent = GREEN if is_green else RED
    badge_class = "green" if is_green else "red"
    label = "种草" if is_green else "避雷"
    city = post.get("city", "")
    lon = float(post.get("lon", 0))
    lat = float(post.get("lat", 0))
    author = post.get("author") or "匿名旅人"

    photo_html = ""
    if post.get("img_base64"):
        mime = post.get("img_mime") or "image/jpeg"
        img_pos = post.get("img_pos") or "center"
        photo_html = (
            f'<div class="note-photo" role="img" aria-label="{esc(post.get("spot", ""))} 的现场照片" '
            f"style=\"background-image:url('data:{esc(mime)};base64,{post['img_base64']}');"
            f'background-position:{esc(img_pos)}\"></div>'
        )

    return (
        f'<article class="note-card" style="--accent:{accent};">'
        '<div class="note-head"><div>'
        f'<span class="badge {badge_class}">{label}</span>'
        f'<h3>{esc(post.get("spot", "未命名地点"))}</h3>'
        "</div>"
        f'<span class="note-time">{esc(fmt_time(post.get("created_at", "")))}</span>'
        "</div>"
        f"{photo_html}"
        f'<p class="note-desc">{esc(post.get("desc", ""))}</p>'
        '<div class="note-foot"><span class="pin-dot"></span>'
        f"{esc(city)} · {lon:.4f}E {lat:.4f}N · {esc(author)}"
        "</div></article>"
    )


def topbar(note: str) -> None:
    user = current_user()
    with st.container(key="topbar_wrap"):
        st.markdown(
            f"""
            <div class="topbar">
              <div class="brand">
                <div class="brand-mark">川</div>
                <div>
                  <div class="brand-name">川行手记</div>
                  <div class="brand-sub">SICHUAN TRAVEL NOTES</div>
                </div>
              </div>
              <div class="topbar-note">{esc(note)}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        with st.container(key="topbar_actions"):
            if user:
                st.button(f"@{user}", key="nav_me", on_click=goto_me, width="content")
                st.button("退出", key="logout", on_click=logout_user, width="content")
            else:
                st.button("登录 / 注册", key="nav_login", on_click=open_auth, width="content")


# ---------------------------------------------------------------- dialogs
def render_note(post: dict, tag: str = "page") -> None:
    """一张笔记卡 + 查看大图 / 删除按钮。"""
    st.markdown(note_card(post), unsafe_allow_html=True)
    pid = str(post.get("id") or "")
    if not pid:
        return
    own = bool(current_user()) and post.get("author") == current_user()
    row = st.columns([1.15, 1.15, 2.7], gap="small")
    label = "查看大图" if post.get("img_base64") else "查看笔记"
    row[0].button(label, key=f"{tag}_pv_{pid}", on_click=open_photo, args=(pid,), width="content")
    if own:
        row[1].button("删除", key=f"{tag}_del_{pid}", on_click=ask_delete, args=(pid,), width="content")


@st.dialog("登录 / 注册", width="small")
def auth_dialog() -> None:
    st.markdown(
        "<div class='side-sub'>登录后，你钉下的图钉会进入「我的主页」，而且只有你能删掉它们。</div>",
        unsafe_allow_html=True,
    )
    tabs = st.tabs(["登录", "注册"])
    with tabs[0]:
        name = st.text_input("昵称", key="auth_login_name")
        pw = st.text_input("密码", type="password", key="auth_login_pw")
        if st.button("登录", type="primary", width="stretch"):
            record = load_users().get(name.strip())
            if not record:
                st.error("没有这个昵称，先注册一个吧。")
            elif hash_password(pw, record.get("salt", "")) != record.get("hash"):
                st.error("密码不对，再试一次。")
            else:
                st.session_state["user"] = name.strip()
                st.session_state["_set_cookie"] = name.strip()
                st.session_state["flash"] = f"欢迎回来，{name.strip()}"
                st.rerun(scope="app")
    with tabs[1]:
        name2 = st.text_input("昵称", key="auth_reg_name", placeholder="2-16 个字")
        pw2 = st.text_input("密码", type="password", key="auth_reg_pw", placeholder="至少 4 位")
        pw3 = st.text_input("再输一次密码", type="password", key="auth_reg_pw2")
        if st.button("注册并登录", type="primary", width="stretch"):
            nm = name2.strip()
            if not (2 <= len(nm) <= 16) or " " in nm:
                st.error("昵称写 2-16 个字，不要带空格。")
            elif len(pw2) < 4:
                st.error("密码至少 4 位。")
            elif pw2 != pw3:
                st.error("两次密码不一致。")
            elif nm in load_users():
                st.error("这个昵称已经被用了，换一个。")
            else:
                salt = uuid.uuid4().hex[:16]
                users = load_users()
                users[nm] = {
                    "salt": salt,
                    "hash": hash_password(pw2, salt),
                    "created_at": datetime.now().isoformat(timespec="seconds"),
                }
                save_users(users)
                st.session_state["user"] = nm
                st.session_state["_set_cookie"] = nm
                st.session_state["flash"] = f"注册成功，欢迎 {nm}"
                st.rerun(scope="app")


@st.dialog("钉一条旅行笔记", width="large")
def add_note_dialog() -> None:
    city_name = st.session_state.get("city_name", "成都市")
    city = _city_feature(int(st.session_state.get("city_adcode", 510100)))
    if city is None:
        st.error("没有找到这个城市的边界数据。")
        return

    with st.form("add_note_form", clear_on_submit=False):
        kind = st.radio("这是种草还是避雷？", ["种草", "避雷"], horizontal=True, key="new_type")

        catalog = CITY_SPOTS.get(city_name, [])
        options = [name for name, _, _ in catalog] + ["其他地点…"]
        spot_choice = st.selectbox("地点", options, key="new_spot")

        spot_name = spot_choice
        lon = lat = None
        if spot_choice == "其他地点…":
            spot_name = st.text_input("地点名称", placeholder="例如：某个小店、某个观景台", key="new_spot_name")
            c0, c1 = st.columns(2)
            lon = c0.number_input("经度 lon", value=round(city["center"][0], 4), format="%.4f", key="new_lon")
            lat = c1.number_input("纬度 lat", value=round(city["center"][1], 4), format="%.4f", key="new_lat")
            st.caption("填地图上查到的经纬度，图钉就会精确落在这个点。")
        else:
            for name, slon, slat in catalog:
                if name == spot_choice:
                    lon, lat = slon, slat
                    break

        desc = st.text_area("你的真实体验", height=110, placeholder="好吃好耍，或者踩到的坑，都写两句。", key="new_desc")
        photo = st.file_uploader("配一张现场照片（可选）", type=["jpg", "jpeg", "png", "webp"], key="new_photo")
        if photo is not None:
            st.image(photo, width=150, caption="预览 · 提交后会压缩保存")

        submitted = st.form_submit_button("钉到地图上", type="primary", width="stretch")
        cancelled = st.form_submit_button("先不写了", width="stretch")

    if cancelled:
        st.rerun(scope="app")

    if submitted:
        error = ""
        if not spot_name or len(spot_name.strip()) < 2:
            error = "地点名称至少写 2 个字。"
        elif len(desc.strip()) < 4:
            error = "评价至少写 4 个字，给后来的人一点真实信息。"
        elif lon is None or lat is None:
            error = "请选择地点或填写经纬度。"
        elif not point_in_polygons(float(lon), float(lat), city["polys"]):
            error = f"这个坐标不在{city_name}范围内，图钉会掉到水里，换一个点吧。"
        if error:
            st.error(error)
        else:
            lon_f, lat_f = float(lon), float(lat)
            img_b64 = img_mime = None
            if photo is not None:
                img_b64, img_mime = encode_image(photo)
            now = datetime.now().isoformat(timespec="seconds")
            posts = load_posts()
            posts.append(
                {
                    "id": uuid.uuid4().hex[:10],
                    "city": city_name,
                    "city_adcode": int(city["adcode"]),
                    "spot": spot_name.strip(),
                    "type": kind,
                    "desc": desc.strip(),
                    "lon": round(lon_f, 5),
                    "lat": round(lat_f, 5),
                    "img_base64": img_b64,
                    "img_mime": img_mime,
                    "img_pos": "center",
                    "created_at": now,
                    "author": current_user() or "匿名旅人",
                }
            )
            save_posts(posts)
            st.session_state["flash"] = f"已钉上：{spot_name.strip()}（{kind}）"
            st.rerun(scope="app")


@st.dialog("笔记大图", width="large")
def photo_dialog(post_id: str) -> None:
    post = next((p for p in load_posts() if str(p.get("id")) == str(post_id)), None)
    if not post:
        st.error("这条笔记已经不在了。")
        return
    if post.get("img_base64"):
        st.image(base64.b64decode(post["img_base64"]), width="stretch")
    is_green = post.get("type") == "种草"
    badge = f"<span class='badge {'green' if is_green else 'red'}'>{'种草' if is_green else '避雷'}</span>"
    st.markdown(
        f"<div class='photo-meta'>{badge}<h3>{esc(post.get('spot', '未命名地点'))}</h3>"
        f"<p>{esc(post.get('desc', ''))}</p>"
        f"<div class='note-foot'><span class='pin-dot' style=\"background:{GREEN if is_green else RED};\"></span>"
        f"{esc(post.get('city', ''))} · {float(post.get('lon', 0)):.4f}E {float(post.get('lat', 0)):.4f}N · "
        f"{esc(post.get('author') or '匿名旅人')} · {esc(fmt_time(post.get('created_at', '')))}</div></div>",
        unsafe_allow_html=True,
    )
    if current_user() and post.get("author") == current_user():
        st.button("删除这条笔记", key=f"pd_del_{post_id}", on_click=ask_delete, args=(post_id,), width="stretch")


@st.dialog("删除这条笔记？", width="small")
def delete_dialog() -> None:
    post_id = st.session_state.get("_del_id")
    post = next((p for p in load_posts() if str(p.get("id")) == str(post_id)), None)
    if not post:
        st.session_state.pop("_del_id", None)
        st.error("这条笔记已经不在了。")
        return
    st.markdown(
        f"<div class='side-sub'>「{esc(post.get('spot', '未命名地点'))}」 · {esc(post.get('type', ''))} · "
        f"{esc(post.get('city', ''))}<br>删除后不能恢复。</div>",
        unsafe_allow_html=True,
    )
    c1, c2 = st.columns(2, gap="small")
    if c1.button("确认删除", type="primary", width="stretch"):
        st.session_state.pop("_del_id", None)
        delete_note(post_id)
    if c2.button("先留着", width="stretch"):
        st.session_state.pop("_del_id", None)
        st.rerun(scope="app")


@st.dialog("旅人笔记", width="large")
def notes_dialog(kind: str) -> None:
    posts = load_posts()
    if kind != "全部":
        posts = [p for p in posts if p.get("type") == kind]
    posts = sorted(posts, key=lambda p: p.get("created_at", ""), reverse=True)

    st.markdown(
        f"<div class='side-sub'>共 {len(posts)} 条 · {esc(kind)}</div>",
        unsafe_allow_html=True,
    )
    if not posts:
        st.markdown(
            "<div class='empty'><strong>还没有这类笔记</strong>点地图上的城市，写下第一条。</div>",
            unsafe_allow_html=True,
        )
        return
    for post in posts:
        render_note(post, tag="dlg")


# ---------------------------------------------------------------- navigation
def goto_city(adcode: int) -> None:
    st.session_state["page"] = "city"
    st.session_state["city_adcode"] = int(adcode)
    city = _city_feature(int(adcode))
    st.session_state["city_name"] = city["name"] if city else "成都市"


def goto_province() -> None:
    st.session_state["page"] = "province"


def goto_me() -> None:
    st.session_state["page"] = "me"


def logout_user() -> None:
    st.session_state["_clear_cookie"] = True
    st.session_state["user"] = None
    st.session_state["page"] = "province"
    st.session_state["flash"] = "已退出登录"


def open_auth() -> None:
    st.session_state["dialog_auth"] = True


def open_add() -> None:
    if not current_user():
        st.session_state["dialog_auth"] = True
        st.session_state["flash"] = "先登录，再钉笔记"
        return
    st.session_state["dialog_add"] = True


def open_photo(post_id: str) -> None:
    st.session_state["_photo_id"] = post_id
    st.rerun(scope="app")


def ask_delete(post_id: str) -> None:
    st.session_state["_del_id"] = post_id
    st.rerun(scope="app")


def delete_note(post_id: str) -> None:
    user = current_user()
    if not user:
        st.session_state["flash"] = "先登录才能删除笔记"
        st.rerun(scope="app")
        return
    posts = load_posts()
    target = next((p for p in posts if str(p.get("id")) == str(post_id)), None)
    if target is None:
        st.rerun(scope="app")
        return
    if target.get("author") not in (user, "川行手记"):
        st.session_state["flash"] = "只能删除自己钉的笔记"
        st.rerun(scope="app")
        return
    save_posts([p for p in posts if str(p.get("id")) != str(post_id)])
    st.session_state["flash"] = f"已删除：{target.get('spot', '这条笔记')}"
    st.rerun(scope="app")


# ---------------------------------------------------------------- navigation
def open_notes(kind: str) -> None:
    st.session_state["_notes_kind"] = kind


def load_demo() -> None:
    """只在用户点按钮时插入，不做预置。"""
    if not SEED_PHOTO.exists():
        return
    b64, mime = encode_image(SEED_PHOTO, max_side=1200, quality=84)
    posts = load_posts()
    posts.append(
        {
            "id": uuid.uuid4().hex[:10],
            "city": "阿坝藏族羌族自治州",
            "city_adcode": 513200,
            "spot": "九寨沟",
            "type": "种草",
            "desc": "十月的九寨沟像被打翻的调色盘，湖水是分层的蓝绿。建议早上八点前进沟，人少，光线也软。",
            "lon": 103.9180,
            "lat": 33.2600,
            "img_base64": b64,
            "img_mime": mime,
            "img_pos": "center 18%",
            "created_at": datetime.now().isoformat(timespec="seconds"),
            "author": "川行手记",
        }
    )
    save_posts(posts)
    st.session_state["flash"] = "已插入一条示例笔记（阿坝州 · 九寨沟）"


# ---------------------------------------------------------------- pages
def render_province() -> None:
    posts = load_posts()
    total = len(posts)
    green, red = count_marks(posts)

    topbar("四川省 · 21 个市州")
    st.markdown(
        '<p class="lead">点地图上的城市板块，进入那座城市，看看旅人留下的<b>种草</b>与<b>避雷</b>。</p>',
        unsafe_allow_html=True,
    )

    img, hits = draw_province_map()
    style = "<style>" + "".join(
        f".st-key-hit_{h['adcode']}{{position:absolute!important;pointer-events:auto!important;"
        f"left:{h['left']:.3f}%;top:{h['top']:.3f}%;"
        f"width:{h['width']:.3f}%;height:{h['height']:.3f}%;}}"
        for h in hits
    ) + "</style>"
    st.markdown(style, unsafe_allow_html=True)

    with st.container(key="map_shell"):
        st.image(img, width="stretch")
        with st.container(key="map_hits"):
            for h in hits:
                st.button(
                    h["short"],
                    key=f"hit_{h['adcode']}",
                    on_click=goto_city,
                    args=(h["adcode"],),
                    width="stretch",
                )

    st.markdown(
        '<p class="map-caption">悬停可以看到城市名，点一下就能进去。地图边界来自真实行政区划，图钉位置按经纬度计算。</p>',
        unsafe_allow_html=True,
    )

    c0, c1, c2 = st.columns(3)
    with c0:
        st.button(
            f"**{total}** 条实地笔记",
            key="stat_all",
            on_click=open_notes,
            args=("全部",),
            width="stretch",
        )
    with c1:
        st.button(
            f"**{green}** 枚种草图钉",
            key="stat_green",
            on_click=open_notes,
            args=("种草",),
            width="stretch",
        )
    with c2:
        st.button(
            f"**{red}** 枚避雷图钉",
            key="stat_red",
            on_click=open_notes,
            args=("避雷",),
            width="stretch",
        )

    if total == 0:
        st.markdown(
            "<div class='empty'><strong>地图还是干净的</strong>"
            "挑一座城市进去，写下第一条笔记，图钉才会落到地图上。</div>",
            unsafe_allow_html=True,
        )
        if SEED_PHOTO.exists():
            st.button("先放一条示例笔记看看（阿坝州 · 九寨沟）", on_click=load_demo, width="content")
    else:
        latest = sorted(posts, key=lambda p: p.get("created_at", ""), reverse=True)[:2]
        st.markdown(
            "<div class='section-head'><h2>最近钉上的</h2><span class='section-count'>"
            "点上面的数字看全部</span></div>",
            unsafe_allow_html=True,
        )
        cols = st.columns(2)
        for i, post in enumerate(latest):
            with cols[i % 2]:
                render_note(post)

    st.markdown(
        "<p class='footer-note'>数据存在本地 data.json，你上传的照片也只保存在这台电脑上。</p>",
        unsafe_allow_html=True,
    )


def render_city() -> None:
    adcode = int(st.session_state.get("city_adcode", 510100))
    city = _city_feature(adcode)
    if city is None:
        st.session_state["page"] = "province"
        st.rerun()
        return
    city_name = city["name"]
    st.session_state["city_name"] = city_name
    short = city["short"]

    posts = posts_of(city_name)
    green, red = count_marks(posts)

    views = ["全域"] + list(CITY_VIEWS.get(city_name, {}).keys())
    default_view = views[0]

    topbar(f"四川省 / {short}")

    st.button("← 返回四川", on_click=goto_province, width="content")
    st.markdown(
        f"<div class='crumb'>四川省 · {esc(city_name)}</div>"
        f"<div class='city-head'><div><h1 class='city-title'>{esc(short)}</h1>"
        f"<div class='city-sub'>{len(posts)} 条实地笔记 · 图钉按 GPS 定位</div></div></div>",
        unsafe_allow_html=True,
    )

    left, right = st.columns([1.65, 1.0], gap="large")

    with right:
        st.markdown(
            f"<div class='side-title'>把脚印钉上去</div>"
            f"<div class='side-sub'>选地点、写评价、传一张照片，提交后图钉才会出现在地图上。</div>",
            unsafe_allow_html=True,
        )
        st.button("＋ 添加一条旅行笔记", type="primary", on_click=open_add, width="stretch")

        if len(views) > 1:
            st.markdown("<div class='filter-label'>地图视野</div>", unsafe_allow_html=True)
            view = st.pills(
                "视野",
                views,
                default=default_view,
                key=f"view_{adcode}",
                label_visibility="collapsed",
            )
            view = view or default_view
        else:
            view = "全域"

        st.markdown("<div class='filter-label'>只看某一类</div>", unsafe_allow_html=True)
        kinds = st.pills(
            "分类",
            ["全部", "种草", "避雷"],
            default="全部",
            key=f"filter_{adcode}",
            label_visibility="collapsed",
        )
        kinds = kinds or "全部"

        vb = _view_bbox(city, view)
        outside = [
            p for p in posts
            if not (vb[0] <= float(p["lon"]) <= vb[2] and vb[1] <= float(p["lat"]) <= vb[3])
        ]
        if outside:
            st.markdown(
                f"<div class='side-tip'>有 {len(outside)} 条笔记在这个视野外面（比如都江堰、熊猫基地）。"
                f"切到「全域」就能看到。</div>",
                unsafe_allow_html=True,
            )
            if st.button("切到全域", key=f"tofull_{adcode}", width="stretch"):
                st.session_state[f"view_{adcode}"] = "全域"
                st.rerun()

        if not posts:
            st.markdown(
                "<div class='side-tip'>这里还空着。你钉的第一枚图钉，会成为别人出发前的参考。</div>",
                unsafe_allow_html=True,
            )

    with left:
        p = posts
        img = draw_city_map(adcode, view, _post_signature(p))
        with st.container(key="city_map_card"):
            st.markdown(
                f"<div class='map-bar'><div>"
                f"<div class='map-kicker'>GPS PINS</div>"
                f"<div class='map-title'>{esc(short)} · {esc(view)}</div></div>"
                f"<div class='legend'><span><i style='background:{GREEN}'></i>种草</span>"
                f"<span><i style='background:{RED}'></i>避雷</span></div></div>",
                unsafe_allow_html=True,
            )
            st.image(img, width="stretch")
            st.markdown(
                f"<div class='map-foot'>共 {len(p)} 条笔记 · {green} 种草 / {red} 避雷。"
                f"相近的图钉会自动合并，角标数字是条数。</div>",
                unsafe_allow_html=True,
            )

    shown = posts if kinds == "全部" else [x for x in posts if x.get("type") == kinds]
    shown = sorted(shown, key=lambda x: x.get("created_at", ""), reverse=True)

    st.markdown(
        f"<div class='section-head'><h2>全部旅人笔记</h2>"
        f"<span class='section-count'>{len(shown)} 条 · 按最新排序</span></div>",
        unsafe_allow_html=True,
    )

    if not shown:
        st.markdown(
            "<div class='empty'><strong>这里还没有笔记</strong>"
            "点右侧「＋ 添加一条旅行笔记」，把真实体验留下来。</div>",
            unsafe_allow_html=True,
        )
        if SEED_PHOTO.exists() and city_name == "阿坝藏族羌族自治州":
            st.button("放一条九寨沟示例看看", on_click=load_demo, width="content")
        return

    cols = st.columns(2, gap="large")
    for i, post in enumerate(shown):
        with cols[i % 2]:
            render_note(post)


def render_me() -> None:
    user = current_user()
    topbar("我的主页")
    st.button("← 返回四川", on_click=goto_province, width="content")

    if not user:
        st.markdown(
            "<div class='empty' style='margin-top:1.2rem'><strong>还没有登录</strong>"
            "登录后，你的图钉会集中出现在这里，也方便随时删改。</div>",
            unsafe_allow_html=True,
        )
        st.button("登录 / 注册", type="primary", on_click=open_auth, width="content")
        return

    mine = sorted(my_posts(), key=lambda p: p.get("created_at", ""), reverse=True)
    green, red = count_marks(mine)
    cities = sorted({p.get("city", "") for p in mine if p.get("city")})

    st.markdown(
        f"<div class='me-head'><div class='me-avatar'>{esc(user[:1])}</div>"
        f"<div><h1 class='city-title'>{esc(user)}</h1>"
        f"<div class='city-sub'>你在四川留下的 {len(mine)} 枚图钉 · "
        f"{len(cities)} 座城市</div></div></div>",
        unsafe_allow_html=True,
    )
    st.markdown(
        f"<div class='me-stats'>"
        f"<div><strong>{len(mine)}</strong><span>条实地笔记</span></div>"
        f"<div><strong style='color:{GREEN}'>{green}</strong><span>枚种草图钉</span></div>"
        f"<div><strong style='color:{RED}'>{red}</strong><span>枚避雷图钉</span></div>"
        f"</div>",
        unsafe_allow_html=True,
    )

    if not mine:
        st.markdown(
            "<div class='empty'><strong>你的地图还是干净的</strong>"
            "进入任意城市，写下第一条笔记，图钉就会出现在这里。</div>",
            unsafe_allow_html=True,
        )
        return

    st.markdown(
        "<div class='section-head'><h2>我钉下的</h2>"
        f"<span class='section-count'>{len(mine)} 条 · 只有你能删除</span></div>",
        unsafe_allow_html=True,
    )
    cols = st.columns(2, gap="large")
    for i, post in enumerate(mine):
        with cols[i % 2]:
            render_note(post)


# ---------------------------------------------------------------- main
def main() -> None:
    st.set_page_config(page_title="川行手记 · 四川旅行笔记", page_icon="⛰", layout="wide")
    st.markdown(CSS, unsafe_allow_html=True)

    st.session_state.setdefault("page", "province")
    st.session_state.setdefault("city_adcode", 510100)
    st.session_state.setdefault("city_name", "成都市")
    st.session_state.setdefault("user", None)
    # 注销请求优先：当帧不读旧 cookie，避免刚注销又被未清除的旧 cookie 自动登录回来
    _pending_clear = st.session_state.pop("_clear_cookie", False)
    _pending_login = st.session_state.pop("_set_cookie", None)
    if not _pending_clear:
        restore_session_from_cookie()  # 刷新浏览器后从 cookie 恢复登录
    # 登录/注销的 cookie 写入延迟到本帧：紧跟 st.rerun 会丢掉 iframe，导致 cookie 写不进去
    if _pending_clear:
        clear_login_cookie()
    elif _pending_login:
        set_login_cookie(_pending_login)
    st.session_state.setdefault("dialog_add", False)
    st.session_state.setdefault("dialog_auth", False)

    if st.session_state.get("flash"):
        st.toast(st.session_state.pop("flash"), icon="📍")

    photo_id = st.session_state.pop("_photo_id", None)
    del_id = st.session_state.get("_del_id")
    auth = st.session_state.pop("dialog_auth", False)
    add = st.session_state.pop("dialog_add", False)
    kind = st.session_state.pop("_notes_kind", None)

    page = st.session_state.get("page")
    if page == "city":
        render_city()
    elif page == "me":
        render_me()
    else:
        render_province()

    if del_id:
        delete_dialog()
    elif photo_id:
        photo_dialog(photo_id)
    elif add:
        add_note_dialog()
    elif auth:
        auth_dialog()
    elif kind:
        notes_dialog(kind)


if __name__ == "__main__":
    main()
