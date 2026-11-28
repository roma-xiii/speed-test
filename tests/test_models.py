from __future__ import annotations

import unittest

from models import RequestResult, SpeedTestResult


def make_request_result(
    request_number: int,
    downloaded_bytes: int,
    duration_seconds: float,
) -> RequestResult:
    """Создаёт результат запроса с заданными байтами и длительностью."""
    return RequestResult(
        request_number=request_number,
        downloaded_bytes=downloaded_bytes,
        duration_seconds=duration_seconds,
    )


class SpeedTestResultTest(unittest.TestCase):
    """Проверяет формулы расчёта итоговых метрик."""

    def test_metrics_match_formulas_for_fixed_values(self) -> None:
        """Сверяет метрики с формулами на фиксированных значениях."""
        request_result_list = tuple(
            make_request_result(
                request_number=request_number,
                downloaded_bytes=1_000_000,
                duration_seconds=0.5,
            )
            for request_number in range(1, 11)
        )
        result = SpeedTestResult(request_result_list)

        self.assertEqual(result.total_downloaded_bytes, 10_000_000)
        self.assertAlmostEqual(result.total_duration_seconds, 5.0)
        self.assertAlmostEqual(result.average_duration_seconds, 0.5)
        self.assertAlmostEqual(result.speed_mbps, 16.0)

    def test_overall_speed_differs_from_mean_request_speed(self) -> None:
        """Показывает отличие общей скорости от среднего по запросам."""
        request_result_list = tuple(
            make_request_result(
                request_number=request_number,
                downloaded_bytes=1_000_000,
                duration_seconds=1.0 if request_number <= 9 else 9.0,
            )
            for request_number in range(1, 11)
        )
        result = SpeedTestResult(request_result_list)
        mean_request_speed_mbps = sum(
            request_result.downloaded_bytes
            * 8
            / request_result.duration_seconds
            / 1_000_000
            for request_result in request_result_list
        ) / len(request_result_list)

        self.assertAlmostEqual(result.average_duration_seconds, 1.8)
        self.assertAlmostEqual(
            result.speed_mbps,
            10_000_000 * 8 / 18.0 / 1_000_000,
        )
        self.assertNotAlmostEqual(result.speed_mbps, mean_request_speed_mbps)

    def test_empty_result_has_zero_metrics(self) -> None:
        """Проверяет нулевые метрики для пустого результата."""
        result = SpeedTestResult(())

        self.assertEqual(result.total_downloaded_bytes, 0)
        self.assertEqual(result.total_duration_seconds, 0.0)
        self.assertEqual(result.average_duration_seconds, 0.0)
        self.assertEqual(result.speed_mbps, 0.0)


if __name__ == "__main__":
    unittest.main()
