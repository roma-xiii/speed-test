"""Точка входа консольной утилиты замера скорости скачивания."""

import os
import sys
from collections.abc import Callable, Sequence
from enum import IntEnum
from typing import TextIO
from urllib.parse import urlsplit

from downloader import DownloadError, run_speed_test
from rich_view import RichPresenter
from text_view import TextPresenter

PROMPT = "Enter URL: "
URL_ENVIRONMENT_VARIABLE = "SPEED_TEST_URL"
MAKE_RUN_ENVIRONMENT_VARIABLE = "SPEED_TEST_MAKE_RUN"


class ExitCode(IntEnum):
    """Коды возврата процесса, заданные контекстом фичи."""

    SUCCESS = 0
    FAILURE = 1


def normalize_url(raw_value: str) -> str:
    """Проверяет HTTP(S)-адрес и возвращает его без лишних пробелов."""
    value = raw_value.strip()
    if not value:
        raise ValueError("URL is empty")
    if any(character.isspace() for character in value):
        raise ValueError("URL must not contain whitespace")
    try:
        parsed = urlsplit(value)
    except ValueError as error:
        raise ValueError(f"URL is not valid: {error}") from error
    if parsed.scheme not in ("http", "https"):
        raise ValueError("URL must start with http:// or https://")
    if parsed.hostname is None:
        raise ValueError("URL must contain a host name")
    try:
        parsed.port
    except ValueError as error:
        raise ValueError(f"URL has an invalid port: {error}") from error
    return value


def prompt_for_url(
    read_input: Callable[[str], str],
    error_stream: TextIO,
) -> str | None:
    """Запрашивает адрес, пока не получит корректный или ввод не отменят."""
    while True:
        try:
            raw_value = read_input(PROMPT)
        except (EOFError, KeyboardInterrupt):
            print("Input cancelled.", file=error_stream)
            return None
        try:
            return normalize_url(raw_value)
        except ValueError as error:
            print(f"Invalid URL: {error}", file=error_stream)


def create_presenter(
    output_stream: TextIO,
    error_stream: TextIO,
) -> TextPresenter | RichPresenter:
    """Выбирает Rich-интерфейс для TTY, иначе обычный текст."""
    if _supports_live_display(output_stream):
        return RichPresenter(output_stream, error_stream)
    return TextPresenter(output_stream, error_stream)


def _supports_live_display(stream: TextIO) -> bool:
    """Проверяет, можно ли рисовать живой интерфейс в потоке."""
    if os.environ.get("TERM") == "dumb":
        return False
    return stream.isatty()


def main(
    argv: Sequence[str] | None = None,
    *,
    input_fn: Callable[[str], str] | None = None,
    output_stream: TextIO | None = None,
    error_stream: TextIO | None = None,
) -> ExitCode:
    """Запускает замер по аргументу или интерактивному вводу."""
    arguments = list(sys.argv[1:] if argv is None else argv)
    stdout = output_stream if output_stream is not None else sys.stdout
    stderr = error_stream if error_stream is not None else sys.stderr

    if len(arguments) > 1:
        print("Usage: speed_test.py [URL]", file=stderr)
        return ExitCode.FAILURE

    if arguments:
        try:
            url = normalize_url(arguments[0])
        except ValueError as error:
            print(f"Invalid URL: {error}", file=stderr)
            return ExitCode.FAILURE
    else:
        environment_url = ""
        if os.environ.get(MAKE_RUN_ENVIRONMENT_VARIABLE) == "1":
            environment_url = os.environ.get(URL_ENVIRONMENT_VARIABLE, "")
        if environment_url:
            try:
                url = normalize_url(environment_url)
            except ValueError as error:
                print(f"Invalid URL: {error}", file=stderr)
                return ExitCode.FAILURE
        else:
            read_input: Callable[[str], str]
            if input_fn is not None:
                read_input = input_fn
            else:
                read_input = input
            prompted_url = prompt_for_url(read_input, stderr)
            if prompted_url is None:
                return ExitCode.FAILURE
            url = prompted_url

    presenter = create_presenter(stdout, stderr)
    try:
        with presenter:
            result = run_speed_test(url, presenter.observer)
    except DownloadError as error:
        presenter.print_error(error)
        return ExitCode.FAILURE

    presenter.print_summary(result)
    return ExitCode.SUCCESS


if __name__ == "__main__":
    raise SystemExit(main())
