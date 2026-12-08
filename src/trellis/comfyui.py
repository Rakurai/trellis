"""ComfyUI's HTTP health check, the one place Trellis speaks HTTP to ComfyUI."""

from __future__ import annotations

import urllib.error
import urllib.request
from typing import Literal

from trellis.models import CheckResult

StatusClass = Literal["2xx", "3xx", "4xx", "5xx"]


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Surface a redirect as its own 3xx response instead of following it."""

    def redirect_request(self, *args: object, **kwargs: object) -> None:
        return None


def _status_class(status: int) -> StatusClass | None:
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


def check_health(url: str, timeout: float) -> CheckResult:
    """Request `<url>/system_stats` and report whether ComfyUI answered with a 2xx.

    The request carries no credentials and the response body is never read.
    """
    request = urllib.request.Request(f"{url.rstrip('/')}/system_stats", method="GET")
    # No proxies: ComfyUI is probed directly, so a proxy cannot answer for a dead server.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect)
    try:
        with opener.open(request, timeout=timeout) as response:
            status: int = response.status
    except urllib.error.HTTPError as error:
        status = error.code
        error.close()
    except TimeoutError:
        return CheckResult(resource="comfyui", status="failed", reason="timeout")
    except urllib.error.URLError as error:
        reason = "timeout" if isinstance(error.reason, TimeoutError) else "unreachable"
        return CheckResult(resource="comfyui", status="failed", reason=reason)
    except (OSError, ValueError):
        return CheckResult(resource="comfyui", status="failed", reason="unreachable")
    status_class = _status_class(status)
    if status_class == "2xx":
        return CheckResult(resource="comfyui", status="ok", http_status_class="2xx")
    return CheckResult(
        resource="comfyui", status="failed", reason="unhealthy", http_status_class=status_class
    )
