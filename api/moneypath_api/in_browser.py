"""Runs this same API inside a browser, for the hosted website. There is no server, so nothing a visitor checks is sent anywhere.

Python in a browser has no threads, so work that would go to a thread is simply done. Everything is forgotten
when the visitor closes the page.
"""
from __future__ import annotations

from pathlib import Path
from typing import Callable

import anyio.to_thread


async def _here(func: Callable, *args: object, **_: object) -> object:
    return func(*args)


def start(root: str, data: str) -> Callable:
    anyio.to_thread.run_sync = _here
    from .app import create_app
    app = create_app(Path(root), Path(data) / "brake.db")

    async def ask(method: str, path: str, headers: dict[str, str], body: bytes) -> tuple[int, dict[str, str], bytes]:
        address, _, query = path.partition("?")
        status, answered, parts, sent = 500, {}, [], False

        async def receive() -> dict:
            nonlocal sent
            if sent:
                return {"type": "http.disconnect"}
            sent = True
            return {"type": "http.request", "body": body, "more_body": False}

        async def send(message: dict) -> None:
            nonlocal status, answered
            if message["type"] == "http.response.start":
                status, answered = message["status"], {k.decode(): v.decode() for k, v in message["headers"]}
            elif message["type"] == "http.response.body":
                parts.append(message.get("body", b""))

        scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method, "scheme": "http", "path": address,
                 "raw_path": address.encode(), "query_string": query.encode(), "root_path": "", "client": ("127.0.0.1", 1), "server": ("localhost", 80),
                 "headers": [(b"host", b"localhost"), (b"content-length", str(len(body)).encode()), *((k.lower().encode(), v.encode()) for k, v in headers.items())]}
        await app(scope, receive, send)
        return status, answered, b"".join(parts)
    return ask
