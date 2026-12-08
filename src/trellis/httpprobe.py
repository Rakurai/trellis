"""Shared pieces of Trellis's HTTP health probes: no redirects, and one status-class mapping."""

from __future__ import annotations

import urllib.request

from trellis.models import StatusClass


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Surface a redirect as its own 3xx response instead of following it, so a key cannot travel on."""

    def redirect_request(self, *args: object, **kwargs: object) -> None:
        return None


def probe_opener(*, use_proxy: bool) -> urllib.request.OpenerDirector:
    """An opener that never follows redirects; with `use_proxy` false it also ignores proxy variables."""
    handlers: list[urllib.request.BaseHandler] = [_NoRedirect()]
    if not use_proxy:
        handlers.insert(0, urllib.request.ProxyHandler({}))
    return urllib.request.build_opener(*handlers)


def status_class(status: int) -> StatusClass | None:
    match status // 100:
        case 2:
            return "2xx"
        case 3:
            return "3xx"
        case 4:
            return "4xx"
        case 5:
            return "5xx"
        case _:
            return None
