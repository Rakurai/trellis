"""Picture references in operator messages: which paths resolve, what a sent message keeps, what the agent can read."""

import asyncio
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest

from trellis_studio.agent.operations import OperationResult
from trellis_studio.agent.pictures import PreviewPicture, ReferencePicture, RunPicture, resolve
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

    title = requests[0].briefing["pictures"]["p1"]
    assert all(part in title for part in ("Warmer sky", "run 2", "sample 1"))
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


def test_shared_clips_only_yield_requested_instants_with_one_budget_per_reply(tmp_path: Path) -> None:
    from loam.adapter import MediaFacts, MediaFrame

    from trellis_studio.media import Media

    class Clips(Media):
        async def inspect(self, path: Path) -> MediaFacts:
            return MediaFacts("video", "video/mp4", duration_seconds=4)

        async def frame(self, path: Path, time_seconds: float) -> MediaFrame:
            index = int(time_seconds * 12)
            return MediaFrame(bytes([index]), "image/png", index / 12, index, "1/12")

    def denied(_: str) -> tuple[bytes, str]:
        pytest.fail("movie bytes must not reach the whole-file reader")

    async def scenario() -> None:
        sample = state()
        sample["agent_draft"] = {}
        sample["changes"][0]["runs"][0]["outputs"][0].update(path="clip.mp4", media_type="video/mp4")
        operations = StudioOperations(
            "t", lambda: sample, lambda *_: None, denied, media=Clips("test"), resolve_file=tmp_path.joinpath
        )
        operations.briefing({"a1": "second.mp4"}, resolve(sample, [output("clip.mp4")]))
        read = operations.read_attachment
        details = await read({"path": "p1"})
        assert details.content["duration_seconds"] == 4 and details.image is None
        for fields in ({"path": "other"}, {"time_seconds": 4}, {"time_seconds": -1}, {"time_seconds": 0, "offset": 0}):
            assert (await read({"path": "p1", **fields})).refused
        one = await read({"path": "p1", "time_seconds": 1.27})
        assert one.image and one.image.data == bytes([15])
        assert one.content["pts"] == 15 and one.content["time_seconds"] == 1.25
        repeated = await read({"path": "clip.mp4", "time_seconds": 1.26})
        assert not repeated.refused and not repeated.image and repeated.content["remaining"] == 3
        more = await asyncio.gather(*(read({"path": "a1", "time_seconds": i}) for i in range(4)))
        assert sum(item.image is not None for item in more) == 3
        assert sum(item.refused for item in more) == 1

    asyncio.run(scenario())


def test_sampled_instant_survives_reopen_without_copying_a_frame(tmp_path: Path) -> None:
    from loam.adapter import MediaFacts, MediaFrame

    from trellis_studio.activity import Feed, Level
    from trellis_studio.media import Media
    from trellis_studio.thread import AgentEntry

    finished = asyncio.Event()

    class Activity(Feed):
        def reply(self, tab: str, reply_id: str, kind: str, label: str, level: Level = "summary") -> None:
            if kind == "completed":
                finished.set()

    class Clips(Media):
        async def inspect(self, path: Path) -> MediaFacts:
            return MediaFacts("video", "video/mp4", duration_seconds=2)

        async def frame(self, path: Path, time_seconds: float) -> MediaFrame:
            return MediaFrame(b"sample pixels", "image/jpeg", 1.25, 15, "1/12")

    class Agent:
        async def start_reply(self, request: ReplyRequest) -> AgentReply:
            await request.operations.read_attachment({"path": "a1"})
            await request.operations.read_attachment({"path": "a1", "time_seconds": 1.27})
            return self

        async def events(self) -> AsyncIterator[ReplyEvent]:
            yield Completed()

        async def interrupt(self) -> None:
            pass

    def operations() -> StudioOperations:
        return StudioOperations(
            "t",
            lambda: {"agent_draft": {}},
            lambda *_: None,
            lambda _: (b"", ""),
            media=Clips("test"),
            resolve_file=tmp_path.joinpath,
        )

    def thread() -> Thread:
        return Thread(tmp_path / "thread", tmp_path / "agent", Agent(), operations, branch="t", feed=Activity())

    async def scenario() -> None:
        current = thread()
        path = "comfy/input/clip.mp4"
        await current.send("Look", [path], basis=None, labels={"a1": path})
        await asyncio.wait_for(finished.wait(), 2)
        await current.close()
        entry = (await thread().view()).entries[-1]
        assert isinstance(entry, AgentEntry)
        (frame,) = entry.frames
        assert (frame.source, frame.path, frame.requested_seconds, frame.time_seconds) == (path, "a1", 1.27, 1.25)
        assert (frame.pts, frame.time_base) == (15, "1/12")
        assert not (tmp_path / "comfy").exists()

    asyncio.run(scenario())


@pytest.mark.parametrize(("kind", "wrong"), [("image", "video"), ("video", "image"), ("video", "video")])
def test_wrong_kind_or_sound_cannot_move_an_existing_input(tmp_path: Path, kind: str, wrong: str) -> None:
    from loam.adapter import MediaFacts

    from trellis_studio.media import Media

    class WrongFile(Media):
        async def inspect(self, path: Path) -> MediaFacts:
            return MediaFacts(wrong, wrong + "/example", has_audio=kind == wrong)

    async def scenario() -> None:
        original = {"location": "project", "path": "comfy/input/original"}
        draft: dict[str, Any] = {
            "inputs": {"original": original},
            "review": {"controls": {"slots": [{"binding": "target", "kind": kind}]}},
        }
        operations = StudioOperations(
            "t",
            lambda: {"agent_draft": draft},
            lambda patch, *_: draft.update(patch),
            lambda _: (b"", ""),
            media=WrongFile("test"),
            resolve_file=tmp_path.joinpath,
        )
        operations.briefing({})
        result = await operations.edit("use_input", {"name": "target", "from_input": "original"})
        assert result.refused and kind in str(result.content["message"])
        assert draft["inputs"] == {"original": original}

    asyncio.run(scenario())
