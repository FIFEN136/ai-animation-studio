#!/usr/bin/env python3
"""Faux client Kaggle pour les tests : simule dataset/kernel/statut/sortie et fabrique de vrais fichiers à partir du job."""
import json, os, subprocess, sys, zipfile
from pathlib import Path
S = Path(os.environ.get("FAKE_KG_STATE", "/tmp/fake_kg")); S.mkdir(exist_ok=True, parents=True); a = sys.argv[1:]
def arg(k): return a[a.index(k) + 1]
if a[:2] == ["datasets", "create"]: (S / "ds").write_text(arg("-p")); print("Your private Dataset is being created.")
elif a[:2] in (["kernels", "list"], ["kernels", "delete"], ["datasets", "delete"]): print("ref,title" if a[0] == "kernels" and a[1] == "list" else "deleted")
elif a[:2] == ["datasets", "status"]: print("ready")
elif a[:2] == ["kernels", "push"]: (S / "n").write_text("0"); print("Kernel version 1 successfully pushed.")
elif a[:2] == ["kernels", "status"]:
    n = int((S / "n").read_text()); (S / "n").write_text(str(n + 1)); print(f'{a[2]} has status "KernelWorkerStatus.{"RUNNING" if n < 1 else "COMPLETE"}"')
elif a[:2] == ["kernels", "output"]:
    out = Path(arg("-p")); out.mkdir(parents=True, exist_ok=True); ds = Path((S / "ds").read_text()); job = json.loads((ds / "aias-gpu-job.json").read_text()); files = []
    # comme le vrai client Kaggle : les sous-dossiers du dataset ne sont PAS envoyés ; un fichier référencé absent fait échouer le notebook
    missing = [p for it in job["items"] for p in ([it.get("image"), it.get("audio")] + list(it.get("refs") or [])) if p and ("/" in p or not p.isascii() or not (ds / p).is_file())]
    if missing:
        (out / "manifest.json").write_text(json.dumps({"job_id": job["job_id"], "kind": job["kind"], "ids": [], "warnings": [], "error": f"Traceback (most recent call last):\nFileNotFoundError: [Errno 2] No such file or directory: '/kaggle/input/{missing[0]}'"}))
        with zipfile.ZipFile(out / "results.zip", "w") as z: z.write(out / "manifest.json", "manifest.json")
        print("Output downloaded"); sys.exit(0)
    degraded, warns = [], []
    for it in job["items"]:
        if job["kind"] == "selftest":
            f = out / "selftest.json"; f.write_text(json.dumps({"gpu": "FAKE T4", "vram_go": 15.0, "bf16": False, "checks": {"video": "ok", "ffmpeg": "ok"}}))
        elif job["kind"] == "images":
            from PIL import Image; f = out / f"{it['id']}.png"; Image.new("RGB", (it["w"], it["h"]), (90, 120, 200)).save(f)
        elif job["kind"] == "clips":
            f = out / f"{it['id']}.mp4"
            if os.environ.get("FAKE_KG_OOM") and it["id"] in os.environ["FAKE_KG_OOM"].split(",") and (os.environ.get("FAKE_KG_ALWAYS") or not (job.get("opts") or {}).get("low_vram")): degraded.append(it["id"]); warns.append(f"{it['id']} : Wan impossible (CUDA out of memory) -> image clé animée par zoom (DÉGRADÉ)")
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"testsrc2=size={it['w']}x{it['h']}:rate=12:duration={it['dur']}", "-vf", f"hue=h={sum((k + 1) * ord(c) for k, c in enumerate(it['id'])) * 37 % 360}", "-pix_fmt", "yuv420p", str(f)], check=True)
        else:
            f = out / f"{it['id']}.wav"; subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "sine=f=220:duration=2.2", "-af", "volume=0.5", "-ar", "48000", "-ac", "1", "-c:a", "pcm_s24le", str(f)], check=True)
        files.append(f)
    mf = out / "manifest.json"; mf.write_text(json.dumps({"job_id": job["job_id"], "kind": job["kind"], "ids": [f.name.rsplit(".", 1)[0] for f in files], "warnings": warns, "degraded": degraded})); files.append(mf)
    with zipfile.ZipFile(out / "results.zip", "w") as z:
        for f in files: z.write(f, f.name)
    print("Output downloaded")
