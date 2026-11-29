"""FastAPI-застосунок Logging Module."""
from __future__ import annotations

import asyncio
import itertools
import logging
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from fastapi import Depends, FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import JSONResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool

from app.config import Settings
from app.export import to_csv, to_json
from app.ingest import BatchTooLarge, IngestService, UnknownFormat
from app.models import IngestResult, LogQuery, Page
from app.repository import LogRepository, StorageUnavailable
from app.security import require_ingest, require_read

log = logging.getLogger("logging_module")
STATIC = Path(__file__).parent / "static"


def create_app(settings: Settings | None = None, repo: LogRepository | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    if repo is None:
        from app.pg_repository import PostgresRepository
        repo = PostgresRepository(settings.database_url)
    service = IngestService(repo, settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        task = asyncio.create_task(_retention_loop(repo, settings)) if settings.retention_days > 0 else None
        yield
        if task:
            task.cancel()
        repo.close()

    app = FastAPI(title="Logging Module", version="1.0.0", lifespan=lifespan,
                  description="Збір, парсинг, зберігання, перегляд та експорт логів")
    app.state.settings, app.state.repo, app.state.service = settings, repo, service

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        resp = await call_next(request)
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("X-Frame-Options", "DENY")
        resp.headers.setdefault("Cache-Control", "no-store")
        if request.url.path.startswith("/ui"):
            resp.headers.setdefault("Content-Security-Policy",
                                    "default-src 'self'; style-src 'self'; script-src 'self'")
        return resp

    @app.exception_handler(StorageUnavailable)
    async def storage_down(_: Request, exc: StorageUnavailable):
        log.error("storage unavailable: %s", exc)
        return JSONResponse({"detail": "Сховище логів тимчасово недоступне, повторіть запит пізніше"},
                            status_code=503, headers={"Retry-After": "5"})

    # --- службові -------------------------------------------------------------
    @app.get("/health", tags=["service"])
    def health():
        try:
            repo.ping()
        except StorageUnavailable:
            return JSONResponse({"status": "degraded", "database": "down"}, status_code=503)
        return {"status": "ok", "database": "up", "time": datetime.now(timezone.utc).isoformat()}

    @app.get("/", include_in_schema=False)
    def root():
        return RedirectResponse("/ui/")

    # --- приймання -----------------------------------------------------------------
    async def _read_body(request: Request) -> str:
        declared = request.headers.get("content-length")
        if declared and declared.isdigit() and int(declared) > settings.max_body_bytes:
            raise HTTPException(413, "Тіло запиту завелике")
        body = await request.body()
        if len(body) > settings.max_body_bytes:
            raise HTTPException(413, "Тіло запиту завелике")
        try:
            return body.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise HTTPException(400, "Очікується кодування UTF-8") from None

    async def _ingest(payload: str, fmt: str | None, source: str | None, filename: str | None = None):
        try:
            result: IngestResult = await run_in_threadpool(service.ingest, payload, fmt, source, filename)
        except BatchTooLarge as exc:
            raise HTTPException(413, str(exc)) from None
        except UnknownFormat as exc:
            raise HTTPException(400, str(exc)) from None
        # усі записи відхилено -> 422, часткова помилка -> 200 з переліком помилок
        code = 422 if result.received and result.failed == result.received else 200
        return JSONResponse(result.model_dump(), status_code=code)

    @app.post("/api/v1/logs", tags=["ingest"], dependencies=[Depends(require_ingest)],
              response_model=IngestResult)
    async def ingest_json(request: Request, source: str | None = Query(None, max_length=128)):
        """JSON-об'єкт, масив об'єктів або NDJSON."""
        return await _ingest(await _read_body(request), "json", source)

    @app.post("/api/v1/logs/text", tags=["ingest"], dependencies=[Depends(require_ingest)],
              response_model=IngestResult)
    async def ingest_text(request: Request, source: str | None = Query(None, max_length=128)):
        """Текстові рядки (text/plain) за шаблоном TEXT_LOG_PATTERN."""
        return await _ingest(await _read_body(request), "text", source)

    @app.post("/api/v1/import", tags=["ingest"], dependencies=[Depends(require_ingest)],
              response_model=IngestResult)
    async def import_file(file: UploadFile = File(...), source: str | None = Form(None),
                          format: Literal["auto", "json", "text"] = Form("auto")):
        """Імпорт файлу .txt / .log / .json / .jsonl."""
        data = await file.read(settings.max_body_bytes + 1)
        if len(data) > settings.max_body_bytes:
            raise HTTPException(413, "Файл завеликий")
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise HTTPException(400, "Очікується кодування UTF-8") from None
        return await _ingest(text, None if format == "auto" else format, source or None, file.filename)

    # --- перегляд та експорт ---------------------------------------------------------
    def query_params(
        q: str | None = Query(None, max_length=200, description="пошук за текстом"),
        level: list[str] = Query(default=[]),
        source: str | None = Query(None),
        time_from: datetime | None = Query(None, alias="from"),
        time_to: datetime | None = Query(None, alias="to"),
        sort_by: Literal["timestamp", "level", "source", "id"] = "timestamp",
        order: Literal["asc", "desc"] = "desc",
    ) -> dict:
        bad = [l for l in level if l.upper() not in ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")]
        if bad:
            raise HTTPException(422, f"Невідомий рівень: {', '.join(bad)}")
        norm = lambda d: d if d is None or d.tzinfo else d.replace(tzinfo=timezone.utc)
        if time_from and time_to and norm(time_from) > norm(time_to):
            raise HTTPException(422, "'from' пізніше за 'to'")
        return dict(q=q or None, levels=level, source=source or None, time_from=norm(time_from),
                    time_to=norm(time_to), sort_by=sort_by, order=order)

    @app.get("/api/v1/logs", tags=["view"], dependencies=[Depends(require_read)], response_model=Page)
    async def list_logs(params: dict = Depends(query_params), page: int = Query(1, ge=1),
                        page_size: int = Query(50, ge=1)):
        page_size = min(page_size, settings.page_size_max)
        return await run_in_threadpool(repo.search, LogQuery(**params, page=page, page_size=page_size))

    @app.get("/api/v1/logs/export", tags=["view"], dependencies=[Depends(require_read)])
    async def export_logs(params: dict = Depends(query_params), format: Literal["csv", "json"] = "csv",
                          include_raw: bool = False):
        """Експорт усіх записів, що відповідають тим самим фільтрам, що й перегляд."""
        rows = repo.iter_all(LogQuery(**params, page=1, page_size=1), settings.export_max_rows)
        # перший запис читаємо до початку потоку: якщо БД недоступна, віддамо 503, а не обірвану відповідь
        first = await run_in_threadpool(next, rows, None)
        stream = itertools.chain([first] if first else [], rows)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        if format == "csv":
            body, media = to_csv(stream, include_raw), "text/csv; charset=utf-8"
        else:
            body, media = to_json(stream, include_raw), "application/json; charset=utf-8"
        return StreamingResponse(body, media_type=media, headers={
            "Content-Disposition": f'attachment; filename="logs-{stamp}.{format}"'})

    @app.get("/api/v1/sources", tags=["view"], dependencies=[Depends(require_read)])
    async def list_sources():
        return {"sources": await run_in_threadpool(repo.sources)}

    app.mount("/ui", StaticFiles(directory=STATIC, html=True), name="ui")
    return app


async def _retention_loop(repo: LogRepository, settings: Settings) -> None:
    """Політика зберігання: раз на годину видаляє записи старші за RETENTION_DAYS."""
    while True:
        try:
            removed = await run_in_threadpool(repo.purge_older_than, settings.retention_days)
            if removed:
                log.info("retention: видалено %d записів", removed)
        except StorageUnavailable:
            log.warning("retention: база недоступна, повторю пізніше")
        except Exception:
            log.exception("retention: помилка")
        await asyncio.sleep(3600)


def get_app() -> FastAPI:       # uvicorn app.main:get_app --factory
    return create_app()
