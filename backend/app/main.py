import asyncio, logging, time, traceback, uuid
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from . import config, logging_setup
from .db import init_db
from .events import broker
from .logging_setup import request_id

logging_setup.setup()
log = logging.getLogger("app")

@asynccontextmanager
async def lifespan(app):
    init_db(); broker.bind(asyncio.get_running_loop())
    try:
        from . import settings_store; settings_store.migrate()
    except Exception as e: log.warning("Migration des paramètres impossible : %s", e)
    from .runner import runner; runner.recover()
    log.info("AI Animation Studio démarré — stockage %s, base %s", config.STORAGE, config.DATABASE_URL.split("///")[0])
    yield
    try:
        from .media import kaggle as _kg; _kg.stop_active()   # rien ne reste actif sur Kaggle quand l'application s'arrête
    except Exception: pass

app = FastAPI(title="AI Animation Studio", lifespan=lifespan)

@app.middleware("http")
async def mw(request: Request, call_next):
    rid = request.headers.get("x-request-id") or uuid.uuid4().hex[:8]; request_id.set(rid); t0 = time.time()
    try: resp = await call_next(request)
    except Exception:
        log.error("Exception non gérée sur %s %s", request.method, request.url.path, exc_info=True)
        return JSONResponse({"error": "Erreur interne du serveur", "request_id": rid}, status_code=500, headers={"x-request-id": rid})
    ms = int((time.time() - t0) * 1000)
    if request.url.path.startswith("/api") and "/events" not in request.url.path and "/file" not in request.url.path:
        lvl = logging.WARNING if resp.status_code >= 400 else logging.INFO
        log.log(lvl, "%s %s -> %s (%s ms)", request.method, request.url.path, resp.status_code, ms, extra={"path": request.url.path, "status": resp.status_code, "ms": ms})
    resp.headers["x-request-id"] = rid; return resp

@app.exception_handler(HTTPException)
async def http_exc(request: Request, e: HTTPException): return JSONResponse({"error": e.detail, "detail": e.detail, "request_id": request_id.get()}, status_code=e.status_code)

@app.exception_handler(RequestValidationError)
async def val_exc(request: Request, e: RequestValidationError):
    msg = "; ".join(f"{'.'.join(str(x) for x in er['loc'][1:])}: {er['msg']}" for er in e.errors())
    log.warning("Validation 422 sur %s : %s", request.url.path, msg); return JSONResponse({"error": msg, "detail": msg, "request_id": request_id.get()}, status_code=422)

from .api.routes import r as api_router  # noqa: E402
app.include_router(api_router)

dist = config.FRONTEND_DIST
if dist.exists():
    @app.get("/{path:path}")
    async def spa(path: str):
        f = (dist / path).resolve()
        if path and dist in f.parents and f.is_file(): return FileResponse(f)
        return FileResponse(dist / "index.html")
