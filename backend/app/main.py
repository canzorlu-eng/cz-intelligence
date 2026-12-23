import logging
import threading
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from fastapi import Depends, FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import auth, db, i18n
from .agent.llm import LLMError
from .agent.routes import router as agent_router
from .cases.routes import router as cases_router
from .config import settings
from .faces import search as face_search
from .faces.crawler import CrawlError
from .faces.engine import BadImage
from .faces.routes import router as faces_router
from .ontology.store import OntologyError
from .social import monitor
from .social.routes import router as social_router
from .tracking import feeds
from .tracking.routes import router as tracking_router
from .i18n import tr

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger(__name__)
STATIC = Path(__file__).resolve().parent.parent / "static"
CSP = ("default-src 'self'; script-src 'self'; worker-src 'self' blob:; style-src 'self' 'unsafe-inline'; font-src 'self' data:; "
       "img-src 'self' data: blob: https://tiles.openfreemap.org; connect-src 'self' https://tiles.openfreemap.org; frame-ancestors 'none'; base-uri 'none'")


def _every_minute(job):
    def loop(stop: threading.Event) -> None:
        while not stop.is_set():
            try:
                job()
            except Exception:
                log.exception("background job failed: %s", job.__name__)
            stop.wait(60)
    return loop


@asynccontextmanager
async def lifespan(_: FastAPI):
    settings.require()
    db.init()
    # Jobs cut off by a restart must not look "running" forever
    db.rows("UPDATE crawl_jobs SET status = 'failed', error = 'The application was restarted' WHERE status IN ('queued','running')")
    db.rows("UPDATE agent_runs SET status = 'failed', error = 'The application was restarted' WHERE status IN ('planning','running')")
    stop = threading.Event()
    loops = [_every_minute(face_search.purge), _every_minute(monitor.run_due), feeds.loop, feeds.open_waters_loop]
    for target in loops if settings.background else []:
        threading.Thread(target=target, args=(stop,), daemon=True).start()
    yield
    stop.set()
    db.close()


app = FastAPI(title="CZ-Intelligence", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"])


@app.middleware("http")
async def guard(request: Request, call_next):
    """CSRF: on writes, Origin must match Host. Also sets security headers."""
    i18n.use(request.headers.get("x-lang"))
    origin = request.headers.get("origin")
    if request.method not in ("GET", "HEAD") and origin and urlsplit(origin).netloc != request.headers.get("host"):
        return JSONResponse({"detail": tr("Invalid origin")}, 403)
    response = await call_next(request)
    response.headers.update({"Content-Security-Policy": CSP, "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer"})
    return response


def _handler(status: int):
    async def handle(_: Request, exc: Exception):
        return JSONResponse({"detail": str(exc)}, status)
    return handle


for error, code in {BadImage: 400, CrawlError: 400, OntologyError: 400, face_search.SearchRefused: 422, ValueError: 400, LLMError: 502}.items():
    app.add_exception_handler(error, _handler(code))


@app.exception_handler(httpx.HTTPError)
async def upstream(_: Request, exc: httpx.HTTPError):
    return JSONResponse({"detail": tr("External source did not respond: {error}", error=str(exc)[:200])}, 502)


@app.get("/api/health")
def health():
    db.one("SELECT 1 AS ok")
    return {"ok": True}


app.include_router(auth.router)
for r in (cases_router, faces_router, social_router, tracking_router, agent_router):
    app.include_router(r, dependencies=[Depends(auth.require)])


@app.get("/api/audit", dependencies=[Depends(auth.require)])
def audit_log(before: int = 2**62):
    return db.rows("SELECT id, ts, action, detail FROM audit WHERE id < %s ORDER BY id DESC LIMIT 100", (before,))


if STATIC.is_dir():
    app.mount("/assets", StaticFiles(directory=STATIC / "assets"))

    @app.get("/")
    def index():
        return FileResponse(STATIC / "index.html")
