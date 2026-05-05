import asyncio
from contextlib import asynccontextmanager, suppress
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api import router as api_router
from app.core.config import settings
from app.core.logger import get_logger, log_event
from app.runtime import stream_session_store

logger = get_logger()
backend_dir = Path(__file__).resolve().parent
frontend_dir = backend_dir.parent / "frontend"


@asynccontextmanager
async def lifespan(_: FastAPI):
    async def cleanup_expired_sessions() -> None:
        while True:
            await asyncio.sleep(settings.SESSION_CLEANUP_INTERVAL)
            stream_session_store.cleanup_expired()
            log_event(
                logger,
                20,
                "已执行过期会话清理",
                event="session_cleanup_completed",
            )

    cleanup_task = asyncio.create_task(cleanup_expired_sessions())

    log_event(
        logger,
        20,
        "应用启动",
        event="app_started",
        app_name=settings.APP_NAME,
        version=settings.APP_VERSION,
        model=settings.OPENAI_MODEL,
    )
    log_event(
        logger,
        20,
        "日志模式已启用",
        event="logging_configured",
        log_file=settings.LOG_FILE,
        log_max_bytes=settings.LOG_MAX_BYTES,
        log_backup_count=settings.LOG_BACKUP_COUNT,
    )
    log_event(
        logger,
        20,
        "服务模式已确认",
        event="service_mode_confirmed",
        persistence="results_not_persisted",
    )

    yield

    cleanup_task.cancel()
    with suppress(asyncio.CancelledError):
        await cleanup_task

    log_event(logger, 20, "应用关闭", event="app_stopped")


app = FastAPI(
    title=settings.APP_NAME,
    description=settings.APP_DESCRIPTION,
    version=settings.APP_VERSION,
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router)

if frontend_dir.exists():
    app.mount("/static", StaticFiles(directory=str(frontend_dir)), name="static")
    log_event(logger, 20, "已挂载前端静态目录", event="frontend_mounted", path=frontend_dir)
else:
    log_event(logger, 30, "前端目录不存在", event="frontend_missing", path=frontend_dir)


@app.get("/")
async def root() -> FileResponse:
    index_file = frontend_dir / "index.html"
    if not index_file.exists():
        raise HTTPException(status_code=404, detail="前端首页不存在")
    return FileResponse(str(index_file))


@app.get("/health")
async def health_check() -> dict[str, str]:
    return {
        "status": "healthy",
        "version": settings.APP_VERSION,
        "model": settings.OPENAI_MODEL,
    }


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.error("未处理异常: %s", exc, exc_info=True)
    return JSONResponse(status_code=500, content={"detail": "服务器内部错误，请稍后重试"})
