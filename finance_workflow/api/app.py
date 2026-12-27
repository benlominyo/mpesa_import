"""FastAPI composition for the loopback-only finance review API."""

from __future__ import annotations

import ipaddress
import json
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit
from uuid import UUID

from fastapi import FastAPI, File, Query, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from ..sqlite_store import DEFAULT_SQLITE_PATH
from . import API_VERSION
from .schemas import (
    ApiError,
    ApplyRequest,
    ApplyResponse,
    DecisionRequest,
    DeleteTermRequest,
    DeleteTermResponse,
    HealthResponse,
    ImportPreview,
    LabelGroupPage,
    LedgerChangeRequest,
    LedgerChangeResponse,
    MonthlyAnalytics,
    TrendsResponse,
    RefreshResponse,
    SavedTermList,
    TaxonomyResponse,
    TransactionPage,
    WorkbookStatus,
)
from .services import MAX_PDF_BYTES, ApiServiceError, FinanceApiService

MAX_MULTIPART_OVERHEAD = 1024 * 1024
LOOPBACK_NAMES = {"localhost"}


class RequestBodyLimitMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope.get("path") != "/api/v1/imports/preview":
            await self.app(scope, receive, send)
            return

        headers = {key.lower(): value for key, value in scope.get("headers", [])}
        maximum = MAX_PDF_BYTES + MAX_MULTIPART_OVERHEAD
        content_length = headers.get(b"content-length")
        if content_length:
            try:
                too_large = int(content_length) > maximum
            except ValueError:
                response = JSONResponse(
                    status_code=400,
                    content={"code": "invalid_request", "message": "Request parameters are invalid."},
                )
                await response(scope, receive, send)
                return
            if too_large:
                response = JSONResponse(
                    status_code=413,
                    content={"code": "upload_too_large", "message": "PDF uploads must not exceed 25 MiB."},
                )
                await response(scope, receive, send)
                return

        received = 0

        async def bounded_receive():
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > maximum:
                    raise RequestBodyTooLarge
            return message

        try:
            await self.app(scope, bounded_receive, send)
        except RequestBodyTooLarge:
            response = JSONResponse(
                status_code=413,
                content={"code": "upload_too_large", "message": "PDF uploads must not exceed 25 MiB."},
            )
            await response(scope, receive, send)


class RequestBodyTooLarge(Exception):
    pass


DEV_ORIGIN = "http://127.0.0.1:5173"


def _is_allowed_mutation_origin(origin: str | None, request_host: str) -> bool:
    """Mutations need an Origin that is the app's own origin, or the fixed Vite dev origin."""
    if not origin:
        return False
    if origin == DEV_ORIGIN:
        return True
    try:
        parsed = urlsplit(origin)
        origin_is_local = parsed.scheme == "http" and _is_loopback_host(parsed.hostname)
    except ValueError:
        return False
    return origin_is_local and parsed.netloc.casefold() == request_host.casefold()


def _is_loopback_host(host: str | None) -> bool:
    if not host:
        return False
    normalized = host.strip().strip("[]").casefold().rstrip(".")
    if normalized in LOOPBACK_NAMES:
        return True
    try:
        return ipaddress.ip_address(normalized).is_loopback
    except ValueError:
        return False


DEFAULT_WEB_DIST = Path(__file__).resolve().parents[2] / "web" / "dist"


def create_app(
    workbook_path: Path | str,
    sqlite_path: Path | str = DEFAULT_SQLITE_PATH,
    *,
    web_dist: Path | None = None,
) -> FastAPI:
    """Build the app. ``web_dist=None`` means the repo's ``web/dist``; the UI is
    served from ``/`` only when that folder has an ``index.html``."""
    service = FinanceApiService(workbook_path, sqlite_path)
    app = FastAPI(
        title="Local Finance Review API",
        version=API_VERSION,
        description="Loopback-only API. Excel remains canonical; SQLite is a rebuildable local index.",
    )
    app.state.finance_service = service
    app.add_middleware(RequestBodyLimitMiddleware)

    contract_path = Path(__file__).with_name("openapi.json")

    def frozen_openapi():
        if app.openapi_schema is None:
            app.openapi_schema = json.loads(contract_path.read_text(encoding="utf-8"))
        return app.openapi_schema

    app.openapi = frozen_openapi

    @app.exception_handler(ApiServiceError)
    async def service_error_handler(_request: Request, exc: ApiServiceError) -> JSONResponse:
        body = ApiError(code=exc.code, message=exc.message)
        return JSONResponse(status_code=exc.status_code, content=body.dict())

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(_request: Request, _exc: RequestValidationError) -> JSONResponse:
        body = ApiError(code="invalid_request", message="Request parameters are invalid.")
        return JSONResponse(status_code=422, content=body.dict())

    @app.exception_handler(Exception)
    async def unexpected_error_handler(_request: Request, _exc: Exception) -> JSONResponse:
        body = ApiError(code="internal_error", message="The request could not be completed.")
        return JSONResponse(status_code=500, content=body.dict())

    @app.middleware("http")
    async def enforce_local_mutations(request: Request, call_next):
        if request.url.path.startswith("/api/"):
            try:
                host_header = urlsplit(f"//{request.headers.get('host', '')}").hostname
            except ValueError:
                host_header = None
            if not _is_loopback_host(host_header):
                return JSONResponse(
                    status_code=403,
                    content={"code": "host_not_allowed", "message": "Requests must use a loopback host."},
                )
        if request.url.path.startswith("/api/") and request.method in {"POST", "PUT", "PATCH", "DELETE"}:
            if not _is_allowed_mutation_origin(request.headers.get("origin"), request.headers.get("host", "")):
                return JSONResponse(
                    status_code=403,
                    content={"code": "origin_not_allowed", "message": "Request origin is not allowed."},
                )
        try:
            return await call_next(request)
        except Exception:
            return JSONResponse(
                status_code=500,
                content={"code": "internal_error", "message": "The request could not be completed."},
            )

    @app.get("/api/v1/health", response_model=HealthResponse)
    def health() -> HealthResponse:
        loaded = service.status().ready
        return HealthResponse(status="ok", api_version=API_VERSION, workbook_loaded=loaded)

    @app.get("/api/v1/workbook/status", response_model=WorkbookStatus)
    def workbook_status() -> WorkbookStatus:
        return service.status()

    @app.post("/api/v1/workbook/refresh", response_model=RefreshResponse)
    def workbook_refresh() -> RefreshResponse:
        return RefreshResponse(**service.refresh())

    @app.get("/api/v1/transactions", response_model=TransactionPage)
    def transactions(
        page: int = Query(1, ge=1, le=10000),
        page_size: int = Query(25, ge=1, le=100),
        period: str | None = Query(None, pattern=r"^[0-9]{4}-(0[1-9]|1[0-2])$"),
        review_status: str | None = Query(None, pattern=r"^(pending|owner-approved)$"),
        q: str | None = Query(None, max_length=120),
    ) -> TransactionPage:
        return service.transactions(
            page=page, page_size=page_size, period=period, review_status=review_status, q=q,
        )

    @app.get("/api/v1/taxonomy", response_model=TaxonomyResponse)
    def taxonomy() -> TaxonomyResponse:
        return service.taxonomy()

    @app.get("/api/v1/taxonomy/terms", response_model=SavedTermList)
    def list_saved_terms() -> SavedTermList:
        return service.saved_terms()

    @app.post("/api/v1/taxonomy/terms/delete", response_model=DeleteTermResponse)
    def delete_saved_term(body: DeleteTermRequest) -> DeleteTermResponse:
        return service.delete_term(body)

    @app.post("/api/v1/imports/preview", response_model=ImportPreview, status_code=201)
    def create_import_preview(statement: UploadFile = File(...)) -> ImportPreview:
        try:
            if statement.content_type not in {"application/pdf", "application/octet-stream"}:
                raise ApiServiceError(422, "invalid_pdf", "The selected file is not a readable PDF statement.")
            return service.create_preview(statement.file)
        finally:
            statement.file.close()

    @app.get("/api/v1/imports/{preview_id}", response_model=ImportPreview)
    def get_import_preview(preview_id: UUID) -> ImportPreview:
        return service.get_preview(preview_id)

    @app.put("/api/v1/imports/{preview_id}/decisions", response_model=ImportPreview)
    def stage_import_decisions(preview_id: UUID, body: DecisionRequest) -> ImportPreview:
        return service.resolve(preview_id, body)

    @app.post("/api/v1/imports/{preview_id}/apply", response_model=ApplyResponse)
    def apply_import_preview(preview_id: UUID, body: ApplyRequest) -> ApplyResponse:
        return service.apply(preview_id, body)

    @app.get("/api/v1/ledger/groups", response_model=LabelGroupPage)
    def list_label_groups(
        status: Literal["needs_review", "all"] = Query("needs_review"),
        q: str | None = Query(None, max_length=120),
        page: int = Query(1, ge=1, le=10000),
        page_size: int = Query(25, ge=1, le=100),
    ) -> LabelGroupPage:
        return service.label_groups(status=status, q=q, page=page, page_size=page_size)

    @app.post("/api/v1/ledger/changes", response_model=LedgerChangeResponse)
    def submit_ledger_changes(body: LedgerChangeRequest) -> LedgerChangeResponse:
        return service.submit_ledger_changes(body)

    @app.get("/api/v1/analytics/monthly", response_model=MonthlyAnalytics)
    def monthly_analytics(
        period: str = Query(..., pattern=r"^[0-9]{4}-(0[1-9]|1[0-2])$"),
        food_root_id: str | None = Query(None, max_length=128),
        flow_expense: str | None = Query(None, max_length=128),
        flow_income: str | None = Query(None, max_length=128),
        flow_transfer: str | None = Query(None, max_length=128),
        flow_refund: str | None = Query(None, max_length=128),
    ) -> MonthlyAnalytics:
        # A missing semantic is sent as "" so build_food_share reports it by name.
        flow_mapping = {
            "expense": flow_expense or "", "income": flow_income or "",
            "transfer": flow_transfer or "", "refund": flow_refund or "",
        }
        return service.monthly_analytics(period, food_root_id, flow_mapping)

    @app.get("/api/v1/analytics/trends", response_model=TrendsResponse)
    def analytics_trends(category: str | None = Query(None, max_length=128)) -> TrendsResponse:
        return service.trends(category)

    dist = DEFAULT_WEB_DIST if web_dist is None else Path(web_dist)
    if (dist / "index.html").is_file():
        # Mounted last so every /api route above, and its Host/Origin checks, wins.
        app.mount("/", StaticFiles(directory=dist, html=True), name="web")

    return app