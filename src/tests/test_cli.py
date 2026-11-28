from __future__ import annotations

import io
import os
import unittest
from collections.abc import Callable
from unittest.mock import patch

from speed_test import ExitCode, main
from tests.test_http_server import ServerConfig, run_test_server


def run_cli(
    argv: list[str],
    *,
    input_fn: Callable[[str], str] | None = None,
) -> tuple[ExitCode, str, str]:
    """Запускает точку входа с перехватом потоков вывода."""
    stdout = io.StringIO()
    stderr = io.StringIO()
    exit_code = main(
        argv,
        input_fn=input_fn,
        output_stream=stdout,
        error_stream=stderr,
    )
    return exit_code, stdout.getvalue(), stderr.getvalue()


class ScriptedInput:
    """Возвращает заранее заданные ответы и запоминает приглашения."""

    def __init__(self, answers: list[str]) -> None:
        self._answers = answers
        self.prompts: list[str] = []

    def __call__(self, prompt: str) -> str:
        self.prompts.append(prompt)
        if not self._answers:
            raise EOFError
        return self._answers.pop(0)


class CliTest(unittest.TestCase):
    """Проверяет ввод, коды возврата и текстовый вывод точки входа."""

    def test_argument_and_interactive_input_produce_same_volume(self) -> None:
        """Сверяет результат запуска с аргументом и через интерактивный ввод."""
        config = ServerConfig(body_size=2048, chunk_size=512)

        with run_test_server(config) as server:
            url = f"{server.base_url}/body"
            argument_code, argument_stdout, _ = run_cli([url])
            interactive_code, interactive_stdout, _ = run_cli(
                [],
                input_fn=ScriptedInput([url]),
            )

        expected_total = config.body_size * 10
        for exit_code, output in (
            (argument_code, argument_stdout),
            (interactive_code, interactive_stdout),
        ):
            self.assertEqual(exit_code, ExitCode.SUCCESS)
            self.assertIn(f"Total volume: {expected_total} bytes", output)
            self.assertEqual(output.count("Request "), 10)
        self.assertEqual(server.state.request_paths, ["/body"] * 20)

    def test_invalid_argument_exits_with_failure(self) -> None:
        """Проверяет код 1 и отсутствие загрузок для неверного аргумента."""
        exit_code, stdout, stderr = run_cli(["ftp://example.com/file"])

        self.assertEqual(exit_code, ExitCode.FAILURE)
        self.assertEqual(stdout, "")
        self.assertIn("http:// or https://", stderr)

    def test_extra_arguments_show_usage(self) -> None:
        """Проверяет отказ при нескольких позиционных аргументах."""
        exit_code, stdout, stderr = run_cli(
            ["http://one.test", "http://two.test"]
        )

        self.assertEqual(exit_code, ExitCode.FAILURE)
        self.assertEqual(stdout, "")
        self.assertIn("Usage:", stderr)

    def test_invalid_interactive_input_is_corrected(self) -> None:
        """Проверяет повторный запрос после пустого и неверного ввода."""
        config = ServerConfig(body_size=1024, chunk_size=256)

        with run_test_server(config) as server:
            url = f"{server.base_url}/body"
            scripted = ScriptedInput(["", "example.com", url])
            exit_code, stdout, stderr = run_cli([], input_fn=scripted)

        self.assertEqual(exit_code, ExitCode.SUCCESS)
        self.assertEqual(len(scripted.prompts), 3)
        self.assertIn("URL is empty", stderr)
        self.assertIn("http:// or https://", stderr)
        self.assertIn(f"Total volume: {config.body_size * 10} bytes", stdout)
        self.assertEqual(server.state.request_paths, ["/body"] * 10)

    def test_cancelled_input_exits_with_failure(self) -> None:
        """Проверяет код 1 при отмене интерактивного ввода."""

        def cancel(_: str) -> str:
            raise EOFError

        exit_code, stdout, stderr = run_cli([], input_fn=cancel)

        self.assertEqual(exit_code, ExitCode.FAILURE)
        self.assertEqual(stdout, "")
        self.assertIn("Input cancelled", stderr)

    def test_environment_url_is_used_only_for_make_invocation(self) -> None:
        """Direct invocation prompts even if Make's private URL env is set."""
        with patch.dict(
            os.environ,
            {"SPEED_TEST_URL": "not-a-url"},
            clear=True,
        ):
            exit_code, _, stderr = run_cli([], input_fn=ScriptedInput([]))

        self.assertEqual(exit_code, ExitCode.FAILURE)
        self.assertIn("Input cancelled", stderr)

    def test_unknown_size_completes_with_summary(self) -> None:
        """Проверяет завершение при ответе без заявленного Content-Length."""
        config = ServerConfig(body_size=2048, chunk_size=512)

        with run_test_server(config) as server:
            exit_code, stdout, stderr = run_cli(
                [f"{server.base_url}/unknown"]
            )

        self.assertEqual(exit_code, ExitCode.SUCCESS)
        self.assertEqual(stderr, "")
        self.assertIn(f"Total volume: {config.body_size * 10} bytes", stdout)
        self.assertEqual(stdout.count("Request "), 10)
        self.assertEqual(server.state.request_paths, ["/unknown"] * 10)

    def test_http_404_exits_with_failure(self) -> None:
        """Проверяет код 1 и причину при ответе HTTP 404."""
        with run_test_server() as server:
            exit_code, stdout, stderr = run_cli([f"{server.base_url}/missing"])

        self.assertEqual(exit_code, ExitCode.FAILURE)
        self.assertNotIn("Speed:", stdout)
        self.assertIn("Request 1", stderr)
        self.assertIn("404", stderr)

    def test_truncated_body_exits_with_failure(self) -> None:
        """Проверяет код 1 при теле короче заявленного размера."""
        config = ServerConfig(body_size=4096, chunk_size=512)

        with run_test_server(config) as server:
            exit_code, stdout, stderr = run_cli(
                [f"{server.base_url}/truncated"]
            )

        self.assertEqual(exit_code, ExitCode.FAILURE)
        self.assertNotIn("Speed:", stdout)
        self.assertIn("declared size", stderr)

    def test_error_after_successful_requests_keeps_completed_rows(self) -> None:
        """Проверяет видимость завершённых строк после ошибки в середине."""
        config = ServerConfig(
            body_size=1024,
            chunk_size=256,
            flaky_success_count=3,
        )

        with run_test_server(config) as server:
            exit_code, stdout, stderr = run_cli([f"{server.base_url}/flaky"])

        self.assertEqual(exit_code, ExitCode.FAILURE)
        for request_number in range(1, 4):
            self.assertIn(f"Request {request_number}:", stdout)
        self.assertNotIn("Request 4:", stdout)
        self.assertNotIn("Speed:", stdout)
        self.assertIn("Request 4", stderr)
        self.assertIn("404", stderr)


if __name__ == "__main__":
    unittest.main()
