"""One-process website: the web app at / and the API at /api.

Used for simple hosting (for example one server behind a Cloudflare Tunnel):

    cd web && npm ci && npm run build          # makes web/dist
    cd ../backend && uvicorn app.serve:site --host 127.0.0.1 --port 8000

The browser calls /api/..., the same paths the Vite dev server uses, so no CORS setup is needed.
"""
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .main import app as api

DIST = Path(__file__).resolve().parents[2] / "web" / "dist"


@asynccontextmanager
async def lifespan(_site):
    async with api.router.lifespan_context(api):  # mounted apps do not run their own startup
        yield


site = FastAPI(title="Sipresk Assure", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
site.mount("/api", api)

if DIST.is_dir():
    site.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @site.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        f = DIST / path
        return FileResponse(f if path and f.is_file() else DIST / "index.html")
