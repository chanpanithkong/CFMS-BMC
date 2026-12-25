from decimal import InvalidOperation
import logging
import uuid
from fastapi import HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError, NoResultFound, StatementError

logger = logging.getLogger("cfms.api")


class AppError(HTTPException):
    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        recovery: str = "Review request state and retry if appropriate.",
        details: dict | None = None,
    ):
        self.code = code
        self.message = message
        self.recovery = recovery
        self.details = details or {}
        super().__init__(
            status_code=status_code,
            detail={
                "code": code,
                "message": message,
                "recovery": recovery,
                "details": self.details,
                "correlation_id": str(uuid.uuid4()),
            },
        )


def _error_response(request: Request, status_code: int, code: str, message: str, details: dict | None = None) -> JSONResponse:
    corr = request.headers.get("X-Correlation-Id") or str(uuid.uuid4())
    recovery = "Correct the request and try again." if status_code < 500 else "Try again; quote the correlation ID to support."
    return JSONResponse(
        status_code=status_code,
        content={
            "ok": False,
            "error": {"code": code, "message": message, "recovery": recovery, "details": details or {}, "correlation_id": corr},
            "detail": message,
            "code": code,
            "correlation_id": corr,
        },
    )


def register_exception_handlers(app) -> None:
    @app.exception_handler(RequestValidationError)
    async def request_validation_handler(request: Request, exc: RequestValidationError):
        fields = [{"field": ".".join(str(p) for p in e["loc"]), "problem": e["msg"]} for e in exc.errors()]
        return _error_response(request, 422, "VALIDATION_ERROR", "The request has missing or invalid fields.", {"fields": fields})

    @app.exception_handler(KeyError)
    async def missing_field_handler(request: Request, exc: KeyError):
        logger.warning("missing field %s on %s", exc, request.url.path)
        return _error_response(request, 422, "VALIDATION_ERROR", f"Required field {exc} is missing.")

    @app.exception_handler(ValueError)
    @app.exception_handler(InvalidOperation)
    async def invalid_value_handler(request: Request, exc: Exception):
        logger.warning("invalid value on %s: %s", request.url.path, type(exc).__name__)
        return _error_response(request, 422, "VALIDATION_ERROR", "A field has an invalid value or format.")

    @app.exception_handler(StatementError)
    async def statement_error_handler(request: Request, exc: StatementError):
        if isinstance(exc, IntegrityError):
            text = str(exc.orig).lower()
            if "unique" in text or "duplicate" in text:
                return _error_response(request, 409, "DUPLICATE_RECORD", "A record with the same reference already exists.")
            return _error_response(request, 422, "INVALID_REFERENCE", "The request refers to a missing record or omits a required value.")
        logger.exception("database error on %s", request.url.path)
        return _error_response(request, 500, "DATABASE_ERROR", "The request could not be saved.")

    @app.exception_handler(NoResultFound)
    async def no_result_handler(request: Request, exc: NoResultFound):
        return _error_response(request, 404, "NOT_FOUND", "A referenced record was not found in your outlet.")

    @app.exception_handler(AppError)
    async def app_error_handler(request: Request, exc: AppError):
        corr = request.headers.get("X-Correlation-Id") or str(uuid.uuid4())
        payload = {
            "ok": False,
            "error": {
                "code": exc.code,
                "message": exc.message,
                "recovery": exc.recovery,
                "details": exc.details,
                "correlation_id": corr,
            },
            "detail": exc.message,
            "code": exc.code,
            "correlation_id": corr,
        }
        return JSONResponse(status_code=exc.status_code, content=payload)
