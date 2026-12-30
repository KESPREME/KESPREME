#!/usr/bin/env python3
"""Generate the KESPREME GitHub profile README assets from public GitHub data.

Outputs (assets/):
  header-{dark,light}.svg          terminal header: halftone portrait of the avatar + neofetch panel
  tier-title-{dark,light}.svg      "my project tier list" heading strip
  tier-<project>-{dark,light}.svg  one clickable row per project
  contrib-{dark,light}.svg         calendar + isometric weekly equalizer (animated)
  stack-{dark,light}.svg           language breakdown bar + stack chips
  link-<name>-{dark,light}.svg     one clickable badge per link
  stats.json                       numbers used, with fetch time

Public data sources:
  https://api.github.com/users/KESPREME
  https://api.github.com/users/KESPREME/repos  + each repo's languages
  https://github.com/users/KESPREME/contributions   (public contributions only)
  https://github.com/KESPREME.png                  (avatar)

api.github.com calls send GITHUB_TOKEN / GH_TOKEN when set (needed in GitHub Actions
to avoid the unauthenticated rate limit). Stats stay limited to public data.

Usage: python3 generate.py [--offline]   (--offline reuses data/ from the last fetch)
"""
import datetime as dt
import html
import json
import math
import os
import re
import sys
import urllib.request

import numpy as np
from PIL import Image, ImageEnhance, ImageFilter, ImageOps

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
ASSETS = os.path.join(HERE, "assets")
USER = "KESPREME"
UA = {"User-Agent": "kespreme-readme-generator"}
MONO = "ui-monospace, SFMono-Regular, SF Mono, Menlo, Consolas, Liberation Mono, monospace"
SANS = "-apple-system, BlinkMacSystemFont, Segoe UI, Noto Sans, Helvetica, Arial, sans-serif"
W = 880

THEMES = {
    "dark": dict(
        bg="#0d1117", panel="#0d1117", bar="#161b22", card="#11161d", border="#30363d",
        text="#e6edf3", muted="#8b949e", faint="#6e7681",
        accent="#a371f7", accent2="#d2a8ff",
        dots=[(0.0, "#6e4bb8"), (0.45, "#a371f7"), (0.75, "#d2b8ff")],
        levels=["#161b22", "#3b2a63", "#5a3d99", "#8957e5", "#d2a8ff"],
        iso_top="#d2a8ff", iso_left="#8957e5", iso_right="#5a3d99",
        grid="#21262d", chip="#161b22",
        tier={"S": ("#ff7b72", "#3d1418"), "A": ("#f2a33a", "#3a2608"), "B": ("#e3c341", "#332b06"), "-": ("#8b949e", "#21262d")},
        lang=["#a371f7", "#58a6ff", "#3fb950", "#f2a33a", "#8b949e"],
    ),
    "light": dict(
        bg="#ffffff", panel="#ffffff", bar="#f6f8fa", card="#fbfcfd", border="#d0d7de",
        text="#1f2328", muted="#59636e", faint="#6e7781",
        accent="#8250df", accent2="#6639ba",
        dots=[(0.0, "#a78bda"), (0.30, "#7c3aed"), (0.55, "#5b21b6"), (0.78, "#2e1065")],
        levels=["#eff1f3", "#e3d6fb", "#c3a6f5", "#945eef", "#5a2fb0"],
        iso_top="#b392f0", iso_left="#8250df", iso_right="#5a32a3",
        grid="#e6e8eb", chip="#f6f8fa",
        tier={"S": ("#cf222e", "#ffebe9"), "A": ("#bc4c00", "#fff1e5"), "B": ("#9a6700", "#fff8c5"), "-": ("#59636e", "#f6f8fa")},
        lang=["#8250df", "#0969da", "#1a7f37", "#bc4c00", "#8c959f"],
    ),
}


def request_headers(url):
    headers = dict(UA)
    if url.startswith("https://api.github.com/"):
        token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
        if token:
            headers["Authorization"] = f"Bearer {token}"
            headers["Accept"] = "application/vnd.github+json"
            headers["X-GitHub-Api-Version"] = "2022-11-28"
    return headers


def fetch(url, path):
    req = urllib.request.Request(url, headers=request_headers(url))
    with urllib.request.urlopen(req, timeout=30) as r:
        b = r.read()
    with open(path, "wb") as f:
        f.write(b)
    return b


def load_data(offline=False):
    os.makedirs(DATA, exist_ok=True)
    up, rp, lp, cp, ap = (os.path.join(DATA, n) for n in ("user.json", "repos.json", "languages.json", "contrib.html", "avatar.png"))
    if not offline:
        fetch(f"https://api.github.com/users/{USER}", up)
        fetch(f"https://api.github.com/users/{USER}/repos?per_page=100&type=owner", rp)
        repos = json.load(open(rp))
        langs = {}
        for r in repos:
            if r["fork"]:
                continue
            req = urllib.request.Request(r["languages_url"], headers=request_headers(r["languages_url"]))
            with urllib.request.urlopen(req, timeout=30) as f:
                langs[r["name"]] = json.load(f)
        json.dump(langs, open(lp, "w"), indent=1)
        fetch(f"https://github.com/users/{USER}/contributions", cp)
        fetch(f"https://github.com/{USER}.png", ap)
    user = json.load(open(up))
    langs = json.load(open(lp))
    h = open(cp, encoding="utf-8").read()
    cells = re.findall(r'data-date="(\d{4}-\d\d-\d\d)" id="(contribution-day-component-\d+-\d+)" data-level="(\d)"', h)
    tips = dict(re.findall(r'for="(contribution-day-component-\d+-\d+)"[^>]*>([^<]*)</tool-tip>', h))
    days = []
    for date, cid, level in cells:
        m = re.match(r"(\d+|No) contributions?", tips.get(cid, ""))
        if not m:
            raise SystemExit(f"could not read tooltip for {cid}")
        days.append(dict(date=date, level=int(level), count=0 if m.group(1) == "No" else int(m.group(1))))
    days.sort(key=lambda d: d["date"])
    return user, langs, days, ap


def language_share(langs, top=4):
    tot = {}
    for repo in langs.values():
        for k, v in repo.items():
            tot[k] = tot.get(k, 0) + v
    s = sum(tot.values()) or 1
    items = sorted(tot.items(), key=lambda x: -x[1])
    out = [(k, v / s) for k, v in items[:top]]
    rest = sum(v for _, v in items[top:]) / s
    if rest > 0:
        out.append(("other", rest))
    return out


def longest_streak(days):
    best = cur = 0
    for d in days:
        cur = cur + 1 if d["count"] > 0 else 0
        best = max(best, cur)
    return best


def esc(s):
    return html.escape(str(s), quote=True)


def svg_open(w, h, title, desc):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" '
            f'role="img" aria-labelledby="t d">\n<title id="t">{esc(title)}</title>\n<desc id="d">{esc(desc)}</desc>\n')


def text(x, y, s, size=14, fill="#fff", weight=None, anchor=None, spacing=None, font=MONO, cls=None):
    a = [f'x="{x:.1f}"' if isinstance(x, float) else f'x="{x}"', f'y="{y:.1f}"' if isinstance(y, float) else f'y="{y}"',
         f'font-family="{font}"', f'font-size="{size}"', f'fill="{fill}"']
    if weight: a.append(f'font-weight="{weight}"')
    if anchor: a.append(f'text-anchor="{anchor}"')
    if spacing is not None: a.append(f'letter-spacing="{spacing}"')
    if cls: a.append(f'class="{cls}"')
    return f'<text {" ".join(a)} xml:space="preserve">{esc(s)}</text>'


# ------------------------------------------------------------------ portrait
PORTRAIT_CROP = (0, 0, 380, 380)


def halftone(avatar_path, n=132):
    """Crop to the subject, boost contrast, return list of (x, y, radius_fraction, brightness) on an n-wide grid."""
    im = Image.open(avatar_path).convert("L").crop(PORTRAIT_CROP)
    g = ImageOps.autocontrast(im, cutoff=1)
    g = ImageEnhance.Contrast(g).enhance(1.25)
    g = g.filter(ImageFilter.UnsharpMask(radius=3, percent=120, threshold=2))
    rows = int(round(n * g.height / g.width))
    g = g.resize((n, rows), Image.LANCZOS)
    a = np.asarray(g).astype(float) / 255.0
    dots = []
    for y in range(rows):
        for x in range(n):
            v = a[y, x]
            rr = 0.56 * math.sqrt(max(v - 0.06, 0) / 0.94)
            if rr * n > 0.0 and rr > 0.08:
                dots.append((x, y, rr, v))
    return dots, n, rows


def dot_color(t, v):
    col = t["dots"][0][1]
    for thr, c in t["dots"]:
        if v >= thr:
            col = c
    return col


# ------------------------------------------------------------------ header
def header_svg(theme, stats, portrait):
    t = THEMES[theme]
    dots, n, rows = portrait
    H = 456
    p = [svg_open(W, H, "Nipun Gupta, GitHub profile header",
                  "Terminal-style header with a halftone rendering of the GitHub avatar and public GitHub stats.")]
    p.append("""<style>
    .cur { animation: blink 1.1s steps(1) infinite; }
    @keyframes blink { 0%, 55% { opacity: 1 } 56%, 100% { opacity: 0 } }
    .shim { animation: shim 6s ease-in-out infinite; }
    @keyframes shim { 0%, 100% { opacity: 1 } 50% { opacity: .82 } }
    @media (prefers-reduced-motion: reduce) { .cur, .shim { animation: none } }
    </style>""")
    # window
    p.append(f'<rect x="0.5" y="0.5" width="{W-1}" height="{H-1}" rx="12" fill="{t["panel"]}" stroke="{t["border"]}"/>')
    p.append(f'<path d="M0.5 12.5 a12 12 0 0 1 12 -12 h{W-25} a12 12 0 0 1 12 12 v22.5 h-{W-1} z" fill="{t["bar"]}"/>')
    p.append(f'<line x1="0.5" y1="35" x2="{W-0.5}" y2="35" stroke="{t["border"]}"/>')
    for cx, col in ((22, "#ff5f57"), (42, "#febc2e"), (62, "#28c840")):
        p.append(f'<circle cx="{cx}" cy="17.5" r="5.5" fill="{col}"/>')
    p.append(text(W / 2, 22, "nipun@kespreme: ~", 12.5, t["muted"], anchor="middle"))

    # portrait
    px, py, pw, ph = 24, 58, 318, H - 58 - 24
    p.append(f'<defs><clipPath id="pc"><rect x="{px}" y="{py}" width="{pw}" height="{ph}" rx="8"/></clipPath>'
             f'<linearGradient id="pg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{t["accent"]}" stop-opacity=".10"/>'
             f'<stop offset="1" stop-color="{t["accent"]}" stop-opacity="0"/></linearGradient></defs>')
    p.append(f'<g clip-path="url(#pc)"><rect x="{px}" y="{py}" width="{pw}" height="{ph}" fill="{t["bg"]}"/>'
             f'<rect x="{px}" y="{py}" width="{pw}" height="{ph}" fill="url(#pg)"/>')
    cell = min((pw - 12) / n, (ph - 12) / rows)
    ox = px + (pw - n * cell) / 2
    oy = py + (ph - rows * cell) / 2
    groups = {}
    light = theme == "light"
    for x, y, rr, v in dots:
        # light theme: ink follows darkness, so dark areas get large dark dots on the pale panel
        vv = v
        if light:
            # same dot sizes as dark; ink gets darker as the source gets brighter
            vv = min(1.0, max(0.0, (v - 0.12) / 0.80)) ** 0.8
            r2 = min(0.74, rr * 1.45)
        else:
            r2 = rr
        if r2 <= 0.08:
            continue
        groups.setdefault(dot_color(t, vv), []).append(
            f'<circle cx="{ox + (x + .5) * cell:.1f}" cy="{oy + (y + .5) * cell:.1f}" r="{r2 * cell:.2f}"/>')
    p.append('<g class="shim">')
    for col, cs in groups.items():
        p.append(f'<g fill="{col}">' + "".join(cs) + "</g>")
    p.append("</g></g>")
    p.append(f'<rect x="{px}.5" y="{py}.5" width="{pw-1}" height="{ph-1}" rx="8" fill="none" stroke="{t["border"]}"/>')

    # neofetch panel
    x0 = 378
    xr = W - 30
    y = 92
    p.append(text(x0, y, "nipun", 24, t["accent2"], weight="700"))
    p.append(text(x0 + 24 * 0.602 * 5, y, "@kespreme", 24, t["muted"], weight="700"))
    p.append(text(x0, y + 28, "Nipun Gupta", 15, t["text"], font=SANS, weight="600"))
    p.append(f'<line x1="{x0}" y1="{y+44}" x2="{xr}" y2="{y+44}" stroke="{t["border"]}"/>')

    rows_ = [
        ("study", "B.Tech AI, SRM IST '27"),
        ("product", "Currents (closed source)"),
        ("open source", "Mine Music"),
        ("community", "Zulip"),
        None,
        ("public repos", str(stats["public_repos"])),
        ("contributions", f'{stats["contributions"]} in the last year'),
        ("active days", f'{stats["active_days"]}'),
        ("longest streak", f'{stats["longest_streak"]} days'),
        None,
        ("site", "nipungupta.me"),
    ]
    lx = x0 + 150  # label column wide enough for "contributions" / "longest streak"
    yy = y + 74
    for row in rows_:
        if row is None:
            yy += 12
            continue
        k, v = row
        p.append(text(x0, yy, k, 14.5, t["accent"], weight="600"))
        p.append(text(lx, yy, v, 14.5, t["text"]))
        yy += 25
    yy += 10
    p.append(text(x0, yy, "$", 14.5, t["accent"], weight="700"))
    p.append(text(x0 + 18, yy, "cat README.md", 14.5, t["muted"]))
    p.append(f'<rect class="cur" x="{x0 + 18 + 13 * 8.75:.1f}" y="{yy-13}" width="8.5" height="17" fill="{t["text"]}"/>')
    bottom_gap = H - yy
    if bottom_gap < 22:
        print(f"warning: prompt bottom gap {bottom_gap}", file=sys.stderr)
    p.append("</svg>\n")
    return "\n".join(p)


# ------------------------------------------------------------------ tier list
PROJECTS = [
    # slug, tier, name, description, link label, href
    ("currents", "S", "Currents", "Browser GPU shader studio for photos and video, 96 real-time effects", "currentslab.app", "https://currentslab.app"),
    ("minemusic", "A", "Mine Music", "Open-source Flutter music streaming app for Android", "github.com/KESPREME/MineMusic", "https://github.com/KESPREME/MineMusic"),
    ("lineageguard", "A", "LineageGuard", "Research on predicting tuberculosis drug resistance from variant data", "github.com/KESPREME/lineageguard", "https://github.com/KESPREME/lineageguard"),
    ("alertfront", "B", "AlertFront", "Community hazard reporting map, 8th place of 200+ teams", None, None),
    ("quantdesk", "-", "Quant trading desk", "Paper-trading research desk", "", None),
]


def tier_title_svg(theme):
    t = THEMES[theme]
    Hh = 44
    p = [svg_open(W, Hh, "my project tier list", "Section heading.")]
    p.append(text(2, 29, "my project tier list", 20, t["text"], weight="700"))
    p.append(f'<line x1="232" y1="23" x2="{W}" y2="23" stroke="{t["border"]}"/>')
    # small tier chips at the right end as decoration
    x = W - 3 * 26
    for k in ("S", "A", "B"):
        fg, bg = t["tier"][k]
        p.append(f'<rect x="{x}" y="10" width="22" height="22" rx="5" fill="{bg}" stroke="{fg}" stroke-opacity=".6"/>')
        p.append(text(x + 11, 26, k, 12, fg, weight="700", anchor="middle"))
        x += 26
    p.append("</svg>\n")
    return "\n".join(p)


def tier_row_svg(theme, proj, first_of_tier):
    t = THEMES[theme]
    slug, tier, name, desc, link, href = proj
    Hh = 84
    gap = 8  # transparent gap under each row
    p = [svg_open(W, Hh, f"{name}: {desc}", f"Tier {tier if tier != '-' else 'unranked'} project.")]
    bh = Hh - gap
    lw = 92
    fg, bg = t["tier"][tier]
    p.append(f'<rect x="0.5" y="0.5" width="{W-1}" height="{bh-1}" rx="10" fill="{t["card"]}" stroke="{t["border"]}"/>')
    # tier block
    p.append(f'<defs><clipPath id="rc"><rect x="0.5" y="0.5" width="{W-1}" height="{bh-1}" rx="10"/></clipPath></defs>')
    p.append(f'<g clip-path="url(#rc)"><rect x="0" y="0" width="{lw}" height="{bh}" fill="{bg}"/>'
             f'<rect x="0" y="0" width="5" height="{bh}" fill="{fg}"/></g>')
    p.append(f'<line x1="{lw}" y1="0" x2="{lw}" y2="{bh}" stroke="{t["border"]}"/>')
    label = tier if tier != "-" else "·"
    if first_of_tier or tier == "-":
        p.append(text(lw / 2 + 2, bh / 2 + 13, label, 36, fg, weight="800", anchor="middle", font=SANS))
    tx = lw + 24
    p.append(text(tx, bh / 2 - 5, name, 18, t["text"], weight="700", font=SANS))
    p.append(text(tx, bh / 2 + 18, desc, 13, t["muted"]))
    if link:
        col = t["accent2"] if href else t["faint"]
        p.append(text(W - 24, bh / 2 - 4, link, 12.5, col, anchor="end"))
    p.append("</svg>\n")
    return "\n".join(p)


# ------------------------------------------------------------------ contributions
def contrib_svg(theme, days, stats):
    t = THEMES[theme]
    H = 470
    p = [svg_open(W, H, f'{stats["contributions"]} contributions in the last year',
                  "Contribution calendar for the last year above weekly totals drawn as animated isometric bars.")]
    p.append("""<style>
    .bar { animation: bob 3.2s ease-in-out infinite; }
    @keyframes bob { 0%, 100% { transform: translateY(0) } 50% { transform: translateY(var(--a, -4px)) } }
    .ph { animation: sweep 9s linear infinite; }
    @keyframes sweep { 0% { transform: translateX(0); opacity: 0 } 5% { opacity: .85 } 95% { opacity: .85 } 100% { transform: translateX(var(--span)); opacity: 0 } }
    @media (prefers-reduced-motion: reduce) { .bar, .ph { animation: none } .ph { opacity: 0 } }
    </style>""")
    p.append(f'<rect x="0.5" y="0.5" width="{W-1}" height="{H-1}" rx="12" fill="{t["panel"]}" stroke="{t["border"]}"/>')
    # heading row inside the card
    p.append(text(26, 36, f'{stats["contributions"]}', 22, t["text"], weight="700", font=SANS))
    p.append(text(26 + len(str(stats["contributions"])) * 13 + 8, 36, "contributions in the last year", 14, t["muted"], font=SANS))
    p.append(text(W - 26, 36, f'{days[0]["date"]}  to  {days[-1]["date"]}', 12, t["faint"], anchor="end"))
    p.append(f'<line x1="0.5" y1="54" x2="{W-0.5}" y2="54" stroke="{t["border"]}"/>')

    # calendar
    left = 64
    cell, gap = 11.5, 3.2
    step = cell + gap
    start = dt.date.fromisoformat(days[0]["date"])
    weeks = (dt.date.fromisoformat(days[-1]["date"]) - start).days // 7 + 1
    top = 84
    last_month, last_x = None, -100
    for wk in range(weeks):
        d = start + dt.timedelta(days=7 * wk)
        if d.month != last_month:
            x = left + wk * step
            if (d.month != start.month or wk == 0) and x - last_x >= 30 and wk < weeks - 1:
                p.append(text(x, top - 8, d.strftime("%b"), 11, t["muted"]))
                last_x = x
            last_month = d.month
    for r, lab in ((1, "Mon"), (3, "Wed"), (5, "Fri")):
        p.append(text(left - 10, top + r * step + cell - 1.5, lab, 10.5, t["faint"], anchor="end"))
    for d in days:
        date = dt.date.fromisoformat(d["date"])
        wk = (date - start).days // 7
        r = (date.weekday() + 1) % 7
        lvl = d["level"]
        stroke = f' stroke="{t["border"]}" stroke-width="0.6"' if lvl == 0 else ""
        p.append(f'<rect x="{left + wk * step:.1f}" y="{top + r * step:.1f}" width="{cell}" height="{cell}" rx="2.2" fill="{t["levels"][lvl]}"{stroke}><title>{d["count"]} on {d["date"]}</title></rect>')
    cal_bottom = top + 7 * step - gap

    # isometric weekly bars
    wt = [0] * weeks
    for d in days:
        date = dt.date.fromisoformat(d["date"])
        wt[(date - start).days // 7] += d["count"]
    mx = max(wt) or 1
    sep = cal_bottom + 18
    p.append(f'<line x1="26" y1="{sep:.1f}" x2="{W-26}" y2="{sep:.1f}" stroke="{t["grid"]}"/>')
    p.append(text(26, sep + 22, "weekly totals", 12, t["faint"]))

    bw = 9.5           # bar width along x
    dx, dy = 7.0, 4.0  # depth offset (isometric)
    pitch = (W - 2 * 40 - dx) / weeks
    x_start = 40 + (pitch - bw) / 2
    base = H - 62      # baseline (front-bottom edge)
    max_h = 118
    floor_y = base + dy  # back edge of floor
    # floor plate
    fl = x_start - 8
    fr = x_start + weeks * pitch + 4
    p.append(f'<polygon points="{fl:.1f},{base:.1f} {fr:.1f},{base:.1f} {fr+dx:.1f},{base-dy:.1f} {fl+dx:.1f},{base-dy:.1f}" fill="{t["bar"]}" stroke="{t["border"]}" stroke-width="0.6"/>')
    for wk, v in enumerate(wt):
        x = x_start + wk * pitch
        wdate = (start + dt.timedelta(days=7 * wk)).isoformat()
        if v == 0:
            p.append(f'<polygon points="{x:.1f},{base:.1f} {x+bw:.1f},{base:.1f} {x+bw+dx:.1f},{base-dy:.1f} {x+dx:.1f},{base-dy:.1f}" fill="{t["levels"][1]}" opacity=".55"/>')
            continue
        hgt = max(7, max_h * math.sqrt(v / mx))
        yb = base
        yt = base - hgt
        frac = v / mx
        if frac > 0.66:
            top_c, left_c, right_c = t["iso_top"], t["iso_left"], t["iso_right"]
        elif frac > 0.33:
            top_c, left_c, right_c = t["iso_top"], t["iso_left"], t["iso_right"]
        else:
            top_c, left_c, right_c = t["levels"][3], t["levels"][2], t["levels"][1]
        amp = -(2.5 + 3.0 * frac)
        dur = 2.6 + (wk % 4) * 0.35
        delay = -((wk * 0.41) % dur)
        front = f'{x:.1f},{yt:.1f} {x+bw:.1f},{yt:.1f} {x+bw:.1f},{yb:.1f} {x:.1f},{yb:.1f}'
        side = f'{x+bw:.1f},{yt:.1f} {x+bw+dx:.1f},{yt-dy:.1f} {x+bw+dx:.1f},{yb-dy:.1f} {x+bw:.1f},{yb:.1f}'
        topf = f'{x:.1f},{yt:.1f} {x+dx:.1f},{yt-dy:.1f} {x+bw+dx:.1f},{yt-dy:.1f} {x+bw:.1f},{yt:.1f}'
        p.append(f'<g class="bar" style="--a:{amp:.1f}px;animation-duration:{dur:.2f}s;animation-delay:{delay:.2f}s">'
                 f'<polygon points="{front}" fill="{left_c}"/><polygon points="{side}" fill="{right_c}"/><polygon points="{topf}" fill="{top_c}"/>'
                 f'<title>week of {wdate}: {v}</title></g>')
    span = weeks * pitch
    p.append(f'<g class="ph" style="--span:{span:.1f}px"><line x1="{x_start-3:.1f}" y1="{base-max_h-14:.1f}" x2="{x_start-3+dx:.1f}" y2="{base-max_h-14-dy:.1f}" stroke="{t["accent2"]}" stroke-width="1.4"/>'
             f'<line x1="{x_start-3:.1f}" y1="{base-max_h-14:.1f}" x2="{x_start-3:.1f}" y2="{base+4:.1f}" stroke="{t["accent2"]}" stroke-width="1.4"/></g>')

    # footer
    fy = H - 20
    foot = f'{stats["active_days"]} active days    ·    longest streak {stats["longest_streak"]} days    ·    busiest day {stats["busiest_day_count"]}'
    p.append(text(26, fy, foot, 11.5, t["muted"]))
    lx = W - 26 - 5 * 14 - 64
    p.append(text(lx, fy, "less", 11, t["faint"]))
    for i in range(5):
        stroke = f' stroke="{t["border"]}" stroke-width="0.6"' if i == 0 else ""
        p.append(f'<rect x="{lx + 30 + i*14}" y="{fy-10}" width="10" height="10" rx="2" fill="{t["levels"][i]}"{stroke}/>')
    p.append(text(lx + 30 + 5 * 14 + 4, fy, "more", 11, t["faint"]))
    p.append("</svg>\n")
    return "\n".join(p)


# ------------------------------------------------------------------ stack
STACK = [
    ("languages", ["Python", "Dart", "TypeScript", "JavaScript"]),
    ("building with", ["Flutter", "React", "WebGPU / WGSL", "WebGL2 / GLSL"]),
    ("tools", ["Git", "Linux (WSL)", "Docker"]),
]


def stack_svg(theme, share):
    t = THEMES[theme]
    H = 250
    p = [svg_open(W, H, "Stack and languages", "Share of code by language across public repositories, and the stack.")]
    p.append(f'<rect x="0.5" y="0.5" width="{W-1}" height="{H-1}" rx="12" fill="{t["panel"]}" stroke="{t["border"]}"/>')
    p.append(text(26, 36, "code by language", 13, t["accent"], weight="600"))
    p.append(text(W - 26, 36, "by bytes in public repositories, forks excluded", 11.5, t["faint"], anchor="end"))
    # stacked bar
    bx, by, bw, bh = 26, 50, W - 52, 14
    p.append(f'<defs><clipPath id="lb"><rect x="{bx}" y="{by}" width="{bw}" height="{bh}" rx="7"/></clipPath></defs>')
    x = bx
    for i, (name, frac) in enumerate(share):
        w = bw * frac
        p.append(f'<rect clip-path="url(#lb)" x="{x:.1f}" y="{by}" width="{w:.1f}" height="{bh}" fill="{t["lang"][i % len(t["lang"])]}"/>')
        x += w
    # legend
    x = 26
    ly = 88
    for i, (name, frac) in enumerate(share):
        p.append(f'<circle cx="{x+5}" cy="{ly-4}" r="5" fill="{t["lang"][i % len(t["lang"])]}"/>')
        lab = f"{name} {frac*100:.1f}%"
        p.append(text(x + 16, ly, lab, 12.5, t["text"]))
        x += 16 + len(lab) * 7.6 + 26
    p.append(f'<line x1="26" y1="108" x2="{W-26}" y2="108" stroke="{t["grid"]}"/>')
    for i, (label, items) in enumerate(STACK):
        y = 140 + i * 38
        p.append(text(26, y + 5, label, 13, t["accent"], weight="600"))
        x = 160
        for it in items:
            w = len(it) * 7.6 + 26
            p.append(f'<rect x="{x:.1f}" y="{y-14}" width="{w:.1f}" height="28" rx="8" fill="{t["chip"]}" stroke="{t["border"]}"/>')
            p.append(f'<rect x="{x+9:.1f}" y="{y-3}" width="6" height="6" rx="1.5" fill="{t["accent"]}" opacity=".85"/>')
            p.append(text(x + 21, y + 4.5, it, 13, t["text"]))
            x += w + 10
    p.append("</svg>\n")
    return "\n".join(p)


# ------------------------------------------------------------------ links
LINKS = [
    ("portfolio", "nipungupta.me", "https://nipungupta.me", "globe"),
    ("currents", "currentslab.app", "https://currentslab.app", "spark"),
    ("linkedin", "LinkedIn", "https://www.linkedin.com/in/nipun-gupta-198b90175/", "in"),
    ("x", "@nipungupta4555", "https://x.com/nipungupta4555", "x"),
]
BADGE_W, BADGE_H = 196, 62


def icon(kind, cx, cy, col):
    if kind == "globe":
        return (f'<g fill="none" stroke="{col}" stroke-width="1.6"><circle cx="{cx}" cy="{cy}" r="9"/>'
                f'<ellipse cx="{cx}" cy="{cy}" rx="4" ry="9"/><line x1="{cx-9}" y1="{cy}" x2="{cx+9}" y2="{cy}"/></g>')
    if kind == "spark":
        return (f'<path d="M{cx} {cy-10} C{cx+1.5} {cy-3} {cx+3} {cy-1.5} {cx+10} {cy} C{cx+3} {cy+1.5} {cx+1.5} {cy+3} {cx} {cy+10} '
                f'C{cx-1.5} {cy+3} {cx-3} {cy+1.5} {cx-10} {cy} C{cx-3} {cy-1.5} {cx-1.5} {cy-3} {cx} {cy-10} Z" fill="{col}"/>')
    if kind == "in":
        return text(cx, cy + 5.5, "in", 15, col, weight="800", anchor="middle", font=SANS)
    return text(cx, cy + 5.5, "X", 15, col, weight="800", anchor="middle", font=SANS)


def link_badge_svg(theme, link):
    t = THEMES[theme]
    slug, label, href, kind = link
    p = [svg_open(BADGE_W, BADGE_H, f"{slug}: {label}", f"Link to {href}")]
    p.append(f'<rect x="0.5" y="0.5" width="{BADGE_W-1}" height="{BADGE_H-1}" rx="12" fill="{t["card"]}" stroke="{t["border"]}"/>')
    p.append(f'<rect x="12" y="14" width="36" height="36" rx="9" fill="{t["chip"]}" stroke="{t["border"]}"/>')
    p.append(icon(kind, 30, 32, t["accent2"]))
    p.append(text(60, 27, slug, 11, t["faint"]))
    p.append(text(60, 46, label, 14, t["text"], weight="600"))
    p.append("</svg>\n")
    return "\n".join(p)


# ------------------------------------------------------------------ README
def picture(name, alt, width="100%"):
    return (f'<picture>\n'
            f'  <source media="(prefers-color-scheme: dark)" srcset="./assets/{name}-dark.svg">\n'
            f'  <source media="(prefers-color-scheme: light)" srcset="./assets/{name}-light.svg">\n'
            f'  <img src="./assets/{name}-dark.svg" alt="{esc(alt)}" width="{width}">\n'
            f'</picture>')


def picture_inline(name, alt, width="100%"):
    # Keep linked badges on one line so GitHub does not underline whitespace inside <a>.
    return (f'<picture>'
            f'<source media="(prefers-color-scheme: dark)" srcset="./assets/{name}-dark.svg">'
            f'<source media="(prefers-color-scheme: light)" srcset="./assets/{name}-light.svg">'
            f'<img src="./assets/{name}-dark.svg" alt="{esc(alt)}" width="{width}">'
            f'</picture>')


def readme():
    b = [picture("header", "Nipun Gupta, GitHub profile header"), "",
         picture("tier-title", "my project tier list"), ""]
    prev = None
    for proj in PROJECTS:
        slug, tier, name, desc, link, href = proj
        pic = picture(f"tier-{slug}", f"{name}: {desc}")
        if href:
            pic = f'<a href="{href}">\n{pic}\n</a>'
        b += [pic, "<br>"]
    b += ["", "### Contributions", "",
          picture("contrib", "Contributions in the last year, calendar and isometric weekly equalizer"), "",
          "<sub>Public contributions only. Refreshed daily by a GitHub Action in this repo.</sub>", "",
          "### Stack", "",
          picture("stack", "Languages and stack"), "",
          "### Links", "",
          '<p align="center">']
    for slug, label, href, kind in LINKS:
        b.append(f'<a href="{href}">{picture_inline(f"link-{slug}", f"{slug}: {label}", width=str(BADGE_W))}</a>')
    b += ["</p>", ""]
    return "\n".join(b)


def main():
    offline = "--offline" in sys.argv
    user, langs, days, avatar = load_data(offline)
    busiest = max(days, key=lambda d: d["count"])
    stats = dict(
        public_repos=user["public_repos"],
        followers=user["followers"],
        contributions=sum(d["count"] for d in days),
        active_days=sum(1 for d in days if d["count"] > 0),
        longest_streak=longest_streak(days),
        busiest_day=busiest["date"],
        busiest_day_count=busiest["count"],
        range=[days[0]["date"], days[-1]["date"]],
        languages={k: round(v * 100, 1) for k, v in language_share(langs)},
        fetched_at=dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        note="Public contributions only; private contributions are not included.",
    )
    os.makedirs(ASSETS, exist_ok=True)
    portrait = halftone(avatar)
    share = language_share(langs)
    for theme in THEMES:
        w = lambda name, s: open(os.path.join(ASSETS, f"{name}-{theme}.svg"), "w").write(s)
        w("header", header_svg(theme, stats, portrait))
        w("tier-title", tier_title_svg(theme))
        prev = None
        for proj in PROJECTS:
            w(f"tier-{proj[0]}", tier_row_svg(theme, proj, True))
            prev = proj[1]
        w("contrib", contrib_svg(theme, days, stats))
        w("stack", stack_svg(theme, share))
        for link in LINKS:
            w(f"link-{link[0]}", link_badge_svg(theme, link))
    json.dump(stats, open(os.path.join(ASSETS, "stats.json"), "w"), indent=2)
    open(os.path.join(HERE, "README.md"), "w").write(readme())
    print(json.dumps(stats))


if __name__ == "__main__":
    main()
