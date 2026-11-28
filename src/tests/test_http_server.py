"""Локальный HTTP-сервер для тестов замера скорости."""

from __future__ import annotations

import threading
import time
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit


@dataclass(frozen=True)
class ServerConfig:
    """Параметры тела ответа тестового сервера."""

    body_size: int = 32 * 1024
    chunk_size: int = 1024
    chunk_delay_seconds: float = 0.0
    flaky_success_count: int = 3


class ServerState:
    """Потокобезопасно собирает сведения о запросах к тестовому серверу."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.request_paths: list[str] = []
        self.active_requests = 0
        self.max_active_requests = 0

    def begin_request(self, path: str) -> None:
        """Регистрирует начало запроса и обновляет пик одновременности."""
        with self._lock:
            self.request_paths.append(path)
            self.active_requests += 1
            self.max_active_requests = max(
                self.max_active_requests,
                self.active_requests,
            )

    def end_request(self) -> None:
        """Регистрирует завершение запроса."""
        with self._lock:
            self.active_requests -= 1

    def path_request_count(self, path: str) -> int:
        """Возвращает число уже начатых запросов к указанному пути."""
        with self._lock:
            return self.request_paths.count(path)


class TestRequestHandler(BaseHTTPRequestHandler):
    """Обрабатывает тестовые маршруты с разным поведением ответа."""

    @property
    def test_server(self) -> TestHTTPServer:
        """Возвращает сервер с типизированными настройками и состоянием."""
        server = self.server
        if not isinstance(server, TestHTTPServer):
            raise RuntimeError("unexpected HTTP server type")
        return server

    def do_GET(self) -> None:
        """Направляет GET-запрос на нужный тестовый сценарий."""
        path = urlsplit(self.path).path
        state = self.test_server.state
        state.begin_request(path)
        try:
            if path == "/body":
                self._send_body()
            elif path == "/unknown":
                self._send_unknown_length_body()
            elif path == "/redirect":
                self._send_redirect("/body")
            elif path == "/flaky":
                self._send_flaky()
            elif path == "/truncated":
                self._send_truncated()
            else:
                self._send_not_found()
        finally:
            state.end_request()

    def log_message(self, format: str, *args: object) -> None:
        """Отключает стандартный вывод логов тестового сервера."""
        return None

    def _send_body(self) -> None:
        """Отправляет тело известного размера порциями с заданной паузой."""
        config = self.test_server.config
        self.send_response(200)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Content-Length", str(config.body_size))
        self.end_headers()
        self._write_body()

    def _send_unknown_length_body(self) -> None:
        """Отправляет тело без Content-Length, закрывая соединение после."""
        self.send_response(200)
        self.send_header("Content-Type", "application/octet-stream")
        self.end_headers()
        self._write_body()
        self.close_connection = True

    def _write_body(self) -> None:
        """Пишет тело порциями с заданной паузой."""
        config = self.test_server.config
        remaining_bytes = config.body_size
        chunk_size = max(1, config.chunk_size)
        while remaining_bytes > 0:
            current_chunk_size = min(chunk_size, remaining_bytes)
            self.wfile.write(b"x" * current_chunk_size)
            self.wfile.flush()
            remaining_bytes -= current_chunk_size
            if remaining_bytes > 0 and config.chunk_delay_seconds > 0:
                time.sleep(config.chunk_delay_seconds)

    def _send_redirect(self, location: str) -> None:
        """Отправляет ответ 302 с указанным адресом перенаправления."""
        self.send_response(302)
        self.send_header("Location", location)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _send_not_found(self) -> None:
        """Отправляет ответ HTTP 404 с коротким текстовым телом."""
        body = b"not found"
        self.send_response(404)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_flaky(self) -> None:
        """Отдаёт тело первые N запросов, затем отвечает 404."""
        state = self.test_server.state
        if (
            state.path_request_count("/flaky")
            <= self.test_server.config.flaky_success_count
        ):
            self._send_body()
        else:
            self._send_not_found()

    def _send_truncated(self) -> None:
        """Заявляет полный размер тела, но отправляет только его половину."""
        config = self.test_server.config
        partial_size = config.body_size // 2
        self.send_response(200)
        self.send_header("Content-Length", str(config.body_size))
        self.end_headers()
        self.wfile.write(b"x" * partial_size)
        self.wfile.flush()
        self.close_connection = True


class TestHTTPServer(ThreadingHTTPServer):
    """HTTP-сервер, хранящий настройки и состояние для тестов."""

    daemon_threads = True

    def __init__(
        self,
        server_address: tuple[str, int],
        config: ServerConfig,
    ) -> None:
        """Создаёт сервер на указанном адресе с заданной конфигурацией."""
        super().__init__(server_address, TestRequestHandler)
        self.config = config
        self.state = ServerState()


@dataclass(frozen=True)
class RunningServer:
    """Данные запущенного тестового сервера."""

    base_url: str
    state: ServerState
    config: ServerConfig


@contextmanager
def run_test_server(
    config: ServerConfig | None = None,
) -> Generator[RunningServer, None, None]:
    """Запускает тестовый сервер на свободном порту и останавливает его после."""
    server_config = config if config is not None else ServerConfig()
    server = TestHTTPServer(("127.0.0.1", 0), server_config)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield RunningServer(
            base_url=f"http://127.0.0.1:{server.server_address[1]}",
            state=server.state,
            config=server_config,
        )
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5.0)
