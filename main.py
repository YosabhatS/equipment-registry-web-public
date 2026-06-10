import logging
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    stream=sys.stdout,
)

from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from starlette.middleware.trustedhost import TrustedHostMiddleware

from web.config import settings
from web.database.engine import AsyncSessionLocal
from web.database.seed import run_seed
from web.limiter import limiter
from web.routers import audit, auth, equipment, import_export, lookups, locations, users


@asynccontextmanager
async def lifespan(app: FastAPI):
    async with AsyncSessionLocal() as db:
        await run_seed(db)
    yield


app = FastAPI(
    title="ระบบทะเบียนครุภัณฑ์",
    version="2.0.0",
    lifespan=lifespan,
)

# ── Rate limiter ──────────────────────────────────────────────────────────────
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

# ── Trusted host (reject requests with spoofed Host header) ───────────────────
app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.allowed_hosts)

# ── CORS ──────────────────────────────────────────────────────────────────────
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization"],
)

# ── Security headers ──────────────────────────────────────────────────────────
@app.middleware("http")
async def security_headers(request: Request, call_next) -> Response:
    response = await call_next(request)
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-XSS-Protection"] = "1; mode=block"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "geolocation=(), camera=(), microphone=()"
    # 'unsafe-eval' is required because we load Vue 3 from CDN and use inline
    # template strings — Vue's runtime template compiler calls new Function(...),
    # which CSP otherwise blocks. Same for Tailwind's CDN JIT. The day this app
    # switches to a build step (precompiled templates), this can be removed.
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; "
        "script-src 'self' 'unsafe-eval' https://cdn.tailwindcss.com https://unpkg.com; "
        "style-src 'self' 'unsafe-inline'; "
        "connect-src 'self'; "
        "img-src 'self' data:; "
        "font-src 'self'; "
        "frame-ancestors 'none'"
    )
    return response

_static_dir = os.path.join(os.path.dirname(__file__), "static")
_templates_dir = os.path.join(os.path.dirname(__file__), "templates")

app.mount("/static", StaticFiles(directory=_static_dir), name="static")
templates = Jinja2Templates(directory=_templates_dir)

app.include_router(auth.router,          prefix="/api/auth",      tags=["auth"])
app.include_router(equipment.router,     prefix="/api/equipment", tags=["equipment"])
app.include_router(import_export.router, prefix="/api",           tags=["import_export"])
app.include_router(lookups.router,       prefix="/api",           tags=["lookups"])
app.include_router(locations.router,     prefix="/api",           tags=["locations"])
app.include_router(users.router,         prefix="/api/users",     tags=["users"])
app.include_router(audit.router,         prefix="/api/admin",     tags=["audit"])


@app.get("/{full_path:path}", include_in_schema=False)
async def spa_fallback(full_path: str, request: Request):
    if full_path.startswith("api/"):
        raise HTTPException(status_code=404, detail="Not found")
    return templates.TemplateResponse(request, "index.html")
