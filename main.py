import os
import sys
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

_BACKEND_DIR = Path(__file__).resolve().parent / "backend"
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

from app.config import settings
from app.main import include_abac_routers
from routes import router

_FRONTEND_DIST = (Path(__file__).resolve().parent / "frontend" / "dist").resolve()
_NO_CACHE_HEADERS = {
    "Cache-Control": "no-cache, no-store, must-revalidate",
    "Pragma": "no-cache",
    "Expires": "0",
}

app = FastAPI(title="Game Industry Platform API", version="1.0.0")

origins = [origin.strip() for origin in settings.cors_origins.split(",") if origin.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(router)
include_abac_routers(app)


@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException):
    del request
    content = exc.detail if isinstance(exc.detail, dict) else {"detail": exc.detail}
    return JSONResponse(status_code=exc.status_code, content=content, headers=exc.headers)


@app.get("/api/health", tags=["system"])
def health():
    return {"status": "ok"}


if (_FRONTEND_DIST / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=str(_FRONTEND_DIST / "assets")), name="assets")


@app.get("/{full_path:path}")
async def serve_frontend(full_path: str = ""):
    if full_path == "api" or full_path.startswith("api/"):
        raise HTTPException(status_code=404, detail="Not Found")

    if full_path:
        try:
            candidate = (_FRONTEND_DIST / full_path).resolve()
            candidate.relative_to(_FRONTEND_DIST)
        except ValueError:
            raise HTTPException(status_code=404, detail="Not Found") from None

        if candidate.is_file():
            if candidate.name == "index.html":
                return FileResponse(str(candidate), headers=_NO_CACHE_HEADERS)
            return FileResponse(str(candidate))

    index_file = _FRONTEND_DIST / "index.html"
    if not index_file.is_file():
        raise HTTPException(status_code=404, detail="Frontend bundle is not built")
    return FileResponse(str(index_file), headers=_NO_CACHE_HEADERS)
