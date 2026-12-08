"""Moteur GPU gratuit : chaque lot (images / clips / voix) est envoyé à Kaggle comme dataset, un notebook GPU le traite, les résultats reviennent dans le stockage."""
import hashlib, json, logging, os, re, shutil, subprocess, threading, time, uuid, zipfile
from pathlib import Path
from .. import settings_store
from ..config import KAGGLE_BIN, POLL_SECONDS, ROOT
from .base import MediaBackend

log = logging.getLogger("media.kaggle")
NOTEBOOK = Path(os.environ.get("AIAS_WORKER_NOTEBOOK", ROOT / "kaggle" / "aias_gpu_worker.ipynb"))

def kg(*args, timeout=900):
    r = subprocess.run([KAGGLE_BIN, *args], capture_output=True, text=True, timeout=timeout)
    out = (r.stdout or "") + (r.stderr or "")
    log.info("kaggle %s -> code %s : %s", " ".join(args[:2]), r.returncode, out.strip()[-300:])
    return r.returncode, out

def kaggle_user() -> str | None:
    u = settings_store.get("kaggle_user") or os.environ.get("KAGGLE_USERNAME")
    if u: return u
    try: return json.loads((Path.home() / ".kaggle" / "kaggle.json").read_text())["username"]
    except Exception: pass
    try:  # clients récents (jeton d'accès) : l'identifiant vient de la configuration du CLI
        rc, out = kg("config", "view", timeout=30); m = re.search(r"username\W+(\S+)", out)
        return m.group(1) if rc == 0 and m else None
    except Exception: return None

_LOCK = threading.Lock()        # un seul lot Kaggle à la fois (quota : 2 sessions GPU simultanées)
TERMINAL = ("COMPLETE", "ERROR", "CANCELED", "CANCELLED", "CANCEL_ACKNOWLEDGED")

DUAL_GPU = False      # décision utilisateur (v18g) : l'application tourne TOUJOURS sur un seul GPU Kaggle (le 2e GPU allongeait les lots de ~10 min)

class Fatal(RuntimeError):
    """Erreur qu'un nouvel essai identique ne corrigera pas (configuration, notebook en erreur, délai). `detail` = trace complète."""
    def __init__(self, msg, detail=""): super().__init__(msg); self.detail = detail or msg

class QueueTimeout(Fatal):
    """Kaggle n'a attribué aucun GPU pendant très longtemps : inutile de réessayer tout de suite (une nouvelle soumission repart au fond de la file)."""
    no_retry = True
QUEUE_MAX_MIN = int(os.environ.get("AIAS_QUEUE_MAX_MIN", "120"))      # attente maximale d'un GPU (la file ne consomme aucune heure GPU)

FALLBACK_VIDEO = "Wan-AI/Wan2.1-T2V-1.3B-Diffusers"
# Corrections automatiques : (motif dans la trace du notebook) -> options imposées au notebook à l'essai suivant
AUTOFIX = [
    (r"\bKilled\b|SIGKILL|bad_alloc|Cannot allocate memory|2e GPU : ", {"single_gpu": True}),      # mémoire machine saturée par deux modèles en parallèle : un seul GPU
    (r"out of memory|OutOfMemory|CUDA error", {"low_vram": True}),
    (r"ip_adapter|IPAdapter|image_encoder|image_embeds|ip-adapter", {"ip_adapter": False}),
    (r"coqui|xtts|TTS\.api|espeak|speaker", {"tts_engine": "piper"}),
    (r"rife|esrgan|vulkan|minterpolate", {"post_interpolate": False, "post_upscale": False}),
    (r"wav2lip|Wav2Lip|librosa|s3fd", {"lipsync": "none"}),
    (r"Wan|num_frames|WanPipeline|AutoencoderKLWan|flash_attn", {"video_model": FALLBACK_VIDEO, "low_vram": True}),
]
def _usage_file(): from ..config import STORAGE; return STORAGE / "gpu_usage.json"
def usage_add(kind: str, seconds: float):
    f = _usage_file()
    try: rows = json.loads(f.read_text()) if f.exists() else []
    except Exception: rows = []
    rows.append({"ts": time.time(), "kind": kind, "seconds": round(seconds)}); f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps([r for r in rows if r["ts"] > time.time() - 30 * 86400]))
def usage_week() -> dict:
    """Heures GPU consommées par cette application sur 7 jours glissants (estimation : le compteur officiel est sur kaggle.com)."""
    from .. import settings_store
    f = _usage_file()
    try: rows = json.loads(f.read_text()) if f.exists() else []
    except Exception: rows = []
    wk = [r for r in rows if r["ts"] > time.time() - 7 * 86400]
    try: budget = float(settings_store.get("gpu_budget_hours") or 30)
    except Exception: budget = 30.0
    return {"used_h": round(sum(r["seconds"] for r in wk) / 3600, 2), "budget_h": budget, "jobs": wk[-15:]}

CACHE_VERSION = "9"   # v2 : invalide les résultats produits avant la correction des fichiers de référence manquants
def _fhash(path) -> str:
    try: return hashlib.sha1(Path(path).read_bytes()).hexdigest()[:16]
    except Exception: return "-"

ACTIVE: dict = {}    # lots en cours de cette application : {slug: user} (supprimés à l'arrêt de l'application)
LEARNED: dict = {}   # corrections déjà apprises pendant cette session : appliquées d'emblée aux lots suivants

def autofix(trace: str, opts: dict) -> dict:
    """Premier remède pas encore appliqué qui correspond à la trace ; {} si rien de nouveau à tenter."""
    if re.search(r"FileNotFoundError|No such file", trace): return {}   # fichier manquant = bug de l'application : aucun réglage ne le corrige
    for pat, fix in AUTOFIX:
        if re.search(pat, trace, re.I) and any(opts.get(k) != v for k, v in fix.items()): return fix
    return {}

def extract_error(o: Path) -> str:
    """Trace réelle de l'échec : manifeste d'erreur du notebook, sinon journal Kaggle (JSON de flux) nettoyé du bruit nbconvert."""
    mf = o / "results" / "manifest.json"
    if mf.exists():
        try:
            m = json.loads(mf.read_text()); 
            if m.get("error"): return m["error"]
        except Exception: pass
    for lg in o.glob("*.log"):
        txt = lg.read_text(errors="ignore")
        try: data = "".join(e.get("data", "") for e in json.loads(txt))
        except Exception: data = txt
        i = data.rfind("Traceback (most recent call last)")
        if i >= 0: return data[i:i + 2500].split("[NbConvertApp]")[0].strip()
        keep = [l for l in data.splitlines() if l.strip() and "NbConvert" not in l and "re.sub" not in l]
        return "\n".join(keep[-25:])[-2000:]
    return ""

def short_error(trace: str) -> str:
    lines = [l for l in trace.strip().splitlines() if l.strip()]
    return lines[-1][:300] if lines else "erreur inconnue"

def kernel_status(ref: str) -> str:
    rc, out = kg("kernels", "status", ref, timeout=120)
    m = re.search(r'status "?(?:KernelWorkerStatus\.)?([A-Za-z_]+)"?', out)
    return (m.group(1) if m else "").upper() if rc == 0 else "UNREACHABLE"

def delete_job(user: str, slug: str):
    """Supprime le notebook et le dataset d'un lot (au mieux : une erreur de suppression n'arrête jamais le travail)."""
    kg("kernels", "delete", f"{user}/{slug}-run", "-y", timeout=120); kg("datasets", "delete", f"{user}/{slug}", "-y", timeout=120)

def my_aias_slugs(user: str) -> list[str]:
    rc, out = kg("kernels", "list", "-m", "-s", "aias-", "--csv", "--page-size", "100", timeout=120)
    return sorted({l.split(",")[0].split("/", 1)[1][:-4] for l in out.splitlines() if l.startswith(f"{user}/aias-") and l.split(",")[0].endswith("-run")}) if rc == 0 else []

_STOP_AT = 0.0      # instant du dernier « Arrêter Kaggle » : tout lot commencé avant est abandonné SANS nouvel essai

def stop_all(user: str | None = None) -> list[str]:
    """Supprime TOUS les lots AIAS du compte (notebooks + datasets), y compris ceux qui tournent : rien ne reste actif après l'application."""
    global _STOP_AT
    _STOP_AT = time.time(); user = user or kaggle_user(); done = []
    if not user or not shutil.which(KAGGLE_BIN): return done
    for slug in my_aias_slugs(user): delete_job(user, slug); done.append(slug)
    ACTIVE.clear(); return done

def stop_active():
    """Appelé à l'arrêt de l'application : supprime les lots lancés par cette instance."""
    for slug, user in list(ACTIVE.items()):
        try: delete_job(user, slug)
        except Exception: log.exception("arrêt : suppression de %s impossible", slug)
    ACTIVE.clear()

def _cancelled(ctx) -> bool:
    try:
        from ..runner import runner
        return bool(getattr(ctx, "pid", None) and runner.is_cancelled(ctx.pid))
    except Exception: return False

def cleanup_old(ctx, user: str, wait_min: int = 90):      # v18m : 90 min (avant 25) : un ancien lot qui tourne encore finit presque toujours ; abandonner = 6 plans de secours en zoom
    """Avant tout nouveau lot : supprime les anciens lots AIAS terminés/orphelins et attend ceux qui tournent encore (sinon Kaggle refuse : 2 sessions GPU max)."""
    t0 = time.time()
    while True:
        active = []
        for slug in my_aias_slugs(user):
            st = kernel_status(f"{user}/{slug}-run")
            if st in TERMINAL or st in ("UNREACHABLE", ""): delete_job(user, slug); ctx.log(f"Kaggle : ancien lot {slug} supprimé ({st or 'sans état'})")
            else: active.append((slug, st))
        if not active: return
        if time.time() - t0 > wait_min * 60:
            raise Fatal(f"Des lots AIAS tournent encore sur Kaggle ({', '.join(a for a, _ in active)}). Attendez leur fin ou arrêtez-les sur kaggle.com → Your Work → Sessions.")
        ctx.log(f"Kaggle : {len(active)} ancien(s) lot(s) encore actif(s) ({active[0][1]}), attente avant de lancer le nouveau…", "warn"); time.sleep(max(POLL_SECONDS, 0.05) * 2)

class KaggleBackend(MediaBackend):
    name = "kaggle"
    def describe(self): return f"GPU Kaggle ({settings_store.get('kaggle_video_model')})"

    def _batch(self, ctx, kind: str, items: list[dict], timeout_min=150, attempts=3) -> Path:
        """Un lot à la fois ; nettoyage des anciens lots ; nouvel essai automatique si l'infrastructure Kaggle a échoué."""
        import copy
        user = kaggle_user()
        if not shutil.which(KAGGLE_BIN): raise Fatal("Client Kaggle absent (pip install kaggle)")
        if not user: raise Fatal("Compte Kaggle non configuré (Paramètres ou ~/.kaggle/kaggle.json)")
        if not NOTEBOOK.exists(): raise Fatal(f"Notebook GPU introuvable : {NOTEBOOK}")
        with _LOCK:
            last = None; opts = dict(LEARNED); began = time.time()
            for n in range(1, attempts + 1):
                if _STOP_AT >= began: raise Fatal("Arrêt Kaggle demandé : lot annulé (aucun nouvel essai)")
                try:
                    cleanup_old(ctx, user)
                    return self._run_once(ctx, user, kind, copy.deepcopy(items), timeout_min, opts)
                except Fatal as e:
                    if _STOP_AT >= began: raise Fatal("Arrêt Kaggle demandé : lot annulé (aucun nouvel essai)")
                    if "CANCEL" in str(e)[:120].upper() and n < attempts:      # Kaggle a annulé le notebook de lui-même (pas l'arrêt de l'utilisateur, testé plus haut) : un nouvel essai évite un zoom de secours puis un tour de superviseur
                        ctx.log(f"Kaggle a annulé le notebook de lui-même (statut CANCEL_ACKNOWLEDGED, ce n'est pas votre arrêt) → nouvel essai automatique {n + 1}/{attempts}", "warn"); time.sleep(max(POLL_SECONDS, 0.05) * 2); continue
                    fix = autofix(getattr(e, "detail", str(e)), opts) if n < attempts else {}
                    if not fix: raise
                    opts.update(fix); LEARNED.update(fix)
                    ctx.log(f"Kaggle : échec du notebook ({short_error(e.detail)}) → CORRECTION AUTOMATIQUE {fix}, nouvel essai {n + 1}/{attempts}", "warn"); continue
                except Exception as e:
                    if _STOP_AT >= began: raise Fatal("Arrêt Kaggle demandé : lot annulé (aucun nouvel essai)")
                    last = e; ctx.log(f"Kaggle : essai {n}/{attempts} échoué ({str(e)[:300]})" + (" — nouvel essai automatique" if n < attempts else ""), "warn")
                    time.sleep(max(POLL_SECONDS, 0.05) * 2)
            raise RuntimeError(f"Kaggle : {attempts} essais échoués. Dernière erreur : {last}")

    def _run_once(self, ctx, user: str, kind: str, items: list[dict], timeout_min=150, opts: dict | None = None) -> Path:
        ids = [it["id"] for it in items]
        jid = uuid.uuid4().hex[:8]; slug = f"aias-{kind}-{jid}"; base = ctx.dir("kaggle", jid); ds = base / "dataset"; ds.mkdir(parents=True, exist_ok=True)
        def put(src) -> str:
            """Copie un fichier À LA RACINE du dataset (le client Kaggle ignore les sous-dossiers) sous un nom unique."""
            import unicodedata
            base_n = unicodedata.normalize("NFKD", Path(src).name).encode("ascii", "ignore").decode()
            base_n = re.sub(r"[^A-Za-z0-9._-]+", "_", base_n).strip("_") or "fichier"   # ASCII seulement : Kaggle perd les noms accentués
            name = "f" + hashlib.sha1(str(Path(src).resolve()).encode()).hexdigest()[:6] + "_" + base_n
            if not (ds / name).exists(): shutil.copy(src, ds / name)
            return name
        for it in items:  # images/audios copiés dans le dataset
            for key in ("image", "audio", "decor"):
                if it.get(key) and Path(it[key]).exists(): it[key] = put(it[key])
                elif it.get(key): it.pop(key)
            it["refs"] = [put(r) for r in (it.pop("ref_images", []) or []) if Path(r).exists()]
            it.pop("out", None); it.pop("meta", None) if kind != "images" else None
        s = settings_store.get_all()
        (ds / "aias-gpu-job.json").write_text(json.dumps({"schema": "aias-gpu-job/3", "job_id": jid, "kind": kind, "video_model": s["kaggle_video_model"], "image_model": s["kaggle_image_model"], "tts_engine": s["tts_engine"], "clip_detail": s.get("clip_detail", "1"), "face_restore": s.get("face_restore", "1"), "face_adapter": s.get("face_adapter", "1"), "decor_ref": s.get("decor_ref", "1"), "clip_max_s": s.get("clip_max_s", "0"), "restore_full": s.get("restore_full", "1"), "chain_long": s.get("chain_long", "1"), "post_interpolate": s["post_interpolate"] == "1", "post_upscale": s["post_upscale"] == "1", "lipsync": s["lipsync"], "opts": ({**(opts or {}), "single_gpu": True} if not DUAL_GPU else (opts or {})), "max_minutes": timeout_min + 15, "items": items}, ensure_ascii=False))
        (ds / "dataset-metadata.json").write_text(json.dumps({"title": f"AIAS {kind} {jid}", "id": f"{user}/{slug}", "licenses": [{"name": "CC0-1.0"}]}))
        ctx.log(f"Kaggle : envoi du lot « {kind} » ({len(items)} éléments) — dataset {slug}")
        u = usage_week()
        par = 2 if (DUAL_GPU and not (opts or {}).get("single_gpu") and len(items) >= 2) else 1      # T4 x2 : la moitié des éléments sur chaque GPU
        est_min = {"clips": 5 + (8.0 + (1.5 if s.get("restore_full", "1") in ("1", 1, True) else 0) + (6.0 if (s.get("post_interpolate") in ("1", 1, True) or s.get("post_upscale") in ("1", 1, True)) else 0)) * -(-len(items) // par) + (6.0 * sum(1 for t_ in items if float(t_.get("dur", 0) or 0) > 5.6 and t_.get("audio")) if s.get("chain_long", "1") in ("1", 1, True) else 0), "images": 6 + 0.3 * -(-len(items) // par), "tts": 4 + 0.2 * len(items)}.get(kind, 6)
        ctx.log(f"Estimation GPU de ce lot « {kind} » : ≈ {est_min:.0f} min (chargement du modèle compris) | cette semaine : {u['used_h']} h sur {u['budget_h']} h", "info")
        if u["used_h"] >= u["budget_h"]: raise Fatal(f"Plafond d'heures GPU atteint : {u['used_h']} h utilisées sur {u['budget_h']} h cette semaine (réglage « plafond GPU » dans Paramètres). Aucun lot envoyé à Kaggle.")
        if u["used_h"] >= 0.8 * u["budget_h"]: ctx.log(f"⚠ Quota GPU : {u['used_h']} h sur {u['budget_h']} h utilisées cette semaine", "warn")
        run0 = None
        ACTIVE[slug] = user
        try:
            rc, out = kg("datasets", "create", "-p", str(ds))
            if rc != 0: raise RuntimeError("Création du dataset Kaggle impossible : " + out[-400:])
            for _ in range(int(600 / max(POLL_SECONDS, 1))):
                rc, out = kg("datasets", "status", f"{user}/{slug}")
                if "ready" in out.lower(): break
                time.sleep(POLL_SECONDS)
            kd = base / "kernel"; kd.mkdir(exist_ok=True); shutil.copy(NOTEBOOK, kd / "notebook.ipynb")
            ref = f"{user}/{slug}-run"
            (kd / "kernel-metadata.json").write_text(json.dumps({"id": ref, "title": f"aias {kind} {jid} run", "code_file": "notebook.ipynb", "language": "python", "kernel_type": "notebook",
                                                                  "is_private": "true", "enable_gpu": "true", **({"machine_shape": "NvidiaTeslaT4"} if kind in ("images", "clips") and DUAL_GPU else {}), "enable_internet": "true", "dataset_sources": [f"{user}/{slug}"], "competition_sources": [], "kernel_sources": []}))
            for attempt in range(12):  # Kaggle limite à 2 sessions GPU simultanées : on patiente si elles sont prises
                rc, out = kg("kernels", "push", "-p", str(kd))
                if rc == 0 and "push error" not in out.lower(): break
                if "session count" in out.lower() or "maximum" in out.lower():
                    ctx.log(f"Kaggle : 2 sessions GPU déjà actives sur votre compte, nouvel essai dans {int(max(POLL_SECONDS, 1) * 4)} s ({attempt + 1}/12). Arrêtez vos notebooks en cours sur kaggle.com → Your Work → Sessions.", "warn")
                    time.sleep(max(POLL_SECONDS, 0.05) * 4); continue
                raise Fatal("Lancement du notebook Kaggle impossible : " + out[-400:])
            else: raise Fatal("Kaggle refuse de lancer le notebook : limite de 2 sessions GPU simultanées atteinte. Arrêtez vos sessions sur kaggle.com → Your Work → Sessions puis relancez.")
            t0 = time.time(); ks = ""; fails = 0
            qlog = 0
            while True:      # v18j : le délai (timeout_min) ne court qu'à partir du démarrage réel (RUNNING) ; la file d'attente a sa propre limite et ne consomme pas d'heures GPU
                now = time.time()
                if run0 is None and now - t0 > QUEUE_MAX_MIN * 60: raise QueueTimeout(f"Kaggle n'a pas attribué de GPU en {QUEUE_MAX_MIN} min (file d'attente). Le lot n'a rien consommé : relancez plus tard (le lot est supprimé de votre compte, rien n'est renvoyé automatiquement).")
                if run0 is not None and now - run0 > timeout_min * 60: raise Fatal(f"Délai dépassé ({timeout_min} min d'exécution) pour le lot {kind} sur Kaggle")
                time.sleep(POLL_SECONDS)
                gap = time.time() - now      # v18n : si l'ordinateur s'est mis en veille, le suivi reprend et le dit (l'attente de file ne compte pas la veille)
                if gap > max(300.0, POLL_SECONDS * 15):
                    ctx.log(f"Reprise du suivi Kaggle après ≈ {int(gap / 60)} min sans activité (ordinateur probablement en veille) : le lot a continué de tourner sur Kaggle pendant ce temps.", "warn")
                    if run0 is None: t0 += gap
                if _cancelled(ctx): ctx.log("Annulation demandée : arrêt du lot sur Kaggle", "warn"); raise Fatal("Annulé par l'utilisateur")
                rc, out = kg("kernels", "status", ref)
                fails = fails + 1 if rc != 0 else 0
                if fails >= 5: raise RuntimeError("Impossible de lire l'état du notebook Kaggle (il n'a probablement pas démarré) : " + out[-300:])
                m = re.search(r'status "?(?:KernelWorkerStatus\.)?([A-Za-z_]+)"?', out); ks = (m.group(1) if m else "").upper()
                if ks == "RUNNING" and run0 is None: run0 = time.time()
                est = getattr(self, "_est", None)
                if est and kind == "clips" and run0:
                    el = (time.time() - run0) / 60; f = el / est[1]      # progression linéaire jusqu'à 90 % du temps estimé, puis asymptotique : la barre ne se fige plus
                    est[0](0.9 * f if f <= 1 else 0.9 + 0.09 * (1 - 1 / (1 + (f - 1) * 2)))
                    if f > 1 and int(el) % 5 == 0: ctx.log(f"Kaggle (clips) : plus long que l'estimation ({el:.0f} min pour ~{est[1]:.0f} prévues) — le notebook travaille encore, la barre reste à ~91-99 % jusqu'à la fin", "info")
                if ks in ("QUEUED", "NEW", "") and run0 is None:
                    if time.time() - qlog >= 120 or qlog == 0: ctx.log(f"Kaggle ({kind}) : en file d'attente depuis {int((time.time() - t0) / 60)} min — aucun GPU attribué pour l'instant, aucune heure GPU consommée (attente maximale {QUEUE_MAX_MIN} min)"); qlog = time.time()
                else: ctx.log(f"Kaggle ({kind}) : {ks or '…'} depuis {int(time.time() - t0)}s")
                if ks in ("COMPLETE", "ERROR", "CANCELED", "CANCELLED", "CANCEL_ACKNOWLEDGED"): break
            o = base / "output"; o.mkdir(exist_ok=True); kg("kernels", "output", ref, "-p", str(o))
            z = o / "results.zip"
            if ks != "COMPLETE" or not z.exists():
                logs = list(o.glob("*.log")); tail = logs[0].read_text(errors="ignore")[-600:] if logs else ""
                raise Fatal(f"Le notebook Kaggle a fini avec le statut {ks or 'inconnu'}." + (" Kaggle l'a annulé de son côté (ou vous depuis le site Kaggle)." if "CANCEL" in (ks or "").upper() else " Voir le journal du notebook sur Kaggle."), detail=f"statut {ks or 'inconnu'}. {tail}")
            with zipfile.ZipFile(z) as zf: zf.extractall(o / "results")
            try:
                mf0 = json.loads((o / "results" / "manifest.json").read_text())
                for n in mf0.get("notes", []): ctx.log("GPU : " + str(n), "warn" if "NON appliquée" in str(n) else "info")
                for w in (mf0.get("warnings") or [])[:6]: ctx.log("GPU : " + str(w)[:420], "warn")
                if mf0.get("error"): ctx.log("Notebook Kaggle : " + str(mf0["error"])[-500:], "error")
            except Exception: pass
            self._verify(o / "results", jid, kind, ids)
            return o / "results"

        finally:  # le lot est terminé (ou a échoué) : on libère Kaggle pour ne pas le saturer
            if run0: usage_add(kind, time.time() - run0)       # heures GPU réellement consommées (RUNNING → fin)
            delete_job(user, slug); ACTIVE.pop(slug, None); ctx.log(f"Kaggle : lot {slug} supprimé de votre compte")

    @staticmethod
    def _verify(res: Path, jid: str, kind: str, ids: list[str]):
        """Garantit que ce qu'on reçoit est bien le résultat du lot qu'on a envoyé."""
        mf = res / "manifest.json"
        if not mf.exists(): raise RuntimeError("Résultat Kaggle sans manifeste (notebook ancien ou sortie incomplète)")
        m = json.loads(mf.read_text())
        if m.get("error"): raise Fatal("Le notebook a échoué : " + short_error(m["error"]), str(m["error"]) + " " + " ".join(str(w) for w in (m.get("warnings") or [])[:6]))
        if m.get("warnings"): log.warning("Notebook Kaggle : %s", m["warnings"])
        if m.get("job_id") != jid or m.get("kind") != kind: raise RuntimeError(f"Résultat d'un autre lot reçu (attendu {jid}/{kind}, reçu {m.get('job_id')}/{m.get('kind')})")
        missing = [i for i in ids if i not in m.get("ids", [])]
        if missing: raise RuntimeError(f"Éléments manquants dans le résultat : {missing[:5]}")

    def _collect(self, res_dir: Path, tasks, ext):
        out = {}
        for t in tasks:
            src = res_dir / f"{t['id']}.{ext}"
            if not src.exists(): raise RuntimeError(f"Résultat manquant pour {t['id']} dans la sortie Kaggle")
            Path(t["out"]).parent.mkdir(parents=True, exist_ok=True); shutil.copy(src, t["out"]); out[t["id"]] = Path(t["out"])
        return out

    def _strip(self, tasks, keys): return [{k: t[k] for k in keys if k in t} | {"id": t["id"]} for t in tasks]

    def _cached(self, ctx, kind: str, tasks, keys, ext: str, timeout_min: int):
        """Ne renvoie à Kaggle que ce qui n'a jamais été généré avec les mêmes paramètres (prompt, graine, taille, images/audio liés, modèles)."""
        from .. import settings_store
        from ..config import STORAGE
        cdir = STORAGE / "gpu_cache"; cdir.mkdir(parents=True, exist_ok=True)
        def ckey(t, learned):
            ctxkeys = {k: str(settings_store.get(k)) for k in ("kaggle_video_model", "kaggle_image_model", "tts_engine", "post_interpolate", "post_upscale", "lipsync", "clip_detail", "face_restore", "face_adapter", "decor_ref", "clip_max_s", "restore_full", "chain_long")} | {"v": CACHE_VERSION, "kind": kind, "opts": dict(sorted(learned.items()))}
            base = {k: t.get(k) for k in keys if k not in ("id", "image", "audio", "ref_images", "decor")}
            base["files"] = [_fhash(t[k]) for k in ("image", "audio", "decor") if t.get(k)] + [_fhash(x) for x in (t.get("ref_images") or [])]
            return hashlib.sha256(json.dumps([base, ctxkeys], sort_keys=True, default=str).encode()).hexdigest()[:24]
        out, todo = {}, []; self.last_degraded = []; self.last_flagged = []; self.last_review = []
        for t in tasks:
            t["_ck"] = ckey(t, LEARNED); f = cdir / f"{t['_ck']}.{ext}"
            if f.exists():
                Path(t["out"]).parent.mkdir(parents=True, exist_ok=True); shutil.copy(f, t["out"]); out[t["id"]] = Path(t["out"]); ctx.log(f"GPU économisé : « {t['id']} » déjà généré avec les mêmes paramètres, réutilisé")
            else: todo.append(t)
        if todo:
            r = self._batch(ctx, kind, self._strip(todo, keys), timeout_min); got = self._collect(r, todo, ext)
            try: mf = json.loads((r / "manifest.json").read_text()); warns = mf.get("warnings", [])
            except Exception: mf, warns = {}, []
            # plans que Wan n'a pas pu animer (zoom de secours) : on ne renvoie à Kaggle QUE ceux-là, avec la correction automatique correspondante (moins de mémoire)
            bad = list(dict.fromkeys(list(mf.get("degraded", [])) + [t["id"] for t in todo if any(str(w).startswith(t["id"]) and "zoom" in str(w) for w in warns)]))
            for rnd in range(2):
                if not bad or kind != "clips": break
                fix = autofix(" ".join(str(w) for w in warns if any(str(w).startswith(b) for b in bad)) + " out of memory", LEARNED)
                if not fix: break
                LEARNED.update(fix); sub = [t for t in todo if t["id"] in bad]
                ctx.log(f"Kaggle : {len(bad)} plan(s) n'ont PAS été animés par Wan ({', '.join(bad)}) → CORRECTION AUTOMATIQUE {fix}, nouvel essai {rnd + 1}/2 de ces plans seulement", "warn")
                try:
                    r2 = self._batch(ctx, kind, self._strip(sub, keys), timeout_min); got2 = self._collect(r2, sub, ext); mf2 = json.loads((r2 / "manifest.json").read_text())
                except Exception as e: ctx.log(f"Kaggle : nouvel essai des plans dégradés impossible ({str(e)[:200]})", "warn"); break
                bad2 = list(mf2.get("degraded", []))
                for t in sub:
                    if t["id"] not in bad2: got[t["id"]] = got2[t["id"]]
                warns = [w for w in warns if not any(str(w).startswith(b) for b in bad)] + list(mf2.get("warnings", []))
                bad = bad2
            self.last_degraded = bad; self.last_flagged = [i for i in mf.get("flagged", []) if i not in bad]; self.last_review = [i for i in mf.get("review", []) if i not in self.last_flagged]
            if self.last_flagged: ctx.log(f"⚠ {len(self.last_flagged)} élément(s) encore non conformes après les essais automatiques ({', '.join(self.last_flagged)}). Relancez « Régénérer » : seuls ceux-là seront refaits, les autres viennent du cache.", "warn")
            if bad: ctx.log(f"⚠ {len(bad)} plan(s) ne sont PAS animés par Wan ({', '.join(bad)}) : simple zoom sur l'image. Cause : {'; '.join(str(w)[:160] for w in warns if any(str(w).startswith(b) for b in bad))[:500]}", "error")
            for t in todo:
                if t["id"] in bad or t["id"] in self.last_flagged or any(str(w).startswith(t["id"]) and "texte seul" in str(w) for w in warns): continue   # résultat dégradé : pas mis en cache
                shutil.copy(got[t["id"]], cdir / f"{ckey(t, LEARNED)}.{ext}")   # clé calculée APRÈS le lot : un résultat obtenu avec une correction automatique ne sert jamais pour un lot « normal »
            out.update(got)
        else: ctx.log(f"Kaggle ({kind}) : tout est déjà en cache, aucun lot envoyé — 0 h GPU consommée")
        return out

    def images(self, ctx, tasks):
        keys = ("id", "kind", "prompt", "negative", "w", "h", "seed", "ref_images", "people", "decor", "shot_type", "faces", "anchor", "anchor_run"); return self._cached(ctx, "images", tasks, keys, "png", min(150, 20 + 2 * len(tasks)))   # images : 20 min + 2 min par image au plus (un blocage ne doit pas brûler 2 h de quota)
    def clips(self, ctx, tasks, on_progress):
        keys = ("id", "prompt", "negative", "dur", "seed", "ref_images", "w", "h", "image", "audio", "action", "fps", "lip", "people", "shot_type", "faces")
        self._est = (on_progress, 5.0 + 6.5 * (-(-len(tasks) // 2) if (DUAL_GPU and len(tasks) >= 2) else len(tasks)))      # estimation mesurée sur T4 : ~5 min de chargement + ~6,5 min par plan (barre indicative : Kaggle ne donne pas la progression réelle)
        try: r = self._cached(ctx, "clips", tasks, keys, "mp4", 240)
        finally: self._est = None
        on_progress(1.0); return r
    def speech(self, ctx, tasks):
        keys = ("id", "text", "speaker", "emotion", "lang", "voice", "xtts_speaker", "engine", "gender"); return self._cached(ctx, "tts", tasks, keys, "wav", 60)
