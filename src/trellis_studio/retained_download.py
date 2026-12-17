"""Saving one retained Studio image (slice #266): which retained files the operator may take, judged on every request.

An output is downloadable only when its recorded slot kept an image, the file is a regular file inside the attempt, its
bytes match the digest its record kept (a record written before digests were kept has none, and its file is judged by
its own bytes), and the bytes are a clean PNG. The bytes returned are always those that were checked, unchanged. A
listing entry carries the digest it saw, so a file that has changed since is refused instead of saved.
"""

import hashlib
import threading
from collections import OrderedDict
from dataclasses import dataclass
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, Field

from trellis_studio.attempt_store import (
    Attempt,
    AttemptStore,
    RetainedFileProblem,
    RetainedOutput,
    SlotStatus,
)
from trellis_studio.clean_png import MAX_FILE_BYTES, is_clean_png

_WITH_IMAGE = frozenset({SlotStatus.SCORED, SlotStatus.EVALUATION_FAILED_WITH_IMAGE})
_REMEMBERED_VERDICTS = 512


class _Verdicts:
    """Which content digests were judged clean or not, so a repeated listing does not inflate the same image again.
    Only the digest of bytes read on this request is looked up and no bytes are kept, so a changed file has a new
    digest and is judged afresh."""

    def __init__(self, capacity: int) -> None:
        self._capacity = capacity
        self._verdicts: OrderedDict[str, bool] = OrderedDict()
        self._lock = threading.Lock()

    def clean(self, digest: str, content: bytes) -> bool:
        with self._lock:
            known = self._verdicts.get(digest)
            if known is not None:
                self._verdicts.move_to_end(digest)
                return known
        verdict = is_clean_png(content)
        with self._lock:
            self._verdicts[digest] = verdict
            while len(self._verdicts) > self._capacity:
                self._verdicts.popitem(last=False)
        return verdict


_verdicts = _Verdicts(_REMEMBERED_VERDICTS)


class AvailableDownload(BaseModel):
    kind: Literal["available"] = "available"
    url: str
    filename: str


class UnavailableDownload(BaseModel):
    kind: Literal["unavailable"] = "unavailable"


SlotDownload = Annotated[AvailableDownload | UnavailableDownload, Field(discriminator="kind")]


class SlotDownloadEntry(BaseModel):
    slot_id: str
    download: SlotDownload


class DownloadListing(BaseModel):
    slots: list[SlotDownloadEntry]


class Refusal(StrEnum):
    NOT_FOUND = "not_found"
    NOT_DOWNLOADABLE = "not_downloadable"
    CHANGED = "changed"
    AMBIGUOUS = "ambiguous"


@dataclass(frozen=True)
class VerifiedImage:
    content: bytes
    sha256: str
    filename: str


def filename_for(attempt_id: str, slot_id: str) -> str:
    return f"{attempt_id}-{slot_id}.png"


def find_slot(attempt: Attempt, slot_id: str) -> RetainedOutput | Refusal:
    """The one recorded output with this slot, `NOT_FOUND` when none, `AMBIGUOUS` when the record names it twice."""
    matches = [] if attempt.result is None else [o for o in attempt.result.outputs if o.slot_id == slot_id]
    if not matches:
        return Refusal.NOT_FOUND
    return matches[0] if len(matches) == 1 else Refusal.AMBIGUOUS


def verify(
    store: AttemptStore, attempt: Attempt, output: RetainedOutput, expected_sha256: str | None = None
) -> VerifiedImage | Refusal:
    """The checked image of a recorded slot, or why it cannot be saved. `expected_sha256` is the digest a listing
    showed; bytes that no longer match it are `CHANGED` and are not returned."""
    if output.status not in _WITH_IMAGE:
        return Refusal.NOT_FOUND
    found = store.read_regular_image(attempt.attempt_id, output.slot_id, MAX_FILE_BYTES)
    if found is RetainedFileProblem.ABSENT:
        return Refusal.NOT_FOUND
    if isinstance(found, RetainedFileProblem):
        return Refusal.NOT_DOWNLOADABLE
    digest = hashlib.sha256(found).hexdigest()
    if expected_sha256 is not None and expected_sha256.lower() != digest:
        return Refusal.CHANGED
    if output.sha256 is not None and output.sha256 != digest:
        return Refusal.NOT_DOWNLOADABLE
    if not _verdicts.clean(digest, found):
        return Refusal.NOT_DOWNLOADABLE
    return VerifiedImage(found, digest, filename_for(attempt.attempt_id, output.slot_id))


def listing(store: AttemptStore, attempt: Attempt) -> DownloadListing:
    entries: list[SlotDownloadEntry] = []
    outputs = [] if attempt.result is None else attempt.result.outputs
    names = [output.slot_id for output in outputs]
    for output in outputs:
        checked = Refusal.AMBIGUOUS if names.count(output.slot_id) > 1 else verify(store, attempt, output)
        download: AvailableDownload | UnavailableDownload = UnavailableDownload()
        if isinstance(checked, VerifiedImage):
            base = f"/api/project/attempts/{attempt.attempt_id}/outputs/{output.slot_id}/download"
            url = f"{base}?sha256={checked.sha256}"
            download = AvailableDownload(url=url, filename=checked.filename)
        entries.append(SlotDownloadEntry(slot_id=output.slot_id, download=download))
    return DownloadListing(slots=entries)
