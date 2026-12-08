"""Logs structurés : console lisible + fichier JSON-lines (storage/logs/app.log) avec request_id et project_id."""
import contextvars, json, logging, logging.handlers, sys, time
from .config import STORAGE

request_id = contextvars.ContextVar("request_id", default="-")
project_id = contextvars.ContextVar("project_id", default="-")

class JsonFmt(logging.Formatter):
    def format(self, r):
        d = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(r.created)) + f".{int(r.msecs):03d}", "level": r.levelname,
             "logger": r.name, "msg": r.getMessage(), "req": request_id.get(), "project": project_id.get()}
        if r.exc_info: d["exc"] = self.formatException(r.exc_info)
        for k in ("agent", "stage", "attempt", "score", "ms", "path", "status"):
            if hasattr(r, k): d[k] = getattr(r, k)
        return json.dumps(d, ensure_ascii=False)

class ConsoleFmt(logging.Formatter):
    def format(self, r):
        base = f"{time.strftime('%H:%M:%S', time.localtime(r.created))} {r.levelname:<7} [{r.name}] req={request_id.get()} proj={project_id.get()} {r.getMessage()}"
        if r.exc_info: base += "\n" + self.formatException(r.exc_info)
        return base

def setup(level="INFO"):
    root = logging.getLogger()
    if getattr(root, "_aias", False): return
    root.setLevel(level)
    ch = logging.StreamHandler(sys.stdout); ch.setFormatter(ConsoleFmt()); root.addHandler(ch)
    fh = logging.handlers.RotatingFileHandler(STORAGE / "logs" / "app.log", maxBytes=5_000_000, backupCount=3, encoding="utf-8")
    fh.setFormatter(JsonFmt()); root.addHandler(fh)
    root._aias = True
    for n in ("uvicorn.access", "httpx", "httpcore", "PIL"): logging.getLogger(n).setLevel("WARNING")
