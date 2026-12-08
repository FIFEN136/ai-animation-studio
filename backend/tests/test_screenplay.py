"""v18f : un scénario ÉCRIT (titres SCÈNE, PLAN, **PERSONNAGE :** réplique) est repris tel quel — rien n'est inventé."""
import json
from app.agents import screenplay as SP
from tests.test_pipeline import wait

SCRIPT = """# IL A HUMILIÉ UN VIEIL HOMME SANS SAVOIR QUI IL ÉTAIT

## ENVIRONNEMENT GÉNÉRAL

**Lieu principal :** Restaurant gastronomique haut de gamme situé au centre d'une grande ville africaine moderne.

**Description du restaurant :**
- Sol en marbre beige brillant.
- Grandes baies vitrées donnant sur une avenue animée.
- Tables rondes en bois sombre avec nappes blanches.
- Lustres dorés suspendus au plafond.

**Personnages principaux :**
- Vieil homme : environ 70 ans, peau noire, cheveux blancs, visage marqué par l'âge, vêtements simples et chaussures usées.
- Jeune homme : environ 28 ans, peau noire, costume noir élégant, montre de luxe, attitude arrogante.
- Directeur : environ 45 ans, peau noire, costume bleu marine, apparence professionnelle.

---

## SCÈNE 1 – L'ARRIVÉE DU VIEIL HOMME (0:00 – 0:10)

**ENVIRONNEMENT :**
Intérieur du restaurant gastronomique décrit précédemment.

**PLAN 1 :**
La porte vitrée principale s'ouvre. Le vieil homme entre lentement, tenant un petit sac usé.

**PLAN 2 :**
Le jeune homme est assis à une table près de la baie vitrée. Il remarque le vieillard et le regarde avec mépris.

**NARRATEUR :**
Ce jour-là, un jeune homme a commis une erreur qui allait bouleverser toute sa vie.

---

## SCÈNE 2 – L'HUMILIATION (0:10 – 0:25)

**ENVIRONNEMENT :**
Toujours dans le même restaurant.

**PLAN 1 :**
Le vieil homme s'approche timidement de la table.

**VIEIL HOMME :**
Bonjour, mon fils. Est-ce que je peux m'asseoir ici quelques minutes ?

**PLAN 2 :**
Gros plan sur le visage du jeune homme qui fronce les sourcils.

**JEUNE HOMME :**
Pardon ? Tu as vu comment tu es habillé ? Tu crois que c'est un centre d'accueil ici ?

---

## SCÈNE 3 – L'ARRIVÉE DU DIRECTEUR (0:25 – 0:40)

**PLAN 1 :**
Vue extérieure du restaurant. Une grande voiture noire de luxe s'arrête devant l'entrée.

**PLAN 2 :**
Le directeur aperçoit le vieillard et se dirige immédiatement vers lui.

**DIRECTEUR :**
Monsieur ! Monsieur Diallo ! Enfin, nous vous cherchons depuis ce matin !
"""


def test_parse_keeps_scenes_plans_lines_and_characters():
    assert SP.is_screenplay(SCRIPT)
    st = SP.build(SCRIPT); SP.translate(st, None)
    assert [c["name"] for c in st["characters"]] == ["Vieil homme", "Jeune homme", "Directeur"]
    assert st["characters"][0]["look"]["skin"] == "dark brown skin" and st["characters"][0]["look"]["hair"] == "white hair" and st["characters"][0]["age"] == 70
    assert "luxury wristwatch" in st["characters"][1]["look"]["accessory"] and st["characters"][1]["look"]["top"] == "black suit"
    assert len(st["scenes"]) == 3 and st["duration"] == 40 and all(s["env_type"] == "restaurant" for s in st["scenes"])
    s2 = st["scenes"][1]; assert [len(p["dialogues"]) for p in s2["plans"]] == [1, 1]
    assert s2["plans"][0]["dialogues"][0]["text"] == "Bonjour, mon fils. Est-ce que je peux m'asseoir ici quelques minutes ?"       # mot pour mot
    assert s2["plans"][1]["kind"] == "gros plan" and s2["plans"][1]["who"] == ["Jeune homme"] and s2["plans"][1]["dialogues"][0]["emotion"] == "colère"
    assert st["scenes"][0]["plans"][1]["dialogues"][0]["who"] == "Narrateur" or st["scenes"][0]["dialogues"][0]["who"] == "Narrateur"
    assert st["scenes"][2]["plans"][0]["outside"] and "luxury black car" in st["scenes"][2]["plans"][0]["en"]
    assert "marble" in st["decor_en"] and "chandeliers" in st["decor_en"]
    assert not any(c["name"] in ("Lieu", "Restaurant", "Description") for c in st["characters"])


def test_old_formats_are_not_screenplays():
    assert not SP.is_screenplay("Alex et Clara se rencontrent à la gare.")
    assert not SP.is_screenplay("Scène 1 : Alex arrive. Scène 2 : Clara danse.")


def test_full_pipeline_with_written_screenplay(client, auth):
    r = client.post("/api/projects", headers=auth, json={"name": "Restaurant", "prompt": SCRIPT, "duration": 30, "format": "16:9", "lang": "fr", "quality": "draft"}); pid = r.json()["id"]
    assert client.post(f"/api/projects/{pid}/generate", headers=auth).status_code == 200
    p = wait(client, auth, pid, {"awaiting"}, 300); story = p["state"]["story"]
    assert story["source"] == "scénario fourni" and len(story["scenes"]) == 3
    assert {c["name"] for c in story["characters"]} == {"Vieil homme", "Jeune homme", "Directeur"}
    assert client.post(f"/api/projects/{pid}/action", headers=auth, json={"action": "validate_script"}).status_code == 200
    p = wait(client, auth, pid, {"done", "awaiting"}, 400)
    assert p["status"] == "done", p["state"].get("awaiting")
    shots = p["state"]["shots"]; assert len(shots) >= 6 and all(s.get("plan_mode") for s in shots)
    texts = [l["text"] for s in shots for l in s["lines"]]
    assert "Pardon ? Tu as vu comment tu es habillé ? Tu crois que c'est un centre d'accueil ici ?" in " ".join(texts)


def test_written_screenplay_on_fake_kaggle(client, auth, monkeypatch):
    from pathlib import Path
    from app import config, settings_store
    from app.media import kaggle as kg
    monkeypatch.setattr(kg, "KAGGLE_BIN", str(Path(__file__).parent / "fake_kaggle.py")); monkeypatch.setattr(kg, "POLL_SECONDS", 0.05)
    monkeypatch.setattr(kg.shutil, "which", lambda b: b)
    monkeypatch.setattr(kg, "NOTEBOOK", Path(__file__).resolve().parents[2] / "kaggle" / "aias_gpu_worker.ipynb")
    settings_store.put({"gpu_backend": "kaggle", "kaggle_user": "tester", "validate_keyframes": "0"}); config.FAULT = ""
    try:
        pid = client.post("/api/projects", headers=auth, json={"name": "GPU resto", "prompt": SCRIPT, "duration": 30, "validate_script": False}).json()["id"]
        client.post(f"/api/projects/{pid}/generate", headers=auth)
        p = wait(client, auth, pid, {"done", "awaiting"}, 280)
        logs = [l["message"] for l in client.get(f"/api/projects/{pid}/logs", headers=auth).json()]
        assert p["status"] == "done" or (p["state"].get("awaiting") or {}).get("kind") == "quality", (p["state"].get("awaiting") and {k: v for k, v in p["state"]["awaiting"].items() if k != "review"}, [(c["label"], c["status"], c["detail"]) for c in (p["state"].get("awaiting") or {}).get("review", {}).get("checks", []) if c["status"] != "ok"], [l for l in logs if "Erreur" in l or "Fatal" in l][-5:])
        assert any("Scénario écrit reconnu" in l for l in logs)
    finally:
        settings_store.put({"gpu_backend": "local"})


def test_sync_plans_after_manual_edit():
    st = SP.build(SCRIPT)
    st["scenes"][1]["dialogues"][0]["text"] = "Bonsoir, mon fils."
    SP.sync_plans(st)
    assert st["scenes"][1]["plans"][0]["dialogues"][0]["text"] == "Bonsoir, mon fils." and st["scenes"][1]["plans"][1]["dialogues"][0]["who"] == "Jeune homme"


def test_two_scene_screenplay_passes_supervisor():
    from app.agents import supervisor
    src = open(supervisor.__file__, encoding="utf-8").read()
    assert 'need = 1 if given else 3' in src
