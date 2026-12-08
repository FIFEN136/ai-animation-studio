"""Appels FFmpeg/ffprobe avec journalisation de la fin de stderr en cas d'erreur."""
import json, logging, re, subprocess
log = logging.getLogger("ffmpeg")

class FFError(RuntimeError): pass

def run(args: list, input: bytes | None = None, timeout=900) -> subprocess.CompletedProcess:
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", *map(str, args)]
    r = subprocess.run(cmd, input=input, capture_output=True, timeout=timeout)
    if r.returncode != 0:
        err = r.stderr.decode(errors="ignore")[-1500:]
        log.error("ffmpeg a échoué (code %s) : %s | cmd=%s", r.returncode, err, " ".join(cmd)[:600]); raise FFError(err or f"ffmpeg code {r.returncode}")
    return r

def probe(path) -> dict:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", str(path)], capture_output=True, text=True)
    if r.returncode != 0: raise FFError(f"ffprobe illisible : {r.stderr[-300:]}")
    j = json.loads(r.stdout); out = {"duration": float(j.get("format", {}).get("duration", 0) or 0), "size": int(j.get("format", {}).get("size", 0) or 0), "video": None, "audio": None}
    for s in j.get("streams", []):
        if s["codec_type"] == "video" and not out["video"]:
            out["video"] = {"codec": s.get("codec_name"), "w": s.get("width"), "h": s.get("height"), "fps": _fps(s.get("r_frame_rate", "0/1")), "pix_fmt": s.get("pix_fmt")}
        if s["codec_type"] == "audio" and not out["audio"]:
            out["audio"] = {"codec": s.get("codec_name"), "rate": int(s.get("sample_rate", 0) or 0), "channels": s.get("channels"), "bits": int(s.get("bits_per_raw_sample") or s.get("bits_per_sample") or 0)}
    return out

def _fps(x):
    try: a, b = x.split("/"); return round(float(a) / float(b), 2)
    except Exception: return 0

def decodes_ok(path) -> bool:
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-f", "null", "-"], capture_output=True, text=True)
    return r.returncode == 0 and not r.stderr.strip()

def volume(path) -> dict:
    r = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(path), "-af", "volumedetect", "-vn", "-f", "null", "-"], capture_output=True, text=True)
    m = re.search(r"mean_volume: (-?[\d.]+) dB", r.stderr); x = re.search(r"max_volume: (-?[\d.]+) dB", r.stderr)
    return {"mean": float(m.group(1)) if m else None, "max": float(x.group(1)) if x else None}

def frame_stats(path, at=0.5) -> dict:
    """Luminance moyenne d'une image du fichier (détecte les vidéos noires) + écart avec une image 1 s plus tard (détecte le mouvement)."""
    from PIL import Image; import io, numpy as np
    def grab(t):
        r = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(t), "-i", str(path), "-frames:v", "1", "-vf", "scale=160:-1", "-f", "image2pipe", "-vcodec", "png", "-"], capture_output=True)
        return np.asarray(Image.open(io.BytesIO(r.stdout)).convert("RGB"), dtype=np.float32) if r.stdout else None
    a = grab(at); d = max(at + 1.0, 0.0); b = grab(min(d, max(probe(path)["duration"] - 0.2, 0)))
    return {"luma": float(a.mean()) if a is not None else 0.0, "motion": float(abs(a - b).mean()) if a is not None and b is not None else 0.0, "frame": a}
