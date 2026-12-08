"""Orchestrateur LangGraph : 11 agents producteurs, 1 superviseur, boucle de correction (3 tentatives max), pause de validation humaine."""
import logging, time, traceback
from typing import TypedDict
from langgraph.graph import StateGraph, START, END
from . import settings_store
from .agents import story, visual, media_agents, supervisor
from . import heal
from .agents.common import Ctx, STAGE_ORDER, STAGE_NAME, KEYS, NeedsValidation
from .db import SessionLocal
from .models import Project

log = logging.getLogger("graph")
FUNCS = {"story_writer": story.story_writer, "script_doctor": story.script_doctor, "director": story.director, "character_designer": visual.character_designer,
         "environment_designer": visual.environment_designer, "storyboard_artist": visual.storyboard_artist, "prompt_engineer": visual.prompt_engineer,
         "video_generator": media_agents.video_generator, "voice_actor": media_agents.voice_actor, "sound_designer": media_agents.sound_designer, "video_editor": media_agents.video_editor}

class S(TypedDict, total=False):
    pid: str; start_at: str; stage: str; attempts: dict; feedback: str; review: dict; error: str; stop_after: str; skip_pause: bool; scores: dict; escalate: str; last_err: dict; pause: str

class Cancelled(Exception): pass

def _cancel_check(pid):
    from .runner import runner
    if runner.is_cancelled(pid): raise Cancelled()

def make_producer(stage):
    def node(st: S) -> S:
        pid = st["pid"]; _cancel_check(pid); ctx = Ctx(pid); ctx.agent = stage
        attempts = dict(st.get("attempts", {})); n = attempts.get(stage, 0) + 1; attempts[stage] = n; ctx.attempt = n
        ctx.project_update(stage=stage)
        ctx.agent_update(status="running", progress=0, attempts=n, error="")
        ctx.log(f"▶ {STAGE_NAME[stage]} — tentative {n}" + (f" (corrections : {st['feedback'][:200]})" if st.get("feedback") else ""))
        t0 = time.time(); err = ""; escalate = ""; last = dict(st.get("last_err", {}))
        try: heal.heal_state(ctx)       # prévention : données normalisées avant chaque agent
        except Exception: log.exception("normalisation préventive impossible")
        try: FUNCS[stage](ctx, st.get("feedback", ""))
        except Cancelled: raise
        except NeedsValidation as nv:      # v18k : étape intermédiaire à valider (images clés) : pas une erreur, on s'arrête avant les clips
            ctx.agent_update(status="review", progress=30); return {"stage": stage, "attempts": attempts, "error": "", "escalate": "", "last_err": last, "pause": nv.kind}
        except Exception as e:
            err = f"{type(e).__name__}: {e}"; log.error("Agent %s en erreur", stage, exc_info=True, extra={"agent": stage, "attempt": n})
            ctx.log(f"✖ Erreur dans {STAGE_NAME[stage]} : {err}\n{traceback.format_exc()[-900:]}", "error"); ctx.agent_update(status="error", error=err)
            fixed = heal.try_heal(ctx, stage, e)
            if fixed:   # erreur simple : réparée, nouvelle exécution immédiate (sans consommer un essai)
                ctx.log(f"🔧 Auto-réparation : {fixed} → nouvelle exécution de {STAGE_NAME[stage]}", "warn")
                try: FUNCS[stage](ctx, st.get("feedback", "")); err = ""; ctx.log("🔧 Auto-réparation réussie")
                except Cancelled: raise
                except Exception as e2: err = f"{type(e2).__name__}: {e2}"; ctx.log(f"✖ L'auto-réparation n'a pas suffi : {err}", "error"); ctx.agent_update(status="error", error=err)
            if err and getattr(e, "no_retry", False): escalate = f"{err[:300]} — pas de nouvel essai automatique."      # v18j : file Kaggle trop longue
            elif err and last.get(stage) == err:   # même erreur qu'à l'essai précédent : inutile de recommencer
                escalate = f"Même erreur deux fois de suite ({err[:200]}) : elle ne se corrigera pas toute seule."
            elif err and not fixed and isinstance(e, (TypeError, AttributeError)) and "NoneType" in err:
                escalate = f"Donnée manquante d'une étape précédente ({err[:200]}) : relancez l'étape précédente ou validez à la main."
            if err: last[stage] = err
        ctx.log(f"{STAGE_NAME[stage]} terminé en {time.time() - t0:.1f}s" if not err else f"{STAGE_NAME[stage]} a échoué")
        return {"stage": stage, "attempts": attempts, "error": err, "escalate": escalate, "last_err": last, "pause": ""}
    node.__name__ = stage; return node

def supervise(st: S) -> S:
    pid = st["pid"]; _cancel_check(pid); stage = st["stage"]; ctx = Ctx(pid); ctx.agent = "quality_supervisor"
    attempt = st["attempts"][stage]; ctx.agent_update("quality_supervisor", status="running", progress=20, attempts=attempt)
    if st.get("error"):
        rv = {"stage": stage, "attempt": attempt, "score": 0, "ok": False, "checks": [supervisor.C("Exécution de l'agent", supervisor.NO, st["error"], 3, True)],
              "instruction": f"L'agent a levé une erreur : {st['error']}. Réessayer.", "decision": "CORRECTION DEMANDÉE" if attempt < int(settings_store.get("max_attempts") or 3) and not st.get("escalate") else "VALIDATION HUMAINE REQUISE"}
        if st.get("escalate"): rv["instruction"] = "Erreur complexe, validation humaine demandée sans nouvel essai automatique : " + st["escalate"]
    else:
        ctx.attempt = attempt; rv = supervisor.review(ctx, stage, attempt)
    lines = " | ".join(f"{'OUI' if c['status'] == 'ok' else 'PARTIELLEMENT' if c['status'] == 'partial' else 'NON'} {c['label']}" for c in rv["checks"])
    ctx.log(f"Contrôle de {STAGE_NAME[stage]} : score {rv['score']}/100 → {rv['decision']}\n{lines}", "info" if rv["ok"] else "warn")
    ctx.agent_update(stage, status="done" if rv["ok"] else ("running" if rv["decision"].startswith("CORR") else "review"), progress=100 if rv["ok"] else 0, score=rv["score"], result={"review": rv}, error="" if rv["ok"] else st.get("error", ""))
    ctx.agent_update("quality_supervisor", status="running" if not rv["ok"] else "done", progress=100, score=rv["score"], result={"stage": stage, "review": rv})
    scores = dict(st.get("scores", {})); 
    if rv["ok"]: scores[stage] = rv["score"]
    return {"review": rv, "scores": scores, "feedback": rv["instruction"] if not rv["ok"] else ""}

def route(st: S):
    rv = st["review"]; stage = st["stage"]; maxa = int(settings_store.get("max_attempts") or 3)
    if not rv["ok"]:
        if st["attempts"][stage] < maxa and not st.get("escalate") and not rv.get("human"): return stage   # correction automatique
        return "pause_quality"                                               # 3 échecs → validation humaine
    if st.get("stop_after") == stage: return "finalize_partial"
    if stage == "director":
        with SessionLocal() as db:
            p = db.get(Project, st["pid"])
            if p.validate_script and not st.get("skip_pause"): return "pause_script"
    i = STAGE_ORDER.index(stage)
    return STAGE_ORDER[i + 1] if i + 1 < len(STAGE_ORDER) else "finalize"

def pause(kind):
    def node(st: S) -> S:
        ctx = Ctx(st["pid"]); stage = st["stage"]
        aw = {"stage": stage, "kind": kind, "review": st.get("review"), "attempts": st["attempts"].get(stage, 0)}
        ctx.put(awaiting=aw)
        if kind == "keyframes":
            ctx.agent_update(stage, status="review"); ctx.log("Images clés prêtes : en attente de votre validation dans le Studio (aucun clip n'est lancé tant que vous n'avez pas validé ; vous pouvez refaire une image seule).", "info", "video_generator")
        elif kind == "quality":
            ctx.agent_update(stage, status="review"); hr_ = (st.get("review") or {}).get("human")
            ctx.log((f"Des plans sont faibles ou leurs visages ne sont pas restaurés ({STAGE_NAME[stage]}) : validation humaine demandée, rien n'est relancé automatiquement (aucun GPU consommé). Acceptez pour monter quand même, ou relancez « Régénérer »." if hr_ else f"Trois tentatives épuisées pour {STAGE_NAME[stage]} : validation humaine demandée (aucun GPU supplémentaire consommé)."), "warn")
            ctx.agent_update("quality_supervisor", status="review")
        elif kind == "script": ctx.log("Scénario prêt : en attente de votre validation dans le Studio.")
        ctx.project_update(status="awaiting", stage=stage); return {}
    node.__name__ = "pause_" + kind; return node

def finalize(st: S) -> S:
    ctx = Ctx(st["pid"]); scores = st.get("scores", {}); avg = round(sum(scores.values()) / max(len(scores), 1))
    weak = []
    try:      # v18o : le score global tient compte des plans faibles (avant : 97/100 avec une séquence à 55 et des visages non restaurés)
        vm = ctx.get("video_meta") or {}; c1 = ctx.get("continuity") or {}
        weak = sorted(set(vm.get("flagged") or []) | set(vm.get("review") or []) | set(c1.get("regen_failed") or []) | set(c1.get("unfixable") or []) | {i for i, v in (c1.get("shots") or {}).items() if v.get("score", 100) < 80})
        if weak: pen = min(25, 5 * len(weak)); ctx.log(f"Score ajusté : -{pen} points ({len(weak)} plan(s) faible(s) : {', '.join(weak)})", "warn"); avg = max(0, avg - pen)
    except Exception: pass
    ctx.agent_update("quality_supervisor", status="done", progress=100, score=avg, result={"summary": scores, "export": "MP4 valide"})
    ed = ctx.get("edit", {}); ctx.put(awaiting=None)
    keep_only_final(ctx, ed.get("final"))
    ctx.project_update(status="done", stage="done", score=avg, error=""); ctx.log(f"✔ Vidéo terminée : {ed.get('duration')}s, score global {avg}/100" + (f" — ATTENTION : {len(weak)} plan(s) à revoir ({', '.join(weak)})" if weak else ""), "warn" if weak else "info")
    return {}

def keep_only_final(ctx, final):
    """Demande utilisateur : seule la vidéo FINALE reste dans la base et sur le disque (plus de clips, images clés, voix, sous-titres… intermédiaires)."""
    import shutil
    from pathlib import Path
    from . import storage
    from .db import SessionLocal
    from .models import Asset
    if not final or not Path(final).exists(): return          # pas de vidéo finale valide : on ne supprime rien
    n = 0
    with SessionLocal() as db:
        for a in db.query(Asset).filter_by(project_id=ctx.pid).all():
            if a.kind == "final": continue
            try: storage.absp(a.path).unlink(missing_ok=True)
            except Exception: pass
            db.delete(a); n += 1
        db.commit()
    fin = Path(final).resolve()
    for sub in ("audio", "characters", "clips", "environments", "keyframes", "lipaudio", "storyboard", "voices", "kaggle"):
        shutil.rmtree(ctx.dir(sub), ignore_errors=True)
    ed = ctx.dir("edit")
    for f in list(ed.iterdir()):
        if f.resolve() == fin: continue
        shutil.rmtree(f, ignore_errors=True) if f.is_dir() else f.unlink(missing_ok=True)
    ctx.put(cleaned=True); ctx.log(f"Base nettoyée : {n} fichier(s) intermédiaire(s) supprimé(s), seule la vidéo finale est conservée")

def finalize_partial(st: S) -> S:
    ctx = Ctx(st["pid"]); ctx.put(awaiting=None); ctx.project_update(status="done", stage=st["stage"]); ctx.log(f"Étape {STAGE_NAME[st['stage']]} régénérée."); return {}

def build():
    g = StateGraph(S)
    for k in STAGE_ORDER: g.add_node(k, make_producer(k))
    g.add_node("supervisor", supervise); g.add_node("pause_script", pause("script")); g.add_node("pause_quality", pause("quality")); g.add_node("pause_keyframes", pause("keyframes")); g.add_node("finalize", finalize); g.add_node("finalize_partial", finalize_partial)
    g.add_conditional_edges(START, lambda s: s["start_at"], {k: k for k in STAGE_ORDER})
    for k in STAGE_ORDER: g.add_conditional_edges(k, lambda s: ("pause_" + s["pause"]) if s.get("pause") else "supervisor", {"supervisor": "supervisor", "pause_keyframes": "pause_keyframes"})
    g.add_conditional_edges("supervisor", route, {**{k: k for k in STAGE_ORDER}, "pause_script": "pause_script", "pause_quality": "pause_quality", "finalize": "finalize", "finalize_partial": "finalize_partial"})
    for n in ("pause_script", "pause_quality", "pause_keyframes", "finalize", "finalize_partial"): g.add_edge(n, END)
    return g.compile()

GRAPH = build()
