from fastapi import FastAPI, Request, status
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette.exceptions import HTTPException as StarletteHTTPException


class ErrorDetail(BaseModel):
    code: str
    message: str


class ErrorOut(BaseModel):
    error: ErrorDetail


class AppError(Exception):
    status_code = status.HTTP_400_BAD_REQUEST
    code = "BAD_REQUEST"

    def __init__(self, message: str, code: str | None = None):
        super().__init__(message)
        self.message = message
        if code:
            self.code = code


class NotFound(AppError):
    status_code = status.HTTP_404_NOT_FOUND
    code = "NOT_FOUND"


class InvalidSlot(AppError):
    status_code = status.HTTP_422_UNPROCESSABLE_CONTENT
    code = "INVALID_SLOT"


class Conflict(AppError):
    status_code = status.HTTP_409_CONFLICT
    code = "CONFLICT"


def _body(code: str, message: str, **extra) -> dict:
    return {"error": {"code": code, "message": message, **extra}}


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _app_error(_: Request, exc: AppError):
        return JSONResponse(status_code=exc.status_code, content=_body(exc.code, exc.message))

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_: Request, exc: RequestValidationError):
        fields = [
            {"field": ".".join(str(p) for p in err["loc"] if p != "body"), "message": err["msg"]}
            for err in exc.errors()
        ]
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            content=jsonable_encoder(_body("VALIDATION_ERROR", "The request is not valid.", fields=fields)),
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(_: Request, exc: StarletteHTTPException):
        return JSONResponse(
            status_code=exc.status_code,
            content=_body("HTTP_ERROR", str(exc.detail)),
            headers=getattr(exc, "headers", None),
        )


ERROR_STATUS = {
    "DOCTOR_NOT_FOUND": 404,
    "PATIENT_NOT_FOUND": 404,
    "APPOINTMENT_NOT_FOUND": 404,
    "SLOT_TAKEN": 409,
    "PATIENT_BUSY": 409,
    "ALREADY_CANCELLED": 409,
    "APPOINTMENT_CANCELLED": 409,
    "APPOINTMENT_STARTED": 409,
    "PATIENT_EXISTS": 409,
    "SLOT_IN_PAST": 422,
    "TOO_SOON": 422,
    "OUTSIDE_WORKING_HOURS": 422,
    "SLOT_NOT_ALIGNED": 422,
    "SAME_SLOT": 422,
    "VALIDATION_ERROR": 422,
}


def documented(*codes: str) -> dict[int | str, dict]:
    grouped: dict[int, list[str]] = {}
    for code in (*codes, "VALIDATION_ERROR"):
        grouped.setdefault(ERROR_STATUS[code], []).append(code)
    return {
        status_code: {"description": ", ".join(dict.fromkeys(names)), "model": ErrorOut}
        for status_code, names in sorted(grouped.items())
    }
