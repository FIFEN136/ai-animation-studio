import re
from tests.test_pipeline import wait


def test_each_agent_does_its_job_on_the_station_scenario(client, auth):
    """Audit de bout en bout : chaque agent produit ce qu'on attend de lui (lieux, actions, caméra fixe, durée, voix, continuité, base nettoyée)."""
    from app.agents.common import Ctx
    pr = "Thomas et Léa se rencontrent à la gare. Thomas arrive avec une valise et Léa l'attend sur le quai. Ils se serrent la main en riant. Ensuite ils marchent vers le café de la gare, s'assoient et mangent un croissant, Léa raconte une blague et Thomas rit aux éclats."
    pid = client.post("/api/projects", headers=auth, json={"name": "A", "prompt": pr, "duration": 20, "format": "16:9", "lang": "fr", "quality": "draft", "style": "3d"}).json()["id"]
    client.post(f"/api/projects/{pid}/generate", headers=auth); wait(client, auth, pid, {"awaiting"})
    client.post(f"/api/projects/{pid}/action", headers=auth, json={"action": "validate_script"}); p = wait(client, auth, pid, {"done", "awaiting"}, 300); assert p["status"] == "done"
    c = Ctx(pid); st = c.get("story")
    assert [s["env_type"] for s in st["scenes"]][0] == "gare" and any(s["env_type"] == "café" for s in st["scenes"])          # Story Writer / Script Doctor : lieux de la demande
    assert {x["name"] for x in c.get("characters")} == {"Thomas", "Léa"}                                                    # noms propres repris
    texts = [d["text"] for s in st["scenes"] for d in s["dialogues"]]; assert len(texts) == len(set(texts))                # aucune réplique répétée
    assert all("caméra fixe" in v["camera"] for v in c.get("direction").values())                                          # Director : caméra stable
    shots = c.get("shots"); acts = " ".join(s.get("action_en") or "" for s in shots)
    for kw in ("shaking hands", "eating", "laughing"): assert acts.count(kw) == 1, (kw, acts)                              # Storyboard : chaque action de la demande jouée une fois
    prm = c.get("prompts")
    for s in shots:
        pp = prm[s["id"]]; assert "same distance from the camera" in pp["positive"] and "missing hand" in pp["negative"] and re.search(r"exactly \d people|one person alone", pp["keyframe"])    # Prompt Engineer
    vl = c.get("voice_lines"); assert len(vl) == sum(len(s["lines"]) for s in shots) and all(l["dur"] > .2 for l in vl)     # Voice Actor
    assert c.get("edit")["duration"] <= 20 * 1.25, ([(s["id"], s["dur"], len(s["lines"])) for s in shots], [(l["shot"], l["dur"]) for l in vl], c.get("doctor")["fixes"])                                                                           # durée demandée à ±25 % (narration retirée si trop longue)
    assert c.get("continuity")["critical"] == []                                                                            # Scene Continuity Supervisor
    assert [a["kind"] for a in client.get(f"/api/projects/{pid}/assets", headers=auth).json()] == ["final"]                # base : seulement la vidéo finale
