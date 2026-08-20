from __future__ import annotations

from fastapi import HTTPException, Request, status
from fastapi.responses import JSONResponse

from shared.constants import ErrorCode


class AppError(HTTPException):
    def __init__(
        self,
        error_code: str,
        message: str,
        http_status: int = status.HTTP_400_BAD_REQUEST,
    ) -> None:
        self.error_code = error_code
        super().__init__(status_code=http_status, detail=message)


async def app_error_handler(request: Request, exc: AppError) -> JSONResponse:
    request_id = getattr(request.state, "request_id", None)
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "error_code": exc.error_code,
            "message": exc.detail,
            "request_id": request_id,
        },
    )


async def http_error_handler(request: Request, exc: HTTPException) -> JSONResponse:
    request_id = getattr(request.state, "request_id", None)
    code = ErrorCode.INTERNAL_ERROR
    if exc.status_code == 401:
        code = ErrorCode.UNAUTHORIZED
    elif exc.status_code == 403:
        code = ErrorCode.FORBIDDEN
    elif exc.status_code == 404:
        code = ErrorCode.NOT_FOUND
    elif exc.status_code == 409:
        code = ErrorCode.CONFLICT
    elif exc.status_code == 429:
        code = ErrorCode.RATE_LIMITED
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "error_code": code,
            "message": exc.detail if isinstance(exc.detail, str) else "Request failed.",
            "request_id": request_id,
        },
    )


async def unhandled_error_handler(request: Request, exc: Exception) -> JSONResponse:
    request_id = getattr(request.state, "request_id", None)
    return JSONResponse(
        status_code=500,
        content={
            "error_code": ErrorCode.INTERNAL_ERROR,
            "message": "An unexpected error occurred.",
            "request_id": request_id,
        },
    )
