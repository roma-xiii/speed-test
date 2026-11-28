from __future__ import annotations

import unittest

from downloader import DownloadError, measure_request, run_speed_test
from models import RequestProgress, RequestResult
from tests.test_http_server import ServerConfig, run_test_server


class RecordingObserver:
    """Сохраняет прогресс и завершённые запросы для проверок."""

    def __init__(self) -> None:
        self.progress_list: list[RequestProgress] = []
        self.completed_list: list[RequestResult] = []

    def on_request_started(self, request_number: int) -> None:
        """Запоминает, что началась очередная загрузка."""
        return None

    def on_progress(self, progress: RequestProgress) -> None:
        """Запоминает очередной снимок прогресса."""
        self.progress_list.append(progress)

    def on_request_completed(self, result: RequestResult) -> None:
        """Запоминает результат завершённой загрузки."""
        self.completed_list.append(result)


class DownloaderTest(unittest.TestCase):
    """Проверяет последовательную загрузку, редиректы и ошибки замера."""

    def test_ten_sequential_downloads_with_known_body(self) -> None:
        """Проверяет десять последовательных загрузок известного тела."""
        config = ServerConfig(
            body_size=8 * 1024,
            chunk_size=512,
            chunk_delay_seconds=0.002,
        )
        observer = RecordingObserver()

        with run_test_server(config) as server:
            result = run_speed_test(f"{server.base_url}/body", observer)

        self.assertEqual(
            [
                request_result.request_number
                for request_result in result.request_result_list
            ],
            list(range(1, 11)),
        )
        self.assertTrue(
            all(
                request_result.downloaded_bytes == config.body_size
                for request_result in result.request_result_list
            )
        )
        self.assertEqual(result.total_downloaded_bytes, config.body_size * 10)
        self.assertEqual(server.state.request_paths, ["/body"] * 10)
        self.assertEqual(server.state.max_active_requests, 1)
        self.assertEqual(
            [
                request_result.request_number
                for request_result in observer.completed_list
            ],
            list(range(1, 11)),
        )
        self.assertGreater(len(observer.progress_list), 0)

    def test_redirect_downloads_final_body_ten_times(self) -> None:
        """Проверяет, что при редиректе считается только конечное тело."""
        config = ServerConfig(body_size=4 * 1024, chunk_size=512)

        with run_test_server(config) as server:
            result = run_speed_test(f"{server.base_url}/redirect")

        self.assertEqual(server.state.request_paths.count("/redirect"), 10)
        self.assertEqual(server.state.request_paths.count("/body"), 10)
        self.assertEqual(result.total_downloaded_bytes, config.body_size * 10)
        self.assertTrue(
            all(
                request_result.downloaded_bytes == config.body_size
                for request_result in result.request_result_list
            )
        )

    def test_http_404_reports_request_number_and_reason(self) -> None:
        """Проверяет номер запроса и причину при ответе HTTP 404."""
        with run_test_server() as server:
            with self.assertRaises(DownloadError) as raised:
                measure_request(f"{server.base_url}/missing", 4)

        error = raised.exception
        assert error is not None
        self.assertEqual(error.request_number, 4)
        self.assertIn("404", error.reason)

    def test_truncated_body_reports_request_number(self) -> None:
        """Проверяет ошибку при теле короче заявленного Content-Length."""
        config = ServerConfig(body_size=8 * 1024, chunk_size=512)

        with run_test_server(config) as server:
            with self.assertRaises(DownloadError) as raised:
                measure_request(f"{server.base_url}/truncated", 2)

        error = raised.exception
        assert error is not None
        self.assertEqual(error.request_number, 2)
        self.assertIn("declared size", error.reason)

    def test_progress_reports_growing_bytes_and_expected_size(self) -> None:
        """Проверяет рост счётчика байтов и известный ожидаемый размер."""
        config = ServerConfig(
            body_size=4 * 1024,
            chunk_size=512,
            chunk_delay_seconds=0.002,
        )
        observer = RecordingObserver()

        with run_test_server(config) as server:
            measure_request(f"{server.base_url}/body", 1, observer)

        self.assertGreaterEqual(len(observer.progress_list), 2)
        downloaded_bytes_list = [
            progress.downloaded_bytes for progress in observer.progress_list
        ]
        self.assertEqual(downloaded_bytes_list, sorted(downloaded_bytes_list))
        self.assertEqual(downloaded_bytes_list[-1], config.body_size)
        self.assertTrue(
            all(
                progress.expected_bytes == config.body_size
                for progress in observer.progress_list
            )
        )

    def test_unknown_size_reports_none_expected_bytes(self) -> None:
        """Проверяет прогресс при ответе без заявленного Content-Length."""
        config = ServerConfig(
            body_size=4 * 1024,
            chunk_size=512,
            chunk_delay_seconds=0.002,
        )
        observer = RecordingObserver()

        with run_test_server(config) as server:
            result = measure_request(
                f"{server.base_url}/unknown",
                1,
                observer,
            )

        self.assertEqual(result.downloaded_bytes, config.body_size)
        self.assertGreaterEqual(len(observer.progress_list), 2)
        self.assertTrue(
            all(
                progress.expected_bytes is None
                for progress in observer.progress_list
            )
        )
        downloaded_bytes_list = [
            progress.downloaded_bytes for progress in observer.progress_list
        ]
        self.assertEqual(downloaded_bytes_list, sorted(downloaded_bytes_list))
        self.assertEqual(downloaded_bytes_list[-1], config.body_size)


if __name__ == "__main__":
    unittest.main()
