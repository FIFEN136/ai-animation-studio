"""Scene Continuity Supervisor.

Intervient à DEUX moments (et jamais sur le GPU : tous les contrôles tournent en local, sans consommer d'heures Kaggle) :
  - passe 1, après la génération des clips : ordre, doublons, raccords visuels entre séquences consécutives, dérive des personnages,
    dialogues complets, voix qui tiennent dans le plan. Ne régénère que les séquences vraiment défectueuses (voir review_clips) ;
  - passe 2, après le montage : vidéo entière (images figées, noirs, dialogues perdus/répétés/coupés, raccords).

Les mesures visuelles sont des heuristiques (histogrammes de couleur sur images réduites) : elles détectent un changement franc de
personnage/décor, pas une différence de visage subtile.
"""
import hashlib, re, subprocess
from collections import Counter
from pathlib import Path
import numpy as np
from ..media import ffutil
from .common import Ctx

AGENT = "scene_continuity"
WEIGHTS = {"char": .25, "narr": .25, "visual": .20, "dial": .15, "audio": .10, "order": .05}     # pondérations demandées
EXTRA_GPU_MIN = 25          # temps GPU maximum accepté pour la correction automatique de toute la vidéo (économie des heures Kaggle)
MAX_REGEN = 2               # séquences régénérées au plus, en UN seul lot (un seul chargement du modèle)


def _grab(path, t, size=(64, 36)):
    try:
        r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{max(t, 0):.2f}", "-i", str(path), "-frames:v", "1", "-vf", f"scale={size[0]}:{size[1]}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, timeout=60)
    except Exception:
        return None
    n = size[0] * size[1] * 3
    return np.frombuffer(r.stdout[:n], dtype=np.uint8).reshape(size[1], size[0], 3) if len(r.stdout) >= n else None


def _hist(a):
    q = (a // 64).reshape(-1, 3).astype(int); h = np.bincount(q[:, 0] * 16 + q[:, 1] * 4 + q[:, 2], minlength=64).astype(float); return h / max(h.sum(), 1)


def sim(a, b):
    """Ressemblance de deux images (0..1) : intersection d'histogrammes de couleur."""
    return 1.0 if a is None or b is None else float(np.minimum(_hist(a), _hist(b)).sum())


def _scale(x, lo, hi): return max(0.0, min(1.0, (x - lo) / (hi - lo)))


def _kf(path):
    try:
        from PIL import Image
        return np.asarray(Image.open(path).convert("RGB").resize((64, 36)), dtype=np.uint8)
    except Exception:
        return None


def review_clips(ctx: Ctx, shots: list, clips: dict) -> dict:
    """Passe 1. Retourne {shots:{id:{score,issues,sub,critical,cause}}, junctions:[...], critical:[...], regen:[ids], fade:[ids], mean}."""
    keyframes = ctx.get("keyframes") or {}; vl = ctx.get("voice_lines") or []; story = ctx.get("story") or {"scenes": []}
    out = {"shots": {}, "junctions": [], "critical": [], "regen": [], "fade": [], "local_fix": []}
    # --- dialogues du scénario vs lignes attribuées aux plans (complets, sans doublon, bon personnage)
    story_lines = [(d.get("who"), d.get("text")) for sc in story["scenes"] for d in sc.get("dialogues", [])]
    shot_lines = [(l["who"], l["text"]) for s in shots for l in s["lines"]]
    lost = Counter(story_lines) - Counter(shot_lines); extra = Counter(shot_lines) - Counter(story_lines)
    if lost: out["critical"].append(f"{sum(lost.values())} réplique(s) du scénario absente(s) des plans")
    if extra: out["critical"].append(f"{sum(extra.values())} réplique(s) en trop ou dupliquée(s)")
    ids = [s["id"] for s in shots]
    if len(set(ids)) != len(ids): out["critical"].append("plans dupliqués dans la liste")
    frames = {}
    for s in shots:                         # images utiles, extraites une seule fois par clip
        c = clips.get(s["id"])
        if c and Path(c["path"]).exists():
            try: d = ffutil.probe(c["path"])["duration"]
            except Exception: d = 0
            frames[s["id"]] = {"first": _grab(c["path"], 0.05), "mid": _grab(c["path"], d / 2), "last": _grab(c["path"], max(d - 0.15, 0)), "dur": d}
    prev = None
    for i, s in enumerate(shots):
        sid = s["id"]; sub = {k: 1.0 for k in WEIGHTS}; issues = []; cause = None; f = frames.get(sid)
        if not f or f["first"] is None:
            sub["order"] = 0.0; sub["char"] = 0.0; sub["visual"] = 0.0; issues.append("clip absent ou illisible"); out["critical"].append(f"clip {sid} absent ou illisible"); cause = "clip"
        else:
            kf = _kf(keyframes[sid]) if sid in keyframes else None
            drift = min(sim(f["first"], f["last"]), sim(kf, f["mid"]) if kf is not None else 1.0)
            sub["char"] = _scale(drift, .25, .60)
            if sub["char"] < .7: issues.append(f"personnage/décor qui dérive dans le plan (ressemblance {drift:.2f})"); cause = "animation"
            for o, g in frames.items():      # un plan identique à un autre = séquence dupliquée
                if o != sid and ids.index(o) > i and f["mid"] is not None and g["mid"] is not None and float(np.abs(f["mid"].astype(int) - g["mid"].astype(int)).mean()) < .4:
                    sub["order"] = 0.0; issues.append(f"identique au plan {o} (séquence dupliquée)"); out["critical"].append(f"{sid} dupliqué avec {o}"); cause = "clip"
            if prev is not None and frames.get(prev["id"]) and frames[prev["id"]]["last"] is not None:
                same = prev["scene"] == s["scene"]; jv = sim(frames[prev["id"]]["last"], f["first"])
                jn = 1.0
                if prev["lines"] and s["lines"] and prev["lines"][-1]["text"] == s["lines"][0]["text"]: jn = 0.0; issues.append("réplique répétée au raccord"); out["critical"].append(f"réplique répétée entre {prev['id']} et {sid}")
                jscore = round(100 * (.5 * (_scale(jv, .25, .60) if same else 1.0) + .5 * jn))
                out["junctions"].append({"from": prev["id"], "to": sid, "same_scene": same, "similarity": round(jv, 2), "score": jscore})
                if same: sub["visual"] = _scale(jv, .25, .60)
                if same and sub["visual"] < .7: issues.append(f"raccord visuel faible avec {prev['id']} (ressemblance {jv:.2f})")
                if jscore < 90 and same: out["fade"].append(sid)
            if ffutil.frame_stats(clips[sid]["path"], min(.5, f["dur"] / 3))["luma"] < 8: sub["visual"] = 0.0; issues.append("image noire"); cause = "animation"
        # dialogue / audio : toutes les répliques du plan ont une voix et tiennent dans le plan
        mine = [l for l in vl if l.get("shot") == sid]
        if len(mine) != len(s["lines"]) or any(l["speaker"] != x["who"] for l, x in zip(mine, s["lines"])): sub["dial"] = 0.0; issues.append("répliques du plan non attribuées/complètes"); cause = cause or "voix"
        need = sum(l["dur"] + .2 for l in mine) + (.25 + .3 if mine else 0)
        if f and mine and need > f["dur"] + .6: sub["dial"] = min(sub["dial"], .5); issues.append(f"parole ({need:.1f}s) plus longue que le plan ({f['dur']:.1f}s) : dialogue coupé"); out["critical"].append(f"dialogue coupé dans {sid}"); cause = cause or "montage"
        if mine and any((not Path(l["path"]).exists()) or l["dur"] < .2 for l in mine): sub["audio"] = 0.0; issues.append("fichier voix manquant ou vide"); cause = cause or "voix"
        score = round(100 * sum(WEIGHTS[k] * sub[k] for k in WEIGHTS))
        out["shots"][sid] = {"score": score, "sub": {k: round(v, 2) for k, v in sub.items()}, "issues": issues, "cause": cause}
        prev = s
    sc = [v["score"] for v in out["shots"].values()]; out["mean"] = round(sum(sc) / len(sc)) if sc else 0
    # décisions : <80 → régénération (animation/clip seulement) ; 80-89 → correction locale (raccord plus doux), sans GPU
    bad = sorted((i for i, v in out["shots"].items() if v["score"] < 80 and v["cause"] in ("animation", "clip")), key=lambda i: out["shots"][i]["score"])
    out["regen"] = bad[:MAX_REGEN]; out["unfixable"] = [i for i, v in out["shots"].items() if v["score"] < 80 and i not in out["regen"]]
    out["local_fix"] = [i for i, v in out["shots"].items() if 80 <= v["score"] < 95]
    return out


def summarize(rep: dict) -> str:
    v = ", ".join(f"{k}:{x['score']}" for k, x in rep["shots"].items())
    j = ", ".join(f"{x['from']}→{x['to']}:{x['score']}" for x in rep["junctions"])
    return f"{len(rep['shots'])} séquences (score moyen {rep['mean']}/100) | séquences {v} | raccords {j or 'aucun'}"


def gpu_plan(be, n_regen: int) -> tuple:
    """(autorisé, estimation en minutes, raison) : on ne dépense des heures Kaggle pour corriger que si le gain est possible ET le budget le permet."""
    est = 5 + 6.5 * n_regen
    if be.name == "local": return False, 0, "moteur local"
    if est > EXTRA_GPU_MIN: return False, est, f"estimation {est:.0f} min > plafond de correction {EXTRA_GPU_MIN} min"
    try:
        from ..media.kaggle import usage_week
        u = usage_week(); left = u["budget_h"] - u["used_h"]
        if left * 60 < est + 30: return False, est, f"il ne reste que {left:.1f} h de GPU cette semaine"
    except Exception: pass
    return True, est, ""


# ------------------------------------------------------------------ passe 2 : vidéo entière
def review_final(ctx: Ctx) -> list:
    """Retourne des tuples (label, statut 'ok'|'part'|'no', détail, poids, critique)."""
    e = ctx.get("edit", {}); f = e.get("final"); sh = ctx.get("shots", []); vl = ctx.get("voice_lines") or []; story = ctx.get("story") or {"scenes": []}; out = []
    if not f or not Path(f).exists(): return out
    # 1. toutes les séquences présentes, dans l'ordre, sans doublon
    tl = [t["shot"] for t in e.get("timeline", [])]; ids = [s["id"] for s in sh]
    out.append(("Continuité : toutes les séquences présentes, sans doublon", "ok" if sorted(tl) == sorted(ids) and len(set(tl)) == len(tl) else "no", f"{len(tl)}/{len(ids)} plans" if sorted(tl) != sorted(ids) or len(set(tl)) != len(tl) else "", 3, True))
    # 2. dialogue complet, sans perte ni répétition, non coupé
    sl = Counter((d.get("who"), d.get("text")) for sc in story["scenes"] for d in sc.get("dialogues", [])); ml = Counter((s2["who"], s2["text"]) for s in sh for s2 in s["lines"])
    bad = []
    if sl - ml: bad.append(f"{sum((sl - ml).values())} perdue(s)")
    if ml - sl: bad.append(f"{sum((ml - sl).values())} répétée(s)/en trop")
    cut = []
    for t in e.get("timeline", []):
        mine = [l for l in vl if l.get("shot") == t["shot"]]; need = sum(l["dur"] + .2 for l in mine) + (.25 if mine else 0)
        if mine and need > t["dur"] + .1: cut.append(t["shot"])
    if cut: bad.append("coupée(s) dans " + ", ".join(cut))
    out.append(("Continuité : dialogue complet, ni perdu, ni répété, ni coupé", "ok" if not bad else "no", "répliques " + " ; ".join(bad) if bad else "", 3, True))
    # 3. images figées longues / noirs sur la vidéo assemblée
    try:
        r = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(f), "-vf", "freezedetect=n=-55dB:d=2.5,blackdetect=d=0.8:pix_th=0.1", "-an", "-f", "null", "-"], capture_output=True, text=True, timeout=300).stderr
        freeze = [float(x) for x in re.findall(r"freeze_duration: ([\d.]+)", r)]; blacks = re.findall(r"black_duration:([\d.]+)", r)
        out.append(("Continuité : pas d'image figée longue sur la vidéo finale", "ok" if not freeze else "part", ("figée " + ", ".join(f"{x:.1f}s" for x in freeze[:4])) if freeze else "", 2, False))
        out.append(("Continuité : pas de noir parasite entre les séquences", "ok" if not blacks else "part", (", ".join(blacks[:4]) + " s") if blacks else "", 1, False))
    except Exception: pass
    # 3b. sur la vidéo ASSEMBLÉE : personnages/décor stables dans chaque séquence, transitions naturelles entre séquences d'une même scène
    try:
        tlx = e.get("timeline", []); drift, abrupt = [], []
        for t in tlx:
            a_, b_ = _grab(f, t["start"] + t["dur"] * .2), _grab(f, t["start"] + t["dur"] * .8)
            if sim(a_, b_) < .25: drift.append(t["shot"])
        for a, b in zip(tlx, tlx[1:]):
            if a.get("scene") == b.get("scene"):
                cut = b["start"]; sv = sim(_grab(f, cut - .6), _grab(f, cut + .6))
                if sv < .25: abrupt.append(f"{a['shot']}→{b['shot']}")
        vm_ = ctx.get("video_meta") or {}; gpu_flag = [x for x in (vm_.get("flagged") or []) if x in {t["shot"] for t in tlx}]      # v18l : les plans signalés par le contrôle GPU (coupure, visage, style) ne peuvent plus passer pour « stables »
        drift = sorted(set(drift) | set(gpu_flag) | {u for u in ((ctx.get("continuity") or {}).get("unfixable") or []) if u in {t["shot"] for t in tlx}})
        out.append(("Continuité finale : personnages et décor stables dans chaque séquence", "ok" if not drift else "part", ("dérive dans " + ", ".join(drift)) if drift else "", 2, False))
        out.append(("Continuité finale : transitions naturelles (pas de coupure brutale dans une même scène)", "ok" if not abrupt else "part", ("coupures brutales : " + ", ".join(abrupt)) if abrupt else "", 2, False))
    except Exception: pass
    # 4. raccords entre séquences (résultat de la passe 1)
    c1 = ctx.get("continuity") or {}; weak = [f"{j['from']}→{j['to']}" for j in c1.get("junctions", []) if j["score"] < 80]
    out.append(("Continuité : raccords entre séquences naturels (passe 1)", "ok" if not weak else "part", ("raccords faibles : " + ", ".join(weak)) if weak else "", 2, False))
    return out
