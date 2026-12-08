"""v17 : références uniques, genre + tenue fixe, caméra en positif, Script Doctor sans troncature, lieu unique, contrôles du notebook."""
import pathlib, numpy as np
from PIL import Image
from app.agents import script_rules as SR, visual
from tests.test_wan_notebook import cell
from tests.test_prompts import Ctx

def test_gender_from_name_and_request():
    assert SR.infer_gender("Léa") == "woman" and SR.infer_gender("Marc") == "man"
    assert SR.infer_gender("Zorg", "", "Zorg le robot, elle danse") == "woman"
    assert SR.infer_gender("Xyz") == ""              # inconnu : aucun genre inventé

def test_shorten_never_truncates():
    t = "Bonjour, je suis très content de te voir aujourd'hui. Il fait beau. On va au parc ensemble pour discuter de tout."
    for n in (6, 10, 14, 20):
        out = SR.shorten_text(t, n)
        assert "…" not in out and out[-1] in ".!?" and out in t or out.rstrip(".") in t.replace(",", ",")
    assert SR.shorten_text("Salut !", 5) == "Salut !"

def test_single_location_unified():
    st = {"scenes": [{"id": 1, "location": "banc dans un parc", "env_type": "parc", "time": "jour", "setting_en": "a"}, {"id": 2, "location": "rue", "env_type": "ville", "time": "nuit", "setting_en": "b"}]}
    SR.unify_location(st, "Deux amis discutent sur un banc dans un parc")
    assert len({(s["location"], s["env_type"], s["time"], s["setting_en"]) for s in st["scenes"]}) == 1

def test_character_portrait_single_view_with_gender_and_outfit(monkeypatch):
    captured = {}
    class B:
        name = "t"
        def images(self, ctx, tasks): captured["t"] = tasks; return {t["id"]: pathlib.Path("/tmp/x.png") for t in tasks}
    monkeypatch.setattr(visual, "get_backend", lambda *a, **k: B())
    class C(Ctx):
        def add_asset(self, *a, **k): return type("A", (), {"id": 1})()
        def dir(self, n): return pathlib.Path("/tmp")
    c = C(story={"characters": [{"name": "Léa", "age": 28, "description": ""}, {"name": "Marc", "age": 30, "description": ""}]})
    sheets = visual.character_designer(c)
    pr = captured["t"][0]["prompt"]
    assert "three-quarter" in pr and "plain" in pr and not any(w in pr for w in ("sheet", "front view", "full body"))
    assert sheets[0]["gender"] == "woman" and "woman" in sheets[0]["description_en"] and sheets[0]["outfit_en"] in sheets[0]["description_en"]

def test_prompts_positive_camera_outfit_and_negatives():
    ch = [{"name": n, "gender": g, "outfit_en": "red sweater and blue trousers", "hair": "black hair", "description_en": f"{n}, a 30-year-old {g}, black hair, wearing red sweater and blue trousers"} for n, g in (("Léa", "woman"), ("Marc", "man"))]
    c = Ctx(shots=[{"id": "s1_1", "type": "gros plan", "framing": "", "characters": ["Léa"], "action": "idle", "emotion": "joie", "env_key": "p|jour", "lines": [{"x": 1}], "dur": 3, "camera": "", "desc": "d"}], characters=ch, environments=[{"key": "p|jour", "env_type": "parc", "lighting": ""}])
    o = visual.prompt_engineer(c)["s1_1"]
    assert "same distance from the camera" in o["positive"] and "Outfits never change: Léa: red sweater" in o["positive"]
    assert all(w in o["negative"] for w in ("signature", "watermark", "text"))
    assert "woman" in o["keyframe"] and len(o["keyframe"].split()) <= 52

def test_notebook_rejects_uniform_background_and_copies(tmp_path):
    ns = {"Path": pathlib.Path}; exec(cell("def ref_and_bg_check"), ns)
    flat = Image.new("RGB", (320, 180), (200, 200, 200))
    rng = np.random.default_rng(1); busy = Image.fromarray(rng.integers(0, 255, (180, 320, 3), dtype="uint8"))
    assert any("fond uni" in p for p in ns["ref_and_bg_check"](flat, None))
    assert not any("fond uni" in p for p in ns["ref_and_bg_check"](busy, None))
    ref = tmp_path / "r.png"; busy.save(ref)
    assert any("référence" in p for p in ns["ref_and_bg_check"](busy, ref))
    other = Image.fromarray(np.random.default_rng(2).integers(0, 90, (180, 320, 3), dtype="uint8"))
    assert not any("référence" in p for p in ns["ref_and_bg_check"](other, ref))

def test_notebook_flags_growing_face():
    ns = {"_CASC": [], "NOTES": [], "WARN": []}; exec(cell("def visual_check"), ns)
    rng = np.random.default_rng(0); fr = [rng.integers(0, 255, (72, 128, 3), dtype="uint8") for _ in range(9)]
    fr[0][0, 0, 0] = 10; fr[-1][0, 0, 0] = 200
    ns["_faces"] = lambda a: [40] if a[0, 0, 0] == 10 else [70]
    q = ns["visual_check"](fr, 1, motion=True); assert any("se rapproche" in p for p in q["problems"]), q
    ns["_faces"] = lambda a: [40]
    q = ns["visual_check"](fr, 1, motion=True); assert not any("se rapproche" in p for p in q["problems"])

def test_notebook_ip_scale_lowered():
    src = cell("def run_images"); assert "IP_SCALE = 0.5 " in src and "0.55" not in src and "ip_adapter_masks" in src


P17 = """Léa et Marc, deux amis, discutent assis côte à côte sur un banc en bois dans un parc, en plein jour.

Léa est une jeune femme de 25 ans, cheveux bruns mi-longs, pull jaune et pantalon bleu. Marc est un jeune homme de 27 ans, cheveux noirs courts, pull rouge et pantalon gris.

Scène 1 : Léa annonce à Marc qu'elle a réussi son examen. Elle sourit. Marc l'écoute, assis.
Scène 2 : Marc est surpris puis content, il lève le pouce.
Scène 3 : Léa et Marc rient ensemble, assis sur le banc. Marc applaudit."""

def test_banc_en_bois_is_not_a_forest_and_scene_label_is_not_a_character():
    from app.agents import story as S
    assert [x[1] for x in SR.places_in(P17)] == ["parc"]
    st = S.heuristic_story({"prompt": P17, "name": "t", "duration": 15, "format": "16:9", "style": "3d", "lang": "fr", "quality": "high", "voice": ""})
    assert [c["name"] for c in st["characters"]] == ["Léa", "Marc"] and len(st["scenes"]) == 3
    SR.enforce_script(st, P17); SR.unify_location(st, P17)
    assert {s["env_type"] for s in st["scenes"]} == {"parc"}
    acts = " ".join(a for s in st["scenes"] for a in s.get("actions_en", []))
    assert "running" not in acts and "bruns" not in acts      # « bruns » ne veut pas dire « run »

def test_user_written_look_is_used(monkeypatch):
    assert SR.character_look(P17, "Léa") == {"gender": "woman", "age": 25, "hair": "mid-length brown hair", "top": "yellow sweater", "bottom": "blue trousers"}
    assert SR.character_look(P17, "Marc")["hair"] == "short black hair"
    from tests.test_prompts import Ctx
    import pathlib
    class B:
        name = "t"
        def images(self, ctx, tasks): return {t["id"]: pathlib.Path("/tmp/x.png") for t in tasks}
    import app.agents.visual as V
    monkeypatch.setattr(V, "get_backend", lambda *a, **k: B())
    class C(Ctx):
        def add_asset(self, *a, **k): return type("A", (), {"id": 1})()
        def dir(self, n): return pathlib.Path("/tmp")
    sh = V.character_designer(C(story={"characters": [{"name": "Léa", "age": 25, "look": SR.character_look(P17, "Léa")}, {"name": "Marc", "age": 27, "look": SR.character_look(P17, "Marc")}]}))
    assert "yellow sweater and blue trousers" in sh[0]["description_en"] and "mid-length brown hair" in sh[0]["description_en"] and "red sweater" in sh[1]["description_en"]

def test_two_person_keyframe_has_left_right_positions():
    from tests.test_prompts import Ctx
    ch = [{"name": n, "gender": g, "outfit_en": "red sweater and blue trousers", "hair": "black hair", "description_en": f"{n}, a 30-year-old {g}, black hair, wearing red sweater and blue trousers"} for n, g in (("Léa", "woman"), ("Marc", "man"))]
    c = Ctx(shots=[{"id": "s1_1", "type": "plan moyen", "framing": "", "characters": ["Léa", "Marc"], "action": "idle", "emotion": "joie", "env_key": "p|jour", "lines": [{"x": 1}], "dur": 3, "camera": "", "desc": "d"}], characters=ch, environments=[{"key": "p|jour", "env_type": "parc", "lighting": ""}])
    kf = visual.prompt_engineer(c)["s1_1"]["keyframe"]
    assert kf.index("Léa") < kf.index("on the left") < kf.index("Marc") < kf.index("on the right") and len(kf.split()) <= 50
    assert kf.count("red sweater") == 2 and "blue trousers" in kf      # la tenue de CHAQUE personnage reste dans le prompt court (v17 : elle était coupée dans les plans à deux)
    assert kf.index("in ") < kf.index("single frame")      # décor avant les mots de fin


def test_glass_desk_is_not_drinking_and_conversation_scene_has_an_action():
    from app.agents import story as S
    P = open(__file__).read().split("P18 = '''")[1].split("'''")[0] if False else None
    t = "Sophie et Karim discutent près d'un bureau en verre, dans un bureau.\n\nScène 1 : Sophie montre un document à Karim.\nScène 2 : Karim est sceptique puis il pose une question.\nScène 3 : Karim lui serre la main."
    assert SR.actions_in("un grand bureau en verre") == [] and SR.actions_in("il boit un verre")
    st = S.heuristic_story({"prompt": t, "name": "t", "duration": 15, "format": "16:9", "style": "3d", "lang": "fr", "quality": "high", "voice": ""})
    SR.enforce_script(st, t)
    g = SR.script_gaps(st, t); assert g["actions"] == [] and g["scenes_without_action"] == []


def test_kaggle_self_cancel_is_retried_once(monkeypatch):
    from app.media import kaggle as K
    calls = []
    class Ctx_:
        def log(self, *a, **k): calls.append(a[0])
    b = K.KaggleBackend.__new__(K.KaggleBackend)
    monkeypatch.setattr(K, "kaggle_user", lambda: "u"); monkeypatch.setattr(K, "cleanup_old", lambda *a, **k: None); monkeypatch.setattr(K.shutil, "which", lambda *_: "x"); monkeypatch.setattr(K, "POLL_SECONDS", 0)
    monkeypatch.setattr(K.NOTEBOOK.__class__, "exists", lambda self: True)
    seq = iter([K.Fatal("Le notebook Kaggle a fini avec le statut CANCEL_ACKNOWLEDGED. x"), "ok"])
    def once(*a, **k):
        r = next(seq)
        if isinstance(r, Exception): raise r
        return r
    monkeypatch.setattr(b, "_run_once", once, raising=False)
    assert b._batch(Ctx_(), "clips", [{"id": "a"}]) == "ok" and any("annulé le notebook de lui-même" in c for c in calls)


def test_llm_streams_and_respects_total_budget(client, monkeypatch):
    """Réponse en flux : un LLM lent est abandonné au bout du délai total (et non 600 s), un LLM correct est lu normalement."""
    import json as _j, contextlib, time as _t
    from app import llm
    monkeypatch.setattr(llm, "available", lambda: True); monkeypatch.setattr(llm, "pick_model", lambda s=None: "m"); llm._DOWN_UNTIL = 0.0
    class R:
        def __init__(self, lines, delay=0): self.lines, self.delay = lines, delay
        def raise_for_status(self): pass
        def iter_lines(self):
            for l in self.lines: _t.sleep(self.delay); yield l
    def mk(r):
        @contextlib.contextmanager
        def f(*a, **k): yield r
        return f
    ok = [_j.dumps({"message": {"content": '{"a":'}, "done": False}), _j.dumps({"message": {"content": ' 1}'}, "done": True})]
    monkeypatch.setattr(llm.httpx, "stream", mk(R(ok))); assert llm.ask_json("s", "u", "t") == {"a": 1}
    slow = [_j.dumps({"message": {"content": "x"}, "done": False})] * 50
    monkeypatch.setattr(llm.httpx, "stream", mk(R(slow, 0.02))); t0 = _t.time()
    assert llm.ask_json("s", "u", "t", budget=0.2) is None and _t.time() - t0 < 2 and llm._DOWN_UNTIL > _t.time(); llm._DOWN_UNTIL = 0.0

def test_llm_picks_an_installed_model(monkeypatch):
    from app import llm
    llm._MODEL.update(name=None, at=0.0); monkeypatch.setattr(llm, "_tags", lambda url: ["llama3.2:3b", "qwen2.5:7b"])
    assert llm.pick_model({"ollama_model": "qwen2.5:3b", "ollama_url": "x"}) == "qwen2.5:7b"
    llm._MODEL.update(name=None, at=0.0)


P18 = """Sophie et Karim, deux collègues, discutent debout près d'un grand bureau en verre, dans un bureau lumineux, en plein jour, avec de grandes fenêtres, des plantes vertes et des étagères blanches derrière eux.

Sophie est une femme de 30 ans, cheveux noirs longs, chemise blanche et pantalon gris. Karim est un homme de 35 ans, cheveux bruns courts, pull bleu et pantalon noir.

Scène 1 : Sophie montre un document à Karim et lui explique son idée avec enthousiasme, en gesticulant d'une main. Karim l'écoute, les bras croisés.
Scène 2 : Karim est d'abord sceptique, les sourcils froncés, puis il se met à sourire. Il pose une question à Sophie.
Scène 3 : Sophie répond avec confiance. Karim est convaincu, il lui serre la main et ils se sourient."""

def test_actions_belong_to_the_right_person_and_decor_is_read():
    ca, _ = SR.char_actions(SR.parse_request(P18)["scenes"][0], ["Sophie", "Karim"])
    assert "arms crossed" in ca["Karim"][0] and "document" in ca["Sophie"][0] and not any("crossed" in x for x in ca["Sophie"])
    assert SR.decor_details(P18) == "glass desk, large windows, green plants, white shelves"

def test_dialogues_follow_the_script_without_llm(monkeypatch):
    from app.agents import story as S
    monkeypatch.setattr(S.llm, "ask_json", lambda *a, **k: None)
    st = S.heuristic_story({"prompt": P18, "name": "pop", "duration": 20, "format": "16:9", "style": "3d", "lang": "fr", "quality": "high", "voice": ""})
    allt = [d["text"] for s in st["scenes"] for d in s["dialogues"]]
    assert "Narrateur" not in {d["who"] for s in st["scenes"] for d in s["dialogues"]} and len(allt) == len(set(allt))
    assert not any(t.startswith(("Sophie ", "Karim ")) for t in allt) and "Allons-y" not in " ".join(allt)      # ni consigne de scène recopiée, ni phrase de marche hors sujet
    assert "document" in st["scenes"][0]["dialogues"][0]["text"] or "montrer" in st["scenes"][0]["dialogues"][0]["text"]

def test_llm_dialogues_are_checked_line_by_line(monkeypatch):
    from app.agents import story as S
    p = {"prompt": P18, "name": "pop", "duration": 20, "format": "16:9", "style": "3d", "lang": "fr", "quality": "high", "voice": ""}; st = S.heuristic_story(p)
    monkeypatch.setattr(S.llm, "ask_json", lambda *a, **k: {"scenes": [{"id": 1, "dialogues": [{"who": "Sophie", "text": "Sophie répond avec confiance !", "emotion": "joie"}, {"who": "Karim", "text": "Intéressant, continue, je t'écoute.", "emotion": "neutre"}]}]})
    assert S.write_dialogues(st, p) == 1
    d = st["scenes"][0]["dialogues"]; assert d[0]["who"] == "Sophie" and d[0]["text"].startswith("Regarde") and d[1]["text"].startswith("Intéressant")

def test_notebook_outfit_check_detects_wrong_colour():
    import numpy as np
    ns = {"_CASC": []}; exec(cell("def _face_boxes"), ns)
    blue = np.zeros((120, 160, 3), "uint8"); blue[...] = (30, 60, 200); red = blue.copy(); red[...] = (200, 40, 40)
    from PIL import Image
    ns["_face_boxes"] = lambda a: [(60, 10, 30, 30)]
    assert ns["outfit_check"](Image.fromarray(blue), ["blue"]) == []
    assert ns["outfit_check"](Image.fromarray(red), ["blue"])


def test_scene_instruction_is_not_spoken_or_subtitled():
    st = {"characters": [{"name": "Sophie"}, {"name": "Karim"}], "scenes": [{"id": 1, "title": "t", "summary": "s", "dialogues": [{"who": "Sophie", "text": "Sophie répond avec confiance !"}, {"who": "Sophie", "text": "Sophie, tu as raison."}, {"who": "Karim", "text": "Je t'écoute."}]}]}
    SR.clean_dialogues(st); assert [d["text"] for d in st["scenes"][0]["dialogues"]] == ["Sophie, tu as raison.", "Je t'écoute."]


def test_fades_only_between_scenes():
    src = open("app/agents/media_agents.py").read()
    assert "last_of_scene" in src and "first_of_scene" in src and 'fade=t=in:st=0:d={0.5 if soft else 0.25},fade=t=out' not in src


def test_notebook_dual_gpu_split_merge_and_refill(tmp_path):
    """T4 x2 : moitié des plans sur le 2e GPU, fusion des résultats, et ce que le 2e GPU n'a pas produit est refait sur le principal."""
    import json, zipfile, types, pathlib
    src = cell("def launch_worker").replace("/kaggle/working", str(tmp_path))
    OUT = tmp_path / "out"; OUT.mkdir(); WORK = tmp_path / "tmp"; WORK.mkdir(); TOOLS = tmp_path / "tools"; TOOLS.mkdir()
    items = [{"id": f"s{i}", "dur": d} for i, d in enumerate((5, 4, 3, 3, 2, 2))]
    calls = []
    def run_clips():
        calls.append([i["id"] for i in JOB["items"]])
        for i in JOB["items"]: (OUT / f"{i['id']}.mp4").write_bytes(b"x")
    class P:
        def __init__(self, cmd, env=None, stdin=None, stdout=None, stderr=None):
            jb = json.load(open(env["AIAS_JOB"])); w = tmp_path / "out_w1"; w.mkdir()
            for i in jb["items"][:-1]: (w / f"{i['id']}.mp4").write_bytes(b"y")      # le dernier élément du 2e GPU n'est jamais produit (panne simulée)
            (w / "manifest.json").write_text(json.dumps({"warnings": ["w2"], "notes": [], "degraded": [], "flagged": ["fx"]}))
            self.b_ids = [i["id"] for i in jb["items"]]
        def wait(self, timeout=None): return 0
        def poll(self): return 0
        def kill(self): pass
    JOB = {"kind": "clips", "items": items, "max_minutes": 120}
    ns = {"WORKER": "", "JOB": JOB, "OPTS": {}, "BASE": tmp_path, "OUT": OUT, "WORK": WORK, "TOOLS": TOOLS, "FLAGGED": [], "REVIEW": [], "WARN": [], "NOTES": [], "DEGRADED": [], "sys": __import__("sys"), "os": __import__("os"), "json": json, "shutil": __import__("shutil"), "zipfile": zipfile, "traceback": __import__("traceback"), "Path": pathlib.Path,
          "torch": types.SimpleNamespace(cuda=types.SimpleNamespace(is_available=lambda: True, device_count=lambda: 2)), "time": __import__("time"), "threading": __import__("threading"), "subprocess": types.SimpleNamespace(Popen=P, STDOUT=-2, DEVNULL=-3),
          "get_ipython": lambda: types.SimpleNamespace(user_ns={"_ih": ["", "cell1", "cell2"]}), "run_clips": run_clips, "run_images": None, "run_tts": None, "run_selftest": None}
    exec(cell("def launch_worker").replace("/kaggle/working", str(tmp_path)), ns)
    assert len(calls) == 2 and len(calls[0]) == 3 and len(calls[1]) == 1      # 3 plans sur le GPU principal, 1 refait après la panne du 2e GPU
    z = zipfile.ZipFile(tmp_path / "results.zip"); names = {n.rsplit(".", 1)[0] for n in z.namelist()}
    assert {i["id"] for i in items} <= names
    man = json.loads(z.read("manifest.json")); assert "w2" in man["warnings"] and "fx" in man["flagged"] and any("2e GPU incomplet" in n for n in man["notes"])


def test_dual_gpu_setting_in_job_and_estimate(client):
    from app.media import kaggle as K
    from app import settings_store
    assert settings_store.get_all()["kaggle_dual_gpu"] == "0"      # v18e : désactivé par défaut (plus lent sur le compte de l utilisateur)
    assert K.autofix("Killed\n", {}) == {"single_gpu": True}


def test_dual_gpu_real_subprocess_hang_is_killed_and_refilled(tmp_path):
    """Test de bout en bout avec un vrai 2e processus : s'il se bloque, il est tué et ses éléments sont refaits sur le GPU principal."""
    import json, subprocess, sys, textwrap, time, zipfile
    final = cell("def launch_worker").replace("/kaggle/working", str(tmp_path))
    (tmp_path / "torch").mkdir()
    (tmp_path / "torch" / "__init__.py").write_text("class _C:\n    is_available=staticmethod(lambda: True); device_count=staticmethod(lambda: 2)\n    empty_cache=staticmethod(lambda: None)\ncuda=_C()\n")
    prelude = textwrap.dedent(f"""
        import os, json, sys, time, subprocess, zipfile, shutil, traceback, threading
        from pathlib import Path
        WORKER = os.environ.get('AIAS_WORKER', '')
        import torch
        T = Path({str(tmp_path)!r})
        if WORKER: JOB = json.load(open(os.environ['AIAS_JOB'])); OUT = T / 'out_w1'; WORK = T / 'tmp_w1'
        else: JOB = {{'kind': 'images', 'max_minutes': 1, 'items': [{{'id': 'a', 'dur': 1}}, {{'id': 'b', 'dur': 1}}]}}; OUT = T / 'out'; WORK = T / 'tmp'
        OUT.mkdir(exist_ok=True); WORK.mkdir(exist_ok=True); BASE = T; TOOLS = T / 'tools'; TOOLS.mkdir(exist_ok=True); OPTS = {{}}; WARN = []; NOTES = []; DEGRADED = []; FLAGGED = []; REVIEW = []
        def run_images():
            if WORKER: print('GPU1 demarre', flush=True); time.sleep(10_000)      # blocage simulé du 2e GPU
            for it in JOB['items']: (OUT / (it['id'] + '.png')).write_bytes(b'x'); print('image', it['id'], flush=True)
        run_clips = run_tts = run_selftest = None
    """)
    class _I:
        pass
    main = prelude + "\n_IH = ['', " + repr(prelude) + ", " + repr(final) + "]\nclass _G:\n    user_ns = {'_ih': _IH}\nget_ipython = lambda: _G\n" + final
    (tmp_path / "main.py").write_text(main, encoding="utf-8")
    t0 = time.time()
    r = subprocess.run([sys.executable, str(tmp_path / "main.py")], cwd=tmp_path, env={**__import__("os").environ, "PYTHONPATH": str(tmp_path)}, capture_output=True, text=True, timeout=170)
    assert r.returncode == 0, r.stdout[-800:] + r.stderr[-800:]
    assert "GPU1 demarre" in r.stdout or "[GPU1]" in r.stdout            # journal du 2e GPU recopié en direct
    assert "2e GPU arrêté" in r.stdout and "refaits sur le GPU principal" in r.stdout
    z = zipfile.ZipFile(tmp_path / "results.zip"); assert {"a.png", "b.png"} <= set(z.namelist())
    assert time.time() - t0 < 150


def test_application_always_runs_on_a_single_gpu(client):
    from app.media import kaggle as K
    from app import settings_store
    settings_store.put({"kaggle_dual_gpu": "1"})          # même si l'ancien réglage est à « 1 » : ignoré
    try:
        assert K.DUAL_GPU is False
        src = pathlib.Path(K.__file__).read_text(encoding="utf-8")
        assert 'str(s.get("kaggle_dual_gpu"' not in src
    finally:
        settings_store.put({"kaggle_dual_gpu": "0"})
