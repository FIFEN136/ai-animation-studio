import json, time, pytest
from tests.test_pipeline import PROMPT, wait

class FakeCtx:
    def __init__(self, **st): self.st = st
    def get(self, k, d=None): return self.st.get(k, d)
    def put(self, **kv): self.st.update(kv)

def test_norm_emotion_unknown_values():
    from app.agents.story import norm_emotion as n
    assert n("angoisse") == "peur" and n("Rage") == "colère" and n("heureux") == "joie" and n("larmes") == "pleurs"
    assert n("stupeur") == "surprise" and n("???") == "neutre" and n(None) == "neutre" and n("joie") == "joie"

def test_heal_state_normalizes_everything():
    from app import heal
    c = FakeCtx(story={"scenes": [{"dialogues": [{"who": "A", "text": "x", "emotion": "angoisse"}]}]}, shots=[{"emotion": "terreur", "lines": [{"emotion": "rage"}]}])
    fixes = heal.heal_state(c)
    assert len(fixes) == 2 and c.st["story"]["scenes"][0]["dialogues"][0]["emotion"] == "peur" and c.st["shots"][0]["emotion"] == "peur" and c.st["shots"][0]["lines"][0]["emotion"] == "colère"
    assert heal.heal_state(c) == []          # idempotent : plus rien à réparer

def test_autofix_table_and_error_extraction(tmp_path):
    from app.media import kaggle as kg
    assert kg.autofix("RuntimeError: CUDA out of memory", {}) == {"low_vram": True}
    assert kg.autofix("CUDA out of memory", {"low_vram": True}) == {}            # déjà tenté : on n'insiste pas
    assert kg.autofix("ValueError: ip_adapter_image requires image_encoder", {}) == {"ip_adapter": False}
    log = [{"stream_name": "stderr", "time": 1, "data": "Traceback (most recent call last):\n  File x\nValueError: boom\n"}, {"stream_name": "stderr", "time": 2, "data": "[NbConvertApp] Writing 1 bytes\n"}]
    (tmp_path / "k.log").write_text(json.dumps(log))
    tr = kg.extract_error(tmp_path); assert "ValueError: boom" in tr and "NbConvert" not in tr and kg.short_error(tr) == "ValueError: boom"

def _project_at_script(client, auth):
    r = client.post("/api/projects", headers=auth, json={"name": "Heal", "prompt": PROMPT, "duration": 20, "format": "16:9", "lang": "fr", "quality": "draft"}); pid = r.json()["id"]
    client.post(f"/api/projects/{pid}/generate", headers=auth); wait(client, auth, pid, {"awaiting"}); return pid

def test_director_bug_angoisse_is_fixed_and_self_heals(client, auth, monkeypatch):
    from app import graph
    from app.agents.common import Ctx
    pid = _project_at_script(client, auth)
    # 1) le bug rapporté : émotion « angoisse » déjà stockée dans le scénario, on relance Director AI
    st = Ctx(pid).get("story"); st["scenes"][0]["dialogues"][0]["emotion"] = "angoisse"; Ctx(pid).put(story=st)
    assert client.post(f"/api/projects/{pid}/action", headers=auth, json={"action": "retry", "stage": "director"}).status_code == 200
    p = wait(client, auth, pid, {"awaiting"}); ag = {a["agent"]: a for a in client.get(f"/api/projects/{pid}/agents", headers=auth).json()}
    assert ag["director"]["status"] == "done" and ag["director"]["attempts"] == 1, ag["director"]
    assert Ctx(pid).get("story")["scenes"][0]["dialogues"][0]["emotion"] == "peur"
    # 2) auto-réparation : l'agent plante une fois sur une donnée incohérente, l'application répare et relance seule
    real = graph.FUNCS["director"]; calls = []
    def poisoned(ctx, fb=""):
        calls.append(1)
        if len(calls) == 1:
            s = ctx.get("story"); s["scenes"][0]["dialogues"][0]["emotion"] = "angoisse"; ctx.put(story=s); raise KeyError("angoisse")
        return real(ctx, fb)
    monkeypatch.setitem(graph.FUNCS, "director", poisoned)
    client.post(f"/api/projects/{pid}/action", headers=auth, json={"action": "retry", "stage": "director"}); wait(client, auth, pid, {"awaiting"})
    logs = [l["message"] for l in client.get(f"/api/projects/{pid}/logs", headers=auth).json()]
    assert any("Auto-réparation réussie" in m for m in logs) and len(calls) == 2
    assert {a["agent"]: a for a in client.get(f"/api/projects/{pid}/agents", headers=auth).json()}["director"]["attempts"] == 1
    # 3) erreur complexe (donnée d'une étape précédente absente) : validation humaine tout de suite, sans 3 essais
    def broken(ctx, fb=""): raise TypeError("'NoneType' object is not subscriptable")
    monkeypatch.setitem(graph.FUNCS, "director", broken)
    client.post(f"/api/projects/{pid}/action", headers=auth, json={"action": "retry", "stage": "director"}); p = wait(client, auth, pid, {"awaiting"})
    assert p["state"]["awaiting"]["kind"] == "quality" and p["state"]["awaiting"]["attempts"] == 1, p["state"]["awaiting"]
    assert "validation humaine" in p["state"]["awaiting"]["review"]["instruction"].lower()
    # 4) la même erreur deux fois de suite n'est pas rejouée une 3e fois
    def other(ctx, fb=""): raise RuntimeError("panne X")
    monkeypatch.setitem(graph.FUNCS, "director", other)
    client.post(f"/api/projects/{pid}/action", headers=auth, json={"action": "retry", "stage": "director"}); p = wait(client, auth, pid, {"awaiting"})
    assert p["state"]["awaiting"]["attempts"] == 2, p["state"]["awaiting"]

def test_video_editor_survives_missing_clip(client, auth, monkeypatch):
    from app.agents.common import Ctx
    import app.graph as G; monkeypatch.setattr(G, "keep_only_final", lambda ctx, final: None)   # ici on teste le montage seul : on garde les fichiers intermédiaires
    pid = _project_at_script(client, auth)
    client.post(f"/api/projects/{pid}/action", headers=auth, json={"action": "validate_script"}); p = wait(client, auth, pid, {"done", "awaiting"}, 300); assert p["status"] == "done"
    clips = Ctx(pid).get("clips"); first = next(iter(clips)); clips.pop(first); Ctx(pid).put(clips=clips, cleaned=False)   # cleaned=False : on teste la robustesse du montage lui-même
    client.post(f"/api/projects/{pid}/action", headers=auth, json={"action": "retry", "stage": "video_editor"}); p = wait(client, auth, pid, {"done", "awaiting"}, 200)
    assert p["status"] == "done", p["state"].get("awaiting")
    assert any("sans clip" in l["message"] for l in client.get(f"/api/projects/{pid}/logs", headers=auth).json())

def test_keyframe_failure_stops_before_any_clip_gpu_time(client, auth, monkeypatch):
    from app.agents import media_agents
    from app import settings_store
    from app.agents.common import Ctx
    pid = _project_at_script(client, auth)
    client.post(f"/api/projects/{pid}/action", headers=auth, json={"action": "validate_script"}); assert wait(client, auth, pid, {"done", "awaiting"}, 300)["status"] == "done"
    class FakeGpu:
        name = "kaggle"
        def describe(self): return "GPU Kaggle (test)"
        def images(self, ctx, tasks): raise RuntimeError("IP-Adapter: image_encoder is None")
        def clips(self, ctx, tasks, on_progress): raise RuntimeError("CUDA out of memory")
    monkeypatch.setattr(media_agents, "get_backend", lambda: FakeGpu())
    settings_store.put({"kaggle_video_model": "Wan-AI/Wan2.2-TI2V-5B-Diffusers"}); Ctx(pid).put(cleaned=False)   # on teste l'étape vidéo seule
    client.post(f"/api/projects/{pid}/action", headers=auth, json={"action": "retry", "stage": "video_generator"}); p = wait(client, auth, pid, {"done", "awaiting"}, 200)
    ag = {a["agent"]: a for a in client.get(f"/api/projects/{pid}/agents", headers=auth).json()}
    msgs = [l["message"] for l in client.get(f"/api/projects/{pid}/logs", headers=auth).json()]
    assert any("Images clés impossibles" in m and "gaspiller" in m for m in msgs), msgs[-12:]
    assert not any("plans de secours" in m for m in msgs), "aucun clip ne doit être lancé sans images clés"
    settings_store.put({"kaggle_video_model": "Wan-AI/Wan2.1-T2V-1.3B-Diffusers"})


def test_only_the_final_video_is_kept_in_the_database(client, auth):
    from app.agents.common import Ctx
    pid = _project_at_script(client, auth)
    client.post(f"/api/projects/{pid}/action", headers=auth, json={"action": "validate_script"}); p = wait(client, auth, pid, {"done", "awaiting"}, 300); assert p["status"] == "done"
    kinds = [a["kind"] for a in client.get(f"/api/projects/{pid}/assets", headers=auth).json()]
    assert kinds == ["final"], kinds
    from pathlib import Path
    fin = Ctx(pid).get("edit")["final"]; assert Path(fin).exists()
    assert not list(Ctx(pid).dir("clips").iterdir()) and not list(Ctx(pid).dir("keyframes").iterdir())
    # régénérer après nettoyage : repart des fichiers, termine et ne garde de nouveau que la finale
    client.post(f"/api/projects/{pid}/action", headers=auth, json={"action": "retry", "stage": "video_editor"}); p = wait(client, auth, pid, {"done", "awaiting"}, 300); assert p["status"] == "done", p["state"].get("awaiting")
    assert [a["kind"] for a in client.get(f"/api/projects/{pid}/assets", headers=auth).json()] == ["final"]
