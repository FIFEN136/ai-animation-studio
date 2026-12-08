"""Diffusion d'événements temps réel (SSE) depuis les threads de travail vers les clients."""
import asyncio, json, logging, threading
from collections import defaultdict
log = logging.getLogger("events")

class Broker:
    def __init__(self):
        self.subs = defaultdict(set); self.loop = None; self.lock = threading.Lock()
    def bind(self, loop): self.loop = loop
    def subscribe(self, pid):
        q = asyncio.Queue(maxsize=500)
        with self.lock: self.subs[pid].add(q)
        return q
    def unsubscribe(self, pid, q):
        with self.lock: self.subs[pid].discard(q)
    def publish(self, pid, type_, data):
        msg = json.dumps({"type": type_, "data": data}, default=str, ensure_ascii=False)
        with self.lock: qs = list(self.subs.get(pid, ())) + list(self.subs.get("*", ()))
        if not qs or not self.loop: return
        def put():
            for q in qs:
                try: q.put_nowait(msg)
                except asyncio.QueueFull: log.warning("file SSE pleine, événement ignoré")
        try: self.loop.call_soon_threadsafe(put)
        except RuntimeError: pass

broker = Broker()
