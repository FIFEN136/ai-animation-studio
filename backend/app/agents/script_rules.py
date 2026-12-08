"""Respect STRICT du script : lieux, actions et émotions demandés par l'utilisateur.

- PLACES : lieu cité dans la demande -> nom, type de décor, description visuelle (anglais) pour les images/vidéos.
- ACTIONS : verbe cité (danser, manger, se rencontrer, s'asseoir…) -> geste précis (anglais) + type d'animation locale.
- enforce_script() : vérifie et CORRIGE l'histoire (même venue d'un LLM) pour que chaque lieu/action de la demande soit joué.
- script_gaps() : mêmes contrôles, en lecture seule (utilisé par le superviseur)."""
import json, math, re

# (regex, nom FR, env_type, description visuelle EN) — du plus précis au plus général
PLACES = [
    (r"\bgare\b|quai\b|\bstation de (?:train|métro)|train station|railway", "La gare", "gare",
     "a train station: long platform with a waiting train, departure board, benches, station clock, travellers with suitcases, steel roof"),
    (r"aéroport|aeroport|airport", "L'aéroport", "aéroport", "an airport terminal: check-in desks, departure boards, travellers with luggage, big windows with planes outside"),
    (r"\bcafé\b|\bcafe\b|coffee shop|terrasse", "Le café", "café", "a cosy café: small round tables, coffee cups, a counter with a coffee machine, warm lights, a window onto the street"),
    (r"restaurant|brasserie", "Le restaurant", "restaurant", "a restaurant dining room: laid tables, plates and glasses, waiters, warm lamps"),
    (r"école|ecole|classe\b|collège|lycée|université", "L'école", "école", "a school: classroom with desks, a blackboard, windows, backpacks"),
    (r"hôpital|hopital|clinique", "L'hôpital", "hôpital", "a hospital corridor: bright light, white walls, beds, doctors in white coats"),
    (r"bureau|entreprise|open space", "Le bureau", "bureau", "an office: desks with computers, glass walls, meeting table, city view"),
    (r"bibliothèque|bibliotheque", "La bibliothèque", "bibliothèque", "a library: tall shelves full of books, reading tables, warm lamps"),
    (r"musée|musee", "Le musée", "musée", "a museum hall: paintings on the walls, sculptures, polished floor, visitors"),
    (r"église|eglise|cathédrale|mosquée", "L'église", "église", "a grand church interior: stone arches, stained-glass windows, wooden pews"),
    (r"\bparc\b|jardin|square\b", "Le parc", "parc", "a city park: green lawn, big trees, benches, a path, a fountain, people walking"),
    (r"marché|marche\b|souk", "Le marché", "village", "a lively market: stalls with fruit and vegetables, awnings, shoppers"),
    (r"pont\b", "Le pont", "ville", "a bridge over a river with the city skyline behind"),
    (r"plage|bord de mer|mer\b|océan|port\b|bateau", "La plage", "plage", "a sandy beach with waves, a pier and boats"),
    (r"montagne|colline|falaise|neige", "La montagne", "montagne", "a mountain landscape with a road and snowy peaks"),
    (r"forêt|forêts|dans les bois|au bois|jungle", "La forêt", "forêt", "a dense forest with tall trees, a winding path, rays of light through the leaves"),
    (r"laboratoire|\blabo\b", "Le laboratoire", "laboratoire", "a high-tech laboratory with screens, glass tubes, metal benches and glowing instruments"),
    (r"maison|appartement|cuisine|salon|chambre|chez ", "La maison", "maison", "a cosy house interior: sofa, table, window with curtains, lamps, warm light"),
    (r"village|ferme\b|place du", "Le village", "village", "a village square: houses with tiled roofs, market stalls, trees, a parked car"),
    (r"champ|plaine|prairie|récolte|moisson", "Le champ", "champ", "a wide farm field with crops in rows, a dirt road, a tractor and a farmhouse under an open sky"),
    (r"ville|rue\b|cité|metropol|quartier|immeuble|centre-ville|futurist", "La ville", "ville",
     "a busy city street: tall buildings with lit windows, cars and a bus on the road, traffic lights, crosswalk, shop fronts, pedestrians"),
]
PLACE_BY_TYPE = {p[2]: p for p in PLACES}

def place_in(text: str):
    """Premier lieu cité dans le texte (selon la position dans le texte, pas dans la table)."""
    best = None
    for rx, name, typ, desc in PLACES:
        m = re.search(rx, text or "", re.I)
        if m and (best is None or m.start() < best[0]): best = (m.start(), name, typ, desc)
    return best[1:] if best else None

def places_in(text: str) -> list:
    out = []
    for rx, name, typ, desc in PLACES:
        m = re.search(rx, text or "", re.I)
        if m: out.append((m.start(), name, typ, desc))
    out.sort(); seen = []
    for _, n, t, d in out:
        if t not in [x[1] for x in seen]: seen.append((n, t, d))
    return [(n, t, d) for n, t, d in seen]

def setting_for(env_type: str, location: str = "") -> str:
    hit = place_in(location) if location else None
    if hit: return hit[2]
    return PLACE_BY_TYPE.get(env_type, PLACE_BY_TYPE["ville"])[3]

# (regex FR/EN, type animation locale, geste précis EN)
ACTIONS = [
    (r"se rencontr|rencontre|retrouv|croise|first meet|meets?\b", "greet", "the two characters notice each other, walk toward each other, smile and greet each other warmly, shaking hands"),
    (r"serre la main|poignée de main|shake hands", "greet", "shaking hands firmly while smiling"),
    (r"embrass|étreint|câlin|serre dans ses bras|\bhug", "greet", "hugging each other tightly"),
    (r"salu|bonjour|coucou|dit bonjour|\bwave\b", "greet", "waving a hand in greeting and smiling"),
    (r"dans(e|ent|er|ant)\b|danc", "dance", "dancing with energetic full-body moves, arms and legs moving to the rhythm"),
    (r"chant(e|ent|er)\b|\bsing\b", "idle", "singing with the mouth wide open, expressive arms"),
    (r"mange|repas|dîn|déjeun|goûte|mord", "eat", "eating, holding food in the hand and biting, chewing"),
    (r"boit|boire|prend un verre|un verre de|café|thé\b|\bdrink", "eat", "drinking from a cup, lifting it to the mouth"),
    (r"cuisin", "eat", "cooking at a stove, stirring a pan"),
    (r"cour(t|ent|ir|ez)\b|fuit|fuir|poursuit|sprint|\brun(?:s|ning)?\b", "run", "running fast, arms swinging, hair and clothes in motion"),
    (r"march(e|ent|er|ant)|avanc|se promèn|promenade|arrive|arrivent|descend|sort |sortent|part |partir|rentre|entre", "walk", "walking naturally, arms swinging, stepping forward"),
    (r"asseoi|assis|s'assoit|banc", "idle", "sitting down on a bench and talking face to face"),
    (r"attend|patiente", "idle", "waiting, glancing at the watch and looking around"),
    (r"monte (?:dans|sur) le train|prend le train|train\b", "walk", "stepping onto the train through its open door, a suitcase in the hand"),
    (r"valise|bagage|sac à dos", "walk", "pulling a suitcase on wheels"),
    (r"appelle|téléphon|portable|smartphone|sms", "phone", "holding a smartphone, looking at the screen and talking on the phone"),
    (r"vélo|bicyclet|pédal", "bike", "riding a bicycle, hands on the handlebars, pedaling"),
    (r"moto|scooter", "moto", "riding a motorbike, hands gripping the handlebars, wearing a helmet"),
    (r"voiture|conduit|volant|taxi", "drive", "driving a car, hands on the steering wheel, seen through the windshield"),
    (r"pleur|larme|sanglot", "idle", "crying, wiping the tears with the hand, shoulders shaking"),
    (r"\brit\b|\brire\b|éclate de rire|rigol|\blaugh", "idle", "laughing out loud, head thrown back"),
    (r"se dispute|crie|hurle|cri\b|\bshout", "idle", "shouting, pointing a finger, fists clenched"),
    (r"montre|désigne|pointe", "idle", "pointing at something with the arm stretched"),
    (r"regarde|observe|contempl", "idle", "looking around in wonder, turning the head"),
    (r"tend|donne|offre|remet|passe (?:le|la|un|une)", "greet", "handing an object to the other person with an outstretched arm"),
    (r"saute|bondit", "run", "jumping with joy, arms in the air"),
    (r"écrit|dessine|lit\b|lire", "idle", "writing or reading with attention, looking down at the paper"),
    (r"joue|jouent|jouer", "dance", "playing energetically, moving the whole body"),
    (r"tombe|trébuche", "run", "stumbling and catching balance with the arms"),
    (r"applaudi", "greet", "clapping the hands with a big smile"),
]
EMO_BODY = {"joie": "joyful, big smile, bright eyes, relaxed open posture, lively gestures",
            "colère": "angry, furrowed brows, clenched jaw and fists, tense stiff posture, sharp gestures",
            "peur": "scared, wide eyes, trembling, hunched shoulders, backing away, hands near the face",
            "pleurs": "crying, tears running down the cheeks, trembling lips, shoulders shaking, wiping the eyes",
            "tristesse": "sad, downcast eyes, slumped shoulders, slow heavy movements",
            "surprise": "surprised, wide eyes and open mouth, raised eyebrows, stepping back, hands raised",
            "neutre": "calm, natural relaxed posture, attentive eyes"}

EMO_WORDS = [("pleurs", r"pleur|larme|sanglot|en larmes"), ("joie", r"joie|heureu|content|ravi|rit\b|rire|sourire|fête|enthousias"), ("colère", r"colère|furieu|fâché|énervé|crie|dispute|rage"),
             ("peur", r"peur|effray|terrifi|angoiss|inquiet|panique"), ("tristesse", r"triste|chagrin|déçu|mélanco|nostalg|adieu"), ("surprise", r"surpris|étonn|stupéf|choqué")]
def emotion_in(text: str):
    """Émotion explicitement demandée dans un texte (« Clara pleure de joie » -> pleurs puis joie) ; None si aucune."""
    hits = sorted((m.start(), e) for e, rx in EMO_WORDS for m in [re.search(rx, text or "", re.I)] if m)
    return [e for _, e in hits]

ONE_SHOT = r"notice each other|shaking hands|hugging|waving|handing|clapping"   # événements qui n'arrivent qu'une fois dans la scène

def actions_in(text: str) -> list:
    """Actions citées dans le texte, dans l'ordre où elles apparaissent : [(type_local, geste_EN)]."""
    hits = []
    for rx, kind, en in ACTIONS:
        m = re.search(rx, text or "", re.I)
        if m: hits.append((m.start(), kind, en))
    hits.sort(); out = []
    for _, k, en in hits:
        if en not in [x[1] for x in out]: out.append((k, en))
    return out

def _norm(s: str) -> set: return {w for w in re.findall(r"[a-zà-ÿ]{4,}", (s or "").lower())}

def _scene_text(sc: dict) -> str:
    return " ".join([sc.get("title", ""), sc.get("summary", ""), sc.get("location", ""), sc.get("setting_en", ""), " ".join(sc.get("actions_en", []))] + [d.get("text", "") + " " + d.get("action", "") for d in sc.get("dialogues", [])])

def _best_scene(story: dict, clause: str) -> int:
    toks = _norm(clause); sc = story["scenes"]
    return max(range(len(sc)), key=lambda i: len(toks & _norm(_scene_text(sc[i]))))

def _clauses(prompt: str):
    return [c.strip() for c in re.split(r"(?<=[.!?…])\s+|;\s+|\s+puis\s+|\s+ensuite\s+|\s+then\s+", prompt or "", flags=re.I) if c.strip()]

def script_gaps(story: dict, prompt: str) -> dict:
    """Ce que la demande exige et que l'histoire ne montre pas. Lecture seule."""
    blob_places = " ".join((s.get("location", "") + " " + s.get("env_type", "") + " " + s.get("setting_en", "")) for s in story.get("scenes", []))
    miss_places = [n for n, t, d in places_in(prompt) if not re.search(PLACE_BY_TYPE[t][0], blob_places, re.I)]
    have = set(en for sc in story.get("scenes", []) for en in sc.get("actions_en", [])) | set(d.get("action_en") for sc in story.get("scenes", []) for d in sc.get("dialogues", []))
    blocks = parse_request(prompt)["scenes"]      # demande en « Scène 1 : … » : seules les actions des scènes comptent (la description du décor/personnages n'est pas une action)
    miss_act = [en.split(",")[0] for k, en in actions_in(" ".join(blocks) if blocks else prompt) if en not in have]
    no_action = [f"{s['id']}" for s in story.get("scenes", []) if not (s.get("actions_en") or any(d.get("action_en") for d in s.get("dialogues", [])))]
    return {"places": miss_places, "actions": miss_act, "scenes_without_action": no_action}

def enforce_script(story: dict, prompt: str) -> tuple:
    """Corrige l'histoire pour qu'elle respecte la demande. Retourne (issues, fixes)."""
    issues, fixes = [], []
    scenes = story.get("scenes", [])
    if not scenes: return issues, fixes
    clauses = _clauses(prompt) or [prompt]
    # 1) lieux : chaque lieu cité doit être le décor d'au moins une scène (le plus proche de la phrase qui le cite)
    wanted = places_in(prompt)
    for name, typ, desc in wanted:
        rx = PLACE_BY_TYPE[typ][0]
        if any(re.search(rx, s.get("location", "") + " " + s.get("env_type", "") + " " + s.get("setting_en", ""), re.I) for s in scenes): continue
        cl = next((c for c in clauses if re.search(rx, c, re.I)), prompt)
        i = _best_scene(story, cl) if len(clauses) > 1 else 0
        if typ == wanted[0][1] and re.search(r"rencontr|retrouv|arriv|attend", cl, re.I): i = 0
        s = scenes[i]; issues.append(f"Scène {s['id']} : le lieu « {name} » de la demande n'était pas joué (décor : {s.get('location')})")
        s["location"], s["env_type"], s["setting_en"] = name, typ, desc; fixes.append(f"Scène {s['id']} déplacée à « {name} »")
    # 2) chaque scène a une description visuelle précise du lieu
    for s in scenes:
        hit = place_in(s.get("location", ""))
        if hit and s.get("env_type") not in PLACE_BY_TYPE: s["env_type"] = hit[1]
        if not s.get("setting_en"): s["setting_en"] = setting_for(s.get("env_type", "ville"), s.get("location", ""))
    # 3) actions : celles de la demande sont attribuées à la scène la plus proche ; chaque réplique reçoit un geste
    blocks = parse_request(prompt)["scenes"]
    pairs = [(cl, i) for i, b in enumerate(blocks) for cl in _clauses(b)] if len(blocks) == len(scenes) else [(cl, None) for cl in clauses]    # « Scène 2 : … » -> action jouée dans la scène 2, pas dans la « plus proche »
    for cl, fixed in pairs:
        for kind, en in actions_in(cl):
            si = _best_scene(story, cl) if fixed is None else fixed; s = scenes[si]; have = s.setdefault("actions_en", [])
            if en not in have and not any(en == d.get("action_en") for d in s["dialogues"]):
                have.append(en); issues.append(f"Scène {s['id']} : action de la demande absente ({en.split(',')[0]})"); fixes.append(f"Action « {en.split(',')[0]} » ajoutée scène {s['id']}")
    for cl, fixed in pairs:
        for emo in emotion_in(cl)[:2]:
            s = scenes[_best_scene(story, cl) if fixed is None else fixed]; free = [d for d in s["dialogues"] if d.get("who") != "Narrateur"]
            if free and not any(d.get("emotion") == emo for d in free):
                (next((d for d in reversed(free) if d.get("emotion") in (None, "", "neutre")), free[-1]))["emotion"] = emo
                issues.append(f"Scène {s['id']} : émotion « {emo} » de la demande absente"); fixes.append(f"Émotion « {emo} » jouée scène {s['id']}")
    for s in scenes:
        base = s.setdefault("actions_en", [])
        for k, en in actions_in(s.get("summary", "") + " " + s.get("title", "")):
            if en not in base: base.append(en)
        if not base and not any(d.get("action_en") for d in s["dialogues"]): base.append("talking face to face with natural hand gestures and expressive facial reactions")      # scène de simple conversation : un geste précis quand même
        free = [d for d in s["dialogues"] if d.get("who") != "Narrateur"]
        for d in free:
            if not d.get("action_en"):
                a = actions_in(d.get("action", ""))      # jamais déduit du texte PARLÉ : « on part ? » ne veut pas dire qu'il marche
                if a: d["action_en"] = a[0][1]
        for en in list(base):   # les actions de la scène sont jouées par des répliques qui n'en ont pas encore
            if any(d.get("action_en") == en for d in free): continue
            d0 = next((d for d in free if not d.get("action_en")), None)
            if d0: d0["action_en"] = en
        # scène sans personnages déclarés présents : ceux qui parlent
        if not s.get("present"): s["present"] = [n for n in dict.fromkeys(d["who"] for d in s["dialogues"]) if n != "Narrateur"]
        if not isinstance(s.get("present"), list): s["present"] = [str(s["present"])]
    return issues, fixes

ACTIONS_KIND = [(k, en) for _, k, en in ACTIONS]


# ---------- noms propres de la demande ----------
_COMMON = r"^(Scène|Scene|Plan|Acte|Séquence|Sequence|Le|La|Les|Un|Une|Des|Il|Elle|Ils|Elles|Dans|Sur|Avec|Pour|Puis|Ensuite|Après|Quand|Alors|Son|Sa|Leur|Leurs|Ses|Ces|Cette|Mais|Et|Ou|Où|Chez|Vers|Sous|Entre|Pendant|Avant|Comme|Si|On|Nous|Vous|Je|Tu|Ce|Au|Aux|Du|De|En|Par|Faire|Créer|Crée|Fais|Réalise|Une|Lundi|Mardi|Mercredi|Jeudi|Vendredi|Samedi|Dimanche|Janvier|Février|Mars|Avril|Mai|Juin|Juillet|Août|Septembre|Octobre|Novembre|Décembre|Gare|Café|Parc|Ville|Maison|École|Village|Hôpital|Bureau|Plage|Marché|Montagne|Forêt|Soirée|Matin|Soir|Nuit)$"
_PLACE_PREP = r"(?:à|a|au|de|d'|en|vers|depuis|pour|dans|sur)\s+$"

def prompt_names(prompt: str) -> list:
    body = re.sub(r"^\S+\s+", "", prompt)
    ents = list(dict.fromkeys(re.findall(r"\b[A-ZÀ-Ý][a-zà-ÿ]{2,}\b", body)))
    return [e for e in ents if not re.match(_COMMON, e)]

def missing_names(story: dict, prompt: str) -> list:
    blob = json.dumps(story, ensure_ascii=False).lower()
    return [e for e in prompt_names(prompt) if e.lower() not in blob]

def enforce_names(story: dict, prompt: str) -> tuple:
    """Chaque nom propre de la demande doit apparaître : un personnage au nom générique est renommé, sinon le nom est ajouté (personnage ou lieu)."""
    issues, fixes = [], []
    for nm in missing_names(story, prompt):
        m = re.search(r"\b" + nm + r"\b", prompt); before = prompt[max(0, m.start() - 12):m.start()].lower() if m else ""
        scenes = story.get("scenes", [])
        if re.search(_PLACE_PREP, before) and scenes:     # « à Paris » : nom de lieu
            sc = scenes[0]; sc["location"] = f"{sc.get('location', '')} ({nm})".strip(); issues.append(f"Nom « {nm} » absent : ajouté au lieu de la scène 1"); fixes.append(f"Lieu « {nm} » repris"); continue
        free = [c for c in story.get("characters", []) if c["name"] != "Narrateur" and c["name"].lower() not in prompt.lower()]
        if free:
            old = free[0]["name"]; free[0]["name"] = nm
            for sc in scenes:
                for d in sc.get("dialogues", []):
                    if d.get("who") == old: d["who"] = nm
                sc["present"] = [nm if x == old else x for x in sc.get("present", [])]
                if sc.get("speaker") == old: sc["speaker"] = nm
            issues.append(f"Nom « {nm} » absent : personnage « {old} » renommé"); fixes.append(f"« {old} » devient « {nm} »")
        else:
            story.setdefault("characters", []).append({"name": nm, "role": "Personnage", "age": 30, "description": f"{nm}, cité dans la demande"})
            if scenes: sc = scenes[0]; sc.setdefault("present", []).append(nm)
            issues.append(f"Nom « {nm} » absent : personnage ajouté"); fixes.append(f"Personnage « {nm} » ajouté")
    return issues, fixes


# ---------- texte d'instruction hors dialogues + continuité entre scènes ----------
META_RX = re.compile(r"(voici (le|un|une|la|les)\b|scénario d|storyboard|conçu (pour|afin)|en (trois|quatre|cinq|\d+) (plans|scènes)|\b(plan|scène|scene|shot) ?\d|prompt|caméra|camera (angle|move)|durée (de|totale)|\bjson\b|^\s*(int|ext)\.\s|as an ai|^\s*(ok|d'accord)[,.]? (voici|je))", re.I)

def is_meta(text: str) -> bool:
    t = (text or "").strip()
    return bool(META_RX.search(t)) and len(t.split()) >= 4 or bool(re.match(r"^\s*(voici|here is|here's)\b", t, re.I))

def clean_dialogues(story: dict) -> list:
    """Retire des répliques (donc de la voix ET des sous-titres) tout ce qui est instruction/description et non parole d'un personnage."""
    removed = []
    for sc in story.get("scenes", []):
        keep = []
        for d in sc.get("dialogues", []):
            t = re.sub(r"[\(\[\*][^\)\]\*]{0,120}[\)\]\*]", " ", d.get("text", "")); t = re.sub(r"^\s*(narrateur|narrator)\s*:\s*", "", t, flags=re.I); t = re.sub(r"\s+", " ", t).strip()
            nm = [c["name"] for c in story.get("characters", [])]
            if not t or is_meta(t) or (nm and d.get("who") != "Narrateur" and re.match(r"^(" + "|".join(map(re.escape, nm)) + r")\s+(?:[a-zà-ÿ]+\s+)?(?:répond|explique|montre|dit|annonce|demande|sourit|rit|regarde|écoute|serre|est|se|lui|le|la|les)\b", t)):      # « Sophie répond avec confiance ! » : consigne de scène, pas parole
                removed.append(d.get("text", "")[:80]); continue
            d["text"] = t; keep.append(d)
        sc["dialogues"] = keep
        for k in ("summary", "title"):
            if is_meta(sc.get(k, "")): sc[k] = re.sub(r"^\s*voici[^:.]*[:.]\s*", "", sc.get(k, ""), flags=re.I) or f"Scène {sc.get('id')}"
    return removed

def _who_in_scene(sc: dict) -> list:
    w = list(sc.get("present") or []) + [d.get("who") for d in sc.get("dialogues", []) if d.get("who") and d.get("who") != "Narrateur"]
    return list(dict.fromkeys(w))

def enforce_continuity(story: dict) -> tuple:
    """La scène n+1 est la SUITE de la scène n : au moins un personnage en commun, et une phrase de raccord transmise aux prompts."""
    issues, fixes = [], []; sc = story.get("scenes", [])
    for i, s in enumerate(sc):
        if i == 0: s["previous_en"] = ""; continue
        prev = sc[i - 1]; a, b = _who_in_scene(prev), _who_in_scene(s)
        if a and not (set(a) & set(b)):
            carry = a[-1]; s["present"] = list(dict.fromkeys(list(s.get("present") or b) + [carry]))
            issues.append(f"Scène {s.get('id')} sans lien avec la précédente (aucun personnage commun)"); fixes.append(f"« {carry} » présent dans la scène {s.get('id')} (continuité)")
        s["previous_en"] = f"This shot directly continues the previous scene ({(prev.get('summary') or prev.get('title') or '')[:120]}); same characters, same outfits, same hair, same lighting mood."
    return issues, fixes

def continuity_gaps(story: dict) -> list:
    sc = story.get("scenes", []); return [str(s.get("id")) for i, s in enumerate(sc) if i and _who_in_scene(sc[i - 1]) and not (set(_who_in_scene(sc[i - 1])) & set(_who_in_scene(s)))]


# ---------- répliques longues : ~5 s de parole par plan (cible, pas limite : on coupe aux phrases, jamais au milieu d'une phrase si évitable) ----------
def _sec(t: str) -> float: return max(1.2, len(re.findall(r"\w+", t)) / 2.6 + 0.4)

def split_long_lines(story: dict, max_s: float = 4.8) -> int:
    """Coupe les répliques longues aux phrases (puis aux virgules, puis en parts égales) : chaque morceau tient dans un plan de ~5 s. Aucun mot perdu."""
    n = 0
    for sc in story.get("scenes", []):
        out = []
        for d in sc.get("dialogues", []):
            if _sec(d.get("text", "")) <= max_s: out.append(d); continue
            parts = [p.strip() for p in re.split(r"(?<=[.!?…;:])\s+", d["text"]) if p.strip()]
            small = []
            for p in parts:
                if _sec(p) <= max_s: small.append(p); continue
                for q in [x.strip() for x in re.split(r"(?<=,)\s+", p) if x.strip()]:
                    w = q.split()
                    if _sec(q) <= max_s: small.append(q)
                    else: nn = math.ceil(_sec(q) / max_s); step = math.ceil(len(w) / nn); small += [" ".join(w[i:i + step]) for i in range(0, len(w), step)]
            chunks, cur = [], ""
            for p in small:
                if cur and _sec(cur + " " + p) > max_s: chunks.append(cur); cur = p
                else: cur = (cur + " " + p).strip()
            if cur: chunks.append(cur)
            for j, c in enumerate(chunks):
                nd = dict(d); nd["text"] = c
                if j: nd.pop("action_en", None)
                out.append(nd)
            n += len(chunks) - 1
        sc["dialogues"] = out
    return n


# ---------- v17 : genre des personnages, lieu unique, raccourcissement sans troncature ----------
FEM = {"alice", "amina", "anna", "anne", "camille", "claire", "clara", "emma", "eva", "fatima", "julie", "lea", "léa", "lina", "lisa", "lucie", "marie", "maria", "marion", "nadia", "sara", "sarah", "sophie", "zoe", "zoé", "inès", "ines", "chloé", "chloe", "laura", "manon", "mia", "nora", "yasmine", "aicha", "aïcha", "fanta", "awa", "mariam", "salma", "leila", "jeanne", "louise", "emilie", "émilie", "nina", "ella", "rose", "sofia"}
MASC = {"adam", "alex", "ahmed", "antoine", "karim", "lucas", "hugo", "louis", "paul", "pierre", "jean", "marc", "mehdi", "omar", "samir", "thomas", "yanis", "youssef", "nicolas", "julien", "mathieu", "kevin", "leo", "léo", "noah", "ali", "moussa", "ibrahim", "david", "daniel", "bob", "max", "tom", "sam", "jack", "john", "mamadou", "sofiane", "rayan", "enzo", "gabriel", "arthur", "victor"}

def infer_gender(name: str, description: str = "", prompt: str = "") -> str:
    """'woman' / 'man' / '' (inconnu -> aucun mot de genre inventé). Priorité : description du personnage, puis pronoms de la demande près du prénom, puis liste de prénoms."""
    d = (description or "").lower()
    if re.search(r"\b(femme|fille|dame|mère|mere|elle|grand-mère|sœur|soeur|madame|woman|girl|mother|she)\b", d): return "woman"
    if re.search(r"\b(homme|garçon|garcon|monsieur|père|pere|il|grand-père|frère|frere|man|boy|father|he)\b", d): return "man"
    first = re.split(r"[\s-]", (name or "").strip().lower())[0] if name else ""
    m = re.search(re.escape(first) + r"[^.!?\n]{0,60}?\b(elle|il)\b", (prompt or "").lower()) if first else None
    if m: return "woman" if m.group(1) == "elle" else "man"
    if first in FEM: return "woman"
    if first in MASC: return "man"
    if first.endswith(("a", "ie", "ine", "elle", "ette")) and first not in ("luca", "nicola", "joshua"): return "woman"
    return ""

def unify_location(story: dict, prompt: str) -> list:
    """Scénario à UN seul lieu (la demande n'en cite qu'un) : toutes les scènes se passent dans ce même lieu, à la même heure ; seul l'angle de caméra change."""
    pl = places_in(prompt or ""); sc = story.get("scenes", [])
    if len(pl) != 1 or len(sc) < 2: return []
    name, typ, desc = pl[0]; fixed = []
    ref = sc[0]; t0 = ref.get("time", "jour")
    for s in sc:
        if s.get("location") != ref.get("location") or s.get("env_type") != typ or s.get("time") != t0 or s.get("setting_en") != desc: fixed.append(str(s.get("id")))
        s["location"] = ref.get("location") if ref.get("env_type") == typ else name
        s["env_type"] = typ; s["setting_en"] = desc; s["time"] = t0
    if len({s["location"] for s in sc}) > 1:
        for s in sc: s["location"] = name
    return fixed

def shorten_text(text: str, target_words: int) -> str:
    """Raccourcit SANS couper au milieu d'une phrase et sans « … » : retire des phrases entières (en gardant la première), sinon des propositions entières."""
    t = (text or "").strip()
    if len(t.split()) <= target_words: return t
    sents = [x.strip() for x in re.split(r"(?<=[.!?])\s+", t) if x.strip()]
    if len(sents) > 1:
        keep = [sents[0]]
        for s_ in sents[1:]:
            if len(" ".join(keep + [s_]).split()) <= target_words: keep.append(s_)
        out = " ".join(keep)
        if len(out.split()) <= target_words or len(keep) == 1: 
            if len(out.split()) <= target_words: return out
    clauses = [x.strip() for x in re.split(r"(?<=,)\s+|\s+(?:et|mais|car|donc)\s+", sents[0] if sents else t) if x.strip()]
    out = clauses[0] if clauses else t
    for c in clauses[1:]:
        if len((out + " " + c).split()) <= target_words and not out.rstrip().endswith(("et", "mais", "car", "donc")): out = out.rstrip(",") + ", " + c
        else: break
    out = out.rstrip(",;: ").strip()
    if not re.search(r"[.!?]$", out): out += "."
    return out if out.strip(".") else t


# ---------- v17b : demande structurée (« Scène 1 : … »), description des personnages écrite par l'utilisateur ----------
_MARK = re.compile(r"(?im)^\s*(?:sc[èe]ne|sequence|séquence|plan|acte)\s*(\d+)\s*[:.\-–)]\s*")

def parse_request(prompt: str) -> dict:
    """{'intro': texte avant « Scène 1 », 'scenes': [texte de chaque scène]} — scenes vide si la demande n'est pas découpée en scènes."""
    p = prompt or ""; ms = list(_MARK.finditer(p))
    if len(ms) < 2: return {"intro": p.strip(), "scenes": []}
    blocks = [p[m.end(): (ms[i + 1].start() if i + 1 < len(ms) else len(p))].strip() for i, m in enumerate(ms)]
    return {"intro": p[:ms[0].start()].strip(), "scenes": [b for b in blocks if b]}

FR_COLORS = {"jaune": "yellow", "bleu": "blue", "bleue": "blue", "rouge": "red", "vert": "green", "verte": "green", "noir": "black", "noire": "black", "blanc": "white", "blanche": "white", "gris": "grey", "grise": "grey",
             "marron": "brown", "brun": "brown", "brune": "brown", "bruns": "brown", "rose": "pink", "orange": "orange", "violet": "purple", "violette": "purple", "beige": "beige", "blond": "blond", "blonds": "blond", "blonde": "blond", "roux": "red", "rousse": "red", "châtain": "light brown", "chatain": "light brown", "bordeaux": "burgundy", "turquoise": "turquoise"}
_COL = "|".join(sorted(FR_COLORS, key=len, reverse=True))
_TOP = {"pull": "sweater", "t-shirt": "t-shirt", "tee-shirt": "t-shirt", "chemise": "shirt", "veste": "jacket", "manteau": "coat", "robe": "dress", "sweat": "sweatshirt", "hoodie": "hoodie", "blouse": "blouse", "polo": "polo shirt"}
_BOT = {"pantalon": "trousers", "jean": "jeans", "jupe": "skirt", "short": "shorts"}

def character_look(prompt: str, name: str) -> dict:
    """Ce que l'utilisateur a ÉCRIT sur un personnage (âge, genre, cheveux, haut, bas) : prioritaire sur tout ce que l'application invente."""
    look = {}
    for sent in re.split(r"(?<=[.!?])\s+|\n", prompt or ""):
        if not re.search(r"\b" + re.escape(name) + r"\b", sent) or not re.search(r"\b(est|a|porte|avec)\b", sent): continue
        low = sent.lower()
        if re.search(r"\b(jeune )?(femme|fille|dame)\b", low) and "gender" not in look: look["gender"] = "woman"
        elif re.search(r"\b(jeune )?(homme|garçon|garcon|monsieur)\b", low) and "gender" not in look: look["gender"] = "man"
        m = re.search(r"(\d{1,2})\s*ans", low)
        if m and "age" not in look: look["age"] = int(m.group(1))
        m = re.search(r"cheveux\s+((?:[\wéèêà-]+\s+){0,3}?)(?:" + _COL + r")s?((?:\s+(?:mi-longs?|longs?|courts?|bouclés|frisés|raides|ondulés|lisses|attachés))?)", low)
        if m and "hair" not in look:
            col = re.search(_COL, m.group(0)).group(0); ln = re.search(r"mi-long|long|court|bouclé|frisé|raide|ondulé|lisse|attaché", m.group(0))
            look["hair"] = ((({"mi-long": "mid-length", "long": "long", "court": "short", "bouclé": "curly", "frisé": "curly", "raide": "straight", "ondulé": "wavy", "lisse": "straight", "attaché": "tied-back"})[ln.group(0)] + " ") if ln else "") + FR_COLORS[col] + " hair"
        for fr, en in _TOP.items():
            m = re.search(r"\b" + fr + r"\s+(?:\w+\s+)?(" + _COL + r")\b", low)
            if m and "top" not in look: look["top"] = f"{FR_COLORS[m.group(1)]} {en}"
        for fr, en in _BOT.items():
            m = re.search(r"\b" + fr + r"\s+(?:\w+\s+)?(" + _COL + r")\b", low)
            if m and "bottom" not in look: look["bottom"] = f"{FR_COLORS[m.group(1)]} {en}"
    return look


# ---------- v18 : actions PAR PERSONNAGE, décor décrit par l'utilisateur, répliques fidèles ----------
PERSONAL = [      # (regex FR, geste EN) — attribué au personnage SUJET de la phrase
    (r"bras croisés", "standing with arms crossed, listening"),
    (r"écoute|écoutent", "listening attentively, subtle nods"),
    (r"montre|présente|tend\s+(?:un|le|son|sa)\s+(?:document|papier|dossier|feuille)", "holding a document in one hand and showing it, explaining"),
    (r"explique|expose|annonce|raconte", "explaining with expressive hand gestures"),
    (r"gesticul", "gesturing with one hand while talking"),
    (r"sceptique|sourcils froncés|doute|méfian", "frowning skeptically, eyebrows furrowed"),
    (r"sourit|sourire|sourient|souriant", "smiling warmly"),
    (r"pose une question|demande", "asking a question, head tilted, one hand slightly raised"),
    (r"répond|réplique", "answering confidently with an open hand gesture"),
    (r"convaincu|approuve|d'accord", "nodding with approval, pleased smile"),
    (r"félicite", "congratulating with a big smile, patting the shoulder"),
    (r"applaudi", "applauding"),
    (r"lève le pouce|pouce levé", "giving a thumbs up"),
    (r"pleure|larmes", "wiping tears, crying"),
    (r"\brit\b|\brient\b|éclate de rire", "laughing"),
]
MUTUAL = r"serre la main|poignée de main|embrass|étreint|câlin|\bils\b|\belles\b|ensemble|tous les deux|se sourient|se regardent"

def char_actions(text: str, names: list) -> tuple[dict, bool]:
    """({nom: [gestes EN dans l'ordre]}, scène_mutuelle) : « Karim l'écoute, les bras croisés » -> Karim ; « il pose une question » -> le dernier sujet nommé."""
    out = {n: [] for n in names}; subj = None; mutual = False
    for cl in re.split(r"(?<=[.!?…])\s+|;\s+|,\s+puis\s+|\s+puis\s+|\s+et\s+(?=(?:il|elle|ils|elles)\b)|,\s+(?=(?:il|elle)\b)", text or "", flags=re.I):
        cl = cl.strip()
        if not cl: continue
        m = re.match(r"^(" + "|".join(re.escape(n) for n in names) + r")\b", cl) or re.search(r"\b(" + "|".join(re.escape(n) for n in names) + r")\b", cl)
        if m and (cl.startswith(m.group(1)) or not subj): subj = m.group(1)
        both = bool(re.search(MUTUAL, cl, re.I)); mutual = mutual or bool(re.search(r"serre la main|poignée|embrass|étreint|câlin|\bils\b|\belles\b|ensemble|tous les deux|se sourient|se regardent", cl, re.I))
        for rx, en in PERSONAL:
            if re.search(rx, cl, re.I):
                targets = [n for n in names] if (both and re.search(r"sourient|rient|applaudi|regardent", cl, re.I)) else ([subj] if subj else [])
                for t in targets:
                    if en not in out[t]: out[t].append(en)
        if re.search(r"serre la main|poignée de main", cl, re.I):
            for n in names:
                if "shaking hands firmly while smiling" not in out[n]: out[n].append("shaking hands firmly while smiling")
    return {k: v for k, v in out.items() if v}, mutual

def enforce_char_actions(story: dict, prompt: str) -> list:
    """Pose scene['char_actions'] (par personnage) et scene['mutual'] pour chaque scène ; retourne les corrections."""
    blocks = parse_request(prompt)["scenes"]; sc = story.get("scenes", []); names = [c["name"] for c in story.get("characters", []) if c["name"] != "Narrateur"]; fixed = []
    texts = blocks if len(blocks) == len(sc) else [s.get("summary", "") for s in sc]
    for s, t in zip(sc, texts):
        ca, mu = char_actions(t, names)
        if ca != s.get("char_actions"): fixed.append(str(s.get("id")))
        s["char_actions"] = ca; s["mutual"] = mu
    return fixed

DECOR = [      # (regex FR, élément visuel EN) — éléments de décor que l'utilisateur a ÉCRITS, répétés dans tous les plans du lieu
    (r"sol en marbre|marbre", "beige polished marble floor"), (r"tables? rondes? en bois sombre|tables? rondes?", "round dark wooden tables with white tablecloths"), (r"chaises? (?:élégantes? )?(?:recouvertes? )?de velours|chaises? élégantes?", "elegant velvet chairs"),
    (r"lustres? dorés?|lustres?", "golden chandeliers"), (r"comptoir d'accueil", "reception counter near the entrance"),
    (r"bureau en verre|table en verre", "glass desk"), (r"grandes? fenêtres?|baies? vitrées?|fenêtres?", "large windows"), (r"plantes? vertes?|plantes?", "green plants"),
    (r"étagères? (blanches?|en bois)|étagères?|bibliothèque murale", "shelves"), (r"banc en bois|banc", "wooden bench"), (r"herbe verte|pelouse|herbe", "green grass"),
    (r"chemin de gravier|allée|chemin", "gravel path"), (r"fontaine", "fountain"), (r"lac|étang", "lake"), (r"grands? arbres?|arbres?", "tall trees"), (r"canapé", "sofa"),
    (r"cheminée", "fireplace"), (r"tableau|tableaux", "paintings on the wall"), (r"lampe", "lamp"), (r"tapis", "rug"), (r"rideaux?", "curtains"), (r"comptoir", "counter"),
    (r"voie ferrée|quai", "platform"), (r"horloge", "clock"), (r"table ronde|table", "table"), (r"chaises?", "chairs"), (r"ordinateurs?", "computers"), (r"tableau blanc", "whiteboard"),
]
COL_EN = {"blanches": "white", "blanche": "white", "blancs": "white", "blanc": "white", "verte": "green", "vertes": "green", "vert": "green", "bleues": "blue", "rouge": "red", "grises": "grey", "noires": "black", "jaunes": "yellow", "en bois": "wooden"}

def decor_details(prompt: str, limit: int = 5) -> str:
    """« étagères blanches » -> 'white shelves' ; seulement dans la description générale (avant « Scène 1 »)."""
    intro = parse_request(prompt)["intro"] or prompt or ""; low = intro.lower(); out = []
    low = re.split(r"\b(?:est une?|sont des?)\s+(?:jeune\s+)?(?:femme|homme|fille|garçon)\b", low)[0] if re.search(r"\b(?:femme|homme) de \d", low) else low
    for rx, en in DECOR:
        m = re.search(rx, low)
        if not m: continue
        w = en
        near = low[m.start(): m.end() + 14]
        cm = next((c for fr, c in COL_EN.items() if re.search(rf"\b{re.escape(fr)}\b", near)), "")
        if cm and cm not in en: w = f"{cm} {en}"
        if w not in out and not any(en in o for o in out): out.append(w)
    return ", ".join(out[:limit])


def subject_clauses(text: str, names: list) -> dict:
    """{nom: texte des propositions dont il est le sujet} (même découpage que char_actions)."""
    out = {n: [] for n in names}; subj = None
    for cl in re.split(r"(?<=[.!?…])\s+|;\s+|,\s+puis\s+|\s+puis\s+|\s+et\s+(?=(?:il|elle|ils|elles)\b)|,\s+(?=(?:il|elle)\b)", text or "", flags=re.I):
        cl = cl.strip()
        if not cl: continue
        m = re.match(r"^(" + "|".join(re.escape(n) for n in names) + r")\b", cl) or re.search(r"\b(" + "|".join(re.escape(n) for n in names) + r")\b", cl)
        if m and (cl.startswith(m.group(1)) or not subj): subj = m.group(1)
        if subj: out[subj].append(cl)
    return {k: " ".join(v) for k, v in out.items() if v}

TEMPL = [      # (regex sur les propositions du locuteur, réplique FR ; {o} = l'autre personnage)
    (r"montre|présente", "Regarde, {o}, j'ai quelque chose à te montrer !"), (r"explique|expose", "Laisse-moi t'expliquer mon idée, {o}."),
    (r"annonce|réussi|examen", "{o}, j'ai une grande nouvelle à t'annoncer !"), (r"écoute", "Je t'écoute, continue."),
    (r"sceptique|doute|froncés|méfian", "Hmm… je ne suis pas sûr de te suivre."), (r"pose une question|demande", "Et comment est-ce qu'on s'y prend, concrètement ?"),
    (r"répond", "J'ai tout prévu, tu peux me faire confiance."), (r"convaincu|approuve", "Tu m'as convaincu, c'est une excellente idée !"),
    (r"serre la main|poignée", "Marché conclu, {o} !"), (r"félicite", "Bravo {o}, félicitations !"), (r"remercie", "Merci beaucoup, {o} !"),
    (r"pleure|larmes", "Je suis tellement ému…"), (r"\brit\b|\brient\b|rire", "Ha ha, c'est tellement drôle !"),
    (r"march(e|ent|er)\b|avanc|promèn", "On y va ? Suis-moi, c'est par ici."), (r"dans(e|ent|er)\b", "Allez, viens danser avec moi !"), (r"mange|repas|goûte", "Mmh, c'est délicieux !"),
    (r"surpris|étonn", "Quoi ? Je ne m'y attendais vraiment pas !"), (r"content|heureu|joie", "Je suis vraiment content, {o} !"),
]

def template_line(clause: str, other: str, used: set) -> str | None:
    for rx, t in TEMPL:
        if re.search(rx, clause or "", re.I):
            x = t.format(o=other)
            if x not in used: used.add(x); return x
    return None


# ---------- v18d : geste lié à la PHRASE prononcée, poses distinctes à deux, décor verrouillé ----------
LINE_GESTURES = [      # (regex FR sur la réplique, geste EN joué pendant qu'on la dit)
    (r"regarde|voici|voilà|montrer|montre", "holding up a document with one hand and presenting it to the other person"),
    (r"écoute|continue|dis-moi|raconte", "one open palm inviting the other person to go on, attentive face"),
    (r"pas sûr|doute|hésite|suivre|vraiment\s*\?", "skeptical frown, head slightly tilted, one hand rocking side to side"),
    (r"confiance|tout prévu|promis|je te jure|crois-moi", "one hand placed on the chest, sincere reassuring smile"),
    (r"convaincu|excellente|bonne idée|génial|bravo|d'accord", "nodding with a big pleased smile, one thumb raised"),
    (r"\bnon\b|jamais|impossible", "shaking the head, one hand raised in refusal"),
    (r"\boui\b|bien sûr|exactement", "nodding firmly with a confident smile"),
    (r"pourquoi|comment|quoi\s*\?|qu'est-ce", "asking, head tilted, one hand slightly raised, eyebrows up"),
    (r"merci|félicit", "warm smile, hand on the heart"),
]
def line_gesture(text: str) -> str:
    for rx, en in LINE_GESTURES:
        if re.search(rx, text or "", re.I): return en
    return ""

RELAXED = ["standing relaxed, both hands visible in front of the body", "standing with arms hanging naturally at the sides", "standing with one hand in a pocket, the other arm relaxed"]
def separate_poses(acts: dict) -> dict:
    """Deux personnages dans le même plan : une seule personne a les bras croisés ; les autres ont une pose distincte (évite les bras fusionnés)."""
    out = {}; crossed = False; r = 0
    for c, a in acts.items():
        if re.search(r"arms crossed|crossed arms", a or ""):
            if crossed: a = RELAXED[r % len(RELAXED)]; r += 1
            crossed = True
        out[c] = a
    return out

DECOR_EXTRAS = ["bookshelf", "bookcase", "desk lamp", "framed picture", "wall painting", "blue chairs", "sofa", "poster"]
def decor_negatives(decor: str) -> str:
    """Objets que le modèle invente d'un plan à l'autre : interdits sauf s'ils sont écrits dans le décor de l'utilisateur."""
    d = (decor or "").lower()
    return ", ".join(x for x in DECOR_EXTRAS if x.split()[-1].rstrip("s") not in d and not (x.startswith("book") and ("shel" in d or "book" in d)))
