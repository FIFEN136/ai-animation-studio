import asyncio, json, logging, os, shutil, time
from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session
from .. import settings_store, storage, llm
from ..agents.common import AGENTS, STAGE_ORDER, STAGE_NAME, KEYS, Ctx, agent_dict, asset_dict
from ..events import broker
from ..models import Asset, AgentRun, LogEntry, Project, User, uid
from ..runner import runner
from ..security import current_user, get_db, hash_password, make_token, verify_password

log = logging.getLogger("api")
r = APIRouter(prefix="/api")

# ---------- schémas ----------
class RegisterIn(BaseModel):
    email: str = Field(min_length=5, max_length=200); password: str = Field(min_length=6, max_length=200); name: str = ""
class LoginIn(BaseModel): email: str; password: str
class ProjectIn(BaseModel):
    name: str = Field(min_length=1, max_length=200); prompt: str = Field(min_length=10, max_length=8000)
    style: str = "3d"; duration: int = Field(30, ge=10, le=300); format: str = "16:9"; lang: str = "fr"; voice: str = "auto"; quality: str = "draft"; validate_script: bool = True
class ActionIn(BaseModel):
    action: str; stage: str = ""; feedback: str = ""; shots: list[str] = []; decors: list[str] = []; reason: str = ""
class OrderIn(BaseModel): order: list[str]
class StateIn(BaseModel):
    story: dict | None = None; character_notes: dict | None = None
class ClientLog(BaseModel):
    level: str = "error"; message: str; stack: str = ""; url: str = ""

def pdict(p: Project, full=False, db: Session | None = None) -> dict:
    d = {"id": p.id, "name": p.name, "prompt": p.prompt, "style": p.style, "duration": p.duration, "format": p.format, "lang": p.lang, "voice": p.voice, "quality": p.quality, "validate_script": p.validate_script,
         "status": p.status, "stage": p.stage, "score": p.score, "error": p.error, "created_at": p.created_at.isoformat(), "updated_at": p.updated_at.isoformat(), "running": runner.is_running(p.id)}
    if db is not None:
        t = db.query(Asset).filter(Asset.project_id == p.id, Asset.kind.in_(["storyboard", "character"])).order_by(Asset.kind.desc(), Asset.created_at).first()
        f = db.query(Asset).filter_by(project_id=p.id, kind="final").first(); d["thumb"] = t.id if t else None; d["final_asset"] = f.id if f else None
    if full: d["state"] = p.state or {}
    return d

def own(db: Session, pid: str, u: User) -> Project:
    p = db.get(Project, pid)
    if not p or p.user_id != u.id: raise HTTPException(404, "Projet introuvable")
    return p

# ---------- santé / client log ----------
@r.get("/health")
def health():
    s = settings_store.get_all(); import shutil as sh
    return {"ok": True, "gpu_backend": s["gpu_backend"], "llm": llm.available(), "ffmpeg": bool(sh.which("ffmpeg")), "time": time.time()}

@r.post("/client-log")
def client_log(b: ClientLog, request: Request):
    logging.getLogger("frontend").log(logging.ERROR if b.level == "error" else logging.WARNING, "%s | %s | %s", b.message, b.url, b.stack[:1500]); return {"ok": True}

# ---------- auth ----------
@r.post("/auth/register")
def register(b: RegisterIn, db: Session = Depends(get_db)):
    email = b.email.strip().lower()
    if "@" not in email: raise HTTPException(422, "Adresse e-mail invalide")
    if db.query(User).filter_by(email=email).first(): raise HTTPException(409, "Un compte existe déjà avec cette adresse")
    u = User(email=email, name=b.name or email.split("@")[0], password_hash=hash_password(b.password)); db.add(u); db.commit()
    log.info("Nouvel utilisateur %s", u.id); return {"token": make_token(u.id), "user": {"id": u.id, "email": u.email, "name": u.name}}

@r.post("/auth/login")
def login(b: LoginIn, db: Session = Depends(get_db)):
    u = db.query(User).filter_by(email=b.email.strip().lower()).first()
    if not u or not verify_password(b.password, u.password_hash):
        log.warning("Échec de connexion pour %s", b.email); raise HTTPException(401, "E-mail ou mot de passe incorrect")
    return {"token": make_token(u.id), "user": {"id": u.id, "email": u.email, "name": u.name}}

@r.get("/auth/me")
def me(u: User = Depends(current_user)): return {"id": u.id, "email": u.email, "name": u.name}

# ---------- tableau de bord ----------
@r.get("/stats")
def stats(u: User = Depends(current_user), db: Session = Depends(get_db)):
    q = db.query(Project).filter_by(user_id=u.id); rows = q.all()
    c = lambda *s: sum(1 for p in rows if p.status in s)
    recent = q.order_by(Project.updated_at.desc()).limit(6).all()
    return {"total": len(rows), "done": c("done"), "running": c("running"), "awaiting": c("awaiting"), "errors": c("error", "interrupted"), "recent": [pdict(p, db=db) for p in recent]}

# ---------- projets ----------
@r.get("/projects")
def list_projects(u: User = Depends(current_user), db: Session = Depends(get_db)):
    return [pdict(p, db=db) for p in db.query(Project).filter_by(user_id=u.id).order_by(Project.updated_at.desc()).all()]

@r.post("/projects")
def create_project(b: ProjectIn, u: User = Depends(current_user), db: Session = Depends(get_db)):
    if b.format not in ("16:9", "9:16", "1:1"): raise HTTPException(422, "Format invalide")
    p = Project(user_id=u.id, **b.model_dump()); db.add(p); db.commit()
    for k in KEYS: db.add(AgentRun(project_id=p.id, agent=k))
    db.commit(); log.info("Projet %s créé : %s", p.id, p.name); return pdict(p, True, db)

@r.get("/projects/{pid}")
def get_project(pid: str, u: User = Depends(current_user), db: Session = Depends(get_db)): return pdict(own(db, pid, u), True, db)

@r.delete("/projects/{pid}")
def delete_project(pid: str, u: User = Depends(current_user), db: Session = Depends(get_db)):
    p = own(db, pid, u)
    if runner.is_running(pid): raise HTTPException(409, "Génération en cours : interrompez-la d'abord")
    for M in (Asset, AgentRun): db.query(M).filter_by(project_id=pid).delete()
    db.query(LogEntry).filter_by(project_id=pid).delete(); db.delete(p); db.commit(); storage.purge(pid); return {"ok": True}

@r.get("/projects/{pid}/agents")
def project_agents(pid: str, u: User = Depends(current_user), db: Session = Depends(get_db)):
    own(db, pid, u); rows = {x.agent: x for x in db.query(AgentRun).filter_by(project_id=pid)}
    return [agent_dict(rows[k]) if k in rows else {"agent": k, "number": a[1], "name": a[2], "mission": a[3], "group": a[4], "status": "waiting", "progress": 0, "attempts": 0, "score": 0, "result": {}, "error": "", "updated_at": None} for k, a in ((a[0], a) for a in AGENTS)]

@r.get("/projects/{pid}/logs")
def project_logs(pid: str, limit: int = 300, u: User = Depends(current_user), db: Session = Depends(get_db)):
    own(db, pid, u); rows = db.query(LogEntry).filter_by(project_id=pid).order_by(LogEntry.id.desc()).limit(limit).all()
    return [{"id": e.id, "ts": e.ts.isoformat(), "level": e.level, "agent": e.agent, "message": e.message} for e in reversed(rows)]

@r.get("/projects/{pid}/assets")
def project_assets(pid: str, u: User = Depends(current_user), db: Session = Depends(get_db)):
    own(db, pid, u); return [asset_dict(a) for a in db.query(Asset).filter_by(project_id=pid).order_by(Asset.created_at)]

# ---------- actions de workflow ----------
def start_or_409(pid, **kw):
    try: runner.start(pid, **kw)
    except RuntimeError as e: raise HTTPException(409, str(e))

@r.post("/projects/{pid}/generate")
def generate(pid: str, u: User = Depends(current_user), db: Session = Depends(get_db)):
    p = own(db, pid, u); p.state = {}; db.commit()
    for M in (Asset,): db.query(M).filter_by(project_id=pid).delete()
    db.commit(); start_or_409(pid, start_at="story_writer"); return pdict(db.get(Project, pid), db=db)

@r.post("/projects/{pid}/action")
def action(pid: str, b: ActionIn, u: User = Depends(current_user), db: Session = Depends(get_db)):
    p = own(db, pid, u); st = p.state or {}; aw = st.get("awaiting") or {}
    if runner.is_running(pid) and b.action != "cancel": raise HTTPException(409, "Une génération est déjà en cours")
    if b.action == "cancel":
        runner.cancel(pid); return {"ok": True}
    if b.action == "validate_script":
        if aw.get("kind") != "script": raise HTTPException(409, "Aucun scénario en attente de validation")
        start_or_409(pid, start_at="character_designer", skip_pause=True)
    elif b.action == "validate_keyframes":      # v18k : validation humaine des images clés ; une image refusée se refait seule (les autres restent en cache)
        if aw.get("kind") != "keyframes": raise HTTPException(409, "Aucune image clé en attente de validation")
        ids = {s["id"] for s in (st.get("shots") or [])}; bad = [x for x in b.shots if x in ids]
        c = Ctx(pid)
        if b.decors:      # v18m : décor mal fait (ex. café fermé au lieu d'une terrasse) : le décor est refait, puis seules les images clés qui l'utilisent changent
            c = Ctx(pid); fr = dict(st.get("flag_runs") or {}); keys = {e["key"] for e in (st.get("environments") or [])}
            for k_ in b.decors:
                if k_ in keys: fr["e_" + k_] = fr.get("e_" + k_, 0) + 1
            c.put(flag_runs=fr, kf_ok=False); c.log(f"Décor refusé par vous : {', '.join(b.decors)} — le décor est refait ; seules les images clés qui l'utilisent seront refaites.", "info", "environment_designer")
            start_or_409(pid, start_at="environment_designer", skip_pause=True, feedback=b.reason)
        elif bad:
            fr = dict(st.get("flag_runs") or {})
            for x in bad: fr["k_" + x] = fr.get("k_" + x, 0) + 1
            c.put(flag_runs=fr, kf_ok=False)
            c.log(f"Images clés refusées par vous : {', '.join(bad)}" + (f" ({b.reason})" if b.reason else "") + " — seules ces images sont refaites, les autres restent en cache.", "info", "video_generator")
        else:
            c.put(kf_ok=True); c.log("Images clés validées : lancement des clips.", "info", "video_generator")
        if not b.decors: start_or_409(pid, start_at="video_generator", skip_pause=True, feedback=b.reason if bad else "")
    elif b.action == "accept":      # validation humaine : on accepte le livrable tel quel et on continue
        stage = aw.get("stage") or p.stage
        if stage not in STAGE_ORDER: raise HTTPException(409, "Étape inconnue")
        i = STAGE_ORDER.index(stage); Ctx(pid).log(f"Validation humaine : {STAGE_NAME[stage]} accepté malgré le score.", "warn", "quality_supervisor")
        Ctx(pid).agent_update(stage, status="done", progress=100)
        if i + 1 >= len(STAGE_ORDER):
            Ctx(pid).put(awaiting=None); Ctx(pid).project_update(status="done", stage="done")
        else: start_or_409(pid, start_at=STAGE_ORDER[i + 1], skip_pause=True)
    elif b.action in ("retry", "regenerate"):
        stage = b.stage or aw.get("stage") or p.stage or "story_writer"
        if stage not in STAGE_ORDER: raise HTTPException(422, "Étape inconnue")
        first_files = "character_designer"      # après le nettoyage (seule la vidéo finale est gardée) il faut régénérer les fichiers intermédiaires : les résultats GPU sont en cache, aucune heure Kaggle perdue
        if (p.state or {}).get("cleaned") and stage in STAGE_ORDER and first_files in STAGE_ORDER and STAGE_ORDER.index(stage) > STAGE_ORDER.index(first_files):
            Ctx(pid).log(f"Fichiers intermédiaires supprimés : « {STAGE_NAME[stage]} » repart de « {STAGE_NAME[first_files]} » (cache GPU réutilisé).", "info"); Ctx(pid).put(cleaned=False); stage = first_files
        if stage == "video_generator": Ctx(pid).put(kf_ok=False)
        start_or_409(pid, start_at=stage, feedback=b.feedback, skip_pause=stage != "story_writer" and stage != "script_doctor" and stage != "director")
    elif b.action == "resume":
        stage = p.stage if p.stage in STAGE_ORDER else "story_writer"; start_or_409(pid, start_at=stage, feedback=b.feedback)
    else: raise HTTPException(422, "Action inconnue")
    return pdict(db.get(Project, pid), db=db)

@r.patch("/projects/{pid}/state")
def edit_state(pid: str, b: StateIn, u: User = Depends(current_user), db: Session = Depends(get_db)):
    p = own(db, pid, u)
    if runner.is_running(pid): raise HTTPException(409, "Modification impossible pendant la génération")
    st = dict(p.state or {})
    if b.story is not None:
        if not isinstance(b.story.get("scenes"), list) or not b.story["scenes"]: raise HTTPException(422, "Le scénario doit contenir des scènes")
        if (st.get("story") or {}).get("source") == "scénario fourni":      # on garde les plans du scénario écrit ; seules les répliques modifiées sont reportées dedans
            old = {sc["id"]: sc for sc in st["story"]["scenes"]}
            for sc in b.story["scenes"]:
                if sc.get("id") in old and not sc.get("plans"): sc["plans"] = old[sc["id"]].get("plans", [])
            b.story["source"] = "scénario fourni"
            from ..agents import screenplay as _sp; _sp.sync_plans(b.story)
        st["story"] = b.story
    if b.character_notes:
        cs = [dict(c) for c in st.get("characters", [])]
        for c in cs:
            if c["name"] in b.character_notes: c["particularities"] = b.character_notes[c["name"]]; c["description_en"] = c["description_en"].split(" | ")[0] + " | " + b.character_notes[c["name"]]
        st["characters"] = cs
    p.state = st; db.commit(); Ctx(pid).log("Modifications enregistrées par l'utilisateur", "info", ""); return pdict(p, True, db)

@r.put("/projects/{pid}/order")
def set_order(pid: str, b: OrderIn, u: User = Depends(current_user), db: Session = Depends(get_db)):
    p = own(db, pid, u); ids = {s["id"] for s in (p.state or {}).get("shots", [])}
    if set(b.order) != ids: raise HTTPException(422, "L'ordre doit contenir tous les plans")
    st = dict(p.state); st["order"] = b.order; p.state = st; db.commit()
    Ctx(pid).log("Nouvel ordre des plans, remontage…")
    if st.get("cleaned"): Ctx(pid).log("Fichiers intermédiaires supprimés : régénération depuis les personnages (cache GPU réutilisé), puis montage.", "info"); Ctx(pid).put(cleaned=False); start_or_409(pid, start_at="character_designer", skip_pause=True)
    else: start_or_409(pid, start_at="video_editor", stop_after="video_editor"); return pdict(db.get(Project, pid), db=db)

@r.get("/projects/{pid}/download")
def download(pid: str, u: User = Depends(current_user), db: Session = Depends(get_db)):
    p = own(db, pid, u); a = db.query(Asset).filter_by(project_id=pid, kind="final").first()
    if not a: raise HTTPException(404, "La vidéo finale n'est pas encore disponible")
    return FileResponse(storage.absp(a.path), media_type="video/mp4", filename=f"{''.join(c if c.isalnum() or c in '-_' else '_' for c in p.name)}.mp4")

# ---------- bibliothèque ----------
@r.get("/assets")
def library(kind: str = "", project_id: str = "", q: str = "", u: User = Depends(current_user), db: Session = Depends(get_db)):
    ids = [p.id for p in db.query(Project).filter_by(user_id=u.id)]; names = {p.id: p.name for p in db.query(Project).filter_by(user_id=u.id)}
    qq = db.query(Asset).filter(Asset.project_id.in_(ids)) if ids else db.query(Asset).filter(False)
    if kind: qq = qq.filter(Asset.kind == kind)
    if project_id: qq = qq.filter(Asset.project_id == project_id)
    if q: qq = qq.filter(Asset.name.ilike(f"%{q}%"))
    return [{**asset_dict(a), "project_name": names.get(a.project_id, "")} for a in qq.order_by(Asset.created_at.desc()).limit(500)]

@r.get("/assets/{aid}/file")
def asset_file(aid: str, dl: int = 0, u: User = Depends(current_user), db: Session = Depends(get_db)):
    a = db.get(Asset, aid)
    if not a: raise HTTPException(404, "Fichier introuvable")
    own(db, a.project_id, u); f = storage.absp(a.path)
    if not f.exists(): raise HTTPException(404, "Fichier absent du stockage")
    return FileResponse(f, media_type=a.mime, filename=Path(a.path).name if dl else None, content_disposition_type="attachment" if dl else "inline")

# ---------- temps réel (SSE) ----------
@r.get("/projects/{pid}/events")
async def events(pid: str, request: Request, u: User = Depends(current_user), db: Session = Depends(get_db)):
    p = own(db, pid, u); broker.bind(asyncio.get_running_loop()); q = broker.subscribe(pid)
    snap = {"project": pdict(p, db=db), "agents": project_agents(pid, u, db)}
    async def gen():
        try:
            yield "event: snapshot\ndata: " + json.dumps(snap, default=str) + "\n\n"
            while True:
                if await request.is_disconnected(): break
                try: msg = await asyncio.wait_for(q.get(), 15); yield f"data: {msg}\n\n"
                except asyncio.TimeoutError: yield ": keepalive\n\n"
        finally: broker.unsubscribe(pid, q)
    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

# ---------- paramètres ----------
@r.get("/settings")
def get_settings(u: User = Depends(current_user)):
    out = settings_store.get_all(); k = out.get("llm_api_key", "")
    if k: out["llm_api_key"] = "••••••••" + k[-4:]      # la clé n'est jamais renvoyée en clair
    return out

@r.put("/settings")
def put_settings(b: dict, u: User = Depends(current_user)):
    if str(b.get("llm_api_key", "")).startswith("•"): b = {k: v for k, v in b.items() if k != "llm_api_key"}      # valeur masquée renvoyée telle quelle : on garde la clé
    settings_store.put(b); log.info("Paramètres mis à jour par %s : %s", u.id, list(b)); return get_settings(u)

@r.post("/settings/test")
def test_settings(u: User = Depends(current_user)):
    from ..media import kaggle as kg; import shutil as sh
    s = settings_store.get_all(); return {"ollama": llm.available(), "ollama_model": s["ollama_model"], "ffmpeg": bool(sh.which("ffmpeg")), "piper": bool(sh.which("piper")),
                                         "llm_remote": llm.test_remote(), "llm_used": llm.using(), "kaggle_cli": bool(sh.which(kg.KAGGLE_BIN)), "kaggle_user": kg.kaggle_user(), "gpu_backend": s["gpu_backend"]}


_gpu_test = {"state": "idle", "log": [], "report": None, "error": ""}
@r.post("/settings/test-gpu")
def test_gpu(u: User = Depends(current_user)):
    """Test de bout en bout de la chaîne Kaggle (dataset -> notebook GPU -> résultats), sans générer de média."""
    import threading
    from ..media import kaggle as kg
    if _gpu_test["state"] == "running": return _gpu_test
    _gpu_test.update(state="running", log=[], report=None, error="")
    class T:
        def __init__(self): self.d = __import__("app.config", fromlist=["STORAGE"]).STORAGE / "gpu_selftest"
        def dir(self, *sub): p = self.d.joinpath(*sub); p.mkdir(parents=True, exist_ok=True); return p
        def log(self, m, *a, **k): _gpu_test["log"].append(str(m)); log.info("[gpu-test] %s", m)
    def work():
        try:
            res = kg.KaggleBackend()._batch(T(), "selftest", [{"id": "selftest"}], 30)
            _gpu_test.update(state="done", report=json.loads((res / "selftest.json").read_text()))
        except Exception as e:
            log.exception("test GPU"); _gpu_test.update(state="error", error=str(e)[:800])
    threading.Thread(target=work, daemon=True).start(); return _gpu_test

@r.get("/settings/test-gpu")
def test_gpu_status(u: User = Depends(current_user)): return _gpu_test


@r.get("/diagnostic")
def diagnostic(project_id: str = "", u: User = Depends(current_user), db: Session = Depends(get_db)):
    """Rapport unique à envoyer pour le support : réglages (sans secrets), outils, erreurs récentes du projet et du journal."""
    import platform, shutil as sh
    from ..config import STORAGE
    from ..media import kaggle as kg
    s = {k: v for k, v in settings_store.get_all().items() if "key" not in k.lower() and "secret" not in k.lower()}
    out = [f"AI Animation Studio — diagnostic {time.strftime('%Y-%m-%d %H:%M:%S')}", f"Python {platform.python_version()} / {platform.system()}", f"Réglages : {json.dumps(s, ensure_ascii=False)}",
           f"Outils : ffmpeg={bool(sh.which('ffmpeg'))} kaggle={bool(sh.which(kg.KAGGLE_BIN))} compte={kg.kaggle_user()} ollama={llm.available()}", f"Corrections Kaggle apprises : {kg.LEARNED}"]
    if project_id:
        p = own(db, project_id, u); out.append(f"\nProjet {p.name} : statut={p.status} étape={p.stage} erreur={p.error}")
        for a in db.query(AgentRun).filter(AgentRun.project_id == project_id).all(): out.append(f"  agent {a.agent}: {a.status} essais={a.attempts} score={a.score} {('ERREUR ' + a.error) if a.error else ''}")
        rows = db.query(LogEntry).filter(LogEntry.project_id == project_id, LogEntry.level.in_(["warn", "error"])).order_by(LogEntry.id.desc()).limit(40).all()
        out.append("\nAvertissements/erreurs récents :"); out += [f"  [{x.agent}] {x.message[:900]}" for x in reversed(rows)]
    lg = STORAGE / "logs" / "app.log"
    if lg.exists():
        keep = [l for l in lg.read_text(errors="ignore").splitlines()[-1500:] if any(k in l for k in ("ERROR", "WARNING", "kaggle", "Traceback", "Error"))]
        out.append("\nJournal serveur (extraits) :"); out += keep[-80:]
    return {"text": "\n".join(out)}


@r.post("/kaggle/stop")
def kaggle_stop(u: User = Depends(current_user)):
    """Supprime tous les notebooks/datasets AIAS du compte Kaggle (libère les sessions GPU)."""
    from ..media import kaggle as kg
    from ..runner import runner
    for pid in list(runner.running): runner.cancel(pid)          # les générations en cours sont annulées : rien ne relance Kaggle derrière
    done = kg.stop_all(); log.info("Arrêt Kaggle demandé par %s : %s", u.id, done); return {"stopped": done}


@r.get("/kaggle/usage")
def kaggle_usage(u: User = Depends(current_user)):
    from ..media import kaggle as kg
    return kg.usage_week()
