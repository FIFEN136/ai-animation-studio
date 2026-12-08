"""Contexte d'exécution partagé par les agents : état projet, progression, logs, événements, assets."""
import datetime as dt, logging, re, time
from sqlalchemy.orm import Session
from ..db import SessionLocal
from ..events import broker
from ..models import AgentRun, Asset, LogEntry, Project, now
from .. import storage

log = logging.getLogger("agents")

AGENTS = [  # clé, numéro, nom technique, mission, groupe
    ("story_writer", 1, "Story Writer", "Transformer l'idée en histoire complète", "Histoire"),
    ("script_doctor", 2, "Script Doctor", "Corriger et améliorer le scénario", "Histoire"),
    ("director", 3, "Director AI", "Mise en scène, rythme, plans, lumière", "Histoire"),
    ("character_designer", 4, "Character Designer", "Fiches et images de référence des personnages", "Visuel"),
    ("environment_designer", 5, "Environment Designer", "Décors, ambiance lumineuse, palettes", "Visuel"),
    ("storyboard_artist", 6, "Storyboard Artist", "Découpage en plans visuels", "Visuel"),
    ("prompt_engineer", 7, "Prompt Engineer", "Prompts pour les modèles de génération", "Visuel"),
    ("voice_actor", 8, "Voice Actor", "Voix expressives (WAV 48 kHz / 24 bits) qui fixent le rythme des plans", "Génération"),
    ("video_generator", 9, "Video Generator", "Images clés puis animation image→vidéo (GPU), 24-30 i/s", "Génération"),
    ("sound_designer", 10, "Sound Designer", "Musique, bruitages, ambiances", "Génération"),
    ("video_editor", 11, "Video Editor", "Montage FFmpeg, sous-titres, export MP4", "Génération"),
    ("quality_supervisor", 12, "Quality Supervisor", "Contrôle qualité, score, corrections", "Supervision"),
]
KEYS = [a[0] for a in AGENTS]
STAGE_ORDER = KEYS[:11]
STAGE_NAME = {a[0]: a[2] for a in AGENTS}

FORMATS = {"16:9": (16, 9), "9:16": (9, 16), "1:1": (1, 1)}
def resolution(fmt: str, quality: str):
    big = quality != "draft"
    w, h = {"16:9": (1280, 720) if big else (640, 360), "9:16": (720, 1280) if big else (360, 640), "1:1": (720, 720) if big else (480, 480)}[fmt]
    return w, h

class NeedsValidation(Exception):
    """Un agent a terminé une étape intermédiaire et attend la validation humaine (images clés) : le workflow s'arrête sans erreur."""
    def __init__(self, kind: str): super().__init__(kind); self.kind = kind


class Ctx:
    """Fourni à chaque agent. Toutes les écritures passent par ici pour rester cohérentes (DB + SSE + logs)."""
    def __init__(self, pid: str):
        self.pid = pid; self.agent = ""; self.cancel = False

    # --- état projet
    def project(self, db: Session) -> Project: return db.get(Project, self.pid)
    def get(self, key, default=None):
        with SessionLocal() as db: return (self.project(db).state or {}).get(key, default)
    def put(self, **kv):
        with SessionLocal() as db:
            p = self.project(db); st = dict(p.state or {}); st.update(kv); p.state = st; db.commit()
    def params(self) -> dict:
        with SessionLocal() as db:
            p = self.project(db)
            return dict(name=p.name, prompt=p.prompt, style=p.style, duration=p.duration, format=p.format, lang=p.lang, voice=p.voice, quality=p.quality)
    def dir(self, *sub): return storage.pdir(self.pid, *sub)

    # --- journal / événements
    def log(self, msg, level="info", agent=None):
        agent = agent if agent is not None else self.agent
        getattr(log, "warning" if level == "warn" else level if level in ("info", "error") else "info")(f"[{agent}] {msg}", extra={"agent": agent})
        with SessionLocal() as db:
            e = LogEntry(project_id=self.pid, level=level, agent=agent, message=str(msg)[:4000]); db.add(e); db.commit()
            broker.publish(self.pid, "log", {"id": e.id, "ts": e.ts.isoformat(), "level": level, "agent": agent, "message": e.message})

    def agent_update(self, agent=None, **kw):
        agent = agent or self.agent
        with SessionLocal() as db:
            r = db.query(AgentRun).filter_by(project_id=self.pid, agent=agent).first()
            if not r: r = AgentRun(project_id=self.pid, agent=agent); db.add(r)
            for k, v in kw.items(): setattr(r, k, v)
            db.commit(); broker.publish(self.pid, "agent", agent_dict(r))

    def progress(self, pct: float, **kw): self.agent_update(progress=int(max(0, min(100, pct))), **kw)

    def project_update(self, **kw):
        with SessionLocal() as db:
            p = self.project(db)
            for k, v in kw.items(): setattr(p, k, v)
            db.commit(); broker.publish(self.pid, "project", {"id": p.id, "status": p.status, "stage": p.stage, "score": p.score, "error": p.error})

    # --- assets
    def add_asset(self, kind, name, path, meta=None, replace_key=None) -> Asset:
        with SessionLocal() as db:
            if replace_key:  # un même (kind, meta.key) remplace l'ancienne version (régénération)
                for a in db.query(Asset).filter_by(project_id=self.pid, kind=kind).all():
                    if (a.meta or {}).get("key") == replace_key: db.delete(a)
            from pathlib import Path
            p = Path(path)
            a = Asset(project_id=self.pid, kind=kind, name=name, path=storage.rel(p), mime=storage.mime(p), size=p.stat().st_size, meta={**(meta or {}), **({"key": replace_key} if replace_key else {})})
            db.add(a); db.commit()
            broker.publish(self.pid, "asset", asset_dict(a)); return a

def agent_dict(r: AgentRun) -> dict:
    meta = next((a for a in AGENTS if a[0] == r.agent), None)
    return {"agent": r.agent, "number": meta[1] if meta else 0, "name": meta[2] if meta else r.agent, "mission": meta[3] if meta else "", "group": meta[4] if meta else "",
            "status": r.status, "progress": r.progress, "attempts": r.attempts, "score": r.score, "result": r.result or {}, "error": r.error, "updated_at": r.updated_at.isoformat() if r.updated_at else None}

def asset_dict(a: Asset) -> dict:
    return {"id": a.id, "project_id": a.project_id, "kind": a.kind, "name": a.name, "mime": a.mime, "size": a.size, "meta": a.meta or {}, "created_at": a.created_at.isoformat()}

def words(text: str): return re.findall(r"[\wÀ-ÿ'’-]+", text, flags=re.U)
def est_seconds(text: str, lang="fr") -> float: return max(1.2, len(words(text)) / 2.6 + 0.4)   # ≈ 156 mots/min (volontairement prudent ; v18m : plus de ralenti sur un plan parlé, la dernière image est tenue)
