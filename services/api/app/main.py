import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from prometheus_client import generate_latest

from app.core.config import get_settings
from app.core.health import check_dependencies
from app.core.logging import get_logger, setup_logging
from app.core.metrics import ERRORS, REQUEST_COUNT, REQUEST_LATENCY, _normalize_path
from app.modules.admin.router import router as admin_router
from app.modules.auth.router import router as auth_router
from app.modules.chat.router import router as chat_router
from app.modules.kb.router import router as kb_router
from app.modules.tools.router import router as tools_router

log = get_logger("main")


@asynccontextmanager
async def lifespan(app: FastAPI):
    setup_logging()
    log.info("jarvis api starting", env=get_settings().environment)
    yield
    log.info("jarvis api stopped")


app = FastAPI(title=get_settings().app_name, version="0.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def metrics_middleware(request: Request, call_next):
    if request.url.path == "/metrics":
        # 排除 /metrics 自身，避免自监控循环
        return await call_next(request)
    # 归一化 path label：UUID/数字/工具名等动态段替换为占位符，避免高基数
    path = _normalize_path(request.url.path)
    start = time.perf_counter()
    try:
        response = await call_next(request)
    except BaseException:
        ERRORS.labels("http").inc()
        REQUEST_COUNT.labels(request.method, path).inc()
        REQUEST_LATENCY.labels(request.method, path).observe(
            time.perf_counter() - start
        )
        raise
    else:
        if response.status_code >= 500:
            # 显式 5xx（如 HTTPException(500)）同样计入错误
            ERRORS.labels("http").inc()
        REQUEST_COUNT.labels(request.method, path).inc()
        REQUEST_LATENCY.labels(request.method, path).observe(
            time.perf_counter() - start
        )
        return response


@app.get("/healthz")
async def healthz():
    return {"status": "ok"}


@app.get("/readyz")
async def readyz():
    deps = await check_dependencies()
    ready = all(deps.values())
    return JSONResponse(
        {"status": "ready" if ready else "degraded", "dependencies": deps},
        status_code=200 if ready else 503,
    )


@app.get("/metrics")
async def metrics():
    return Response(generate_latest(), media_type="text/plain")


app.include_router(auth_router, prefix="/api/v1")
app.include_router(chat_router, prefix="/api/v1")
app.include_router(kb_router, prefix="/api/v1")
app.include_router(tools_router, prefix="/api/v1")
app.include_router(admin_router, prefix="/api/v1")
