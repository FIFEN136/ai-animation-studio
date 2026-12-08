"""Agents 8 à 11 : Video Generator, Voice Actor, Sound Designer, Video Editor."""
import shutil
import re, shutil
from pathlib import Path
from .. import settings_store
import numpy as np
from .. import config
from ..media import audio_synth as au
from ..media.base import get_backend
from ..media.ffutil import probe, run
from .common import Ctx, resolution, NeedsValidation

def _fault(ctx: Ctx, name: str) -> bool:
    """Injection de panne pour les tests : AIAS_FAULT='video:1' => les tentatives 1..N de l'agent produisent un défaut."""
    for part in config.FAULT.split(","):
        if part.startswith(name + ":"):
            try: return getattr(ctx, "attempt", 1) <= int(part.split(":")[1])
            except ValueError: return False
    return False


def fallback_clip(ctx: Ctx, shot: dict, dst, w: int, h: int, image: str | None = None) -> str:
    """Clip de secours : l'image du plan (clé ou storyboard) animée par un zoom lent ; jamais de plan manquant dans le montage."""
    from ..media.ffutil import run
    img = image if image and Path(image).exists() else None
    if not img:
        sb = ctx.dir("storyboard") / f"{shot['id']}.png"; img = str(sb) if sb.exists() else None
    d = max(float(shot["dur"]), 1.0); fps = 25; n = int(d * fps)
    if img:
        run(["-loop", 1, "-i", img, "-vf", f"scale={w * 2}:{h * 2}:force_original_aspect_ratio=increase,crop={w * 2}:{h * 2},zoompan=z='min(zoom+0.0007,1.15)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={n}:s={w}x{h}:fps={fps},format=yuv420p", "-t", f"{d:.2f}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", str(dst)])
    else:
        run(["-f", "lavfi", "-i", f"color=c=0x202533:s={w}x{h}:r={fps}:d={d:.2f}", "-pix_fmt", "yuv420p", "-c:v", "libx264", str(dst)])
    return str(dst)

GEN_DIMS = {"16:9": (1024, 576), "9:16": (576, 1024), "1:1": (768, 768)}

def lip_track(lines: list, dur: float, dst) -> str | None:
    """Piste audio du plan, identique à celle du montage (0,25 s de silence puis les répliques espacées de 0,2 s), de la durée du plan : la bouche doit suivre CETTE voix, au même instant."""
    if not lines: return None
    inputs, fa, mix, cur = [], [], [], .25
    for i, l in enumerate(lines):
        inputs += ["-i", l["path"]]; fa.append(f"[{i}:a]aformat=sample_rates=16000:channel_layouts=mono,adelay={int(cur * 1000)}:all=1[a{i}]"); mix.append(f"[a{i}]"); cur += l["dur"] + .2
    run([*inputs, "-filter_complex", ";".join(fa) + f";{''.join(mix)}amix=inputs={len(lines)}:normalize=0,apad,atrim=duration={max(dur, cur + .3):.2f}[a]", "-map", "[a]", "-ar", 16000, "-ac", 1, str(dst)])
    return str(dst)

def _decor(ctx, s):
    """Image de décor vide du lieu du plan (Environment Designer) : sert de point de départ à l'image clé pour que le décor reste celui du scénario."""
    if str(settings_store.get("decor_ref") or "1") != "1": return None
    sc = next((x for x in ctx.get("story")["scenes"] if x["id"] == s["scene"] or str(x["id"]) == str(s["scene"])), None)
    if not sc: return None
    e = next((e for e in ctx.get("environments", []) if e["key"] == f"{sc['location']}|{sc.get('time', 'jour')}"), None)
    p = (e or {}).get("ref_path"); return p if p and Path(p).exists() else None

def video_generator(ctx: Ctx, feedback: str = "") -> dict:
    shots = ctx.get("shots"); prompts = ctx.get("prompts"); chars = {c["name"]: c for c in ctx.get("characters", [])}; p = ctx.params(); be = get_backend(); lines = ctx.get("voice_lines", [])
    local = be.name == "local"; w, h = resolution(p["format"], "draft" if local else p["quality"])
    from . import bible; bible.handoff(ctx, "Video Generator")
    keyframes = {}; fr_n = dict(ctx.get("flag_runs") or {})      # nombre de fois où un plan a été refusé : change la graine pour ne pas retomber sur le même défaut
    i2v = any(k in str(settings_store.get("kaggle_video_model")) for k in ("TI2V", "I2V"))
    if not local and not i2v: ctx.log("Le modèle vidéo choisi (texte→vidéo) ne sait pas animer une image : images clés ignorées. Choisissez Wan 2.2 TI2V-5B dans Paramètres pour l'image→vidéo.", "warn")
    if not local and i2v:   # 1) image clé par plan, générée par le pipeline lui-même (aucune image fournie par l'utilisateur)
        gw, gh = GEN_DIMS[p["format"]]; kt = []
        for i, s in enumerate(shots):
            kt.append({"id": s["id"], "kind": "keyframe", "w": gw, "h": gh, "seed": 500 + int(s["scene"]) * 10 + 100000 * fr_n.get("k_" + s["id"], 0), "people": len(s["characters"]), "tops": [chars[c].get("top_color", "") for c in s["characters"][:2] if c in chars and chars[c].get("top_color")], "out": str(ctx.dir("keyframes") / f"{s['id']}.png"), "prompt": prompts[s["id"]].get("keyframe") or prompts[s["id"]]["positive"], "negative": prompts[s["id"]]["negative"],
                       "decor": _decor(ctx, s), "shot_type": s.get("type", ""), "faces": len(s["characters"]),
                       "ref_images": [chars[c]["ref_path"] for c in s["characters"] if c in chars and chars[c].get("ref_path")][:2], "meta": {}})
        anchor_of = {}      # v18n : visage ancré — la 1re image clé d'un personnage seul (hors plan d'ensemble) sert de référence de visage aux autres plans seuls du même personnage
        for s_ in shots:
            if len(s_["characters"]) == 1 and "ensemble" not in str(s_.get("type", "")): anchor_of.setdefault(s_["characters"][0], s_["id"])
        for k_, s_ in zip(kt, shots):
            a_ = anchor_of.get(s_["characters"][0]) if len(s_["characters"]) == 1 else None
            if a_ and a_ != s_["id"]: k_["anchor"] = a_; k_["anchor_run"] = int(fr_n.get("k_" + a_, 0))
        ctx.log(f"Images clés : {len(kt)} plans via « {be.describe()} »" + (f" ; visage ancré sur {', '.join(sorted(set(a for a in anchor_of.values())))}" if anchor_of else "")); ctx.progress(3)
        res = None
        for essai in (1, 2):   # 2 essais maximum ; pas de repli silencieux sur les dessins du storyboard (on ne brûle pas 1 h de GPU pour animer des dessins)
            try: res = be.images(ctx, kt); break
            except Exception as e:
                if "Arrêt" in str(e): raise
                ctx.log(f"Images clés : essai {essai}/2 échoué ({str(e)[:300]})", "warn")
                last = e
        if res is None:
            ctx.log("Images clés impossibles : génération vidéo annulée pour ne pas gaspiller de temps GPU sur des dessins de storyboard.", "error")
            raise RuntimeError(f"Images clés impossibles : {str(last)[:300]}")
        flagged = list(getattr(be, "last_flagged", []))
        if flagged:      # images clés encore avec des personnes dupliquées : UNE passe de plus, ces images seulement (les autres viennent du cache)
            ctx.log(f"Images clés non conformes ({', '.join(flagged)}) : nouvelle passe sur ces images seulement", "warn")
            for t in kt:
                if t["id"] in flagged: t["seed"] += 100000
            try: res = be.images(ctx, kt)
            except Exception as e: ctx.log(f"Passe de correction des images clés impossible ({str(e)[:200]})", "warn")
            fr_n = dict(fr_n); [fr_n.__setitem__("k_" + i, fr_n.get("k_" + i, 0) + 1) for i in getattr(be, "last_flagged", [])]; ctx.put(flag_runs=fr_n)
        for s in shots:
            ctx.add_asset("keyframe", f"Image clé {s['scene']}.{s['n']}", res[s["id"]], {"shot": s["id"]}, replace_key=s["id"]); keyframes[s["id"]] = str(res[s["id"]])
    ctx.put(keyframes=keyframes)
    if keyframes and not local and str(settings_store.get("validate_keyframes") or "1") == "1" and not ctx.get("kf_ok"):
        ctx.put(kf_flags=sorted(set(getattr(be, "last_flagged", []) or []) | set(getattr(be, "last_review", []) or [])))
        ctx.log("Images clés générées : validation humaine requise avant les clips (aucune heure GPU de clip consommée).", "info")
        raise NeedsValidation("keyframes")
    tasks = []
    for i, s in enumerate(shots):
        ls = [l for l in lines if l["shot"] == s["id"]]; cur = .25; speech = []
        for l in ls:
            speech.append({"start": cur, "dur": l["dur"], "speaker": l["speaker"], "env": au.envelope(l["path"]) if local else [], "path": l["path"]}); cur += l["dur"] + .2
        ext = round(max(float(s["dur"]), sum(l["dur"] + .2 for l in ls) + .25 + .3), 2) if ls else float(s["dur"])   # même durée que dans le montage : plus de dernière image figée
        tasks.append({"id": s["id"], "out": str(ctx.dir("clips") / f"{s['id']}.mp4"), "w": w, "h": h, "dur": ext, "fps": 12 if local else 24, "seed": 1000 + i + 100000 * fr_n.get("c_" + s["id"], 0), "people": len(s["characters"]), "shot_type": s.get("type", ""), "faces": len(s["characters"]), "prompt": prompts[s["id"]]["positive"], "negative": prompts[s["id"]]["negative"],
                      "image": keyframes.get(s["id"]), "audio": (lip_track(ls, ext, ctx.dir("lipaudio") / f"{s['id']}.wav") if ls and not local else None), "action": s["action"],
                      "lip": bool(ls and len(s["characters"]) == 1 and all(l["speaker"] == s["characters"][0] for l in ls)),
                      "ref_images": [], "fault": "black" if (_fault(ctx, "video") and i == 0) else None,
                      "meta": {"env_type": s["env_type"], "time": s["time"], "camera": s["camera"], "action": s["action"], "speaker": s["speaker"], "speech": speech if local else [],
                               "chars": [{"name": c, "palette": chars[c]["palette"], "emotion": s["emotion"], "action": s["action"]} for c in (s.get("scene_characters") or s["characters"]) if c in chars]}})
    ctx.log(f"Animation de {len(tasks)} plans via « {be.describe()} » ({w}x{h})" + (" — image→vidéo" if keyframes else "") + (f" — corrections demandées : {feedback}" if feedback else ""))
    def prog(f): ctx.progress(25 + 70 * f)
    degraded = []
    try: res = be.clips(ctx, tasks, prog)
    except Exception as e:
        if local: ctx.log(f"Échec de génération vidéo : {e}", "error"); raise
        if "Arrêt Kaggle demandé" in str(e):      # l'utilisateur a arrêté : pas de clips de secours ni de passes suivantes (journal v17 : 6 faux clips créés après l'arrêt)
            from ..graph import Cancelled; raise Cancelled()
        ctx.log(f"Génération GPU impossible ({str(e)[:400]}) → plans de secours (image animée par un zoom lent). Corrigez la cause puis relancez « Régénérer » pour obtenir la vraie vidéo.", "warn")
        res = {}
        for t in tasks: res[t["id"]] = fallback_clip(ctx, next(x for x in shots if x["id"] == t["id"]), t["out"], w, h, t.get("image")); degraded.append(t["id"])
    flagged = list(getattr(be, "last_flagged", [])) if not local else []
    if flagged: [fr_n.__setitem__("c_" + i, fr_n.get("c_" + i, 0) + 1) for i in flagged]
    ctx.put(flag_runs=fr_n)
    degraded += [i for i in getattr(be, "last_degraded", []) if i not in degraded]      # plans que Wan n'a pas pu animer (zoom de secours côté Kaggle)
    if degraded and not local: ctx.log(f"⚠ {len(degraded)}/{len(tasks)} plans NON animés par le modèle vidéo : {', '.join(degraded)} (zoom de secours). La vidéo n'aura pas de vrais mouvements sur ces plans.", "error")
    clips = {}
    for s in shots:
        pth = res[s["id"]]; a = ctx.add_asset("clip", f"Clip {s['scene']}.{s['n']}", pth, {"shot": s["id"], "dur": s["dur"], "attempt": getattr(ctx, "attempt", 1)}, replace_key=s["id"]); clips[s["id"]] = {"path": str(pth), "asset": a.id, "dur": s["dur"]}
    ctx.put(clips=clips, video_meta={"w": w, "h": h, "backend": be.name, "degraded": degraded, "flagged": flagged, "review": [] if local else [i for i in getattr(be, "last_review", []) if i not in flagged]})
    # ---- Scene Continuity Supervisor, passe 1 (CPU, 0 h de GPU) : raccords, dérive des personnages, dialogues ; ne régénère que les séquences vraiment défectueuses, en UN seul lot
    from . import continuity as CT
    try:
        rep = CT.review_clips(ctx, shots, clips); ctx.log("Passe 1 (après les clips) : " + CT.summarize(rep), "info", CT.AGENT)
        for sid, v in rep["shots"].items():
            if v["issues"]: ctx.log(f"Séquence {sid} : {v['score']}/100 — " + " ; ".join(v["issues"]) + (f" (origine probable : {v['cause']})" if v["cause"] else ""), "warn", CT.AGENT)
        if rep["regen"] and not local and not degraded and getattr(ctx, "attempt", 1) == 1:      # une seule correction GPU par génération (les tentatives suivantes du superviseur ne relancent pas de GPU)
            ok_gpu, est, why = CT.gpu_plan(be, len(rep["regen"]))
            if not ok_gpu: ctx.log(f"Régénération de {', '.join(rep['regen'])} NON lancée pour économiser le GPU : {why}. « Régénérer » refera seulement ces plans.", "warn", CT.AGENT); [fr_n.__setitem__("c_" + i, fr_n.get("c_" + i, 0) + 1) for i in rep["regen"]]; ctx.put(flag_runs=fr_n)
            else:
                ctx.log(f"Régénération ciblée de {len(rep['regen'])} séquence(s) défectueuse(s) ({', '.join(rep['regen'])}) en un seul lot, ≈ {est:.0f} min de GPU ; les autres séquences restent en cache.", "info", CT.AGENT)
                backup = {}
                for sid in rep["regen"]:
                    old_p = Path(clips[sid]["path"]); bk = old_p.with_suffix(".prev.mp4"); shutil.copy2(old_p, bk); backup[sid] = bk; fr_n["c_" + sid] = fr_n.get("c_" + sid, 0) + 1
                sub = []
                for i_, t in enumerate(tasks):
                    if t["id"] in rep["regen"]: t = dict(t); t["seed"] = 1000 + i_ + 100000 * fr_n.get("c_" + t["id"], 0); sub.append(t)
                try:
                    res2 = be.clips(ctx, sub, lambda f_: None)
                    rep2 = CT.review_clips(ctx, shots, clips)
                    for sid in rep["regen"]:
                        new_s, old_s = rep2["shots"][sid]["score"], rep["shots"][sid]["score"]
                        if new_s >= old_s: ctx.log(f"Séquence {sid} régénérée : {old_s} → {new_s}/100 (conservée)", "info", CT.AGENT)
                        else: shutil.copy2(backup[sid], clips[sid]["path"]); ctx.log(f"Séquence {sid} régénérée mais moins bonne ({new_s} < {old_s}) : ancienne version conservée", "warn", CT.AGENT)
                    rep = CT.review_clips(ctx, shots, clips)
                except Exception as e_: ctx.log(f"Régénération ciblée impossible ({str(e_)[:200]}) : version d'origine conservée", "warn", CT.AGENT)
                finally:
                    for bk in backup.values(): bk.unlink(missing_ok=True)
                ctx.put(flag_runs=fr_n)
        ctx.put(continuity={"junctions": rep["junctions"], "fade": rep["fade"], "mean": rep["mean"], "critical": rep["critical"], "unfixable": rep.get("unfixable", []), "regen_failed": [i for i in rep.get("regen", []) if rep["shots"][i]["score"] < 80], "shots": {k: {"score": v["score"], "issues": v["issues"]} for k, v in rep["shots"].items()}})
    except Exception as e_: ctx.log(f"Contrôle de continuité (passe 1) indisponible : {str(e_)[:200]}", "warn", "scene_continuity")
    ctx.progress(100)
    return clips

# v18j : voix choisies SELON LE GENRE du personnage (avant : dans l'ordre d'arrivée -> le premier qui parlait, Marc, recevait la voix féminine)
XTTS_BY_GENDER = {"woman": ["Claribel Dervla", "Daisy Studious", "Gracie Wise", "Tammie Ema", "Alison Dietlinde"], "man": ["Andrew Chipper", "Badr Odhiambo", "Dionisio Schuyler", "Royston Min", "Craig Gutsy"]}
XTTS_SPEAKERS = XTTS_BY_GENDER["woman"] + XTTS_BY_GENDER["man"]
PIPER_BY_GENDER = {"fr": {"woman": ["fr_FR-siwis-medium", "fr_FR-upmc-medium"], "man": ["fr_FR-tom-medium", "fr_FR-gilles-low"]},
                   "en": {"woman": ["en_US-amy-medium", "en_US-lessac-medium"], "man": ["en_US-ryan-medium", "en_US-joe-medium"]}}
PIPER_VOICES = {k: v["woman"][:1] + v["man"][:1] + v["woman"][1:] + v["man"][1:] for k, v in PIPER_BY_GENDER.items()}
PITCH_ST = {"man": [-2.0, -0.5, -3.5, -1.2], "woman": [0.0, 1.5, -1.0, 2.2]}      # demi-tons appliqués APRÈS Kaggle (ffmpeg local, 0 h GPU) : voix d'homme plus graves, deux personnages du même genre distincts


def assign_voices(names: list, genders: dict, lang: str, narrator_gender: str = "man") -> dict:
    """{nom: {gender, voice, xtts_speaker, pitch}} : une voix du bon genre par personnage, deux personnages du même genre prennent deux voix différentes ; genre inconnu -> le genre le moins représenté."""
    cnt = {"man": 0, "woman": 0}; out = {}; pb = PIPER_BY_GENDER.get(lang, PIPER_BY_GENDER["en"])
    known = [n for n in names if genders.get(n) in cnt]
    for n in known: pass
    for n in names:      # d'abord les genres connus (ils occupent leurs rangs), puis les inconnus
        g = genders.get(n) if genders.get(n) in cnt else ("man" if n == "Narrateur" else None)
        if g: out[n] = g
    for n in names:
        if n in out: continue
        used = {"man": sum(1 for v in out.values() if v == "man"), "woman": sum(1 for v in out.values() if v == "woman")}
        out[n] = "woman" if used["woman"] < used["man"] else "man"
    res = {}
    for n in names:
        g = out[n]; k = cnt[g]; cnt[g] += 1
        res[n] = {"gender": g, "voice": pb[g][k % len(pb[g])], "xtts_speaker": XTTS_BY_GENDER[g][k % len(XTTS_BY_GENDER[g])], "pitch": PITCH_ST[g][k % len(PITCH_ST[g])]}
    return res


def shift_pitch(path, semitones: float) -> bool:
    """Change la hauteur sans changer la durée (rééchantillonnage + atempo), fichier remplacé sur place."""
    import subprocess, os
    if not semitones: return False
    r = 2 ** (semitones / 12.0); tmp = str(path) + ".pitch.wav"
    try:
        sr = int((probe(path).get("audio") or {}).get("rate") or 48000)
        x = subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(path), "-af", f"asetrate={int(sr * r)},aresample={sr},atempo={1 / r:.5f}", "-ar", str(sr), "-c:a", "pcm_s24le", tmp], capture_output=True, timeout=90)
        if x.returncode == 0 and os.path.exists(tmp) and probe(tmp)["duration"] > 0.2: os.replace(tmp, str(path)); return True
    except Exception: pass
    finally:
        if os.path.exists(tmp): os.unlink(tmp)
    return False

def _trim_silence(path):
    """Silences artificiels au début/à la fin de chaque réplique retirés (le montage ajoute lui-même des pauses de 0,2 s) ; jamais au milieu de la phrase."""
    import subprocess, os
    tmp = str(path) + ".trim.wav"
    try:
        r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(path), "-af", "silenceremove=start_periods=1:start_threshold=-48dB:start_silence=0.08,areverse,silenceremove=start_periods=1:start_threshold=-48dB:start_silence=0.12,areverse", "-ar", "48000", "-c:a", "pcm_s24le", tmp], capture_output=True, timeout=60)
        if r.returncode == 0 and os.path.exists(tmp) and probe(tmp)["duration"] > 0.3: os.replace(tmp, str(path))
    except Exception: pass
    finally:
        if os.path.exists(tmp): os.unlink(tmp)

def voice_actor(ctx: Ctx, feedback: str = "") -> dict:
    shots = ctx.get("shots"); p = ctx.params(); be = get_backend(); tasks = []; meta = {}
    from . import bible; bible.handoff(ctx, "Voice Actor")
    names = list(dict.fromkeys(l["who"] for s in shots for l in s["lines"]))
    genders = {c["name"]: c.get("gender", "") for c in (ctx.get("characters") or [])} or {c["name"]: c.get("gender", "") for c in ((ctx.get("story") or {}).get("characters") or [])}
    for c in ((ctx.get("story") or {}).get("characters") or []): genders.setdefault(c["name"], c.get("gender", "")); genders[c["name"]] = genders[c["name"]] or c.get("gender", "")
    plan = assign_voices(names, genders, p["lang"]); eng_set = str(settings_store.get("tts_engine") or "auto")
    eng = "piper" if (eng_set == "piper" or (eng_set == "auto" and p["lang"] == "fr")) else "xtts"      # français : voix Piper réellement françaises ; XTTS (voix aux noms anglais) pour les autres langues
    for s in shots:
        for j, l in enumerate(s["lines"]):
            lid = f"{s['id']}_l{j + 1}"; v = plan[l["who"]]
            tasks.append({"id": lid, "out": str(ctx.dir("voices") / f"{lid}.wav"), "text": l["text"], "speaker": l["who"], "emotion": l["emotion"], "lang": p["lang"], "engine": eng, "voice": v["voice"] if p["voice"] == "auto" else p["voice"], "xtts_speaker": v["xtts_speaker"], "gender": v["gender"], "pitch": v["pitch"]})
            meta[lid] = {"id": lid, "shot": s["id"], "speaker": l["who"], "text": l["text"], "emotion": l["emotion"]}
    ctx.log("Voix attribuées selon le genre : " + ", ".join(f"{n} → {'féminine' if v['gender'] == 'woman' else 'masculine'} ({v['voice'] if eng == 'piper' else v['xtts_speaker']}, hauteur {v['pitch']:+.1f} ton)" for n, v in plan.items()) + f" — moteur {eng}")
    unk = [n for n in names if n != "Narrateur" and genders.get(n) not in ("man", "woman")]
    if unk: ctx.log(f"Genre inconnu pour {', '.join(unk)} : voix attribuée par alternance (précisez le genre dans le Studio)", "warn")
    ctx.log(f"{len(tasks)} répliques à synthétiser ({len(names)} voix) — sortie WAV 48 kHz / 24 bits")
    res = be.speech(ctx, tasks); lines = []
    for i, t in enumerate(tasks):
        pth = res[t["id"]]; _trim_silence(pth)
        if t.get("pitch"): shift_pitch(pth, t["pitch"])      # copie locale : le cache Kaggle garde la voix d'origine
        d = probe(pth)["duration"]; m = meta[t["id"]]; m.update(path=str(pth), dur=round(d, 2))
        a = ctx.add_asset("voice", f"{m['speaker']} · {t['id']}", pth, {"shot": m["shot"], "speaker": m["speaker"], "text": m["text"], "dur": m["dur"]}, replace_key=t["id"]); m["asset"] = a.id; lines.append(m)
        ctx.progress(100 * (i + 1) / len(tasks))
    # la parole fixe le rythme : chaque plan dure au moins le temps de ses répliques (+ pause d'entrée et de sortie)
    shots = ctx.get("shots")
    for s in shots:
        ls = [l for l in lines if l["shot"] == s["id"]]
        if ls: s["dur"] = round(max(1.8, .25 + sum(l["dur"] + .2 for l in ls) + .45), 1)      # v18o : le plan suit la voix (plus de plan de 3 s pour une réplique de 1,5 s : plus d'image figée en fin de plan)
    ctx.put(voice_lines=lines, shots=shots); ctx.log("Durées des plans ajustées sur la parole : " + ", ".join(f"{s['id']}={s['dur']}s" for s in shots)); return lines

def sound_designer(ctx: Ctx, feedback: str = "") -> dict:
    shots = ctx.get("shots"); direction = ctx.get("direction", {}); p = ctx.params(); lines = ctx.get("voice_lines", [])
    est = sum(max(s["dur"], sum(l["dur"] for l in lines if l["shot"] == s["id"]) + 1.0) for s in shots) + 2
    moods = [direction.get(str(s["scene"]), {}).get("mood", "calme") for s in shots]; mood = max(set(moods), key=moods.count)
    ctx.progress(10); ctx.log(f"Musique de fond ({mood}, {est:.0f}s), ambiances et transitions")
    mus = ctx.dir("audio") / "musique.wav"; au.write_wav(au.music_bed(est, mood, seed=7), mus, channels=2)
    a1 = ctx.add_asset("music", f"Musique {mood}", mus, {"mood": mood, "dur": round(est, 1)}, replace_key="music"); ctx.progress(50)
    sfx = {}
    wh = ctx.dir("audio") / "transition.wav"; au.write_wav(au.whoosh(.8, 3), wh); ctx.add_asset("sfx", "Transition (whoosh)", wh, {}, replace_key="whoosh"); sfx["whoosh"] = str(wh)
    for k, env in enumerate(dict.fromkeys(s["env_type"] for s in shots)):
        pth = ctx.dir("audio") / f"ambiance_{env}.wav"; au.write_wav(au.noise_bed(est, env, k), pth); ctx.add_asset("sfx", f"Ambiance {env}", pth, {"env": env}, replace_key="amb_" + env); sfx["amb_" + env] = str(pth)
    ctx.put(audio={"music": str(mus), "music_asset": a1.id, "sfx": sfx, "mood": mood}); ctx.progress(100)
    return sfx

def _srt_t(t):
    h, m, s = int(t // 3600), int(t % 3600 // 60), t % 60; return f"{h:02d}:{m:02d}:{int(s):02d},{int(round((s - int(s)) * 1000)):03d}"

def video_editor(ctx: Ctx, feedback: str = "") -> dict:
    shots = ctx.get("shots"); order = ctx.get("order"); clips = ctx.get("clips"); lines = ctx.get("voice_lines", []); audio = ctx.get("audio", {}); p = ctx.params(); w, h = resolution(p["format"], "high")      # v18o : montage toujours en 720p (clips agrandis puis affinés), même en brouillon
    if order: by = {s["id"]: s for s in shots}; shots = [by[i] for i in order if i in by] + [s for s in shots if s["id"] not in order]
    out = ctx.dir("edit"); seg_dir = ctx.dir("edit", "seg"); PAUSE = .25; segs = []; srt = []; t0 = 0.0; timeline = []; voice_parts = []
    ctx.progress(3); ctx.log(f"Montage de {len(shots)} plans en {w}x{h} (voix, musique, sous-titres, transitions)")
    for k, s in enumerate(shots):
        ls = [l for l in lines if l["shot"] == s["id"]]; vd = sum(l["dur"] + .2 for l in ls) + (PAUSE if ls else 0)
        dur = max(float(s["dur"]), vd + .3)
        try:      # v18o : le plan suit la durée RÉELLE du clip (clip coupé à la voix) : jamais d'image figée pour combler
            cdur = probe(clips[s["id"]]["path"])["duration"]
            if cdur and cdur < dur - .05: dur = max(vd + .3, cdur)
        except Exception: pass
        seg = seg_dir / f"{k:03d}.mp4"; vf = f"scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos,crop={w}:{h}" + (",unsharp=5:5:0.55:5:5:0.0" if str(settings_store.get("final_sharpen") or "1") == "1" else "") + f",fps=30,tpad=stop_mode=clone:stop_duration={dur:.2f},trim=duration={dur:.2f},setsar=1"
        fade = s.get("transition", "") != "coupe franche"
        soft = s["id"] in ((ctx.get("continuity") or {}).get("fade") or [])        # raccord faible détecté par le Scene Continuity Supervisor : fondu plus long (correction sans GPU)
        # fondu SEULEMENT entre deux scènes : sortie à la fin du dernier plan d'une scène, entrée au début du premier plan de la suivante ; dans une scène : coupe franche (v17d : fondu au noir au milieu de la scène 3)
        last_of_scene = k == len(shots) - 1 or shots[k + 1]["scene"] != s["scene"]
        first_of_scene = k == 0 or shots[k - 1]["scene"] != s["scene"]
        if fade and last_of_scene: vf += f",fade=t=out:st={max(dur - (.55 if soft else .3), 0):.2f}:d={0.5 if soft else 0.3}"
        if first_of_scene and (k == 0 or shots[k - 1].get("transition", "") != "coupe franche"): vf += f",fade=t=in:st=0:d={0.5 if soft else 0.25}"
        cp = (clips or {}).get(s["id"])
        if not cp or not Path(cp["path"]).exists():
            ctx.log(f"Plan {s['scene']}.{s['n']} sans clip : image du storyboard animée à la place", "warn"); cp = {"path": fallback_clip(ctx, s, seg_dir / f"fb_{k:03d}.mp4", w, h)}
        inputs = ["-i", cp["path"]]; fa = []; cur = PAUSE; mix_in = []
        for i, l in enumerate(ls):
            inputs += ["-i", l["path"]]; fa.append(f"[{i + 1}:a]aformat=sample_rates=48000:channel_layouts=mono,adelay={int(cur * 1000)}:all=1[a{i}]"); mix_in.append(f"[a{i}]")
            srt.append((t0 + cur, t0 + cur + max(l["dur"] + .08, .6), (l["speaker"] + " : " if l["speaker"] != "Narrateur" else "") + l["text"])); cur += l["dur"] + .2
        if ls: fc = ";".join(fa) + f";{''.join(mix_in)}amix=inputs={len(ls)}:normalize=0,apad,atrim=duration={dur:.2f}[a]"
        else: inputs += ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=mono"]; fc = f"[1:a]atrim=duration={dur:.2f}[a]"
        run([*inputs, "-filter_complex", f"[0:v]{vf}[v];{fc}", "-map", "[v]", "-map", "[a]", "-t", f"{dur:.2f}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p", "-c:a", "pcm_s24le", "-ar", 48000, "-ac", 1, str(seg.with_suffix(".mkv"))])
        segs.append(seg.with_suffix(".mkv")); timeline.append({"shot": s["id"], "scene": s["scene"], "start": round(t0, 2), "dur": round(dur, 2), "extended": dur > s["dur"] + .05}); t0 += dur
        ctx.progress(5 + 60 * (k + 1) / len(shots))
    lst = out / "list.txt"; lst.write_text("".join(f"file '{x.resolve()}'\n" for x in segs))
    raw = out / "_concat.mkv"; run(["-f", "concat", "-safe", 0, "-i", lst, "-c", "copy", raw])
    srt = sorted(srt, key=lambda x: x[0]); srt = [(a_, min(b_, srt[i + 1][0] - .05) if i + 1 < len(srt) and b_ > srt[i + 1][0] else b_, t_) for i, (a_, b_, t_) in enumerate(srt)]      # jamais deux sous-titres superposés
    srt_p = out / "sous-titres.srt"; srt_p.write_text("".join(f"{i + 1}\n{_srt_t(a)} --> {_srt_t(b)}\n{t}\n\n" for i, (a, b, t) in enumerate(srt)), encoding="utf-8")
    voice_wav = out / "voix_48kHz_24bit.wav"; run(["-i", raw, "-vn", "-ar", 48000, "-ac", 1, "-c:a", "pcm_s24le", voice_wav]); ctx.progress(75)
    music = audio.get("music"); final = out / "video_finale.mp4"
    style = "FontName=DejaVu Sans,FontSize=16,PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,BorderStyle=3,Outline=1,Shadow=0,MarginV=22"
    sp = str(srt_p).replace("\\", "/").replace(":", "\\:").replace("'", "\\'")
    if music and Path(music).exists():  # ducking : la musique baisse quand une voix parle
        fc = f"[1:a]aformat=sample_rates=48000:channel_layouts=stereo,volume=.5,atrim=duration={t0:.2f},afade=t=out:st={max(t0 - 2, 0):.2f}:d=2[m];[0:a]aformat=sample_rates=48000:channel_layouts=stereo,asplit=2[v][v2];[m][v2]sidechaincompress=threshold=.03:ratio=8:attack=20:release=400[md];[v][md]amix=inputs=2:normalize=0,alimiter=limit=.95[aout]"
        run(["-i", raw, "-i", music, "-filter_complex", fc, "-map", "0:v", "-map", "[aout]", "-vf", f"subtitles='{sp}':force_style='{style}'", "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-ar", 48000, "-movflags", "+faststart", final])
    else:
        run(["-i", raw, "-vf", f"subtitles='{sp}':force_style='{style}'", "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-ar", 48000, "-movflags", "+faststart", final])
    mix_wav = out / "bande-son_complete_48kHz_24bit.wav"; run(["-i", final, "-vn", "-ar", 48000, "-c:a", "pcm_s24le", mix_wav]); ctx.progress(92)
    ctx.add_asset("final", f"{p['name']} (MP4)", final, {"dur": round(t0, 1), "w": w, "h": h}, replace_key="final")
    ctx.add_asset("subtitle", "Sous-titres (SRT)", srt_p, {}, replace_key="srt"); ctx.add_asset("voice", "Voix complète (WAV 48 kHz / 24 bits)", voice_wav, {"full": True}, replace_key="voice_full")
    ctx.add_asset("mix", "Bande-son complète (WAV 48 kHz / 24 bits)", mix_wav, {}, replace_key="mix_full")
    info = {"final": str(final), "srt": str(srt_p), "voice_wav": str(voice_wav), "mix_wav": str(mix_wav), "duration": round(t0, 2), "w": w, "h": h, "timeline": timeline, "subtitles": len(srt)}
    ctx.put(edit=info); ctx.progress(100); ctx.log(f"Montage terminé : {t0:.1f}s, {len(srt)} sous-titres"); return info
