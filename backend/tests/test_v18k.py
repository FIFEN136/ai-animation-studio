"""v18k : validation des images clés (refus d'une image seule), décor, contrôle du scénario, notebook, réglages."""
import json, ast
from pathlib import Path
from app.agents import screenplay as SP
from app.agents.common import Ctx, NeedsValidation
from app.api import routes
from tests.test_v18j import CAFE

def _proj(client, auth):
    r = client.post("/api/projects", json={"name": "kf", "prompt": "Une histoire de test assez longue pour passer la validation."}, headers=auth); assert r.status_code == 200, r.text
    return r.json()["id"]

def test_validate_keyframes_refuses_only_marked_shot(client, auth, monkeypatch):
    pid = _proj(client, auth); calls = []
    monkeypatch.setattr(routes, "start_or_409", lambda pid_, **k: calls.append(k))
    c = Ctx(pid); c.put(awaiting={"stage": "video_generator", "kind": "keyframes"}, shots=[{"id": "s1_1"}, {"id": "s1_2"}, {"id": "s2_1"}], flag_runs={"k_s1_2": 1})
    r = client.post(f"/api/projects/{pid}/action", json={"action": "validate_keyframes", "shots": ["s1_2", "inconnu"], "reason": "décor non respecté"}, headers=auth); assert r.status_code == 200, r.text
    st = Ctx(pid).get; assert st("flag_runs") == {"k_s1_2": 2}      # graine changée pour s1_2 seulement
    assert not st("kf_ok") and calls and calls[0]["start_at"] == "video_generator" and calls[0]["skip_pause"]
    r = client.post(f"/api/projects/{pid}/action", json={"action": "validate_keyframes"}, headers=auth); assert r.status_code == 200
    assert Ctx(pid).get("kf_ok") is True

def test_validate_keyframes_needs_pending_gate(client, auth):
    pid = _proj(client, auth)
    assert client.post(f"/api/projects/{pid}/action", json={"action": "validate_keyframes"}, headers=auth).status_code == 409

def test_needs_validation_kind():
    assert NeedsValidation("keyframes").kind == "keyframes"

def test_script_linter_flags_hard_actions():
    from app.agents import screenplay
    story = screenplay.build(CAFE); lw = screenplay.lint(story)
    txt = json.dumps(lw, ensure_ascii=False)
    assert len(lw) >= 3 and "entrée/sortie" in txt and "changement de posture" in txt
    assert all("suggestion" in x for x in lw)

def test_settings_defaults():
    from app import config
    d = config.DEFAULT_SETTINGS
    assert int(d["settings_version"]) >= 6 and d["validate_keyframes"] == "1" and d["clip_max_s"] == "0"

def test_notebook_has_v18k_parts():
    nb = json.loads((Path(__file__).resolve().parents[2] / "kaggle" / "aias_gpu_worker.ipynb").read_text())
    src = "\n".join("".join(c["source"]) for c in nb["cells"] if c["cell_type"] == "code")
    for k in ("ip-adapter-plus-face_sdxl_vit-h", "decor_init", "AutoPipelineForImage2Image", "cut_at", "face_restore", "GFPGANv1.4", "clip_detail", "détecteur peu fiable sur dessin"): assert k in src, k
    for c in nb["cells"]:
        if c["cell_type"] == "code": ast.parse("".join(c["source"]))

def test_cache_version_bumped():
    from app.media import kaggle
    assert int(kaggle.CACHE_VERSION) >= 7
