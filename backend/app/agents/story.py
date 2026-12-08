"""Agents 1 à 3 : Story Writer, Script Doctor, Director AI."""
import json, math, re
from .. import llm
from .common import Ctx, est_seconds, words
from . import script_rules as SR
from . import screenplay

LOC_KEYS = [  # (regex, nom de lieu, type de décor)
    (r"ville|rue|futurist|cité|metropol|quartier|immeuble|centre-ville", "La ville", "ville"),
    (r"forêt|dans les bois|jungle", "La forêt", "forêt"),
    (r"laboratoire|labo|expérience|scientifi|secret", "Le laboratoire", "laboratoire"),
    (r"maison|chez|appartement|cuisine|salon|chambre|intérieur", "La maison", "maison"),
    (r"village|marché|ferme|place du", "Le village", "village"),
    (r"champ|plaine|culture|récolte|moisson|prairie", "Le champ", "champ"),
    (r"plage|mer|océan|port|bateau", "La plage", "plage"),
    (r"montagne|colline|falaise|neige", "La montagne", "montagne"),
]
EMOS = ["joie", "surprise", "peur", "tristesse", "colère", "joie"]
LINES = {
    "joie": ["Regarde, c'est merveilleux, je n'en reviens pas !", "On a réussi, je suis tellement content !"],
    "surprise": ["Attends… tu as vu ça ? C'est incroyable !", "Qu'est-ce que c'est ? Je n'ai jamais rien vu de pareil !"],
    "peur": ["J'ai peur, quelque chose approche…", "Non, ne t'approche pas, s'il te plaît !"],
    "tristesse": ["Je suis tellement triste, je n'y arrive plus…", "Tout est perdu, je ne sais plus quoi faire."],
    "colère": ["Ça suffit, je suis en colère maintenant !", "Non ! C'est inacceptable, écoute-moi !"],
    "pleurs": ["Je n'arrive pas à m'arrêter de pleurer…", "Ce sont des larmes de bonheur, pardonne-moi."],
    "neutre": ["D'accord, je comprends, continuons.", "Oui, je te suis, vas-y.", "C'est vrai, tu as raison."],
}
STOP = r"^(Scène|Scene|Plan|Acte|Séquence|Sequence|Le|La|Les|Un|Une|Des|Il|Elle|Ils|Elles|Dans|Sur|Avec|Pour|Et|Mais|Ou|Je|Tu|Nous|Vous|Ce|Cette|Crée|Créer|Fais|Faire|Génère|Générer|Raconte|Make|Create|Generate|The|A|An|In|On|With|And|But|He|She|They|It|Les|Puis|Ensuite|Après|Quand|Alors|Son|Sa|Ses|Leur|Leurs)$"

def n_scenes(duration: int) -> int: return max(3, min(8, round(duration / 12)))

def guess_loc(text: str, i: int = 0):
    for rx, name, typ in LOC_KEYS:
        if re.search(rx, text, re.I): return name, typ
    return ["La ville", "La maison", "Le village", "La forêt"][i % 4], ["ville", "maison", "village", "forêt"][i % 4]

def split_clauses(txt: str, n: int):
    parts = [x.strip() for x in re.split(r"(?<=[.!?…])\s+|;\s+|\s+puis\s+|\s+ensuite\s+|\s+then\s+", txt, flags=re.I) if x and x.strip()] or [txt or "Une histoire"]
    while len(parts) < n:
        k = max(range(len(parts)), key=lambda i: len(parts[i])); w = parts[k].split()
        if len(w) < 6: break
        h = len(w) // 2; parts[k:k + 1] = [" ".join(w[:h]), " ".join(w[h:])]
    while len(parts) > n:
        k = min(range(len(parts)), key=lambda i: len(parts[i])); j = k - 1 if k else 1
        lo = min(k, j); parts[lo:lo + 2] = [parts[lo] + " " + parts[lo + 1]]
    return parts

def cut(t, m):
    w = t.split(); return " ".join(w[:m]) + ("…" if len(w) > m else "")      # titres / résumés seulement (jamais du texte prononcé)
def say(t, m): return SR.shorten_text(t, m)      # texte PRONONCÉ : jamais coupé au milieu d'une phrase, jamais de « … »

def heuristic_story(p: dict) -> dict:
    txt = p["prompt"].strip(); n = n_scenes(p["duration"])
    body = re.sub(r"^(Crée|Créer|Fais|Faire|Génère|Générer|Raconte|Make|Create|Generate)\s+", "", txt, flags=re.I)
    names = []
    for w in re.findall(r"\b[A-ZÀ-Ý][a-zà-ÿ]{2,}\b", body):
        if not re.match(STOP, w) and w not in names: names.append(w)
    who = names[:3] or ["Alex", "Sam"]
    roles = ["Héros", "Compagnon", "Allié"]
    req = SR.parse_request(body); parts = req["scenes"][:8] if req["scenes"] else split_clauses(body, n)      # « Scène 1 : … » : une scène par bloc ; le texte avant = description générale (personnages, lieu), pas une scène
    intro_place = SR.place_in(req["intro"]) if req["scenes"] else None
    scenes = []; used_lines = set()
    for i, t in enumerate(parts[:n]):
        a, b = who[i % len(who)], who[(i + 1) % len(who)]
        hit = SR.place_in(t) or intro_place or SR.place_in(body)
        loc, typ = (hit[0], hit[1]) if hit else guess_loc(t, i); e1, e2 = EMOS[i % 6], EMOS[(i + 2) % 6]
        asked = SR.emotion_in(t) or SR.emotion_in(body)[:1] or (["joie"] if re.search(r"rencontr|retrouv|ensemble|dans[ée]|rit|rire|mange|fête|cadeau|heureu", t, re.I) else ["neutre"])     # l'émotion vient de la demande, pas d'un cycle au hasard
        e1, e2 = asked[0], asked[-1]
        def pick(e, clause="", other="", used=used_lines):      # jamais deux fois la même réplique dans le film ; la réplique suit ce que le personnage FAIT dans la demande
            x = SR.template_line(clause, other, used)
            if x: return x
            for x in LINES.get(e, LINES['neutre']) + LINES['neutre']:
                if x not in used: used.add(x); return x
            x = "Oui, bien sûr, continuons."; used.add(x); return x
        sub = SR.subject_clauses(t, who[:2]); structured = bool(req["scenes"])
        def emo_of(c, e): return "neutre" if (not sub.get(c) and structured) or re.search(r"sceptique|doute|froncés|méfian", sub.get(c, ""), re.I) else (SR.emotion_in(sub.get(c, "")) or ["neutre"])[0] if structured else e
        ea, eb = emo_of(a, e1), emo_of(b, e2)
        d = ([] if structured else [{"who": "Narrateur", "text": say(t, 20), "emotion": "neutre"}]) + [{"who": a, "text": pick(ea, sub.get(a, ""), b), "emotion": ea}]
        if len(who) > 1: d.append({"who": b, "text": pick(eb, sub.get(b, ""), a), "emotion": eb})
        scenes.append({"id": i + 1, "title": cut(t, 5), "summary": t, "location": loc, "env_type": typ, "setting_en": SR.setting_for(typ, loc), "present": [n for n in who[:2]], "time": ["jour", "jour", "crépuscule", "nuit"][i % 4], "dialogues": d})
    return {"title": p["name"], "summary": cut(body, 45),
            "characters": [{"name": w, "role": roles[i], "age": 26 + 3 * i, "description": f"{w}, personnage de l'histoire", **{k: v for k, v in SR.character_look(body, w).items() if k in ("gender", "age")}, "look": SR.character_look(body, w)} for i, w in enumerate(who)],
            "structure": {"beginning": scenes[0]["summary"], "development": scenes[len(scenes) // 2]["summary"], "conclusion": scenes[-1]["summary"]},
            "scenes": scenes}

SYS_DIALOGUE = ("Tu écris UNIQUEMENT les répliques d'un court film d'animation, en JSON. Chaque réplique est une phrase courte (6 à 14 mots) que le personnage PRONONCE, dans la langue demandée, naturelle et vivante. "
                "Elle doit correspondre exactement à ce que le personnage fait dans la scène. Interdit : narration, description, nom du personnage au début, indication de jeu, recopier le texte de la scène. "
                'Format : {"scenes":[{"id":1,"dialogues":[{"who":"Prénom","text":"…","emotion":"joie|surprise|peur|tristesse|colère|pleurs|neutre"}]}]}. 2 répliques par scène (une par personnage, dans l\'ordre où ils parlent).')

def valid_line(text: str, names: list, summary: str) -> bool:
    t = (text or "").strip()
    if not 2 <= len(t.split()) <= 22 or SR.is_meta(t) or "…" in t[-2:]: return False
    if re.match(r"^(" + "|".join(map(re.escape, names)) + r")\s+[a-zà-ÿ]", t): return False      # « Sophie répond avec confiance ! » = consigne de scène, pas une parole
    return t.lower().strip(" .!?") not in summary.lower()

def write_dialogues(story: dict, p: dict) -> int:
    """Le LLM écrit les répliques des scènes déjà structurées ; chaque réplique est vérifiée, sinon la réplique du texte (heuristique) est gardée. Retourne le nb de scènes améliorées."""
    names = [c["name"] for c in story["characters"]]
    user = (f"Langue : {p['lang']}. Personnages : " + "; ".join(f"{c['name']} ({c.get('gender') or 'genre inconnu'})" for c in story["characters"]) + ".\nScènes :\n"
            + "\n".join(f"{s['id']}. {s['summary']}" for s in story["scenes"]))
    out = llm.ask_json(SYS_DIALOGUE, user, "story_writer", budget=150, max_tokens=700)
    n = 0
    for sc in (out or {}).get("scenes", []) if isinstance(out, dict) else []:
        tgt = next((s for s in story["scenes"] if str(s["id"]) == str(sc.get("id"))), None)
        if not tgt: continue
        good = [{"who": d["who"], "text": d["text"].strip(), "emotion": norm_emotion(d.get("emotion"))} for d in sc.get("dialogues", []) if isinstance(d, dict) and d.get("who") in names and valid_line(str(d.get("text", "")), names, tgt["summary"])]
        if good:      # on garde l'ordre des locuteurs du texte ; une réplique refusée est remplacée par celle du texte, jamais supprimée
            pool = list(good); new = []
            for d0 in tgt["dialogues"]:
                k = next((i for i, g in enumerate(pool) if g["who"] == d0["who"]), None)
                new.append(pool.pop(k) if k is not None else d0)
            tgt["dialogues"] = (new + pool)[:3]; n += 1
    return n

SYS_STORY = ("Tu es Story Writer, scénariste d'animations. Réponds UNIQUEMENT par un objet JSON. Respecte exactement les personnages, lieux et événements de la demande, sans les remplacer ; tout nom propre de la demande (prénoms, villes) doit apparaître tel quel dans l'histoire. "
             "Dialogues conversationnels, énergiques, avec émotions marquées (joie, colère, peur, tristesse, pleurs, surprise). "
             "RÈGLES STRICTES : (1) le lieu de chaque scène est EXACTEMENT celui de la demande (si la demande dit qu'ils se rencontrent à la gare, la scène 1 se passe à la gare et on les voit se rencontrer : arrivée, regard, salut) ; jamais un autre décor à la place ; "
             "(2) chaque événement/verbe de la demande (danser, manger, courir, s'embrasser, s'asseoir…) est JOUÉ dans une scène, dans l'ordre de la demande ; "
             "(3) chaque réplique a un champ action_en : ce que le personnage FAIT PHYSIQUEMENT en parlant, en anglais, concret (ex. « shaking hands and smiling », « dancing and laughing », « wiping tears ») ; "
             "(3b) le héros ne doit PAS parler seul face caméra dans toute l'histoire : fais intervenir les autres personnages de la demande (leur réplique ou leur réaction) et place dans present les personnages réellement présents dans CE lieu (le héros seul en ville, l'autre personnage seulement là où il se trouve) ; "
             "(4) chaque scène a setting_en : description visuelle précise du lieu en anglais, et present : la liste des personnages visibles à l'image ; "
             "(5) l'émotion de chaque réplique correspond à la situation de la scène ; "
             "(6) CONTINUITÉ : chaque scène est la SUITE DIRECTE de la précédente (même histoire, au moins un personnage en commun, lieu et moment logiques) ; "
             "(7) les champs text des dialogues ne contiennent QUE les paroles prononcées : jamais de phrase d'introduction (« Voici le scénario… »), de description de plan, de caméra ni d'indication de jeu.")

def story_writer(ctx: Ctx, feedback: str = "") -> dict:
    p = ctx.params(); n = n_scenes(p["duration"])
    ctx.log(f"Analyse de la demande ({len(words(p['prompt']))} mots) : {n} scènes visées, langue {p['lang']}")
    ctx.progress(10)
    user = (f"Demande utilisateur : {p['prompt']}\nStyle : {p['style']}. Durée : {p['duration']} s. Langue des dialogues : {p['lang']}. Nombre de scènes : {n}.\n"
            f"{('Corrections demandées par le superviseur : ' + feedback) if feedback else ''}\n"
            'Format : {"title":str,"summary":str,"characters":[{"name":str,"role":str,"age":int,"description":str}],"structure":{"beginning":str,"development":str,"conclusion":str},'
            '"scenes":[{"id":int,"title":str,"summary":str,"location":str,"setting_en":str,"present":[str],"env_type":"gare|ville|village|champ|forêt|laboratoire|maison|plage|montagne|café|restaurant|école|parc|bureau|aéroport|hôpital|musée|bibliothèque|église","time":"jour|nuit|crépuscule","dialogues":[{"who":str,"text":str,"emotion":"joie|colère|peur|pleurs|tristesse|surprise|neutre","action_en":str}]}]}')
    if screenplay.is_screenplay(p["prompt"]):      # scénario déjà écrit : scènes, plans, répliques et personnages repris TELS QUELS (aucune invention)
        story = screenplay.build(p["prompt"]); got = screenplay.translate(story, llm.ask_json)
        total = min(300, int(story["duration"]))
        if total != p["duration"]:
            from ..db import SessionLocal
            with SessionLocal() as db: pr = ctx.project(db); pr.duration = total; db.commit()
            ctx.log(f"Durée portée à {total // 60}:{total % 60:02d} d'après les horaires de votre scénario ({p['duration']} s demandées dans le formulaire)", "warn")
        n_pl = sum(len(sc["plans"]) for sc in story["scenes"])
        ctx.log(f"Scénario écrit reconnu : {len(story['scenes'])} scènes, {n_pl} plans, {sum(len(sc['dialogues']) for sc in story['scenes'])} répliques reprises mot pour mot, personnages : {', '.join(c['name'] for c in story['characters'])}")
        gtxt = ", ".join(f"{c['name']} ({'femme' if c.get('gender') == 'woman' else 'homme' if c.get('gender') == 'man' else 'genre inconnu'})" for c in story["characters"]); ctx.log(f"Genre des personnages : {gtxt} (modifiable dans le Studio, onglet Scénario)")
        unk = [c["name"] for c in story["characters"] if not c.get("gender")]
        if unk: ctx.log(f"Genre non déterminé pour {', '.join(unk)} : écrivez « homme » ou « femme » dans la description du personnage, ou choisissez-le dans le Studio avant de valider (image et voix en dépendent)", "warn")
        try:
            lw = screenplay.lint(story); story["lint"] = lw
            for x in lw[:8]: ctx.log(f"Scénario — scène {x['scene']} plan {x['plan']} : {x['type']} difficile à filmer en 3-5 s ; suggestion : {x['suggestion']}.", "warn")
        except Exception as e: ctx.log(f"Contrôle du scénario indisponible ({str(e)[:100]})", "info")
        ctx.log(f"Plans traduits pour l'image : {got} par le LLM, {n_pl - got} par règles" + (f" — attention : ≈ {n_pl} clips à générer sur Kaggle (≈ {n_pl * 2 + 15} min)" if n_pl > 12 else ""), "info")
        story["source"] = "scénario fourni"; sanitize_story(story, keep=True); ctx.put(story=story); ctx.progress(100)
        return story
    structured = bool(SR.parse_request(p["prompt"])["scenes"]) or len(words(p["prompt"])) >= 90
    if structured:      # demande détaillée (scènes écrites) : la STRUCTURE (lieux, actions, tenues) vient de votre texte, le LLM n'écrit que les répliques (court : quelques dizaines de secondes, pas 10 min)
        story = heuristic_story(p); src = "texte de la demande"
        got = write_dialogues(story, p)
        if got: src = f"texte de la demande + répliques IA ({got} scène(s))"
        else: ctx.log("LLM indisponible ou trop lent : répliques construites à partir de ce que fait chaque personnage dans votre texte.", "warn")
    else:
        story = llm.ask_json(SYS_STORY, user, "story_writer", budget=240, max_tokens=1800)
        src = "LLM"
        if not story or not story.get("scenes") or not story.get("characters"):
            story, src = heuristic_story(p), "heuristique"
            ctx.log("LLM indisponible ou réponse invalide : scénario construit à partir de votre texte (sans réécriture IA).", "warn")
    story["source"] = src; sanitize_story(story)
    ctx.put(story=story); ctx.progress(100)
    ctx.log(f"Histoire « {story['title']} » : {len(story['characters'])} personnages, {len(story['scenes'])} scènes (source : {src})")
    return story

def llm_review(ctx: Ctx, story: dict, p: dict, issues: list, fixes: list) -> None:
    """Le LLM relit le scénario avec la bible commune : il signale les incohérences et propose de nouvelles RÉPLIQUES (jamais de changement de lieu, de nom ou d'action)."""
    from . import bible
    try:
        names = [c["name"] for c in story["characters"]]
        brief = [{"scene": sc["id"], "resume": sc.get("summary", "")[:160], "repliques": [{"i": k, "qui": d["who"], "texte": d["text"]} for k, d in enumerate(sc["dialogues"])]} for sc in story["scenes"]]
        out = bible.ask(ctx, "Script Doctor", "Relis ce scénario par rapport à la demande de l'utilisateur. Liste les incohérences (lieu, noms, actions, émotions, continuité) et, SEULEMENT pour les répliques fausses, creuses ou hors-sujet, propose une réplique française naturelle (≤ 20 mots) du même personnage. Format : {\"problemes\":[\"...\"],\"repliques\":[{\"scene\":1,\"i\":0,\"texte\":\"...\"}]}",
                        "DEMANDE DE L'UTILISATEUR :\n" + p["prompt"][:2500] + "\n\nSCÉNARIO ACTUEL :\n" + json.dumps(brief, ensure_ascii=False)[:5000], max_tokens=2200)
        if not out: return
        for pb in (out.get("problemes") or [])[:5]:
            if isinstance(pb, str) and pb.strip(): issues.append("LLM : " + pb.strip()[:160])
        n = 0
        for r in (out.get("repliques") or [])[:12]:
            try: sc = next(x for x in story["scenes"] if x["id"] == int(r["scene"])); d = sc["dialogues"][int(r["i"])]; t = str(r["texte"]).strip()
            except Exception: continue
            if d["who"] != "Narrateur" and valid_line(t, names, sc.get("summary", "")) and t != d["text"]: d["text"] = t; n += 1
        if n: fixes.append(f"{n} réplique(s) réécrite(s) par le LLM après relecture")
        ctx.log(f"Script Doctor : relecture par {llm.using()} — {len(out.get('problemes') or [])} remarque(s), {n} réplique(s) améliorée(s)")
    except Exception as e: ctx.log(f"Script Doctor : relecture LLM ignorée ({type(e).__name__})", "warn")


def script_doctor(ctx: Ctx, feedback: str = "") -> dict:
    story = json.loads(json.dumps(ctx.get("story"))); p = ctx.params(); issues, fixes = [], []
    if story.get("source") == "scénario fourni":      # le scénario écrit par l'utilisateur n'est jamais réécrit : on vérifie seulement la cohérence
        known = {c["name"] for c in story["characters"]} | {"Narrateur"}
        for sc_ in story["scenes"]:
            for pl in sc_["plans"]:
                for d in pl["dialogues"]:
                    if d["who"] not in known: issues.append(f"Scène {sc_['id']} : « {d['who']} » parle sans être déclaré"); story["characters"].append({"name": d["who"], "role": "Personnage", "age": 30, "gender": "man", "description": d["who"], "look": {}}); known.add(d["who"])
        spoken = sum(est_seconds(d["text"]) for sc_ in story["scenes"] for d in sc_["dialogues"])
        rep = {"issues": issues, "fixes": ["Scénario fourni conservé tel quel (aucune réécriture)"], "estimated_spoken_seconds": round(spoken, 1), "target": p["duration"], "scenes": len(story["scenes"]), "wanted_scenes": len(story["scenes"])}
        ctx.put(story=story, doctor=rep); ctx.progress(100); ctx.log(f"Script Doctor : scénario fourni conservé tel quel ({len(story['scenes'])} scènes, {round(spoken)} s de parole)")
        return rep
    ctx.progress(10)
    names = {c["name"] for c in story["characters"]} | {"Narrateur"}
    for s in story["scenes"]:
        s.setdefault("env_type", guess_loc(s.get("summary", ""), s["id"])[1]); s.setdefault("time", "jour")
        last = None
        for d in list(s["dialogues"]):
            d.setdefault("emotion", "neutre")
            if d["who"] not in names:
                issues.append(f"Scène {s['id']} : « {d['who']} » parle sans être déclaré"); story["characters"].append({"name": d["who"], "role": "Figurant", "age": 30, "description": f"{d['who']}, personnage secondaire"}); names.add(d["who"]); fixes.append(f"Personnage {d['who']} ajouté")
            if last and last["text"].strip().lower() == d["text"].strip().lower():
                s["dialogues"].remove(d); issues.append(f"Scène {s['id']} : réplique répétée"); fixes.append("Répétition supprimée"); continue
            last = d
        if not s["dialogues"]:
            issues.append(f"Scène {s['id']} sans dialogue"); s["dialogues"].append({"who": "Narrateur", "text": say(s.get("summary") or s["title"], 18), "emotion": "neutre"}); fixes.append(f"Narration ajoutée scène {s['id']}")
    ctx.progress(40)
    i2, f2 = SR.enforce_script(story, p["prompt"]); issues += i2; fixes += f2     # lieux, actions, gestes : STRICT
    i3, f3 = SR.enforce_names(story, p["prompt"]); issues += i3; fixes += f3        # noms propres : STRICT
    rm = SR.clean_dialogues(story)
    if rm: issues.append(f"{len(rm)} réplique(s) d'instruction retirée(s) : « {rm[0]} »"); fixes.append("Texte d'instruction retiré des dialogues")
    i4, f4 = SR.enforce_continuity(story); issues += i4; fixes += f4
    for sc_ in SR.enforce_char_actions(story, p["prompt"]): pass
    dec = SR.decor_details(p["prompt"]); pl_ = SR.places_in(p["prompt"])
    for sc_ in story["scenes"]:      # décor écrit par l'utilisateur : même liste dans toutes les scènes du lieu
        if dec and (len(pl_) <= 1 or (pl_ and sc_.get("env_type") == pl_[0][1])): sc_["decor_en"] = dec
    fl = SR.unify_location(story, p["prompt"])
    if fl: issues.append(f"Lieu unique demandé : scène(s) {', '.join(fl)} dans un autre décor"); fixes.append("Toutes les scènes placées dans le même lieu (même décor, même heure ; seul l'angle de caméra change)")
    ns = SR.split_long_lines(story)
    if ns: fixes.append(f"{ns} réplique(s) longue(s) coupée(s) aux phrases (~5 s de parole par plan)")
    ctx.progress(50)
    want = n_scenes(p["duration"])
    if len(story["scenes"]) < 3 and story.get("source") != "scénario fourni": issues.append("Moins de 3 scènes")
    spoken = sum(est_seconds(d["text"]) for s in story["scenes"] for d in s["dialogues"])
    if spoken > p["duration"] * 0.7:       # marge pour les pauses entre répliques et l'attaque de chaque plan
        issues.append(f"Dialogues trop longs ({spoken:.0f}s pour {p['duration']}s)")
        for sc_ in story["scenes"]:      # la narration répète souvent la demande : on la retire d'abord (jamais les répliques des personnages)
            while spoken > p["duration"] * 0.7 and any(d["who"] == "Narrateur" for d in sc_["dialogues"]) and any(d["who"] != "Narrateur" for d in sc_["dialogues"]):
                nd = next(d for d in sc_["dialogues"] if d["who"] == "Narrateur"); sc_["dialogues"].remove(nd); spoken -= est_seconds(nd["text"]); fixes.append(f"Narration de la scène {sc_['id']} retirée (durée demandée {p['duration']}s)")
        k = max(1.0, spoken / (p["duration"] * 0.75)); 
        for s in story["scenes"]:
            for d in s["dialogues"]: d["text"] = say(d["text"], max(6, int(len(d["text"].split()) / k)))
        fixes.append("Répliques raccourcies")
    if not any(d["emotion"] not in ("neutre",) for s in story["scenes"] for d in s["dialogues"]): issues.append("Aucune émotion marquée")
    # réécriture LLM facultative si le scénario est insuffisant
    # (v18) plus de réécriture complète par le LLM ici : elle coûtait jusqu'à 10 min et pouvait défaire le respect strict de la demande ; les règles ci-dessous corrigent de façon déterministe
    rep = {"issues": issues, "fixes": fixes, "estimated_spoken_seconds": round(spoken, 1), "target": p["duration"], "scenes": len(story["scenes"]), "wanted_scenes": want}
    story["source"] = story.get("source", "")
    llm_review(ctx, story, p, issues, fixes)      # relecture par le LLM (distant gratuit de préférence), après les règles ; chaque correction est vérifiée
    sanitize_story(story); SR.enforce_script(story, p["prompt"]); SR.enforce_names(story, p["prompt"]); SR.unify_location(story, p["prompt"]); SR.enforce_continuity(story); SR.split_long_lines(story); ctx.put(story=story, doctor=rep); ctx.progress(100)
    ctx.log(f"Script Doctor : {len(issues)} problème(s), {len(fixes)} correction(s) appliquée(s)")
    return rep

import unicodedata
EMO_SYN = {"joie": "joie joyeux joyeuse bonheur heureux heureuse content enthousiasme enthousiaste excitation euphorie soulagement fierte amusement rire gaiete",
           "colère": "colere rage fureur furieux furieuse enerve enervee irritation irrite agace exasperation hostile haine indignation",
           "peur": "peur angoisse anxiete anxieux inquietude inquiet terreur effroi panique crainte stress nervosite appehension apprehension mefiance suspicion",
           "pleurs": "pleurs larmes sanglots sanglot desespoir detresse chagrin",
           "tristesse": "tristesse triste melancolie nostalgie deception abattement desolation regret culpabilite solitude resignation",
           "surprise": "surprise etonnement etonne stupeur choc incredulite stupefaction",
           "neutre": "neutre calme serein sérieux serieux determination determine curiosite"}
def norm_emotion(e) -> str:
    """Ramène n'importe quelle émotion (LLM compris : « angoisse », « rage »…) à l'une des 7 émotions gérées."""
    t = unicodedata.normalize("NFKD", str(e or "neutre").strip().lower()).encode("ascii", "ignore").decode()
    for k, words in EMO_SYN.items():
        if t == unicodedata.normalize("NFKD", k).encode("ascii", "ignore").decode() or t in words.split(): return k
    for k, words in EMO_SYN.items():
        if any(w[:5] in t for w in words.split() if len(w) >= 5): return k
    return "neutre"

def sanitize_story(story: dict, keep: bool = False) -> dict:
    for sc in story.get("scenes", []):
        for d in sc.get("dialogues", []): d["emotion"] = norm_emotion(d.get("emotion")); d.setdefault("who", "Narrateur"); d.setdefault("text", "")
    if keep: return story      # scénario fourni par l'utilisateur : répliques intactes
    SR.clean_dialogues(story)      # jamais d'instruction ou de description dans la voix ni dans les sous-titres
    return story

CAMS = {"peur": ("plan serré, léger tremblement", "caméra à l'épaule, mouvement nerveux", "éclairage contrasté, ombres dures", "tendue"),
        "colère": ("gros plan sur le visage", "travelling avant rapide", "lumière rouge chaude", "intense"),
        "tristesse": ("plan rapproché, profondeur de champ faible", "caméra lente, immobile", "lumière froide et douce", "mélancolique"),
        "joie": ("plan moyen dynamique", "travelling latéral", "lumière chaude et lumineuse", "joyeuse"),
        "pleurs": ("gros plan sur les larmes", "zoom lent", "lumière douce et bleutée", "émouvante"),
        "surprise": ("plan large puis zoom", "zoom avant rapide", "lumière vive", "étonnante"),
        "neutre": ("plan d'ensemble", "panoramique lent", "lumière naturelle", "calme")}
TRANS = ["fondu enchaîné", "coupe franche", "fondu enchaîné", "balayage"]

def director(ctx: Ctx, feedback: str = "") -> dict:
    story = sanitize_story(ctx.get("story")); ctx.put(story=story); direction = {}
    ctx.progress(10)
    for i, s in enumerate(story["scenes"]):
        emos = [d["emotion"] for d in s["dialogues"] if d["emotion"] != "neutre"] or ["neutre"]
        emo = max(set(emos), key=emos.count); fr, mv, li, mood = CAMS.get(emo, CAMS["neutre"])
        fr = re.sub(r"(,| puis)? ?(léger tremblement|zoom( avant| lent| rapide)?)", "", fr).strip(" ,") or "plan moyen"; mv = "caméra fixe sur trépied, aucun mouvement de caméra"      # demande utilisateur : la caméra ne bouge pas, seuls les personnages bougent
        night = {"nuit": "ambiance nocturne, lumières artificielles", "crépuscule": "lumière dorée de fin de journée"}.get(s.get("time"), "")
        direction[str(s["id"])] = {"framing": fr, "camera": mv, "movement": mv, "lighting": (li + ("; " + night if night else "")), "mood": mood,
                                   "transition": TRANS[i % len(TRANS)] if i < len(story["scenes"]) - 1 else "fondu au noir", "dominant_emotion": emo}
        ctx.progress(10 + 85 * (i + 1) / len(story["scenes"]))
    ctx.put(direction=direction); ctx.progress(100)
    ctx.log(f"Mise en scène définie pour {len(direction)} scènes (cadrage, caméra, lumière, transitions)")
    return direction
