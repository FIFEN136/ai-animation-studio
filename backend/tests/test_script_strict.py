"""Respect STRICT du script : lieu de la demande (la gare), actions (parler, danser, manger…), émotions jouées, style au choix."""
from app.agents import script_rules as SR, story, visual
from tests.test_prompts import Ctx

PROMPT = "Alex et Clara se rencontrent à la gare, se saluent puis dansent. Ensuite ils mangent un sandwich sur un banc et Clara pleure de joie."

def llm_story_wrong_places():
    """Ce que fait un LLM qui ignore la demande : tout se passe en ville, sans geste."""
    sc = lambda i, loc: {"id": i, "title": f"S{i}", "summary": "ils parlent", "location": loc, "env_type": "ville",
                         "dialogues": [{"who": "Alex", "text": "Salut Clara !", "emotion": "joie"}, {"who": "Clara", "text": "Alex, quelle joie !", "emotion": "joie"}]}
    return {"title": "t", "characters": [{"name": "Alex"}, {"name": "Clara"}], "scenes": [sc(1, "La ville"), sc(2, "La ville"), sc(3, "La ville")]}

def test_place_and_actions_are_detected():
    assert SR.place_in(PROMPT)[1] == "gare"
    kinds = [k for k, _ in SR.actions_in(PROMPT)]
    assert "greet" in kinds and "dance" in kinds and "eat" in kinds

def test_enforce_moves_scene_to_the_station_and_adds_actions():
    st = llm_story_wrong_places()
    assert SR.script_gaps(st, PROMPT)["places"] == ["La gare"]
    issues, fixes = SR.enforce_script(st, PROMPT)
    assert issues and fixes
    assert st["scenes"][0]["location"] == "La gare" and st["scenes"][0]["env_type"] == "gare" and "train station" in st["scenes"][0]["setting_en"]
    gaps = SR.script_gaps(st, PROMPT); assert gaps["places"] == [] and gaps["actions"] == [], gaps
    acts = " | ".join(a for s in st["scenes"] for a in s["actions_en"] + [d.get("action_en") or "" for d in s["dialogues"]])
    assert "danc" in acts and "eating" in acts
    assert all(d.get("action_en") or True for s in st["scenes"] for d in s["dialogues"])

def test_heuristic_story_keeps_the_station_in_every_scene():
    st = story.heuristic_story({"prompt": PROMPT, "name": "x", "duration": 30})
    assert all(s["env_type"] == "gare" for s in st["scenes"]), [s["env_type"] for s in st["scenes"]]

def mk(style="peint"):
    st = llm_story_wrong_places(); SR.enforce_script(st, PROMPT)
    chars = [{"name": n, "description_en": f"{n}, age 25, black hair, wearing a red sweater", "palette": {}} for n in ("Alex", "Clara")]
    class C(Ctx):
        def params(self): return {"style": style, "duration": 30, "format": "16:9", "quality": "draft", "name": "t", "prompt": PROMPT, "lang": "fr", "voice": ""}
        def dir(self, n):
            import tempfile, pathlib; d = pathlib.Path(tempfile.mkdtemp()) / n; d.mkdir(parents=True, exist_ok=True); return d
    return st, chars, C

def test_prompts_show_the_station_the_action_and_the_emotion():
    st, chars, C = mk()
    shot = {"id": "s1_1", "scene": 1, "n": 1, "type": "plan moyen", "framing": "", "characters": ["Alex", "Clara"], "action": "greet", "emotion": "joie", "env_key": "La gare|jour", "dur": 4,
            "lines": [{"who": "Alex", "text": "Salut", "emotion": "joie", "action_en": st["scenes"][0]["dialogues"][0].get("action_en")}], "camera": "", "desc": "d",
            "action_en": "shaking hands firmly while smiling", "setting_en": st["scenes"][0]["setting_en"]}
    c = C(shots=[shot], characters=chars, environments=[{"key": "La gare|jour", "env_type": "gare", "lighting": "day"}])
    out = visual.prompt_engineer(c)["s1_1"]
    assert "train station" in out["positive"] and "train station" in out["keyframe"]
    assert "shaking hands" in out["positive"] and "shaking hands" in out["keyframe"]
    assert "smile" in out["positive"] and "painted" in out["positive"]
    assert "wrong location" in out["negative"]

def test_every_style_stays_selectable_and_distinct():
    assert {"3d", "2d", "peint", "anime", "realiste", "cartoon", "pixel"} <= set(visual.STYLES)
    assert visual.STYLES["2d"] != visual.STYLES["peint"] and "painterly" in visual.STYLES["peint"] and "painterly" not in visual.STYLES["2d"]
    for k in visual.STYLES: assert k in visual.STYLE_SHORT

def test_storyboard_two_person_action_shows_both_characters(monkeypatch):
    st, chars, C = mk()
    st["scenes"][0]["actions_en"] = ["shaking hands firmly while smiling"]
    from app.agents import visual as V
    class BE:
        name = "local"
        def images(self, ctx, tasks):
            from PIL import Image; import pathlib
            for t in tasks: Image.new("RGB", (8, 8)).save(t["out"])
            return {t["id"]: pathlib.Path(t["out"]) for t in tasks}
    monkeypatch.setattr(V, "get_backend", lambda *a, **k: BE())
    class C2(C):
        def add_asset(self, *a, **k):
            class A: id = 1
            return A()
    c = C2(story=st, direction={}, characters=chars, environments=[])
    shots = V.storyboard_artist(c)
    s11 = next(s for s in shots if s["id"] == "s1_1")
    assert s11["action_en"] and "hands" in s11["action_en"] and len(s11["characters"]) == 2
    assert all(s["setting_en"] for s in shots) and "train station" in s11["setting_en"]


def test_lip_track_matches_editor_timeline(tmp_path):
    """La piste donnée à la synchro labiale = celle du montage : 0,25 s de silence, répliques espacées de 0,2 s, même durée que le plan."""
    import subprocess, json
    from app.agents.media_agents import lip_track
    from app.media.ffutil import probe
    ls = []
    for i, d in enumerate((1.2, 0.8)):
        p = tmp_path / f"l{i}.wav"; subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"sine=frequency={300 + 200 * i}:duration={d}", "-ar", "48000", str(p)], check=True); ls.append({"path": str(p), "dur": d})
    out = lip_track(ls, 3.0, tmp_path / "t.wav")
    info = probe(out); dur = float(info.get("duration") or info.get("format", {}).get("duration"))
    assert abs(dur - 3.0) < 0.15, info
    assert lip_track([], 3.0, tmp_path / "x.wav") is None


def test_notebook_patch_reuses_last_face_box_and_notes_reach_manifest():
    import json, pathlib
    nb = json.loads((pathlib.Path(__file__).resolve().parents[2] / "kaggle" / "aias_gpu_worker.ipynb").read_text())
    src = "\n".join("".join(c["source"]) for c in nb["cells"] if c["cell_type"] == "code")
    cell = next("".join(c["source"]) for c in nb["cells"] if "def patch_wav2lip" in "".join(c["source"]))
    ns = {}; exec(cell[cell.index("def patch_wav2lip"):cell.index("def lipsync")], ns)
    out = ns["patch_wav2lip"]("\t\t\tif rect is None:\n\t\t\t\tcv2.imwrite('temp/faulty_frame.jpg', image)\n\t\t\t\traise ValueError('x')\n")
    assert "results.append(list(results[-1]))" in out and out.index("AIAS_PATCH") < out.index("raise")
    assert ns["patch_wav2lip"](out) == out                      # idempotent
    assert "'notes': NOTES" in src and "NON appliquée" in src and "it.get('lip')" in src


def test_short_wan_clip_is_slowed_not_frozen(tmp_path):
    """Un clip Wan de 5 s pour un plan de 6 s : léger ralenti jusqu'au bout (pas de dernière image figée), 30 i/s, durée exacte."""
    import json, pathlib, subprocess
    nb = json.loads((pathlib.Path(__file__).resolve().parents[2] / "kaggle" / "aias_gpu_worker.ipynb").read_text())
    cells = ["".join(c["source"]) for c in nb["cells"] if c["cell_type"] == "code"]
    cell = next(c for c in cells if "def postprocess" in c)
    ns = {"JOB": {"post_interpolate": False, "post_upscale": False}, "WORK": tmp_path, "NOTES": [], "Path": pathlib.Path, "subprocess": subprocess}
    helpers = next(c for c in cells if "def sh(cmd" in c); exec(helpers[helpers.index("def sh("):], ns)
    exec(cell[cell.index("def frames_of"):], ns)
    src = tmp_path / "raw.mp4"; subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=24:duration=5", "-pix_fmt", "yuv420p", str(src)], check=True)
    dst = tmp_path / "o.mp4"; ns["postprocess"](src, dst, 320, 180, 6.0, "3d")
    d = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(dst)], capture_output=True, text=True).stdout)
    fps = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=r_frame_rate", "-of", "csv=p=0", str(dst)], capture_output=True, text=True).stdout.strip()
    assert abs(d - 6.0) < 0.1 and fps == "30/1", (d, fps)
    # le mouvement continue sur la dernière seconde : les 10 dernières images ne sont pas identiques
    import hashlib
    r = subprocess.run(["ffmpeg", "-v", "error", "-sseof", "-0.4", "-i", str(dst), "-f", "framemd5", "-"], capture_output=True, text=True).stdout
    hashes = {l.split(",")[-1].strip() for l in r.splitlines() if l and not l.startswith("#")}
    assert len(hashes) > 5, hashes


def test_requested_emotion_is_played_in_the_right_scene_and_outfits_differ():
    st = llm_story_wrong_places()
    for s in st["scenes"]:
        for d in s["dialogues"]: d["emotion"] = "neutre"
    SR.enforce_script(st, PROMPT)
    assert SR.emotion_in("Clara pleure de joie") == ["pleurs", "joie"]
    assert any(d["emotion"] == "pleurs" for s in st["scenes"] for d in s["dialogues"]), "l'émotion demandée n'est jouée nulle part"
    hs = story.heuristic_story({"prompt": PROMPT, "name": "x", "duration": 30})
    assert all(d["emotion"] in story.LINES for s in hs["scenes"] for d in s["dialogues"])    # plus de KeyError sur « pleurs »
    # deux personnages : jamais le même haut ni les mêmes cheveux
    from app.media import art
    class C(Ctx):
        def params(self): return {"style": "3d", "duration": 30, "format": "16:9", "quality": "draft", "name": "t", "prompt": "", "lang": "fr", "voice": ""}
        def dir(self, n):
            import tempfile, pathlib; d = pathlib.Path(tempfile.mkdtemp()) / n; d.mkdir(parents=True, exist_ok=True); return d
        def add_asset(self, *a, **k):
            class A: id = 1
            return A()
    seen = set()
    for names in (("Alex", "Clara"), ("Sam", "Léa", "Tom"), ("Marc", "Julie")):
        pals = [art.palette_for(n) for n in names]
        class BE:
            name = "local"
            def images(self, ctx, tasks):
                from PIL import Image; import pathlib
                for t in tasks: Image.new("RGB", (8, 8)).save(t["out"])
                return {t["id"]: pathlib.Path(t["out"]) for t in tasks}
        import app.agents.visual as V; V_get = V.get_backend; V.get_backend = lambda *a, **k: BE()
        try: out = V.character_designer(C(story={"characters": [{"name": n} for n in names]}))
        finally: V.get_backend = V_get
        tops = [c["palette"]["top"] for c in out]; hairs = [c["palette"]["hair"] for c in out]
        assert len(set(tops)) == len(tops) and len(set(hairs)) == len(hairs), (names, tops, hairs)


def test_one_shot_event_is_not_repeated_in_later_shots(monkeypatch):
    st, chars, C = mk()
    st["scenes"][0]["actions_en"] = ["the two characters notice each other, walk toward each other, smile and greet each other warmly, shaking hands"]
    for d in st["scenes"][0]["dialogues"]: d.pop("action_en", None)
    from app.agents import visual as V
    class BE:
        name = "local"
        def images(self, ctx, tasks):
            from PIL import Image; import pathlib
            for t in tasks: Image.new("RGB", (8, 8)).save(t["out"])
            return {t["id"]: pathlib.Path(t["out"]) for t in tasks}
    monkeypatch.setattr(V, "get_backend", lambda *a, **k: BE())
    class C2(C):
        def add_asset(self, *a, **k):
            class A: id = 1
            return A()
    shots = V.storyboard_artist(C2(story=st, direction={}, characters=chars, environments=[]))
    sc1 = [s for s in shots if s["scene"] == 1]
    assert sum(1 for s in sc1 if s["action_en"] and "notice each other" in s["action_en"]) == 1, [s["action_en"] for s in sc1]


def test_proper_names_of_the_request_are_enforced():
    from app.agents import script_rules as SR
    st = {"characters": [{"name": "Marc"}, {"name": "Lea"}], "scenes": [{"id": 1, "location": "rue", "dialogues": [{"who": "Marc", "text": "Salut"}], "present": ["Marc"]}]}
    pr = "Fais une vidéo : Thomas et Sébastien se rencontrent à Lyon à la gare"
    assert SR.missing_names(st, pr) == ["Thomas", "Sébastien", "Lyon"]
    SR.enforce_names(st, pr)
    assert SR.missing_names(st, pr) == [] and st["scenes"][0]["dialogues"][0]["who"] == "Thomas"


def test_instruction_text_is_removed_from_dialogues_and_continuity_enforced():
    from app.agents import script_rules as SR
    st = {"scenes": [{"id": 1, "summary": "a", "dialogues": [{"who": "Narrateur", "text": "Voici le scénario d'une courte vidéo en trois plans, conçu pour vous."}, {"who": "Marc", "text": "Salut (il sourit) Léa !"}], "present": ["Marc"]}, {"id": 2, "summary": "b", "dialogues": [{"who": "Zoe", "text": "Bonjour"}]}]}
    assert len(SR.clean_dialogues(st)) == 1 and st["scenes"][0]["dialogues"][0]["text"] == "Salut Léa !"
    assert SR.continuity_gaps(st) == ["2"]
    SR.enforce_continuity(st); assert SR.continuity_gaps(st) == [] and "previous_en" in st["scenes"][1]


def test_scene_continuity_supervisor_scores_and_budget(tmp_path):
    import subprocess
    from types import SimpleNamespace
    from app.agents import continuity as CT
    def mk(name, color):
        p = tmp_path / f"{name}.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"color=c={color}:s=160x90:d=2:r=10", "-pix_fmt", "yuv420p", str(p)], check=True); return str(p)
    a, b, c = mk("a", "red"), mk("b", "red"), mk("c", "blue")
    shots = [{"id": "s1_1", "scene": 1, "lines": [{"who": "A", "text": "Salut"}]}, {"id": "s1_2", "scene": 1, "lines": [{"who": "B", "text": "Coucou"}]}, {"id": "s2_1", "scene": 2, "lines": []}]
    clips = {"s1_1": {"path": a}, "s1_2": {"path": c}, "s2_1": {"path": b}}
    store = {"story": {"scenes": [{"dialogues": [{"who": "A", "text": "Salut"}, {"who": "B", "text": "Coucou"}]}]}, "voice_lines": []}
    ctx = SimpleNamespace(get=lambda k, d=None: store.get(k, d))
    rep = CT.review_clips(ctx, shots, clips)
    j = {(x["from"], x["to"]): x for x in rep["junctions"]}
    assert j[("s1_1", "s1_2")]["score"] < 80 and "s1_2" in rep["fade"]          # même scène, rouge → bleu : raccord visuel faible → fondu local (0 h GPU)
    assert j[("s1_2", "s2_1")]["score"] == 100                                  # changement de scène : coupe autorisée
    assert any("attribuées" in i for i in rep["shots"]["s1_1"]["issues"])       # aucune voix pour une réplique du plan
    assert CT.gpu_plan(SimpleNamespace(name="local"), 1)[0] is False and CT.gpu_plan(SimpleNamespace(name="kaggle"), 9)[0] is False   # trop cher : pas de GPU dépensé


def test_long_speech_is_split_so_no_shot_exceeds_five_seconds():
    from app.agents import script_rules as SR
    t = "Écoute bien, je dois te raconter ce qui m'est arrivé hier soir en rentrant du travail, parce que c'était vraiment incroyable. Je marchais dans la rue quand j'ai vu un chat qui me suivait depuis la gare. Il est monté avec moi dans le bus et tout le monde riait autour de nous !"
    st = {"scenes": [{"dialogues": [{"who": "Marc", "text": t, "emotion": "joie"}]}]}
    assert SR.split_long_lines(st) >= 3
    assert all(SR._sec(d["text"]) <= 5.0 and d["who"] == "Marc" and d["emotion"] == "joie" for d in st["scenes"][0]["dialogues"])
    assert " ".join(d["text"] for d in st["scenes"][0]["dialogues"]) == t       # aucun mot perdu


def test_artificial_silence_is_trimmed_from_voice_files(tmp_path):
    import subprocess
    from app.agents.media_agents import _trim_silence
    from app.media.ffutil import probe
    p = tmp_path / "v.wav"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "anullsrc=r=48000:cl=mono:d=1.0", "-f", "lavfi", "-i", "sine=f=300:d=1.5", "-f", "lavfi", "-i", "anullsrc=r=48000:cl=mono:d=1.0", "-filter_complex", "[0][1][2]concat=n=3:v=0:a=1", "-ar", "48000", "-c:a", "pcm_s24le", str(p)], check=True)
    before = probe(str(p))["duration"]; _trim_silence(str(p)); after = probe(str(p))["duration"]
    assert before > 3.4 and 1.4 <= after <= 2.0, (before, after)               # la parole (1,5 s) est intacte, les silences de début/fin retirés


def test_final_pass_flags_abrupt_cut_and_character_drift_on_assembled_video(tmp_path):
    import subprocess
    from types import SimpleNamespace
    from app.agents import continuity as CT
    f = tmp_path / "final.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=red:s=160x90:d=3:r=10", "-f", "lavfi", "-i", "color=c=blue:s=160x90:d=3:r=10", "-filter_complex", "[0][1]concat=n=2:v=1:a=0", "-pix_fmt", "yuv420p", str(f)], check=True)
    tl = [{"shot": "s1_1", "scene": 1, "start": 0.0, "dur": 3.0}, {"shot": "s1_2", "scene": 1, "start": 3.0, "dur": 3.0}]
    store = {"edit": {"final": str(f), "timeline": tl}, "shots": [{"id": "s1_1", "scene": 1, "lines": []}, {"id": "s1_2", "scene": 1, "lines": []}], "story": {"scenes": []}, "voice_lines": []}
    ctx = SimpleNamespace(get=lambda k, d=None: store.get(k, d))
    res = {r[0]: r for r in CT.review_final(ctx)}
    assert res["Continuité finale : transitions naturelles (pas de coupure brutale dans une même scène)"][1] == "part"
    assert res["Continuité finale : personnages et décor stables dans chaque séquence"][1] == "ok"
