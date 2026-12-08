import json, re, ast
from pathlib import Path
from app.agents import visual, supervisor, story
from app.media import kaggle

NB = Path(__file__).resolve().parents[2] / "kaggle" / "make_worker_nb.py"

def _shots():
    mk = lambda i, ch, sc=1: {"id": f"s{sc}_{i}", "scene": sc, "n": i, "characters": ch, "scene_characters": ["Tagne", "Grand-mère"], "type": "gros plan", "action": "idle", "dur": 3}
    return [mk(1, ["Tagne", "Grand-mère"]), mk(2, ["Tagne"]), mk(3, ["Tagne"]), mk(4, ["Tagne"]), mk(5, ["Tagne"]), mk(6, ["Tagne"])]

def test_hero_not_in_every_plan():
    sh = _shots(); chars = {"Tagne": {}, "Grand-mère": {}}
    n = visual.diversify_shots(sh, chars)
    assert n >= 1 and any(s["characters"] != ["Tagne"] for s in sh[1:])
    assert any(s.get("cutaway") for s in sh)

def test_setting_shot_when_alone():
    sh = _shots()
    for s in sh: s["scene_characters"] = ["Tagne"]
    visual.diversify_shots(sh, {"Tagne": {}})
    assert any(s["characters"] == [] and s["type"] == "plan d'ensemble" for s in sh)

def test_style_negatives_and_lock():
    assert "photorealistic" in visual.STYLE_NEG["2d"] and "flat 2d" in visual.STYLE_NEG["3d"]
    assert "2D animation" in visual.style_lock("2d") and "3D" in visual.style_lock("3d")

def test_notebook_restore_fix():
    src = NB.read_text()
    assert "isinstance(o, (tuple, list))" in src and "_gfp_by_boxes" in src and "RESTORE_FAIL" in src
    assert "tpad=stop_mode=clone:stop_duration={max(dur - th" not in src and "'-t', f'{th:.3f}'" in src

def test_notebook_compiles():
    nb = json.load(open(NB.parent / "aias_gpu_worker.ipynb"))
    for c in nb["cells"]:
        if c["cell_type"] == "code": ast.parse("\n".join(l for l in "".join(c["source"]).split("\n") if not l.startswith(("!", "%"))))

def test_clip_meta_passed():
    t = Path(kaggle.__file__).read_text(); assert '"people", "shot_type", "faces")' in t
    m = Path(visual.__file__).parent.joinpath("media_agents.py").read_text(); assert '"shot_type": s.get("type", ""), "faces": len(s["characters"]), "prompt"' in m and 'resolution(p["format"], "high")' in m
    assert int(kaggle.CACHE_VERSION) >= 9

def test_supervisor_blocks_weak():
    t = Path(supervisor.__file__).read_text(); assert 'ch_["human"] = True' in t and "VALIDATION HUMAINE REQUISE" in t
    g = (Path(supervisor.__file__).parents[1] / "graph.py").read_text(); assert "Score ajusté" in g and 'not rv.get("human")' in g

def test_story_prompt_has_rule():
    assert "(3b)" in story.SYS_STORY

def test_style_controller_flags_photo_among_flat_images():
    import numpy as np
    from PIL import Image
    src = NB.read_text(); code = src[src.index("def style_sig"):src.index("def _face_boxes")]
    ns = {}; exec(code, ns)
    rng = np.random.default_rng(1)
    def flat(c): a = np.zeros((256, 256, 3), 'uint8'); a[:] = c; a[100:160, 60:200] = (c[2], c[0], c[1]); return Image.fromarray(a)
    photo = Image.fromarray(rng.integers(0, 255, (256, 256, 3), dtype='uint8'))
    sigs = {f"s{i}": ns["style_sig"](flat((40 * i % 255, 120, 200))) for i in range(5)}; sigs["sX"] = ns["style_sig"](photo)
    bad = ns["style_outliers"](sigs)
    assert list(bad) == ["sX"] and "réaliste" in bad["sX"]
    assert ns["style_outliers"]({k: v for k, v in sigs.items() if k != "sX"}) == {}

def test_notebook_has_style_controller_for_keyframes_and_clips():
    s = NB.read_text(); assert "style_outliers(SIGS)" in s and "le style du clip dérive" in s
