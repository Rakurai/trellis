"""Helpers for the project-content read tests (slice #276): distinctive stored workflow text, runs that end the way the
tests ask, and reads of every operation through the SDK's own tool boundary.

Expectations here are stated from the planted inputs. The contract of each operation is in `evidence_support` (results
and Main), `docs/stories/project-content/story.md` and the tests that use it:

- `read_workflow_text` takes `{"version_id": str | null, "offset": int | null}` and answers
  `{"kind": "workflow_text", "version_id", "text", "offset", "next_offset", "total_characters"}`: the stored text
  exactly as saved, from character `offset` (null reads from the start), at most one page long. `next_offset` is null
  on the last page and otherwise the offset to ask for next. `{"kind": "none"}` answers a project with no version.
- `read_proposal_version` summarizes the stored workflow as `{"nodes": [{"id", "type", "title", "widget_values"}],
  "links", "image_slots", "original_characters"}`: each node's `widget_values` are the stored values in source order,
  and the whole stored text is read with `read_workflow_text`.
- `read_image` takes `{"reference_id", "attempt_id", "slot_id"}`, either the reference alone or the attempt with one of
  its slots, and answers `{"kind": "image", "source": "reference" | "output", ..., "media_type", "size_bytes"}` beside
  one image content block holding the stored bytes.
"""

import json
from typing import Any

from fastapi.testclient import TestClient
from mcp.types import CallToolResult

from attempt_support import approve, await_complete
from baseline_support import BaselineProject, SubstituteEngine
from fake_agent import FakeAgent, FakeReply
from fork_support import parent_send

PROMPT = "Golden-hour \u201clighthouse\u201d \u2014 na\u00efve caf\u00e9, \u706f\u53f0\n  second line with  two  spaces"
NEGATIVE = 'blurry, text, "quoted" and back\\slash'
LOAD_FILE = "L\u00e9a portrait v2 (final).png"
SAVE_PREFIX = "lighthouse/dusk set/frame"


def appears_in(needle: str, shown: object) -> bool:
    """Whether `needle` is in `shown` as written or as JSON writes it, with a newline and non-ASCII text escaped."""
    forms = {needle, json.dumps(needle)[1:-1], json.dumps(needle, ensure_ascii=False)[1:-1]}
    texts = [shown] if isinstance(shown, str) else [json.dumps(shown), json.dumps(shown, ensure_ascii=False)]
    return any(form in text for form in forms for text in texts)


def original_text(prompt: str = PROMPT) -> str:
    """A UI-format workflow written the way no serializer would write it, so only the stored text can match it."""
    document = {
        "last_node_id": 8,
        "last_link_id": 1,
        "nodes": [
            {
                "id": 4,
                "type": "LoadImage",
                "title": "style_ref",
                "inputs": [],
                "outputs": [{"name": "IMAGE", "type": "IMAGE", "links": [1]}],
                "widgets_values": [LOAD_FILE, "image"],
            },
            {
                "id": 6,
                "type": "CLIPTextEncode",
                "title": "Positive prompt",
                "inputs": [{"name": "clip", "type": "CLIP", "link": None}],
                "outputs": [],
                "widgets_values": [prompt],
            },
            {
                "id": 7,
                "type": "CLIPTextEncode",
                "title": "Negative prompt",
                "inputs": [],
                "outputs": [],
                "widgets_values": [NEGATIVE],
            },
            {
                "id": 3,
                "type": "KSampler",
                "title": "Sampler",
                "inputs": [],
                "outputs": [],
                "widgets_values": [156680625, "randomize", 20, 7.5, "euler", True],
            },
            {
                "id": 8,
                "type": "SaveImage",
                "inputs": [{"name": "images", "type": "IMAGE", "link": 1}],
                "outputs": [],
                "widgets_values": [SAVE_PREFIX],
            },
        ],
        "links": [[1, 4, 0, 8, 0, "IMAGE"]],
        "extra": {"note": "kept as stored \u2014 \u00e9"},
        "version": 0.4,
    }
    return json.dumps(document, indent=3, ensure_ascii=False, separators=(",", " : ")) + "  \r\n"


def conversing(studio: TestClient, agent: FakeAgent, text: str = "Look at the project") -> FakeReply:
    """The Integration conversation with one operator message sent, and the reply the studio started."""
    assert parent_send(studio, text).status_code == 202
    return agent.reply(1)


def run_to_the_end(
    studio: TestClient, engine: SubstituteEngine, baseline: BaselineProject, version: str, **report: Any
) -> str:
    """Approve `version` with the engine reporting as `report` says, and wait for the attempt to end."""
    launched = engine.launch_count()
    if report:
        engine.report(**report)
    attempt_id = str(approve(studio, version).json()["attempt_id"])
    engine.await_launches(launched + 1)
    engine.release_render()
    await_complete(studio, attempt_id)
    return attempt_id


def text_blocks(result: CallToolResult) -> list[Any]:
    return [block for block in result.content if block.type == "text"]


def image_blocks(result: CallToolResult) -> list[Any]:
    return [block for block in result.content if block.type == "image"]


def described(result: CallToolResult) -> dict[str, Any]:
    """The JSON the model reads from a tool result's text block."""
    (block,) = text_blocks(result)
    body: dict[str, Any] = json.loads(block.text)
    return body


def attach_reference(studio: TestClient, purpose: str, content: bytes, filename: str = "pose.png") -> Any:
    """Attach a reference through the route, as the operator does."""
    return studio.post("/api/project/references", data={"purpose": purpose}, files={"file": (filename, content)})


def thread_entries(studio: TestClient) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = studio.get("/api/project/conversations/integration").json()["entries"]
    return found
