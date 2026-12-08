"""Checks an LLM endpoint tier: reachable, and accepting its key.

This module owns the HTTP call to an endpoint tier's `/models` route. The key goes only to that
URL, and neither the key nor any response body enters a result, a log line or an exception message.
Tier requests honor the proxy variables, since an endpoint may only be reachable through one.
"""

from __future__ import annotations

import http.client
import urllib.error
import urllib.request
from typing import Literal

from trellis.httpprobe import probe_opener, status_class
from trellis.models import CheckReason, CheckResult, StatusClass

_OPENER = probe_opener(use_proxy=True)


def check_endpoint(
    resource: Literal["local", "frontier"],
    base_url: str,
    key: str,
    timeout: float,
    key_variable: str | None = None,
) -> CheckResult:
    """Call `GET <base_url>/models` with the key as a bearer token and report what came back.

    Never raises for an unusable URL, key or response. An unusable key is `invalid-request`
    with `variable` set to `key_variable`, never the key itself.
    """
    if not (key.isascii() and key.isprintable()):
        return _failed(resource, "invalid-request", variable=key_variable)
    try:
        request = urllib.request.Request(
            base_url.rstrip("/") + "/models", headers={"Authorization": f"Bearer {key}"}
        )
    except ValueError:
        return _failed(resource, "invalid-request")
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
    except http.client.HTTPException:
        return _failed(resource, "unexpected-status")
    except ValueError:
        return _failed(resource, "invalid-request")
    except OSError:
        return _failed(resource, "unreachable")

    klass = status_class(status)
    if klass is None:
        return _failed(resource, "unexpected-status")
    if klass == "2xx":
        return CheckResult(resource=resource, status="ok", http_status_class=klass)
    reason: CheckReason = "rejected-key" if status in (401, 403) else "unexpected-status"
    return _failed(resource, reason, klass)


def _failed(
    resource: Literal["local", "frontier"],
    reason: CheckReason,
    klass: StatusClass | None = None,
    variable: str | None = None,
) -> CheckResult:
    return CheckResult(
        resource=resource,
        status="failed",
        reason=reason,
        http_status_class=klass,
        variable=variable,
    )
