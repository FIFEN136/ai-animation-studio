"""Rendu 2D stylisé (Pillow) : décors, personnages animés. Sert au moteur local (CPU) et de plans de secours."""
import hashlib, math, random
from PIL import Image, ImageDraw

SKIN = ["#f1c9a5", "#e0a97d", "#c68a5b", "#8d5a3b", "#6b4228", "#f7dcc4"]
HAIR = ["#1b1b1f", "#3b2a1a", "#7a4b1e", "#b8862b", "#d9d9e0", "#7b3fa0", "#1f6fd0"]
TOP = ["#e4572e", "#2e86ab", "#f6c445", "#6a994e", "#9b5de5", "#f15bb5", "#00bbf9", "#ef476f"]
BOT = ["#264653", "#3d405b", "#5f0f40", "#1d3557", "#4a4e69", "#2b2d42"]

def hx(c, a=255):
    c = c.lstrip("#"); return (int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16), a)
def mixc(a, b, t): return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3)) + (255,)
def H(s) -> int: return int(hashlib.md5(s.encode()).hexdigest(), 16)

def palette_for(name: str, kind="human") -> dict:
    h = H(name)
    if kind == "robot": return {"skin": "#aab4c4", "hair": "#2d3748", "top": TOP[h % 8], "bottom": "#3a4252", "accent": "#00e5ff", "kind": "robot"}
    return {"skin": SKIN[h % 6], "hair": HAIR[(h >> 3) % 7], "top": TOP[(h >> 6) % 8], "bottom": BOT[(h >> 9) % 6], "accent": TOP[(h >> 12) % 8], "kind": "human"}

ENV_PAL = {  # ciel haut, ciel bas, sol, accent
    "ville": ("#1d2b53", "#7b8fb8", "#3b3f4c", "#ffd166"), "village": ("#5ec2ff", "#d9f1ff", "#8fbf6a", "#c86b3c"), "champ": ("#7fd4ff", "#fff3c4", "#c9b24a", "#6a994e"),
    "forêt": ("#274c3a", "#7fb685", "#3f6b3a", "#e9c46a"), "laboratoire": ("#101a33", "#27406f", "#2c3b57", "#00e5ff"), "maison": ("#f4d6a0", "#ffe9c7", "#b07a4a", "#d94f4f"),
    "plage": ("#4cc9f0", "#fdf0d5", "#f1d9a4", "#ef476f"), "gare": ("#3b4a63", "#aab8cc", "#5b5f6b", "#ffcf56"), "aéroport": ("#6fa8dc", "#e3eefb", "#9aa3b0", "#f4a259"), "café": ("#5a3d2b", "#e9c9a0", "#8a5a3b", "#d94f4f"),
    "restaurant": ("#4a2c2a", "#d9a679", "#6b3e2e", "#f2c14e"), "école": ("#9ec5e8", "#f6efd9", "#b89b72", "#4f9d69"), "hôpital": ("#bcd7ea", "#f2f7fb", "#cfd8dc", "#e63946"),
    "bureau": ("#6c7a89", "#dfe6ec", "#8f9aa5", "#3a86ff"), "bibliothèque": ("#4b3621", "#d8bd91", "#6e4b2a", "#c9a227"), "musée": ("#6d6875", "#e5dfe9", "#b5a8a0", "#b5838d"),
    "église": ("#5c5470", "#d8cfe3", "#8b7e74", "#f0c808"), "parc": ("#7fd4ff", "#e6f7d5", "#6aa84f", "#f6b26b"), "montage": ("#3a506b", "#8fa9c4", "#e8eef4", "#5bc0be"), "montagne": ("#3a506b", "#8fa9c4", "#e8eef4", "#5bc0be")}

def env_palette(typ, tm="jour"):
    top, bot, ground, acc = ENV_PAL.get(typ, ENV_PAL["ville"]); t, b = hx(top), hx(bot)
    if tm == "nuit": t, b = mixc(t, (5, 8, 25), .75), mixc(b, (15, 20, 50), .6)
    elif tm == "crépuscule": t, b = mixc(t, (120, 60, 120), .4), mixc(b, (255, 150, 90), .5)
    return t, b, hx(ground), hx(acc)

def draw_background(img: Image.Image, typ: str, tm: str, seed: int, pan: float = 0.0, tcar: float = 0.0):
    W, Hh = img.size; d = ImageDraw.Draw(img); t, b, g, acc = env_palette(typ, tm); horizon = int(Hh * .66)
    for y in range(horizon):
        d.line([(0, y), (W, y)], fill=mixc(t, b, y / horizon))
    rnd = random.Random(seed)
    if tm != "jour":
        for _ in range(40): x, y = rnd.randrange(W), rnd.randrange(int(horizon * .6)); d.ellipse([x, y, x + 2, y + 2], fill=(255, 255, 230, 255))
    sunx = int(W * (.8 - pan * .05)); d.ellipse([sunx - 28, 28, sunx + 28, 84], fill=(255, 240, 200, 255) if tm != "nuit" else (235, 235, 250, 255))
    d.rectangle([0, horizon, W, Hh], fill=g)
    for layer, (k, sh) in enumerate([(.35, .55), (.7, .8), (1.0, 1.0)]):
        rr = random.Random(seed + layer * 7); x = -int(pan * 60 * k) % 200 - 200
        while x < W + 200:
            w = rr.randint(60, 140); base = horizon - (layer * 0); col = mixc(mixc(t, (20, 20, 40), .35 + .2 * layer), (0, 0, 0), .0)
            if typ in ("ville", "laboratoire"):
                h = rr.randint(int(Hh * .15), int(Hh * (.3 + .12 * (2 - layer)))); d.rectangle([x, base - h, x + w, base], fill=col)
                for wy in range(base - h + 10, base - 6, 18):
                    for wx in range(x + 8, x + w - 10, 16):
                        if rr.random() < .55: d.rectangle([wx, wy, wx + 7, wy + 9], fill=(255, 220, 120, 255) if tm != "jour" else (170, 200, 230, 255))
            elif typ in ("forêt", "champ", "village", "montagne", "plage"):
                if typ == "montagne": d.polygon([(x, base), (x + w // 2, base - rr.randint(60, 160)), (x + w, base)], fill=col)
                elif typ in ("forêt", "village"):
                    th = rr.randint(40, 110); d.rectangle([x + w // 2 - 4, base - th // 2, x + w // 2 + 4, base], fill=(90, 60, 35, 255)); d.ellipse([x + w // 2 - 28, base - th - 10, x + w // 2 + 28, base - th // 3], fill=mixc(hx("#2f7d46"), (0, 0, 0), .15 * layer))
                else: d.ellipse([x - 30, base - 18, x + w + 30, base + 24], fill=mixc(g, (255, 255, 255), .1 * layer))
            else:
                d.rectangle([x, base - 50, x + w, base], fill=col)
            x += w + rr.randint(10, 60)
    if typ in ("ville", "village", "champ"):
        ry = int(Hh * .84); d.rectangle([0, ry, W, Hh], fill=(52, 55, 66, 255)); d.rectangle([0, ry, W, ry + 3], fill=(200, 200, 205, 255))
        for dx in range(-int(pan * 160) % 90 - 90, W, 90): d.rectangle([dx, int(Hh * .915), dx + 44, int(Hh * .925)], fill=(235, 235, 235, 255))
        if typ == "ville":
            for i, (lane, col) in enumerate(((.865, "#d94f4f"), (.945, "#2e86ab"), (.89, "#f6c445"))):
                sp = 1 if i % 2 == 0 else -1; cx0 = ((tcar * (140 + 60 * i) * sp) + i * 330 - pan * 260) % (W + 260) - 130
                cy = int(Hh * lane); d.rounded_rectangle([cx0 - 46, cy - 18, cx0 + 46, cy + 8], radius=8, fill=hx(col)); d.rounded_rectangle([cx0 - 26, cy - 32, cx0 + 24, cy - 14], radius=7, fill=hx(col)); d.rectangle([cx0 - 20, cy - 29, cx0 + 18, cy - 17], fill=(170, 210, 235, 255))
                for wx in (cx0 - 28, cx0 + 28): d.ellipse([wx - 9, cy - 2, wx + 9, cy + 16], fill=(20, 20, 24, 255))
    return horizon

def draw_character(d: ImageDraw.ImageDraw, x: float, y: float, s: float, pal: dict, t: float = 0.0, action="idle", emotion="neutre", speaking=False, facing=1, mouth=None):
    """Personnage vu de face : y = position des pieds, s = hauteur en pixels."""
    sk, hr, tp, bt, ac = (hx(pal[k]) for k in ("skin", "hair", "top", "bottom", "accent")); robot = pal.get("kind") == "robot"
    swing = math.sin(t * 8) if action in ("walk", "dance", "run") else 0; bob = abs(math.sin(t * 8)) * s * .03 if action in ("walk", "dance") else math.sin(t * 2) * s * .006
    lw = s * .11; hy = y - s * .92 - bob; cx = x
    # jambes
    for side in (-1, 1):
        off = side * swing * s * .06 if action != "dance" else side * math.sin(t * 8 + side) * s * .05
        d.rounded_rectangle([cx + side * s * .08 - lw / 2 + off, y - s * .42 - bob, cx + side * s * .08 + lw / 2 + off, y], radius=int(lw / 3), fill=bt)
        d.ellipse([cx + side * s * .08 - lw * .8 + off, y - s * .04, cx + side * s * .08 + lw * .8 + off, y + s * .02], fill=(30, 30, 40, 255))
    # torse
    d.rounded_rectangle([cx - s * .2, y - s * .72 - bob, cx + s * .2, y - s * .38 - bob], radius=int(s * .08), fill=tp)
    if robot: d.ellipse([cx - 6, y - s * .6 - bob, cx + 6, y - s * .52 - bob], fill=ac)
    # bras
    emo_up = emotion in ("joie", "colère", "surprise", "peur")
    for side in (-1, 1):
        a = swing * side * .5 if action in ("walk", "run") else (math.sin(t * 8 + side) * .9 if action == "dance" else (.8 if emo_up and (int(t * 3) % 2 == side > 0) else .05 * math.sin(t * 2)))
        if emotion in ("pleurs", "tristesse") and action == "idle": a = -.1
        sx, sy = cx + side * s * .2, y - s * .7 - bob; ex, ey = sx + side * s * .08 + math.sin(a) * s * .06, sy + s * .2 - abs(a) * s * .12
        d.line([(sx, sy), (ex, ey)], fill=tp, width=int(lw * .85)); d.ellipse([ex - lw * .5, ey - lw * .4, ex + lw * .5, ey + lw * .6], fill=sk if not robot else hx("#aab4c4"))
    if action == "phone":
        px, py = cx + s * .17, y - s * .74 - bob; d.rounded_rectangle([px - 5, py - 12, px + 5, py + 6], radius=2, fill=(20, 22, 30, 255)); d.rectangle([px - 3, py - 10, px + 3, py + 2], fill=(120, 200, 255, 255))
    if action == "bike":
        wr = s * .2; by = y - wr
        for wx in (cx - s * .3, cx + s * .3):
            d.ellipse([wx - wr, by - wr, wx + wr, by + wr], outline=(30, 30, 40, 255), width=4); d.line([(wx, by), (wx + math.cos(t * 9) * wr * .8, by + math.sin(t * 9) * wr * .8)], fill=(90, 90, 100, 255), width=2)
        d.line([(cx - s * .3, by), (cx, by - s * .25), (cx + s * .3, by)], fill=hx(pal["accent"]), width=5); d.line([(cx, by - s * .25), (cx + s * .22, by - s * .36)], fill=(30, 30, 40, 255), width=4)
    # tête
    r = s * .13; d.ellipse([cx - r, hy - r, cx + r, hy + r], fill=sk)
    if robot: d.rectangle([cx - r, hy - r, cx + r, hy + r], fill=sk); d.line([(cx, hy - r), (cx, hy - r - 12)], fill=ac, width=3); d.ellipse([cx - 4, hy - r - 17, cx + 4, hy - r - 9], fill=ac)
    else: d.pieslice([cx - r * 1.05, hy - r * 1.1, cx + r * 1.05, hy + r * .5], 180, 360, fill=hr)
    ey = hy - r * .1; blink = (math.sin(t * 1.7) > .97)
    for side in (-1, 1):
        ex = cx + side * r * .42
        if blink: d.line([(ex - 4, ey), (ex + 4, ey)], fill=(20, 20, 30, 255), width=2)
        else:
            rad = r * (.2 if emotion in ("peur", "surprise") else .14); d.ellipse([ex - rad, ey - rad, ex + rad, ey + rad], fill=(255, 255, 255, 255)); d.ellipse([ex - rad * .5 + facing * 1.5, ey - rad * .5, ex + rad * .5 + facing * 1.5, ey + rad * .5], fill=(20, 20, 30, 255) if not robot else hx(pal["accent"]))
        by = ey - r * (.38 if emotion != "tristesse" else .3); sl = {"colère": -1, "tristesse": 1, "peur": .6}.get(emotion, 0)
        d.line([(ex - 6, by + sl * side * 4 * -1), (ex + 6, by + sl * side * 4)], fill=hr if not robot else hx("#2d3748"), width=3)
        if emotion in ("pleurs",): d.ellipse([ex - 2, ey + r * .25 + (t * 30) % 20, ex + 2, ey + r * .25 + 6 + (t * 30) % 20], fill=(120, 190, 255, 255))
    my = hy + r * .45; mo = (mouth * r * .55 + 1) if mouth is not None else ((abs(math.sin(t * 14)) * r * .32 + 2) if speaking else 0); speaking = speaking or (mouth is not None and mouth > .05)
    if emotion in ("joie",) and not speaking: d.arc([cx - r * .4, my - r * .25, cx + r * .4, my + r * .25], 10, 170, fill=(150, 40, 60, 255), width=3)
    elif emotion in ("tristesse", "pleurs", "peur") and not speaking: d.arc([cx - r * .3, my, cx + r * .3, my + r * .4], 200, 340, fill=(120, 40, 60, 255), width=3)
    elif speaking: d.ellipse([cx - r * .25, my - mo / 2, cx + r * .25, my + mo / 2 + 2], fill=(110, 25, 45, 255))
    else: d.line([(cx - r * .25, my), (cx + r * .25, my)], fill=(130, 50, 60, 255), width=2)

def draw_scene_frame(size, env, tm, seed, chars, t, camera="", action="idle", speaker=None, pan_total=1.0, dur=5.0, mouth=0.0):
    """chars : [{name, palette, emotion, action}] ; renvoie une image RGB."""
    W, Hh = size; img = Image.new("RGBA", (W, Hh)); k = t / max(dur, .1)
    zoom = 1.0 + (0.12 * k if re.search(r"zoom|travelling avant|gros plan", camera or "", re.I) else 0); pan = (k - .5) * pan_total
    follow = action in ("walk", "run", "bike", "drive") or any((c.get("action") in ("walk", "run", "bike")) for c in chars)
    horizon = draw_background(img, env, tm, seed, (t * .9 if follow else pan * 2), tcar=t)
    d = ImageDraw.Draw(img); n = max(len(chars), 1); base_y = Hh * .93
    for i, c in enumerate(chars):
        a = c.get("action") or action; slot = (i + 1) / (n + 1); x = W * slot
        if a in ("walk", "run", "bike"): x = W * (.42 + .06 * math.sin(t * 1.3) + .2 * i)   # la caméra suit : le personnage reste cadré, le décor défile
        elif a == "dance": x += math.sin(t * 4) * 12
        sc = Hh * (.55 if n <= 2 else .46) * (.9 + .1 * math.sin(i))
        d.ellipse([x - sc * .22, base_y - 6, x + sc * .22, base_y + 8], fill=(0, 0, 0, 70))
        draw_character(d, x, base_y, sc, c["palette"], t + i * .7, a, c.get("emotion", "neutre"), speaker == c["name"], 1 if slot < .5 else -1, mouth if speaker == c["name"] else None)
    img = img.convert("RGB")
    if zoom > 1.001:
        cw, ch = W / zoom, Hh / zoom; l, tp = (W - cw) / 2, (Hh - ch) / 2; img = img.crop((int(l), int(tp), int(l + cw), int(tp + ch))).resize((W, Hh), Image.BILINEAR)
    return img
import re  # noqa: E402
