"""Logique du notebook Wan (sans GPU) : taille selon budget mémoire, échelle de reprise après « out of memory », zoom = DÉGRADÉ signalé."""
import json, pathlib, sys, types, gc
import numpy as np
import pytest

NB = pathlib.Path(__file__).resolve().parents[2] / "kaggle" / "aias_gpu_worker.ipynb"

def cell(marker):
    nb = json.loads(NB.read_text()); return next("".join(c["source"]) for c in nb["cells"] if c["cell_type"] == "code" and marker in "".join(c["source"]))

def ns_for(tmp, items, opts=None, oom_above=None, black_fp16=False, fail_seed=None, model="FastVideo/FastWan2.2-TI2V-5B-FullAttn-Diffusers"):
    from PIL import Image
    fp16, bf16 = object(), object()
    torch = types.SimpleNamespace(float16=fp16, bfloat16=bf16, float32=object(), inference_mode=lambda: __import__("contextlib").nullcontext(),
                                  Generator=lambda d: types.SimpleNamespace(manual_seed=lambda s: s), cuda=types.SimpleNamespace(is_available=lambda: True, empty_cache=lambda: None, mem_get_info=lambda: (10e9, 15e9), memory_allocated=lambda: 6e9, max_memory_allocated=lambda: 9e9))
    calls = []
    class Pipe:
        def __init__(self, dtype): self.dtype = dtype
        def __call__(self, **kw):
            calls.append((kw["width"], kw["height"], kw["num_frames"], self.dtype is bf16, kw["num_inference_steps"], kw["guidance_scale"]))
            if fail_seed is not None and kw["generator"] == fail_seed: raise RuntimeError("CUDA out of memory. Tried to allocate 108.00 MiB")
            if oom_above and kw["width"] * kw["height"] * ((kw["num_frames"] - 1) // 4 + 1) > oom_above: raise RuntimeError("CUDA out of memory. Tried to allocate 1.96 GiB")
            n = kw["num_frames"]
            if black_fp16 and self.dtype is fp16: return types.SimpleNamespace(frames=[np.zeros((n, 8, 8, 3), dtype="float32")])
            return types.SimpleNamespace(frames=[np.random.rand(n, 8, 8, 3).astype("float32")])
    out = tmp / "out"; out.mkdir(); work = tmp / "work"; work.mkdir()
    img = tmp / "k.png"; Image.new("RGB", (64, 36), (120, 90, 60)).save(img)
    for it in items: it.setdefault("image", "k.png")
    ns = {"torch": torch, "gc": gc, "time": __import__("time"), "shutil": __import__("shutil"), "JOB": {"video_model": model, "items": items, "post_interpolate": False}, "OPTS": opts or {}, "WARN": [], "NOTES": [], "DEGRADED": [],
          "OUT": out, "BASE": tmp, "WORK": work, "DT": fp16, "Path": pathlib.Path}
    ns["postprocess"] = lambda raw, final, w, h, dur, style, **k: (pathlib.Path(final).write_bytes(b"x"), "ok")[1]
    exec(cell("def fit_size"), ns)
    ns["lipsync"] = lambda *a: (False, "test"); ns["zoom_clip"] = lambda img, dst, w, h, dur: pathlib.Path(dst).write_bytes(b"zoom")
    class T:
        def to(self, *a, **k): return self
    ns["load_pipe"] = lambda mid, dtype, embeds_mode=True: (Pipe(dtype), True)
    ns["encode_prompts"] = lambda mid, dtype, prompts, negs, fast: {k: (T(), None if fast else T()) for k in range(len(prompts))}
    exu = types.ModuleType("diffusers.utils"); exu.export_to_video = lambda fr, path, fps=24: pathlib.Path(path).write_bytes(b"v")
    sys.modules["diffusers.utils"] = exu; sys.modules.setdefault("diffusers", types.ModuleType("diffusers"))
    return ns, calls, bf16

def item(i="s1_1", dur=4.0, w=1280, h=720): return {"id": i, "prompt": "p", "dur": dur, "w": w, "h": h, "seed": 1}

def test_fit_size_scales_with_the_token_budget():
    ns, *_ = ns_for(pathlib.Path(__import__("tempfile").mkdtemp()), [item()])
    w, h = ns["fit_size"](16 / 9, 97, 30000)
    assert w % 32 == 0 and h % 32 == 0 and abs(w / h - 16 / 9) < .12 and ((97 - 1) // 4 + 1) * (w // 16) * (h // 16) <= 30000, (w, h)
    w2, h2 = ns["fit_size"](16 / 9, 97, 12000); assert w2 * h2 < w * h
    wv, hv = ns["fit_size"](9 / 16, 97, 30000); assert hv > wv

def test_fast_wan_uses_4_steps_without_guidance(tmp_path):
    ns, calls, _ = ns_for(tmp_path, [item()]); ns["run_clips"]()
    assert calls[0][4] == 4 and calls[0][5] == 0.0 and not ns["DEGRADED"]
    assert not ns["DEGRADED"] and any("animé par Wan" in n for n in ns["NOTES"])

def test_out_of_memory_retries_smaller_then_succeeds(tmp_path):
    ns, calls, _ = ns_for(tmp_path, [item(), item("s1_2")], oom_above=5_000_000)
    ns["run_clips"]()
    assert not ns["DEGRADED"], (ns["WARN"], calls)
    assert len(calls) > 2 and calls[0][0] * calls[0][1] > calls[1][0] * calls[1][1], calls          # 1er essai trop gros, essai suivant plus petit
    assert sum("essai 1" in w and "out of memory" in w.lower() for w in ns["WARN"]) >= 1
    assert all((ns["OUT"] / f"{i}.mp4").exists() for i in ("s1_1", "s1_2"))

def test_first_clip_failure_stops_the_whole_batch_immediately(tmp_path):
    """Wan ne marche pas du tout : on s'arrête après les 3 essais du PREMIER plan (au lieu de gâcher 46 min sur 9 plans)."""
    ns, calls, _ = ns_for(tmp_path, [item(), item("s1_2"), item("s1_3")], oom_above=1)
    with pytest.raises(RuntimeError, match="arrêt immédiat"): ns["run_clips"]()
    assert len(calls) == 3, calls

def test_later_clip_failure_is_flagged_degraded_not_silent(tmp_path):
    bad = item("s1_2"); bad["seed"] = 99
    ns, calls, _ = ns_for(tmp_path, [item(), bad], fail_seed=99); ns["run_clips"]()
    assert ns["DEGRADED"] == ["s1_2"] and any("DÉGRADÉ" in w for w in ns["WARN"])
    assert (ns["OUT"] / "s1_2.mp4").read_bytes() == b"zoom" and any("animé par Wan" in n for n in ns["NOTES"])

def test_prompts_are_passed_as_embeddings_not_text(tmp_path):
    ns, calls, _ = ns_for(tmp_path, [item()]); seen = {}
    orig = ns["load_pipe"]
    class P:
        def __call__(self, **kw): seen.update(kw); import numpy as np, types as t; return t.SimpleNamespace(frames=[np.random.rand(kw["num_frames"], 8, 8, 3).astype("float32")])
    ns["load_pipe"] = lambda mid, dtype, embeds_mode=True: (P(), True)
    ns["run_clips"](); assert "prompt_embeds" in seen and "prompt" not in seen


def test_black_float16_output_is_retried_in_bfloat16(tmp_path):
    ns, calls, bf16 = ns_for(tmp_path, [item(), item("s1_2")], black_fp16=True)
    ns["run_clips"]()
    assert not ns["DEGRADED"] and calls[1][3] is True, calls                    # 2e essai = bfloat16
    assert calls[2][3] is True, "la précision qui a marché doit être gardée pour le plan suivant"


def test_working_size_is_remembered_for_the_next_clips(tmp_path):
    ns, calls, _ = ns_for(tmp_path, [item(), item("s1_2"), item("s1_3")], oom_above=5_000_000); ns["run_clips"]()
    sizes = [c[0] * c[1] for c in calls]
    assert not ns["DEGRADED"] and sum(1 for c in calls if c[0] * c[1] * ((c[2] - 1) // 4 + 1) > 5_000_000) == 1, calls    # un seul essai trop gros pour tout le lot


def test_visual_check_flags_static_clips_and_duplicate_faces():
    ns = {"np": np}; exec(cell("def visual_check"), ns)
    vc = ns["visual_check"]
    static = np.full((12, 72, 128, 3), 0.4, dtype="float32")
    r = vc(static, 1, motion=True); assert not r["ok"] and any("figé" in p for p in r["problems"])
    moving = np.random.rand(12, 72, 128, 3).astype("float32")
    assert vc(moving, 0, motion=True)["ok"]            # pas de personne attendue -> pas de contrôle de visages ; mouvement présent
    img = np.full((1, 72, 128, 3), 128, dtype="uint8"); assert vc(img, 1)["ok"]        # aucune forme de visage : jamais bloquant


def test_v18b_second_gpu_watchdog():
    import json, pathlib
    nb = json.load(open(pathlib.Path(__file__).resolve().parents[2] / "aias_gpu_worker.ipynb", encoding="utf-8"))
    src = "".join("".join(c["source"]) for c in nb["cells"] if c["cell_type"] == "code")
    assert "2e GPU arrêté" in src and "[GPU1]" in src and "stdin=subprocess.DEVNULL" in src
