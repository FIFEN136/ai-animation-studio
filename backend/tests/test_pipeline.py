import json, time, os, subprocess
import pytest

PROMPT = "Marie rentre chez elle sous la pluie. Elle trouve son chat Pixel malade. Elle appelle le vétérinaire Paul. Pixel guérit et ils dansent dans le salon."

def wait(client, auth, pid, statuses, timeout=240):
    t0 = time.time(); last = None
    while time.time() - t0 < timeout:
        p = client.get(f"/api/projects/{pid}", headers=auth).json(); last = p
        if p["status"] in statuses: return p
        if p["status"] == "error": pytest.fail("projet en erreur : " + p["error"])
        time.sleep(.5)
    pytest.fail(f"timeout, dernier statut {last['status']} / étape {last['stage']}")

def test_auth(client):
    assert client.get("/api/projects").status_code == 401
    assert client.post("/api/auth/login", json={"email": "no@x.com", "password": "bad"}).status_code == 401
    r = client.post("/api/auth/register", json={"email": "bad", "password": "secret1"}); assert r.status_code in (409, 422)

def test_health(client):
    j = client.get("/api/health").json(); assert j["ok"] and j["ffmpeg"]

def test_full_pipeline_with_retry(client, auth):
    os.environ["AIAS_FAULT"] = "video:1"
    from app import config; config.FAULT = "video:1"
    r = client.post("/api/projects", headers=auth, json={"name": "Chat Pixel", "prompt": PROMPT, "duration": 20, "format": "16:9", "lang": "fr", "quality": "draft"}); assert r.status_code == 200, r.text
    pid = r.json()["id"]
    assert client.post(f"/api/projects/{pid}/generate", headers=auth).status_code == 200
    p = wait(client, auth, pid, {"awaiting"})
    assert p["state"]["awaiting"]["kind"] == "script"
    story = p["state"]["story"]
    names = {c["name"] for c in story["characters"]}; assert {"Marie", "Pixel", "Paul"} <= names, names     # l'histoire suit la demande
    assert "robot" not in json.dumps(story).lower()
    # pas d'action concurrente
    assert client.post(f"/api/projects/{pid}/action", headers=auth, json={"action": "validate_script"}).status_code == 200
    p = wait(client, auth, pid, {"done", "awaiting"}, 300)
    assert p["status"] == "done", p["state"].get("awaiting")
    agents = {a["agent"]: a for a in client.get(f"/api/projects/{pid}/agents", headers=auth).json()}
    assert len(agents) == 12
    assert agents["video_generator"]["attempts"] == 2, agents["video_generator"]       # 1er essai refusé (plan noir), 2e validé
    assert all(a["status"] == "done" for a in agents.values()), {k: v["status"] for k, v in agents.items()}
    logs = client.get(f"/api/projects/{pid}/logs", headers=auth).json()
    assert any("CORRECTION DEMANDÉE" in l["message"] for l in logs)
    # MP4 final valide
    d = client.get(f"/api/projects/{pid}/download", headers=auth); assert d.status_code == 200 and d.headers["content-type"] == "video/mp4" and len(d.content) > 50_000
    open("/tmp/final_test.mp4", "wb").write(d.content)
    pr = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", "/tmp/final_test.mp4"], capture_output=True, text=True).stdout)
    kinds = {s["codec_type"] for s in pr["streams"]}; assert kinds == {"video", "audio"}; assert 15 < float(pr["format"]["duration"]) < 45
    assets = client.get(f"/api/projects/{pid}/assets", headers=auth).json(); kinds = {a["kind"] for a in assets}
    assert kinds == {"final"}, kinds       # demande utilisateur : seule la vidéo finale est conservée dans la base
    assert len(client.get("/api/assets?kind=final", headers=auth).json()) >= 1
    st = client.get("/api/stats", headers=auth).json(); assert st["done"] >= 1
    # réordonnancement + remontage
    shots = p["state"]["shots"] if "shots" in p["state"] else client.get(f"/api/projects/{pid}", headers=auth).json()["state"]["shots"]
    order = [s["id"] for s in shots][::-1]
    assert client.put(f"/api/projects/{pid}/order", headers=auth, json={"order": order}).status_code == 200
    p = wait(client, auth, pid, {"done"}, 200); tl = p["state"]["edit"]["timeline"]; assert [t["shot"] for t in tl] == order
    os.environ["AIAS_FAULT"] = ""; config.FAULT = ""

def test_human_validation_after_three_failures(client, auth):
    from app import config; config.FAULT = "video:9"
    pid = client.post("/api/projects", headers=auth, json={"name": "Échec", "prompt": PROMPT, "duration": 15, "validate_script": False}).json()["id"]
    client.post(f"/api/projects/{pid}/generate", headers=auth)
    p = wait(client, auth, pid, {"awaiting"}, 300)
    aw = p["state"]["awaiting"]; assert aw["kind"] == "quality" and aw["stage"] == "video_generator" and aw["attempts"] == 3
    a = {x["agent"]: x for x in client.get(f"/api/projects/{pid}/agents", headers=auth).json()}; assert a["video_generator"]["attempts"] == 3 and a["video_generator"]["status"] == "review"
    config.FAULT = ""
    assert client.post(f"/api/projects/{pid}/action", headers=auth, json={"action": "retry", "feedback": "plans noirs, regénérer"}).status_code == 200
    p = wait(client, auth, pid, {"done"}, 300); assert p["score"] >= 70

def test_edit_and_errors(client, auth):
    pid = client.post("/api/projects", headers=auth, json={"name": "x", "prompt": "Une courte histoire de test avec Zoé."}).json()["id"]
    assert client.get("/api/projects/zzz", headers=auth).status_code == 404
    assert client.post(f"/api/projects/{pid}/action", headers=auth, json={"action": "nope"}).status_code == 422
    r = client.post("/api/projects", headers=auth, json={"name": "", "prompt": "court"}); assert r.status_code == 422 and "error" in r.json()
    assert client.post("/api/client-log", json={"message": "boom", "stack": "at x"}).status_code == 200
