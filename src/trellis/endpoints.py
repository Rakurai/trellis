"""Checks an LLM endpoint tier: reachable, and accepting its key.

This module owns the HTTP call to an endpoint tier's `/models` route. The key goes only to that
URL, and neither the key nor any response body enters a result, a log line or an exception message.
"""

from __future__ import annotations

import urllib.error
import urllib.request
from typing import Literal

from trellis.models import CheckReason, CheckResult

StatusClass = Literal["2xx", "3xx", "4xx", "5xx"]

_CLASSES: dict[int, StatusClass] = {2: "2xx", 3: "3xx", 4: "4xx", 5: "5xx"}


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Refuse redirects so the key cannot travel to another host; the 3xx surfaces as an error."""

    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: object,
        code: int,
        msg: str,
        headers: object,
        newurl: str,
    ) -> None:
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)


def check_endpoint(
    resource: Literal["local", "frontier"], base_url: str, key: str, timeout: float
) -> CheckResult:
    """Call `GET <base_url>/models` with the key as a bearer token and report what came back."""
    url = base_url.rstrip("/") + "/models"
    try:
        request = urllib.request.Request(url, headers={"Authorization": f"Bearer {key}"})
    except ValueError:
        raise ValueError("endpoint URL or key is not usable") from None
    try:
        with _OPENER.open(request, timeout=timeout) as response:
            status: int = response.status
    except urllib.error.HTTPError as error:
        status = error.code
        error.close()
    except TimeoutError:
        return _failed(resource, "timeout")
    except urllib.error.URLError as error:
        if isinstance(error.reason, TimeoutError):
            return _failed(resource, "timeout")
        return _failed(resource, "unreachable")
    except OSError:
        return _failed(resource, "unreachable")
    except ValueError:
        raise ValueError("endpoint URL or key is not usable") from None

    status_class = _CLASSES.get(status // 100)
    if status_class is None:
        return _failed(resource, "unexpected-status")
    if status_class == "2xx":
        return CheckResult(resource=resource, status="ok", http_status_class=status_class)
    reason: CheckReason = "rejected-key" if status in (401, 403) else "unexpected-status"
    return _failed(resource, reason, status_class)


def _failed(
    resource: Literal["local", "frontier"],
    reason: CheckReason,
    status_class: StatusClass | None = None,
) -> CheckResult:
    return CheckResult(
        resource=resource, status="failed", reason=reason, http_status_class=status_class
    )
