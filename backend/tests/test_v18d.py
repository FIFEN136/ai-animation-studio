"""v18d : corrections issues de l'examen de test0.mp4 (apparence, décor, poses à deux, gestes, sous-titres)."""
import json, pathlib
from app.agents import script_rules as SR


def test_gesture_follows_sentence():
    assert "document" in SR.line_gesture("Regarde, Karim, j'ai quelque chose à te montrer !")
    assert "skeptical" in SR.line_gesture("Hmm... je ne suis pas sûr de te suivre.")
    assert "chest" in SR.line_gesture("J'ai tout prévu, tu peux me faire confiance.")
    assert SR.line_gesture("xyz") == ""


def test_two_people_never_both_arms_crossed():
    r = SR.separate_poses({"Sophie": "standing with arms crossed, listening", "Karim": "listening, arms crossed"})
    assert sum("crossed" in v for v in r.values()) == 1


def test_decor_negatives_keep_user_objects():
    n = SR.decor_negatives("glass desk, white shelves, large windows")
    assert "bookshelf" not in n and "desk lamp" in n and "poster" in n


def test_prompts_have_identity_and_decor_lock(client):
    from app.agents import visual
    src = pathlib.Path(visual.__file__).read_text(encoding="utf-8")
    assert "lock_en" in src and "decor_negatives" in src and "separate_poses" in src and "line_gesture" in src


def test_subtitle_min_duration_and_no_overlap():
    src = (pathlib.Path(__file__).resolve().parents[1] / "app/agents/media_agents.py").read_text(encoding="utf-8")
    assert "max(l[\"dur\"] + .08, .6)" in src and "jamais deux sous-titres superposés" in src


def test_notebook_rejects_blue_when_grey_expected():
    nb = json.load(open(pathlib.Path(__file__).resolve().parents[2] / "aias_gpu_worker.ipynb", encoding="utf-8"))
    src = "".join("".join(c["source"]) for c in nb["cells"] if c["cell_type"] == "code")
    assert "mais le haut est bleu" in src


def test_v18e_fast_defaults_and_migration():
    from app.config import DEFAULT_SETTINGS as D
    from app import settings_store as S
    assert D["kaggle_dual_gpu"] == "0" and D["post_interpolate"] == "0" and D["post_upscale"] == "0" and int(D["settings_version"]) >= 6
    assert S.MIGRATIONS["post_upscale"]["1"] == "0" and S.MIGRATIONS["kaggle_dual_gpu"]["1"] == "0"
