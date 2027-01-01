"""Picture references in operator messages: which paths resolve, what a sent message keeps, what the agent can read."""

import asyncio
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest

from trellis_studio.agent.operations import OperationResult
from trellis_studio.agent.pictures import PreviewPicture, ReferencePicture, RunPicture, resolve
from trellis_studio.agent.prompt import render_query
from trellis_studio.agent.runtime import AgentReply, Completed, ReplyEvent, ReplyRequest
from trellis_studio.agent.studio_operations import StudioOperations
from trellis_studio.errors import InvalidAction
from trellis_studio.thread import OperatorEntry, Thread

PNG = b"\x89PNG\r\n\x1a\nbytes"


def output(path: str) -> RunPicture:
    return RunPicture(kind="output", path=path, change="c1", run="r2")


def state() -> dict[str, Any]:
    run = {
        "id": "r2",
        "samples": [{"id": "s1", "number": 1}, {"id": "s2", "number": 2}],
        "outputs": [
            {"path": "out/a.png", "sample": "s1", "media_type": "image/png"},
            {"path": "out/mask.png", "sample": "s1", "media_type": "image/png"},
            {"path": "out/notes.txt", "sample": "s1", "media_type": "text/plain"},
        ],
        "late_files": ["out/late.png"],
    }
    first = {"id": "r1", "samples": [], "outputs": [], "late_files": []}
    companions = [{"role": "reference_image", "path": "ref/sky.png"}, {"role": "workflow", "path": "x.png"}]
    return {
        "changes": [{"id": "c1", "summary": "Warmer sky", "companions": companions, "runs": [run, first]}],
        "tabs": [{"id": "t", "draft": None}],
        "workspaces": [{"id": "w1", "previews": ["/work/preview.png"]}],
    }


def test_only_known_images_resolve_and_each_gets_a_human_label() -> None:
    pictures = resolve(
        state(),
        [
            output("out/a.png"),
            RunPicture(kind="late", path="out/late.png", change="c1", run="r2"),
            ReferencePicture(kind="reference", path="ref/sky.png", change="c1"),
            PreviewPicture(kind="preview", path="/work/preview.png", workspace="w1"),
            output("out/a.png"),
        ],
    )

    assert [p.label for p in pictures] == [
        "Warmer sky · run 2 · sample 1",
        "Warmer sky · run 2 · late file",
        "Warmer sky · reference",
        "Workspace w1 · preview.png",
    ]
    assert pictures[0].change == "c1" and pictures[0].run == "r2" and pictures[0].sample == 1
    for refused in ("project.json", ".trellis/tabs.json", "out/notes.txt", "x.png", "out/../a.png"):
        with pytest.raises(InvalidAction):
            resolve(state(), [output(refused)])
    both = resolve(state(), [output("out/a.png"), output("out/mask.png")])
    assert both[0].label != both[1].label


def test_a_sent_picture_persists_reaches_the_agent_and_is_read_on_demand(tmp_path: Path) -> None:
    requests: list[ReplyRequest] = []
    results: list[OperationResult] = []
    asked = asyncio.Event()

    class Agent:
        async def start_reply(self, request: ReplyRequest) -> AgentReply:
            requests.append(request)
            results.append(await request.operations.read_attachment({"path": "out/a.png"}))
            results.append(await request.operations.read_attachment({"path": "project.json"}))
            asked.set()
            return self

        async def events(self) -> AsyncIterator[ReplyEvent]:
            yield Completed()

        async def interrupt(self) -> None:
            pass

    def read(path: str) -> tuple[bytes, str]:
        if path != "out/a.png":
            raise InvalidAction("No such file in this project.")
        return PNG, "image/png"

    def thread() -> Thread:
        def operations() -> StudioOperations:
            return StudioOperations("t", lambda: {"agent_draft": {"inputs": {}}, **state()}, lambda *_: None, read)

        return Thread(tmp_path / "thread", tmp_path / "agent", Agent(), operations, branch="t")

    async def scenario() -> None:
        first = thread()
        picked = resolve(state(), [output("out/a.png")])
        await first.send("Which is warmer?", [], basis=None, pictures=picked)
        await asyncio.wait_for(asked.wait(), 3)
        await first.close()
        reopened = await thread().view()
        entry = reopened.entries[0]
        assert isinstance(entry, OperatorEntry) and entry.pictures == picked

    asyncio.run(scenario())

    assert "p1: Warmer sky · run 2 · sample 1" in render_query(requests[0])
    assert results[0].image is not None and results[0].image.data == PNG
    assert results[1].refused


def test_webp_is_sent_once_per_reply_as_png_until_the_picture_changes() -> None:
    from io import BytesIO

    from PIL import Image

    async def scenario() -> None:
        def reply() -> StudioOperations:
            operations = StudioOperations(
                "t", lambda: {"agent_draft": {"inputs": {}}}, lambda *_: None, lambda _: (content, "image/webp")
            )
            operations.briefing({"a1": "preview.webp"})
            return operations

        ops = reply()
        for color in ("red", "green"):
            data = BytesIO()
            source = Image.new("RGB", (31, 21), color)
            source.save(data, format="WEBP", lossless=True)
            content = data.getvalue()
            image = (await ops.read_attachment({"path": "preview.webp"})).image
            assert image and image.media_type == "image/png"
            with Image.open(BytesIO(image.data)) as sent:
                assert sent.size == source.size and sent.tobytes() == source.tobytes()
            repeated = await ops.read_attachment({"path": "preview.webp"})
            assert not repeated.refused and repeated.image is None
        assert (await reply().read_attachment({"path": "preview.webp"})).image

    asyncio.run(scenario())


def test_shared_preview_retains_the_selected_owner_and_role() -> None:
    snapshot = state()
    image = "ref/sky.png"
    snapshot["workspaces"][0]["previews"] = [image]
    snapshot["changes"].append(dict(snapshot["changes"][0], id="c2", runs=[], summary="Cooler sky"))
    reference = ReferencePicture(kind="reference", change="c2", path=image)
    preview = PreviewPicture(kind="preview", workspace="w1", path=image)
    published, workspace = resolve(snapshot, [reference, preview])
    assert published.label == "Cooler sky · reference" and published.change == "c2"
    assert workspace.workspace == "w1" and workspace.kind == "preview"
    with pytest.raises(InvalidAction):
        resolve(snapshot, [output(image)])
