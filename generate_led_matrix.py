#!/usr/bin/env python3
"""
generate_led_matrix.py

Consolidated generator for the animated cyberpunk GitHub contribution city
(led_matrix.svg). Merges all worker logic directly into this module while
keeping led_matrix_scene.py as an untouched runtime dependency.

The contribution wall is drawn ONLY from live GitHub GraphQL data in
GitHub's own green levels (0-4). All animated scenery (workers, ladders,
crane, drone, car, decorative lights, clouds, mist) sits around the wall;
no contribution cell's data, colour, position, or fill is ever altered.
Output is deterministic for identical contribution data.

Requires:
    - env var GH_PAT (token with read access to contribution data)
    - env var GITHUB_USERNAME (optional, default "irti-11")
    - pip package: requests
    - untouched led_matrix_scene.py sitting next to this file
Output: led_matrix.svg in the current working directory.
"""

import importlib.util
import math
import os
from pathlib import Path
import random
import sys
import requests

USERNAME = os.environ.get("GITHUB_USERNAME", "irti-11")
GH_PAT = os.environ.get("GH_PAT")
GRAPHQL_URL = "https://api.github.com/graphql"
OUTPUT_FILE = "led_matrix.svg"

SCENE_FILENAME = "led_matrix_scene.py"
REQUIRED_SCENE_ATTRS = ("BG_PATHS", "WINDOWS", "SPRITES")

VW, VH = 960, 320            # viewBox; 1 art pixel = 2 units
F = 960 / 2172               # reference-image px -> viewBox units

# --- GitHub contribution greens (dark theme levels 0-4) ---------------------
LEVEL_COLORS = {0: "#0a2026", 1: "#0e4429", 2: "#006d32", 3: "#26a641", 4: "#39d353"}
LEVEL_MAP = {"NONE": 0, "FIRST_QUARTILE": 1, "SECOND_QUARTILE": 2,
             "THIRD_QUARTILE": 3, "FOURTH_QUARTILE": 4}

# --- wall grid geometry (viewBox units) -------------------------------------
GX0, GY0 = 192.7, 161.0
PITCH_X, PITCH_Y = 11.75, 15.1
CELL_W, CELL_H, CELL_R = 8.8, 11.2, 2.0

# --- shared scene/worker anchors --------------------------------------------
GROUND = 312.0               # feet line on the street
LEDGE = 140.8                # feet line on the wall top
INK = "#0a0620"
EASE = "0.45 0 0.55 1"

CONTRIBUTION_QUERY = """
query($userName:String!) {
  user(login: $userName){
    contributionsCollection {
      contributionCalendar {
        weeks {
          contributionDays {
            contributionLevel
            weekday
          }
        }
      }
    }
  }
}
"""


# ---------------------------------------------------------------------------
# Runtime dependency loader (read-only; never mutates scene module data)
# ---------------------------------------------------------------------------
def load_scene_module(filename=SCENE_FILENAME):
    """Load the untouched led_matrix_scene.py sitting beside this script."""
    scene_path = Path(__file__).resolve().parent / filename
    if not scene_path.is_file():
        raise FileNotFoundError(
            f"Missing required scene dependency: {scene_path}. "
            f"Keep the original {filename} next to generate_led_matrix.py; "
            "this script does not embed or replace its artwork."
        )
    spec = importlib.util.spec_from_file_location("led_matrix_scene", scene_path)
    if spec is None or spec.loader is None:
        raise ImportError(f"Could not build import spec for {scene_path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    try:
        spec.loader.exec_module(module)
    except Exception:
        sys.modules.pop(spec.name, None)
        raise
    missing = [attr for attr in REQUIRED_SCENE_ATTRS if not hasattr(module, attr)]
    if missing:
        raise AttributeError(
            f"{scene_path.name} is missing required definitions: {', '.join(missing)}"
        )
    return module


# ---------------------------------------------------------------------------
# Data
# ---------------------------------------------------------------------------
def fetch_contribution_weeks(username, token):
    """Returns a list of weeks; each week is {weekday(0=Sun): level(0-4)}."""
    if not token:
        raise RuntimeError("GH_PAT environment variable is not set.")
    headers = {"Authorization": f"bearer {token}", "Content-Type": "application/json"}
    payload = {"query": CONTRIBUTION_QUERY, "variables": {"userName": username}}
    resp = requests.post(GRAPHQL_URL, json=payload, headers=headers, timeout=30)
    resp.raise_for_status()
    data = resp.json()
    if "errors" in data:
        raise RuntimeError(f"GitHub GraphQL API returned errors: {data['errors']}")
    try:
        raw = data["data"]["user"]["contributionsCollection"]["contributionCalendar"]["weeks"]
    except (KeyError, TypeError) as exc:
        raise RuntimeError(f"Unexpected GraphQL response shape: {data}") from exc
    weeks = []
    for week in raw:
        days = week["contributionDays"]
        # Place by real weekday (a partial first/last week is not aligned to Sunday).
        weeks.append({d.get("weekday", i): LEVEL_MAP.get(d.get("contributionLevel"), 0)
                      for i, d in enumerate(days)})
    return weeks


# ---------------------------------------------------------------------------
# SVG helpers
# ---------------------------------------------------------------------------
def r(v):
    return f"{v:.1f}".rstrip("0").rstrip(".")


def f(v):
    return ("%.2f" % v).rstrip("0").rstrip(".")


def anim(attr, values, dur, begin="0s", keytimes=None, calc="linear", splines=None, extra=""):
    kt = f' keyTimes="{keytimes}"' if keytimes else ""
    ks = f' keySplines="{splines}"' if splines else ""
    return (f'<animate attributeName="{attr}" values="{values}" dur="{dur}s" begin="{begin}" '
            f'repeatCount="indefinite" calcMode="{calc}"{kt}{ks}{extra}/>')


def tanim(kind, values, dur, begin="0s", keytimes=None, calc="linear", splines=None):
    kt = f' keyTimes="{keytimes}"' if keytimes else ""
    ks = f' keySplines="{splines}"' if splines else ""
    return (f'<animateTransform attributeName="transform" type="{kind}" values="{values}" '
            f'dur="{dur}s" begin="{begin}" repeatCount="indefinite" calcMode="{calc}"{kt}{ks}/>')


def scene_sprite_defs(scene_mod):
    out = []
    for name, s in scene_mod.SPRITES.items():
        body = "".join(f'<path fill="{c}" d="{d}"/>' for c, d in s["paths"])
        out.append(f'<g id="s-{name}">{body}</g>')
    return "\n".join(out)


def use(name, x=0, y=0, sx=2, sy=2):
    return f'<use href="#s-{name}" transform="translate({r(x)} {r(y)}) scale({sx} {sy})"/>'


# ===========================================================================
# Upgraded 28x28 cyberpunk pixel-art NPC rig & coordinated crew engine
#   1. Logistics (L)   : ledge lifts, trolley push/tow, crate load/unload
#   2. Inspector (I)   : street patrol, wall scanner beam, status lamps
#   3. Technician (T)  : right ladder, panel repair, lighting power circuit
#   4. Grid Worker (G) : fixed left ladder calibrating active cols 0..7
#   5. Ladder Crew     : C1 Lead Climber + C2 Stabilizer carrying a rigid
#                        3-stage telescoping ladder to up to 3 real active
#                        cells anywhere across the contribution graph
#   6. Maint. Drone    : compact quad-drone flying between distant active
#                        contribution clusters with smooth scan cone
#
# All highlights are temporary SVG overlays above #wall-cells; contribution
# cell data, colours, fills, positions, and geometry are never altered.
# ===========================================================================
CW, CH = 28, 28
CX, FOOT_Y = 14, 26          # center x=14; boot sole bottom edge sits at y=26
STYLUS_TIP_X, STYLUS_TIP_Y = 24, 10
CALIPER_TIP_X, CALIPER_TIP_Y = 24, 9


class Cv:
    def __init__(self, w=CW, h=CH):
        self.w = w
        self.h = h
        self.g = [[None] * w for _ in range(h)]

    def px(self, x, y, c):
        if 0 <= x < self.w and 0 <= y < self.h and c:
            self.g[y][x] = c

    def rect(self, x, y, w, h, c):
        for j in range(h):
            for i in range(w):
                self.px(x + i, y + j, c)

    def line(self, x0, y0, x1, y1, c, w=1):
        dx, dy = abs(x1 - x0), -abs(y1 - y0)
        sx = 1 if x0 < x1 else -1
        sy = 1 if y0 < y1 else -1
        e = dx + dy
        off = (w - 1) // 2
        while True:
            self.rect(x0 - off, y0 - off, w, w, c)
            if x0 == x1 and y0 == y1:
                break
            e2 = 2 * e
            if e2 >= dy:
                e += dy
                x0 += sx
            if e2 <= dx:
                e += dx
                y0 += sy

    def outline(self, col="k"):
        n = [row[:] for row in self.g]
        for y in range(self.h):
            for x in range(self.w):
                if self.g[y][x] is None:
                    for ax, ay in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                        xx, yy = x + ax, y + ay
                        if 0 <= xx < self.w and 0 <= yy < self.h and self.g[yy][xx] is not None:
                            n[y][x] = col
                            break
        self.g = n


def runs(mask):
    h, w = len(mask), len(mask[0])
    out = []
    active = {}
    for y in range(h + 1):
        rs = []
        x = 0
        while y < h and x < w:
            if mask[y][x]:
                s = x
                while x < w and mask[y][x]:
                    x += 1
                rs.append((s, x))
            else:
                x += 1
        na = {}
        for span in rs:
            na[span] = active.pop(span) if span in active else y
        for (x0, x1), y0 in active.items():
            out.append((x0, y0, x1 - x0, y - y0))
        active = na
    return out


WORKER_SPRITES = {}


def register(name, cv, legend):
    by = {}
    for y in range(cv.h):
        for x in range(cv.w):
            ch = cv.g[y][x]
            if ch:
                by.setdefault(ch, [[False] * cv.w for _ in range(cv.h)])[y][x] = True
    paths = []
    for ch, m in by.items():
        paths.append((legend[ch], "".join(f"M{x} {y}h{w}v{h}H{x}z" for x, y, w, h in runs(m))))
    WORKER_SPRITES[name] = paths


BASE = {
    "k": INK, "o": "#b8742a", "O": "#6a3a10", "m": "#9aa3b8", "M": "#5a627a",
    "l": "#39ff6a", "L": "#b9ffcf", "w": "#e8eefc", "W": "#7d879f",
    "c": "#37e6ff", "C": "#b9f6ff", "y": "#ffe26a", "e": "#ff4f4f",
    "r": "#d6283a", "R": "#8a1624", "n": "#ffb347", "p": "#ff4fb0", "P": "#ffb8e0",
}
LOOK = {
    "L": dict(BASE, s="#d49a6a", S="#a8714a", h="#3a2210", a="#ff9a1f", A="#ffd36a", b="#c4620a",
              t="#5d6e82", T="#8498b0", u="#3d4958", v="#ff6a1a", V="#eaf6ff", p="#2f3b52", q="#1e273d",
              f="#5e3414", F="#9e5a2b", g="#d9b066", x="#5d6e82"),
    "I": dict(BASE, s="#e8b48a", S="#be8760", h="#181830", a="#eef4ff", A="#ffffff", b="#9aa8c4",
              t="#27406a", T="#3e67a3", u="#162846", v="#37e6ff", V="#b4f5ff", p="#1c2540", q="#11172b",
              f="#161828", F="#3e466a", g="#d8e4f5", x="#27406a"),
    "T": dict(BASE, s="#8a5a38", S="#64402a", h="#180c08", a="#d42a3a", A="#ff7080", b="#8f1624",
              t="#2d62bf", T="#548ff2", u="#1a3f82", v="#ff9a1f", V="#ffd36a", p="#254f9e", q="#17336b",
              f="#3c3f52", F="#6e7390", g="#ff9a1f", x="#d8cca0"),
    "G": dict(BASE, s="#e0b08a", S="#b8845c", h="#201638", a="#9b3cf0", A="#e5b3ff", b="#5c1da0",
              t="#1e4f58", T="#317882", u="#123038", v="#39ff6a", V="#b9ffcf", p="#26294a", q="#161830",
              f="#1e2438", F="#4a5878", g="#9aa3b8", x="#2a6872"),
    "C1": dict(BASE, s="#d8a278", S="#aa744c", h="#1a1228", a="#ffc42e", A="#fff0a6", b="#b87800",
               t="#20324e", T="#355582", u="#132036", v="#37e6ff", V="#c2f8ff", p="#283652", q="#172033",
               f="#2a2d40", F="#5c6688", g="#ffb347", x="#2e4a6e"),
    "C2": dict(BASE, s="#c89068", S="#966444", h="#181020", a="#ff4fb0", A="#ffb8e0", b="#9e1e68",
               t="#2c2444", T="#4b3f72", u="#1a142c", v="#39ff6a", V="#b9ffcf", p="#222a42", q="#14192a",
               f="#222638", F="#4f5a7a", g="#e2e8f8", x="#3e345f"),
}


# --- Articulated anatomy primitives (strictly clamped above sole row 25) ---
def _seg_2px(c, p0, p1, col, shade=None):
    """Draw a clean 2px-wide limb segment without vertical bleeding below y=23."""
    x0, y0 = p0
    x1, y1 = p1
    dx, dy = abs(x1 - x0), -abs(y1 - y0)
    sx = 1 if x0 < x1 else -1
    sy = 1 if y0 < y1 else -1
    err = dx + dy
    while True:
        cx, cy = x0, min(23, y0)
        c.px(cx, cy, shade if shade else col)
        c.px(cx + 1, cy, col)
        if x0 == x1 and y0 == y1:
            break
        e2 = 2 * err
        if e2 >= dy:
            err += dy
            x0 += sx
        if e2 <= dx:
            err += dx
            y0 += sy


def _draw_leg(c, hip, kn, ak, pant, shade, boot, toe, sole):
    ax, ay = ak[0], min(23, ak[1])
    _seg_2px(c, hip, kn, pant, shade)
    _seg_2px(c, kn, (ax, ay), pant, shade)
    # Crisp 3px work boots sitting flush beneath ankle (stance ay=23 -> rows 24..25, outline row 26).
    # Keeping width=3 leaves clear negative space between standing back boot (11..13) and front boot (15..17).
    by = min(24, ay + 1)
    c.rect(ax, by, 3, 2, boot)
    c.rect(ax, by + 1, 3, 1, sole)
    c.px(ax + 2, by, toe)


def _draw_arm(c, sh, el, hd, sleeve, shade, glove):
    _seg_2px(c, sh, el, sleeve, shade)
    _seg_2px(c, el, hd, sleeve, shade)
    c.rect(hd[0], hd[1], 2, 2, glove)


def _draw_head(c, hx, hy, kind, tilt=0):
    hy += tilt
    c.rect(hx - 1, hy + 2, 3, 2, "S")       # shaded neck
    c.rect(hx - 2, hy - 1, 5, 4, "s")       # compact 5x4 face
    c.rect(hx - 3, hy - 1, 2, 3, "h")       # hair/sideburn
    c.rect(hx - 2, hy + 2, 4, 1, "S")       # chin shadow
    c.px(hx + 2, hy, "k")
    if kind not in ("I", "G", "C1"):
        c.px(hx + 1, hy, "w")

    if kind == "L":      # industrial hard hat with crest & front brim
        c.rect(hx - 3, hy - 2, 6, 1, "a")
        c.rect(hx - 2, hy - 3, 4, 1, "a")
        c.rect(hx - 1, hy - 3, 2, 1, "A")
        c.rect(hx - 3, hy - 1, 8, 1, "b")
    elif kind == "I":    # tactical white helmet + cyan wraparound visor
        c.rect(hx - 3, hy - 3, 7, 2, "a")
        c.rect(hx - 2, hy - 3, 3, 1, "A")
        c.rect(hx - 3, hy - 1, 7, 1, "b")
        c.rect(hx, hy, 4, 2, "c")
        c.px(hx + 2, hy, "C")
        c.px(hx + 3, hy, "C")
    elif kind == "T":    # crimson tech cap + bright headlamp
        c.rect(hx - 3, hy - 2, 6, 1, "a")
        c.rect(hx - 2, hy - 3, 4, 1, "a")
        c.px(hx - 1, hy - 3, "A")
        c.rect(hx, hy - 1, 5, 1, "b")
        c.rect(hx + 1, hy - 2, 2, 1, "y")
        c.px(hx + 3, hy - 2, "y")
        c.rect(hx - 3, hy - 1, 3, 1, "b")
    elif kind == "G":    # violet cap + neon-green cyber visor
        c.rect(hx - 3, hy - 2, 6, 1, "a")
        c.rect(hx - 2, hy - 3, 4, 1, "A")
        c.rect(hx - 3, hy - 1, 7, 1, "b")
        c.rect(hx, hy, 4, 1, "l")
        c.px(hx + 3, hy, "L")
        c.px(hx + 2, hy - 2, "l")
    elif kind == "C1":   # amber climber helmet + cyan optic visor + chinstrap
        c.rect(hx - 3, hy - 3, 6, 2, "a")
        c.rect(hx - 2, hy - 3, 3, 1, "A")
        c.rect(hx - 3, hy - 1, 8, 1, "b")
        c.rect(hx, hy, 4, 1, "c")
        c.px(hx + 3, hy, "C")
        c.px(hx - 1, hy + 2, "b")
    elif kind == "C2":   # hot-magenta hard hat + short comms antenna (preserves eye pupil at hx+2)
        c.rect(hx - 3, hy - 2, 6, 1, "a")
        c.rect(hx - 2, hy - 3, 4, 1, "A")
        c.rect(hx - 3, hy - 1, 7, 1, "b")
        c.px(hx - 3, hy - 3, "m")
        c.px(hx - 3, hy - 4, "c")


def _draw_torso(c, sh, hip, kind):
    for y in range(sh[1], hip[1] + 1):
        t = (y - sh[1]) / max(1, hip[1] - sh[1])
        cx = round(sh[0] + (hip[0] - sh[0]) * t)
        c.rect(cx - 3, y, 6, 1, "t")
        c.px(cx - 3, y, "u")
        c.px(cx + 2, y, "T")
        if kind == "L":
            c.rect(cx - 2, y, 4, 1, "v")
        elif kind == "I":
            c.px(cx + 1, y, "v")
        elif kind == "T":
            c.px(cx - 2, y, "u")
            if y in (sh[1] + 1, sh[1] + 4):
                c.px(cx + 1, y, "v")
        elif kind == "G":
            if y in (sh[1] + 2, sh[1] + 4):
                c.rect(cx - 2, y, 4, 1, "V")
        elif kind == "C1":
            if sh[1] + 1 <= y <= sh[1] + 4:
                c.px(cx - 4, y, "M")
                if y == sh[1] + 2:
                    c.px(cx - 4, y, "c")
            c.px(cx - 1 + ((y - sh[1]) % 3), y, "v")
        elif kind == "C2":
            c.px(cx - 2 + ((y - sh[1]) % 4), y, "v")
            c.px(cx + 1, sh[1] + 1, "V")
    cx = round(hip[0])
    if kind == "L":
        c.rect(cx - 2, sh[1] + 2, 4, 1, "V")
        c.rect(cx - 2, hip[1] - 1, 4, 1, "V")
    elif kind == "I":
        c.rect(cx - 3, hip[1], 6, 1, "M")
        c.rect(cx + 1, sh[1] + 2, 1, 2, "c")
        c.px(cx, sh[1] + 1, "w")
    elif kind == "T":
        c.rect(cx - 3, hip[1] - 1, 6, 1, "v")
        c.px(cx + 1, hip[1] - 1, "V")
        c.px(cx + 2, hip[1] - 3, "T")
    elif kind == "G":
        c.rect(cx - 3, hip[1] - 1, 6, 1, "M")
        c.px(cx + 1, hip[1] - 1, "l")
    elif kind == "C1":
        c.rect(cx - 3, hip[1] - 1, 6, 1, "a")
        c.px(cx, hip[1] - 1, "c")
        c.px(cx - 3, hip[1], "M")
    elif kind == "C2":
        c.rect(cx - 3, hip[1] - 1, 6, 1, "M")
        c.px(cx + 1, hip[1] - 1, "l")


def figure(kind, pose, frame=0, props=()):
    c = Cv()
    J = pose(frame)
    sh, hip = J["sh"], J["hip"]
    shB = J.get("shB", (sh[0] - 2, sh[1] + 1))
    shF = J.get("shF", (sh[0] + 1, sh[1] + 1))
    sleeveF = "x" if kind in ("T", "G", "C1", "C2") else "t"
    _draw_arm(c, shB, J["armB"][0], J["armB"][1], "u", "u", "g")
    _draw_leg(c, J.get("hipB", (hip[0] - 2, hip[1])), J["legB"][0], J["legB"][1], "q", "q", "f", "f", "q")
    _draw_torso(c, sh, hip, kind)
    _draw_leg(c, J.get("hipF", (hip[0] + 1, hip[1])), J["legF"][0], J["legF"][1], "p", "q", "f", "F", "q")
    _draw_head(c, J["head"][0], J["head"][1], kind, J.get("tilt", 0))
    if "behind" in J:
        J["behind"](c)
    _draw_arm(c, shF, J["armF"][0], J["armF"][1], sleeveF, "t", "g")
    for prop in props:
        prop(c, J)
    c.outline()
    return c


# --- Props drawn inside 28x28 canvas (leaving >= 1px border for outline) ---
def crate(c, x, y):
    c.rect(x, y, 7, 6, "o")
    c.rect(x, y, 7, 1, "O")
    c.rect(x, y + 5, 7, 1, "O")
    c.rect(x, y, 1, 6, "O")
    c.rect(x + 6, y, 1, 6, "O")
    c.line(x + 1, y + 1, x + 5, y + 4, "O")
    c.px(x + 1, y + 1, "m")
    c.px(x + 5, y + 1, "m")
    c.px(x + 1, y + 4, "m")
    c.px(x + 5, y + 4, "m")
    c.px(x + 3, y + 2, "c")


def scanner(c, x, y, glow=False):
    y = max(3, min(CH - 7, y))
    c.rect(x, y, 3, 5, "M")
    c.rect(x, y, 3, 1, "m")
    c.rect(x + 1, y + 1, 1, 2, "C" if glow else "c")
    c.px(x + 1, y - 1, "W")
    c.px(x + 1, y - 2, "e" if glow else "W")


def toolbox(c, x, y):
    c.rect(x, y, 6, 4, "r")
    c.rect(x, y, 6, 1, "R")
    c.rect(x + 2, y - 1, 2, 1, "W")
    c.px(x + 2, y + 2, "y")
    c.px(x + 3, y + 2, "y")


def wrench(c, x0, y0, x1, y1):
    c.line(x0, y0, x1, y1, "m", 1)
    c.px(x1, y1, "W")
    c.px(min(CW - 2, x1 + 1), max(1, y1 - 1), "m")


def pliers(c, x0, y0, x1, y1, squeeze=False):
    c.line(x0, y0, x1, y1, "y", 1)
    c.px(x1, y1, "m")
    c.px(min(CW - 2, x1 + 1), y1 if squeeze else max(1, y1 - 1), "W")
    c.px(min(CW - 2, x1 + 1), min(CH - 2, y1 + 1), "W" if not squeeze else "m")


def probe(c, x0, y0, x1, y1, lit=False):
    c.rect(x0 - 1, y0 - 1, 2, 3, "y")
    c.line(x0, y0, x1, y1, "m", 1)
    c.px(x1, y1, "L" if lit else "c")


def stylus(c, x0, y0, x1, y1, lit=False):
    c.line(x0, y0, x1, y1, "m", 1)
    c.px(x1, y1, "L" if lit else "l")
    if lit and x1 + 1 < CW - 1:
        c.px(x1 + 1, y1, "C")


def caliper(c, x0, y0, x1, y1, lit=False):
    c.rect(x0, y0 - 1, 2, 2, "M")
    c.line(x0 + 1, y0, x1, y1, "C" if lit else "c", 1)
    c.px(x1, y1, "C" if lit else "c")
    if lit and y1 - 1 >= 1:
        c.px(x1, y1 - 1, "w")


# --- Natural gait & working pose tables ------------------------------------
def mk(h_pt, sh, hip, armF, armB, legF, legB, **kw):
    d = dict(head=h_pt, sh=sh, hip=hip, armF=armF, armB=armB, legF=legF, legB=legB)
    d.update(kw)
    return d


STAND_F = ((15, 18), (15, 21), (15, 23))   # leg 15..16, boot 15..17
STAND_B = ((11, 18), (11, 21), (11, 23))   # leg 11..12, boot 11..13 (x=14 clear!)
WALK_LEGS = [
    (((15, 18), (17, 21), (17, 23)), ((11, 18), (10, 21), (9, 23))),
    (((14, 18), (14, 21), (14, 23)), ((12, 18), (15, 20), (11, 21))),
    (((11, 18), (10, 21), (9, 23)), ((15, 18), (17, 21), (17, 23))),
    (((12, 18), (15, 20), (11, 21)), ((14, 18), (14, 21), (14, 23))),
]
WALK_BOB = (0, -1, 0, -1)


def walk(fr, swing=True):
    k = fr % 4
    (hf, kf, af), (hb, kb, ab) = WALK_LEGS[k]
    bob = WALK_BOB[k]
    s = 1 if k in (0, 3) else -1
    sh = (14, 11 + bob)
    return mk(
        (14, 7 + bob), sh, (14, 17 + bob),
        ((15 + 2 * s, 14 + bob), (15 + 3 * s, 16 + bob)) if swing else ((16, 14 + bob), (17, 16 + bob)),
        ((12 - 2 * s, 14 + bob), (11 - 2 * s, 16 + bob)),
        (kf, af), (kb, ab),
        hipF=hf, hipB=hb, shF=(16, 12 + bob), shB=(12, 12 + bob),
    )


def stand(fr=0):
    return mk((14, 7), (14, 11), (14, 17),
              ((16, 14), (16, 17)), ((11, 14), (11, 17)),
              STAND_F[1:], STAND_B[1:], hipF=STAND_F[0], hipB=STAND_B[0],
              shF=(16, 12), shB=(12, 12))


def push(fr):
    k = fr % 4
    (hf, kf, af), (hb, kb, ab) = WALK_LEGS[k]
    return mk((15, 8), (14, 12), (13, 17),
              ((16, 13), (18, 13)), ((15, 14), (17, 14)),
              (kf, af), (kb, ab), hipF=hf, hipB=hb, shF=(16, 12), shB=(13, 13))


def tow(fr):
    k = fr % 4
    (hf, kf, af), (hb, kb, ab) = WALK_LEGS[k]
    return mk((14, 7), (14, 11), (14, 17),
              ((11, 13), (9, 13)), ((12, 15), (10, 15)),
              (kf, af), (kb, ab), hipF=hf, hipB=hb, shF=(12, 12), shB=(12, 13))


def reach_hi(fr=0):
    return mk((14, 7), (14, 11), (14, 17),
              ((17, 12), (20, 11)), ((16, 14), (19, 13)),
              STAND_F[1:], STAND_B[1:], hipF=STAND_F[0], hipB=STAND_B[0],
              shF=(16, 12), shB=(12, 12))


def carry(fr=0):
    return mk((14, 7), (14, 11), (14, 17),
              ((17, 13), (19, 13)), ((16, 14), (19, 15)),
              STAND_F[1:], STAND_B[1:], hipF=STAND_F[0], hipB=STAND_B[0],
              shF=(16, 12), shB=(12, 12))


def squat(fr=0):
    return mk((15, 10), (14, 13), (13, 19),
              ((17, 16), (20, 18)), ((16, 17), (19, 19)),
              ((17, 21), (16, 23)), ((11, 21), (10, 23)),
              hipF=(14, 19), hipB=(12, 19), shF=(16, 14), shB=(13, 14))


def squat_carry(fr=0):
    return mk((15, 10), (14, 13), (13, 19),
              ((17, 15), (20, 17)), ((16, 16), (19, 18)),
              ((17, 21), (16, 23)), ((11, 21), (10, 23)),
              hipF=(14, 19), hipB=(12, 19), shF=(16, 14), shB=(13, 14))


def i_walk(fr):
    J = walk(fr, swing=False)
    J["armF"] = ((16, 14), (17, 17))
    return J


def i_scan(fr):
    return mk((14, 7), (14, 11), (14, 17),
              ((17, 12), (20 + fr % 2, 10)), ((11, 14), (11, 17)),
              STAND_F[1:], STAND_B[1:], hipF=STAND_F[0], hipB=STAND_B[0],
              shF=(16, 12), shB=(12, 12))


def i_read(fr=0):
    return mk((15, 8), (14, 12), (14, 18),
              ((16, 14), (18, 13)), ((15, 15), (18, 14)),
              STAND_F[1:], STAND_B[1:], hipF=STAND_F[0], hipB=STAND_B[0],
              shF=(16, 13), shB=(12, 13))


def t_walk(fr):
    J = walk(fr, swing=False)
    J["armF"] = ((16, 14), (16, 17))
    return J


def climb_pose(fr):
    if fr % 2 == 0:
        return mk((14, 7), (13, 11), (13, 17),
                  ((18, 10), (20, 6)), ((17, 13), (19, 10)),
                  ((17, 19), (15, 21)), ((11, 20), (11, 23)),
                  hipF=(14, 17), hipB=(11, 17), shF=(16, 11), shB=(14, 12))
    return mk((14, 7), (13, 11), (13, 17),
              ((17, 13), (19, 10)), ((18, 10), (20, 6)),
              ((11, 20), (11, 23)), ((17, 19), (15, 21)),
              hipF=(11, 17), hipB=(14, 17), shF=(14, 12), shB=(16, 11))


def t_work(fr):
    return mk((14, 7), (13, 11), (13, 17),
              ((18, 10), (21, 9)), ((16, 13), (18, 13)),
              ((15, 20), (15, 23)), ((11, 20), (11, 23)),
              hipF=(14, 17), hipB=(11, 17), shF=(16, 11), shB=(13, 12))


def t_open(fr=0):
    return mk((14, 7), (13, 11), (13, 17),
              ((17, 11), (20, 10)), ((16, 13), (18, 12)),
              ((15, 20), (15, 23)), ((11, 20), (11, 23)),
              hipF=(14, 17), hipB=(11, 17), shF=(16, 11), shB=(13, 12))


def t_cable_pull(fr=0):
    hx = 21 if fr % 2 == 0 else 19
    hy = 9 if fr % 2 == 0 else 11
    return mk((14, 7), (13, 11), (13, 17),
              ((17, 11), (hx, hy)), ((16, 13), (18, 12)),
              ((15, 20), (15, 23)), ((11, 20), (11, 23)),
              hipF=(14, 17), hipB=(11, 17), shF=(16, 11), shB=(13, 12))


def t_cable_seat(fr=0):
    hx = 19 if fr % 2 == 0 else 21
    hy = 11 if fr % 2 == 0 else 9
    return mk((14, 7), (13, 11), (13, 17),
              ((17, 11), (hx, hy)), ((16, 13), (18, 12)),
              ((15, 20), (15, 23)), ((11, 20), (11, 23)),
              hipF=(14, 17), hipB=(11, 17), shF=(16, 11), shB=(13, 12))


def t_test(fr=0):
    return mk((14, 7), (13, 11), (13, 17),
              ((18, 10), (20, 9)), ((16, 13), (18, 12)),
              ((15, 20), (15, 23)), ((11, 20), (11, 23)),
              hipF=(14, 17), hipB=(11, 17), shF=(16, 11), shB=(13, 12))


def t_check(fr=0):
    return mk((14, 7), (13, 11), (13, 17),
              ((16, 14), (17, 15)), ((15, 14), (17, 13)),
              ((15, 20), (15, 23)), ((11, 20), (11, 23)),
              hipF=(14, 17), hipB=(11, 17), shF=(16, 11), shB=(13, 12))


def t_hang(fr=0):
    return mk((14, 8), (13, 12), (13, 18),
              ((15, 15), (17, 18)), ((16, 13), (19, 11)),
              ((15, 20), (15, 23)), ((11, 20), (11, 23)),
              hipF=(14, 18), hipB=(11, 18), shF=(15, 12), shB=(13, 13))


def g_walk(fr):
    J = walk(fr, swing=False)
    J["armF"] = ((16, 14), (18, 15))
    return J


def g_reach(fr=0):
    return mk((14, 7), (13, 11), (13, 17),
              ((17, 11), (21, 10)), ((16, 13), (18, 12)),
              ((15, 20), (15, 23)), ((11, 20), (11, 23)),
              hipF=(14, 17), hipB=(11, 17), shF=(16, 11), shB=(13, 12))


def g_mark(fr=0):
    hy = 10 if fr % 2 == 0 else 11
    return mk((14, 7), (13, 11), (13, 17),
              ((17, 11), (21, hy)), ((16, 13), (18, 12)),
              ((15, 20), (15, 23)), ((11, 20), (11, 23)),
              hipF=(14, 17), hipB=(11, 17), shF=(16, 11), shB=(13, 12))


def c_carry(fr):
    # Gloved hands lock dead-center at (CX=14, y=15.5 -> GROUND_CREW-21).
    k = fr % 4
    (hf, kf, af), (hb, kb, ab) = WALK_LEGS[k]
    bob = WALK_BOB[k]
    return mk(
        (14, 7 + bob), (14, 11 + bob), (14, 17 + bob),
        ((16, 14 + bob), (13, 15)), ((12, 14 + bob), (14, 15)),
        (kf, af), (kb, ab), hipF=hf, hipB=hb, shF=(16, 12 + bob), shB=(12, 12 + bob),
    )


def c_brace(fr=0):
    return mk(
        (15, 8), (14, 12), (13, 18),
        ((17, 12), (20, 11)), ((16, 15), (19, 14)),
        ((17, 21), (16, 23)), ((10, 21), (9, 23)),
        hipF=(15, 18), hipB=(11, 18), shF=(16, 12), shB=(13, 13),
    )


def c_bend(fr=0):
    return mk(
        (16, 10), (14, 14), (12, 19),
        ((17, 17), (19, 20)), ((16, 18), (18, 21)),
        ((16, 21), (15, 23)), ((10, 21), (9, 23)),
        hipF=(13, 19), hipB=(11, 19), shF=(16, 14), shB=(13, 15),
    )


def c_signal(fr=0):
    hy = 9 if fr % 2 == 0 else 8
    return mk(
        (14, 7), (14, 11), (14, 17),
        ((17, 10), (19, hy)), ((16, 14), (19, 14)),
        ((17, 21), (16, 23)), ((10, 21), (9, 23)),
        hipF=(15, 17), hipB=(11, 17), shF=(16, 12), shB=(12, 12),
    )


def c_inspect(fr=0):
    hy = 9 if fr % 2 == 0 else 10
    return mk(
        (14, 7), (13, 11), (13, 17),
        ((17, 11), (21, hy)), ((16, 13), (18, 12)),
        ((15, 20), (15, 23)), ((11, 20), (11, 23)),
        hipF=(14, 17), hipB=(11, 17), shF=(16, 11), shB=(13, 12),
    )


def build_maintenance_drone_sprite():
    cv = Cv(22, 12)
    cv.rect(1, 2, 5, 1, "C")
    cv.rect(16, 2, 5, 1, "C")
    cv.px(3, 3, "M")
    cv.px(18, 3, "M")
    cv.rect(3, 4, 16, 2, "M")
    cv.rect(6, 3, 10, 5, "w")
    cv.rect(6, 6, 10, 2, "M")
    cv.rect(8, 4, 6, 2, "c")
    cv.px(10, 4, "C")
    cv.px(12, 4, "C")
    cv.px(9, 8, "p")
    cv.px(12, 8, "l")
    cv.outline("k")
    register("mdrone", cv, BASE)


def build_worker_sprites():
    WORKER_SPRITES.clear()
    for nm, pose in (("L_stand", stand), ("L_reach", reach_hi), ("L_squat", squat)):
        register(nm, figure("L", pose), LOOK["L"])
    for i in range(4):
        register(f"L_walk{i}", figure("L", walk, i), LOOK["L"])
        register(f"L_push{i}", figure("L", push, i), LOOK["L"])
        register(f"L_tow{i}", figure("L", tow, i), LOOK["L"])
    register("L_carry", figure("L", carry, props=[lambda c, J: crate(c, 19, 10)]), LOOK["L"])
    register("L_squatC", figure("L", squat_carry, props=[lambda c, J: crate(c, 19, 16)]), LOOK["L"])

    for i in range(4):
        register(f"I_walk{i}", figure("I", i_walk, i, [lambda c, J: scanner(c, J["armF"][1][0] - 1, J["armF"][1][1] + 1)]), LOOK["I"])
    for i in range(2):
        register(f"I_scan{i}", figure("I", i_scan, i, [lambda c, J, i=i: scanner(c, J["armF"][1][0] - 1, J["armF"][1][1] - 5, i == 1)]), LOOK["I"])
    register("I_read", figure("I", i_read, 0, [lambda c, J: scanner(c, 18, 10, True)]), LOOK["I"])
    register("I_stand", figure("I", stand, 0, [lambda c, J: scanner(c, 15, 16)]), LOOK["I"])

    for i in range(4):
        register(f"T_walk{i}", figure("T", t_walk, i, [lambda c, J: toolbox(c, 15, 19)]), LOOK["T"])
    register("T_stand", figure("T", stand, 0, [lambda c, J: toolbox(c, 15, 19)]), LOOK["T"])
    belt = lambda c, J: (toolbox(c, 5, 15), c.line(7, 15, 11, 13, "W", 1))
    for i in range(2):
        register(f"T_climb{i}", figure("T", climb_pose, i, [belt]), LOOK["T"])
    register("T_hang", figure("T", t_hang, 0, [belt]), LOOK["T"])
    register("T_open", figure("T", t_open, 0), LOOK["T"])
    for i in range(2):
        register(f"T_pull{i}", figure("T", t_cable_pull, i,
                 [lambda c, J, i=i: pliers(c, J["armF"][1][0], J["armF"][1][1], min(CW - 3, J["armF"][1][0] + 2), J["armF"][1][1] - 1, i == 1)]), LOOK["T"])
        register(f"T_seat{i}", figure("T", t_cable_seat, i,
                 [lambda c, J, i=i: pliers(c, J["armF"][1][0], J["armF"][1][1], min(CW - 3, J["armF"][1][0] + 2), J["armF"][1][1] - 1, i == 0)]), LOOK["T"])
    register("T_work0", figure("T", t_work, 0, [lambda c, J: wrench(c, 21, 9, 24, 6)]), LOOK["T"])
    register("T_work1", figure("T", t_work, 1, [lambda c, J: wrench(c, 21, 9, 24, 10)]), LOOK["T"])
    for i in range(2):
        register(f"T_test{i}", figure("T", t_test, i, [lambda c, J, i=i: probe(c, 20, 9, 24, 8, i == 1)]), LOOK["T"])
    register("T_check", figure("T", t_check, 0), LOOK["T"])
    register("T_pick", figure("T", t_hang, 0), LOOK["T"])

    for i in range(4):
        register(f"G_walk{i}", figure("G", g_walk, i, [lambda c, J: stylus(c, J["armF"][1][0], J["armF"][1][1], min(CW - 3, J["armF"][1][0] + 3), J["armF"][1][1] - 2, False)]), LOOK["G"])
    register("G_stand", figure("G", stand, 0, [lambda c, J: stylus(c, 16, 17, 19, 15, False)]), LOOK["G"])
    holster = lambda c, J: (c.rect(9, 16, 2, 4, "M"), c.px(9, 15, "l"))
    for i in range(2):
        register(f"G_climb{i}", figure("G", climb_pose, i, [holster]), LOOK["G"])
    register("G_reach", figure("G", g_reach, 0, [lambda c, J: stylus(c, 21, 10, STYLUS_TIP_X, STYLUS_TIP_Y, False)]), LOOK["G"])
    for i in range(2):
        register(f"G_mark{i}", figure("G", g_mark, i, [lambda c, J, i=i: stylus(c, 21, J["armF"][1][1], STYLUS_TIP_X, STYLUS_TIP_Y, i == 1)]), LOOK["G"])

    for role in ("C1", "C2"):
        register(f"{role}_stand", figure(role, stand, 0), LOOK[role])
        register(f"{role}_bend", figure(role, c_bend, 0), LOOK[role])
        register(f"{role}_brace", figure(role, c_brace, 0), LOOK[role])
        for i in range(4):
            register(f"{role}_walk{i}", figure(role, walk, i), LOOK[role])
            register(f"{role}_carry{i}", figure(role, c_carry, i), LOOK[role])
        for i in range(2):
            register(f"{role}_signal{i}", figure(role, c_signal, i), LOOK[role])
            register(f"{role}_climb{i}", figure(role, climb_pose, i), LOOK[role])
            register(f"{role}_inspect{i}", figure(role, c_inspect, i, [lambda c, J, i=i: caliper(c, 21, J["armF"][1][1], CALIPER_TIP_X, CALIPER_TIP_Y, i == 1)]), LOOK[role])

    cr_cv = Cv()
    crate(cr_cv, 0, 0)
    register("crate", cr_cv, BASE)

    build_maintenance_drone_sprite()


build_worker_sprites()


def worker_sprite_defs():
    return "\n".join(
        f'<g id="w-{n}">' + "".join(f'<path fill="{col}" d="{d}"/>' for col, d in p) + "</g>"
        for n, p in WORKER_SPRITES.items()
    )


# ---------------------------------------------------------------- timeline engine
class TL:
    def __init__(self, segs):
        self.segs = segs
        self.b = [0.0]
        for sg in segs:
            if sg["d"] <= 0:
                raise ValueError(f"Segment {sg['lab']} must have positive duration, got {sg['d']}")
            self.b.append(self.b[-1] + sg["d"])
        self.T = self.b[-1]
        self.n = len(segs)
        for a, b in zip(segs, segs[1:]):
            assert abs(a["x1"] - b["x0"]) < 1e-6 and abs(a.get("y1", a["y0"]) - b.get("y0", 0)) < 1e-6, (
                a["lab"], b["lab"], a["x1"], b["x0"], a.get("y1", a["y0"]), b.get("y0", 0)
            )
        a, b = segs[-1], segs[0]
        assert abs(a["x1"] - b["x0"]) < 1e-6 and abs(a.get("y1", a["y0"]) - b.get("y0", 0)) < 1e-6, "loop must close"

    def kt(self):
        return ";".join(f"{t / self.T:.4f}".rstrip("0").rstrip(".") or "0" for t in self.b)

    def kts(self):
        return ";".join(f"{t / self.T:.4f}".rstrip("0").rstrip(".") or "0" for t in self.b[:-1])

    def idx(self, lab):
        return [i for i, g in enumerate(self.segs) if g["lab"] == lab]

    def move(self, pts):
        v = ";".join(f"{f(x)} {f(y)}" for x, y in pts)
        return (f'<animateTransform attributeName="transform" type="translate" values="{v}" '
                f'keyTimes="{self.kt()}" dur="{f(self.T)}s" repeatCount="indefinite"/>')

    def disc(self, vals, attr="opacity"):
        return (f'<animate attributeName="{attr}" values="{";".join(str(v) for v in vals)}" '
                f'keyTimes="{self.kts()}" calcMode="discrete" dur="{f(self.T)}s" repeatCount="indefinite"/>')

    def flip(self, vals):
        return (f'<animateTransform attributeName="transform" type="scale" '
                f'values="{";".join(f"{v} 1" for v in vals)}" keyTimes="{self.kts()}" '
                f'calcMode="discrete" dur="{f(self.T)}s" repeatCount="indefinite"/>')

    def vis(self, on):
        return [1 if i in on else 0 for i in range(self.n)]


def seg(lab, d, x0, x1=None, pose="stand", face=1, y0=None, y1=None):
    x1 = x0 if x1 is None else x1
    y0 = 0 if y0 is None else y0
    y1 = y0 if y1 is None else y1
    return dict(lab=lab, d=d, x0=x0, x1=x1, y0=y0, y1=y1, pose=pose, face=face)


def pose_layers(tl, prefix, period=None):
    names = []
    for g in tl.segs:
        if g["pose"] not in names:
            names.append(g["pose"])
    out = []
    ox, oy = -2 * CX, -2 * FOOT_Y
    for n in names:
        on = {i for i, g in enumerate(tl.segs) if g["pose"] == n}
        first = 1 if 0 in on else 0
        if f"{prefix}_{n}0" in WORKER_SPRITES and f"{prefix}_{n}1" in WORKER_SPRITES:
            k = 4 if f"{prefix}_{n}3" in WORKER_SPRITES else 2
            p = period.get(n, 0.5) if isinstance(period, dict) else (period or 0.5)
            per = p * k
            fr = ""
            for j in range(k):
                vals = ";".join("1" if q == j else "0" for q in range(k))
                kts = ";".join(f(q / k) for q in range(k))
                fr += (f'<use href="#w-{prefix}_{n}{j}" transform="translate({ox} {oy}) scale(2)" '
                       f'opacity="{1 if j == 0 else 0}">'
                       f'<animate attributeName="opacity" values="{vals}" keyTimes="{kts}" '
                       f'calcMode="discrete" dur="{f(per)}s" repeatCount="indefinite"/></use>')
            out.append(f'<g opacity="{first}">{tl.disc(tl.vis(on))}{fr}</g>')
        else:
            out.append(f'<g opacity="{first}">{tl.disc(tl.vis(on))}'
                       f'<use href="#w-{prefix}_{n}" transform="translate({ox} {oy}) scale(2)"/></g>')
    return "".join(out)


def actor(tl, prefix, period=None):
    pts = [(g["x0"], g["y0"]) for g in tl.segs]
    pts.append((tl.segs[-1]["x1"], tl.segs[-1]["y1"]))
    fl = [g["face"] for g in tl.segs]
    x0, y0 = pts[0]
    return (f'<g transform="translate({f(x0)} {f(y0)})">{tl.move(pts)}'
            f'<g transform="scale({fl[0]} 1)">{tl.flip(fl)}{pose_layers(tl, prefix, period)}</g></g>'), pts


def gated(tl, on, inner, tag="g", attrs=""):
    extra = f" {attrs}" if attrs else ""
    return f'<{tag} opacity="{1 if 0 in on else 0}"{extra}>{tl.disc(tl.vis(on))}{inner}</{tag}>'


def tl_envelope(tl, values, attr="opacity"):
    assert len(values) == tl.n + 1
    return (f'<animate attributeName="{attr}" values="{";".join(f(v) for v in values)}" '
            f'keyTimes="{tl.kt()}" dur="{f(tl.T)}s" repeatCount="indefinite"/>')


# ================================================================ JOB 1: LOGISTICS
XA, XB = 640.0, 716.0
TROLLEY = (
    '<g shape-rendering="crispEdges">'
    '<rect x="0" y="-9" width="26" height="3" fill="#2a3150"/>'
    '<rect x="0" y="-9" width="26" height="1" fill="#ffd34a"/>'
    '<rect x="-2" y="-25" width="2" height="17" fill="#9aa3b8"/>'
    '<rect x="-5" y="-26" width="6" height="2" fill="#e8eefc"/>'
    '<rect x="3" y="-6" width="4" height="5" fill="#0a0620"/>'
    '<rect x="19" y="-6" width="4" height="5" fill="#0a0620"/>'
    '<rect x="4" y="-4" width="2" height="2" fill="#9aa3b8"/>'
    '<rect x="20" y="-4" width="2" height="2" fill="#9aa3b8"/>'
    '</g>'
)


def logistics():
    S = [
        seg("settle", 1.2, XA, pose="stand", face=1),
        seg("face_stack", 0.5, XA, pose="stand", face=-1),
        seg("grab_high", 1.0, XA, pose="reach", face=-1),
        seg("lift_high", 0.8, XA, pose="carry", face=-1),
        seg("turn_1", 0.5, XA, pose="carry", face=1),
        seg("lower_1", 1.0, XA, pose="squatC", face=1),
        seg("turn_2", 0.5, XA, pose="stand", face=-1),
        seg("grab_low", 1.2, XA, pose="squat", face=-1),
        seg("lift_low", 0.9, XA, pose="squatC", face=-1),
        seg("rise_2", 0.7, XA, pose="carry", face=-1),
        seg("turn_3", 0.5, XA, pose="carry", face=1),
        seg("place_2", 1.0, XA, pose="carry", face=1),
        seg("to_handle", 0.8, XA, pose="stand", face=1),
        seg("push", (XB - XA) / 14.0, XA, XB, pose="push", face=1),
        seg("park", 0.8, XB, pose="stand", face=1),
        seg("take_top", 1.0, XB, pose="carry", face=1),
        seg("turn_4", 0.5, XB, pose="carry", face=-1),
        seg("lower_b1", 1.0, XB, pose="squatC", face=-1),
        seg("turn_5", 0.5, XB, pose="stand", face=1),
        seg("grab_t_low", 1.2, XB, pose="squat", face=1),
        seg("lift_t_low", 0.9, XB, pose="squatC", face=1),
        seg("rise_b", 0.7, XB, pose="carry", face=1),
        seg("turn_6", 0.5, XB, pose="carry", face=-1),
        seg("place_b2", 1.0, XB, pose="carry", face=-1),
        seg("to_tow", 0.9, XB, pose="stand", face=-1),
        seg("tow", (XB - XA) / 14.0, XB, XA, pose="tow", face=-1),
        seg("arrive", 1.0, XA, pose="stand", face=-1),
    ]
    for g in S:
        g["y0"] = LEDGE
        g["y1"] = LEDGE
    tl = TL(S)
    I = lambda l: tl.idx(l)[0]
    n = tl.n
    R = lambda a, b: set(range(a, b + 1))

    a_hi = R(0, I("grab_high")) | R(I("tow"), n - 1)
    a_lo = R(0, I("grab_low")) | R(I("tow"), n - 1)
    t_lo = R(I("lower_1") + 1, I("grab_t_low"))
    t_hi = R(I("place_2") + 1, I("park"))
    b_lo = R(I("lower_b1") + 1, n - 1)
    b_hi = R(I("place_b2") + 1, n - 1)

    SINK = 36.0
    ya = [0.0 if i <= I("push") else (SINK if i <= I("tow") else 0.0) for i in range(n + 1)]
    yb = [SINK if i <= I("push") else (0.0 if i <= I("tow") else SINK) for i in range(n + 1)]

    def crate_at(wx, face, cx, cy, on):
        return gated(tl, on, f'<use href="#w-crate" transform="translate({-2 * CX + 2 * cx} {-2 * FOOT_Y + 2 * cy}) scale(2)"/>',
                     attrs=f'transform="translate({f(wx)} {f(LEDGE)}) scale({face} 1)"')

    ped = lambda wx: (f'<rect x="{f(wx - 28)}" y="{f(LEDGE - 8)}" width="20" height="8" fill="#2a3150"/>'
                      f'<rect x="{f(wx - 28)}" y="{f(LEDGE - 8)}" width="20" height="2" fill="#ffd34a"/>')

    out = []
    for xw in (XA, XB):
        out.append(f'<rect x="{f(xw - 29)}" y="{f(LEDGE + 0.8)}" width="22" height="2" fill="#16123a"/>'
                   f'<rect x="{f(xw - 29)}" y="{f(LEDGE + 0.8)}" width="22" height="0.8" fill="#ffd34a"/>')

    def stack(ys, body):
        return (f'<g clip-path="url(#ledgeclip)"><g>'
                f'<animateTransform attributeName="transform" type="translate" '
                f'values="{";".join("0 " + f(v) for v in ys)}" keyTimes="{tl.kt()}" '
                f'dur="{f(tl.T)}s" repeatCount="indefinite"/>{body}</g></g>')

    out.append(stack(ya, ped(XA) + crate_at(XA, -1, 19, 16, a_lo) + crate_at(XA, -1, 19, 10, a_hi)))
    out.append(stack(yb, ped(XB) + crate_at(XB, -1, 19, 16, b_lo) + crate_at(XB, -1, 19, 10, b_hi)))

    tx = [(S[i]["x0"] + 8 if i < n else S[-1]["x1"] + 8, LEDGE) for i in range(n + 1)]

    def on_trolley(body):
        return (f'<g transform="translate({f(tx[0][0])} {f(LEDGE)})">'
                f'<animateTransform attributeName="transform" type="translate" '
                f'values="{";".join(f(x) + " " + f(y) for x, y in tx)}" keyTimes="{tl.kt()}" '
                f'dur="{f(tl.T)}s" repeatCount="indefinite"/>{body}</g>')

    out.append(on_trolley(TROLLEY))
    cr = lambda row, on: gated(tl, on, f'<use href="#w-crate" transform="translate(2 {-21 if row == 16 else -33}) scale(2)"/>')
    out.append(on_trolley(cr(16, t_lo) + cr(10, t_hi)))

    act, _ = actor(tl, "L", {"push": 0.57, "tow": 0.57})
    out.append(act)
    return "".join(out), tl


# ================================================================ JOB 2: INSPECTOR
STATIONS = [300.0, 440.0, 580.0, 720.0]
X0I = 262.0


def inspector():
    S = [seg("idle", 2.0, X0I, pose="stand", face=1)]
    prev = X0I
    for k, xs in enumerate(STATIONS):
        S.append(seg(f"walk{k}", abs(xs - prev) / 20.0, prev, xs, pose="walk", face=1))
        S.append(seg(f"scan{k}", 3.6, xs, pose="scan", face=1))
        S.append(seg(f"read{k}", 1.8, xs, pose="read", face=1))
        prev = xs
    S.append(seg("turn", 0.5, prev, pose="stand", face=-1))
    S.append(seg("return", (prev - X0I) / 20.0, prev, X0I, pose="walk", face=-1))
    S.append(seg("home", 0.5, X0I, pose="stand", face=1))
    for g in S:
        g["y0"] = GROUND
        g["y1"] = GROUND
    tl = TL(S)
    I = lambda l: tl.idx(l)[0]
    n = tl.n
    act, _ = actor(tl, "I", {"walk": 0.4, "scan": 0.4})
    ov = []
    for k, xs in enumerate(STATIONS):
        lx = xs + 13
        on = set(range(I(f"read{k}"), n)) - {n - 1} - {0}
        ov.append(f'<rect x="{f(lx - 4)}" y="266.6" width="8" height="3" fill="#202c3c"/>'
                  + gated(tl, on, f'<rect x="{f(lx - 4)}" y="266.6" width="8" height="3" fill="#39ff6a"/>'))

    beam_on = {i for k in range(len(STATIONS)) for i in tl.idx(f"scan{k}")}
    xs_b = [(S[i]["x0"] if i < n else S[-1]["x1"]) + 13 for i in range(n + 1)]
    pts = ";".join(f"{f(x)} 0" for x in xs_b)
    beam = (f'<g opacity="0">{tl.disc(tl.vis(beam_on))}'
            f'<g><animateTransform attributeName="transform" type="translate" values="{pts}" '
            f'keyTimes="{tl.kt()}" dur="{f(tl.T)}s" repeatCount="indefinite"/>'
            f'<polygon points="-3,275 3,275 46,264 -46,264" fill="url(#beamI)" opacity=".5">'
            f'<animate attributeName="opacity" values=".25;.5;.25" dur=".8s" repeatCount="indefinite"/></polygon>'
            f'<rect x="-44" y="264.4" width="1.6" height="8.6" fill="#9ff4ff" opacity=".5">'
            f'<animate attributeName="x" values="-44;42;-44" dur="3.6s" repeatCount="indefinite" keyTimes="0;.5;1"/></rect>'
            f'</g></g>')
    return act, "".join(ov) + beam, tl


# ================================================================ JOB 3: TECHNICIAN
LT, LB = (831.0, 168.0), (852.0, 311.0)
LAD_W = 17.0
HOME = 905.0
PX, PY = 815.5, 178.0
YT = 222.0


def lad_x(y):
    return LT[0] + LAD_W / 2.0 + (y - LT[1]) * (LB[0] - LT[0]) / (LB[1] - LT[1])


def technician():
    xb, xt = lad_x(GROUND), lad_x(YT)
    S = [
        seg("rest", 2.6, HOME, pose="stand", face=-1, y0=GROUND),
        seg("to_ladder", (HOME - xb) / 14.0, HOME, xb, pose="walk", face=-1, y0=GROUND),
        seg("mount", 0.7, xb, pose="climb", face=-1, y0=GROUND),
        seg("up", (GROUND - YT) / 9.5, xb, xt, pose="climb", face=-1, y0=GROUND, y1=YT),
        seg("hang", 1.2, xt, pose="hang", face=-1, y0=YT),
        seg("open_panel", 1.0, xt, pose="open", face=-1, y0=YT),
        seg("disconnect", 1.4, xt, pose="pull", face=-1, y0=YT),
        seg("work1", 2.8, xt, pose="work", face=-1, y0=YT),
        seg("work2", 2.0, xt, pose="work", face=-1, y0=YT),
        seg("reconnect", 1.4, xt, pose="seat", face=-1, y0=YT),
        seg("test", 2.2, xt, pose="test", face=-1, y0=YT),
        seg("check", 1.2, xt, pose="check", face=-1, y0=YT),
        seg("close_panel", 1.0, xt, pose="open", face=-1, y0=YT),
        seg("pick", 1.2, xt, pose="pick", face=-1, y0=YT),
        seg("down", (GROUND - YT) / 9.5, xt, xb, pose="climb", face=-1, y0=YT, y1=GROUND),
        seg("dismount", 0.6, xb, pose="stand", face=-1, y0=GROUND),
        seg("back", (HOME - xb) / 14.0, xb, HOME, pose="walk", face=1, y0=GROUND),
    ]
    tl = TL(S)
    I = lambda l: tl.idx(l)[0]
    n = tl.n
    R = lambda a, b: set(range(I(a), I(b) + 1))

    act, _ = actor(tl, "T", {"walk": 0.57, "climb": 0.6, "work": 0.45, "pull": 0.7, "seat": 0.7, "test": 0.55})

    box_on = R("open_panel", "pick")
    box_x = lad_x(YT - 10) + LAD_W / 2.0 + 1.0
    box = gated(
        tl, box_on,
        f'<g transform="translate({f(box_x)} {f(YT - 26)})">'
        f'<rect x="-1" y="0" width="2" height="4" fill="#9aa3b8"/>'
        f'<rect x="-5" y="4" width="10" height="7" fill="#d6283a"/>'
        f'<rect x="-5" y="4" width="10" height="2" fill="#8a1624"/>'
        f'<rect x="-1" y="7" width="2" height="2" fill="#ffe26a"/></g>'
    )

    testing = {I("test")}
    green = R("check", "back")
    red = set(range(n)) - green - testing

    hinge_x = PX + 10.0
    door_scales = []
    for i in range(n + 1):
        if i <= I("open_panel"):
            door_scales.append(1.0)
        elif i <= I("close_panel"):
            door_scales.append(-0.5)
        else:
            door_scales.append(1.0)

    door = (
        f'<g transform="translate({f(hinge_x)} {f(PY + 4)})">'
        f'<g transform="scale(1 1)">'
        f'<animateTransform attributeName="transform" type="scale" '
        f'values="{";".join(f(sx) + " 1" for sx in door_scales)}" '
        f'keyTimes="{tl.kt()}" dur="{f(tl.T)}s" repeatCount="indefinite"/>'
        f'<rect x="-9" y="0" width="9" height="9" fill="#44528a" stroke="#1d2444" stroke-width="0.6"/>'
        f'<rect x="-8" y="4" width="1.6" height="2" fill="#ffd34a"/>'
        f'</g></g>'
    )

    cable_seated = f"M{f(PX + 8.6)} {f(PY + 11.4)} Q{f(PX + 6.4)} {f(PY + 9.2)} {f(PX + 3.2)} {f(PY + 8.8)}"
    cable_pulled = f"M{f(PX + 8.6)} {f(PY + 11.4)} Q{f(PX + 8.8)} {f(PY + 14.5)} {f(PX + 5.8)} {f(PY + 12.6)}"
    plug_seated = (PX + 2.4, PY + 7.9)
    plug_pulled = (PX + 5.0, PY + 11.7)

    cable_paths = []
    plug_pts = []
    for i in range(n + 1):
        detached = I("disconnect") < i <= I("work2") + 1
        cable_paths.append(cable_pulled if detached else cable_seated)
        plug_pts.append(plug_pulled if detached else plug_seated)

    cable = (
        f'<path d="{cable_seated}" fill="none" stroke="#ff4fb0" stroke-width="1.3" stroke-linecap="round">'
        f'<animate attributeName="d" values="{";".join(cable_paths)}" keyTimes="{tl.kt()}" '
        f'dur="{f(tl.T)}s" repeatCount="indefinite"/></path>'
        f'<g transform="translate({f(plug_seated[0])} {f(plug_seated[1])})">'
        f'<animateTransform attributeName="transform" type="translate" '
        f'values="{";".join(f(x) + " " + f(y) for x, y in plug_pts)}" '
        f'keyTimes="{tl.kt()}" dur="{f(tl.T)}s" repeatCount="indefinite"/>'
        f'<rect x="0" y="0" width="2.2" height="1.8" fill="#ffe26a"/>'
        f'<rect x="-0.9" y="0.4" width="0.9" height="1.0" fill="#e8eefc"/></g>'
    )

    panel = (
        f'<g shape-rendering="crispEdges">'
        f'<rect x="{f(PX - 1)}" y="{f(PY - 1)}" width="12" height="16" fill="#0a0620"/>'
        f'<rect x="{f(PX)}" y="{f(PY)}" width="10" height="14" fill="#262c4c"/>'
        f'<rect x="{f(PX + 1)}" y="{f(PY + 4)}" width="8" height="9" fill="#12142a"/>'
        f'<path d="M{f(PX + 2)} {f(PY + 6)}h6M{f(PX + 2)} {f(PY + 10.6)}h6" stroke="#37e6ff" stroke-width=".7" opacity=".85"/>'
        f'<rect x="{f(PX + 1.5)}" y="{f(PY + 7.5)}" width="1.6" height="2.6" fill="#9aa3b8"/>'
        f'<rect x="{f(PX + 7.9)}" y="{f(PY + 10.8)}" width="1.2" height="1.4" fill="#5a627a"/>'
        + cable
        + door
        + gated(tl, red,
                f'<rect x="{f(PX + 3.5)}" y="{f(PY + 1)}" width="3" height="2.4" fill="#ff3b3b">'
                f'<animate attributeName="opacity" values="1;0.15;1" keyTimes="0;.5;1" calcMode="discrete" dur="1s" repeatCount="indefinite"/></rect>')
        + gated(tl, testing,
                f'<rect x="{f(PX + 3.5)}" y="{f(PY + 1)}" width="3" height="2.4" fill="#ffb347">'
                f'<animate attributeName="opacity" values="1;0.35;1" keyTimes="0;.5;1" calcMode="discrete" dur="0.4s" repeatCount="indefinite"/></rect>')
        + gated(tl, green, f'<rect x="{f(PX + 3.5)}" y="{f(PY + 1)}" width="3" height="2.4" fill="#39ff6a"/>')
        + '</g>'
    )

    sparks = gated(tl, R("work1", "work2"), "".join(
        f'<rect x="{f(PX + dx)}" y="{f(PY + dy)}" width="1.3" height="1.3" fill="{col}">'
        f'<animate attributeName="opacity" values="1;0;1;0" keyTimes="0;.25;.5;.75" calcMode="discrete" dur="{d}s" repeatCount="indefinite"/></rect>'
        for dx, dy, d, col in (
            (3.2, 8.2, .30, "#ffe26a"), (5.0, 9.6, .23, "#37e6ff"),
            (2.2, 7.0, .37, "#ffe26a"), (6.1, 7.6, .28, "#ffffff"),
        )
    ))

    test_glow = gated(
        tl, testing,
        f'<circle cx="{f(PX + 3.0)}" cy="{f(PY + 8.8)}" r="3.4" fill="#37e6ff" filter="url(#blur2)" opacity=".85">'
        f'<animate attributeName="fill" values="#ffb347;#37e6ff;#39ff6a" keyTimes="0;.5;1" dur="{f(S[I("test")]["d"])}s" repeatCount="indefinite"/></circle>'
    )

    local_env = []
    city_env = []
    bb_env = []
    for i in range(n + 1):
        if i <= I("disconnect"):
            local_env.append(1.0)
            city_env.append(1.0)
            bb_env.append(1.0)
        elif i <= I("test"):
            local_env.append(0.08)
            city_env.append(0.52)
            bb_env.append(0.68)
        else:
            local_env.append(1.0)
            city_env.append(1.0)
            bb_env.append(1.0)

    tl.deco_envelopes = {
        "local": tl_envelope(tl, local_env),
        "city": tl_envelope(tl, city_env),
        "bb": tl_envelope(tl, bb_env),
    }

    return panel + box + act + sparks + test_glow, tl


# ================================================================ JOB 4: GRID LADDER WORKER
LT_G, LB_G = (172.0, 162.0), (164.0, 312.0)
LAD_G_W = 16.0
HOME_G = 112.0


def lad_g_x(y):
    return LT_G[0] + LAD_G_W / 2.0 + (y - LT_G[1]) * (LB_G[0] - LT_G[0]) / (LB_G[1] - LT_G[1])


def pick_grid_targets(weeks, max_targets=3):
    """Select up to max_targets real ACTIVE (lv >= 1) cells from left columns (0..7).
    Never selects empty (lv == 0) cells and never invents data."""
    if not weeks:
        return []
    for col_limit in (5, 8):
        candidates = []
        for wi in range(min(col_limit, len(weeks))):
            for wd, lv in sorted(weeks[wi].items()):
                if 0 <= wd < 7 and lv >= 2:
                    candidates.append((wi, wd, lv))
        if not candidates:
            for wi in range(min(col_limit, len(weeks))):
                for wd, lv in sorted(weeks[wi].items()):
                    if 0 <= wd < 7 and lv >= 1:
                        candidates.append((wi, wd, lv))
        if candidates:
            picked = []
            used_rows = set()
            for item in sorted(candidates, key=lambda t: (t[0], -t[2], t[1])):
                if item[1] not in used_rows:
                    picked.append(item)
                    used_rows.add(item[1])
                    if len(picked) == max_targets:
                        break
            return sorted(picked, key=lambda t: -t[1])
    return []


def grid_worker(weeks):
    targets = pick_grid_targets(weeks, max_targets=3)
    xb = lad_g_x(GROUND)
    if not targets:
        tl = TL([seg("rest", 8.0, HOME_G, pose="stand", face=1, y0=GROUND)])
        act, _ = actor(tl, "G")
        return act, "", tl

    stylus_dy = (FOOT_Y - STYLUS_TIP_Y) * 2.0
    stops = []
    for wi, wd, lv in targets:
        cell_x = GX0 + wi * PITCH_X
        cell_y = GY0 + wd * PITCH_Y
        cy = cell_y + CELL_H / 2.0
        wy = max(LT_G[1] + 40.0, min(GROUND - 14.0, cy + stylus_dy))
        stops.append((wi, wd, lv, cell_x, cell_y, cy, lad_g_x(wy), wy))

    S = [
        seg("rest", 3.2, HOME_G, pose="stand", face=1, y0=GROUND),
        seg("to_ladder", (xb - HOME_G) / 14.0, HOME_G, xb, pose="walk", face=1, y0=GROUND),
        seg("mount", 0.7, xb, pose="climb", face=1, y0=GROUND),
    ]
    cur_x, cur_y = xb, GROUND
    for k, (_, _, _, _, _, _, wx, wy) in enumerate(stops):
        climb_d = max(0.9, abs(cur_y - wy) / 11.0)
        S.append(seg(f"climb{k}", climb_d, cur_x, wx, pose="climb", face=1, y0=cur_y, y1=wy))
        S.append(seg(f"reach{k}", 0.9, wx, pose="reach", face=1, y0=wy))
        S.append(seg(f"mark{k}", 2.2, wx, pose="mark", face=1, y0=wy))
        cur_x, cur_y = wx, wy

    S.append(seg("pause_top", 0.8, cur_x, pose="reach", face=1, y0=cur_y))
    S.append(seg("down", max(1.5, abs(GROUND - cur_y) / 11.0), cur_x, xb, pose="climb", face=1, y0=cur_y, y1=GROUND))
    S.append(seg("dismount", 0.6, xb, pose="stand", face=1, y0=GROUND))
    S.append(seg("back", (xb - HOME_G) / 14.0, xb, HOME_G, pose="walk", face=-1, y0=GROUND))

    tl = TL(S)
    I = lambda l: tl.idx(l)[0]
    act, _ = actor(tl, "G", {"walk": 0.54, "climb": 0.58, "mark": 0.55})

    ov = []
    for k, (wi, wd, lv, cell_x, cell_y, cy, wx, wy) in enumerate(stops):
        tip_x = wx + (STYLUS_TIP_X - CX) * 2.0
        tip_y = wy - (FOOT_Y - STYLUS_TIP_Y) * 2.0
        accent = "#b9ffcf" if lv >= 3 else "#39ff6a"
        mark_on = {I(f"mark{k}")}
        glow_on = set(range(I(f"mark{k}"), I("down")))

        beam_line = gated(
            tl, mark_on,
            f'<line x1="{f(tip_x)}" y1="{f(tip_y)}" x2="{f(cell_x - 0.8)}" y2="{f(cy)}" '
            f'stroke="{accent}" stroke-width="1.2" stroke-dasharray="2 1.5" opacity=".9">'
            f'<animate attributeName="opacity" values=".45;1;.45" dur="0.55s" repeatCount="indefinite"/></line>'
            f'<circle cx="{f(tip_x)}" cy="{f(tip_y)}" r="2.2" fill="{accent}" filter="url(#blur2)">'
            f'<animate attributeName="opacity" values=".3;1;.3" dur="0.55s" repeatCount="indefinite"/></circle>'
        )
        bracket = gated(
            tl, glow_on,
            f'<rect x="{f(cell_x - 1.2)}" y="{f(cell_y - 1.2)}" width="{f(CELL_W + 2.4)}" '
            f'height="{f(CELL_H + 2.4)}" rx="{r(CELL_R + 0.6)}" ry="{r(CELL_R + 0.6)}" '
            f'fill="none" stroke="{accent}" stroke-width="1.2" filter="url(#blur2)" opacity=".8"/>'
            f'<rect x="{f(cell_x - 0.9)}" y="{f(cell_y - 0.9)}" width="{f(CELL_W + 1.8)}" '
            f'height="{f(CELL_H + 1.8)}" rx="{r(CELL_R + 0.4)}" ry="{r(CELL_R + 0.4)}" '
            f'fill="none" stroke="{accent}" stroke-width="0.9">'
            f'<animate attributeName="opacity" values=".45;1;.45" dur="1.4s" repeatCount="indefinite"/></rect>'
        )
        ov.append(beam_line + bracket)

    return act, "".join(ov), tl


def draw_ladder(lt, lb, wdt, rail_col, rung_col, rungs=13):
    out = (f'<g stroke="{rail_col}" stroke-width="2" shape-rendering="crispEdges">'
           f'<line x1="{r(lt[0])}" y1="{r(lt[1])}" x2="{r(lb[0])}" y2="{r(lb[1])}"/>'
           f'<line x1="{r(lt[0] + wdt)}" y1="{r(lt[1])}" x2="{r(lb[0] + wdt)}" y2="{r(lb[1])}"/></g>'
           f'<g stroke="{rung_col}" stroke-width="1.6" shape-rendering="crispEdges">')
    for i in range(1, rungs):
        t = i / rungs
        x = lt[0] + (lb[0] - lt[0]) * t
        y = lt[1] + (lb[1] - lt[1]) * t
        out += f'<line x1="{r(x)}" y1="{r(y)}" x2="{r(x + wdt)}" y2="{r(y)}"/>'
    out += "</g>"
    return out


# ================================================================ JOB 5: MOBILE LADDER CREW (C1 + C2)
GROUND_CREW = 316.0          # foreground street plane (bottom outline y=318 inside VH=320)
CARRY_HAND_H = 21.0          # horizontal ladder centerline locked inside c_carry hands (row 15.5)
LAD_MOB_W = 14.0
LAD_BASE_LEN = 66.0
LAD_FLY_LEN = 60.0
LAD_FLY_MAX = 52.0           # max extension 66+104=170 (>= 8px overlap always)
GRIP_NEAR = 10.0
GRIP_FAR = 56.0
STAGING_BASE_X = 216.0
SAFE_X_MIN = 200.0
SAFE_X_MAX = 804.0


def pick_crew_targets(weeks, max_targets=3):
    """Select up to max_targets real active (lv >= 1) cells spread across the FULL graph.
    Never selects empty (lv == 0) cells and never invents data."""
    if not weeks:
        return []
    active = []
    for wi, week in enumerate(weeks):
        for wd, lv in sorted(week.items()):
            if 0 <= wd < 7 and lv >= 1:
                active.append((wi, wd, lv))
    if not active:
        return []

    min_w = min(t[0] for t in active)
    max_w = max(t[0] for t in active)
    span = max(1, max_w - min_w + 1)

    picked = []
    if span >= 3 and len(active) >= max_targets:
        for b in range(max_targets):
            lo = min_w + (span * b) / max_targets
            hi = min_w + (span * (b + 1)) / max_targets
            band = [t for t in active if (lo <= t[0] < hi or (b == max_targets - 1 and t[0] <= hi))]
            if not band:
                continue
            used_rows = {p[1] for p in picked}
            cand = sorted(band, key=lambda t: (-t[2], t[1] in used_rows, abs(t[0] - (lo + hi) * 0.5)))
            picked.append(cand[0])

    if len(picked) < max_targets:
        rem = [t for t in active if t not in picked]
        while rem and len(picked) < max_targets:
            if not picked:
                best = max(rem, key=lambda t: (t[2], -t[0], -t[1]))
            else:
                best = max(
                    rem,
                    key=lambda t: (
                        min(abs(t[0] - p[0]) for p in picked) >= 4,
                        t[2],
                        min(abs(t[0] - p[0]) * 1.2 + abs(t[1] - p[1]) * 0.6 for p in picked),
                    ),
                )
            picked.append(best)
            rem.remove(best)

    return sorted(picked, key=lambda t: (t[0], t[1]))


def plan_ladder_target(wi, wd, lv):
    """Compute physical base, top, lean angle, telescoping extension, and C1/C2 contact positions."""
    cell_x = GX0 + wi * PITCH_X
    cell_y = GY0 + wd * PITCH_Y
    cell_cx = cell_x + CELL_W / 2.0
    cell_cy = cell_y + CELL_H / 2.0

    # Switch lean direction so collapsed carry NEVER crosses left ladder (<=188) or panel (>=815.5).
    if (cell_x - 30.0 - LAD_BASE_LEN) < SAFE_X_MIN:
        top_x = cell_x + CELL_W + 8.0
        base_x = top_x + 24.0
        carry_sign = 1
        lean_face = -1
    else:
        top_x = cell_x - 8.0
        base_x = top_x - 22.0
        carry_sign = -1
        lean_face = 1

    top_y = cell_y - 4.0
    dx = top_x - base_x
    dy = GROUND_CREW - top_y
    lean_deg = math.degrees(math.atan2(dx, dy))
    total_len = math.hypot(dx, dy)
    ext_need = max(0.0, total_len - LAD_BASE_LEN)
    s1 = min(LAD_FLY_MAX, ext_need * 0.5)
    s2 = min(LAD_FLY_MAX, ext_need - s1)

    hand_dy = (FOOT_Y - CALIPER_TIP_Y) * 2.0
    wy = max(top_y + 34.0, min(GROUND_CREW - 14.0, cell_cy + hand_dy))
    u = (GROUND_CREW - wy) / max(1.0, dy)
    rail_x_at_wy = base_x + u * dx
    climb_x = rail_x_at_wy - lean_face * 6.0
    mount_x = base_x - lean_face * 6.0
    brace_x = base_x + lean_face * 12.0

    return dict(
        wi=wi, wd=wd, lv=lv,
        cell_x=cell_x, cell_y=cell_y, cell_cx=cell_cx, cell_cy=cell_cy,
        base_x=base_x, top_x=top_x, top_y=top_y,
        carry_sign=carry_sign, lean_face=lean_face, lean_deg=lean_deg,
        s1=s1, s2=s2, mount_x=mount_x, climb_x=climb_x, brace_x=brace_x, wy=wy,
        rail_x_at_wy=rail_x_at_wy,
    )


def _ladder_section(y_top, length, width, rail_col, rung_col, rungs, foot_caps=False):
    hw = width / 2.0
    out = (f'<g stroke="{rail_col}" stroke-width="1.9" stroke-linecap="square" shape-rendering="crispEdges">'
           f'<line x1="{f(-hw)}" y1="{f(y_top + length)}" x2="{f(-hw)}" y2="{f(y_top)}"/>'
           f'<line x1="{f(hw)}" y1="{f(y_top + length)}" x2="{f(hw)}" y2="{f(y_top)}"/></g>'
           f'<g stroke="{rung_col}" stroke-width="1.2" shape-rendering="crispEdges">')
    for i in range(1, rungs):
        yy = y_top + (length * i) / rungs
        out += f'<line x1="{f(-hw)}" y1="{f(yy)}" x2="{f(hw)}" y2="{f(yy)}"/>'
    out += "</g>"
    out += (f'<rect x="{f(-hw - 0.9)}" y="{f(y_top)}" width="1.8" height="3" fill="#e8eefc"/>'
            f'<rect x="{f(hw - 0.9)}" y="{f(y_top)}" width="1.8" height="3" fill="#e8eefc"/>')
    if foot_caps:
        out += (f'<rect x="{f(-hw - 1.2)}" y="-2.2" width="2.4" height="2.4" fill="#0a0620"/>'
                f'<rect x="{f(hw - 1.2)}" y="-2.2" width="2.4" height="2.4" fill="#0a0620"/>')
    return out


def _ladder_markup(px, py, ang, f1, f2):
    base = _ladder_section(-LAD_BASE_LEN, LAD_BASE_LEN, LAD_MOB_W, "#ff9a1f", "#ffd34a", 7, foot_caps=True)
    fly1 = _ladder_section(-LAD_BASE_LEN, LAD_FLY_LEN, LAD_MOB_W - 3.0, "#37e6ff", "#c2f8ff", 6)
    fly2 = _ladder_section(-LAD_BASE_LEN, LAD_FLY_LEN, LAD_MOB_W - 5.6, "#ff4fb0", "#ffd3f0", 6)
    return (f'<g id="mobile-ladder" transform="translate({f(px)} {f(py)})">'
            f'<g transform="rotate({f(ang)})">{base}'
            f'<g transform="translate(0 {f(-f1)})">{fly1}'
            f'<g transform="translate(0 {f(-f2)})">{fly2}</g></g></g></g>')


def _animated_ladder_markup(p_vals, a_vals, f1_vals, f2_vals, kt, dur, px0, py0, a0):
    base = _ladder_section(-LAD_BASE_LEN, LAD_BASE_LEN, LAD_MOB_W, "#ff9a1f", "#ffd34a", 7, foot_caps=True)
    fly1 = _ladder_section(-LAD_BASE_LEN, LAD_FLY_LEN, LAD_MOB_W - 3.0, "#37e6ff", "#c2f8ff", 6)
    fly2 = _ladder_section(-LAD_BASE_LEN, LAD_FLY_LEN, LAD_MOB_W - 5.6, "#ff4fb0", "#ffd3f0", 6)
    return (
        f'<g id="mobile-ladder" transform="translate({f(px0)} {f(py0)})">'
        f'<animateTransform attributeName="transform" type="translate" values="{p_vals}" keyTimes="{kt}" dur="{dur}s" repeatCount="indefinite"/>'
        f'<g transform="rotate({f(a0)})">'
        f'<animateTransform attributeName="transform" type="rotate" values="{a_vals}" keyTimes="{kt}" dur="{dur}s" repeatCount="indefinite"/>'
        f'{base}'
        f'<g id="ladder-fly1">'
        f'<animateTransform attributeName="transform" type="translate" values="{f1_vals}" keyTimes="{kt}" dur="{dur}s" repeatCount="indefinite"/>'
        f'{fly1}'
        f'<g id="ladder-fly2">'
        f'<animateTransform attributeName="transform" type="translate" values="{f2_vals}" keyTimes="{kt}" dur="{dur}s" repeatCount="indefinite"/>'
        f'{fly2}'
        f'</g></g></g></g>'
    )


def ladder_crew(weeks):
    raw_targets = pick_crew_targets(weeks, max_targets=3)
    if not raw_targets:
        tl1 = TL([seg("idle", 8.0, STAGING_BASE_X + GRIP_FAR, pose="stand", face=1, y0=GROUND_CREW)])
        tl2 = TL([seg("idle", 8.0, STAGING_BASE_X + GRIP_NEAR, pose="stand", face=1, y0=GROUND_CREW)])
        act1, _ = actor(tl1, "C1")
        act2, _ = actor(tl2, "C2")
        lad_static = _ladder_markup(STAGING_BASE_X, GROUND_CREW - CARRY_HAND_H, 90.0, 0.0, 0.0)
        return f'<g id="crew-ladder-pair" shape-rendering="crispEdges">{lad_static}{act2}{act1}</g>', "", (tl1, tl2)

    plans = [plan_ladder_target(*t) for t in raw_targets]
    S1, S2, LAD = [], [], []
    py_carry = GROUND_CREW - CARRY_HAND_H

    def step(lab, d, c1, c2, lad):
        S1.append(seg(lab, d, c1[0], c1[1], pose=c1[4], face=c1[5], y0=c1[2], y1=c1[3]))
        S2.append(seg(lab, d, c2[0], c2[1], pose=c2[4], face=c2[5], y0=c2[2], y1=c2[3]))
        LAD.append(dict(lab=lab, d=d, px0=lad[0], px1=lad[1], py0=lad[2], py1=lad[3],
                        a0=lad[4], a1=lad[5], f10=lad[6], f11=lad[7], f20=lad[8], f21=lad[9]))

    def grip_pos(base_px, sign):
        if sign == 1:
            return base_px + GRIP_FAR, base_px + GRIP_NEAR, 90.0
        return base_px - GRIP_FAR, base_px - GRIP_NEAR, -90.0

    def c1_shaft_x(base_px, ang_deg, hand_y_above_ground):
        rad = math.radians(abs(ang_deg))
        c_val = math.cos(rad)
        r_along = min(LAD_BASE_LEN - 4.0, hand_y_above_ground / max(0.18, c_val))
        return base_px + (1 if ang_deg >= 0 else -1) * r_along * math.sin(rad)

    def add_plant_pivot_flip(tag, cur_px, from_sign, to_sign):
        """Rigid ground-planted turnaround: lower tail to street, pivot UP through vertical
        (0 deg, tip at GROUND_CREW-66=250, zero underground dip), swap sides, lower."""
        safe_px = max(SAFE_X_MIN + LAD_BASE_LEN + 10.0, min(SAFE_X_MAX - LAD_BASE_LEN - 10.0, cur_px))
        c1_s, c2_s, ang_s = grip_pos(cur_px, from_sign)
        if abs(safe_px - cur_px) > 0.5:
            c1_p, c2_p, _ = grip_pos(safe_px, from_sign)
            tf = 1 if safe_px >= cur_px else -1
            step(f"{tag}_shift", max(0.7, abs(safe_px - cur_px) / 28.0),
                 (c1_s, c1_p, GROUND_CREW, GROUND_CREW, "carry", tf),
                 (c2_s, c2_p, GROUND_CREW, GROUND_CREW, "carry", tf),
                 (cur_px, safe_px, py_carry, py_carry, ang_s, ang_s, 0.0, 0.0, 0.0, 0.0))
            c1_s, c2_s = c1_p, c2_p
        px = safe_px

        ang_72_from = 72.0 * from_sign
        c1_72_from = px + from_sign * LAD_BASE_LEN * math.sin(math.radians(72.0))
        c2_hold_from = px + from_sign * 10.0
        step(f"{tag}_plant", 0.55,
             (c1_s, c1_72_from, GROUND_CREW, GROUND_CREW, "bend", -from_sign),
             (c2_s, c2_hold_from, GROUND_CREW, GROUND_CREW, "bend", -from_sign),
             (px, px, py_carry, GROUND_CREW, ang_s, ang_72_from, 0.0, 0.0, 0.0, 0.0))

        angs_up = [ang_72_from, 46.0 * from_sign, 20.0 * from_sign, 0.0]
        c1_prev = c1_72_from
        for j in range(3):
            t_next = (j + 1) / 3.0
            a0, a1 = angs_up[j], angs_up[j + 1]
            c1_next = (px + from_sign * 10.0) if j == 2 else c1_shaft_x(px, a1, 20.0 + 18.0 * t_next)
            step(f"{tag}_up{j}", 0.36,
                 (c1_prev, c1_next, GROUND_CREW, GROUND_CREW, "walk", -from_sign),
                 (c2_hold_from, c2_hold_from, GROUND_CREW, GROUND_CREW, "brace", -from_sign),
                 (px, px, GROUND_CREW, GROUND_CREW, a0, a1, 0.0, 0.0, 0.0, 0.0))
            c1_prev = c1_next

        c1_far = px + to_sign * 10.0
        c2_far = px + to_sign * 10.0
        step(f"{tag}_swap", 0.45,
             (c1_prev, c1_far, GROUND_CREW, GROUND_CREW, "walk", to_sign),
             (c2_hold_from, c2_far, GROUND_CREW, GROUND_CREW, "walk", to_sign),
             (px, px, GROUND_CREW, GROUND_CREW, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0))

        angs_dn = [0.0, 20.0 * to_sign, 46.0 * to_sign, 72.0 * to_sign]
        c1_prev = c1_far
        for j in range(3):
            t_next = 1.0 - (j + 1) / 3.0
            a0, a1 = angs_dn[j], angs_dn[j + 1]
            c1_next = (px + to_sign * LAD_BASE_LEN * math.sin(math.radians(72.0))) if j == 2 else c1_shaft_x(px, a1, 20.0 + 18.0 * t_next)
            step(f"{tag}_dn{j}", 0.36,
                 (c1_prev, c1_next, GROUND_CREW, GROUND_CREW, "walk", to_sign),
                 (c2_far, c2_far, GROUND_CREW, GROUND_CREW, "brace", to_sign),
                 (px, px, GROUND_CREW, GROUND_CREW, a0, a1, 0.0, 0.0, 0.0, 0.0))
            c1_prev = c1_next

        c1_end, c2_end, ang_end = grip_pos(px, to_sign)
        step(f"{tag}_lift", 0.55,
             (c1_prev, c1_end, GROUND_CREW, GROUND_CREW, "bend", -to_sign),
             (c2_far, c2_end, GROUND_CREW, GROUND_CREW, "bend", -to_sign),
             (px, px, GROUND_CREW, py_carry, angs_dn[-1], ang_end, 0.0, 0.0, 0.0, 0.0))
        return px

    cur_sign = 1
    cur_px = STAGING_BASE_X
    cur_c1, cur_c2, cur_ang = grip_pos(cur_px, cur_sign)

    step("stage_hold", 1.8,
         (cur_c1, cur_c1, GROUND_CREW, GROUND_CREW, "stand", 1),
         (cur_c2, cur_c2, GROUND_CREW, GROUND_CREW, "stand", 1),
         (cur_px, cur_px, py_carry, py_carry, cur_ang, cur_ang, 0.0, 0.0, 0.0, 0.0))

    for k, pl in enumerate(plans):
        if cur_sign != pl["carry_sign"]:
            cur_px = add_plant_pivot_flip(f"flip{k}", cur_px, cur_sign, pl["carry_sign"])
            cur_sign = pl["carry_sign"]
            cur_c1, cur_c2, cur_ang = grip_pos(cur_px, cur_sign)

        dst_px = pl["base_x"]
        dst_c1, dst_c2, dst_ang = grip_pos(dst_px, cur_sign)
        dist = abs(dst_px - cur_px)
        travel_face = 1 if dst_px >= cur_px else -1
        if dist > 0.5:
            step(f"carry{k}", max(1.0, dist / 28.0),
                 (cur_c1, dst_c1, GROUND_CREW, GROUND_CREW, "carry", travel_face),
                 (cur_c2, dst_c2, GROUND_CREW, GROUND_CREW, "carry", travel_face),
                 (cur_px, dst_px, py_carry, py_carry, cur_ang, dst_ang, 0.0, 0.0, 0.0, 0.0))

        plant_ang = 72.0 * cur_sign
        c1_tip_x = dst_px + cur_sign * LAD_BASE_LEN * math.sin(math.radians(72.0))
        c2_brace = pl["brace_x"]
        step(f"plant{k}", 0.65,
             (dst_c1, c1_tip_x, GROUND_CREW, GROUND_CREW, "bend", -cur_sign),
             (dst_c2, c2_brace, GROUND_CREW, GROUND_CREW, "bend", -pl["lean_face"]),
             (dst_px, dst_px, py_carry, GROUND_CREW, dst_ang, plant_ang, 0.0, 0.0, 0.0, 0.0))

        c1_prev = c1_tip_x
        for j in range(4):
            t0, t1 = j / 4.0, (j + 1) / 4.0
            a0 = plant_ang + (pl["lean_deg"] - plant_ang) * t0
            a1 = plant_ang + (pl["lean_deg"] - plant_ang) * t1
            c1_next = pl["mount_x"] if j == 3 else c1_shaft_x(dst_px, a1, 20.0 + 18.0 * t1)
            step(f"raise{k}_{j}", 0.36,
                 (c1_prev, c1_next, GROUND_CREW, GROUND_CREW, "walk", pl["lean_face"]),
                 (c2_brace, c2_brace, GROUND_CREW, GROUND_CREW, "brace", -pl["lean_face"]),
                 (dst_px, dst_px, GROUND_CREW, GROUND_CREW, a0, a1, 0.0, 0.0, 0.0, 0.0))
            c1_prev = c1_next

        ext_d = max(0.55, (pl["s1"] + pl["s2"]) / 68.0)
        step(f"extend{k}", ext_d,
             (pl["mount_x"], pl["mount_x"], GROUND_CREW, GROUND_CREW, "stand", pl["lean_face"]),
             (c2_brace, c2_brace, GROUND_CREW, GROUND_CREW, "brace", -pl["lean_face"]),
             (dst_px, dst_px, GROUND_CREW, GROUND_CREW, pl["lean_deg"], pl["lean_deg"],
              0.0, pl["s1"], 0.0, pl["s2"]))

        climb_d = max(1.0, (GROUND_CREW - pl["wy"]) / 24.0)
        step(f"climb{k}", climb_d,
             (pl["mount_x"], pl["climb_x"], GROUND_CREW, pl["wy"], "climb", pl["lean_face"]),
             (c2_brace, c2_brace, GROUND_CREW, GROUND_CREW, "brace", -pl["lean_face"]),
             (dst_px, dst_px, GROUND_CREW, GROUND_CREW, pl["lean_deg"], pl["lean_deg"],
              pl["s1"], pl["s1"], pl["s2"], pl["s2"]))

        step(f"inspect{k}", 2.8,
             (pl["climb_x"], pl["climb_x"], pl["wy"], pl["wy"], "inspect", pl["lean_face"]),
             (c2_brace, c2_brace, GROUND_CREW, GROUND_CREW, "signal", -pl["lean_face"]),
             (dst_px, dst_px, GROUND_CREW, GROUND_CREW, pl["lean_deg"], pl["lean_deg"],
              pl["s1"], pl["s1"], pl["s2"], pl["s2"]))

        step(f"descend{k}", climb_d,
             (pl["climb_x"], pl["mount_x"], pl["wy"], GROUND_CREW, "climb", pl["lean_face"]),
             (c2_brace, c2_brace, GROUND_CREW, GROUND_CREW, "brace", -pl["lean_face"]),
             (dst_px, dst_px, GROUND_CREW, GROUND_CREW, pl["lean_deg"], pl["lean_deg"],
              pl["s1"], pl["s1"], pl["s2"], pl["s2"]))
        step(f"retract{k}", ext_d,
             (pl["mount_x"], pl["mount_x"], GROUND_CREW, GROUND_CREW, "stand", pl["lean_face"]),
             (c2_brace, c2_brace, GROUND_CREW, GROUND_CREW, "brace", -pl["lean_face"]),
             (dst_px, dst_px, GROUND_CREW, GROUND_CREW, pl["lean_deg"], pl["lean_deg"],
              pl["s1"], 0.0, pl["s2"], 0.0))

        c1_prev = pl["mount_x"]
        for j in range(4):
            t0, t1 = j / 4.0, (j + 1) / 4.0
            a0 = pl["lean_deg"] + (plant_ang - pl["lean_deg"]) * t0
            a1 = pl["lean_deg"] + (plant_ang - pl["lean_deg"]) * t1
            c1_next = c1_tip_x if j == 3 else c1_shaft_x(dst_px, a1, 38.0 - 18.0 * t1)
            step(f"lower{k}_{j}", 0.36,
                 (c1_prev, c1_next, GROUND_CREW, GROUND_CREW, "walk", cur_sign),
                 (c2_brace, c2_brace, GROUND_CREW, GROUND_CREW, "brace", -pl["lean_face"]),
                 (dst_px, dst_px, GROUND_CREW, GROUND_CREW, a0, a1, 0.0, 0.0, 0.0, 0.0))
            c1_prev = c1_next

        step(f"lift{k}", 0.65,
             (c1_tip_x, dst_c1, GROUND_CREW, GROUND_CREW, "bend", -cur_sign),
             (c2_brace, dst_c2, GROUND_CREW, GROUND_CREW, "bend", -pl["lean_face"]),
             (dst_px, dst_px, GROUND_CREW, py_carry, plant_ang, dst_ang, 0.0, 0.0, 0.0, 0.0))

        cur_px, cur_c1, cur_c2, cur_ang = dst_px, dst_c1, dst_c2, dst_ang

    if cur_sign != 1:
        cur_px = add_plant_pivot_flip("flip_home", cur_px, cur_sign, 1)
        cur_sign = 1
        cur_c1, cur_c2, cur_ang = grip_pos(cur_px, cur_sign)

    home_c1, home_c2, home_ang = grip_pos(STAGING_BASE_X, 1)
    ret_dist = abs(STAGING_BASE_X - cur_px)
    if ret_dist > 0.5:
        ret_face = 1 if STAGING_BASE_X >= cur_px else -1
        step("return_home", max(1.0, ret_dist / 28.0),
             (cur_c1, home_c1, GROUND_CREW, GROUND_CREW, "carry", ret_face),
             (cur_c2, home_c2, GROUND_CREW, GROUND_CREW, "carry", ret_face),
             (cur_px, STAGING_BASE_X, py_carry, py_carry, cur_ang, home_ang, 0.0, 0.0, 0.0, 0.0))

    tl1 = TL(S1)
    tl2 = TL(S2)
    assert abs(tl1.T - tl2.T) < 1e-6, "C1 and C2 timelines must match exactly"

    kt = tl1.kt()
    dur = f(tl1.T)
    p_vals = ";".join(f"{f(s['px0'])} {f(s['py0'])}" for s in LAD) + f";{f(LAD[-1]['px1'])} {f(LAD[-1]['py1'])}"
    a_vals = ";".join(f"{f(s['a0'])}" for s in LAD) + f";{f(LAD[-1]['a1'])}"
    f1_vals = ";".join(f"0 {f(-s['f10'])}" for s in LAD) + f";0 {f(-LAD[-1]['f11'])}"
    f2_vals = ";".join(f"0 {f(-s['f20'])}" for s in LAD) + f";0 {f(-LAD[-1]['f21'])}"

    lad_svg = _animated_ladder_markup(p_vals, a_vals, f1_vals, f2_vals, kt, dur,
                                      LAD[0]["px0"], LAD[0]["py0"], LAD[0]["a0"])

    act1, _ = actor(tl1, "C1", {"walk": 0.40, "carry": 0.40, "climb": 0.48, "inspect": 0.45})
    act2, _ = actor(tl2, "C2", {"walk": 0.40, "carry": 0.40, "signal": 0.55})

    ov = []
    for k, pl in enumerate(plans):
        insp_on = set(tl1.idx(f"inspect{k}"))
        tip_x = pl["climb_x"] + pl["lean_face"] * (CALIPER_TIP_X - CX) * 2.0
        tip_y = pl["wy"] - (FOOT_Y - CALIPER_TIP_Y) * 2.0
        edge_x = pl["cell_x"] if pl["lean_face"] > 0 else pl["cell_x"] + CELL_W
        accent = "#c2f8ff" if pl["lv"] >= 3 else "#37e6ff"
        cx, cy = pl["cell_x"], pl["cell_y"]
        ov.append(gated(
            tl1, insp_on,
            f'<line x1="{f(tip_x)}" y1="{f(tip_y)}" x2="{f(edge_x)}" y2="{f(pl["cell_cy"])}" '
            f'stroke="{accent}" stroke-width="1.3" stroke-dasharray="2.2 1.4">'
            f'<animate attributeName="opacity" values=".35;1;.35" dur="0.45s" repeatCount="indefinite"/></line>'
            f'<circle cx="{f(tip_x)}" cy="{f(tip_y)}" r="2.2" fill="{accent}" filter="url(#blur2)"/>'
            f'<rect x="{f(cx - 1.4)}" y="{f(cy - 1.4)}" width="{f(CELL_W + 2.8)}" height="{f(CELL_H + 2.8)}" '
            f'rx="{r(CELL_R + 0.8)}" ry="{r(CELL_R + 0.8)}" fill="none" stroke="{accent}" stroke-width="1.4" filter="url(#blur2)"/>'
            f'<rect x="{f(cx - 0.9)}" y="{f(cy - 0.9)}" width="{f(CELL_W + 1.8)}" height="{f(CELL_H + 1.8)}" '
            f'rx="{r(CELL_R + 0.4)}" ry="{r(CELL_R + 0.4)}" fill="none" stroke="#ffffff" stroke-width="0.8">'
            f'<animate attributeName="opacity" values=".4;1;.4" dur="0.8s" repeatCount="indefinite"/></rect>'
        ))

    crew_layer = f'<g id="crew-ladder-pair" shape-rendering="crispEdges">{lad_svg}{act2}{act1}</g>'
    return crew_layer, "".join(ov), (tl1, tl2)


# ================================================================ JOB 6: MAINTENANCE DRONE
def maintenance_drone(weeks, crew_targets):
    """Compact quad-drone flying smoothly between distant active contribution clusters."""
    crew_set = {(t[0], t[1]) for t in crew_targets}
    active = [(wi, wd, lv) for wi, w in enumerate(weeks) for wd, lv in sorted(w.items()) if 0 <= wd < 7 and lv >= 1]
    if not active:
        pts = [(260.0, 148.0), (500.0, 148.0), (740.0, 148.0), (500.0, 148.0), (260.0, 148.0)]
        vals = ";".join(f"{f(x)} {f(y)}" for x, y in pts)
        return (
            f'<g id="crew-drone">'
            f'<animateTransform attributeName="transform" type="translate" values="{vals}" '
            f'keyTimes="0;.25;.5;.75;1" dur="22s" repeatCount="indefinite" calcMode="spline" '
            f'keySplines="{";".join([EASE] * 4)}"/>'
            f'<g><animateTransform attributeName="transform" type="translate" values="0 0;0 -2.4;0 0" '
            f'keyTimes="0;.5;1" dur="2.6s" repeatCount="indefinite" calcMode="spline" keySplines="{EASE};{EASE}"/>'
            f'<use href="#w-mdrone" transform="translate(-13.2 -7.2) scale(1.2)" shape-rendering="crispEdges"/>'
            f'</g></g>',
            "",
            None,
        )

    candidates = [t for t in active if (t[0], t[1]) not in crew_set] or active
    by_col = sorted(candidates, key=lambda t: (t[0], -t[2]))
    picks = []
    if len(by_col) <= 4:
        picks = by_col
    else:
        for i in range(4):
            idx = round(i * (len(by_col) - 1) / 3.0)
            if by_col[idx] not in picks:
                picks.append(by_col[idx])

    segs = []
    p0_x = max(206.0, min(798.0, GX0 + picks[0][0] * PITCH_X + CELL_W / 2.0))
    p0_y = max(148.0, min(230.0, GY0 + picks[0][1] * PITCH_Y - 19.0))
    cx, cy = p0_x, p0_y
    for k, (wi, wd, lv) in enumerate(picks):
        tx = max(206.0, min(798.0, GX0 + wi * PITCH_X + CELL_W / 2.0))
        ty = max(148.0, min(230.0, GY0 + wd * PITCH_Y - 19.0))
        if abs(tx - cx) > 0.5 or abs(ty - cy) > 0.5:
            segs.append(seg(f"fly{k}", max(1.6, math.hypot(tx - cx, ty - cy) / 55.0), cx, tx, "fly", 1, cy, ty))
        segs.append(seg(f"scan{k}", 3.0, tx, tx, "scan", 1, ty, ty))
        cx, cy = tx, ty
    if abs(p0_x - cx) > 0.5 or abs(p0_y - cy) > 0.5:
        segs.append(seg("ret", max(1.6, math.hypot(p0_x - cx, p0_y - cy) / 55.0), cx, p0_x, "fly", -1, cy, p0_y))

    tl = TL(segs)
    scan_on = {i for i, s in enumerate(segs) if s["pose"] == "scan"}
    pos_vals = ";".join(f"{f(s['x0'])} {f(s['y0'])}" for s in segs) + f";{f(segs[-1]['x1'])} {f(segs[-1]['y1'])}"
    splines = ";".join([EASE] * tl.n)

    cone = gated(
        tl, scan_on,
        '<polygon points="-2,4 2,4 16,28 -16,28" fill="url(#droneScanGrad)" opacity=".75">'
        '<animate attributeName="opacity" values=".3;.85;.3" dur="0.9s" repeatCount="indefinite"/></polygon>'
        '<line x1="-13" y1="25" x2="13" y2="25" stroke="#c2f8ff" stroke-width="1" opacity=".9">'
        '<animate attributeName="y1" values="10;26;10" dur="1.4s" repeatCount="indefinite"/>'
        '<animate attributeName="y2" values="10;26;10" dur="1.4s" repeatCount="indefinite"/></line>'
    )
    rotors = (
        '<rect x="-12" y="-5" width="6" height="1.2" fill="#e8ffff" opacity=".2">'
        '<animate attributeName="opacity" values=".15;.9;.15" keyTimes="0;.5;1" calcMode="discrete" dur="0.16s" repeatCount="indefinite"/></rect>'
        '<rect x="6" y="-5" width="6" height="1.2" fill="#e8ffff" opacity=".2">'
        '<animate attributeName="opacity" values=".9;.15;.9" keyTimes="0;.5;1" calcMode="discrete" dur="0.16s" repeatCount="indefinite"/></rect>'
    )
    drone_svg = (
        f'<g id="crew-drone">'
        f'<animateTransform attributeName="transform" type="translate" values="{pos_vals}" '
        f'keyTimes="{tl.kt()}" dur="{f(tl.T)}s" repeatCount="indefinite" calcMode="spline" keySplines="{splines}"/>'
        f'<g>'
        f'<animateTransform attributeName="transform" type="translate" values="0 0;0 -2.6;0 0;0 1.8;0 0" '
        f'keyTimes="0;.25;.5;.75;1" dur="2.4s" repeatCount="indefinite" calcMode="spline" keySplines="{";".join([EASE] * 4)}"/>'
        f'{cone}'
        f'<use href="#w-mdrone" transform="translate(-13.2 -7.2) scale(1.2)" shape-rendering="crispEdges"/>'
        f'{rotors}'
        f'</g></g>'
    )

    drone_ov = []
    for k, (wi, wd, lv) in enumerate(picks):
        cx_cell = GX0 + wi * PITCH_X
        cy_cell = GY0 + wd * PITCH_Y
        on_k = set(tl.idx(f"scan{k}"))
        drone_ov.append(gated(
            tl, on_k,
            f'<rect x="{f(cx_cell - 1.2)}" y="{f(cy_cell - 1.2)}" width="{f(CELL_W + 2.4)}" height="{f(CELL_H + 2.4)}" '
            f'rx="{r(CELL_R + 0.6)}" ry="{r(CELL_R + 0.6)}" fill="none" stroke="#ff4fb0" stroke-width="1.0" '
            f'stroke-dasharray="2.5 1.5" opacity=".9">'
            f'<animate attributeName="opacity" values=".35;1;.35" dur="0.8s" repeatCount="indefinite"/></rect>'
        ))
    return drone_svg, "".join(drone_ov), tl


def render_workers(weeks):
    """Returns (defs, layer_under_grid, overlay_above_grid, timelines, deco_envelopes)."""
    lg, tl1 = logistics()
    ins, ov_ins, tl2 = inspector()
    tech, tl3 = technician()
    gwork, ov_grid, tl4 = grid_worker(weeks)
    crew_layer, ov_crew, (tl_c1, tl_c2) = ladder_crew(weeks)
    crew_targets = pick_crew_targets(weeks, max_targets=3)
    mdrone, ov_drone, tl_drone = maintenance_drone(weeks, crew_targets)

    ladders = (
        draw_ladder(LT, LB, LAD_W, "#f0901a", "#ffd34a", rungs=13)
        + draw_ladder(LT_G, LB_G, LAD_G_W, "#7d8aa8", "#ffd34a", rungs=13)
    )
    defs = (
        worker_sprite_defs()
        + '<linearGradient id="beamI" x1="0" y1="1" x2="0" y2="0">'
        + '<stop offset="0" stop-color="#9ff4ff" stop-opacity=".8"/>'
        + '<stop offset="1" stop-color="#37e6ff" stop-opacity=".05"/></linearGradient>'
        + '<linearGradient id="droneScanGrad" x1="0" y1="0" x2="0" y2="1">'
        + '<stop offset="0" stop-color="#c2f8ff" stop-opacity=".75"/>'
        + '<stop offset="1" stop-color="#37e6ff" stop-opacity=".04"/></linearGradient>'
    )
    layer = f'<g shape-rendering="crispEdges">{ladders}{lg}{ins}{tech}{gwork}</g>'
    overlay = ov_ins + ov_grid + ov_crew + ov_drone + crew_layer + mdrone
    timelines = (tl1, tl2, tl3, tl4, tl_c1, tl_c2) + ((tl_drone,) if tl_drone else ())
    return defs, layer, overlay, timelines, tl3.deco_envelopes


# ---------------------------------------------------------------------------
# Contribution grid & SVG assembly
# ---------------------------------------------------------------------------
def build_grid(weeks):
    groups = {lv: [] for lv in range(5)}
    for wi, week in enumerate(weeks):
        for wd, lv in week.items():
            if 0 <= wd < 7:
                x = GX0 + wi * PITCH_X
                y = GY0 + wd * PITCH_Y
                # Apply rx/ry directly on each <rect> (SVG ignores rx on parent <g>).
                groups[lv].append(
                    f'<rect x="{r(x)}" y="{r(y)}" width="{CELL_W}" height="{CELL_H}" '
                    f'rx="{r(CELL_R)}" ry="{r(CELL_R)}"/>'
                )
    parts = []
    for lv in (0, 1, 2):
        if groups[lv]:
            parts.append(f'<g fill="{LEVEL_COLORS[lv]}">{"".join(groups[lv])}</g>')
    # Soft halo under bright cells: static shape, fades in once and holds.
    for lv, flt in ((3, "glow3"), (4, "glow4")):
        if groups[lv]:
            parts.append(
                f'<g fill="{LEVEL_COLORS[lv]}" filter="url(#{flt})" opacity=".85">'
                f'{"".join(groups[lv])}'
                f'<animate attributeName="opacity" from="0" to=".85" dur="2.4s" begin="0s" '
                f'fill="freeze" repeatCount="1"/></g>'
            )
    for lv in (3, 4):
        if groups[lv]:
            parts.append(f'<g fill="{LEVEL_COLORS[lv]}">{"".join(groups[lv])}</g>')
    return f'<g shape-rendering="geometricPrecision" id="wall-cells">{"".join(parts)}</g>'


def build_svg(weeks, scene_mod=None):
    if scene_mod is None:
        scene_mod = load_scene_module()

    rng = random.Random(2026)
    bg = "".join(f'<path fill="{c}" d="{d}"/>' for c, d in scene_mod.BG_PATHS)

    # blinking windows (cover rect hides a lit window for a moment)
    wins = []
    for x, y, w, h, cv in scene_mod.WINDOWS:
        dur = rng.uniform(6, 14)
        t1 = round(rng.uniform(0.15, 0.7), 3)
        wins.append(
            f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{cv}" opacity="0">'
            f'<animate attributeName="opacity" values="0;0;1;1;0" '
            f'keyTimes="0;{t1:.3f};{t1+.001:.3f};{min(t1+.12,.97):.3f};1" '
            f'calcMode="discrete" dur="{dur:.1f}s" begin="{rng.uniform(0, 5):.1f}s" '
            f'repeatCount="indefinite"/></rect>'
        )

    # stars
    stars = []
    for _ in range(34):
        x, y = rng.randint(4, 474), rng.randint(2, 46)
        c = rng.choice(["#c9b3ff", "#ffffff", "#8fe9ff", "#ff9bf0"])
        stars.append(
            f'<rect x="{x}" y="{y}" width="1" height="1" fill="{c}" opacity=".15">'
            f'{anim("opacity", ".1;1;.1", rng.uniform(2.5, 6), begin=f"{rng.uniform(0, 5):.1f}s")}</rect>'
        )

    # clouds drift gently
    cloud_pos = {"cloudA": (2, 3), "cloudB": (149, 26), "cloudC": (278, 7), "cloudD": (466, 1)}
    clouds = []
    for i, (n, (x, y)) in enumerate(cloud_pos.items()):
        clouds.append(
            f'<g transform="translate({x*2} {y*2})"><g>'
            f'{tanim("translate", "0 0;26 0;0 0", 38 + i*9, calc="spline", keytimes="0;.5;1", splines=EASE+";"+EASE)}'
            f'{use(n)}</g></g>'
        )

    # moon halo
    mx, my = 1556 * F, 98 * F
    moon = (
        f'<g filter="url(#blur8)"><circle cx="{r(mx)}" cy="{r(my)}" r="34" fill="#c98bff" opacity=".4">'
        f'{anim("opacity", ".25;.5;.25", 7, calc="spline", keytimes="0;.5;1", splines=EASE+";"+EASE)}</circle></g>'
    )

    # billboard + signs glow (mildly dimmed during technician power-off repair)
    bb_inner = (
        f'<rect x="{r(165*F)}" y="{r(95*F)}" width="{r(238*F)}" height="{r(212*F)}" rx="3" fill="none" '
        f'stroke="#c18bff" stroke-width="2.5" filter="url(#blur3)" opacity=".5">'
        f'{anim("opacity", ".3;.75;.3", 4.5, calc="spline", keytimes="0;.5;1", splines=EASE+";"+EASE)}</rect>'
        f'<circle cx="{r(290*F)}" cy="{r(210*F)}" r="26" fill="#b57bff" filter="url(#blur8)" opacity=".18">'
        f'{anim("opacity", ".1;.28;.1", 6, calc="spline", keytimes="0;.5;1", splines=EASE+";"+EASE)}</circle>'
        f'<rect x="{r(172*F)}" y="{r(100*F)}" width="{r(224*F)}" height="2" fill="#e6d4ff" opacity="0" clip-path="url(#bbclip)">'
        f'<animate attributeName="y" values="{r(100*F)};{r(300*F)}" dur="7s" repeatCount="indefinite"/>'
        f'<animate attributeName="opacity" values="0;.22;.22;0" keyTimes="0;.1;.9;1" dur="7s" repeatCount="indefinite"/></rect>'
    )

    def pulse(cx, cy, rad, col, dur, lo=.15, hi=.6, flt="blur5", begin="0s"):
        return (
            f'<circle cx="{r(cx*F)}" cy="{r(cy*F)}" r="{rad}" fill="{col}" filter="url(#{flt})" opacity="{lo}">'
            f'{anim("opacity", f"{lo};{hi};{lo}", dur, begin=begin, calc="spline", keytimes="0;.5;1", splines=EASE+";"+EASE)}</circle>'
        )

    def blink(cx, cy, col, dur, begin="0s", rad=2):
        return (
            f'<circle cx="{r(cx*F)}" cy="{r(cy*F)}" r="{rad}" fill="{col}" filter="url(#blur2)" opacity="0">'
            f'<animate attributeName="opacity" values="0;1;1;0;0" keyTimes="0;.05;.35;.4;1" '
            f'dur="{dur}s" begin="{begin}" repeatCount="indefinite"/></circle>'
        )

    # Decorative lighting partitioned into right-panel local circuit vs broader city accents.
    right_lights = "".join([
        pulse(2040, 300, 18, "#39ff6a", 4.2),
        pulse(2105, 295, 14, "#39ff6a", 5.1, begin="1s"),
        pulse(2070, 450, 34, "#8a5cff", 4.8, .12, .45),
        blink(2110, 350, "#ffa63a", 1.8),
        blink(2040, 72, "#ff4f4f", 2.2, "0.5s"),
        blink(1942, 24, "#ff4f4f", 3.0, "1s"),
    ])
    city_lights = "".join([
        pulse(92, 222, 14, "#37e6ff", 3.6),
        pulse(215, 628, 22, "#39ff6a", 3.9),
        pulse(1130, 268, 30, "#9b7bff", 3.2, .1, .4),
        pulse(1030, 255, 10, "#37e6ff", 2.7, .15, .7),
        pulse(1550, 262, 16, "#39ff6a", 3.1, .15, .5),
        pulse(628, 262, 16, "#39ff6a", 3.4, .15, .5, begin=".6s"),
        blink(118, 100, "#ff4fb0", 2.6),
        blink(205, 22, "#ffffff", 3.3),
        blink(260, 36, "#9fe8ff", 2.9, ".4s"),
        blink(95, 152, "#ffa63a", 2.0),
        blink(120, 152, "#ff4fb0", 2.0, ".5s"),
        blink(140, 152, "#37e6ff", 2.0, "1s"),
    ])

    # drone (bob) + beam
    d = scene_mod.SPRITES["drone"]
    dx, dy = d["x"] * 2, d["y"] * 2
    bx = dx + d["w"]
    beam = (
        f'<polygon points="{r(bx-14)},{r(dy+d["h"]*2-2)} {r(bx+14)},{r(dy+d["h"]*2-2)} '
        f'{r(bx+34)},138 {r(bx-34)},138" fill="url(#beam)" opacity=".5">'
        f'{anim("opacity", ".3;.6;.3", 3, calc="spline", keytimes="0;.5;1", splines=EASE+";"+EASE)}</polygon>'
    )
    drone = (
        f'<g>{tanim("translate", "0 0;0 -4;0 0;3 -2;0 0", 6, calc="spline", keytimes="0;.25;.5;.75;1", splines=";".join([EASE]*4))}'
        f'{beam}{use("drone", dx, dy)}'
        f'<rect x="{r(dx+2)}" y="{r(dy+2)}" width="{r(d["w"]*2-4)}" height="3" fill="#bfe9ff" opacity="0">'
        f'<animate attributeName="opacity" values="0;.45;0" keyTimes="0;.5;1" dur="0.18s" repeatCount="indefinite" calcMode="discrete"/></rect></g>'
    )

    # flying car (starts at its reference position, then loops across the sky)
    c = scene_mod.SPRITES["car"]
    cx0 = c["x"] * 2
    cy0 = 2
    span = 960 + 160
    f0 = (cx0 + 80) / span
    c1 = round(1 - f0, 3)
    car = (
        f'<g>{tanim("translate", f"0 0;{span - cx0 - 80} 0;{span - cx0 - 80} 0;{-cx0 - 80} 0;0 0", 26, keytimes=f"0;{c1:.3f};{c1+.001:.3f};{c1+.002:.3f};1")}'
        f'{use("car", cx0, cy0)}</g>'
    )

    # developer typing: palm stays, fingers tap in irregular bursts
    ha, hb = scene_mod.SPRITES["hand_a"], scene_mod.SPRITES["hand_b"]
    typing = (
        f'<g shape-rendering="crispEdges">'
        f'<g>{use("hand_a", ha["x"]*2, ha["y"]*2)}</g>'
        f'<g><animateTransform attributeName="transform" type="translate" '
        f'values="0 0;0 -2;0 0;0 -2;0 0;0 -2;0 0;0 0" '
        f'keyTimes="0;.12;.24;.36;.5;.62;.74;.86" calcMode="discrete" dur="1.9s" repeatCount="indefinite"/>'
        f'{use("hand_b", hb["x"]*2, hb["y"]*2)}</g></g>'
    )

    # crane cargo: swings and lifts; cable stays locked between jib and hook
    px, py = 1765 * F, 108 * F
    cg = scene_mod.SPRITES["cargo"]
    cy_top = 88
    L = cy_top - py
    crane = (
        f'<g>{tanim("rotate", f"-3 {r(px)} {r(py)};3 {r(px)} {r(py)};-3 {r(px)} {r(py)}", 7, calc="spline", keytimes="0;.5;1", splines=EASE+";"+EASE)}'
        f'<rect x="{r(px-.8)}" y="{r(py)}" width="1.6" height="{r(L)}" fill="#8a7a9a">'
        f'{anim("height", f"{r(L)};{r(L-16)};{r(L)}", 9, calc="spline", keytimes="0;.5;1", splines=EASE+";"+EASE)}</rect>'
        f'<g>{tanim("translate", "0 0;0 -16;0 0", 9, calc="spline", keytimes="0;.5;1", splines=EASE+";"+EASE)}'
        f'<ellipse cx="{r(px)}" cy="{r(cy_top+22)}" rx="15" ry="11" fill="#39ff6a" filter="url(#blur5)" opacity=".22"/>'
        f'{use("cargo", px - cg["w"], cy_top)}</g></g>'
    )

    crew_defs, workers, crew_overlay, _crew_tls, deco_env = render_workers(weeks)

    bb = f'<g id="deco-billboard" opacity="1">{deco_env["bb"]}{bb_inner}</g>'
    lights = (
        f'<g id="deco-lights-city" opacity="1">{deco_env["city"]}{city_lights}</g>'
        f'<g id="deco-lights-panel" opacity="1">{deco_env["local"]}{right_lights}</g>'
    )

    # atmosphere: drifting mist, floating motes, ground shimmer, dev "code sparks"
    mist = "".join(
        f'<rect x="-320" y="{y}" width="640" height="{h}" fill="url(#mist)" opacity="{o}">'
        f'{tanim("translate", f"0 0;{dxm} 0;0 0", dur, calc="spline", keytimes="0;.5;1", splines=EASE+";"+EASE)}</rect>'
        for y, h, o, dxm, dur in ((276, 40, .5, 640, 48), (112, 36, .3, 560, 64), (292, 28, .4, 520, 40))
    )
    motes = []
    for _ in range(18):
        x = rng.uniform(20, 940)
        y = rng.uniform(280, 308)
        col = rng.choice(["#37e6ff", "#ff4fb0", "#39ff6a", "#b58cff"])
        dur = rng.uniform(7, 14)
        rise = rng.uniform(8, min(24, y - 268))
        motes.append(
            f'<rect x="{r(x)}" y="{r(y)}" width="2" height="2" fill="{col}" opacity="0">'
            f'<animate attributeName="opacity" values="0;.8;0" dur="{dur:.1f}s" begin="{rng.uniform(0, 8):.1f}s" repeatCount="indefinite"/>'
            f'<animate attributeName="y" values="{r(y)};{r(y-rise)}" dur="{dur:.1f}s" begin="0s" repeatCount="indefinite"/></rect>'
        )
    sparks = []
    for i in range(7):
        x = 1085 * F + i * 6
        col = rng.choice(["#37e6ff", "#c9a7ff", "#39ff6a"])
        sparks.append(
            f'<rect x="{r(x)}" y="{r(232*F)}" width="2" height="2" fill="{col}" opacity="0">'
            f'<animate attributeName="opacity" values="0;.9;0" dur="2.6s" begin="{i*.37:.2f}s" repeatCount="indefinite"/>'
            f'<animate attributeName="y" values="{r(232*F)};{r(232*F-26)}" dur="2.6s" begin="{i*.37:.2f}s" repeatCount="indefinite"/></rect>'
        )
    shimmer = "".join(
        f'<rect x="{x}" y="{GROUND+8}" width="30" height="1" fill="#b58cff" opacity="0">'
        f'<animate attributeName="opacity" values="0;.35;0" dur="{d}s" begin="{b}s" repeatCount="indefinite"/></rect>'
        for x, d, b in ((90, 4, 0), (340, 5, 1.2), (560, 3.6, .5), (760, 4.4, 2), (880, 5, 3))
    )

    grid = build_grid(weeks)

    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" viewBox="0 0 {VW} {VH}" width="{VW}" height="{VH}" preserveAspectRatio="xMidYMid meet" role="img" aria-label="Animated cyberpunk city built around my GitHub contribution graph">
<defs>
<filter id="blur2" x="-200%" y="-200%" width="500%" height="500%"><feGaussianBlur stdDeviation="2"/></filter>
<filter id="blur3" x="-20%" y="-20%" width="140%" height="140%"><feGaussianBlur stdDeviation="3"/></filter>
<filter id="blur5" x="-100%" y="-100%" width="300%" height="300%"><feGaussianBlur stdDeviation="5"/></filter>
<filter id="blur8" x="-100%" y="-100%" width="300%" height="300%"><feGaussianBlur stdDeviation="8"/></filter>
<filter id="glow3" filterUnits="userSpaceOnUse" x="170" y="140" width="665" height="145"><feGaussianBlur stdDeviation="2.2"/></filter>
<filter id="glow4" filterUnits="userSpaceOnUse" x="170" y="140" width="665" height="145"><feGaussianBlur stdDeviation="3.2"/></filter>
<linearGradient id="beam" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#c77dff" stop-opacity=".7"/><stop offset="1" stop-color="#c77dff" stop-opacity="0"/></linearGradient>
<linearGradient id="mist" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#9d6bff" stop-opacity="0"/><stop offset=".5" stop-color="#b58cff" stop-opacity=".16"/><stop offset="1" stop-color="#9d6bff" stop-opacity="0"/></linearGradient>
<clipPath id="bbclip"><rect x="{r(172*F)}" y="{r(100*F)}" width="{r(224*F)}" height="{r(200*F)}"/></clipPath>
<clipPath id="ledgeclip"><rect x="590" y="60" width="260" height="{f(LEDGE + 0.8 - 60)}"/></clipPath>
{scene_sprite_defs(scene_mod)}
{crew_defs}
</defs>
<g shape-rendering="crispEdges"><g transform="scale(2)">{bg}{"".join(stars)}{"".join(wins)}</g></g>
<g shape-rendering="crispEdges">{"".join(clouds)}</g>
{moon}{bb}
<g shape-rendering="crispEdges">{drone}{car}</g>
{typing}
{crane}
<g shape-rendering="crispEdges">{workers}</g>
{grid}
{crew_overlay}
<g shape-rendering="crispEdges">{"".join(sparks)}</g>
{lights}
{mist}
<g shape-rendering="crispEdges">{"".join(motes)}{shimmer}</g>
</svg>"""
    return svg


def main():
    try:
        scene_mod = load_scene_module()
        weeks = fetch_contribution_weeks(USERNAME, GH_PAT)
        if not weeks:
            raise RuntimeError("No contribution weeks returned by the API.")
        svg = build_svg(weeks, scene_mod=scene_mod)
        tmp = OUTPUT_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write(svg)
        os.replace(tmp, OUTPUT_FILE)
        lit = sum(1 for w in weeks for lv in w.values() if lv > 0)
        print(f"OK: wrote {OUTPUT_FILE} - {len(weeks)} weeks, {lit} active days, user '{USERNAME}', {len(svg)//1024} KB.")
    except Exception as exc:  # noqa: BLE001
        print(f"FAILED: could not generate {OUTPUT_FILE} - {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
