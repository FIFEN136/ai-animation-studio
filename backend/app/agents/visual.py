"""Agents 4 à 7 : Character Designer, Environment Designer, Storyboard Artist, Prompt Engineer."""
import json, math, re
from pathlib import Path
from ..media import art
from ..media.base import get_backend
from .common import Ctx, est_seconds, resolution
from . import script_rules as SR

COLORS = {"red": (220, 50, 40), "orange": (240, 130, 30), "yellow": (245, 200, 60), "green": (80, 160, 80), "teal": (30, 150, 150), "blue": (40, 110, 200), "navy": (30, 45, 100),
          "purple": (140, 80, 190), "pink": (240, 100, 170), "brown": (120, 80, 50), "black": (25, 25, 30), "grey": (140, 145, 155), "white": (240, 240, 245), "beige": (225, 200, 165), "tan": (200, 150, 110), "dark brown": (85, 55, 35), "blond": (200, 160, 60), "silver": (190, 195, 205)}
def color_name(hexc: str) -> str:
    r, g, b, _ = art.hx(hexc); return min(COLORS, key=lambda k: sum((a - c) ** 2 for a, c in zip((r, g, b), COLORS[k])))

STYLES = {
    "3d": "stylized 3D animated film, Pixar-like characters, expressive faces, soft global illumination, rich materials, cinematic depth of field, ultra sharp, 4k",
    "2d": "2D digital animation, clean sharp outlines, flat cel-shaded colors, crisp shapes, expressive faces, detailed backgrounds, sharp, 4k",
    "peint": "2D hand-painted storybook illustration, painterly brush texture, soft gouache and watercolor shading, warm earth-tone palette, soft natural light, expressive faces, detailed painted backgrounds, 4k",
    "anime": "high quality anime film, clean line art, vibrant cel shading, detailed backgrounds, sharp",
    "realiste": "photorealistic cinematic footage, natural skin and fabrics, realistic lighting, 35mm lens, shallow depth of field, film grain, ultra detailed, sharp focus, 4k",
    "cartoon": "2D cartoon style, bold outlines, flat bright colors, sharp", "pixel": "pixel art style, crisp pixels"}
ENV_DESC = {
    "ville": "busy city street: tall buildings with lit windows, cars and a bus driving on the road, traffic lights, crosswalk, shop fronts, street lamps, pedestrians and cyclists in the background",
    "village": "village square: houses with tiled roofs, a dirt road, market stalls, trees, a parked car and a bicycle",
    "champ": "wide farm field with crops in rows, a dirt road, a tractor in the distance, a farmhouse and trees under an open sky",
    "forêt": "dense forest with tall trees, a winding path, rays of light through the leaves",
    "laboratoire": "high-tech laboratory with screens, glass tubes, metal benches and glowing instruments",
    "maison": "cosy house interior: sofa, table, window with curtains, lamps, warm light",
    "plage": "sandy beach with waves, a pier and boats", "montagne": "mountain landscape with a road and a small car, snowy peaks"}
PROPS = {"walk": "walking along the road", "run": "running fast", "dance": "dancing with energetic full-body moves", "greet": "greeting each other, waving hands",
         "eat": "eating, holding food in the hand and biting", "phone": "holding a smartphone in one hand, looking at the screen and talking on the phone", "bike": "riding a bicycle, hands on the handlebars, pedaling",
         "moto": "riding a motorbike, hands gripping the handlebars, wearing a helmet", "drive": "driving a car, hands on the steering wheel, seen through the windshield", "idle": "talking expressively with natural hand gestures"}
ACTIONS = [(r"appelle|téléphon|portable|smartphone|message|sms", "phone"), (r"moto|scooter", "moto"), (r"vélo|bicyclet|pédal", "bike"), (r"voiture|conduit|volant|taxi", "drive"),
           (r"march|walk|rue|avanc|part |partir|rentre|entre", "walk"), (r"cour|run|fuit|poursuit", "run"), (r"danse|danc", "dance"), (r"salu|bonjour|rencontr|accueil", "greet"), (r"mange|repas|cuisin|boit", "eat")]
def action_of(text: str) -> str:
    for rx, a in ACTIONS:
        if re.search(rx, text or "", re.I): return a
    return "idle"
_COLW = ("black", "white", "grey", "gray", "red", "orange", "yellow", "green", "turquoise", "blue", "purple", "pink", "brown", "beige", "burgundy")
def _base_color(top: str) -> str:
    """Couleur de base du haut (utilisée par le contrôle de tenue du notebook) : « dark green sweater » -> green, « navy blue suit » -> blue."""
    return next((w for w in re.findall(r"[a-z]+", (top or "").lower()) if w in _COLW), "")
def is_robot(c: dict) -> bool: return bool(re.search(r"robot|androïde|android|\bIA\b|\bAI\b|machine|nox", c["name"] + " " + c.get("description", ""), re.I))

def character_designer(ctx: Ctx, feedback: str = "") -> list:
    story = ctx.get("story"); p = ctx.params(); w, h = 512, 640; sheets = []; tasks = []
    ctx.progress(5)
    if not feedback: ctx.put(kf_ok=False)
    for c in story["characters"]:
        kind = "robot" if is_robot(c) else "human"; pal = art.palette_for(c["name"], kind)
        for _ in range(len(art.TOP)):      # deux personnages ne portent jamais la même couleur de haut ni les mêmes cheveux (sinon on les prend pour des clones)
            if all(pal["top"] != x["palette"]["top"] and (kind == "robot" or pal["hair"] != x["palette"]["hair"]) for x in sheets): break
            pal = dict(pal); pal["top"] = art.TOP[(art.TOP.index(pal["top"]) + 1) % len(art.TOP)] if pal["top"] in art.TOP else art.TOP[0]
            if kind != "robot": pal["hair"] = art.HAIR[(art.HAIR.index(pal["hair"]) + 1) % len(art.HAIR)] if pal["hair"] in art.HAIR else art.HAIR[0]
        top, bot, hair, skin = (color_name(pal[k]) for k in ("top", "bottom", "hair", "skin"))
        gender = "" if kind == "robot" else (c.get("gender") if c.get("gender") in ("man", "woman") else SR.infer_gender(c["name"], c.get("description", ""), p.get("prompt", "")))
        beard = bool(re.search(r"barbe|moustache|beard|mustache", (c.get("description", "") + " " + p.get("prompt", "")), re.I))
        look = c.get("look") or {}      # ce que l'utilisateur a écrit (cheveux, haut, bas, âge) prime sur les couleurs choisies par l'application
        if look_skin := (c.get("look") or {}).get("skin"): skin = look_skin.replace(" skin", "")      # teint écrit par l'utilisateur (« peau noire »)
        if look.get("hair"): hair = look["hair"].replace(" hair", "")
        hair_txt = look.get("hair") or f"{hair} hair"      # v18j : « shoulder-length brown hair tied back » reste en un morceau
        age = c.get("age", 25); who_en = "a small friendly robot" if kind == "robot" else f"a {age}-year-old {gender or 'person'}"
        outfit = f"{look['top']} and {look['bottom']}" if (kind != "robot" and look.get("top") and look.get("bottom")) else f"{look.get('top') or top + (' chest plate' if kind == 'robot' else ' sweater')} and {look.get('bottom') or bot + (' legs' if kind == 'robot' else ' trousers')}"
        # ordre voulu : nom + genre, cheveux, TENUE, puis le reste (les prompts courts gardent le début : la tenue n'est jamais coupée)
        acc_ = look.get("accessory", ""); clean = gender == "man" and not beard and not re.search(r"white|grey", look.get("hair", ""))
        lock = ("clean-shaven face, no beard, no stubble, " if clean else "") + (f"always wearing {acc_}, " if acc_ else "") + ("no watch, no bracelet, " if "watch" not in acc_ else "") + ("no glasses, " if "glasses" not in acc_ else "") + ("" if re.search(r"earring|necklace|ring", acc_) else "no jewelry, ") + "hair length and style exactly as the reference"
        neg = ", ".join(x for x in ("beard, stubble" if clean else "", "wristwatch, watch, bracelet" if "watch" not in acc_ else "", "glasses" if "glasses" not in acc_ else "", "light skin, pale skin, white skin" if "dark" in look.get("skin", "") else "") if x)
        gneg = "" if kind == "robot" else ("man, male, masculine face, beard, stubble, mustache, deep jaw" if gender == "woman" else "woman, female, feminine face, long eyelashes, lipstick" if gender == "man" else "")      # seulement pour la fiche / les plans à UNE personne (jamais dans un plan à deux)
        desc_en = f"{c['name']}, {who_en}, " + ("" if kind == "robot" else f"{hair_txt}, ") + f"wearing {outfit}" + ("" if kind == "robot" else f", {skin} skin" + (f", {look['face']}" if look.get("face") else "") + (f", {acc_}" if acc_ else ""))
        sheet = {"name": c["name"], "role": c.get("role", ""), "age": c.get("age", 25), "kind": kind, "palette": pal,
                 "clothes": outfit,
                 "hair": "metal antenna" if kind == "robot" else hair_txt, "colors": [top, bot, hair, skin], "build": "compact and friendly" if kind == "robot" else ["slim", "average", "tall"][art.H(c["name"]) % 3],
                 "expressions": ["joie", "colère", "peur", "pleurs", "tristesse", "surprise", "neutre"], "particularities": c.get("description", ""),
                 "gender": gender, "gneg_en": gneg, "outfit_en": outfit, "top_color": ((look.get("top_color") or _base_color(look.get("top", "")) or top.split()[-1]) if kind != "robot" else ""), "tag_en": ", ".join(x for x in (c["name"], gender or ("robot" if kind == "robot" else ""), "" if kind == "robot" else hair_txt, "" if kind == "robot" else look.get("face", ""), "" if kind == "robot" else ("clean-shaven" if clean else ""), outfit.replace(" and ", ", "), (look.get("skin") or "") if kind != "robot" else "", look.get("accessory", "")) if x), "lock_en": "" if kind == "robot" else lock, "neg_en": "" if kind == "robot" else neg,
                 "description_en": desc_en}
        sheets.append(sheet)
        tasks.append({"id": c["name"], "kind": "character", "w": w, "h": h, "seed": art.H(c["name"]) % 10_000, "out": str(ctx.dir("characters") / f"{re.sub(r'[^\w-]', '_', c['name'])}.png"),
                      "negative": gneg + (", " if gneg else "") + "second person, two people, collage, text, watermark", "prompt": f"portrait of {sheet['description_en']}, three-quarter view, head and shoulders, one single person, plain light grey background, soft studio light, {STYLES.get(p['style'], STYLES['3d'])}", "meta": {"name": c["name"], "palette": pal, "emotion": "neutre"}})
    ctx.log(f"{len(sheets)} fiches personnages créées, génération des images de référence ({get_backend().name})…")
    res = get_backend().images(ctx, tasks)
    for s in sheets:
        a = ctx.add_asset("character", s["name"], res[s["name"]], {"character": s["name"], "palette": s["palette"]}, replace_key=s["name"]); s["ref_asset"] = a.id; s["ref_path"] = str(res[s["name"]])
    ctx.put(characters=sheets); ctx.progress(100)
    return sheets

ENV_LIGHT = {"jour": "lumière du jour, ciel dégagé", "nuit": "nuit, lumières artificielles, ciel étoilé", "crépuscule": "heure dorée, lumière orangée"}
def environment_designer(ctx: Ctx, feedback: str = "") -> list:
    story = ctx.get("story"); direction = ctx.get("direction", {}); envs = {}; tasks = []
    ctx.progress(5)
    for s in story["scenes"]:
        key = f"{s['location']}|{s.get('time', 'jour')}"
        if key not in envs:
            t, b, g, acc = art.env_palette(s.get("env_type", "ville"), s.get("time", "jour"))
            envs[key] = {"key": key, "name": s["location"], "env_type": s.get("env_type", "ville"), "time": s.get("time", "jour"), "lighting": ENV_LIGHT.get(s.get("time", "jour"), ""),
                         "setting_en": s.get("setting_en") or SR.setting_for(s.get("env_type", "ville"), s.get("location", "")), "ambience": direction.get(str(s["id"]), {}).get("mood", "calme"), "palette": ["#%02x%02x%02x" % x[:3] for x in (t, b, g, acc)], "scenes": []}
        envs[key]["scenes"].append(s["id"])
    out = list(envs.values())
    for e in out:      # v18l : une porte visible quand un plan du lieu contient une entrée ou une sortie (sinon le modèle fait traverser un mur)
        if any(plan_enters(pl.get("text", "")) for sc_ in story["scenes"] if sc_["id"] in e["scenes"] for pl in sc_.get("plans", [])) and "door" not in (e.get("setting_en") or "").lower():
            e["setting_en"] = f"{e.get('setting_en') or e['env_type']}, with a clearly visible glass entrance door on the left"
    fr_ = ctx.get("flag_runs", {}) or {}
    for e in out:      # v18m : lieu écrit « à ciel ouvert / terrasse / plein air » = décor extérieur (avant : transformé en café fermé)
        loc = (e["name"] or "").lower(); e["outdoor"] = bool(re.search(r"ciel ouvert|plein air|terrasse|ext[ée]rieur|jardin|rue |place |parc|plage", loc))
        if e["outdoor"]:
            e["setting_en"] = ("open-air restaurant terrace, small round wooden tables with white tablecloths and wicker chairs, string lights, open sky above, no walls, no ceiling, no counter"
                               + (", the Eiffel Tower clearly visible right behind the tables" if "eiffel" in loc else ""))
    for e in out:
        tasks.append({"id": e["key"], "kind": "environment", "w": 768, "h": 432, "seed": art.H(e["key"]) % 10_000 + 100_000 * int(fr_.get("e_" + e["key"], 0)),
                      "negative": ("indoor, ceiling, interior walls, counter, coffee machine, window frame, people, characters, " if e.get("outdoor") else "people, characters, ") + STYLE_NEG.get(ctx.params()["style"], STYLE_NEG["3d"]), "out": str(ctx.dir("environments") / f"{re.sub(r'[^\w-]', '_', e['key'])}.png"),
                      "prompt": f"{STYLE_SHORT.get(ctx.params()['style'], STYLE_SHORT['3d'])}, {e.get('setting_en') or e['env_type']}, {e['lighting']}, empty set without characters, wide shot", "meta": {"name": e["name"], "env_type": e["env_type"], "time": e["time"]}})
    ctx.log(f"{len(out)} décor(s) à produire")
    res = get_backend(stage="environment").images(ctx, tasks)
    for e in out:
        a = ctx.add_asset("environment", e["name"] + f" ({e['time']})", res[e["key"]], {"environment": e["key"]}, replace_key=e["key"]); e["ref_asset"] = a.id; e["ref_path"] = str(res[e["key"]])
    ctx.put(environments=out); ctx.progress(100)
    return out


def plan_shots(sc: dict, d: dict, chars: dict, is_last_scene: bool) -> list:
    """Scénario écrit par l'utilisateur : UN plan écrit = UN plan filmé (un de plus seulement si la parole dépasse ~5 s). Rien n'est inventé."""
    out, n = [], 0; plans = sc["plans"]; pd = max(3.0, min(5.0, sc.get("dur", 5 * len(plans)) / max(1, len(plans))))
    for pi, pl in enumerate(plans):
        chunks, cur, t_ = [], [], 0.0
        for l_ in pl["dialogues"]:
            d_ = est_seconds(l_["text"]) + .3
            if cur and t_ + d_ > 5.4: chunks.append(cur); cur, t_ = [], 0.0
            cur.append(l_); t_ += d_
        if cur or not chunks: chunks.append(cur)
        for ci, ls in enumerate(chunks):
            n += 1; need = max([est_seconds(x["text"]) + .9 for x in ls] or [0]); dur = round(max(pd, need), 1) if need > 5.0 or not ls else round(max(3.0, min(5.0, pd)), 1)
            shown = [c for c in pl["who"] if c in chars][:2]; spk = next((x["who"] for x in ls if x["who"] != "Narrateur"), None)
            if spk and spk in chars and spk not in shown and len(shown) < 2: shown.append(spk)
            kind = pl["kind"] if ci == 0 else "plan rapproché"
            if ls and len(shown) == 1 and kind in ("plan moyen", "plan d'ensemble") and not pl.get("outside"): kind = "plan rapproché"      # personnage qui parle seul : visage entier dans le cadre (synchro labiale impossible sur une tête coupée)
            if len(shown) > 1 and kind in ("gros plan", "plan rapproché"): kind = "plan rapproché"
            other = [c for c in (sc.get("present") or []) if c not in shown and c in chars][:1]
            out.append({"id": f"s{sc['id']}_{n}", "scene": sc["id"], "n": n, "dur": dur, "type": kind, "camera": d.get("camera", ""), "framing": d.get("framing", ""), "action": "idle", "action_en": pl.get("en") or pl["text"], "char_actions": {}, "plan_mode": True, "plan_fr": pl["text"],
                        "decor_en": "" if pl.get("outside") else sc.get("decor_en", ""), "setting_en": ("outside the entrance of a luxury restaurant in a modern African city, busy avenue, glass facade" if pl.get("outside") else sc.get("setting_en") or SR.setting_for(sc.get("env_type", "ville"), sc.get("location", ""))),
                        "emotion": pl.get("emotion") or "neutre", "characters": shown, "scene_characters": (sc.get("present") or shown)[:3], "listener": other[0] if (len(shown) == 1 and other) else None, "speaker": spk or ((ls[0]["who"]) if ls else None),
                        "lines": [{"who": x["who"], "text": x["text"], "emotion": x["emotion"], "action_en": None} for x in ls], "desc": f"{sc['title']} — {pl['text'][:90]}", "env_key": f"{sc['location']}|{sc.get('time', 'jour')}",
                        "transition": d.get("transition", "fondu enchaîné") if (pi == len(plans) - 1 and ci == len(chunks) - 1) else "coupe franche"})
    return out

def refine_actions(ctx: Ctx, shots: list, story: dict) -> int:
    """Avec un LLM distant puissant : chaque action de plan est reformulée en anglais précis (gestes, regard) en gardant TOUS les faits du scénario. Un petit modèle local n'est pas utilisé ici (les règles sont plus sûres)."""
    from .. import llm
    from . import bible
    todo = [s_ for s_ in shots if not s_.get("plan_mode")]
    if not todo or not llm.remote_available(): return 0
    brief = [{"id": s_["id"], "type": s_["type"], "personnages": s_["characters"], "emotion": s_["emotion"], "action_actuelle": s_.get("action_en") or "", "repliques": [x["text"] for x in s_["lines"]][:2]} for s_ in todo]
    out = bible.ask(ctx, "Storyboard Artist", "Pour chaque plan, réécris l'action VISIBLE en UNE phrase anglaise (max 25 mots) pour un générateur d'image/vidéo : garde tous les faits de action_actuelle, ajoute des gestes de mains, le regard vers l'interlocuteur et l'expression liés à la réplique. N'ajoute ni vêtements, ni décor, ni caméra, ni nouveau personnage. Format : {\"plans\":[{\"id\":\"s1_1\",\"en\":\"...\"}]}",
                    json.dumps(brief, ensure_ascii=False)[:6000], max_tokens=3000)
    n = 0; byid = {s_["id"]: s_ for s_ in todo}
    for d in (out or {}).get("plans", []) if isinstance(out, dict) else []:
        s_ = byid.get(str(d.get("id"))); en = str(d.get("en") or "").strip().rstrip(".")
        if s_ and 4 <= len(en.split()) <= 32 and not bible.french(en) and not re.search(r"camera|zoom|pan\b|wearing|dress|shirt|jacket", en, re.I): s_["action_en"] = en; s_["refined"] = True; n += 1
    return n


def storyboard_artist(ctx: Ctx, feedback: str = "") -> list:
    story = ctx.get("story"); direction = ctx.get("direction", {}); chars = {c["name"]: c for c in ctx.get("characters", [])}; p = ctx.params(); w, h = resolution(p["format"], "draft")
    n = len(story["scenes"]); per_scene = p["duration"] / n; shots = []
    from . import bible; bible.handoff(ctx, "Storyboard Artist")
    ctx.progress(5)
    for sc in story["scenes"]:
        if sc.get("plans"): shots += plan_shots(sc, direction.get(str(sc["id"]), {}), chars, False); continue      # scénario écrit : plans repris tels quels
        d = direction.get(str(sc["id"]), {}); lines = sc["dialogues"]
        k = max(1, min(5, math.ceil(per_scene / 5.0)))          # un plan = ~6 min de GPU quelle que soit sa durée : on vise des plans de ~5 s (le nombre de répliques ne multiplie plus les plans ; plusieurs répliques partagent un plan)
        act = action_of(sc.get("summary", "") + " " + sc.get("title", "")); sa = sc.get("actions_en") or []
        present = [n_ for n_ in (sc.get("present") or []) if n_ in chars] or [n_ for n_ in dict.fromkeys(l["who"] for l in lines) if n_ in chars] or list(chars)[:2]
        types = ["plan d'ensemble", "plan moyen", "gros plan", "plan rapproché"]
        runs = []                                                   # répliques regroupées par locuteur consécutif : un plan sur UN locuteur permet la synchro labiale
        for l_ in lines:
            if runs and runs[-1][-1]["who"] == l_["who"]: runs[-1].append(l_)
            else: runs.append([l_])
        groups = [sum(runs[i * len(runs) // k:(i + 1) * len(runs) // k], []) for i in range(k)] if len(runs) >= k else [lines[i * len(lines) // k:(i + 1) * len(lines) // k] for i in range(k)]
        gr, cur, t_ = [], [], 0.0                              # jamais plus de ~5 s de parole dans un plan (un clip Wan = 5 s) : plus de plans si la parole l'exige
        for l_ in lines:
            d_ = est_seconds(l_["text"]) + .3
            if cur and t_ + d_ > 5.4: gr.append(cur); cur, t_ = [], 0.0
            cur.append(l_); t_ += d_
        if cur: gr.append(cur)
        if len(gr) > k: groups = gr[:8]; k = len(groups)
        for j in range(k):
            ls = groups[j]; line = ls[0] if ls else None
            speakers = [n_ for n_ in dict.fromkeys(x["who"] for x in ls) if n_ in chars]
            # grammaire de plans : 1er plan de la scène = plan d'ensemble (tous les personnages) ; ensuite UN SEUL personnage à l'image, celui qui parle ; deux interlocuteurs dans le même plan = plan à deux
            if j == 0 and len(present) > 1 and k > 1: shown, typ = present[:3], ("plan moyen" if lines else "plan d'ensemble")      # scène parlée : plan moyen (visages grands), jamais un plan large où les visages deviennent minuscules
            elif len(speakers) > 1 or not speakers: shown, typ = (speakers or present)[:3], types[1]
            else: shown, typ = [speakers[0]], types[2 + (j % 2)] if k > 2 else types[1]
            # action précise du plan : celle de la réplique, sinon celle de la scène dans l'ordre du script
            a_en = next((x.get("action_en") for x in ls if x.get("action_en")), None) or (sa[j % len(sa)] if sa else None)
            if sa:      # les actions de la scène sont jouées DANS L'ORDRE du script, réparties sur les plans (chaque action une seule fois)
                if len(sa) >= k: chunk = sa[j * len(sa) // k:(j + 1) * len(sa) // k]; a_en = ", then ".join(chunk[:2])
                else: a_en = sa[j] if j < len(sa) else None       # moins d'actions que de plans : chaque action n'est jouée qu'une fois
            if a_en and re.search(r"each other|the other|two characters|hugging|shaking hands|handing|together", a_en) and len(present) > 1:
                shown, typ = present[:2], types[1]        # action à deux : les deux personnages sont dans le plan
            ca_all = sc.get("char_actions") or {}      # actions PAR PERSONNAGE (« Karim l'écoute, les bras croisés » ne devient plus un geste de Sophie)
            if j == k - 1 and k > 1 and len(present) > 1 and sc.get("mutual"): shown, typ = present[:2], types[1]      # scène « à deux » (ils se serrent la main, se sourient) : le dernier plan garde les deux personnages
            char_acts = {c_: v[j % len(v)] for c_, v in ca_all.items() if c_ in shown and v}
            if len(shown) > 1: char_acts = SR.separate_poses(char_acts)      # jamais deux personnages bras croisés dans le même plan
            kind = next((k for k, en in SR.ACTIONS_KIND if en == a_en), None) if a_en else None
            other = [n_ for n_ in present if n_ not in shown][:1]
            need = max([est_seconds(x["text"]) + .9 for x in ls] or [0]); dur = round(min(5.0, max(3.0, per_scene / k)) if need <= 5.0 else need, 1) if need <= 5.0 else round(need, 1)
            emo = (line or {}).get("emotion") if line and line["emotion"] != "neutre" else d.get("dominant_emotion", "neutre")
            shots.append({"id": f"s{sc['id']}_{j + 1}", "scene": sc["id"], "n": j + 1, "dur": dur, "type": typ, "camera": d.get("camera", ""), "framing": d.get("framing", ""),
                          "action": kind or (act if j == 0 or act != "idle" else "idle"), "action_en": a_en, "char_actions": char_acts, "decor_en": sc.get("decor_en", ""), "setting_en": sc.get("setting_en") or SR.setting_for(sc.get("env_type", "ville"), sc.get("location", "")), "emotion": emo or "neutre", "characters": shown, "scene_characters": present[:3], "listener": other[0] if other else None, "speaker": (line or {}).get("who"),
                          "lines": [{"who": x["who"], "text": x["text"], "emotion": x["emotion"], "action_en": x.get("action_en")} for x in ls], "desc": f"{sc['title']} — {sc['summary'][:90]}", "env_key": f"{sc['location']}|{sc.get('time', 'jour')}", "transition": d.get("transition", "fondu enchaîné") if j == k - 1 else "coupe franche"})
    nc = diversify_shots(shots, chars)
    if nc: ctx.log(f"Rythme visuel : {nc} plan(s) sans le personnage principal (réaction de l'interlocuteur ou décor), la voix continue hors champ", "info")
    total = sum(s["dur"] for s in shots)
    if any(s_.get("plan_mode") for s_ in shots): pass      # durées du scénario respectées
    elif total > p["duration"] * 1.12:  # ajuste sans couper la parole
        f = p["duration"] / total
        for s in shots: s["dur"] = round(max(s["dur"] * f, max([est_seconds(x["text"]) + .9 for x in s["lines"]] or [2.5]), 2.5), 1)
    elif total < p["duration"] * .9:
        f = p["duration"] / total
        for s in shots: s["dur"] = round(s["dur"] * f, 1)
    envs = {e["key"]: e for e in ctx.get("environments", [])}
    tasks = []
    for i, s in enumerate(shots):
        e = envs.get(s["env_key"], {}); s["env_type"] = e.get("env_type", "ville"); s["time"] = e.get("time", "jour")
        tasks.append({"id": s["id"], "kind": "storyboard", "w": 480, "h": int(480 * h / w), "seed": art.H(s["id"]) % 10_000, "out": str(ctx.dir("storyboard") / f"{s['id']}.png"), "prompt": s["desc"],
                      "meta": {"env_type": s["env_type"], "time": s["time"], "camera": s["camera"], "action": s["action"], "speaker": s["speaker"], "label": f"{s['scene']}.{s['n']}", "type": s["type"], "dur": s["dur"],
                               "chars": [{"name": c, "palette": chars[c]["palette"], "emotion": s["emotion"], "action": s["action"]} for c in (s.get("scene_characters") or s["characters"]) if c in chars]}})
    ctx.log(f"{len(shots)} plans ({sum(s['dur'] for s in shots):.0f}s) — génération des images de storyboard")
    res = get_backend(stage="storyboard").images(ctx, tasks)
    for s in shots:
        a = ctx.add_asset("storyboard", f"Plan {s['scene']}.{s['n']}", res[s["id"]], {"shot": s["id"]}, replace_key=s["id"]); s["frame_asset"] = a.id
    got = refine_actions(ctx, shots, story)
    if got: ctx.log(f"Storyboard Artist : {got} action(s) affinée(s) par le LLM, faits du scénario conservés")
    ctx.put(shots=shots); ctx.progress(100)
    return shots

TYPE_EN = {"plan d'ensemble": "wide establishing shot", "plan moyen": "medium shot, people framed from the waist up, faces large and clearly visible", "gros plan": "close-up, head and shoulders, face large and sharp", "plan rapproché": "medium close-up, chest up, face large and sharp"}
STYLE_SHORT = {"3d": "stylized 3D animated film", "2d": "2D animation, clean outlines, flat colors", "peint": "2D painted illustration, painterly, warm light", "anime": "anime film, clean line art", "realiste": "photorealistic cinematic photo", "cartoon": "2D cartoon, bold outlines", "pixel": "pixel art"}
STYLE_NEG = {"3d": "flat 2d drawing, vector art, line drawing, sketch, photo, photograph, pixel art", "2d": "photorealistic, realistic photo, 3d render, CGI, depth of field, realistic skin texture",
             "peint": "photorealistic, 3d render, CGI, flat vector, photo", "anime": "photorealistic, 3d render, western cartoon, photo", "realiste": "cartoon, illustration, drawing, 3d render, anime, painting",
             "cartoon": "photorealistic, 3d render, CGI, photo, realistic", "pixel": "photorealistic, 3d render, smooth shading, photo"}
def style_lock(style: str) -> str: return f"Rendering style is always {STYLE_SHORT.get(style, STYLE_SHORT['3d'])}: characters, background, vehicles and objects all keep this exact style, never a different one."

def diversify_shots(shots: list, chars: dict) -> int:
    """v18o : le héros n'est plus dans chaque plan. Après deux plans de suite sur le même personnage seul, le suivant montre soit l'interlocuteur (plan de réaction, voix hors champ), soit le décor vide (plan d'établissement, voix hors champ)."""
    n = 0; streak = 0; last = None
    for s in shots:
        if s.get("plan_mode"): last, streak = None, 0; continue
        ch = s["characters"]
        if len(ch) == 1 and ch[0] == last: streak += 1
        else: streak = 0 if len(ch) == 1 else 0
        last = ch[0] if len(ch) == 1 else None
        if len(ch) == 1 and streak >= 2:
            other = [c for c in (s.get("scene_characters") or []) if c != ch[0] and c in chars]
            if other and n % 2 == 0: s["characters"] = [other[0]]; s["type"] = "plan rapproché"; s["listener"] = ch[0]; s["action_en"] = "listening, reacting with a small natural expression, mouth closed"; s["char_actions"] = {}; s["cutaway"] = "reaction"
            else: s["characters"] = []; s["type"] = "plan d'ensemble"; s["listener"] = None; s["action_en"] = "gentle ambient motion only"; s["char_actions"] = {}; s["cutaway"] = "setting"
            s["action"] = "idle"; n += 1; last, streak = None, 0
    return n

def _words(t: str, n: int) -> str:
    """Garde des morceaux entiers (séparés par des virgules) jusqu'à n mots, sans couper une expression en deux."""
    out, cnt = [], 0
    for part in str(t).replace(";", ",").split(","):
        w = len(part.split())
        if out and cnt + w > n: break
        out.append(part.strip()); cnt += w
    return ", ".join(x for x in out if x)

GESTURES = ["nodding slightly, one open palm gesturing while speaking", "leaning forward, raising one eyebrow, expressive hand gesture", "shrugging shoulders, tilting the head", "touching the chin while thinking, then speaking",
            "pointing a finger to make a point, intense eye contact", "hands spread apart, shaking the head slowly", "placing a hand on the chest, sincere expression", "turning the head toward the other person, small smile"]
STATIC_CAM = "fixed locked-off tripod shot: the subject stays at the same distance from the camera and keeps the same size in the frame from the first to the last frame, the framing stays identical and steady; only the people's bodies and the environment move"
CAMERA_MOVES = [STATIC_CAM]      # caméra TOUJOURS stable (demande utilisateur) : seuls les personnages bougent
BODY_OK = "each person has a complete, natural human body: head, neck, two arms, two hands with five fingers each, torso, two legs, all limbs attached, visible and sharp, correct proportions"
ONE_FRAME = "one single cinematic frame of one single moment, no collage, no grid, no split screen, no character sheet, no model sheet, no turnaround, no repeated figures"

ENTER_RX = re.compile(r"\b(entre|entrent|arrive|arrivent|sort|sortent|pousse la porte|ouvre la porte|enters?|walks? in|arrives?|exits?|leaves?|comes? in)\b", re.I)
def plan_enters(txt: str) -> bool:
    """Le plan contient une entrée ou une sortie : la consigne « personne n'entre » doit être levée et la porte doit exister dans le décor."""
    return bool(ENTER_RX.search(txt or ""))

_CALM_DROP = (r"while talking with natural hand gestures", r"with natural hand gestures", r"with expressive hand gestures?", r"expressive hand gestures?", r"talking expressively", r"gesturing with (?:both|one) hands?", r"expressive arms", r"lively gestures",
              r"sharp gestures", r"energetic(?:ally)?", r"full-body moves", r"arms and legs moving to the rhythm", r"intense eye contact", r"waving hands", r"open palm gesturing", r"expressive facial reactions", r"big gestures?")
def _calm(text: str) -> str:
    """Retire les consignes de gestes larges : Wan à 4 étapes les exécute à l'excès (Marc agitait les deux bras)."""
    out = text or ""
    for rx in _CALM_DROP: out = re.sub(r",?\s*(?:and\s+)?" + rx, "", out, flags=re.I)
    return re.sub(r"\s{2,}", " ", re.sub(r"\s+,", ",", out)).strip(" ,;") or "standing still, breathing, blinking"

def prompt_engineer(ctx: Ctx, feedback: str = "") -> dict:
    shots = ctx.get("shots"); chars = {c["name"]: c for c in ctx.get("characters", [])}; envs = {e["key"]: e for e in ctx.get("environments", [])}; p = ctx.params(); prompts = {}
    from . import bible; bible.handoff(ctx, "Prompt Engineer")
    ctx.progress(5)
    style = STYLES.get(p["style"], STYLES["3d"]); scn = {str(x["id"]): x for x in (ctx.get("story") or {}).get("scenes", [])}
    for i, s in enumerate(shots):
        e = envs.get(s["env_key"], {})
        if not s["characters"]:      # v18o : plan sans personnage (décor / établissement) : aucune référence de visage, aucun humain
            pl_ = s.get("setting_en") or ENV_DESC.get(e.get("env_type", ""), e.get("env_type", "")); dec_ = s.get("decor_en") or ""
            if dec_: pl_ = f"{pl_}, with {dec_}"
            st_ = STYLE_SHORT.get(p["style"], STYLE_SHORT["3d"])
            prompts[s["id"]] = {"keyframe": " ".join(f"{st_}, empty scene, no people, {_words(pl_, 14)}, wide shot, single frame".split()[:50]),
                                "positive": f"No people anywhere in the frame, empty scene. Wide establishing shot of {pl_}. Lighting: {e.get('lighting', '')}. Only gentle ambient motion (leaves, clouds, light); nothing else moves. Camera: {STATIC_CAM}. " + style_lock(p["style"]),
                                "negative": "person, people, human, face, hands, crowd, characters, text, " + STYLE_NEG.get(p["style"], STYLE_NEG["3d"])}
            ctx.progress(5 + 90 * (i + 1) / len(shots)); continue
        cd = "; ".join(chars[c]["description_en"] for c in s["characters"] if c in chars)
        act = s.get("action_en") or PROPS.get(s["action"], PROPS["idle"])
        if not s.get("action_en") and s["action"] == "idle": act = ("listening attentively, subtle nods, blinking" if not s["lines"] else GESTURES[i % len(GESTURES)])
        elif s["lines"] and not re.search(r"talk|speak|sing|shout|phone", act): act += ", while talking with natural hand gestures"
        ca = s.get("char_actions") or {}
        if ca:      # chaque personnage fait SON geste ; un personnage sans geste écrit écoute / réagit
            act = "; ".join(f"{c_} is {ca[c_]}" if c_ in ca else f"{c_} is listening and reacting naturally" for c_ in s["characters"]) if len(s["characters"]) > 1 else ca.get(s["characters"][0], act)
            if s["lines"] and len(s["characters"]) == 1 and not re.search(r"talk|speak|explain|answer|ask", act): act += ", while talking"
        lg = "" if (s.get("plan_mode") or s.get("refined")) else SR.line_gesture(" ".join(x.get("text", "") for x in s["lines"])) if s["lines"] else ""
        if lg and len(s["characters"]) == 1 and not s.get("char_actions"): act = lg + ", while talking"       # le geste suit ce que dit la phrase
        elif lg and s["lines"]:
            sp_ = s["lines"][0]["who"]
            if sp_ in s["characters"] and len(s["characters"]) > 1: act = f"{sp_} is {lg}; " + "; ".join(f"{c_} is listening, standing relaxed" for c_ in s["characters"] if c_ != sp_)
        decor = s.get("decor_en") or ""
        place = s.get("setting_en") or ENV_DESC.get(e.get("env_type", ""), e.get("env_type", ""))
        if decor: place = f"{place}, with {decor}"      # le décor écrit par l'utilisateur est répété dans CHAQUE plan du lieu
        emo = SR.EMO_BODY.get(s["emotion"], SR.EMO_BODY["neutre"])
        follow = s["action"] in ("walk", "run", "bike", "moto", "drive")
        cam = STATIC_CAM
        speak = " The speaking character's mouth moves in sync with speech, natural lip movements. When the line is finished the mouth closes and stays closed, lips together, face calm and still." if s["lines"] else ""
        if s["lines"] and len(s["characters"]) == 1: speak += " The face is turned toward the camera, fully visible and well lit, mouth clearly visible, never hidden by a hand or turned away. The whole head is inside the frame with free space above the hair, never cropped."
        solo = len(s["characters"]) == 1
        who_only = (f"Exactly ONE person is visible in the frame: {s['characters'][0]}, alone in the shot" + (f" (the other character {s['listener']} is off-screen, at most the edge of a shoulder)" if s.get("listener") else "") + ". ") if solo else (f"Exactly {len(s['characters'])} different people are visible, clearly distinct from each other: {', '.join(s['characters'])}. " if len(s["characters"]) > 1 else "")
        # v18k : prompt de CLIP calme (docs Wan 2.2 : 80-120 mots, nombre exact de personnes, décor, caméra, actions en petites étapes, LIMITES du mouvement écrites en positif — à 4 étapes / guidance 0 les prompts négatifs n'ont aucun effet)
        calm_act = _calm(act)
        if s["lines"] and not re.search(r"speak|talk|say|answer|explain", calm_act): calm_act += ", speaking"
        if s["lines"] and not s.get("action_en") and not ca and len(s["characters"]) == 1: calm_act = f"{s['characters'][0]} speaks to the camera with small natural head and lip movements, hands resting"
        face_emo = ", ".join(emo.split(",")[:2])
        lmk = next((m_ for m_ in ("Eiffel Tower",) if "eiffel" in " ".join(str(x.get("location", "")) for x in (ctx.get("story") or {}).get("scenes", []) if str(x["id"]) == str(s["scene"])).lower()), "")      # v18m : le monument cité par le lieu est répété dans CHAQUE plan (même taille, même style)
        tags = "; ".join(f"{c_}: {chars[c_].get('tag_en') or _words(chars[c_]['description_en'], 14)}" for c_ in s["characters"] if c_ in chars)
        pos_lock = "; ".join(f"{c_} stays " + ("seated" if re.search(r"sit|seated", (ca.get(c_, "") + " " + act).lower()) else "in place") for c_ in s["characters"][:2] if c_ in chars) if not follow else ""
        enters = plan_enters(s.get("desc", "") + " " + act)
        motion = ("Motion limits: only small, slow, natural movements; hands stay close to the body or resting; no large arm gestures; "
                  + (f"{s['characters'][0]} walks in through the visible entrance door and stops, no one else enters; the door stays where it is; " if enters and s["characters"] else "nobody enters or leaves the frame; ")
                  + "the camera does not move and the framing never changes" + (f"; {pos_lock}" if pos_lock and not enters else "") + ".")
        en = (f"{who_only}{TYPE_EN.get(s['type'], s['type'])}, {s.get('framing') or ''}. Setting: {place}. Lighting: {e.get('lighting', '')}. Characters: {tags}. "
              f"Action: {calm_act}. Face: {face_emo}. Camera: {cam}. {motion} Hands rest on the table or close to the body; no other hands or people appear at the edges of the frame{(', the ' + lmk + ' stays in the background, same size and style') if lmk else ''}. {scn.get(str(s.get('scene')), {}).get('previous_en', '')}{speak} {STYLE_SHORT.get(p['style'], STYLE_SHORT['3d'])}.")
        outfits = "; ".join(f"{c}: {chars[c]['outfit_en']}, {chars[c]['hair']}" for c in s["characters"] if c in chars and chars[c].get("outfit_en"))
        cons = (style_lock(p["style"]) + " Keep each character's face, hair, clothes and colors identical to the start image; same location and lighting. "
                + (f"Outfits never change: {outfits}. " if outfits else ""))
        # Prompt d'IMAGE CLÉ : le texte d'un encodeur CLIP est coupé à ~77 mots-pièces, donc les PERSONNAGES et l'action passent en premier (sinon l'image sort sans personne)
        npers = len(s["characters"])
        sides = ["on the left", "on the right"] if npers == 2 else ["", ""]      # position fixe : le notebook applique la référence de chacun sur sa moitié de l'image (masques IP-Adapter)
        who = "; ".join(((chars[c].get("tag_en") or _words(chars[c]["description_en"], 18 if npers == 1 else 12)) + (f" {sides[k]}" if sides[k] else "")) for k, c in enumerate(s["characters"][:2]) if c in chars) or "a person"
        kf = " ".join(f"{'one person alone, ' if len(s['characters']) == 1 else ''}{who}{'' if len(s['characters']) == 1 else f', exactly {npers} people'}, {('standing in the open entrance doorway' if enters else '') or _words(act if not ca else ('; '.join(' '.join(ca[c_].split()[:4]) for c_ in s['characters'] if c_ in ca) or act), 9 if ca else 6)}, {', '.join(emo.split(',')[:1])}, in {(e.get('env_type') or 'room') + ': ' + decor if decor else _words(place, 5)}, {TYPE_EN.get(s['type'], s['type']).split(',')[0]}, {STYLE_SHORT.get(p['style'], STYLE_SHORT['3d'])}, single frame".split()[:50]); kf = STYLE_SHORT.get(p['style'], STYLE_SHORT['3d']) + ", " + kf; kf = kf.replace(', single frame', f', {lmk} in the background, single frame') if lmk and lmk.lower() not in kf.lower() else kf      # v18l : style EN PREMIER (la fin du prompt est coupée) ; SDXL/CLIP coupe à 77 tokens (la journal v17 : « truncated ») : décor et plan AVANT le style, le plus important d'abord
        worn = " ".join(chars[c].get("outfit_en", "") for c in s["characters"] if c in chars).lower()
        not_worn = ", ".join(w_ for w_ in ("jacket", "open jacket", "cardigan", "blazer", "hoodie", "coat", "vest", "polo shirt", "dress") if w_.split()[-1] not in worn)      # SDXL ajoute des vestes : on les interdit si la tenue n'en a pas
        prompts[s["id"]] = {"keyframe": kf, "positive": en + " " + cons, "negative": (not_worn + ", " if not_worn else "") + (SR.decor_negatives(decor) + ", " if SR.decor_negatives(decor) else "") + "".join(chars[c].get("neg_en", "") + ", " for c in s["characters"] if c in chars and chars[c].get("neg_en")) + ("arms intertwined, merged arms, overlapping arms, fused bodies, " if len(s["characters"]) > 1 else (chars[s["characters"][0]].get("gneg_en", "") + ", " if s["characters"] and s["characters"][0] in chars and chars[s["characters"][0]].get("gneg_en") else "")) + "floating hand, extra hands, extra arms, hand entering the frame, partial face at the frame edge, cropped second person at the border, different clothes, changed outfit, text, letters, words, writing, caption, subtitles, signature, watermark, logo, camera movement, zoom, pan, tilt, shaky camera, dolly, collage, grid, split screen, character sheet, model sheet, turnaround, multiple views, same person repeated, repeated figure, crowd of clones, many copies of the same person, cropped head, head out of frame, face cut by the frame edge, missing arm, missing hand, missing leg, missing limbs, amputee, no hands, fused fingers, extra limbs, extra legs, mutated hands, bad anatomy, cropped body parts, floating head, disembodied head, extra heads, deformed face, asymmetrical eyes, wrong location, a different place, empty scene without people, static pose, blurry, deformed hands, extra fingers, extra characters, two identical people, duplicate person, clone, twin, headless body, extra head, extra arms, fused bodies, changing outfit, text, watermark, low quality", "fr": s["desc"], "duration": s["dur"]}
        prompts[s["id"]]["negative"] += ", " + STYLE_NEG.get(p["style"], STYLE_NEG["3d"])      # v18o : le style choisi (2D/3D…) vaut aussi pour les décors, véhicules et objets
        ctx.progress(5 + 90 * (i + 1) / len(shots))
    ctx.put(prompts=prompts); ctx.log(f"{len(prompts)} prompts construits (description exacte des personnages, décor, style, action, caméra, cohérence)"); ctx.progress(100)
    return prompts
