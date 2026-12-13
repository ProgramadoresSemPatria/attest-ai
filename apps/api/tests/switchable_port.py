"""TCP relays a test can cut and restore, to put a real service (PostgreSQL, Redis, the API) out of reach.

Opt-in tests only. A relay listens on a fixed 127.0.0.1 port and forwards every connection to its target.
Cut, it closes its listener and every open connection, so the next connection is refused and an open one
breaks, as when the service goes down; restored, it listens on the same port again. `control_server` lets a
node test do this over HTTP (`POST /<name>/down`, `POST /<name>/up`). Nothing here stores what it relays.
"""

import socket
import threading
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from tests.live_stack import free_port

_CHUNK = 65536


class SwitchablePort:
    def __init__(self, target_host: str, target_port: int) -> None:
        self.port = free_port()
        self._target = (target_host, target_port)
        self._lock = threading.Lock()
        self._listener: socket.socket | None = None
        self._open: set[socket.socket] = set()
        self.up()

    def up(self) -> None:
        with self._lock:
            if self._listener is not None:
                return
            listener = socket.socket()
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            listener.bind(("127.0.0.1", self.port))
            listener.listen()
            self._listener = listener
        threading.Thread(target=self._accept, args=(listener,), daemon=True).start()

    def down(self) -> None:
        with self._lock:
            listener, self._listener = self._listener, None
            connections, self._open = self._open, set()
        for sock in ([listener] if listener else []) + list(connections):
            _close(sock)

    def _accept(self, listener: socket.socket) -> None:
        while True:
            try:
                client, _ = listener.accept()
            except OSError:
                return
            try:
                upstream = socket.create_connection(self._target, timeout=5)
                upstream.settimeout(None)
            except OSError:
                _close(client)
                continue
            with self._lock:
                if self._listener is not listener:
                    _close(client)
                    _close(upstream)
                    continue
                self._open.update((client, upstream))
            for source, target in ((client, upstream), (upstream, client)):
                threading.Thread(target=self._pipe, args=(source, target), daemon=True).start()

    def _pipe(self, source: socket.socket, target: socket.socket) -> None:
        try:
            while data := source.recv(_CHUNK):
                target.sendall(data)
        except OSError:
            pass
        finally:
            with self._lock:
                self._open.discard(source)
                self._open.discard(target)
            _close(source)
            _close(target)


def _close(sock: socket.socket) -> None:
    # shutdown first: on Linux, close alone does not wake a thread blocked in accept or recv.
    with suppress(OSError):
        sock.shutdown(socket.SHUT_RDWR)
    sock.close()


@contextmanager
def switchable_port(target_host: str, target_port: int) -> Iterator[SwitchablePort]:
    relay = SwitchablePort(target_host, target_port)
    try:
        yield relay
    finally:
        relay.down()


@contextmanager
def control_server(relays: dict[str, SwitchablePort]) -> Iterator[str]:
    """`POST /<name>/down` and `POST /<name>/up` for each relay; yields the server's URL."""

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            name, _, action = self.path.strip("/").partition("/")
            relay = relays.get(name)
            if relay is None or action not in {"down", "up"}:
                self.send_response(404)
            else:
                relay.down() if action == "down" else relay.up()
                self.send_response(204)
            self.end_headers()

        def log_message(self, format: str, *args: object) -> None:  # noqa: A002 (the base class's name)
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        server.server_close()
