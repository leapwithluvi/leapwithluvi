"""Generate the pixel-art SVG assets for the profile README.

Static assets (hero room, inventory, divider) are always rebuilt.
Dynamic assets (stats, activity, pinned repo cards) use the GitHub GraphQL API
when GITHUB_TOKEN is set, otherwise fall back to offline seed data so the
assets can be previewed locally:

    python .github/scripts/update_profile.py --offline
"""
import glob
import html
import json
import os
import re
import sys
import textwrap
import urllib.request

GRAPHQL_URL = "https://api.github.com/graphql"
USERNAME_DEFAULT = "leapwithluvi"

QUERY_TMPL = """
query($login: String!) {
  user(login: $login) {
%(pins)s
    repositories(first: 100, ownerAffiliations: OWNER, isFork: false, privacy: PUBLIC) {
      nodes { stargazerCount }
    }
    contributionsCollection {
      totalCommitContributions
      totalPullRequestContributions
      contributionCalendar {
        totalContributions
        weeks { contributionDays { contributionCount date } }
      }
    }
  }
}
"""

PINNED_REPOS = ["storycraft-skills", "cipherkit"]

OFFLINE_PINS = [
    {"name": "storycraft-skills", "url": "https://github.com/leapwithluvi/storycraft-skills",
     "description": "Professional AI agent skills for novel writing craft. 23 specialized skills across the full fiction pipeline.",
     "stargazerCount": 5, "primaryLanguage": {"name": "JavaScript"}},
    {"name": "cipherkit", "url": "https://github.com/leapwithluvi/cipherkit",
     "description": "Python CLI tool for CTF cryptography: 26+ ciphers and encodings, auto-detect, brute force.",
     "stargazerCount": 1, "primaryLanguage": {"name": "Python"}},
]

FONT = "ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace"

# ---------------------------------------------------------------- themes
THEMES = {
    True: dict(  # dark: hair brown / skin cream / wall grey
        bg="#140d0c", border="#5a2d28", panel="#1f1412", deep="#0d0807", dim="#2a1a17",
        title="#f1e3d8", text="#c9b3a6", label="#a38a7d", num="#fff6ee", bright="#f1e3d8",
        accent="#f1e3d8", accent2="#a3453d", divider_op=' stroke-opacity="0.7"',
        cells=["#241816", "#4a2a25", "#7a3a33", "#b0524a", "#f1e3d8"],
        a="#f1e3d8", b="#a3453d", c="#5a2d28", w="#fff6ee", k="#140d0c", p="#9a9a9a",
        desk="#3a2320", desk2="#26160f", floor="#0d0807", screen="#0a0605", mug="#f1e3d8",
        tile_letters=["#140d0c", "#fff6ee", "#140d0c"],
    ),
    False: dict(  # light
        bg="#f3ece6", border="#b9a89c", panel="#e7dcd3", deep="#d6c8bd", dim="#d6c8bd",
        title="#5a2d28", text="#5a3f38", label="#7a5a50", num="#2a1512", bright="#2a1512",
        accent="#7a342d", accent2="#a3453d", divider_op="",
        cells=["#e7dcd3", "#d3b8ab", "#b88a7c", "#8a3b34", "#3a1f1c"],
        a="#5a2d28", b="#8a3b34", c="#3a1f1c", w="#ffffff", k="#f3ece6", p="#6e6e6e",
        desk="#c9b3a6", desk2="#a8897a", floor="#e7dcd3", screen="#2a1512", mug="#5a2d28",
        tile_letters=["#ffffff", "#ffffff", "#ffffff"],
    ),
}

# ---------------------------------------------------------------- pixel font 5x7
GLYPHS = {
    "L": ["X....", "X....", "X....", "X....", "X....", "X....", "XXXXX"],
    "U": ["X...X", "X...X", "X...X", "X...X", "X...X", "X...X", ".XXX."],
    "V": ["X...X", "X...X", "X...X", "X...X", "X...X", ".X.X.", "..X.."],
    "I": ["XXXXX", "..X..", "..X..", "..X..", "..X..", "..X..", "XXXXX"],
    "T": ["XXXXX", "..X..", "..X..", "..X..", "..X..", "..X..", "..X.."],
    "S": [".XXXX", "X....", "X....", ".XXX.", "....X", "....X", "XXXX."],
    "J": ["..XXX", "...X.", "...X.", "...X.", "...X.", "X..X.", ".XX.."],
    "P": ["XXXX.", "X...X", "X...X", "XXXX.", "X....", "X....", "X...."],
    "Y": ["X...X", "X...X", ".X.X.", "..X..", "..X..", "..X..", "..X.."],
    "N": ["X...X", "XX..X", "XX..X", "X.X.X", "X..XX", "X..XX", "X...X"],
    "E": ["XXXXX", "X....", "X....", "XXXX.", "X....", "X....", "XXXXX"],
    "D": ["XXXX.", "X...X", "X...X", "X...X", "X...X", "X...X", "XXXX."],
    "X": ["X...X", "X...X", ".X.X.", "..X..", ".X.X.", "X...X", "X...X"],
    "W": ["X...X", "X...X", "X...X", "X.X.X", "X.X.X", "XX.XX", "X...X"],
    "R": ["XXXX.", "X...X", "X...X", "XXXX.", "X.X..", "X..X.", "X...X"],
    "B": ["XXXX.", "X...X", "X...X", "XXXX.", "X...X", "X...X", "XXXX."],
    "H": ["X...X", "X...X", "X...X", "XXXXX", "X...X", "X...X", "X...X"],
    "M": ["X...X", "XX.XX", "X.X.X", "X.X.X", "X...X", "X...X", "X...X"],
    "C": [".XXXX", "X....", "X....", "X....", "X....", "X....", ".XXXX"],
    "K": ["X...X", "X..X.", "X.X..", "XX...", "X.X..", "X..X.", "X...X"],
    "F": ["XXXXX", "X....", "X....", "XXXX.", "X....", "X....", "X...."],
    "G": [".XXXX", "X....", "X....", "X.XXX", "X...X", "X...X", ".XXX."],
}


def runs(rows, mapping):
    """Merge horizontal runs of identical cells into rects. mapping: char -> fill."""
    out = []
    for y, row in enumerate(rows):
        x = 0
        while x < len(row):
            ch = row[x]
            if ch in mapping:
                x2 = x
                while x2 + 1 < len(row) and row[x2 + 1] == ch:
                    x2 += 1
                out.append(f'<rect x="{x}" y="{y}" width="{x2 - x + 1}" height="1" fill="{mapping[ch]}"/>')
                x = x2 + 1
            else:
                x += 1
    return "".join(out)


def glyph_text(text, t, fill):
    """Return a pixel-font group content for `text` at scale 1 (5x7 per letter)."""
    parts, x = [], 0
    for ch in text:
        rows = GLYPHS[ch]
        parts.append(f'<g transform="translate({x},0)">{runs(rows, {"X": fill})}</g>')
        x += 6
    return "".join(parts), x - 1


# ---------------------------------------------------------------- 16x16 sprites
# letters: a=accent b=mid c=deep w=highlight k=dark/background p=indigo
SPRITES = {
    "java": [
        "................",
        "......a..a......",
        ".......a..a.....",
        "......a..a......",
        "................",
        "..cccccccccc....",
        "..cwwwwwwwwcccc.",
        "..cwbbbbbbwc..c.",
        "..cwbbbbbbwc..c.",
        "..cwbbbbbbwcccc.",
        "...cbbbbbbbcc...",
        "....cccccccc....",
        "................",
        "..aaaaaaaaaaaa..",
        "................",
        "................",
    ],
    "react": [
        "................",
        "..b..........b..",
        "...b........b...",
        "....b..aa..b....",
        ".aaaaaabbaaaaaa.",
        "a....b.wwww.b..a",
        "a.....bwwwwb...a",
        ".aaaaaabbaaaaaa.",
        "....b..aa..b....",
        "...b........b...",
        "..b..........b..",
        "................",
        "................",
        "................",
        "................",
        "................",
    ],
    "db": [
        "................",
        "...aaaaaaaaaa...",
        "..aaaaaaaaaaaa..",
        "..awwwwwwwwwwa..",
        "...aaaaaaaaaa...",
        "..bbbbbbbbbbbb..",
        "..bbbbbbbbbbbb..",
        "...kkkkkkkkkk...",
        "..bbbbbbbbbbbb..",
        "..bbbbbbbbbbbb..",
        "...kkkkkkkkkk...",
        "..cccccccccccc..",
        "..cccccccccccc..",
        "...cccccccccc...",
        "................",
        "................",
    ],
    "docker": [
        "................",
        "......aa........",
        "...aa.aa.aa.....",
        "...aa.aa.aa.....",
        "..bbbbbbbbbbb...",
        "..bwbbwbbwbbbb..",
        "..bbbbbbbbbbbbb.",
        "..cbbbbbbbbbbb..",
        "...cbbbbbbbbbb..",
        "....cccccccccc..",
        ".....cccccccc...",
        "................",
        "................",
        "................",
        "................",
        "................",
    ],
    "jasper": [
        "................",
        "..cccccccccc....",
        "..cwwwwwwwwcc...",
        "..cwwwwwwwwwcc..",
        "..cwwwwwwwwwwc..",
        "..cwwwwwwabwwc..",
        "..cwwwwwwabwwc..",
        "..cwwwaawabwwc..",
        "..cwwwaawabwwc..",
        "..cwaawaawabwc..",
        "..cwaawaawabwc..",
        "..cwwwwwwwwwwc..",
        "..cwbbbbbbbbwc..",
        "..cwwwwwwwwwwc..",
        "..cccccccccccc..",
        "................",
    ],
    "grafana": [
        "................",
        ".......ww.......",
        "..a....aa....a..",
        "...a........a...",
        "....aabbbbaa....",
        ".....bbbbbb.....",
        "..a.bbbwwbbb.a..",
        "....bbbwwbbb....",
        ".....bbbbbb.....",
        "....aabbbbaa....",
        "...a........a...",
        "..a....aa....a..",
        ".......aa.......",
        "................",
        "................",
        "................",
    ],
    "prom": [
        "................",
        ".......aa.......",
        "......aaa.......",
        ".....aaaaa......",
        ".....aabbaa.....",
        "....aabbbbaa....",
        "....abbwwbba....",
        "....abbwwbba....",
        "....abbbbbba....",
        ".....bbbbbb.....",
        "...cccccccccc...",
        "...cwwwwwwwwc...",
        "....cccccccc....",
        "......cccc......",
        "................",
        "................",
    ],
}

# (label, kind, art). kind "sprite" -> SPRITES[art]; "tile" -> two-letter monogram
INVENTORY = [
    ("JAVA", "sprite", "java"), ("TYPESCRIPT", "tile", "TS"), ("JAVASCRIPT", "tile", "JS"),
    ("PYTHON", "tile", "PY"), ("NESTJS", "tile", "NE"), ("NODE.JS", "tile", "ND"),
    ("EXPRESS", "tile", "EX"), ("NEXT.JS", "tile", "NX"), ("REACT", "sprite", "react"),
    ("TAILWIND", "tile", "TW"), ("VITE", "tile", "VT"), ("POSTGRES", "sprite", "db"),
    ("MYSQL", "sprite", "db"), ("MONGODB", "sprite", "db"), ("PRISMA", "tile", "PR"),
    ("SUPABASE", "tile", "SB"), ("DOCKER", "sprite", "docker"), ("GIT", "tile", "GT"),
    ("GITHUB", "tile", "GH"), ("POSTMAN", "tile", "PM"), ("VERCEL", "tile", "VC"),
    ("RAILWAY", "tile", "RW"), ("PYTORCH", "tile", "PT"), ("TENSORFLOW", "tile", "TF"),
    ("KERAS", "tile", "KR"), ("SCIKIT", "tile", "SK"), ("PANDAS", "tile", "PD"),
    ("NUMPY", "tile", "NP"), ("MATPLOTLIB", "tile", "ML"), ("JUPYTER", "tile", "JP"),
    ("KAGGLE", "tile", "KG"), ("JASPER", "sprite", "jasper"), ("GRAFANA", "sprite", "grafana"),
    ("PROMETHEUS", "sprite", "prom"), None, None,
]


def sprite_svg(kind, art, t, tone):
    mapping = {"a": t["a"], "b": t["b"], "c": t["c"], "w": t["w"], "k": t["k"], "p": t["p"]}
    if kind == "sprite":
        return runs(SPRITES[art], mapping)
    # monogram tile: 14x14 body, two letters in dark-on-light
    body_fill = [t["a"], t["b"], t["p"]][tone % 3]
    rows = ["." * 16] * 16
    grid = [list("." * 16) for _ in range(16)]
    for y in range(1, 15):
        for x in range(1, 15):
            if (x in (1, 14)) and (y in (1, 14)):
                continue
            grid[y][x] = "t"
    for i, ch in enumerate(art):
        ox = 2 + i * 6
        for gy, row in enumerate(GLYPHS.get(ch, GLYPHS["I"])):
            for gx, cell in enumerate(row):
                if cell == "X":
                    grid[4 + gy][ox + gx] = "l"
    rows = ["".join(r) for r in grid]
    return runs(rows, {"t": body_fill, "l": t["tile_letters"][tone % 3]})


# ---------------------------------------------------------------- static SVGs
def tag(text):
    return html.escape(text)


def render_inventory(dark):
    t = THEMES[dark]
    cols = 9
    rows_n = (len(INVENTORY) + cols - 1) // cols
    pitch_y = 112
    height = 14 + rows_n * pitch_y
    slots = []
    for i, entry in enumerate(INVENTORY):
        r, c = divmod(i, cols)
        x, y = 12 + c * 91, 12 + r * pitch_y
        if entry is None:
            slots.append(f"""
  <g transform="translate({x}, {y})" opacity="0.5">
    <rect x="0" y="0" width="86" height="86" fill="{t['panel']}" stroke="{t['border']}" stroke-width="2"/>
    <rect x="2" y="2" width="82" height="2" fill="{t['deep']}"/><rect x="2" y="2" width="2" height="82" fill="{t['deep']}"/>
  </g>""")
            continue
        label, kind, art = entry
        glow = f' class="glow-{(i % 3) + 1}"' if i % 4 == 0 else ""
        slots.append(f"""
  <g transform="translate({x}, {y})">
    <rect x="0" y="0" width="86" height="86" fill="{t['panel']}" stroke="{t['border']}" stroke-width="2"{glow}/>
    <rect x="2" y="2" width="82" height="2" fill="{t['deep']}"/><rect x="2" y="2" width="2" height="82" fill="{t['deep']}"/>
    <g transform="translate(19, 19) scale(3)">{sprite_svg(kind, art, t, i)}</g>
    <text x="43" y="104" text-anchor="middle" fill="{t['text']}" font-family="{FONT}" font-size="10" font-weight="700">{tag(label)}</text>
  </g>""")
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 840 {height}" width="840" height="{height}" fill="none" shape-rendering="crispEdges">
  <style>
    @keyframes slotGlow {{ 0%, 100% {{ opacity: 0.9; }} 50% {{ opacity: 0.45; }} }}
    .glow-1 {{ animation: slotGlow 2.6s ease-in-out infinite; }}
    .glow-2 {{ animation: slotGlow 3.1s ease-in-out 0.7s infinite; }}
    .glow-3 {{ animation: slotGlow 2.9s ease-in-out 1.4s infinite; }}
  </style>
  <rect x="0" y="0" width="840" height="{height}" fill="{t['bg']}"/>
  <rect x="1" y="1" width="838" height="{height - 2}" stroke="{t['border']}" stroke-width="2"/>{"".join(slots)}
</svg>
"""


def render_divider(dark):
    t = THEMES[dark]
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 840 12" width="840" height="12" fill="none" shape-rendering="crispEdges">
  <style>
    @keyframes xpSlide {{ 0% {{ transform: translateX(-160px); }} 100% {{ transform: translateX(860px); }} }}
    .xp-pulse {{ animation: xpSlide 3.4s linear infinite; }}
  </style>
  <rect x="0" y="4" width="840" height="4" fill="{t['dim']}"/>
  <g clip-path="inset(4px 0 4px 0)">
    <g class="xp-pulse">
      <rect x="0" y="4" width="32" height="4" fill="{t['b']}"/>
      <rect x="32" y="4" width="64" height="4" fill="{t['a']}"/>
      <rect x="96" y="4" width="32" height="4" fill="{t['p']}"/>
      <rect x="128" y="4" width="32" height="4" fill="{t['b']}"/>
    </g>
  </g>
</svg>
"""


CODE_LINES = [  # (indent in chars, [(text, kind)])
    (0, [("@Service", "ann")]),
    (0, [("class ", "kw"), ("Pipeline", "type"), (" {", "pl")]),
    (2, [("List<Row> ", "type"), ("run", "fn"), ("() {", "pl")]),
    (4, [("var ", "kw"), ("rows = read();", "pl")]),
    (4, [("return ", "kw"), ("clean(rows);", "pl")]),
    (2, [("}", "pl")]),
    (0, [("}", "pl")]),
]
CODE_COLORS = {"ann": "#9a9a9a", "kw": "#e0776c", "type": "#f1e3d8", "fn": "#e6c79c", "pl": "#c9b3a6"}


def _row(*segs):
    r = "".join(ch * n for ch, n in segs)
    assert len(r) == 26, (len(r), r)
    return r


# front-facing chibi guy (26 cols): side-swept fringe, ears, round glasses, white hoodie over black tank
PERSON = [
    _row((".", 7), ("h", 12), (".", 7)),
    _row((".", 5), ("h", 4), ("H", 3), ("h", 9), (".", 5)),
    _row((".", 4), ("h", 5), ("H", 2), ("h", 11), (".", 4)),
    _row((".", 4), ("h", 18), (".", 4)),
    _row((".", 4), ("h", 18), (".", 4)),
    _row((".", 4), ("h", 2), ("s", 4), ("h", 12), (".", 4)),
    _row((".", 4), ("h", 2), ("s", 6), ("h", 10), (".", 4)),
    _row((".", 4), ("h", 2), ("s", 10), ("h", 6), (".", 4)),
    _row((".", 5), ("h", 1), ("s", 12), ("h", 3), (".", 5)),
    _row((".", 4), ("h", 1), ("s", 3), ("G", 3), ("s", 4), ("G", 3), ("s", 3), ("h", 1), (".", 4)),
    _row((".", 4), ("h", 1), ("s", 2), ("G", 1), ("l", 1), ("e", 2), ("G", 1), ("G", 2), ("G", 1), ("l", 1), ("e", 2), ("G", 1), ("s", 2), ("h", 1), (".", 4)),
    _row((".", 4), ("s", 3), ("G", 1), ("l", 2), ("e", 1), ("G", 1), ("s", 2), ("G", 1), ("l", 2), ("e", 1), ("G", 1), ("s", 3), (".", 4)),
    _row((".", 4), ("s", 4), ("G", 3), ("s", 4), ("G", 3), ("s", 4), (".", 4)),
    _row((".", 5), ("s", 16), (".", 5)),
    _row((".", 5), ("s", 7), ("m", 2), ("s", 7), (".", 5)),
    _row((".", 6), ("s", 14), (".", 6)),
    _row((".", 10), ("s", 6), (".", 10)),
    _row((".", 5), ("W", 5), ("k", 1), ("s", 4), ("k", 1), ("W", 5), (".", 5)),
    _row((".", 4), ("W", 6), ("k", 6), ("W", 6), (".", 4)),
    _row((".", 3), ("W", 7), ("k", 6), ("W", 7), (".", 3)),
    _row((".", 2), ("W", 7), ("g", 1), ("k", 6), ("g", 1), ("W", 7), (".", 2)),
    _row((".", 2), ("W", 7), ("g", 1), ("k", 6), ("g", 1), ("W", 7), (".", 2)),
    _row((".", 2), ("W", 7), ("g", 1), ("k", 6), ("g", 1), ("W", 7), (".", 2)),
    _row((".", 2), ("W", 4), ("s", 3), ("g", 1), ("k", 6), ("g", 1), ("s", 3), ("W", 4), (".", 2)),
]
HEAD_ROWS = 17


def render_room(dark):
    t = THEMES[dark]
    name_inner, _ = glyph_text("LUVI", t, t["accent"])
    shadow_inner, _ = glyph_text("LUVI", t, t["b"])

    tags_svg = []
    for row, labels in enumerate((("BACKEND ARCH", "DATA ENGINEERING"), ("FULLSTACK WEB", "AI / ML"))):
        tx, ty = 48, 228 + row * 30
        for label in labels:
            w = len(label) * 7 + 24
            tags_svg.append(f'<rect x="{tx}" y="{ty}" width="{w}" height="22" fill="{t["panel"]}" stroke="{t["border"]}" stroke-width="2"/>'
                            f'<text x="{tx + w / 2}" y="{ty + 15}" text-anchor="middle">{label}</text>')
            tx += w + 8
    tags_svg = "".join(tags_svg)
    clip_x = runs(["X...X", ".X.X.", "..X..", ".X.X.", "X...X"], {"X": t["a"]})

    CW, FS = 6.9, 11.5
    clips, lines = [], []
    n = len(CODE_LINES)
    for i, (indent, toks) in enumerate(CODE_LINES):
        y = 92 + i * 17
        start, end = i / (n + 0.8), (i + 1) / (n + 0.8)
        kt = f"0;{start:.3f};{end:.3f};0.93;1"
        clips.append(
            f'<clipPath id="ty{i}"><rect x="604" y="{y - 12}" width="0" height="17">'
            f'<animate attributeName="width" values="0;0;202;202;0" keyTimes="{kt}" dur="7s" repeatCount="indefinite"/></rect></clipPath>')
        spans = "".join(f'<tspan fill="{CODE_COLORS[k]}">{html.escape(txt)}</tspan>' for txt, k in toks)
        lines.append(f'<text xml:space="preserve" style="white-space:pre" clip-path="url(#ty{i})" x="{614 + indent * CW:.1f}" y="{y}" '
                     f'font-family="{FONT}" font-size="{FS}" font-weight="600">{spans}</text>')

    stars = []
    for i, (sx, sy) in enumerate([(40, 30), (120, 52), (300, 24), (380, 60), (440, 28), (420, 100),
                                  (560, 40), (830, 70), (60, 310), (400, 40), (836, 200), (480, 70)]):
        stars.append(f'<rect class="star-{(i % 3) + 1}" x="{sx}" y="{sy}" width="4" height="4" fill="{t["a"]}"/>')
    moon_rows = ["..aaaa..", ".aaaa...", "aaaa....", "aaaa....", "aaaa....", "aaaaa...", ".aaaaaa.", "..aaaa.."]
    moon = runs(moon_rows, {"a": t["w"] if dark else t["a"]})

    skin = "#f1e3d8" if dark else "#e3bfa8"
    pm = {
        "h": "#4a2a25" if dark else "#3a1f1c", "H": "#6b3b34" if dark else "#6b4038", "s": skin, "e": "#2a1512", "G": "#3a1f1c" if dark else "#2a1512",
        "l": "#fffaf5" if dark else "#fffdfb", "m": "#a3453d", "b": "#e6a99c" if dark else "#d9998a",
        "W": "#fff6ee" if dark else "#ffffff", "g": "#9a9a9a" if dark else "#b9a89c",
        "k": "#2e1c19" if dark else "#2a1512",
    }
    head = runs(PERSON[:HEAD_ROWS], pm)
    body = runs(PERSON[HEAD_ROWS:], pm)
    lens = "#fffaf5" if dark else "#fffdfb"
    lids = (f'<rect class="lid" x="8" y="10" width="3" height="2" fill="{lens}"/>'
            f'<rect class="lid" x="15" y="10" width="3" height="2" fill="{lens}"/>')
    logo = runs(["X...X", ".X.X.", "..X..", ".X.X.", "X...X"], {"X": t["a"]})

    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 840 340" width="840" height="340" fill="none" shape-rendering="crispEdges">
  <defs>
    {"".join(clips)}
  </defs>
  <style>
    @keyframes twinkle {{ 0%, 100% {{ opacity: 1; }} 50% {{ opacity: 0.2; }} }}
    @keyframes steamUp {{ 0% {{ transform: translateY(0px); opacity: 0.85; }} 100% {{ transform: translateY(-14px); opacity: 0; }} }}
    @keyframes blinkPx {{ 0%, 49% {{ opacity: 1; }} 50%, 100% {{ opacity: 0; }} }}
    @keyframes ledPulse {{ 0%, 100% {{ opacity: 1; }} 50% {{ opacity: 0.35; }} }}
    @keyframes floatDia {{ 0%, 100% {{ transform: translateY(0px); }} 50% {{ transform: translateY(-4px); }} }}
    @keyframes bob {{ 0%, 100% {{ transform: translateY(0px); }} 50% {{ transform: translateY(-1px); }} }}
    @keyframes blink {{ 0%, 93% {{ opacity: 0; }} 94%, 97% {{ opacity: 1; }} 98%, 100% {{ opacity: 0; }} }}
    .star-1 {{ animation: twinkle 2.4s ease-in-out infinite; }}
    .star-2 {{ animation: twinkle 3.1s ease-in-out 0.8s infinite; }}
    .star-3 {{ animation: twinkle 2.7s ease-in-out 1.4s infinite; }}
    .steam-1 {{ animation: steamUp 2.2s steps(5) infinite; }}
    .steam-2 {{ animation: steamUp 2.2s steps(5) 1.1s infinite; }}
    .cur-blink {{ animation: blinkPx 1s step-end infinite; }}
    .led {{ animation: ledPulse 1.8s ease-in-out infinite; }}
    .dia {{ animation: floatDia 2.8s ease-in-out infinite; }}
    .bob {{ animation: bob 0.6s steps(1) infinite; }}
    .lid {{ opacity: 0; animation: blink 4.5s step-end infinite; }}
  </style>

  <rect x="0" y="0" width="840" height="340" fill="{t['bg']}"/>
  <rect x="1" y="1" width="838" height="338" stroke="{t['border']}" stroke-width="2"/>
  {"".join(stars)}
  <g transform="translate(784, 8) scale(4)">{moon}</g>

  <!-- name -->
  <g transform="translate(53, 91) scale(8)">{shadow_inner}</g>
  <g transform="translate(48, 86) scale(8)">{name_inner}</g>
  <g transform="translate(260, 86) scale(6)">{clip_x}</g>
  <text x="48" y="178" fill="{t['bright']}" font-family="{FONT}" font-size="15" font-weight="700" letter-spacing="3">APRILYANSYAH GABRIEL</text>
  <text x="48" y="204" fill="{t['label']}" font-family="{FONT}" font-size="13" font-weight="600" letter-spacing="1.5">&gt; Software Engineer</text>
  <rect class="cur-blink" x="224" y="193" width="8" height="14" fill="{t['accent']}"/>
  <g font-family="{FONT}" font-size="10.5" font-weight="700" fill="{t['text']}">{tags_svg}</g>

  <!-- floor -->
  <rect x="2" y="300" width="836" height="38" fill="{t['floor']}"/>

  <!-- monitor -->
  <rect x="596" y="58" width="218" height="172" fill="{t['c']}"/>
  <rect x="598" y="60" width="214" height="168" fill="{t['b']}"/>
  <rect x="604" y="66" width="202" height="138" fill="{t['screen']}"/>
  {"".join(lines)}
  <rect x="604" y="210" width="202" height="12" fill="{t['c']}"/>
  <rect x="610" y="213" width="8" height="6" fill="{t['a']}"/><rect x="622" y="213" width="8" height="6" fill="{t['p']}"/><rect x="634" y="213" width="8" height="6" fill="{t['b']}"/>
  <rect x="692" y="230" width="26" height="28" fill="{t['c']}"/>
  <rect x="666" y="258" width="78" height="12" fill="{t['c']}"/>

  <!-- character (guy with glasses) -->
  <g transform="translate(450, 117) scale(5)">
    <g class="bob">
      <g>{head}{lids}</g>
      <g transform="translate(0, {HEAD_ROWS})">{body}</g>
    </g>
  </g>

  <!-- laptop (lid faces the viewer) -->
  <rect x="458" y="226" width="114" height="44" fill="{t['c']}"/>
  <rect x="460" y="228" width="110" height="40" fill="{t['desk']}"/>
  <rect x="460" y="228" width="110" height="3" fill="{t['b']}"/>
  <g transform="translate(507, 238) scale(3)">{logo}</g>

  <!-- desk -->
  <rect x="400" y="270" width="412" height="16" fill="{t['desk']}"/>
  <rect x="400" y="270" width="412" height="3" fill="{t['b']}"/>
  <rect x="412" y="286" width="12" height="14" fill="{t['desk2']}"/>
  <rect x="788" y="286" width="12" height="14" fill="{t['desk2']}"/>
  <rect class="led" x="400" y="288" width="412" height="3" fill="{t['b']}"/>

  <!-- mug + steam -->
  <g transform="translate(-146, 34)">
    <rect x="720" y="212" width="24" height="24" fill="{t['mug']}"/>
    <rect x="722" y="214" width="20" height="4" fill="{t['a']}"/>
    <rect x="744" y="217" width="6" height="4" fill="{t['mug']}"/><rect x="748" y="217" width="4" height="14" fill="{t['mug']}"/><rect x="744" y="227" width="6" height="4" fill="{t['mug']}"/>
    <rect class="steam-1" x="726" y="204" width="4" height="4" fill="{t['text']}"/>
    <rect class="steam-2" x="734" y="200" width="4" height="4" fill="{t['text']}"/>
  </g>

  <!-- plant -->
  <g transform="translate(-336, 34)">
    <rect x="740" y="216" width="26" height="20" fill="{t['c']}"/>
    <rect x="740" y="216" width="26" height="4" fill="{t['b']}"/>
    <rect x="751" y="196" width="4" height="20" fill="{t['a']}"/>
    <rect x="741" y="198" width="10" height="4" fill="{t['a']}"/><rect x="739" y="194" width="4" height="4" fill="{t['a']}"/>
    <rect x="755" y="190" width="12" height="4" fill="{t['a']}"/><rect x="765" y="186" width="4" height="4" fill="{t['a']}"/>
  </g>

  <!-- floating diamond -->
  <g class="dia">
    <rect x="576" y="120" width="4" height="4" fill="{t['p']}"/>
    <rect x="572" y="124" width="12" height="4" fill="{t['a']}"/>
    <rect x="576" y="128" width="4" height="4" fill="{t['p']}"/>
  </g>
</svg>
"""


# ---------------------------------------------------------------- dynamic SVGs
def render_stats(commits, prs, stars, best, dark):
    t = THEMES[dark]
    cells = [("CONTRIBUTIONS", str(commits), t["num"]), ("PULL REQS", str(prs), t["num"]),
             ("STARS", str(stars), t["num"]), ("BEST STREAK", f"{best}D", t["accent"])]
    body = []
    for i, (lab, val, col) in enumerate(cells):
        x = 28 + i * 210
        body.append(f'<text x="{x}" y="42" fill="{col}" font-family="{FONT}" font-size="24" font-weight="800">{val}</text>')
        body.append(f'<text x="{x}" y="64" fill="{t["label"]}" font-family="{FONT}" font-size="11" font-weight="600" letter-spacing="1">{lab}</text>')
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 840 84" width="840" height="84" fill="none" shape-rendering="crispEdges">
  <rect x="0" y="0" width="840" height="84" fill="{t['bg']}"/>
  <rect x="1" y="1" width="838" height="82" stroke="{t['border']}" stroke-width="2"/>
  <g stroke="{t['border']}"{t['divider_op']} stroke-width="2">
    <line x1="210" y1="14" x2="210" y2="70"/><line x1="420" y1="14" x2="420" y2="70"/><line x1="630" y1="14" x2="630" y2="70"/>
  </g>
  {"".join(body)}
</svg>
"""


def compute_streaks(weeks):
    days = sorted((d["date"], d["contributionCount"]) for w in weeks for d in w["contributionDays"])
    best = run = 0
    for _, c in days:
        run = run + 1 if c > 0 else 0
        best = max(best, run)
    cur = 0
    for i in range(len(days) - 1, -1, -1):
        if days[i][1] > 0:
            cur += 1
        elif i == len(days) - 1:
            continue
        else:
            break
    return cur, best


def render_activity(weeks, cur, best, total, dark):
    t = THEMES[dark]
    rects = []
    for ci, w in enumerate(weeks[-26:]):
        for ri, d in enumerate(w["contributionDays"][:7]):
            n = d["contributionCount"]
            lvl = 0 if n == 0 else 1 if n <= 2 else 2 if n <= 5 else 3 if n <= 9 else 4
            cls = ' class="pulse-cell"' if lvl == 4 else ""
            rects.append(f'<rect x="{ci * 16}" y="{ri * 16}" width="13" height="13" fill="{t["cells"][lvl]}"{cls}/>')
    unit = lambda n: f"{n} day" if n == 1 else f"{n} days"
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 840 210" width="840" height="210" fill="none" shape-rendering="crispEdges">
  <style>
    @keyframes cellPulse {{ 0%, 100% {{ opacity: 1; }} 50% {{ opacity: 0.55; }} }}
    @keyframes curBlink {{ 0%, 49% {{ opacity: 1; }} 50%, 100% {{ opacity: 0; }} }}
    .pulse-cell {{ animation: cellPulse 2.4s ease-in-out infinite; }}
    .cur-act {{ animation: curBlink 1s step-end infinite; }}
  </style>
  <rect x="0" y="0" width="840" height="210" fill="{t['bg']}"/>
  <rect x="1" y="1" width="838" height="208" stroke="{t['border']}" stroke-width="2"/>
  <text x="28" y="38" fill="{t['title']}" font-family="{FONT}" font-size="13" font-weight="700" letter-spacing="1.5">&gt; ACTIVITY</text>
  <rect class="cur-act" x="122" y="27" width="7" height="12" fill="{t['accent']}"/>
  <g transform="translate(28, 60)">{"".join(rects)}</g>
  <g transform="translate(500, 62)" font-family="{FONT}">
    <text x="0" y="10" fill="{t['label']}" font-size="11" font-weight="600" letter-spacing="1">CURRENT STREAK</text>
    <text x="0" y="32" fill="{t['num']}" font-size="18" font-weight="800">{unit(cur)}</text>
    <text x="0" y="60" fill="{t['label']}" font-size="11" font-weight="600" letter-spacing="1">BEST STREAK</text>
    <text x="0" y="82" fill="{t['accent']}" font-size="18" font-weight="800">{unit(best)}</text>
    <text x="0" y="110" fill="{t['label']}" font-size="11" font-weight="600" letter-spacing="1">THIS YEAR</text>
    <text x="0" y="132" fill="{t['num']}" font-size="18" font-weight="800">{total}</text>
  </g>
</svg>
"""


def render_pin(repo, idx, dark):
    t = THEMES[dark]
    icons = ["java", "react", "db", "docker", "jasper", "grafana"]
    icon = sprite_svg("sprite", icons[idx % len(icons)], t, idx)
    name = html.escape(repo["name"])
    desc = (repo.get("description") or "No description provided.").strip()
    wrapped = textwrap.wrap(desc, width=42)
    lines = wrapped[:2]
    if len(wrapped) > 2:
        lines[1] = lines[1][:39].rstrip() + "..."
    desc_svg = "".join(
        f'\n  <text x="74" y="{54 + i * 16}" fill="{t["text"]}" font-family="{FONT}" font-size="11">{html.escape(l)}</text>'
        for i, l in enumerate(lines))
    stars = repo.get("stargazerCount", 0)
    lang = (repo.get("primaryLanguage") or {}).get("name") or "Code"
    lx = 394 - len(lang) * 7
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 410 124" width="410" height="124" fill="none" shape-rendering="crispEdges">
  <rect x="0" y="0" width="410" height="124" fill="{t['bg']}"/>
  <rect x="1" y="1" width="408" height="122" stroke="{t['border']}" stroke-width="2"/>
  <rect x="16" y="18" width="44" height="44" fill="{t['panel']}" stroke="{t['border']}" stroke-width="2"/>
  <g transform="translate(18, 20) scale(2.5)">{icon}</g>
  <text x="74" y="34" fill="{t['title']}" font-family="{FONT}" font-size="14" font-weight="700">{name}</text>{desc_svg}
  <text x="74" y="102" fill="{t['label']}" font-family="{FONT}" font-size="11" font-weight="600">★ {stars}</text>
  <rect x="{lx - 14}" y="93" width="8" height="8" fill="{t['accent']}"/>
  <text x="{lx}" y="101" fill="{t['bright']}" font-family="{FONT}" font-size="11">{html.escape(lang)}</text>
</svg>
"""


def update_readme_pins(pinned):
    with open("README.md", "r", encoding="utf-8") as f:
        content = f.read()
    chunks = []
    for i, repo in enumerate(pinned, start=1):
        chunks.append(
            f'  <a href="{repo["url"]}">\n    <picture>\n'
            f'      <source media="(prefers-color-scheme: dark)" srcset="./assets/pin-{i}-dark.svg">\n'
            f'      <source media="(prefers-color-scheme: light)" srcset="./assets/pin-{i}-light.svg">\n'
            f'      <img src="./assets/pin-{i}-dark.svg" width="49%" alt="{html.escape(repo["name"])}" />\n'
            f'    </picture>\n  </a>')
        if i % 2 == 0 and i < len(pinned):
            chunks.append("  <br/>")
    block = "<!-- PINNED_START -->\n<p>\n" + "\n".join(chunks) + "\n</p>\n<!-- PINNED_END -->"
    new = re.sub(r"<!-- PINNED_START -->.*?<!-- PINNED_END -->", lambda _: block, content, flags=re.DOTALL)
    with open("README.md", "w", encoding="utf-8") as f:
        f.write(new)


def fetch_public(username):
    """No-token fallback: scrape the public contribution calendar + REST for stars/PRs."""
    def get(url):
        req = urllib.request.Request(url, headers={"User-Agent": "profile-readme-updater"})
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.read().decode()

    page = get(f"https://github.com/users/{username}/contributions")
    tips = {m.group(1): m.group(2) for m in re.finditer(r'for="(contribution-day-component-\d+-\d+)"[^>]*>([^<]*)<', page)}
    cells = {}
    for m in re.finditer(r'data-date="(\d{4}-\d{2}-\d{2})" id="(contribution-day-component-(\d+)-(\d+))"', page):
        date, cid, row, col = m.group(1), m.group(2), int(m.group(3)), int(m.group(4))
        mm = re.match(r"(\d+) contribution", tips.get(cid, ""))
        cells[(col, row)] = {"date": date, "contributionCount": int(mm.group(1)) if mm else 0}
    weeks = []
    for col in sorted({c for c, _ in cells}):
        days = [cells.get((col, r)) for r in range(7)]
        weeks.append({"contributionDays": [d for d in days if d]})
    total = sum(d["contributionCount"] for w in weeks for d in w["contributionDays"])
    repos = json.loads(get(f"https://api.github.com/users/{username}/repos?per_page=100"))
    stars = sum(r["stargazers_count"] for r in repos if not r["fork"])
    try:
        prs = json.loads(get(f"https://api.github.com/search/issues?q=author:{username}+type:pr"))["total_count"]
    except Exception:
        prs = 0
    return weeks, total, stars, prs, {r["name"]: r for r in repos}


def build_query(names):
    pins = "\n".join(
        f'    p{i}: repository(name: "{n}") {{ name description url stargazerCount primaryLanguage {{ name }} }}'
        for i, n in enumerate(names))
    return QUERY_TMPL % {"pins": pins}


def fetch(username, token):
    req = urllib.request.Request(
        GRAPHQL_URL, data=json.dumps({"query": build_query(PINNED_REPOS), "variables": {"login": username}}).encode(),
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json",
                 "User-Agent": "profile-readme-updater"})
    with urllib.request.urlopen(req, timeout=30) as r:
        data = json.loads(r.read().decode())
    if "errors" in data:
        raise RuntimeError(f"GraphQL error: {data['errors']}")
    return data["data"]["user"]


def write(path, text):
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def main():
    offline = "--offline" in sys.argv or not os.environ.get("GITHUB_TOKEN")
    os.makedirs("assets", exist_ok=True)

    for dark, sfx in ((True, "dark"), (False, "light")):
        write(f"assets/pixel-room-{sfx}.svg", render_room(dark))
        write(f"assets/inventory-{sfx}.svg", render_inventory(dark))
    write("assets/divider.svg", render_divider(True))

    username = os.environ.get("GITHUB_USERNAME", USERNAME_DEFAULT)
    if offline:
        weeks, total_year, stars, prs, repo_map = fetch_public(username)
        commits = total_year
        pinned = []
        for n in PINNED_REPOS:
            r = repo_map.get(n)
            if r:
                pinned.append({"name": r["name"], "url": r["html_url"], "description": r["description"],
                               "stargazerCount": r["stargazers_count"], "primaryLanguage": {"name": r["language"]} if r["language"] else None})
        pinned = pinned or OFFLINE_PINS
    else:
        user = fetch(username, os.environ["GITHUB_TOKEN"])
        pinned = [user[f"p{i}"] for i in range(len(PINNED_REPOS)) if user.get(f"p{i}")] or OFFLINE_PINS
        stars = sum(r["stargazerCount"] for r in user["repositories"]["nodes"])
        c = user["contributionsCollection"]
        commits, prs = c["totalCommitContributions"], c["totalPullRequestContributions"]
        weeks = c["contributionCalendar"]["weeks"]
        total_year = c["contributionCalendar"]["totalContributions"]
    cur, best = compute_streaks(weeks)

    for old in glob.glob("assets/pin-*.svg"):
        os.remove(old)
    for i, repo in enumerate(pinned, start=1):
        write(f"assets/pin-{i}-dark.svg", render_pin(repo, i - 1, True))
        write(f"assets/pin-{i}-light.svg", render_pin(repo, i - 1, False))
    for dark, sfx in ((True, "dark"), (False, "light")):
        write(f"assets/stats-{sfx}.svg", render_stats(total_year, prs, stars, best, dark))
        write(f"assets/activity-{sfx}.svg", render_activity(weeks, cur, best, total_year, dark))
    update_readme_pins(pinned)
    print(f"{'public' if offline else 'api'}: {len(pinned)} pins, {commits} commits, {stars} stars")


if __name__ == "__main__":
    main()
