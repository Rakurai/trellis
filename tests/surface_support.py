"""A collector for what a flow lets the studio say: every response with its headers, read through the real routes."""

from typing import Any

from fastapi.testclient import TestClient
from httpx2 import Response

from attempt_support import ATTEMPT, RUN_CONFIG, approve, run_again
from baseline_support import wait_until


class Surfaces:
    """Everything a flow lets the studio say, collected as it happens."""

    def __init__(self, studio: TestClient) -> None:
        self.studio = studio
        self.responses: list[tuple[str, str]] = []

    def keep(self, label: str, response: Response) -> Response:
        text = response.content.decode("latin-1") + str(dict(response.headers))
        self.responses.append((f"{label} -> {response.status_code}", text))
        return response

    def get(self, path: str) -> Response:
        return self.keep(f"GET {path}", self.studio.get(path))

    def approve(self, version: str) -> Response:
        return self.keep("POST approvals", approve(self.studio, version))

    def run_again(self, attempt_id: str) -> Response:
        return self.keep("POST run-again", run_again(self.studio, attempt_id))

    def read_everything(self, attempt_id: str, slots: int = 1) -> None:
        self.get(RUN_CONFIG)
        self.get(f"{ATTEMPT}/{attempt_id}")
        for number in range(1, slots + 1):
            self.get(f"{ATTEMPT}/{attempt_id}/outputs/output-{number}/image")

    def await_state(self, attempt_id: str, state: str) -> dict[str, Any]:
        def reached() -> bool:
            return bool(self.get(f"{ATTEMPT}/{attempt_id}").json().get("state") == state)

        wait_until(reached, f"the attempt to be {state}")
        body: dict[str, Any] = self.get(f"{ATTEMPT}/{attempt_id}").json()
        return body


def assert_unsaid(seen: Surfaces, log: str, text: str) -> None:
    """The text is in no collected response and no log line."""
    assert seen.responses, "the flow read nothing"
    for label, said in seen.responses:
        assert text not in said, label
    assert text not in log, "a log line repeats it"
