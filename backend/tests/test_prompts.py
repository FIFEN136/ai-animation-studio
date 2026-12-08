import re
from app.agents import visual

class Ctx:
    def __init__(self, **st): self.st = st; self.logs = []
    def get(self, k, d=None): return self.st.get(k, d)
    def put(self, **kv): self.st.update(kv)
    def progress(self, *a): pass
    def log(self, m, *a, **k): self.logs.append(m)
    def params(self): return {"style": "realiste", "duration": 20, "format": "16:9", "quality": "high", "name": "t", "prompt": "", "lang": "fr", "voice": ""}

def test_keyframe_prompt_puts_characters_first_and_fits_clip_window():
    """Régression : un prompt long était coupé par l'encodeur d'images (77 mots-pièces) → route vide, sans personnage."""
    chars = {n: {"name": n, "description_en": f"{n}, age 30, short black hair, brown skin, wearing a red sweater and blue jeans, athletic build, friendly face, round glasses"} for n in ("Thomas", "Marie")}
    c = Ctx(shots=[{"id": "s1_1", "type": "plan moyen", "framing": "medium shot", "characters": ["Thomas", "Marie"], "action": "phone", "emotion": "peur", "env_key": "rue|nuit", "lines": [{"x": 1}], "dur": 3.3, "camera": "slow push-in", "desc": "d"}],
            characters=list(chars.values()), environments=[{"key": "rue|nuit", "env_type": "ville", "lighting": "night, street lamps"}])
    out = visual.prompt_engineer(c)["s1_1"]
    kf = out["keyframe"]
    assert kf.split(", ", 1)[1].startswith("Thomas") and "Marie" in kf, kf               # style court en premier (la fin est coupée par CLIP), puis les personnages
    assert "smartphone" in kf and "scared" in kf                         # action et émotion présentes
    assert len(kf.split()) <= 52, len(kf.split())                        # tient dans la fenêtre de l'encodeur d'images
    assert out["positive"].index("Setting:") < out["positive"].index("Characters:") and "Motion limits" in out["positive"]   # v18k : prompt de clip calme, limites du mouvement en positif


def test_shot_grammar_establishing_then_single_speaker(client, auth):
    """Plan d'ensemble puis un seul personnage (celui qui parle) à l'image : évite les clones et reproduit le montage de la référence."""
    from tests.test_pipeline import PROMPT, wait
    from app.agents.common import Ctx
    pid = client.post("/api/projects", headers=auth, json={"name": "G", "prompt": PROMPT, "duration": 45, "format": "16:9", "lang": "fr", "quality": "draft"}).json()["id"]
    client.post(f"/api/projects/{pid}/generate", headers=auth); wait(client, auth, pid, {"awaiting"})
    client.post(f"/api/projects/{pid}/action", headers=auth, json={"action": "validate_script"}); assert wait(client, auth, pid, {"done", "awaiting"}, 300)["status"] == "done"
    shots = Ctx(pid).get("shots"); prompts = Ctx(pid).get("prompts")
    assert shots and all(1 <= len(s["characters"]) <= 3 for s in shots)
    solo = [s for s in shots if len(s["characters"]) == 1]; duo = [s for s in shots if len(s["characters"]) > 1]
    assert solo, ("aucun plan sur un seul personnage", [(s["id"], s["characters"], [l["who"] for l in s["lines"]]) for s in shots])
    for s in solo:
        assert s["characters"][0] == s["speaker"] or not s["speaker"]
        assert "Exactly ONE person" in prompts[s["id"]]["positive"] and "one person alone" in prompts[s["id"]]["keyframe"][:60]
    for s in duo: assert "different people" in prompts[s["id"]]["positive"]
    first = {s["scene"]: s for s in shots if s["n"] == 1}
    assert any(len(s["characters"]) > 1 and s["type"] in ("plan d'ensemble", "plan moyen") for s in first.values()), "pas de plan d'ensemble d'ouverture"
    assert "duplicate person" in prompts[shots[0]["id"]]["negative"]
    gest = {prompts[s["id"]]["positive"].split("Action: ")[1].split(". Face")[0] for s in shots if s["lines"]}
    assert gest and not any(re.search(r"hand gestures|expressive|lively|energetic", g) for g in gest), gest      # v18k : plus de gestes larges demandés à Wan (Marc agitait les bras)
