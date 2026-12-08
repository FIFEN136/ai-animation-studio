"""Auto-réparation des erreurs simples (données incohérentes) ; tout le reste est escaladé à l'humain sans gaspiller d'essais ni de GPU."""
import json, logging
from .agents.story import norm_emotion, sanitize_story

log = logging.getLogger("heal")
HEALABLE = (KeyError, ValueError, IndexError, AttributeError, TypeError)

def heal_state(ctx) -> list[str]:
    """Normalise les données stockées (émotions hors liste, champs manquants). Renvoie la liste des réparations effectuées."""
    done = []
    story = ctx.get("story")
    if story:
        before = json.dumps(story, sort_keys=True, ensure_ascii=False); sanitize_story(story)
        if json.dumps(story, sort_keys=True, ensure_ascii=False) != before: ctx.put(story=story); done.append("émotions du scénario ramenées aux 7 émotions gérées")
    shots = ctx.get("shots")
    if shots:
        before = json.dumps(shots, sort_keys=True, ensure_ascii=False)
        for s in shots:
            s["emotion"] = norm_emotion(s.get("emotion"))
            for l in s.get("lines", []) or []: l["emotion"] = norm_emotion(l.get("emotion"))
        if json.dumps(shots, sort_keys=True, ensure_ascii=False) != before: ctx.put(shots=shots); done.append("émotions des plans normalisées")
    vl = ctx.get("voice_lines")
    if vl:
        before = json.dumps(vl, sort_keys=True, ensure_ascii=False)
        for l in vl: l["emotion"] = norm_emotion(l.get("emotion")) if "emotion" in l else l.get("emotion")
        if json.dumps(vl, sort_keys=True, ensure_ascii=False) != before: ctx.put(voice_lines=vl); done.append("émotions des répliques normalisées")
    return done

def try_heal(ctx, stage: str, exc: Exception) -> str:
    """Erreur « simple » = type d'erreur de données ET une réparation a réellement changé l'état. Sinon chaîne vide (→ pas de nouvel essai identique)."""
    if not isinstance(exc, HEALABLE): return ""
    try: fixes = heal_state(ctx)
    except Exception: log.exception("auto-réparation impossible"); return ""
    return " ; ".join(fixes)
