import uuid
from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse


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


def register_exception_handlers(app) -> None:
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
