"""Modèle de langage partagé par les agents (Ollama). Sans Ollama (ou trop lent) : retour None -> les agents utilisent leur logique heuristique.
v18 : réponse en flux (on ne boude plus 10 min dans le vide), délai TOTAL par appel, modèle choisi parmi ceux réellement installés, contexte réduit."""
import json, logging, time
import httpx
from . import settings_store

log = logging.getLogger("llm")
_state = {"down_until": 0.0}
PREFER = ["qwen2.5:3b", "qwen2.5:7b", "llama3.2:3b", "qwen2.5:1.5b", "llama3.1:8b", "mistral:7b", "gemma2:2b"]      # du plus rapide utile au plus lent
_MODEL = {"name": None, "at": 0.0}

def _tags(url: str) -> list:
    r = httpx.get(url.rstrip("/") + "/api/tags", timeout=1.5); r.raise_for_status()
    return [m.get("name", "") for m in r.json().get("models", [])]

def available() -> bool:
    s = settings_store.get_all()
    if s["llm_enabled"] == "off" or time.time() < _state["down_until"]: return False
    try: _tags(s["ollama_url"]); return True
    except Exception as e:
        log.warning("Ollama injoignable (%s) : agents en mode heuristique pendant 60 s", e); _state["down_until"] = time.time() + 60; return False

def pick_model(s: dict | None = None) -> str:
    """Le modèle demandé s'il est installé ; sinon le meilleur modèle installé (rapide d'abord). Évite l'erreur 404 « model not found » puis 600 s perdues."""
    s = s or settings_store.get_all()
    if _MODEL["name"] and time.time() - _MODEL["at"] < 300: return _MODEL["name"]
    want = s["ollama_model"]
    try:
        have = _tags(s["ollama_url"])
        if want in have or (":" not in want and any(h.split(":")[0] == want for h in have)): name = want
        else: name = next((m for m in PREFER if m in have), have[0] if have else want)
        if name != want: log.warning("Modèle LLM « %s » non installé : utilisation de « %s »", want, name)
    except Exception: name = want
    _MODEL.update(name=name, at=time.time()); return name

def _extract(t: str):
    a, b = t.find("{"), t.rfind("}")
    if a < 0 or b < a: raise ValueError("pas de JSON dans la réponse")
    return json.loads(t[a:b + 1])


# ---------- LLM distant gratuit (v18h) : Google AI Studio (Gemini), Groq, OpenRouter. Ollama reste le secours. ----------
PROVIDERS = {
    "gemini": {"label": "Google AI Studio (Gemini)", "model": "gemini-2.5-flash", "url": "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"},
    "groq": {"label": "Groq", "model": "llama-3.3-70b-versatile", "url": "https://api.groq.com/openai/v1/chat/completions"},
    "openrouter": {"label": "OpenRouter", "model": "meta-llama/llama-3.3-70b-instruct:free", "url": "https://openrouter.ai/api/v1/chat/completions"},
}
_REMOTE = {"down_until": 0.0, "why": ""}


def remote_cfg(s: dict | None = None) -> dict | None:
    s = s or settings_store.get_all(); prov = (s.get("llm_provider") or "ollama").lower(); key = (s.get("llm_api_key") or "").strip()
    if prov not in PROVIDERS or not key: return None
    return {"provider": prov, "key": key, "model": (s.get("llm_remote_model") or "").strip() or PROVIDERS[prov]["model"], "url": PROVIDERS[prov]["url"]}


def remote_available() -> bool:
    return s_ok(remote_cfg()) and time.time() >= _REMOTE["down_until"] and (settings_store.get("llm_enabled") != "off")

def s_ok(c) -> bool: return bool(c)


def _remote_call(cfg: dict, system: str, user: str, max_tokens: int, timeout: float) -> str:
    if cfg["provider"] == "gemini":
        r = httpx.post(cfg["url"].format(model=cfg["model"]), timeout=timeout, headers={"x-goog-api-key": cfg["key"]}, json={
            "systemInstruction": {"parts": [{"text": system}]}, "contents": [{"role": "user", "parts": [{"text": user}]}],
            "generationConfig": {"responseMimeType": "application/json", "temperature": 0.6, "maxOutputTokens": max(max_tokens, 1500)}})
        r.raise_for_status(); d = r.json()
        return "".join(p.get("text", "") for p in (d.get("candidates") or [{}])[0].get("content", {}).get("parts", []))
    body = {"model": cfg["model"], "temperature": 0.6, "max_tokens": max(max_tokens, 1500), "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
    hdr = {"Authorization": "Bearer " + cfg["key"]}
    r = httpx.post(cfg["url"], timeout=timeout, headers=hdr, json={**body, "response_format": {"type": "json_object"}})
    if r.status_code == 400: r = httpx.post(cfg["url"], timeout=timeout, headers=hdr, json=body)      # certains modèles n'ont pas le mode JSON
    r.raise_for_status(); return (r.json().get("choices") or [{}])[0].get("message", {}).get("content", "")


def ask_remote(system: str, user: str, agent: str = "", max_tokens: int = 1400, timeout: float = 60) -> dict | None:
    """Appel au LLM distant gratuit. None si non configuré / limité / en panne (l'appelant bascule sur Ollama puis sur les règles)."""
    cfg = remote_cfg()
    if not cfg or time.time() < _REMOTE["down_until"] or settings_store.get("llm_enabled") == "off": return None
    t0 = time.time()
    for attempt in (1, 2):
        try:
            out = _extract(_remote_call(cfg, system, user, max_tokens, timeout))
            log.info("LLM distant (%s) %s ok en %.1fs", cfg["provider"], agent, time.time() - t0, extra={"agent": agent, "ms": int((time.time() - t0) * 1000)}); return out
        except httpx.HTTPStatusError as e:
            c = e.response.status_code
            if c == 429 and attempt == 1:
                wait = min(20.0, float(e.response.headers.get("retry-after", 8) or 8)); time.sleep(wait); continue
            if c in (401, 403): _REMOTE.update(down_until=time.time() + 3600, why=f"clé refusée ({c})"); log.error("LLM distant %s : clé API refusée (%s) — Ollama prend le relais", cfg["provider"], c)
            elif c == 429: _REMOTE.update(down_until=time.time() + 180, why="quota gratuit atteint"); log.warning("LLM distant %s : quota gratuit atteint — Ollama prend le relais pendant 3 min", cfg["provider"])
            else: _REMOTE.update(down_until=time.time() + 60, why=f"erreur {c}"); log.error("LLM distant %s : erreur HTTP %s", cfg["provider"], c)
            return None
        except Exception as e:
            if attempt == 1 and isinstance(e, ValueError): continue      # réponse sans JSON valide : un second essai
            _REMOTE.update(down_until=time.time() + 60, why=type(e).__name__); log.error("LLM distant %s a échoué (%s) — Ollama prend le relais", cfg["provider"], e or type(e).__name__); return None
    return None


def test_remote() -> dict:
    cfg = remote_cfg()
    if not cfg: return {"configured": False}
    _REMOTE["down_until"] = 0.0; t0 = time.time()
    out = ask_remote('Réponds uniquement par un JSON {"ok": true, "mot": "<un mot français>"}', "Test de connexion.", "test", 60, 30)
    return {"configured": True, "provider": cfg["provider"], "model": cfg["model"], "ok": bool(out), "seconds": round(time.time() - t0, 1), "why": _REMOTE["why"] if not out else ""}


def using() -> str:
    c = remote_cfg(); return f"{PROVIDERS[c['provider']]['label']} ({c['model']})" if c and remote_available() else "Ollama (local)"

_DOWN_UNTIL = 0.0

def ask_json(system: str, user: str, agent: str = "", budget: int = 240, max_tokens: int = 1400) -> dict | None:
    """Retourne un dict JSON, ou None si le LLM n'est pas disponible / répond mal / dépasse `budget` secondes (l'appelant bascule en heuristique)."""
    global _DOWN_UNTIL
    out_r = ask_remote(system, user, agent, max_tokens, min(60, budget))      # 1) LLM distant gratuit s'il est configuré
    if out_r is not None: return out_r
    if time.time() < _DOWN_UNTIL: log.warning("LLM %s ignoré : suspendu après un délai dépassé (reprise dans %d min) → repli heuristique immédiat", agent, int((_DOWN_UNTIL - time.time()) / 60) + 1); return None
    if not available(): return None
    s = settings_store.get_all(); t0 = time.time(); txt = ""
    try:
        with httpx.stream("POST", s["ollama_url"].rstrip("/") + "/api/chat", timeout=httpx.Timeout(90, connect=5), json={
                "model": pick_model(s), "stream": True, "format": "json", "keep_alive": "30m", "options": {"num_ctx": 4096, "num_predict": max_tokens, "temperature": 0.6},
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}) as r:
            r.raise_for_status()
            for line in r.iter_lines():
                if not line: continue
                j = json.loads(line); txt += (j.get("message") or {}).get("content", "")
                if j.get("done"): break
                if time.time() - t0 > budget: raise TimeoutError(f"délai de {budget}s dépassé")
        out = _extract(txt)
        log.info("LLM %s ok en %.1fs", agent, time.time() - t0, extra={"agent": agent, "ms": int((time.time() - t0) * 1000)})
        return out
    except Exception as e:
        if isinstance(e, (httpx.TimeoutException, TimeoutError)): _DOWN_UNTIL = time.time() + 600      # trop lent pour cette machine : pas de nouvelle attente avant 10 min
        log.error("LLM %s a échoué (%s) : repli heuristique", agent, e or type(e).__name__, extra={"agent": agent}); return None
