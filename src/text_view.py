"""Текстовый вывод результатов замера без перерисовки терминала."""

from typing import TextIO

from downloader import DownloadError, DownloadObserver
from models import RequestProgress, RequestResult, SpeedTestResult


class TextDownloadObserver(DownloadObserver):
    """Печатает строку после каждой завершённой загрузки."""

    def __init__(self, stream: TextIO) -> None:
        self._stream = stream

    def on_progress(self, progress: RequestProgress) -> None:
        """Не обновляет терминал: живой прогресс появится в отдельном представлении."""
        return None

    def on_request_completed(self, result: RequestResult) -> None:
        """Печатает номер запроса, длительность и объём тела."""
        print(
            f"Request {result.request_number}: "
            f"{result.duration_seconds:.3f} s, "
            f"{result.downloaded_bytes} bytes",
            file=self._stream,
        )


def print_summary(result: SpeedTestResult, stream: TextIO) -> None:
    """Печатает итоговые метрики замера."""
    print(f"Average time: {result.average_duration_seconds:.3f} s", file=stream)
    print(f"Total volume: {result.total_downloaded_bytes} bytes", file=stream)
    print(f"Speed: {result.speed_mbps:.2f} Mbit/s", file=stream)


def print_error(error: DownloadError, stream: TextIO) -> None:
    """Печатает номер неудачного запроса и причину ошибки."""
    print(f"Error: {error}", file=stream)
