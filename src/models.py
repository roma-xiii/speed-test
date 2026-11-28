"""Модели данных для замера скорости скачивания."""

from dataclasses import dataclass


@dataclass(frozen=True)
class RequestProgress:
    """Снимок прогресса одной загрузки во время чтения тела."""

    request_number: int
    downloaded_bytes: int
    expected_bytes: int | None
    elapsed_seconds: float


@dataclass(frozen=True)
class RequestResult:
    """Результат одной завершённой загрузки."""

    request_number: int
    downloaded_bytes: int
    duration_seconds: float


@dataclass(frozen=True)
class SpeedTestResult:
    """Итог замера: результаты загрузок и вычисляемые метрики."""

    request_result_list: tuple[RequestResult, ...]

    @property
    def total_downloaded_bytes(self) -> int:
        """Возвращает суммарный объём тел всех загрузок в байтах."""
        return sum(
            request_result.downloaded_bytes
            for request_result in self.request_result_list
        )

    @property
    def total_duration_seconds(self) -> float:
        """Возвращает суммарную длительность всех загрузок в секундах."""
        return sum(
            request_result.duration_seconds
            for request_result in self.request_result_list
        )

    @property
    def average_duration_seconds(self) -> float:
        """Возвращает среднюю длительность одной загрузки в секундах."""
        request_count = len(self.request_result_list)
        if request_count == 0:
            return 0.0
        return self.total_duration_seconds / request_count

    @property
    def speed_mbps(self) -> float:
        """Возвращает общую скорость скачивания в Мбит/с."""
        total_duration_seconds = self.total_duration_seconds
        if total_duration_seconds <= 0.0:
            return 0.0
        return (
            self.total_downloaded_bytes
            * 8
            / total_duration_seconds
            / 1_000_000
        )
