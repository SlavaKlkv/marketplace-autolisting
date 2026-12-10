"""Централизованная таксономия ошибок и обработчики исключений FastAPI (разделы 12 и 19.2 ТЗ)."""

from enum import StrEnum
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.logging_config import get_logger

logger = get_logger(__name__)


class ErrorCategory(StrEnum):
    """Классы ошибок для маршрутизации повторов и безопасных ответов пользователю."""

    AUTH_CONFIG = "AUTH_CONFIG"
    RATE_LIMIT = "RATE_LIMIT"
    TIMEOUT = "TIMEOUT"
    NETWORK = "NETWORK"
    PROVIDER_UNAVAILABLE = "PROVIDER_UNAVAILABLE"
    INVALID_RESPONSE = "INVALID_RESPONSE"
    SCHEMA_VALIDATION = "SCHEMA_VALIDATION"
    BUSINESS_VALIDATION = "BUSINESS_VALIDATION"
    UPLOAD_VALIDATION = "UPLOAD_VALIDATION"
    INFRASTRUCTURE = "INFRASTRUCTURE"
    INTERNAL_DEFECT = "INTERNAL_DEFECT"


class UploadErrorCode(StrEnum):
    """Канонические коды отказа загрузки файлов из раздела 12 ТЗ."""

    FILE_TOO_LARGE = "FILE_TOO_LARGE"
    TASK_SIZE_EXCEEDED = "TASK_SIZE_EXCEEDED"
    TOO_MANY_FILES = "TOO_MANY_FILES"
    UNSUPPORTED_FORMAT = "UNSUPPORTED_FORMAT"
    INVALID_FILE = "INVALID_FILE"
    PDF_PAGE_LIMIT = "PDF_PAGE_LIMIT"
    PDF_ENCRYPTED = "PDF_ENCRYPTED"
    UPLOAD_URL_EXPIRED = "UPLOAD_URL_EXPIRED"
    NETWORK_ERROR = "NETWORK_ERROR"
    STORAGE_ERROR = "STORAGE_ERROR"
    CHECKSUM_MISMATCH = "CHECKSUM_MISMATCH"


class AppError(Exception):
    """Базовое доменное и прикладное исключение с безопасным представлением для клиента."""

    def __init__(
        self,
        *,
        code: str,
        message: str,
        category: ErrorCategory,
        http_status: int = 400,
        retryable: bool = False,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.category = category
        self.http_status = http_status
        self.retryable = retryable


def _resolve_request_id(request: Request) -> str:
    """Извлекает `request_id` из `request.state`, заголовка `X-Request-ID` или генерирует новый."""
    state_request_id = getattr(request.state, "request_id", None)
    if isinstance(state_request_id, str) and state_request_id.strip():
        return state_request_id.strip()
    header_value = request.headers.get("X-Request-ID")
    return header_value.strip() if header_value and header_value.strip() else str(uuid4())


def register_exception_handlers(app: FastAPI) -> None:
    """Регистрирует единые обработчики ошибок без раскрытия внутренних деталей."""

    @app.exception_handler(AppError)
    async def handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        request_id = _resolve_request_id(request)
        log_method = logger.error if exc.http_status >= 500 else logger.warning
        log_method(
            "app_error",
            code=exc.code,
            category=exc.category.value,
            http_status=exc.http_status,
            retryable=exc.retryable,
            request_id=request_id,
        )
        return JSONResponse(
            status_code=exc.http_status,
            content={
                "error": {
                    "code": exc.code,
                    "category": exc.category.value,
                    "message": exc.message,
                    "retryable": exc.retryable,
                    "request_id": request_id,
                }
            },
            headers={"X-Request-ID": request_id},
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        request_id = _resolve_request_id(request)
        logger.warning(
            "request_validation_failed",
            errors_count=len(exc.errors()),
            request_id=request_id,
        )
        return JSONResponse(
            status_code=422,
            content={
                "error": {
                    "code": "REQUEST_VALIDATION_FAILED",
                    "category": ErrorCategory.SCHEMA_VALIDATION.value,
                    "message": "Проверьте корректность переданных параметров запроса.",
                    "retryable": False,
                    "request_id": request_id,
                }
            },
            headers={"X-Request-ID": request_id},
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        request_id = _resolve_request_id(request)
        logger.exception("unhandled_exception", request_id=request_id, exc_info=exc)
        return JSONResponse(
            status_code=500,
            content={
                "error": {
                    "code": "INTERNAL_ERROR",
                    "category": ErrorCategory.INTERNAL_DEFECT.value,
                    "message": "Внутренняя ошибка сервиса. Повторите попытку позже.",
                    "retryable": False,
                    "request_id": request_id,
                }
            },
            headers={"X-Request-ID": request_id},
        )
