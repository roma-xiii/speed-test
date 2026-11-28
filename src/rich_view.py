"""Живой терминальный интерфейс замера на основе Rich."""

from __future__ import annotations

import threading
import time
from collections.abc import Sequence
from dataclasses import replace
from enum import Enum, auto
from types import TracebackType
from typing import TextIO

from rich.console import Console, Group, RenderableType
from rich.live import Live
from rich.progress_bar import ProgressBar
from rich.spinner import Spinner
from rich.table import Table
from rich.text import Text

from downloader import REQUEST_COUNT, DownloadError, DownloadObserver
from models import RequestProgress, RequestResult, SpeedTestResult

REFRESH_PER_SECOND = 10.0


class _RequestState(Enum):
    """Состояние запроса, которое показывается в терминале."""

    IDLE = auto()
    WAITING = auto()
    DOWNLOADING = auto()
    COMPLETED = auto()
    FAILED = auto()


def format_bytes(byte_count: int) -> str:
    """Форматирует число байтов в удобочитаемые единицы."""
    units = ("B", "KB", "MB", "GB", "TB")
    value = float(byte_count)
    unit_index = 0
    while value >= 1024.0 and unit_index < len(units) - 1:
        value /= 1024.0
        unit_index += 1
    if unit_index == 0:
        return f"{byte_count} {units[unit_index]}"
    return f"{value:.1f} {units[unit_index]}"


def build_progress_renderable(
    progress: RequestProgress | None,
    completed_results: Sequence[RequestResult],
    *,
    request_state: _RequestState = _RequestState.DOWNLOADING,
) -> RenderableType:
    """Собирает отображение текущего запроса и таблицы завершённых."""
    parts: list[RenderableType] = []
    if progress is not None:
        parts.extend(_build_current_request(progress, request_state))
    elif not completed_results:
        parts.append(Text("Preparing speed test...", style="dim"))
    completed_table = _build_completed_table(completed_results)
    if completed_table is not None:
        if parts:
            parts.append(Text(""))
        parts.append(completed_table)
    return Group(*parts)


def _build_current_request(
    progress: RequestProgress,
    request_state: _RequestState,
) -> list[RenderableType]:
    """Строит строку текущего запроса с баром или индикатором загрузки."""
    header = Text()
    header.append(
        f"Request {progress.request_number}/{REQUEST_COUNT}",
        style="bold",
    )
    header.append(f"  {progress.downloaded_bytes} bytes")
    header.append(f"  {progress.elapsed_seconds:.1f} s", style="dim")

    expected_bytes = progress.expected_bytes
    if expected_bytes is not None:
        if expected_bytes > 0:
            percent = min(
                progress.downloaded_bytes / expected_bytes * 100.0,
                100.0,
            )
        else:
            percent = 100.0
        header.append(f"  {percent:.0f}%", style="bold")
        if request_state is _RequestState.FAILED:
            header.append("  failed", style="bold red")
            return [header]
        if request_state in (_RequestState.WAITING, _RequestState.DOWNLOADING):
            return [
                header,
                ProgressBar(
                    total=float(expected_bytes),
                    completed=float(progress.downloaded_bytes),
                ),
            ]
        return [header]

    if request_state is _RequestState.FAILED:
        header.append("  failed", style="bold red")
        return [header]
    if request_state is _RequestState.COMPLETED:
        header.append("  done", style="green")
        return [header]
    status = (
        "waiting for response"
        if request_state is _RequestState.WAITING
        else "downloading"
    )
    return [header, Spinner("dots", text=status)]


def _build_completed_table(
    completed_results: Sequence[RequestResult],
) -> RenderableType | None:
    """Строит таблицу завершённых запросов или ничего при её отсутствии."""
    if not completed_results:
        return None
    table = Table(box=None, pad_edge=False, expand=False)
    table.add_column("#", justify="right", no_wrap=True)
    table.add_column("Duration", justify="right", no_wrap=True)
    table.add_column("Bytes", justify="right", no_wrap=True)
    for request_result in completed_results:
        table.add_row(
            str(request_result.request_number),
            f"{request_result.duration_seconds:.3f} s",
            str(request_result.downloaded_bytes),
        )
    return table


class RichPresenter(DownloadObserver):
    """Показывает живой прогресс и таблицу через Rich Live."""

    def __init__(self, output_stream: TextIO, error_stream: TextIO) -> None:
        self._output_console = Console(file=output_stream)
        self._error_console = Console(file=error_stream)
        self._lock = threading.RLock()
        self._progress: RequestProgress | None = None
        self._progress_snapshot_at: float | None = None
        self._completed_results: list[RequestResult] = []
        self._request_state = _RequestState.IDLE
        self._live: Live | None = None

    @property
    def observer(self) -> DownloadObserver:
        """Возвращает получателя событий загрузки."""
        return self

    def on_progress(self, progress: RequestProgress) -> None:
        """Сохраняет снимок текущего прогресса и запускает отрисовку."""
        with self._lock:
            self._progress = progress
            self._progress_snapshot_at = time.perf_counter()
            self._request_state = _RequestState.DOWNLOADING
            self._ensure_started_locked()

    def on_request_started(self, request_number: int) -> None:
        """Показывает запрос сразу, пока соединение ещё устанавливается."""
        with self._lock:
            self._progress = RequestProgress(
                request_number=request_number,
                downloaded_bytes=0,
                expected_bytes=None,
                elapsed_seconds=0.0,
            )
            self._progress_snapshot_at = time.perf_counter()
            self._request_state = _RequestState.WAITING
            self._ensure_started_locked()

    def on_request_completed(self, result: RequestResult) -> None:
        """Добавляет завершённый запрос в таблицу."""
        with self._lock:
            self._completed_results.append(result)
            self._request_state = _RequestState.COMPLETED
            self._ensure_started_locked()

    def __enter__(self) -> RichPresenter:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        if isinstance(exc_value, DownloadError):
            with self._lock:
                self._request_state = _RequestState.FAILED
        self._stop_live()

    def print_summary(self, result: SpeedTestResult) -> None:
        """Печатает итоговые метрики под таблицей."""
        self._stop_live()
        self._output_console.print(
            f"Average time: {result.average_duration_seconds:.3f} s"
        )
        self._output_console.print(
            "Total volume: "
            f"{result.total_downloaded_bytes} bytes "
            f"({format_bytes(result.total_downloaded_bytes)})"
        )
        self._output_console.print(
            f"Speed: {result.speed_mbps:.2f} Mbit/s"
        )

    def print_error(self, error: DownloadError) -> None:
        """Останавливает обновление и печатает причину ошибки."""
        with self._lock:
            self._request_state = _RequestState.FAILED
        self._stop_live()
        self._error_console.print(f"Error: {error}", style="bold red")

    def _ensure_started_locked(self) -> None:
        if self._live is not None:
            return
        self._live = Live(
            get_renderable=self._build_renderable,
            console=self._output_console,
            refresh_per_second=REFRESH_PER_SECOND,
            transient=False,
            redirect_stdout=False,
            redirect_stderr=False,
        )
        self._live.start()

    def _stop_live(self) -> None:
        with self._lock:
            live = self._live
            self._live = None
        if live is not None:
            live.stop()

    def _build_renderable(self) -> RenderableType:
        with self._lock:
            progress = self._progress
            if progress is not None and self._progress_snapshot_at is not None:
                elapsed_seconds = progress.elapsed_seconds + (
                    time.perf_counter() - self._progress_snapshot_at
                )
                progress = replace(
                    progress,
                    elapsed_seconds=elapsed_seconds,
                )
            completed_results = tuple(self._completed_results)
            request_state = self._request_state
        return build_progress_renderable(
            progress,
            completed_results,
            request_state=request_state,
        )
