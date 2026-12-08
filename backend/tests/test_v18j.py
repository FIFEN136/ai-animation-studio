"""v18j : genre des personnages (image + voix), voix par genre, plans à deux, plan parlé cadré, sous-titres exacts."""
import re
from app.agents import screenplay as SP, media_agents as MA, visual as V

CAFE = """# Le café de Léa

## Personnages principaux
- **Léa** : 28 ans, peau claire, cheveux bruns mi-longs attachés, pull vert foncé et jean, petite boucle d'oreille dorée, visage ovale aux yeux marron.
- **Marc** : 35 ans, peau mate, cheveux noirs courts, chemise blanche et veste grise, pas d'accessoire, visage carré avec une barbe courte.

## SCÈNE 1 – Le café (0:00 – 0:10)
**Description :**
- Lieu : un petit café lumineux, tables en bois, grande vitrine donnant sur une rue de Paris, comptoir en zinc au fond.

**PLAN 1 :** Plan large. Léa est assise à une table près de la vitrine, elle regarde sa montre, inquiète.
**PLAN 2 :** Plan moyen. Marc entre dans le café et s'approche de la table, essoufflé.
**MARC :** Désolé, le métro est tombé en panne !

## SCÈNE 2 – La réconciliation (0:10 – 0:20)
**Description :**
- Lieu : le même café, même table près de la vitrine.

**PLAN 3 :** Gros plan sur Léa. Elle soupire, puis sourit.
**LÉA :** Tu es là, c'est le principal.
**PLAN 4 :** Plan moyen. Marc s'assoit en face d'elle, soulagé, et lui prend la main.
**PLAN 5 :** Plan large. Les deux rient ensemble, la lumière du soir entre par la vitrine.
"""


def test_gender_from_name_not_man_by_default():
    st = SP.build(CAFE); g = {c["name"]: c["gender"] for c in st["characters"]}
    assert g == {"Léa": "woman", "Marc": "man"}


def test_look_outfit_hair_accessory_face():
    st = SP.build(CAFE); lea = next(c for c in st["characters"] if c["name"] == "Léa")["look"]; marc = next(c for c in st["characters"] if c["name"] == "Marc")["look"]
    assert lea["top"] == "dark green sweater" and lea["bottom"] == "blue jeans" and lea["top_color"] == "green"
    assert "shoulder-length" in lea["hair"] and "brown" in lea["hair"] and "earring" in lea["accessory"] and "oval" in lea["face"]
    assert marc["top"] == "white shirt under a grey jacket" and "short black hair" == marc["hair"] and "beard" in marc["face"]


def test_unknown_name_gender_is_empty_not_man():
    st = SP.build(CAFE.replace("Léa", "Xyzq").replace("LÉA", "XYZQ")); assert next(c for c in st["characters"] if c["name"] == "Xyzq")["gender"] == ""


def test_plans_with_pronoun_or_both_show_two_people():
    st = SP.build(CAFE); pl = [p for sc in st["scenes"] for p in sc["plans"]]
    assert pl[3]["who"] == ["Marc", "Léa"] or set(pl[3]["who"]) == {"Marc", "Léa"}      # « Marc s'assoit en face d'elle »
    assert set(pl[4]["who"]) == {"Marc", "Léa"}                                          # « les deux rient ensemble »
    assert pl[2]["who"] == ["Léa"]


def test_character_sheet_woman_and_man():
    st = SP.build(CAFE); import types
    store = {"story": st, "params": {"prompt": "", "style": "3d", "format": "16:9", "duration": 20, "lang": "fr", "voice": "auto", "quality": "draft"}}
    ctx = types.SimpleNamespace(get=lambda k, d=None: store.get(k, d), params=lambda: store["params"], log=lambda *a, **k: None, progress=lambda *a: None, put=lambda **k: store.update(k),
                                dir=lambda *a: __import__("pathlib").Path("/tmp/aias_t18j"), add_asset=lambda *a, **k: types.SimpleNamespace(id="x"))
    class BE:
        name = "fake"
        def images(self, c, tasks): store["tasks"] = tasks; return {t["id"]: __import__("pathlib").Path("/tmp/x.png") for t in tasks}
    import app.agents.visual as VV; old = VV.get_backend; VV.get_backend = lambda stage=None: BE()
    try: sheets = VV.character_designer(ctx)
    finally: VV.get_backend = old
    by = {s["name"]: s for s in sheets}; tk = {t["id"]: t for t in store["tasks"]}
    assert "woman" in tk["Léa"]["prompt"] and "man, male" in tk["Léa"]["negative"] and "earring" in tk["Léa"]["prompt"]
    assert "woman, female" in tk["Marc"]["negative"] and "a 35-year-old man" in tk["Marc"]["prompt"]
    assert by["Léa"]["top_color"] == "green" and by["Marc"]["top_color"] == "white"
    assert "no jewelry" not in by["Léa"]["lock_en"]


def test_voices_by_gender_distinct_and_pitch():
    v = MA.assign_voices(["Marc", "Léa"], {"Marc": "man", "Léa": "woman"}, "fr")
    assert v["Marc"]["gender"] == "man" and v["Marc"]["voice"] in MA.PIPER_BY_GENDER["fr"]["man"] and v["Marc"]["xtts_speaker"] in MA.XTTS_BY_GENDER["man"] and v["Marc"]["pitch"] < 0
    assert v["Léa"]["gender"] == "woman" and v["Léa"]["voice"] in MA.PIPER_BY_GENDER["fr"]["woman"] and v["Léa"]["xtts_speaker"] in MA.XTTS_BY_GENDER["woman"]
    v2 = MA.assign_voices(["A", "B", "C"], {"A": "man", "B": "man", "C": "woman"}, "fr")
    assert v2["A"]["voice"] != v2["B"]["voice"] and v2["A"]["xtts_speaker"] != v2["B"]["xtts_speaker"] and v2["A"]["pitch"] != v2["B"]["pitch"]
    v3 = MA.assign_voices(["X", "Y"], {}, "fr"); assert {v3["X"]["gender"], v3["Y"]["gender"]} == {"man", "woman"}      # genre inconnu : alternance
    v4 = MA.assign_voices(["Narrateur", "Léa"], {"Léa": "woman"}, "fr"); assert v4["Narrateur"]["gender"] == "man"


def test_shift_pitch_changes_pitch_keeps_duration(tmp_path):
    import numpy as np, wave
    sr = 48000; t = np.arange(sr * 2) / sr; x = (np.sin(2 * np.pi * 220 * t) * 12000).astype(np.int16); p = tmp_path / "a.wav"
    with wave.open(str(p), "wb") as w: w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr); w.writeframes(x.tobytes())
    assert MA.shift_pitch(p, -3.0)
    from app.media.ffutil import probe
    d = probe(p)["duration"]; assert abs(d - 2.0) < 0.1
    import subprocess; raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(p), "-f", "s16le", "-ac", "1", "-ar", "48000", "-"], capture_output=True).stdout
    y = np.frombuffer(raw, dtype=np.int16).astype(float); f = np.abs(np.fft.rfft(y[: sr])); fr = np.fft.rfftfreq(sr, 1 / sr)
    assert 170 < fr[np.argmax(f)] < 200      # 220 Hz abaissé de 3 demi-tons ≈ 185 Hz


def test_spoken_solo_plan_is_not_medium_and_head_not_cropped():
    st = SP.build(CAFE); sc = st["scenes"][0]; d = {"camera": "", "framing": ""}
    chars = {c["name"]: c for c in st["characters"]}
    shots = V.plan_shots(sc, d, chars, False)
    marc = next(s for s in shots if s["lines"] and s["characters"] == ["Marc"]); assert marc["type"] == "plan rapproché"      # écrit « plan moyen » mais Marc parle seul


def test_subtitles_end_with_the_voice():
    src = open(MA.__file__, encoding="utf-8").read(); assert 'max(l["dur"] + .08, .6)' in src and "1.8)" not in src.split("srt.append")[1][:120]


def test_default_engine_auto_and_migration():
    from app.config import DEFAULT_SETTINGS; from app import settings_store as S
    assert DEFAULT_SETTINGS["tts_engine"] == "auto" and int(DEFAULT_SETTINGS["settings_version"]) >= 6 and S.MIGRATIONS["tts_engine"] == {"xtts": "auto"}


def test_queue_wait_has_own_limit_and_no_retry():
    from app.media import kaggle as K
    assert issubclass(K.QueueTimeout, K.Fatal) and K.QueueTimeout.no_retry and K.QUEUE_MAX_MIN >= 60
    src = open(K.__file__, encoding="utf-8").read()
    assert "run0 is None and now - t0 > QUEUE_MAX_MIN" in src and "now - run0 > timeout_min * 60" in src
    g = open(K.__file__.replace("media/kaggle.py", "graph.py"), encoding="utf-8").read(); assert 'getattr(e, "no_retry", False)' in g
