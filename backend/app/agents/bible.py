"""Bible de production partagée (v18h) : un seul résumé, lu par TOUS les agents texte, pour qu'ils travaillent ensemble (mêmes personnages, même décor, mêmes règles).
Chaque agent qui interroge le LLM reçoit cette bible ; le résultat de chaque agent est relu par le suivant (voir `handoff`)."""
from __future__ import annotations
import re, logging
from .. import llm

log = logging.getLogger("bible")

RULES = ("Règles absolues : respecter à la lettre le scénario de l'utilisateur (lieux, actions, émotions, noms propres) ; ne rien inventer ; mêmes visages, mêmes tenues et même décor dans tous les plans ; "
         "caméra stable ; une scène suit la précédente ; aucune instruction de mise en scène dans les répliques.")


def build(ctx) -> str:
    story = ctx.get("story") or {}; p = ctx.params(); chars = {c.get("name"): c for c in (ctx.get("characters") or [])}
    out = [f"TITRE : {story.get('title', '')}", f"STYLE : {p.get('style', '3d')} | DURÉE : {p.get('duration', '')} s | LANGUE : {p.get('lang', 'fr')}", RULES]
    for c in story.get("characters", []):
        d = chars.get(c["name"], {}); look = c.get("look") or {}
        fixed = d.get("tag_en") or ", ".join(x for x in (look.get("age") and f"{look['age']} ans", look.get("skin"), look.get("hair"), look.get("top"), look.get("accessory")) if x)
        out.append(f"PERSONNAGE {c['name']} ({c.get('gender', '')}, {c.get('age', '')} ans) : {c.get('description', '')[:140]} | apparence figée : {fixed}")
    for sc in story.get("scenes", []):
        out.append(f"SCÈNE {sc['id']} ({sc.get('location', '')}, {sc.get('time', '')}) : {(sc.get('summary') or '')[:150]} | décor : {sc.get('decor_en', '')[:120]}")
    return "\n".join(out)[:5500]


def ask(ctx, agent: str, task: str, user: str, max_tokens: int = 1800, budget: int = 120) -> dict | None:
    """Appel LLM d'un agent, avec la bible commune en contexte (distant gratuit d'abord, puis Ollama, sinon None = l'agent garde ses règles)."""
    try: b = build(ctx)
    except Exception: b = ""
    system = f"Tu es l'agent « {agent} » d'une chaîne de production de vidéo d'animation. Voici la BIBLE DE PRODUCTION commune à tous les agents ; ne la contredis jamais :\n{b}\n\nTÂCHE : {task}\nRéponds UNIQUEMENT par un objet JSON valide."
    return llm.ask_json(system, user, agent, budget=budget, max_tokens=max_tokens)


def french(t: str) -> bool:
    return len(re.findall(r"\b(le|la|les|un|une|des|du|de|est|et|qui|sur|dans|il|elle|vers|avec|pour)\b", t.lower())) >= 3


def handoff(ctx, agent: str) -> list:
    """Vérifie ce que l'agent précédent a livré avant de travailler dessus : personnages déclarés, lieux, voix. Les écarts sont journalisés (et corrigés par l'agent quand il le peut)."""
    probs = []
    try:
        story = ctx.get("story") or {}; names = {c["name"] for c in story.get("characters", [])} | {"Narrateur"}
        for sc in story.get("scenes", []):
            for d in sc.get("dialogues", []):
                if d.get("who") not in names: probs.append(f"scène {sc['id']} : « {d.get('who')} » parle sans fiche personnage")
            if not sc.get("location"): probs.append(f"scène {sc['id']} : lieu manquant")
        shots = ctx.get("shots") or []
        for s in shots:
            for c in s.get("characters", []):
                if c not in names: probs.append(f"plan {s.get('id')} : personnage « {c} » inconnu")
        ctx.log(f"Communication entre agents → {agent} : " + ("tout ce qui a été livré en amont est cohérent" if not probs else f"{len(probs)} écart(s) : " + "; ".join(probs[:3])), "info" if not probs else "warn")
    except Exception as e:      # la vérification ne doit jamais bloquer la production
        log.warning("handoff %s : %s", agent, e)
    return probs
