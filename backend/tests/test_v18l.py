"""v18l : bouche après la voix, entrées/porte, détecteur de visages, restauration complète, style en premier."""
import json, subprocess, shutil, tempfile
from pathlib import Path
from app.agents import visual as V

NB = Path(__file__).resolve().parents[2] / "kaggle" / "aias_gpu_worker.ipynb"
def _src(): return "\n".join("".join(c["source"]) for c in json.loads(NB.read_text())["cells"] if c["cell_type"] == "code")

def test_enter_detection_and_notebook_parts():
    assert V.plan_enters("Marc entre dans le café et s'approche") and V.plan_enters("Marc enters the cafe") and not V.plan_enters("Léa regarde sa montre, inquiète")
    src = _src()
    for k in ("lbpcascade_animeface", "restauration complète", "style_drift", "mouth_tail", "speech_span", "--box", "REVIEW"): assert k in src, k
    assert "visage(s) manquant(s)" not in src      # plus de refus automatique répété : simple avertissement

def test_mouth_tail_stops_animation_after_voice():
    src = _src(); code = src[src.index("def speech_span"):src.index("# ---------- Restauration des visages")]
    t = Path(tempfile.mkdtemp())
    def ff(*x):
        r = subprocess.run(["ffmpeg", "-y", "-v", "error", *map(str, x)], capture_output=True, text=True); assert r.returncode == 0, r.stderr
    ns = dict(subprocess=subprocess, shutil=shutil, WORK=t, ff=ff); exec(code, ns)
    ff("-f", "lavfi", "-i", "sine=f=300:d=1.5", "-af", "adelay=500", "-t", "4", "-ar", "48000", t / "v.wav")
    ff("-f", "lavfi", "-i", "anullsrc=r=48000:cl=mono", "-i", t / "v.wav", "-filter_complex", "[0][1]amix=inputs=2:duration=longest", "-t", "4", t / "p.wav")
    sp = ns["speech_span"](t / "p.wav"); assert 0.3 < sp[0] < 0.8 and 1.7 < sp[1] < 2.3
    ff("-f", "lavfi", "-i", "testsrc=d=4:s=320x180:r=30", "-pix_fmt", "yuv420p", t / "c.mp4")
    ok, why = ns["mouth_tail"](t / "c.mp4", t / "p.wav", 4.0); assert ok, why
    d = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(t / "c.mp4")], capture_output=True, text=True).stdout)
    assert 2.0 < d < 2.8      # v18o : le plan est COUPÉ peu après la voix (plus d'image figée)

def test_settings_and_cache_v18l():
    from app import config
    from app.media import kaggle
    assert config.DEFAULT_SETTINGS["restore_full"] == "1" and config.DEFAULT_SETTINGS["final_sharpen"] == "1" and int(kaggle.CACHE_VERSION) >= 7

# ---------------- v18m ----------------
def test_close_up_has_single_subject():
    from app.agents import screenplay as S
    txt = "# T\n## Personnages principaux\n- **Léa** : 28 ans, pull vert.\n- **Marc** : 35 ans, veste grise.\n## SCÈNE 1 – Terrasse\n**Description :**\n- Lieu : un restaurant à ciel ouvert au pied de la tour Eiffel.\n**PLAN 1 :** Gros plan sur Marc. Il regarde Léa avec sérieux.\n**MARC :** Je pars à Lyon.\n**PLAN 2 :** Plan moyen. Marc regarde Léa, ils sourient ensemble.\n"
    ws = [p["who"] for sc in S.build(txt)["scenes"] for p in sc["plans"]]
    assert ws[0] == ["Marc"] and ws[1] == ["Marc", "Léa"], ws

def test_notebook_v18m_parts():
    src = _src()
    for k in ("_gfp_load", "FaceRestoreHelper", "spandrel", "stretch_ok", "première(s) image(s) parasite(s)", "cadrage «"): assert k in src, k
    assert "'basicsr', 'facexlib', 'gfpgan'" not in src      # plus d'installation de basicsr (plantait)

def test_outdoor_decor_and_old_lot_wait():
    from app.media import kaggle
    import inspect; assert inspect.signature(kaggle.cleanup_old).parameters["wait_min"].default == 90

def test_redo_decor_action(client, auth, monkeypatch):
    from app.agents.common import Ctx
    from app.api import routes
    from tests.test_v18k import _proj
    pid = _proj(client, auth); calls = []; monkeypatch.setattr(routes, "start_or_409", lambda pid_, **k: calls.append(k))
    Ctx(pid).put(awaiting={"stage": "video_generator", "kind": "keyframes"}, shots=[{"id": "s1_1"}], environments=[{"key": "terrasse|jour"}], flag_runs={})
    r = client.post(f"/api/projects/{pid}/action", json={"action": "validate_keyframes", "decors": ["terrasse|jour", "inconnu"]}, headers=auth); assert r.status_code == 200, r.text
    assert Ctx(pid).get("flag_runs") == {"e_terrasse|jour": 1} and calls and calls[0]["start_at"] == "environment_designer"
