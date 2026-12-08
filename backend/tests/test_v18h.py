"""v18h : LLM distant gratuit (Gemini/Groq/OpenRouter) + bible commune + agents texte branchés dessus."""
import json, time
import httpx
import pytest
from app import llm, settings_store


class R:
    def __init__(self, code=200, data=None, headers=None): self.status_code = code; self._d = data or {}; self.headers = headers or {}
    def json(self): return self._d
    def raise_for_status(self):
        if self.status_code >= 400: raise httpx.HTTPStatusError("x", request=httpx.Request("POST", "http://x"), response=self)


@pytest.fixture(autouse=True)
def reset():
    old = settings_store.get("llm_enabled"); settings_store.put({"llm_enabled": "auto"})      # la suite de tests coupe le LLM par défaut
    llm._REMOTE.update(down_until=0.0, why="")
    yield
    settings_store.put({"llm_enabled": old, "llm_provider": "ollama", "llm_api_key": "", "llm_remote_model": ""}); llm._REMOTE.update(down_until=0.0, why="")


def test_gemini_call_format(client, monkeypatch):
    seen = {}
    def post(url, **kw): seen.update(url=url, **kw); return R(200, {"candidates": [{"content": {"parts": [{"text": '{"ok": true}'}]}}]})
    monkeypatch.setattr(llm.httpx, "post", post)
    settings_store.put({"llm_provider": "gemini", "llm_api_key": "KEY123"})
    assert llm.ask_json("sys", "user", "t") == {"ok": True}
    assert "gemini-2.5-flash:generateContent" in seen["url"] and seen["headers"]["x-goog-api-key"] == "KEY123" and "KEY123" not in seen["url"]
    assert seen["json"]["generationConfig"]["responseMimeType"] == "application/json" and seen["json"]["systemInstruction"]["parts"][0]["text"] == "sys"


def test_groq_openai_format_and_json_mode_fallback(client, monkeypatch):
    calls = []
    def post(url, **kw):
        calls.append(kw["json"]); return R(400) if "response_format" in kw["json"] else R(200, {"choices": [{"message": {"content": 'blabla {"a": 1} fin'}}]})
    monkeypatch.setattr(llm.httpx, "post", post)
    settings_store.put({"llm_provider": "groq", "llm_api_key": "gk"})
    assert llm.ask_json("s", "u", "t") == {"a": 1} and len(calls) == 2 and "response_format" not in calls[1]


def test_quota_then_fallback_to_ollama_and_suspension(client, monkeypatch):
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    n = {"c": 0}
    def post(url, **kw): n["c"] += 1; return R(429, headers={"retry-after": "1"})
    monkeypatch.setattr(llm.httpx, "post", post); monkeypatch.setattr(llm, "available", lambda: False)
    settings_store.put({"llm_provider": "gemini", "llm_api_key": "k"})
    assert llm.ask_json("s", "u", "t") is None and n["c"] == 2          # 429 : une relance, puis repli (Ollama absent -> règles)
    assert not llm.remote_available() and "quota" in llm._REMOTE["why"]
    assert llm.ask_json("s", "u", "t") is None and n["c"] == 2          # suspendu : plus aucun appel réseau


def test_bad_key_suspends_for_an_hour(client, monkeypatch):
    monkeypatch.setattr(llm.httpx, "post", lambda url, **kw: R(401)); monkeypatch.setattr(llm, "available", lambda: False)
    settings_store.put({"llm_provider": "openrouter", "llm_api_key": "bad"})
    assert llm.ask_json("s", "u", "t") is None and llm._REMOTE["down_until"] > time.time() + 3000 and "refusée" in llm._REMOTE["why"]


def test_key_is_masked_and_preserved(client, auth):
    client.put("/api/settings", headers=auth, json={"llm_provider": "gemini", "llm_api_key": "AIzaSECRET1234"})
    got = client.get("/api/settings", headers=auth).json()
    assert got["llm_api_key"].endswith("1234") and "SECRET" not in got["llm_api_key"] and got["llm_provider"] == "gemini"
    client.put("/api/settings", headers=auth, json=got)                  # le front renvoie la valeur masquée : la vraie clé est conservée
    assert settings_store.get("llm_api_key") == "AIzaSECRET1234"
    assert "AIzaSECRET1234" not in json.dumps(client.get("/api/diagnostic", headers=auth).json())


def test_no_key_means_no_remote(client):
    assert llm.remote_cfg() is None and llm.ask_remote("s", "u") is None and "Ollama" in llm.using()


def test_agents_share_the_bible_and_refine_actions(client, auth, monkeypatch):
    from app.agents import bible, visual
    from app.agents.common import Ctx
    from tests.test_pipeline import wait
    pid = client.post("/api/projects", headers=auth, json={"name": "Bible", "prompt": "Sophie et Karim discutent dans un bureau lumineux. Karim est sceptique, Sophie le rassure.", "duration": 15, "validate_script": False}).json()["id"]
    client.post(f"/api/projects/{pid}/generate", headers=auth); p = wait(client, auth, pid, {"done", "awaiting"}, 240)
    ctx = Ctx(pid); b = bible.build(ctx)
    assert "PERSONNAGE Sophie" in b and "PERSONNAGE Karim" in b and "SCÈNE 1" in b and "Règles absolues" in b
    shots = ctx.get("shots"); story = ctx.get("story")
    seen = {}
    def fake_ask(system, user, agent="", budget=0, max_tokens=0): seen["system"] = system; return {"plans": [{"id": shots[0]["id"], "en": "Sophie smiles warmly and gestures with an open hand toward Karim"}, {"id": shots[1]["id"], "en": "Le plan avec la caméra qui zoom sur elle"}]}
    monkeypatch.setattr(visual.__dict__.get("llm", llm), "ask_json", fake_ask, raising=False); monkeypatch.setattr(llm, "ask_json", fake_ask); monkeypatch.setattr(llm, "remote_available", lambda: True)
    n = visual.refine_actions(ctx, shots, story)
    assert n == 1 and shots[0]["action_en"].startswith("Sophie smiles") and shots[0]["refined"] and "PERSONNAGE Sophie" in seen["system"]       # la bible est dans le contexte du LLM ; la réponse française/caméra est rejetée


def test_handoff_reports_missing_character(client, auth):
    from app.agents import bible
    from app.agents.common import Ctx
    pid = client.post("/api/projects", headers=auth, json={"name": "H", "prompt": "Alex attend sur un banc dans un parc.", "duration": 10}).json()["id"]
    ctx = Ctx(pid); ctx.put(story={"characters": [{"name": "Alex"}], "scenes": [{"id": 1, "location": "Le parc", "dialogues": [{"who": "Zoé", "text": "Salut"}]}]})
    assert any("Zoé" in x for x in bible.handoff(ctx, "Test"))
