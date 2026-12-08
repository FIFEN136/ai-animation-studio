"""Exécution des workflows en arrière-plan (threads) : l'API ne bloque jamais pendant la génération."""
import logging, threading, traceback
from concurrent.futures import ThreadPoolExecutor
from sqlalchemy import update
from .agents.common import Ctx, STAGE_ORDER, KEYS
from .db import SessionLocal
from .events import broker
from .logging_setup import project_id
from .models import AgentRun, Project

log = logging.getLogger("runner")

class Runner:
    def __init__(self):
        self.pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="wf"); self.running: dict[str, threading.Event] = {}; self.lock = threading.Lock()
    def is_running(self, pid): return pid in self.running
    def is_cancelled(self, pid): ev = self.running.get(pid); return bool(ev and ev.is_set())
    def cancel(self, pid):
        ev = self.running.get(pid)
        if ev: ev.set()

    def ensure_agent_rows(self, pid):
        with SessionLocal() as db:
            have = {r.agent for r in db.query(AgentRun).filter_by(project_id=pid)}
            for k in KEYS:
                if k not in have: db.add(AgentRun(project_id=pid, agent=k))
            db.commit()

    def start(self, pid: str, start_at: str = "story_writer", feedback: str = "", stop_after: str = "", skip_pause: bool = False):
        with self.lock:
            if pid in self.running: raise RuntimeError("Une génération est déjà en cours pour ce projet")
            self.running[pid] = threading.Event()
        self.ensure_agent_rows(pid)
        i = STAGE_ORDER.index(start_at); reset = STAGE_ORDER[i:] + ["quality_supervisor"]
        with SessionLocal() as db:
            for r in db.query(AgentRun).filter(AgentRun.project_id == pid, AgentRun.agent.in_(reset)):
                r.status, r.progress, r.attempts, r.score, r.result, r.error = "waiting", 0, 0, 0, {}, ""
            p = db.get(Project, pid); p.status, p.stage, p.error = "running", start_at, ""; db.commit()
            rows = db.query(AgentRun).filter_by(project_id=pid).all()
        from .agents.common import agent_dict
        for r in rows: broker.publish(pid, "agent", agent_dict(r))
        broker.publish(pid, "project", {"id": pid, "status": "running", "stage": start_at, "score": 0, "error": ""})
        self.pool.submit(self._run, pid, start_at, feedback, stop_after, skip_pause)

    def _run(self, pid, start_at, feedback, stop_after, skip_pause):
        from .graph import GRAPH, Cancelled
        project_id.set(pid); ctx = Ctx(pid)
        try:
            with SessionLocal() as db:
                scores = {r.agent: r.score for r in db.query(AgentRun).filter_by(project_id=pid) if r.status == "done" and r.agent in STAGE_ORDER}
            GRAPH.invoke({"pid": pid, "start_at": start_at, "attempts": {}, "feedback": feedback, "stop_after": stop_after, "skip_pause": skip_pause, "scores": scores}, {"recursion_limit": 120})
        except Cancelled:
            ctx.log("Génération interrompue par l'utilisateur.", "warn"); ctx.project_update(status="interrupted")
        except Exception as e:
            log.error("Workflow %s en erreur", pid, exc_info=True)
            ctx.log(f"Erreur fatale du workflow : {type(e).__name__}: {e}\n{traceback.format_exc()[-1200:]}", "error"); ctx.project_update(status="error", error=f"{type(e).__name__}: {e}")
        finally:
            self.running.pop(pid, None)

    def recover(self):
        """Au démarrage : les projets 'running' d'une exécution précédente sont marqués interrompus (reprise manuelle possible)."""
        with SessionLocal() as db:
            n = db.execute(update(Project).where(Project.status == "running").values(status="interrupted")).rowcount; db.commit()
        if n: log.warning("%s projet(s) interrompu(s) par un arrêt du serveur : reprise possible depuis l'interface", n)

runner = Runner()
