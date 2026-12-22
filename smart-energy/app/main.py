from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from app.api.v1.api_router import api_router
from app.core.config import settings
from app.core.database import init_db


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Handles startup and shutdown events for the FastAPI application."""
    init_db()
    yield


def create_application() -> FastAPI:
    """FastAPI Application Factory combining RBAC Backend API and Web UI."""
    app = FastAPI(
        title=settings.PROJECT_NAME,
        description=settings.PROJECT_DESCRIPTION,
        version=settings.VERSION,
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.CORS_ORIGINS,
        allow_credentials=settings.CORS_ALLOW_CREDENTIALS,
        allow_methods=settings.CORS_ALLOW_METHODS,
        allow_headers=settings.CORS_ALLOW_HEADERS,
    )

    app.include_router(api_router)

    static_path = settings.STATIC_DIR

    @app.get("/", response_class=FileResponse, include_in_schema=False)
    @app.get("/login", response_class=FileResponse, include_in_schema=False)
    @app.get("/dashboard", response_class=FileResponse, include_in_schema=False)
    @app.get("/admin", response_class=FileResponse, include_in_schema=False)
    @app.get("/owner", response_class=FileResponse, include_in_schema=False)
    @app.get("/tenant", response_class=FileResponse, include_in_schema=False)
    @app.get("/index.html", response_class=FileResponse, include_in_schema=False)
    async def serve_spa():
        """Serves the Single-Page Application entrypoint."""
        return FileResponse(static_path / "index.html")

    @app.get("/ui", include_in_schema=False)
    @app.get("/home", include_in_schema=False)
    async def redirect_to_root():
        return RedirectResponse(url="/")

    if static_path.exists() and static_path.is_dir():
        app.mount("/static", StaticFiles(directory=str(static_path)), name="static_assets")
        app.mount("/", StaticFiles(directory=str(static_path), html=True), name="frontend_app")

    return app


app = create_application()
