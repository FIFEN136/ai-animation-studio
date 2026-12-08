"""Lecteur de SCÉNARIO ÉCRIT (v18f).

Reconnaît un texte déjà écrit comme :
    # TITRE
    ## ENVIRONNEMENT GÉNÉRAL ... **Personnages principaux :** - Vieil homme : environ 70 ans, peau noire ...
    ## SCÈNE 1 – L'ARRIVÉE (0:00 – 0:20)
    **ENVIRONNEMENT :** ...   **PLAN 1 :** ...   **VIEIL HOMME :** réplique   **NARRATEUR :** ...
et en fait l'histoire SANS RIEN INVENTER : scènes, plans, répliques (mot pour mot), personnages, décor, durées.
"""
from __future__ import annotations
import re
from . import script_rules as SR

HDR = re.compile(r"^\s*#{0,4}\s*\**\s*SC[ÈE]NE\s*(\d+)\s*[–—\-:.]\s*(.*?)\s*\**\s*$", re.I)
TIME = re.compile(r"\(\s*(\d+):(\d{2})\s*[–—\-]\s*(\d+):(\d{2})\s*\)")
MARK = re.compile(r"^\s*\*{0,2}\s*([A-ZÀ-ÖØ-Ý][A-ZÀ-ÖØ-Ý' \-]{1,40}?|PLAN\s*\d+)\s*:\s*\*{0,2}\s*(.*?)\s*$")
BULLET = re.compile(r"^\s*[-•*]\s+\**([^:*]{2,40}?)\**\s*:\s*(.+)$")
NOT_SPEAKER = {"ENVIRONNEMENT", "ENVIRONNEMENT GÉNÉRAL", "DESCRIPTION", "LIEU PRINCIPAL"}


def is_screenplay(text: str) -> bool:
    t = text or ""
    heads = [l for l in t.splitlines() if HDR.match(l)]
    marks = [m for m in (MARK.match(l) for l in t.splitlines()) if m and (m.group(1).upper().startswith("PLAN") or m.group(1) not in NOT_SPEAKER)]
    return len(heads) >= 2 and len(marks) >= 3


# ---------- personnages ----------
SYN = {"vieil homme": r"vieil homme|vieillard|monsieur diallo|diallo", "jeune homme": r"jeune homme", "directeur": r"directeur|homme en costume bleu marine", "serveur": r"serveur|serveuse"}
EN_NAME = {"vieil homme": "the old man", "jeune homme": "the young man", "directeur": "the manager", "serveur": "the waiter"}
SKIN = [(r"peau noire|peau foncée|peau ébène", "dark brown skin"), (r"peau (?:très )?claire|peau blanche", "light skin"), (r"peau métisse|peau mate", "tan skin")]
HAIR = [(r"cheveux blancs", "white"), (r"cheveux gris", "grey"), (r"cheveux noirs", "black"), (r"cheveux courts", "short black"), (r"chauve|crâne rasé", "shaved")]
CLOTH = [(r"costume noir", ("black suit", "black trousers")), (r"costume bleu marine", ("navy blue suit", "navy blue trousers")), (r"uniforme blanc et noir", ("white shirt with black vest", "black trousers")),
         (r"vêtements simples", ("simple plain worn shirt", "simple worn trousers"))]
ACC = [(r"montre de luxe", "luxury wristwatch"), (r"chaussures usées", "worn shoes"), (r"lunettes", "glasses"), (r"cravate", "tie")]


COLORS = {"noir": "black", "noire": "black", "noirs": "black", "blanc": "white", "blanche": "white", "blancs": "white", "gris": "grey", "grise": "grey", "rouge": "red", "bleu": "blue", "bleue": "blue", "vert": "green", "verte": "green",
          "jaune": "yellow", "orange": "orange", "rose": "pink", "violet": "purple", "violette": "purple", "marron": "brown", "beige": "beige", "bordeaux": "burgundy", "kaki": "green", "turquoise": "turquoise"}
HAIR_COL = {"noirs": "black", "noir": "black", "bruns": "brown", "brun": "brown", "châtains": "brown", "chatains": "brown", "châtain": "brown", "blonds": "blond", "blond": "blond", "blondes": "blond", "roux": "red", "rousses": "red",
            "gris": "grey", "blancs": "white", "blanc": "white", "marron": "brown", "bruns foncés": "dark brown"}
TOPS = {"pull-over": "sweater", "pull": "sweater", "chemise": "shirt", "t-shirt": "t-shirt", "tee-shirt": "t-shirt", "veste": "jacket", "blouse": "blouse", "polo": "polo shirt", "gilet": "cardigan", "sweat": "sweatshirt",
        "manteau": "coat", "costume": "suit", "débardeur": "tank top", "robe": "dress", "chandail": "sweater"}
BOTTOMS = {"jeans": "jeans", "jean": "jeans", "pantalon": "trousers", "jupe": "skirt", "short": "shorts", "legging": "leggings"}
_GARM = "|".join(sorted(list(TOPS) + list(BOTTOMS), key=len, reverse=True))
_COL = "|".join(sorted(COLORS, key=len, reverse=True))
GARM_RX = re.compile(r"\b(" + _GARM + r")\b(?:\s+(?:en\s+\w+\s+)?(" + _COL + r")(?:\s+(foncée?|claire?|marine|vif|vive))?)?", re.I)


def _color_en(c: str, mod: str = "") -> str:
    base = COLORS.get((c or "").lower(), ""); m = (mod or "").lower()
    if m == "marine": return "navy blue"
    if m.startswith("fonc"): return f"dark {base}".strip()
    if m.startswith("clair"): return f"light {base}".strip()
    return base


def parse_outfit(low: str) -> dict:
    """« pull vert foncé et jean » -> haut « dark green sweater », bas « blue jeans » ; « chemise blanche et veste grise » -> « white shirt under a grey jacket »."""
    tops, bots = [], []
    for m in GARM_RX.finditer(low):
        g = m.group(1).lower(); col = _color_en(m.group(2), m.group(3))
        if g in BOTTOMS:
            en = BOTTOMS[g]; col = col or ("blue" if en == "jeans" else "")
            bots.append(f"{col} {en}".strip())
        else: tops.append(f"{col} {TOPS[g]}".strip())
    out = {}
    if tops:
        out["top"] = tops[0] if len(tops) == 1 else f"{tops[0]} under a {tops[1]}"
        out["top_color"] = next((w for w in tops[0].split() if w in set(COLORS.values()) | {"blue"}), "")
        if "dress" in out["top"]: out["bottom"] = ""
    if bots: out["bottom"] = bots[0]
    return out


def _hair(low: str) -> str:
    m = re.search(r"cheveux\s+([^,.;]+)", low)
    if not m: return ""
    seg = m.group(1); col = next((en for fr, en in sorted(HAIR_COL.items(), key=lambda kv: -len(kv[0])) if re.search(r"\b" + fr + r"\b", seg)), "")
    ln = "long" if re.search(r"\blongs?\b", seg) and "mi-long" not in seg else "shoulder-length" if re.search(r"mi-?longs?", seg) else "short" if re.search(r"courts?", seg) else ""
    st = [en for rx, en in ((r"attach|queue", "tied back"), (r"boucl|fris", "curly"), (r"raides?|lisses?", "straight"), (r"ondul", "wavy")) if re.search(rx, seg)]
    if not col and ln == "short": col = "black"
    return (" ".join(x for x in (ln, col) if x) + " hair" + (" " + ", ".join(st) if st else "")).strip() if (col or ln or st) else ""


def _look(desc: str, name: str) -> dict:
    low = desc.lower(); look = {}
    m = re.search(r"(\d{2})\s*ans", low)
    if m: look["age"] = int(m.group(1))
    g = SR.infer_gender(name, desc)       # v18j : le genre n'est plus « homme » par défaut (Léa était dessinée en homme) ; inconnu -> vide + avertissement du Story Writer
    if re.search(r"\b(femme|fille|serveuse|dame)\b", name.lower() + " " + low) and not re.search(r"\bhomme\b", name.lower()): g = "woman"
    look["gender"] = g
    for rx, en in SKIN:
        if re.search(rx, low): look["skin"] = en; break
    if re.search(r"chauve|crâne rasé", low): look["hair"] = "shaved head"
    else:
        h = _hair(low)
        if h: look["hair"] = h
        else:
            for rx, en in HAIR:
                if re.search(rx, low): look["hair"] = f"{en} hair"; break
    for rx, (t, b) in CLOTH:
        if re.search(rx, low): look["top"], look["bottom"] = t, b; break
    else: look.update({k: v for k, v in parse_outfit(low).items() if v})
    acc = [en for rx, en in ACC if re.search(rx, low)]
    me = re.search(r"boucles? d'oreilles?(?:\s+(" + _COL + r"|dorées?|argentées?))?", low)
    if me: acc.append(f"{'small ' if 'petite' in low[max(0, me.start() - 12):me.start()] else ''}{({'doré': 'gold', 'dorée': 'gold', 'dorées': 'gold', 'argentée': 'silver', 'argenté': 'silver', 'argentées': 'silver'}.get((me.group(1) or '').lower()) or COLORS.get((me.group(1) or '').lower(), '')).strip()} earring".replace("  ", " ").strip())
    if re.search(r"\bcollier\b", low): acc.append("necklace")
    if acc: look["accessory"] = ", ".join(dict.fromkeys(acc))
    face = []
    mf = re.search(r"visage\s+(ovale|rond|carré|allongé|fin|anguleux)", low)
    if mf: face.append({"ovale": "oval", "rond": "round", "carré": "square", "allongé": "long", "fin": "slim", "anguleux": "angular"}[mf.group(1)] + " face")
    my = re.search(r"yeux\s+(" + _COL + r"|verts?|bleus?|noirs?|marrons?|noisette)", low)
    if my: face.append(f"{COLORS.get(my.group(1).rstrip('s') if my.group(1).rstrip('s') in COLORS else my.group(1), 'hazel')} eyes")
    mb = re.search(r"barbe\s+(courte|longue|fournie)|moustache", low)
    if mb: face.append({"courte": "short beard", "longue": "long beard", "fournie": "full beard"}.get(mb.group(1) or "", "mustache"))
    if re.search(r"visage marqué|ride", low): face.append("deeply wrinkled, weathered face")
    if face: look["face"] = ", ".join(face)
    return look


def _alias_rx(name: str) -> str:
    return SYN.get(name.lower(), re.escape(name.lower()))


# ---------- analyse ----------
def parse(text: str) -> dict:
    lines = (text or "").replace("\r", "").split("\n"); title = ""; intro, scenes = [], []; cur = None; plan = None; dlg = None; mode = "intro"
    def new_plan(t=""):
        nonlocal plan, dlg
        plan = {"text": t, "dialogues": []}; cur["plans"].append(plan); dlg = None
    for raw in lines:
        l = raw.rstrip()
        if re.match(r"^\s*-{3,}\s*$", l): dlg = None; mode = "after" if cur else mode; continue
        if not title and re.match(r"^\s*#\s+\S", l) and not HDR.match(l): title = re.sub(r"^\s*#\s+", "", l).strip(); continue
        h = HDR.match(l)
        if h:
            tm = TIME.search(h.group(2)); name = TIME.sub("", h.group(2)).strip(" –-—")
            dur = (int(tm.group(3)) * 60 + int(tm.group(4))) - (int(tm.group(1)) * 60 + int(tm.group(2))) if tm else 0
            cur = {"id": len(scenes) + 1, "title": name or f"Scène {h.group(1)}", "dur": dur, "env": "", "plans": [], "t0": (int(tm.group(1)) * 60 + int(tm.group(2))) if tm else None}
            scenes.append(cur); plan = None; dlg = None; mode = "scene"; continue
        if cur is None: intro.append(l); continue
        m = MARK.match(l)
        if m and not l.lstrip().startswith(("- ", "• ")):
            key = m.group(1).strip(); rest = m.group(2).strip()
            if key.upper().startswith("PLAN"): new_plan(rest); mode = "plan"; continue
            if key.upper() in NOT_SPEAKER: mode = "env"; cur["env"] += (" " + rest) if rest else ""; continue
            if plan is None: new_plan("")
            dlg = {"who_raw": key, "text": rest}; plan["dialogues"].append(dlg); mode = "dlg"; continue
        if not l.strip(): continue
        if mode == "env": cur["env"] = (cur["env"] + " " + l.strip()).strip()
        elif mode == "plan" and plan is not None: plan["text"] = (plan["text"] + " " + l.strip()).strip()
        elif mode == "dlg" and dlg is not None: dlg["text"] = (dlg["text"] + " " + l.strip()).strip()
    # personnages (bullets de l'introduction sous « Personnages »)
    chars, intro_txt, sect, decor_lines = [], "\n".join(intro), "", []
    for l in intro:
        if re.search(r"personnages", l, re.I) and not BULLET.match(l): sect = "chars"; continue
        if re.search(r"^\s*(\*\*)?(description|lieu)", l, re.I) and not BULLET.match(l): sect = "decor"; continue
        b = BULLET.match(l)
        if b and sect == "chars": chars.append({"name": b.group(1).strip().capitalize() if b.group(1).isupper() else b.group(1).strip(), "desc": b.group(2).strip()})
        elif b and sect == "decor": decor_lines.append(b.group(1) + " " + b.group(2))
        elif sect == "decor" and re.match(r"^\s*[-•*]\s+(.+)", l): decor_lines.append(re.match(r"^\s*[-•*]\s+(.+)", l).group(1))
    return {"title": title, "intro": intro_txt, "chars": chars, "decor_text": " . ".join(decor_lines), "scenes": scenes}


EMO_PLAN = [(r"mépris|fronce|sourcils|brusquement|colère|sors d'ici|honte|occupe-toi", "colère"), (r"baisse (?:légèrement )?la tête|silencieux|incapable|excuses|honteu", "tristesse"),
            (r"surpris|bouche bée|attendez|stupéf", "surprise"), (r"sourit|félicit|content|heureu", "joie"), (r"peur|craint", "peur")]
def _emotion(line: str, ctx_text: str, who: str = "") -> str:
    if who == "Narrateur": return "neutre"
    low = (line + " " + ctx_text).lower()
    if re.search(r"sors d'ici|occupe-toi|honte|fais honte|pardon \?", line.lower()): return "colère"
    if re.search(r"excuses|ne savais pas", line.lower()): return "tristesse"
    if re.search(r"attendez|connaissez", line.lower()): return "surprise"
    if "!" in line and re.search(r"enfin|monsieur diallo|propriétaire", line.lower()): return "surprise"
    for rx, e in EMO_PLAN:
        if re.search(rx, low): return e
    return "neutre"


def _kind(text: str) -> str:
    t = text.lower()
    if re.match(r"\s*gros plan", t): return "gros plan"
    if re.match(r"\s*plan rapproché", t): return "plan rapproché"
    if re.match(r"\s*(plan large|vue extérieure|vue d'ensemble|plan d'ensemble)", t): return "plan d'ensemble"
    return "plan moyen"


def _who_in(text: str, chars: list, prev: list) -> list:
    low = text.lower(); found = []
    ign = re.search(r"ignore\s+(?:le |la |l')?(" + "|".join(_alias_rx(c) for c in chars) + ")", low) if chars else None
    for c in chars:
        m = re.search(r"\b(?:" + _alias_rx(c) + r")\b", low)
        if m and not (ign and re.fullmatch(_alias_rx(c), ign.group(1))): found.append((m.start(), c))
    found = [c for _, c in sorted(found)]
    # v18m : « Gros plan sur Marc. Il regarde Léa » = UN seul personnage dans le cadre (Léa n'est que nommée), jamais les deux
    m_ = re.search(r"(?:gros plan|plan rapproch\w+|plan serr\w+|close-up)\s+(?:sur|de|d')\s*(?:le |la |l')?(" + "|".join(_alias_rx(c) for c in chars) + r")\b", low) if chars else None
    if m_ and found and not re.search(r"\b(?:les deux|ensemble|tous les deux|toutes les deux)\b", low):
        one = next((c for c in chars if re.fullmatch(_alias_rx(c), m_.group(1), re.I)), found[0]); return [one]
    return found[:2] if found else (prev[:1] if prev else [])


# ---------- traduction des plans (prompts d'image en anglais) ----------
PHR = [(r"porte vitrée.*s'ouvre", "the glass door opens"), (r"entre lentement", "slowly walks in"), (r"petit sac usé", "holding a small worn bag"), (r"chaussures usées", "worn shoes walking on a shiny beige marble floor"),
       (r"assis à une table près de la baie vitrée", "sitting at a table by the large window"), (r"remarque.*regarde avec mépris", "notices the old man and stares at him with contempt"),
       (r"s'approche timidement", "timidly approaches the table"), (r"fronce les sourcils", "frowning angrily"), (r"baisse (?:légèrement )?la tête", "lowering his head sadly"),
       (r"pousse brusquement la chaise", "angrily pushing the old man's chair"), (r"arrive rapidement près de la table", "rushes to the table"), (r"se retourne brusquement", "turns around sharply, angry"),
       (r"ramasse son petit sac.*partir", "picks up his small bag, getting ready to leave"), (r"voiture noire de luxe s'arrête", "a luxury black car stops in front of the restaurant entrance"),
       (r"descend rapidement de la voiture", "steps quickly out of the car"), (r"traverse le hall", "walks through the entrance hall into the restaurant"), (r"aperçoit.*se dirige", "spots the old man and walks straight toward him"),
       (r"sourit, pensant", "smiling smugly"), (r"serre respectueusement la main", "respectfully shaking the old man's hand, ignoring the young man"), (r"se lève lentement", "slowly standing up, completely surprised"),
       (r"se retourne vers", "turns toward the young man"), (r"sourire disparaît|bouche bée", "smile gone, mouth open in shock"), (r"s'approche du vieillard", "lowering his head and approaching the old man apologetically"),
       (r"regarde calmement", "looking calmly and kindly"), (r"reste silencieux", "standing silent, unable to answer"), (r"marchant tranquillement vers la porte", "walking calmly toward the glass door"),
       (r"s'arrête quelques secondes", "stops and turns around"), (r"quitte le restaurant", "leaving the restaurant together"), (r"reste seul", "standing alone with his head down"),
       (r"clients mangent", "customers eating and chatting at their tables"), (r"ralentit.*sombre", "image slowly fading to dark")]
def fallback_en(text: str, chars: list) -> str:
    low = text.lower(); subj = next((EN_NAME.get(c.lower(), c) for c in chars[:1]), "a person")
    parts = [en for rx, en in PHR if re.search(rx, low)]
    return (subj + " " + ", ".join(parts)) if parts else f"{subj} in the luxury restaurant, {text[:80]}"


def _frenchy(t: str) -> bool:
    return len(re.findall(r"\b(le|la|les|un|une|des|du|de|est|et|qui|sur|dans|il|elle|vers)\b", t.lower())) >= 3


def translate(story: dict, ask_json) -> int:
    """Une seule requête LLM pour tous les plans ; chaque traduction est vérifiée, sinon la traduction par règles est utilisée."""
    items = [(sc["id"], k, pl) for sc in story["scenes"] for k, pl in enumerate(sc["plans"])]
    names = ", ".join(f"{c['name']} = {EN_NAME.get(c['name'].lower(), c['name'])}" for c in story["characters"])
    user = f"People: {names}.\nTranslate each shot description from French to ONE concise English sentence (max 25 words) for an image generator; say who does what, keep the objects and places.\n" + "\n".join(f"{sid}.{k + 1}: {pl['text']}" for sid, k, pl in items if pl["text"])
    out = ask_json("Reply ONLY with JSON: {\"plans\":[{\"k\":\"1.1\",\"en\":\"...\"}]}", user, "story_writer", budget=150, max_tokens=3200) if ask_json else None
    got = {}
    for d in (out or {}).get("plans", []) if isinstance(out, dict) else []:
        if isinstance(d, dict) and isinstance(d.get("en"), str) and 3 <= len(d["en"].split()) <= 45 and not _frenchy(d["en"]): got[str(d.get("k"))] = d["en"].strip()
    n = 0
    for sid, k, pl in items:
        en = got.get(f"{sid}.{k + 1}")
        if en: n += 1
        pl["en"] = en or fallback_en(pl["text"], pl["who"])
    return n


def build(text: str) -> dict:
    """Texte du scénario -> story (format interne), sans aucune invention."""
    raw = parse(text); chars = []
    for c in raw["chars"]:
        look = _look(c["desc"], c["name"])
        chars.append({"name": c["name"], "role": "Personnage", "age": look.get("age", 30), "gender": look.get("gender", ""), "description": c["desc"], "look": look})
    skins = [c["look"].get("skin") for c in chars if c["look"].get("skin")]
    if skins and len(skins) * 2 >= len(chars):      # « ville africaine » : un personnage sans teint écrit garde celui des autres
        for c in chars: c["look"].setdefault("skin", max(set(skins), key=skins.count))
    names = [c["name"] for c in chars]
    def canon(who: str) -> str:
        if who.strip().upper() == "NARRATEUR": return "Narrateur"
        for n in names:
            if n.lower() == who.strip().lower(): return n
        for n in names:
            if re.fullmatch(_alias_rx(n), who.strip().lower()): return n
        nm = who.strip().capitalize(); chars.append({"name": nm, "role": "Personnage", "age": 30, "gender": SR.infer_gender(nm), "description": nm, "look": {}}); names.append(nm); return nm
    place = SR.place_in(raw["intro"]) or SR.place_in(text); loc, typ = (place[0], place[1]) if place else ("Le lieu", "ville")
    decor = SR.decor_details(raw["decor_text"] or raw["intro"], limit=6)
    scenes = []; total = 0
    for sc in raw["scenes"]:
        prev = []; plans = []
        pls = sc["plans"] or [{"text": sc["env"], "dialogues": []}]
        if len(pls) == 1 and not pls[0]["text"]: pls[0]["text"] = sc["env"]
        for pl in pls:
            dl = [{"who": canon(d["who_raw"]), "text": d["text"].strip(), "emotion": _emotion(d["text"], pl["text"], canon(d["who_raw"]))} for d in pl["dialogues"] if d["text"].strip()]
            who = _who_in(pl["text"], names, prev) or [d["who"] for d in dl if d["who"] != "Narrateur"][:1] or prev[:1]
            sp = [d["who"] for d in dl if d["who"] != "Narrateur" and d["who"] not in who]
            who = (who + sp)[:2] if sp else who
            lw = pl["text"].lower()
            if len(names) >= 2 and len(who) == 1 and re.search(r"\b(les deux|ensemble|ils|eux|se regardent|se prennent|se tiennent|se sourient)\b|\b(?:d'|à |avec |vers |contre |près d'|face à |en face d')(?:elle|lui)\b|\blui (?:prend|tend|serre|sourit|parle|dit|touche|caresse)\b", lw):
                other = next((c for c in (prev + names) if c not in who and c in names), None)      # « Marc s'assoit en face d'elle » : l'autre personnage est dans le plan
                if other: who = (who + [other])[:2]
            elif len(names) >= 2 and len(who) == 1 and re.search(r"\b(les deux|ensemble)\b", lw):
                other = next((c for c in names if c not in who), None)
                if other: who = (who + [other])[:2]
            plans.append({"text": pl["text"], "who": who, "kind": _kind(pl["text"]), "dialogues": dl, "emotion": next((d["emotion"] for d in dl if d["emotion"] != "neutre"), _emotion("", pl["text"])),
                          "outside": bool(re.search(r"vue extérieure|voiture|devant l'entrée", pl["text"].lower()))})
            prev = who or prev
        present = list(dict.fromkeys(c for p in plans for c in p["who"]))[:4]
        dur = sc["dur"] or max(10, 5 * len(plans)); total += dur
        summ = (sc["env"] + " " + " ".join(p["text"] for p in plans)).strip()
        sp_ = SR.place_in(sc["env"]) or place
        scenes.append({"id": sc["id"], "title": sc["title"].capitalize()[:60], "summary": summ[:400], "location": sp_[0] if sp_ else loc, "env_type": sp_[1] if sp_ else typ, "setting_en": SR.setting_for(sp_[1] if sp_ else typ, sp_[0] if sp_ else loc),
                       "present": present or names[:2], "time": "jour", "dur": dur, "plans": plans, "decor_en": decor,
                       "dialogues": [d for p in plans for d in p["dialogues"]]})
    first = next((s["summary"] for s in scenes), "")
    return {"title": raw["title"] or "Scénario", "summary": first[:200], "characters": chars, "structure": {"beginning": scenes[0]["summary"][:200], "development": scenes[len(scenes) // 2]["summary"][:200], "conclusion": scenes[-1]["summary"][:200]},
            "scenes": scenes, "duration": total, "decor_en": decor}


def sync_plans(story: dict) -> None:
    """Après une modification manuelle des répliques d'une scène (éditeur de scénario) : les plans reprennent les répliques modifiées, dans le même ordre."""
    for sc in story.get("scenes", []):
        pls = sc.get("plans")
        if not pls: continue
        ds = list(sc.get("dialogues", [])); counts = [len(p["dialogues"]) for p in pls]
        for p_, c in zip(pls, counts): p_["dialogues"], ds = ds[:c], ds[c:]
        if ds: pls[-1]["dialogues"] += ds


# ---- v18k : contrôle du scénario écrit avant production ----
HARD_ACTIONS = [(r"\bentre(?:nt)?\b|\bentrent\b|\bsort(?:ent)?\b|\bs'en va\b|\barrive(?:nt)?\b", "entrée/sortie du cadre"), (r"\bs'assoi(?:t|ent)\b|\bse lève(?:nt)?\b|\bse leve(?:nt)?\b", "changement de posture"),
                (r"prend(?:s|ent)? (?:la|sa|leur) main|\bs'embrasse|\bse serre(?:nt)? dans les bras|\bse prennent", "contact physique"), (r"\brient ensemble\b|\bdansent?\b|\bcourt|\bcourent\b|\bmarche(?:nt)?\b", "mouvement large ou synchronisé")]
def lint(story: dict) -> list:
    """Actions difficiles pour un modèle vidéo local (plan de 3-5 s) : avertit et propose de couper en deux plans (état de départ / état d'arrivée)."""
    out = []
    for sc in story.get("scenes", []):
        for k, pl in enumerate(sc.get("plans", []), 1):
            t = (pl.get("text") or "").lower()
            for rx, what in HARD_ACTIONS:
                if re.search(rx, t):
                    out.append({"scene": sc["id"], "plan": k, "type": what, "suggestion": "couper en deux plans : un plan où la personne est déjà à sa place (ex. « Marc est assis à la table »), puis un plan sur la réaction ; évitez de montrer le déplacement lui-même"}); break
    return out
