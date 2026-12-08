"""Moteur local (CPU, sans GPU) : illustrations 2D animées, voix de synthèse, FFmpeg. Fonctionne partout ; qualité volontairement simple.
Sert au développement, aux tests et de secours quand le GPU Kaggle n'est pas disponible."""
import logging, shutil, subprocess, time
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
from . import art, audio_synth as au
from .base import MediaBackend
from .ffutil import run

log = logging.getLogger("media.local")

class LocalBackend(MediaBackend):
    name = "local"
    def describe(self): return "Moteur local CPU (illustrations animées + voix de synthèse)"

    def images(self, ctx, tasks):
        out = {}
        for i, t in enumerate(tasks):
            W, Hh = t["w"], t["h"]; m = t["meta"]; p = Path(t["out"]); p.parent.mkdir(parents=True, exist_ok=True)
            if t["kind"] == "character":
                img = Image.new("RGBA", (W, Hh)); art.draw_background(img, "montage", "jour", t["seed"]); d = ImageDraw.Draw(img)
                art.draw_character(d, W / 2, Hh * .93, Hh * .78, m["palette"], 0.3, "idle", m.get("emotion", "neutre")); img = img.convert("RGB")
                d = ImageDraw.Draw(img); d.rectangle([0, 0, W, 34], fill=(10, 12, 24)); d.text((10, 10), f"{m['name']} · fiche de référence", fill=(230, 235, 255))
            elif t["kind"] == "environment":
                img = Image.new("RGBA", (W, Hh)); art.draw_background(img, m["env_type"], m.get("time", "jour"), t["seed"]); img = img.convert("RGB")
                d = ImageDraw.Draw(img); d.rectangle([0, 0, W, 34], fill=(10, 12, 24)); d.text((10, 10), f"{m['name']} · {m.get('time', 'jour')}", fill=(230, 235, 255))
            else:  # storyboard : image fixe du plan
                img = art.draw_scene_frame((W, Hh), m["env_type"], m.get("time", "jour"), t["seed"], m["chars"], 1.0, m.get("camera", ""), m.get("action", "idle"), m.get("speaker"), dur=4)
                d = ImageDraw.Draw(img); d.rectangle([0, Hh - 26, W, Hh], fill=(10, 12, 24)); d.text((8, Hh - 19), f"Plan {m['label']} · {m.get('type', '')} · {m['dur']}s", fill=(230, 235, 255))
            img.save(p); out[t["id"]] = p
            ctx.progress(100 * (i + 1) / len(tasks))
        return out

    def clips(self, ctx, tasks, on_progress):
        out = {}
        for i, t in enumerate(tasks):
            p = Path(t["out"]); p.parent.mkdir(parents=True, exist_ok=True); m = t["meta"]; W, Hh = t["w"], t["h"]; fps = t.get("fps", 12); n = max(2, int(t["dur"] * fps))
            fault = t.get("fault")          # test : plan volontairement noir
            cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{Hh}", "-r", str(fps), "-i", "-", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "24", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(p)]
            pr = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
            try:
                for f in range(n):
                    tt = f / fps; spk, mo = None, 0.0
                    for sp in m.get("speech", []):          # synchro labiale : l'ouverture de la bouche suit l'amplitude du WAV
                        if sp["start"] <= tt < sp["start"] + sp["dur"]:
                            ev = sp["env"]; spk = sp["speaker"]; mo = ev[min(int((tt - sp["start"]) * 25), len(ev) - 1)]
                    img = Image.new("RGB", (W, Hh), (0, 0, 0)) if fault == "black" else art.draw_scene_frame((W, Hh), m["env_type"], m.get("time", "jour"), t["seed"], m["chars"], tt, m.get("camera", ""), m.get("action", "idle"), (spk if m.get("speech") else (m.get("speaker") if (tt % 1.6) < 1.1 else None)), dur=t["dur"], mouth=mo)
                    pr.stdin.write(img.tobytes())
                pr.stdin.close(); err = pr.stderr.read().decode(errors="ignore"); pr.wait()
                if pr.returncode: raise RuntimeError(err[-500:])
            except Exception:
                pr.kill(); raise
            out[t["id"]] = p; on_progress((i + 1) / len(tasks))
        return out

    def speech(self, ctx, tasks):
        out = {}
        for i, t in enumerate(tasks):
            p = Path(t["out"]); p.parent.mkdir(parents=True, exist_ok=True)
            if shutil.which("piper") and t.get("piper_model"):
                subprocess.run(["piper", "-m", t["piper_model"], "-f", str(p) + ".raw.wav"], input=t["text"], text=True, check=True, capture_output=True)
                run(["-i", str(p) + ".raw.wav", "-ar", 48000, "-ac", 1, "-c:a", "pcm_s24le", str(p)]); Path(str(p) + ".raw.wav").unlink(missing_ok=True)
            else:
                au.write_wav(au.synth_voice(t["text"], t["speaker"], t.get("emotion", "neutre")), p)
            out[t["id"]] = p
        return out
