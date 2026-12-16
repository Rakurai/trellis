"""Helpers for the trusted-entry tests (slice #205): an in-memory operating system credential store and the trusted
value routes.

The wire contract the tests share is stated here and is independent of the studio's own models.

- `PUT /api/project/trusted/{handle}` takes the JSON body `{"value": str}` and answers 200 `{"handle", "outcome"}`
  where `outcome` is `"registered"` for a new handle and `"replaced"` for an existing one. A handle is 1 to 64
  letters, digits, underscores or hyphens. Any nonempty text is a value, stored verbatim, with no length floor. The
  value is accepted in no query string and no other place.
- `DELETE /api/project/trusted/{handle}` answers 200 `{"handle", "outcome": "deleted"}`, or 404
  `trusted_handle_not_found`.
- `GET /api/project/trusted` answers 200 `{"store_available": bool, "handles": [{"handle", "state"}]}` ordered by
  handle, where `state` is `"resolved"` while the credential store holds the value and `"unresolved"` when it does
  not.
- Failures use the studio's error body. `trusted_entry_invalid` 422 (the handle or body does not validate),
  `trusted_store_unavailable` 503 (no usable credential store, or a registered value cannot be read),
  `trusted_entry_failed` 500 (any other failure of the entry path) and `trusted_value_detected` 422 (a message to
  either conversation contains a registered value). A response and a log line carry no part, length or hash of a
  submitted value.
- The studio reaches the credential store only through the `keyring` package's module functions, so a test redirects
  it with `keyring.set_keyring`. The tests need no particular service or user name.
- A tool result that contains a registered value is refused whole: `{"kind": "refused", "reason":
  "trusted_value_withheld", "message": ...}` with `refused` true, and `list_trusted_handles` answers
  `{"handles": [names ordered]}`.
"""

from pathlib import Path

import httpx
import httpx2
import keyring
import keyring.backends.fail
from keyring.backend import KeyringBackend
from keyring.errors import PasswordDeleteError

Client = httpx.Client | httpx2.Client
Response = httpx.Response | httpx2.Response

TRUSTED = "/api/project/trusted"
CANARY = "TRELLIS-CANARY-7f3a9c1e-quartz-0042"
HANDLE = "codename"


class MemoryKeyring(KeyringBackend):
    """A credential store held in memory, standing in for the operating system's."""

    priority = 1

    def __init__(self) -> None:
        super().__init__()  # type: ignore[no-untyped-call]  # keyring's base initializer is unannotated
        self.entries: dict[tuple[str, str], str] = {}
        self.write_failure: BaseException | None = None
        self.read_failure: BaseException | None = None

    def set_password(self, service: str, username: str, password: str) -> None:
        if self.write_failure is not None:
            raise self.write_failure
        self.entries[(service, username)] = password

    def get_password(self, service: str, username: str) -> str | None:
        if self.read_failure is not None:
            raise self.read_failure
        return self.entries.get((service, username))

    def delete_password(self, service: str, username: str) -> None:
        if (service, username) not in self.entries:
            raise PasswordDeleteError("no such entry")
        del self.entries[(service, username)]

    def values(self) -> list[str]:
        return list(self.entries.values())


def remove_credential_store() -> None:
    """The machine has no usable credential store, as a headless server has none."""
    keyring.set_keyring(keyring.backends.fail.Keyring())  # type: ignore[no-untyped-call]  # unannotated in keyring


def register(studio: Client, handle: str, value: str) -> Response:
    return studio.put(f"{TRUSTED}/{handle}", json={"value": value})


def unregister(studio: Client, handle: str) -> Response:
    return studio.delete(f"{TRUSTED}/{handle}")


def listed(studio: Client) -> dict[str, object]:
    response = studio.get(TRUSTED)
    assert response.status_code == 200, response.text
    body: dict[str, object] = response.json()
    return body


def everything_under(root: Path) -> dict[str, str]:
    """Every file under `root` read as text, by relative path."""
    return {
        str(path.relative_to(root)): path.read_text(errors="replace") for path in root.rglob("*") if path.is_file()
    }


def error_kind(response: Response) -> str:
    body = response.json()
    return str(body["error"]["kind"])
