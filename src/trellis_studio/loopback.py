"""Refuses any request that did not come from this machine, addressed as this machine."""

import ipaddress
import re
from urllib.parse import urlsplit

from starlette.responses import PlainTextResponse
from starlette.types import ASGIApp, Receive, Scope, Send

LOOPBACK_HOSTS = frozenset({"localhost", "127.0.0.1", "[::1]"})
_PORT = re.compile(r":\d*$")


def _is_loopback_address(address: str) -> bool:
    try:
        return ipaddress.ip_address(address).is_loopback
    except ValueError:
        return False


def _host_name(header: str) -> str:
    return _PORT.sub("", header.strip()).lower() if not header.endswith("]") else header.lower()


class LoopbackOnlyMiddleware:
    """Answers 403 unless the client address, the Host header and any Origin header are loopback.

    The Origin check keeps a web page the operator visits from pressing Submit or Approve: a browser sends such a
    POST without asking first.

    Starlette's TrustedHostMiddleware answers 400 for a foreign Host, does not look at the
    client address, and mis-splits a bracketed IPv6 host, so one check covers both.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return
        client = scope.get("client")
        headers = dict(scope["headers"])
        host = headers.get(b"host", b"").decode("latin-1")
        origin = headers.get(b"origin")
        if (
            client is None
            or not _is_loopback_address(client[0])
            or _host_name(host) not in LOOPBACK_HOSTS
            or (origin is not None and _host_name(urlsplit(origin.decode("latin-1")).netloc) not in LOOPBACK_HOSTS)
        ):
            if scope["type"] == "http":
                await PlainTextResponse("Forbidden", status_code=403)(scope, receive, send)
            else:
                await send({"type": "websocket.close", "code": 1008})
            return
        await self.app(scope, receive, send)
