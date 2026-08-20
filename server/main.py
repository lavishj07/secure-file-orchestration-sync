from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response

from server.api import admin, auth, files, sync, transfers, ws
from server.config import Settings, get_settings
from server.db import create_engine, init_db, session_factory
from server.errors import AppError, app_error_handler, http_error_handler, unhandled_error_handler
from server.logging_setup import configure_logging, get_logger
from server.metrics import ACTIVE_CONNECTIONS, prometheus_bytes, snapshot
from server.seed import seed_if_empty
from server.storage.blobs import EncryptedBlobStore
from server.workers.pool import WorkerPool
from shared.constants import API_PREFIX
from shared.schemas import HealthResponse

log = get_logger("application")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings: Settings = app.state.settings
    configure_logging(settings.log_dir, settings.log_level, settings.log_json)
    engine = create_engine(settings)
    factory = session_factory(engine)
    await init_db(engine)
    async with factory() as session:
        await seed_if_empty(session, settings)
        await session.commit()
    from server.security.crypto import AesGcmStorage, load_key

    store = EncryptedBlobStore(settings.blob_dir, AesGcmStorage(load_key(settings)))
    pool = WorkerPool()
    await pool.start()
    app.state.engine = engine
    app.state.session_factory = factory
    app.state.blob_store = store
    app.state.workers = pool
    log.info("server_started", host=settings.server_host, port=settings.server_port)
    yield
    await pool.stop()
    await engine.dispose()


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    app = FastAPI(
        title="Secure File Orchestration & Synchronization System",
        version="1.0.0",
        lifespan=lifespan,
        docs_url="/docs",
        redoc_url="/redoc",
    )
    app.state.settings = settings
    app.add_exception_handler(AppError, app_error_handler)
    app.add_exception_handler(HTTPException, http_error_handler)
    app.add_exception_handler(Exception, unhandled_error_handler)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        request.state.request_id = request.headers.get("x-request-id") or str(uuid.uuid4())
        ACTIVE_CONNECTIONS.inc()
        try:
            response = await call_next(request)
        finally:
            ACTIVE_CONNECTIONS.dec()
        response.headers["X-Request-ID"] = request.state.request_id
        return response

    app.include_router(auth.router, prefix=API_PREFIX)
    app.include_router(files.router, prefix=API_PREFIX)
    app.include_router(transfers.router, prefix=API_PREFIX)
    app.include_router(sync.router, prefix=API_PREFIX)
    app.include_router(admin.router, prefix=API_PREFIX)
    app.include_router(ws.router, prefix=API_PREFIX)

    @app.get("/health", response_model=HealthResponse)
    async def health() -> HealthResponse:
        db = "healthy"
        storage = "healthy" if settings.blob_dir.exists() else "degraded"
        workers = "healthy" if getattr(app.state, "workers", None) and app.state.workers.healthy else "unknown"
        status = "healthy" if db == "healthy" and storage == "healthy" else "degraded"
        return HealthResponse(status=status, database=db, storage=storage, workers=workers)

    @app.get("/ready")
    async def ready() -> dict[str, str]:
        return {"status": "ready"}

    @app.get("/metrics")
    async def metrics() -> Response:
        return Response(content=prometheus_bytes(), media_type="text/plain; version=0.0.4")

    return app


def run() -> None:
    import uvicorn

    settings = get_settings()
    kwargs: dict = {
        "host": settings.server_host,
        "port": settings.server_port,
        "factory": False,
        "app": "server.main:app",
    }
    if settings.tls_enabled:
        if not settings.tls_cert.exists() or not settings.tls_key.exists():
            raise SystemExit(
                "TLS certificate or key is missing. Run python scripts/generate_certificate.py first."
            )
        kwargs["ssl_certfile"] = str(settings.tls_cert)
        kwargs["ssl_keyfile"] = str(settings.tls_key)
    elif not settings.allow_insecure_http:
        raise SystemExit("TLS is disabled but ALLOW_INSECURE_HTTP is false.")
    uvicorn.run(**kwargs)


app = create_app()
