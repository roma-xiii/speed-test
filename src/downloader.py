"""Последовательная HTTP(S)-загрузка и расчёт результатов замера."""

import http.client
import socket
import time
from email.message import Message
from typing import Protocol
from urllib.error import HTTPError, URLError
from urllib.request import urlopen

from models import RequestProgress, RequestResult, SpeedTestResult

REQUEST_COUNT = 10
CHUNK_SIZE = 64 * 1024
DEFAULT_TIMEOUT_SECONDS = 30.0


class DownloadObserver(Protocol):
    """Интерфейс получателя прогресса и завершённых запросов."""

    def on_request_started(self, request_number: int) -> None:
        """Вызывается перед открытием одного из HTTP-запросов."""
        ...

    def on_progress(self, progress: RequestProgress) -> None:
        """Вызывается после чтения очередной порции тела ответа."""
        ...

    def on_request_completed(self, result: RequestResult) -> None:
        """Вызывается после полного чтения и закрытия ответа."""
        ...


class DownloadError(Exception):
    """Ошибка загрузки с номером запроса и причиной."""

    def __init__(self, request_number: int, reason: str) -> None:
        """Сохраняет номер неудачного запроса и причину ошибки."""
        self.request_number = request_number
        self.reason = reason
        super().__init__(f"Request {request_number} failed: {reason}")


def run_speed_test(
    url: str,
    observer: DownloadObserver | None = None,
    *,
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
) -> SpeedTestResult:
    """Выполняет десять последовательных замеров по одному URL.

    Каждая следующая загрузка начинается только после полного чтения
    и закрытия предыдущего ответа.
    """
    request_result_list: list[RequestResult] = []
    for request_number in range(1, REQUEST_COUNT + 1):
        request_result_list.append(
            measure_request(
                url,
                request_number,
                observer,
                timeout_seconds=timeout_seconds,
            )
        )
    return SpeedTestResult(tuple(request_result_list))


def measure_request(
    url: str,
    request_number: int,
    observer: DownloadObserver | None = None,
    *,
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
) -> RequestResult:
    """Выполняет один GET-замер и возвращает результат загрузки.

    Следует редиректам, измеряет время от начала запроса до полного чтения
    тела, считает только байты конечного ответа и сообщает прогресс наблюдателю.
    """
    if observer is not None:
        observer.on_request_started(request_number)

    started_at = time.perf_counter()
    try:
        response = urlopen(url, timeout=timeout_seconds)
    except HTTPError as error:
        reason = f"HTTP {error.code} {error.reason}"
        error.close()
        raise DownloadError(
            request_number,
            reason,
        ) from error
    except _DOWNLOAD_EXCEPTIONS as error:
        raise DownloadError(request_number, _describe_error(error)) from error

    with response:
        downloaded_bytes = _read_response_body(
            response,
            request_number,
            started_at,
            observer,
        )

    duration_seconds = time.perf_counter() - started_at
    result = RequestResult(
        request_number=request_number,
        downloaded_bytes=downloaded_bytes,
        duration_seconds=duration_seconds,
    )
    if observer is not None:
        observer.on_request_completed(result)
    return result


# Внутренняя реализация загрузки одного ответа.

_DOWNLOAD_EXCEPTIONS = (
    URLError,
    TimeoutError,
    OSError,
    ValueError,
    http.client.HTTPException,
)


class _ReadableHTTPResponse(Protocol):
    """Минимальный интерфейс HTTP-ответа, нужный для чтения тела."""

    headers: Message

    def read1(self, size: int = -1) -> bytes:
        """Читает не больше указанного числа байтов из тела ответа."""
        ...


def _read_response_body(
    response: _ReadableHTTPResponse,
    request_number: int,
    started_at: float,
    observer: DownloadObserver | None,
) -> int:
    """Читает тело порциями, сообщает прогресс и проверяет его размер."""
    try:
        expected_bytes = _get_expected_bytes(
            response.headers.get("Content-Length")
        )
    except ValueError as error:
        raise DownloadError(request_number, str(error)) from error

    downloaded_bytes = 0
    while True:
        try:
            chunk = response.read1(CHUNK_SIZE)
        except _DOWNLOAD_EXCEPTIONS as error:
            raise DownloadError(
                request_number,
                _describe_error(error),
            ) from error
        if not chunk:
            break

        downloaded_bytes += len(chunk)
        if observer is not None:
            observer.on_progress(
                RequestProgress(
                    request_number=request_number,
                    downloaded_bytes=downloaded_bytes,
                    expected_bytes=expected_bytes,
                    elapsed_seconds=time.perf_counter() - started_at,
                )
            )

    if expected_bytes is not None and downloaded_bytes != expected_bytes:
        raise DownloadError(
            request_number,
            "response body size differs from declared size: "
            f"expected {expected_bytes} bytes, received {downloaded_bytes}",
        )
    return downloaded_bytes


def _get_expected_bytes(content_length: str | None) -> int | None:
    """Извлекает размер тела; отклоняет некорректный Content-Length."""
    if content_length is None:
        return None
    try:
        expected_bytes = int(content_length)
    except ValueError as error:
        raise ValueError("invalid Content-Length header") from error
    if expected_bytes < 0:
        raise ValueError("invalid negative Content-Length header")
    return expected_bytes


def _describe_error(error: BaseException) -> str:
    """Преобразует исключение загрузки в понятную причину ошибки."""
    if isinstance(error, http.client.IncompleteRead):
        return "response body ended before declared size"
    if isinstance(error, URLError):
        if isinstance(error.reason, socket.gaierror):
            return "could not resolve the server name (DNS lookup failed)"
        return str(error.reason)
    message = str(error)
    return message if message else type(error).__name__
