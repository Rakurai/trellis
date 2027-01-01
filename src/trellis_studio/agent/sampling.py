"""A Studio reply can inspect individual clip instants within one shared decoding budget."""

import asyncio
import time
from dataclasses import asdict
from pathlib import Path

from loam.adapter import MediaFacts
from loam.media import inference_image

from trellis_studio.agent.arguments import ReadAttachmentArguments
from trellis_studio.agent.operations import FrameCitation, ImageBlock, OperationResult, Refusal, refused
from trellis_studio.media import Media


class Sampling:
    def __init__(self) -> None:
        self.citations: list[FrameCitation] = []
        self._lock = asyncio.Lock()
        self._frames: set[tuple[Path, int, str]] = set()
        self._requests = 8
        self._seconds = 30.0

    async def read(
        self, media: Media, file: Path, source: str, facts: MediaFacts, request: ReadAttachmentArguments
    ) -> OperationResult:
        instant = request.time_seconds
        evidence: dict[str, object] = {
            **asdict(facts),
            "path": request.path,
            "source": source,
            "remaining": 4 - len(self._frames),
            "sampling": facts.issue is None,
        }
        if request.offset is not None:
            return refused(Refusal.INVALID_INPUT, "Use time_seconds instead of a text offset for movies.")
        if instant is None:
            return OperationResult(refused=False, content=evidence)
        if facts.issue:
            return refused(Refusal.UNAVAILABLE, facts.reason or "Frame extraction unavailable.")
        if facts.duration_seconds is not None and instant >= facts.duration_seconds:
            return refused(Refusal.INVALID_INPUT, f"Choose an instant before {facts.duration_seconds} seconds.")
        async with self._lock:
            if self._requests <= 0 or self._seconds <= 0 or len(self._frames) >= 4:
                return refused(Refusal.UNAVAILABLE, "Frame budget exhausted for this reply. No more frames available.")
            self._requests -= 1
            start = time.monotonic()
            try:
                async with asyncio.timeout(self._seconds):
                    frame = await media.frame(file, instant)
                    key = (file, frame.pts, frame.time_base)
                    citation = FrameCitation(
                        request.path, source, instant, frame.time_seconds, frame.pts, frame.time_base
                    )
                    evidence.update(asdict(citation), remaining=4 - len(self._frames))
                    if key in self._frames:
                        return OperationResult(refused=False, content={**evidence, "message": "Frame already shown."})
                    data, mime = await asyncio.to_thread(inference_image, frame.content, frame.media_type)
                    self._frames.add(key)
                    self.citations.append(citation)
                    evidence.update(remaining=4 - len(self._frames))
                    return OperationResult(refused=False, content=evidence, image=ImageBlock(data, mime))
            except TimeoutError:
                return refused(Refusal.UNAVAILABLE, "The frame decoding time budget was exhausted.")
            except ValueError as exc:
                return refused(Refusal.UNAVAILABLE, str(exc))
            finally:
                self._seconds -= time.monotonic() - start
