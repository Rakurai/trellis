"""ComfyUI's HTTP health check, the one place Trellis speaks HTTP to ComfyUI."""

from __future__ import annotations

import http.client
import urllib.error
import urllib.request

from trellis.httpprobe import probe_opener, status_class
from trellis.models import CheckReason, CheckResult


def _failed(reason: CheckReason) -> CheckResult:
    return CheckResult(resource="comfyui", status="failed", reason=reason)


def check_health(url: str, timeout: float) -> CheckResult:
    """Request `<url>/system_stats` and report whether ComfyUI answered with a 2xx.

    The request carries no credentials and the response body is never read. Never raises for a
    bad URL or a malformed response; those are failed results.
    """
    try:
        request = urllib.request.Request(f"{url.rstrip('/')}/system_stats", method="GET")
    except ValueError:
        return _failed("invalid-request")
    # No proxies: ComfyUI is probed directly, so a proxy cannot answer for a dead server.
    opener = probe_opener(use_proxy=False)
    try:
        with opener.open(request, timeout=timeout) as response:
            status: int = response.status
    except urllib.error.HTTPError as error:
        status = error.code
        error.close()
    except TimeoutError:
        return _failed("timeout")
    except urllib.error.URLError as error:
        return _failed("timeout" if isinstance(error.reason, TimeoutError) else "unreachable")
    except http.client.HTTPException:
        return _failed("unhealthy")
    except ValueError:
        return _failed("invalid-request")
    except OSError:
        return _failed("unreachable")
    klass = status_class(status)
    if klass == "2xx":
        return CheckResult(resource="comfyui", status="ok", http_status_class="2xx")
    return CheckResult(
        resource="comfyui", status="failed", reason="unhealthy", http_status_class=klass
    )
