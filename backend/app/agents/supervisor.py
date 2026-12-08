"""Agent 12 — Quality Supervisor : contrôle réel des livrables, score /100, décision, nouvelle instruction."""
import json, logging, re
from pathlib import Path
from PIL import Image
from .. import settings_store
from ..media import ffutil
from .common import Ctx, est_seconds, resolution

log = logging.getLogger("supervisor")
OK, PART, NO = "ok", "partial", "fail"
VAL = {OK: 1.0, PART: .5, NO: 0.0}
def C(label, status, detail="", weight=1.0, critical=False): return {"label": label, "status": status, "detail": detail, "weight": weight, "critical": critical}
def img_ok(p):
    try:
        with Image.open(p) as im: im.verify()
        return True
    except Exception: return False

def check_story(ctx):
    s = ctx.get("story"); p = ctx.params(); rep = ctx.get("doctor", {}); out = []
    given = bool(s and s.get("source") == "scénario fourni")     # scénario écrit par l'utilisateur : 1 scène suffit (on ne l'allonge pas)
    need = 1 if given else 3
    ok = bool(s and len(s.get("scenes", [])) >= need and s.get("characters"))
    out.append(C(f"JSON valide et ≥ {need} scène{'s' if need > 1 else ''}", OK if ok else NO, f"{len((s or {}).get('scenes', []))} scènes", 2, True))
    names = {c["name"] for c in s["characters"]} | {"Narrateur"}; bad = [d["who"] for sc in s["scenes"] for d in sc["dialogues"] if d["who"] not in names]
    out.append(C("Locuteurs déclarés", OK if not bad else NO, ", ".join(set(bad)), 1))
    if s.get("source") == "scénario fourni":      # scénario écrit : on vérifie qu'il est repris fidèlement (répliques mot pour mot, personnages déclarés, lieu, plans)
        norm = lambda t: re.sub(r"\s+", " ", t).strip()
        flat = norm(p["prompt"]); lost = [d["text"][:40] for sc in s["scenes"] for d in sc["dialogues"] if norm(d["text"]) not in flat]
        out.append(C("Répliques du scénario reprises mot pour mot", OK if not lost else NO, "; ".join(lost[:3]), 3, bool(lost)))
        nopl = [str(sc["id"]) for sc in s["scenes"] if not sc.get("plans")]
        out.append(C("Plans du scénario repris (un plan écrit = un plan filmé)", OK if not nopl else NO, ", ".join(nopl), 2, bool(nopl)))
        out.append(C("Lieu du scénario joué dans chaque scène", OK if all(sc.get("env_type") for sc in s["scenes"]) else NO, "", 2))
        out.append(C("Personnages du scénario repris", OK if len(s["characters"]) >= 1 else NO, ", ".join(c["name"] for c in s["characters"]), 2, True))
        return out
    from . import script_rules as SR0
    ents = SR0.prompt_names(p["prompt"]); miss = SR0.missing_names(s, p["prompt"]); strict0 = NO if rep else PART   # avant le Script Doctor : partiel (il corrige) ; après : bloquant
    out.append(C("Respect de la demande (noms propres repris)", OK if not miss else strict0, "manquants : " + ", ".join(miss) if miss else f"{len(ents)} nom(s) repris", 2, bool(miss and rep)))
    sp = rep.get("estimated_spoken_seconds", 0); out.append(C("Durée des dialogues compatible", OK if sp <= p["duration"] * .9 else PART, f"{sp}s de parole pour {p['duration']}s", 1))
    from . import script_rules as SR
    gaps = SR.script_gaps(s, p["prompt"]); strict = NO if rep else PART      # avant le Script Doctor : partiel (il corrigera) ; après : bloquant
    out.append(C("Lieux de la demande joués (ex. la gare)", OK if not gaps["places"] else strict, ", ".join(gaps["places"]), 2))
    out.append(C("Actions de la demande jouées (danser, manger…)", OK if not gaps["actions"] else strict, ", ".join(gaps["actions"]), 2))
    out.append(C("Chaque scène a des actions physiques", OK if not gaps["scenes_without_action"] else PART, ", ".join(gaps["scenes_without_action"]), 1))
    meta = [d["text"][:50] for sc in s["scenes"] for d in sc["dialogues"] if SR.is_meta(d["text"])]
    out.append(C("Aucun texte d'instruction dans les dialogues et sous-titres", OK if not meta else NO, "; ".join(meta[:3]), 3, bool(meta and rep)))
    cg = SR.continuity_gaps(s)
    out.append(C("Continuité : chaque scène prolonge la précédente", OK if not cg else (NO if rep else PART), "scènes sans lien : " + ", ".join(cg) if cg else "", 2))
    out.append(C("Émotions marquées présentes", OK if any(d["emotion"] != "neutre" for sc in s["scenes"] for d in sc["dialogues"]) else PART, "", 1))
    return out

def check_characters(ctx):
    cs = ctx.get("characters", []); out = [C("Une fiche par personnage", OK if cs and len(cs) == len(ctx.get("story")["characters"]) else NO, f"{len(cs)} fiche(s)", 2, True)]
    bad = [c["name"] for c in cs if not img_ok(c.get("ref_path", ""))]; out.append(C("Images de référence valides", OK if not bad else NO, ", ".join(bad), 2, True))
    need = ("clothes", "hair", "colors", "build", "expressions", "palette"); inc = [c["name"] for c in cs if any(not c.get(k) for k in need)]
    out.append(C("Fiches complètes (vêtements, coiffure, couleurs, morphologie, expressions)", OK if not inc else PART, ", ".join(inc), 1))
    sigs = [tuple(c["colors"]) for c in cs]; out.append(C("Personnages distincts visuellement", OK if len(set(sigs)) == len(sigs) else PART, "", 1))
    return out

def check_envs(ctx):
    es = ctx.get("environments", []); need = {f"{s['location']}|{s.get('time', 'jour')}" for s in ctx.get("story")["scenes"]}
    miss = need - {e["key"] for e in es}; bad = [e["name"] for e in es if not img_ok(e.get("ref_path", ""))]
    return [C("Chaque lieu de l'histoire a un décor", OK if not miss else NO, ", ".join(miss), 2, True), C("Images de décor valides", OK if not bad else NO, ", ".join(bad), 2, True),
            C("Palette et lumière définies", OK if all(e.get("palette") and e.get("lighting") for e in es) else PART, "", 1)]

def check_storyboard(ctx):
    sh = ctx.get("shots", []); st = ctx.get("story"); p = ctx.params(); tot = sum(s["dur"] for s in sh)
    sc_ids = {s["id"] for s in st["scenes"]}; cov = {s["scene"] for s in sh}
    lines_exp = sum(len(s["dialogues"]) for s in st["scenes"]); lines_got = sum(len(s["lines"]) for s in sh)
    return [C("Toutes les scènes ont des plans", OK if sc_ids <= cov else NO, f"{len(cov)}/{len(sc_ids)} scènes", 2, True),
            C("Durée totale proche de la demande (±15 %)", OK if abs(tot - p["duration"]) <= .15 * p["duration"] else PART, f"{tot:.0f}s pour {p['duration']}s", 2),
            C("Toutes les répliques sont placées dans un plan", OK if lines_got == lines_exp else NO, f"{lines_got}/{lines_exp}", 2, True),
            C("Images de storyboard valides", OK if all(img_ok(Path(ctx.dir("storyboard")) / f"{s['id']}.png") for s in sh) else NO, "", 1)]

def check_prompts(ctx):
    pr = ctx.get("prompts", {}); sh = ctx.get("shots", []); chars = ctx.get("characters", [])
    miss = [s["id"] for s in sh if s["id"] not in pr]; nodesc = [s["id"] for s in sh if s["id"] in pr and not all(c["name"] in pr[s["id"]]["positive"] for c in chars if c["name"] in s["characters"])]
    return [C("Un prompt par plan", OK if not miss else NO, ", ".join(miss), 2, True), C("Description exacte des personnages dans chaque prompt", OK if not nodesc else PART, ", ".join(nodesc), 2),
            C("Contraintes de cohérence présentes", OK if all("identical" in v["positive"] for v in pr.values()) else PART, "", 1)]

def check_video(ctx):
    sh = ctx.get("shots", []); clips = ctx.get("clips", {}); vm = ctx.get("video_meta", {}); chars = {c["name"]: c for c in ctx.get("characters", [])}; p = ctx.params(); out = []
    bad_file, bad_dur, bad_res, black, still, wrong = [], [], [], [], [], []
    for s in sh:
        c = clips.get(s["id"])
        if not c or not Path(c["path"]).exists(): bad_file.append(s["id"]); continue
        try: pr = ffutil.probe(c["path"])
        except Exception: bad_file.append(s["id"]); continue
        if not pr["video"] or not ffutil.decodes_ok(c["path"]): bad_file.append(s["id"]); continue
        if abs(pr["duration"] - s["dur"]) > max(.6, .12 * s["dur"]) and pr["duration"] < s["dur"] * .88: bad_dur.append(f"{s['id']} ({pr['duration']:.1f}s/{s['dur']}s)")
        if (pr["video"]["w"], pr["video"]["h"]) != (vm.get("w"), vm.get("h")): bad_res.append(s["id"])
        fs = ffutil.frame_stats(c["path"], min(.5, pr["duration"] / 3))
        if fs["luma"] < 8: black.append(s["id"])
        elif fs["motion"] < .15 and pr["duration"] > 2: still.append(s["id"])
        if vm.get("backend") == "local" and fs.get("frame") is not None:
            import numpy as np
            fr = fs["frame"]
            for cn in s["characters"]:
                if cn not in chars: continue
                col = np.array(Image.new("RGB", (1, 1), chars[cn]["palette"]["top"]).getpixel((0, 0)), dtype=np.float32); share = float((np.abs(fr - col).sum(2) < 60).mean())
                if share < .004: wrong.append(f"{s['id']}:{cn}")
    out.append(C("Fichier vidéo valide et lisible", OK if not bad_file else NO, ", ".join(bad_file), 3, True))
    out.append(C("Durée correcte", OK if not bad_dur else PART, ", ".join(bad_dur), 2))
    out.append(C("Résolution conforme", OK if not bad_res else NO, ", ".join(bad_res), 1))
    out.append(C("Image non noire", OK if not black else NO, "plans noirs : " + ", ".join(black) if black else "", 3, True))
    deg = vm.get("degraded") or []
    out.append(C("Plans animés par le modèle vidéo (pas de simple zoom de secours)", OK if not deg else NO, ("plans en zoom : " + ", ".join(deg)) if deg else "", 4, True))
    fl = vm.get("flagged") or []
    out.append(C("Chaque plan validé (un seul exemplaire par personne, plan animé, caméra stable)", OK if not fl else PART, ("plans à revoir (seuls ceux-là seront refaits) : " + ", ".join(fl)) if fl else "", 3))
    c1 = ctx.get("continuity") or {}
    if c1:
        crit1 = c1.get("critical") or []; unf = c1.get("unfixable") or []
        out.append(C("Scene Continuity Supervisor (passe 1) : ordre, dialogues complets, pas de doublon", OK if not crit1 else NO, "; ".join(crit1[:3]), 3, True))
        out.append(C("Scene Continuity Supervisor (passe 1) : séquences cohérentes entre elles", OK if not unf and c1.get("mean", 100) >= 90 else PART, (f"séquences < 80 : {', '.join(unf)}" if unf else f"score moyen {c1.get('mean')}/100"), 2))
    out.append(C("Mouvement présent (pas d'image figée)", OK if not still else PART, ", ".join(still), 1))
    if vm.get("backend") == "local": out.append(C("Personnage cohérent (couleur de référence retrouvée dans le plan)", OK if not wrong else (PART if len(wrong) <= 2 else NO), ", ".join(wrong), 3))
    else: out.append(C("Personnage cohérent (contrôle automatique approximatif sur GPU)", PART, "à confirmer visuellement dans l'onglet Génération vidéo", 1))
    rv_ = vm.get("review") or []; rf_ = c1.get("regen_failed") or []; low_ = [i for i, v in (c1.get("shots") or {}).items() if v.get("score", 100) < 75]
    hard = sorted(set(rv_) | set(rf_) | {i for i in low_ if i in rf_ or i in (c1.get("unfixable") or [])})      # v18o : plans réellement faibles = visage non restauré, régénération échouée, séquence < 75 non corrigée
    if hard:
        why_ = [f"{i}" for i in hard]; det = []
        if rv_: det.append("visage non restauré / à vérifier : " + ", ".join(rv_))
        if rf_: det.append("régénération ciblée échouée : " + ", ".join(rf_))
        if low_: det.append("séquences < 75/100 : " + ", ".join(low_))
        ch_ = C("Qualité des plans : aucun plan faible, visages restaurés avant le montage", NO, " ; ".join(det), 4, True); ch_["human"] = True; out.append(ch_)
    lint_n = len((ctx.get("story") or {}).get("lint") or []); weak = sorted(set(fl) | set(c1.get("unfixable") or []) | set(rv_) | set(rf_) | set(low_))
    out.append(C("Action conforme au scénario (non validée si un plan est signalé : visage manquant, coupure, décor ou continuité douteux)", OK if all(s["action"] for s in sh) and not weak else PART,
                 ("plans signalés : " + ", ".join(weak) if weak else "") + (f" ; {lint_n} action(s) difficile(s) à filmer signalée(s) dans le scénario" if lint_n else ""), 2))
    return out

def check_audio(ctx):
    ls = ctx.get("voice_lines", []); out = []; bad = []; quiet = []; clip = []; desync = []
    for l in ls:
        try: pr = ffutil.probe(l["path"])
        except Exception: bad.append(l["id"]); continue
        a = pr["audio"]
        if not a or a["rate"] != 48000 or a["bits"] != 24: bad.append(l["id"]); continue
        v = ffutil.volume(l["path"])
        if v["mean"] is None or v["mean"] < -38: quiet.append(l["id"])
        if v["max"] is not None and v["max"] > -.5: clip.append(l["id"])
        exp = est_seconds(l["text"]); 
        if not (.35 * exp <= pr["duration"] <= 2.6 * exp + 1): desync.append(f"{l['id']} ({pr['duration']:.1f}s/{exp:.1f}s)")
    exp_n = sum(len(s["lines"]) for s in ctx.get("shots", []))
    out.append(C("Toutes les répliques ont un fichier audio", OK if len(ls) == exp_n and ls else NO, f"{len(ls)}/{exp_n}", 3, True))
    out.append(C("Format WAV 48 kHz / 24 bits", OK if not bad else NO, ", ".join(bad), 2, True))
    out.append(C("Volume suffisant", OK if not quiet else PART, ", ".join(quiet), 1)); out.append(C("Pas de saturation", OK if not clip else PART, ", ".join(clip), 1))
    out.append(C("Durée cohérente avec le texte (synchronisation)", OK if not desync else PART, ", ".join(desync), 2))
    return out

def check_sound(ctx):
    a = ctx.get("audio", {}); m = a.get("music")
    return [C("Musique de fond générée", OK if m and Path(m).exists() else NO, "", 2, True), C("Bruitages et ambiances", OK if a.get("sfx") else PART, f"{len(a.get('sfx', {}))} fichiers", 1),
            C("Durée de la musique ≥ durée prévue", OK if m and ffutil.probe(m)["duration"] >= sum(s["dur"] for s in ctx.get("shots", [])) else PART, "", 1)]

def check_edit(ctx):
    e = ctx.get("edit", {}); sh = ctx.get("shots", []); p = ctx.params(); out = []
    f = e.get("final")
    if not f or not Path(f).exists(): return [C("Fichier MP4 produit", NO, "absent", 3, True)]
    pr = ffutil.probe(f); exp = sum(t["dur"] for t in e["timeline"]); w, h = resolution(p["format"], p["quality"])
    out.append(C("MP4 H.264 + AAC lisible", OK if pr["video"] and pr["video"]["codec"] == "h264" and pr["audio"] and pr["audio"]["codec"] == "aac" and ffutil.decodes_ok(f) else NO, "", 3, True))
    out.append(C("Ordre des scènes respecté", OK if [t["shot"] for t in e["timeline"]] == [s["id"] for s in (sorted(sh, key=lambda x: (ctx.get('order') or []).index(x['id'])) if ctx.get('order') else sh)] else NO, "", 2))
    out.append(C("Durée finale = somme des plans (±1,5 s)", OK if abs(pr["duration"] - exp) <= 1.5 else PART, f"{pr['duration']:.1f}s vs {exp:.1f}s", 2))
    out.append(C("Résolution et format", OK if pr["video"] and (pr["video"]["w"], pr["video"]["h"]) == (w, h) else NO, f"{pr['video'] and pr['video']['w']}x{pr['video'] and pr['video']['h']}", 1))
    v = ffutil.volume(f); out.append(C("Volume audio global", OK if v["mean"] is not None and -40 < v["mean"] < -6 else PART, f"{v['mean']} dB", 1))
    from . import continuity as CT
    for lab, st_, det, wgt, crit in CT.review_final(ctx): out.append(C(lab, {"ok": OK, "part": PART, "no": NO}[st_], det, wgt, crit))     # Scene Continuity Supervisor, passe 2 (vidéo assemblée)
    n_l = sum(len(s["lines"]) for s in sh); out.append(C("Sous-titres pour chaque réplique", OK if e.get("subtitles") == n_l else PART, f"{e.get('subtitles')}/{n_l}", 1))
    return out

CHECKS = {"story_writer": check_story, "script_doctor": check_story, "director": None, "character_designer": check_characters, "environment_designer": check_envs,
          "storyboard_artist": check_storyboard, "prompt_engineer": check_prompts, "video_generator": check_video, "voice_actor": check_audio, "sound_designer": check_sound, "video_editor": check_edit}
INSTR = {"video_generator": "Régénérer les clips fautifs en conservant exactement les caractéristiques des personnages de référence.", "story_writer": "Réécrire en reprenant tous les noms et événements de la demande.",
         "voice_actor": "Régénérer les répliques fautives (format 48 kHz / 24 bits, volume et durée cohérents).", "video_editor": "Refaire le montage en respectant l'ordre et la durée des plans."}

def review(ctx: Ctx, stage: str, attempt: int) -> dict:
    fn = CHECKS.get(stage)
    if fn is None:
        d = ctx.get("direction", {}); n = len(ctx.get("story")["scenes"])
        checks = [C("Mise en scène pour chaque scène", OK if len(d) == n else NO, f"{len(d)}/{n}", 2, True), C("Cadrage, caméra et lumière renseignés", OK if all(v.get("framing") and v.get("lighting") for v in d.values()) else PART, "", 1)]
    else:
        try: checks = fn(ctx)
        except Exception as e:
            log.exception("Le superviseur a échoué sur %s", stage); checks = [C("Contrôle exécutable", NO, f"erreur interne : {e}", 3, True)]
    tw = sum(c["weight"] for c in checks); score = round(100 * sum(c["weight"] * VAL[c["status"]] for c in checks) / tw) if tw else 0
    crit = [c for c in checks if c["critical"] and c["status"] == NO]; thr = int(settings_store.get("pass_score") or 70); maxa = int(settings_store.get("max_attempts") or 3)
    ok = score >= thr and not crit
    fails = [f"{c['label']}{(' : ' + c['detail']) if c['detail'] else ''}" for c in checks if c["status"] != OK]
    human = any(c.get("human") and c["status"] == NO for c in checks)      # v18o : plan faible = jamais « VALIDÉ » ; pas de nouvel essai GPU automatique, c'est vous qui décidez
    decision = "VALIDÉ" if ok else ("VALIDATION HUMAINE REQUISE" if human else ("CORRECTION DEMANDÉE" if attempt < maxa else "VALIDATION HUMAINE REQUISE"))
    instr = "" if ok else (INSTR.get(stage, "Corriger les points signalés.") + " Points à corriger : " + " ; ".join(fails))
    return {"stage": stage, "attempt": attempt, "score": score, "ok": ok, "decision": decision, "checks": checks, "instruction": instr, "human": human}
