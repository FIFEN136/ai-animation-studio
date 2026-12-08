from .config import DEFAULT_SETTINGS
from .db import SessionLocal
from .models import Setting

def get_all() -> dict:
    out = dict(DEFAULT_SETTINGS)
    with SessionLocal() as db:
        for s in db.query(Setting).all(): out[s.key] = s.value
    return out

def get(key: str) -> str: return get_all().get(key, "")

def put(values: dict):
    with SessionLocal() as db:
        for k, v in values.items():
            if k not in DEFAULT_SETTINGS: continue
            row = db.get(Setting, k)
            if row: row.value = str(v)
            else: db.add(Setting(key=k, value=str(v)))
        db.commit()

# Anciennes valeurs par défaut -> nouvelles (une seule fois). Wan 2.2 standard (60 passes) ne tient pas dans un T4 gratuit ; SDXL Turbo ignore les consignes négatives.
MIGRATIONS = {"kaggle_video_model": {"Wan-AI/Wan2.2-TI2V-5B-Diffusers": "FastVideo/FastWan2.2-TI2V-5B-FullAttn-Diffusers"},
              "kaggle_image_model": {"stabilityai/sdxl-turbo": "stabilityai/stable-diffusion-xl-base-1.0"},
              # v18e : double GPU, interpolation et agrandissement multipliaient le temps de calcul par 3 sur Kaggle : désactivés (réactivables dans Paramètres)
              "kaggle_dual_gpu": {"1": "0"}, "post_interpolate": {"1": "0"}, "post_upscale": {"1": "0"},
              # v18j : « auto » = Piper (voix françaises masculines/féminines) pour le français, XTTS pour les autres langues
              "tts_engine": {"xtts": "auto"}}
def migrate():
    cur = get_all()
    if cur.get("settings_version") == DEFAULT_SETTINGS["settings_version"]: return
    put({k: MIGRATIONS[k][cur[k]] for k in MIGRATIONS if cur.get(k) in MIGRATIONS[k]} | {"settings_version": DEFAULT_SETTINGS["settings_version"]})
