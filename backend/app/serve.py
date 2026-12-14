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
        """Serve a built file when it exists, otherwise the SPA shell.

        The resolved path is checked against DIST so a crafted path such as
        ../../etc/passwd cannot read outside the built web app.
        """
        index = DIST / "index.html"
        if not path:
            return FileResponse(index)
        f = (DIST / path).resolve()
        if f.is_file() and f.is_relative_to(DIST.resolve()):
            # Long-lived files get a long cache; the SPA shell below must never be cached as
            # another path, or a CDN can pin index.html to an asset URL that 404'd once.
            return FileResponse(f, headers={"Cache-Control": "public, max-age=604800"})
        # Not a file: this is a client-side route, so serve the shell and tell caches not to
        # keep it under this path.
        return FileResponse(index, headers={"Cache-Control": "no-store"})
