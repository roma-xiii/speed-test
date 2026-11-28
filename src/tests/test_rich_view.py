from __future__ import annotations

import io
import unittest
from unittest.mock import patch

from rich.console import Console, RenderableType

from downloader import DownloadError
from models import RequestProgress, RequestResult
from rich_view import RichPresenter, build_progress_renderable, format_bytes


def render(renderable: RenderableType) -> str:
    """Рендерит отображение в простой текст без цвета и перерисовки."""
    stream = io.StringIO()
    console = Console(
        file=stream,
        force_terminal=False,
        color_system=None,
        width=80,
    )
    console.print(renderable)
    return stream.getvalue()


class RichViewTest(unittest.TestCase):
    """Проверяет построение Rich-отображения для прогресса и таблицы."""

    def test_known_size_shows_percent_bytes_and_time(self) -> None:
        """Показывает номер, байты, время и процент при известном размере."""
        progress = RequestProgress(
            request_number=2,
            downloaded_bytes=512,
            expected_bytes=2048,
            elapsed_seconds=1.5,
        )

        output = render(build_progress_renderable(progress, ()))

        self.assertIn("Request 2/10", output)
        self.assertIn("512 bytes", output)
        self.assertIn("1.5 s", output)
        self.assertIn("25%", output)

    def test_unknown_size_shows_loading_indicator_without_percent(self) -> None:
        """Показывает индикатор загрузки без процента при неизвестном размере."""
        progress = RequestProgress(
            request_number=3,
            downloaded_bytes=1024,
            expected_bytes=None,
            elapsed_seconds=0.7,
        )

        output = render(build_progress_renderable(progress, ()))

        self.assertIn("Request 3/10", output)
        self.assertIn("1024 bytes", output)
        self.assertIn("downloading", output)
        self.assertNotIn("%", output)

    def test_presenter_shows_request_lifecycle_before_first_byte(self) -> None:
        """Показывает ожидание, загрузку, завершение и ошибку запроса."""
        class StubLive:
            def __init__(self, **_: object) -> None:
                return None

            def start(self) -> None:
                return None

            def stop(self) -> None:
                return None

        with patch("rich_view.Live", StubLive):
            presenter = RichPresenter(io.StringIO(), io.StringIO())
            presenter.on_request_started(1)
            waiting_output = render(presenter._build_renderable())

            presenter.on_progress(
                RequestProgress(1, 512, 1024, 0.5)
            )
            downloading_output = render(presenter._build_renderable())

            result = RequestResult(1, 1024, 1.0)
            presenter.on_request_completed(result)
            completed_output = render(presenter._build_renderable())

            self.assertIn("Request 1/10", waiting_output)
            self.assertIn("waiting for response", waiting_output)
            self.assertIn("50%", downloading_output)
            self.assertNotIn("waiting for response", downloading_output)
            self.assertIn("1024", completed_output)
            self.assertNotIn("downloading", completed_output)
            presenter.__exit__(None, None, None)

            failed_presenter = RichPresenter(io.StringIO(), io.StringIO())
            error = DownloadError(1, "HTTP 404 Not Found")
            with self.assertRaises(DownloadError):
                with failed_presenter:
                    failed_presenter.on_request_started(1)
                    raise error

            failed_output = render(failed_presenter._build_renderable())
            self.assertIn("failed", failed_output)
            self.assertNotIn("waiting for response", failed_output)
            failed_presenter.print_error(error)

    def test_completed_table_lists_number_duration_and_bytes(self) -> None:
        """Показывает строки завершённых запросов."""
        completed_results = (
            RequestResult(1, 2048, 0.5),
            RequestResult(2, 4096, 1.25),
        )

        output = render(build_progress_renderable(None, completed_results))

        self.assertIn("#", output)
        self.assertIn("Duration", output)
        self.assertIn("Bytes", output)
        self.assertIn("0.500 s", output)
        self.assertIn("2048", output)
        self.assertIn("1.250 s", output)
        self.assertIn("4096", output)

    def test_no_progress_and_no_completed_shows_preparing(self) -> None:
        """Показывает подготовку, пока нет событий."""
        output = render(build_progress_renderable(None, ()))

        self.assertIn("Preparing speed test", output)

    def test_format_bytes_is_human_readable(self) -> None:
        """Форматирует байты в удобочитаемые единицы."""
        self.assertEqual(format_bytes(512), "512 B")
        self.assertEqual(format_bytes(2048), "2.0 KB")


if __name__ == "__main__":
    unittest.main()
