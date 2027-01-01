"""Localhost-bound FastAPI application entrypoint for WoodNest."""

from __future__ import annotations

from contextlib import asynccontextmanager
import multiprocessing

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
import uvicorn

from backend.api.auth import init_session_token
from backend.api.job_store import JobStore
from backend.api.routes import router


@asynccontextmanager
async def _lifespan(app: FastAPI):
    app.state.session_token = init_session_token()
    app.state.job_store = JobStore()
    try:
        yield
    finally:
        app.state.job_store.cleanup()


def create_app() -> FastAPI:
    """Create localhost-only FastAPI app with per-session auth token and job store."""
    app = FastAPI(
        title="WoodNest Local API",
        version="0.1.0",
        lifespan=_lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origin_regex=r"^https?://(127\.0\.0\.1|localhost)(:\d+)?$",
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(router)
    return app


app = create_app()


def main() -> None:
    multiprocessing.freeze_support()
    token = init_session_token()
    host = "127.0.0.1"
    port = 8765
    print(f"WoodNest API listening on http://{host}:{port}")
    print(f"WoodNest Session Token: {token}")
    uvicorn.run(app, host=host, port=port, log_level="info")


if __name__ == "__main__":
    main()
