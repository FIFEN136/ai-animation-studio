"""Configuration centrale (variables d'environnement)."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
STORAGE = Path(os.environ.get("AIAS_STORAGE", ROOT / "storage")).resolve()
STORAGE.mkdir(parents=True, exist_ok=True)
(STORAGE / "logs").mkdir(exist_ok=True)
(STORAGE / "projects").mkdir(exist_ok=True)

DATABASE_URL = os.environ.get("DATABASE_URL", f"sqlite:///{STORAGE / 'aias.db'}")
SECRET_KEY = os.environ.get("AIAS_SECRET", "dev-secret-change-me-please-32-bytes-min!")
TOKEN_HOURS = int(os.environ.get("AIAS_TOKEN_HOURS", "72"))
FRONTEND_DIST = Path(os.environ.get("AIAS_FRONTEND_DIST", ROOT / "frontend" / "dist"))
if not FRONTEND_DIST.exists():
    FRONTEND_DIST = ROOT / "frontend_dist"

# Valeurs par défaut modifiables dans la page Paramètres (table settings)
DEFAULT_SETTINGS = {
    "gpu_backend": os.environ.get("AIAS_GPU_BACKEND", "local"),      # local | kaggle
    "ollama_url": os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434"),
    "ollama_model": os.environ.get("OLLAMA_MODEL", "qwen2.5:3b"),
    "llm_enabled": os.environ.get("AIAS_LLM", "auto"),                 # auto | off
    "kaggle_user": os.environ.get("KAGGLE_USERNAME", ""),
    "kaggle_video_model": os.environ.get("AIAS_VIDEO_MODEL", "FastVideo/FastWan2.2-TI2V-5B-FullAttn-Diffusers"),   # Wan 2.2 distillé : 4 étapes sans guidance (≈15× moins de calcul)
    "kaggle_image_model": os.environ.get("AIAS_IMAGE_MODEL", "stabilityai/stable-diffusion-xl-base-1.0"),   # Turbo ignore les consignes négatives (visages déformés, têtes flottantes)
    "settings_version": "7",
    "chain_long": "1",              # v18n : réplique de plus de 5 s = 2 segments enchaînés (le 2e part de la dernière image du 1er)
    "restore_full": "1",            # v18l : restauration de l'image entière (visages, corps, décor, figurants) avant montage
    "final_sharpen": "1",           # v18l : netteté douce au montage
    "validate_keyframes": "1",      # v18k : valider les images clés avant les clips (une image refusée se refait seule)
    "clip_detail": "1",             # multiplicateur du budget de résolution des clips (>1 = plus net, plus lent)
    "face_restore": "1", "face_adapter": "1", "decor_ref": "1", "clip_max_s": "0",
    "tts_engine": os.environ.get("AIAS_TTS", "auto"),                  # auto (français : Piper, sinon XTTS) | xtts | piper
    "llm_provider": "ollama", "llm_api_key": "", "llm_remote_model": "",      # ollama | gemini | groq | openrouter (clé gratuite)
    "kaggle_dual_gpu": "0",      # ignoré : un seul GPU (kaggle.DUAL_GPU = False)
     "post_interpolate": "0", "post_upscale": "0", "lipsync": "wav2lip",   # wav2lip | off (essai sur plans avec visage détecté)
    "gpu_eco": "1",             # 1 = décors et storyboard dessinés en local (CPU) : le GPU Kaggle ne sert qu'aux personnages, voix et vidéo
    "gpu_budget_hours": "30",   # plafond d'heures GPU Kaggle par semaine glissante (le quota gratuit est de 30 h)
    "max_attempts": "3",
    "pass_score": "70",
}
FAULT = os.environ.get("AIAS_FAULT", "")        # ex: "video:1" force 1 échec du contrôle vidéo (tests)
POLL_SECONDS = float(os.environ.get("AIAS_POLL_SECONDS", "20"))
KAGGLE_BIN = os.environ.get("KAGGLE_BIN", "kaggle")
