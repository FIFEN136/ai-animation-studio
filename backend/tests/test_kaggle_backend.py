import os, sys, time
from pathlib import Path
import pytest
from tests.test_pipeline import wait, PROMPT

def test_pipeline_on_kaggle_backend_with_fake_cli(client, auth, monkeypatch):
    from app import config, settings_store
    from app.media import kaggle as kg
    monkeypatch.setattr(kg, "KAGGLE_BIN", str(Path(__file__).parent / "fake_kaggle.py")); monkeypatch.setattr(kg, "POLL_SECONDS", 0.05)
    monkeypatch.setattr(kg.shutil, "which", lambda b: b if b == kg.KAGGLE_BIN else __import__("shutil").which(b) if False else b)
    monkeypatch.setattr(kg, "NOTEBOOK", Path(__file__).resolve().parents[2] / "kaggle" / "aias_gpu_worker.ipynb")
    settings_store.put({"gpu_backend": "kaggle", "kaggle_user": "tester"}); config.FAULT = ""
    pid = client.post("/api/projects", headers=auth, json={"name": "GPU", "prompt": PROMPT, "duration": 15, "validate_script": False}).json()["id"]
    client.post(f"/api/projects/{pid}/generate", headers=auth)
    p = wait(client, auth, pid, {"done", "awaiting"}, 240)
    if p["status"] == "awaiting" and (p["state"].get("awaiting") or {}).get("kind") == "keyframes":      # v18l : l'humain valide les images clés avant les clips
        assert client.post(f"/api/projects/{pid}/action", headers=auth, json={"action": "validate_keyframes"}).status_code == 200
        time.sleep(1); p = wait(client, auth, pid, {"done", "awaiting"}, 240)
    logs = [l["message"] for l in client.get(f"/api/projects/{pid}/logs", headers=auth).json()]
    assert p["status"] == "done", ([(c["label"], c["status"], c["detail"]) for c in (p["state"].get("awaiting") or {}).get("review", {}).get("checks", []) if c["status"] != "ok"], [l for l in logs if "Erreur" in l or "NON" in l or "Passe" in l or "Séquence" in l][:8])
    assert any("Kaggle : envoi du lot « clips »" in l for l in logs) and any("Kaggle : envoi du lot « tts »" in l for l in logs) and any("Kaggle : envoi du lot « images »" in l for l in logs)
    # audit de la vidéo finale : fluide (30 i/s), durée = montage, voix et image de même durée, pas de segment figé
    import subprocess, json as _j
    from app.agents.common import Ctx
    e = Ctx(pid).get("edit"); f = e["final"]
    pr = _j.loads(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,r_frame_rate,duration", "-of", "json", f], capture_output=True, text=True).stdout)["streams"]
    v = next(s for s in pr if s["codec_type"] == "video"); a = next(s for s in pr if s["codec_type"] == "audio")
    assert v["r_frame_rate"] == "30/1", v
    assert abs(float(v["duration"]) - float(a["duration"])) < 0.3, (v["duration"], a["duration"])
    assert abs(float(v["duration"]) - sum(x["dur"] for x in e["timeline"])) < 0.5
    assert any("GPU économisé" in l or "Kaggle (clips)" in l for l in logs)
    settings_store.put({"gpu_backend": "local"})


def test_gpu_selftest_route(client, auth, monkeypatch):
    import time
    from pathlib import Path
    from app.media import kaggle as kg
    monkeypatch.setattr(kg, "KAGGLE_BIN", str(Path(__file__).parent / "fake_kaggle.py")); monkeypatch.setattr(kg, "POLL_SECONDS", 0.05)
    monkeypatch.setattr(kg.shutil, "which", lambda b: b)
    monkeypatch.setattr(kg, "NOTEBOOK", Path(__file__).resolve().parents[2] / "kaggle" / "aias_gpu_worker.ipynb")
    monkeypatch.setattr(kg, "kaggle_user", lambda: "tester")
    assert client.post("/api/settings/test-gpu", headers=auth).status_code == 200
    for _ in range(100):
        d = client.get("/api/settings/test-gpu", headers=auth).json()
        if d["state"] != "running": break
        time.sleep(0.2)
    assert d["state"] == "done", d
    assert d["report"]["gpu"] == "FAKE T4"


class _Ctx:
    def __init__(self): self.msgs = []
    def log(self, m, *a, **k): self.msgs.append(str(m))
    def progress(self, *a, **k): pass

def test_cleanup_old_deletes_finished_and_waits_for_running(monkeypatch):
    from app.media import kaggle as kg
    deleted = []; states = {"aias-a-1": ["COMPLETE"], "aias-b-2": ["RUNNING", "COMPLETE"]}
    monkeypatch.setattr(kg, "POLL_SECONDS", 0.01)
    monkeypatch.setattr(kg, "my_aias_slugs", lambda u: [s for s in states if s not in deleted])
    monkeypatch.setattr(kg, "kernel_status", lambda ref: (lambda l: l.pop(0) if len(l) > 1 else l[0])(states[ref.split("/")[1][:-4]]))
    monkeypatch.setattr(kg, "delete_job", lambda u, slug: deleted.append(slug))
    kg.cleanup_old(_Ctx(), "u", wait_min=1)
    assert sorted(deleted) == ["aias-a-1", "aias-b-2"]

def test_cleanup_old_gives_up_if_job_stays_active(monkeypatch):
    import pytest
    from app.media import kaggle as kg
    monkeypatch.setattr(kg, "POLL_SECONDS", 0.01); monkeypatch.setattr(kg, "my_aias_slugs", lambda u: ["aias-x-1"]); monkeypatch.setattr(kg, "kernel_status", lambda r: "RUNNING")
    with pytest.raises(kg.Fatal): kg.cleanup_old(_Ctx(), "u", wait_min=0)

def test_verify_rejects_result_of_other_job(tmp_path):
    import json, pytest
    from app.media.kaggle import KaggleBackend
    (tmp_path / "manifest.json").write_text(json.dumps({"job_id": "AAA", "kind": "tts", "ids": ["a"]}))
    KaggleBackend._verify(tmp_path, "AAA", "tts", ["a"])
    with pytest.raises(RuntimeError, match="autre lot"): KaggleBackend._verify(tmp_path, "BBB", "tts", ["a"])
    with pytest.raises(RuntimeError, match="manquants"): KaggleBackend._verify(tmp_path, "AAA", "tts", ["a", "b"])

def test_batch_retries_infrastructure_errors(monkeypatch, tmp_path):
    from pathlib import Path
    from app.media import kaggle as kg
    monkeypatch.setattr(kg, "POLL_SECONDS", 0.01); monkeypatch.setattr(kg.shutil, "which", lambda b: b); monkeypatch.setattr(kg, "kaggle_user", lambda: "u"); monkeypatch.setattr(kg, "cleanup_old", lambda *a, **k: None)
    monkeypatch.setattr(kg, "NOTEBOOK", Path(__file__).resolve().parents[2] / "kaggle" / "aias_gpu_worker.ipynb")
    calls = []
    def flaky(self, ctx, user, kind, items, t, opts=None):
        calls.append(1)
        if len(calls) < 3: raise RuntimeError("dataset create failed")
        return tmp_path
    monkeypatch.setattr(kg.KaggleBackend, "_run_once", flaky)
    assert kg.KaggleBackend()._batch(_Ctx(), "tts", [{"id": "a"}]) == tmp_path and len(calls) == 3
    calls.clear()
    def fatal(self, *a, **k): calls.append(1); raise kg.Fatal("notebook en erreur")
    monkeypatch.setattr(kg.KaggleBackend, "_run_once", fatal)
    import pytest
    with pytest.raises(kg.Fatal): kg.KaggleBackend()._batch(_Ctx(), "tts", [{"id": "a"}])
    assert len(calls) == 1

def test_batch_applies_automatic_fix_after_notebook_error(monkeypatch, tmp_path):
    from pathlib import Path
    from app.media import kaggle as kg
    monkeypatch.setattr(kg, "POLL_SECONDS", 0.01); monkeypatch.setattr(kg.shutil, "which", lambda b: b); monkeypatch.setattr(kg, "kaggle_user", lambda: "u"); monkeypatch.setattr(kg, "cleanup_old", lambda *a, **k: None)
    monkeypatch.setattr(kg, "NOTEBOOK", Path(__file__).resolve().parents[2] / "kaggle" / "aias_gpu_worker.ipynb"); monkeypatch.setattr(kg, "LEARNED", {})
    seen = []
    def run(self, ctx, user, kind, items, t, opts=None):
        seen.append(dict(opts))
        if len(seen) == 1: raise kg.Fatal("notebook en erreur", "Traceback...\nValueError: ip_adapter_image requires image_encoder")
        return tmp_path
    monkeypatch.setattr(kg.KaggleBackend, "_run_once", run); ctx = _Ctx()
    assert kg.KaggleBackend()._batch(ctx, "images", [{"id": "a"}]) == tmp_path
    assert seen == [{}, {"ip_adapter": False}] and any("CORRECTION AUTOMATIQUE" in m for m in ctx.msgs) and kg.LEARNED == {"ip_adapter": False}

def test_cancel_and_stop_leave_nothing_running_on_kaggle(monkeypatch):
    import pytest
    from pathlib import Path
    from app.media import kaggle as kg
    monkeypatch.setattr(kg, "KAGGLE_BIN", str(Path(__file__).parent / "fake_kaggle.py")); monkeypatch.setattr(kg, "POLL_SECONDS", 0.05)
    monkeypatch.setattr(kg.shutil, "which", lambda b: b); monkeypatch.setattr(kg, "kaggle_user", lambda: "tester")
    monkeypatch.setattr(kg, "NOTEBOOK", Path(__file__).resolve().parents[2] / "kaggle" / "aias_gpu_worker.ipynb")
    deleted = []; monkeypatch.setattr(kg, "delete_job", lambda u, slug: deleted.append(slug))
    class C(_Ctx):
        def dir(self, *sub):
            import tempfile; p = Path(tempfile.mkdtemp()).joinpath(*sub); p.mkdir(parents=True, exist_ok=True); return p
    monkeypatch.setattr(kg, "_cancelled", lambda ctx: True)
    with pytest.raises(kg.Fatal, match="Annulé"): kg.KaggleBackend()._batch(C(), "tts", [{"id": "a"}])
    assert len(deleted) == 1 and not kg.ACTIVE                      # lot supprimé, rien d'actif
    monkeypatch.setattr(kg, "my_aias_slugs", lambda u: ["aias-x-1", "aias-y-2"]); deleted.clear()
    assert kg.stop_all("tester") == ["aias-x-1", "aias-y-2"] and deleted == ["aias-x-1", "aias-y-2"]
    kg.ACTIVE["aias-z-3"] = "tester"; deleted.clear(); kg.stop_active(); assert deleted == ["aias-z-3"] and not kg.ACTIVE


def _fake_batch_factory(calls):
    import json
    def fake(self, ctx, kind, items, timeout_min=150, attempts=3):
        import tempfile
        calls.append([i["id"] for i in items]); d = Path(tempfile.mkdtemp())
        for i in items: (d / f"{i['id']}.png").write_bytes(b"PNG-" + i["id"].encode())
        (d / "manifest.json").write_text(json.dumps({"job_id": "x", "kind": kind, "ids": [i["id"] for i in items], "warnings": []})); return d
    return fake

def test_cache_only_sends_missing_items_to_gpu(monkeypatch, tmp_path):
    from app.media import kaggle as kg
    monkeypatch.setattr(kg, "LEARNED", {}); calls = []; monkeypatch.setattr(kg.KaggleBackend, "_batch", _fake_batch_factory(calls)); ctx = _Ctx(); be = kg.KaggleBackend()
    mk = lambda i, prompt: {"id": i, "prompt": prompt, "w": 64, "h": 64, "seed": 1, "kind": "x", "out": tmp_path / f"{i}.png"}
    be.images(ctx, [mk("a", "chat"), mk("b", "chien")]); assert calls == [["a", "b"]]
    be.images(ctx, [mk("a", "chat"), mk("b", "chien")]); assert calls == [["a", "b"]]                       # tout en cache : AUCUN lot, 0 h GPU
    be.images(ctx, [mk("a", "chat"), mk("b", "chien rouge")]); assert calls == [["a", "b"], ["b"]]        # seul l'élément modifié repart
    assert any("GPU économisé" in m for m in ctx.msgs) and (tmp_path / "a.png").read_bytes() == b"PNG-a"

def test_degraded_results_are_not_cached(monkeypatch, tmp_path):
    import json
    from app.media import kaggle as kg
    monkeypatch.setattr(kg, "LEARNED", {}); calls = []
    def fake(self, ctx, kind, items, timeout_min=150, attempts=3):
        import tempfile
        calls.append(1); d = Path(tempfile.mkdtemp())
        for i in items: (d / f"{i['id']}.png").write_bytes(b"x")
        (d / "manifest.json").write_text(json.dumps({"job_id": "x", "kind": kind, "ids": [i["id"] for i in items], "warnings": ["a : Wan impossible -> image clé animée par zoom"]})); return d
    monkeypatch.setattr(kg.KaggleBackend, "_batch", fake); be = kg.KaggleBackend(); ctx = _Ctx()
    t = lambda: [{"id": "a", "prompt": "p", "w": 8, "h": 8, "seed": 1, "kind": "x", "out": tmp_path / "a.png"}]
    be.images(ctx, t()); be.images(ctx, t()); assert len(calls) == 2                                      # dégradé : on retentera la vraie génération

def test_weekly_budget_blocks_new_batches_and_usage_is_recorded(monkeypatch):
    import pytest
    from pathlib import Path
    from app.media import kaggle as kg
    kg.usage_add("clips", 3600 * 31)
    u = kg.usage_week(); assert u["used_h"] >= 31 and u["budget_h"] == 30
    monkeypatch.setattr(kg, "KAGGLE_BIN", str(Path(__file__).parent / "fake_kaggle.py")); monkeypatch.setattr(kg.shutil, "which", lambda b: b); monkeypatch.setattr(kg, "kaggle_user", lambda: "tester")
    monkeypatch.setattr(kg, "NOTEBOOK", Path(__file__).resolve().parents[2] / "kaggle" / "aias_gpu_worker.ipynb"); monkeypatch.setattr(kg, "cleanup_old", lambda *a, **k: None)
    class C(_Ctx):
        def dir(self, *sub):
            import tempfile; p = Path(tempfile.mkdtemp()).joinpath(*sub); p.mkdir(parents=True, exist_ok=True); return p
    with pytest.raises(kg.Fatal, match="Plafond"): kg.KaggleBackend()._batch(C(), "tts", [{"id": "a"}])
    (kg._usage_file()).unlink()                                                                           # remise à zéro pour les autres tests

def test_eco_mode_keeps_previews_local(monkeypatch):
    from app import settings_store
    from app.media.base import get_backend
    settings_store.put({"gpu_backend": "kaggle", "gpu_eco": "1"})
    try:
        assert get_backend(stage="storyboard").name != "kaggle" and get_backend(stage="environment").name != "kaggle" and get_backend().name == "kaggle"
        settings_store.put({"gpu_eco": "0"}); assert get_backend(stage="storyboard").name == "kaggle"
    finally: settings_store.put({"gpu_backend": "local", "gpu_eco": "1"})


def test_dataset_files_are_flat_and_reach_the_notebook(client, auth, monkeypatch):
    """Régression : le vrai client Kaggle n'envoie pas les sous-dossiers ; refs/image/audio doivent être à la racine du dataset."""
    from pathlib import Path
    from app.media import kaggle as kg
    monkeypatch.setattr(kg, "KAGGLE_BIN", str(Path(__file__).parent / "fake_kaggle.py")); monkeypatch.setattr(kg, "POLL_SECONDS", 0.05); monkeypatch.setattr(kg.shutil, "which", lambda b: b)
    monkeypatch.setattr(kg, "kaggle_user", lambda: "tester"); monkeypatch.setattr(kg, "NOTEBOOK", Path(__file__).resolve().parents[2] / "kaggle" / "aias_gpu_worker.ipynb"); monkeypatch.setattr(kg, "LEARNED", {})
    import tempfile
    from PIL import Image
    d = Path(tempfile.mkdtemp()); (d / "sub").mkdir(); Image.new("RGB", (32, 32)).save(d / "sub" / "Thomas.png"); Image.new("RGB", (32, 32)).save(d / "sub" / "key.png"); (d / "sub" / "a.wav").write_bytes(b"RIFF")
    class C(_Ctx):
        def dir(self, *sub): p = Path(tempfile.mkdtemp()).joinpath(*sub); p.mkdir(parents=True, exist_ok=True); return p
    t = [{"id": "s1_1", "prompt": "p", "w": 64, "h": 48, "dur": 1, "seed": 1, "image": str(d / "sub" / "key.png"), "audio": str(d / "sub" / "a.wav"), "ref_images": [str(d / "sub" / "Thomas.png")], "out": str(d / "o.mp4")}]
    r = kg.KaggleBackend()._batch(C(), "clips", [{k: v for k, v in t[0].items() if k != "out"}])      # ne doit PAS lever FileNotFoundError
    assert (r / "s1_1.mp4").exists()


def test_accented_file_names_are_sent_as_ascii_to_kaggle(client, auth, monkeypatch):
    """Régression v12 : « Sébastien.png » faisait échouer le lot d'images clés (Kaggle perd les noms accentués)."""
    from pathlib import Path
    from app.media import kaggle as kg
    monkeypatch.setattr(kg, "KAGGLE_BIN", str(Path(__file__).parent / "fake_kaggle.py")); monkeypatch.setattr(kg, "POLL_SECONDS", 0.05); monkeypatch.setattr(kg.shutil, "which", lambda b: b)
    monkeypatch.setattr(kg, "kaggle_user", lambda: "tester"); monkeypatch.setattr(kg, "NOTEBOOK", Path(__file__).resolve().parents[2] / "kaggle" / "aias_gpu_worker.ipynb"); monkeypatch.setattr(kg, "LEARNED", {})
    import tempfile
    from PIL import Image
    d = Path(tempfile.mkdtemp()); Image.new("RGB", (32, 32)).save(d / "Sébastien.png")
    class C(_Ctx):
        def dir(self, *sub): p = Path(tempfile.mkdtemp()).joinpath(*sub); p.mkdir(parents=True, exist_ok=True); return p
    r = kg.KaggleBackend()._batch(C(), "images", [{"id": "k1", "prompt": "p", "w": 64, "h": 48, "seed": 1, "ref_images": [str(d / "Sébastien.png")]}])
    assert (r / "k1.png").exists()


def _clips_env(monkeypatch, tmp_path):
    from app.media import kaggle as kg
    from PIL import Image
    monkeypatch.setattr(kg, "KAGGLE_BIN", str(Path(__file__).parent / "fake_kaggle.py")); monkeypatch.setattr(kg, "POLL_SECONDS", 0.05); monkeypatch.setattr(kg.shutil, "which", lambda b: b)
    monkeypatch.setattr(kg, "kaggle_user", lambda: "tester"); monkeypatch.setattr(kg, "NOTEBOOK", Path(__file__).resolve().parents[2] / "kaggle" / "aias_gpu_worker.ipynb"); monkeypatch.setattr(kg, "LEARNED", {})
    monkeypatch.setenv("FAKE_KG_STATE", str(tmp_path / "st")); monkeypatch.setattr(kg, "STORAGE_DIR", tmp_path, raising=False)
    from app import config; monkeypatch.setattr(config, "STORAGE", tmp_path)
    ts = []
    for i in ("s1_1", "s1_2", "s1_3"):
        p = tmp_path / f"{i}.png"; Image.new("RGB", (32, 32)).save(p); ts.append({"id": i, "prompt": "p", "w": 64, "h": 48, "dur": 1, "seed": 1, "image": str(p), "ref_images": [], "out": str(tmp_path / "o" / f"{i}.mp4")})
    class C(_Ctx):
        def dir(self, *sub): p = tmp_path.joinpath("ctx", *sub); p.mkdir(parents=True, exist_ok=True); return p
    return kg, ts, C()

def test_only_the_degraded_clips_are_retried_with_a_fix(client, monkeypatch, tmp_path):
    """3 plans, s1_2 tombe en « out of memory » -> zoom ; l'application relance UNIQUEMENT s1_2 avec low_vram et obtient une vraie animation."""
    monkeypatch.setenv("FAKE_KG_OOM", "s1_2"); kg, ts, ctx = _clips_env(monkeypatch, tmp_path)
    be = kg.KaggleBackend(); r = be.clips(ctx, ts, lambda f: None)
    assert be.last_degraded == [] and set(r) == {"s1_1", "s1_2", "s1_3"}
    assert kg.LEARNED.get("low_vram") is True
    assert sum("envoi du lot « clips »" in m for m in ctx.msgs) == 2, ctx.msgs                      # lot complet puis le seul plan raté
    assert any("CORRECTION AUTOMATIQUE" in m and "s1_2" in m for m in ctx.msgs)

def test_unrecoverable_degraded_clip_is_reported_loudly(client, monkeypatch, tmp_path):
    monkeypatch.setenv("FAKE_KG_OOM", "s1_3"); monkeypatch.setenv("FAKE_KG_ALWAYS", "1"); kg, ts, ctx = _clips_env(monkeypatch, tmp_path)
    be = kg.KaggleBackend(); r = be.clips(ctx, ts, lambda f: None)
    assert be.last_degraded == ["s1_3"] and "s1_3" in r
    assert any("NON animés" in m or "PAS animés" in m for m in ctx.msgs)


def test_user_stop_cancels_the_batch_without_any_retry(client, monkeypatch, tmp_path):
    """Régression du 15/11 : « Arrêter Kaggle » supprimait le notebook, puis l'application relançait un lot (heures GPU gaspillées)."""
    import time, pytest
    kg, ts, ctx = _clips_env(monkeypatch, tmp_path); calls = []
    def fake_run(self, ctx_, user, kind, items, timeout_min=150, opts=None):
        calls.append(1); kg._STOP_AT = time.time() + 1; raise RuntimeError("denied : le notebook a été supprimé")
    monkeypatch.setattr(kg.KaggleBackend, "_run_once", fake_run)
    with pytest.raises(kg.Fatal, match="Arrêt Kaggle demandé"): kg.KaggleBackend()._batch(ctx, "clips", [{"id": "a"}], 5)
    assert len(calls) == 1
    kg._STOP_AT = 0.0

def test_llm_timeout_suspends_the_llm_for_the_next_agents(client, monkeypatch):
    import httpx, time
    from app import llm
    n = []
    monkeypatch.setattr(llm, "available", lambda: True)
    def boom(*a, **k): n.append(1); raise httpx.ReadTimeout("timed out")
    monkeypatch.setattr(llm.httpx, "stream", boom); monkeypatch.setattr(llm, "pick_model", lambda s=None: "m")
    assert llm.ask_json("s", "u", "story_writer") is None and llm.ask_json("s", "u", "script_doctor") is None
    assert len(n) == 1, "le 2e agent ne doit pas attendre un nouveau délai de 10 min"
    llm._DOWN_UNTIL = 0.0
