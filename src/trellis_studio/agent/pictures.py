"""Pictures an operator message may reference: known project media with stable paths and human labels.

Only managed outputs, late files, reference-image companions and workspace previews resolve. Any other path is
refused, and nothing here reads file content: the agent fetches an image on demand with read_attachment."""

import mimetypes
from pathlib import PurePath
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from trellis_studio.errors import InvalidAction

_TITLE = 40


class _Source(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    path: str


class RunPicture(_Source):
    kind: Literal["output", "late"]
    change: str
    run: str


class ReferencePicture(_Source):
    kind: Literal["reference"]
    change: str


class PreviewPicture(_Source):
    kind: Literal["preview"]
    workspace: str


PictureSource = Annotated[RunPicture | ReferencePicture | PreviewPicture, Field(discriminator="kind")]


class Picture(BaseModel):
    """What a sent message keeps of one picture: enough to read it again and to say where it came from."""

    model_config = ConfigDict(frozen=True)

    path: str
    label: str
    kind: Literal["output", "late", "reference", "preview"]
    change: str | None = None
    run: str | None = None
    sample: int | None = None
    workspace: str | None = None

    def matches(self, source: PictureSource) -> bool:
        if self.path != source.path or self.kind != source.kind:
            return False
        if isinstance(source, PreviewPicture):
            return self.workspace == source.workspace
        if isinstance(source, ReferencePicture):
            return self.change == source.change
        return self.change == source.change and self.run == source.run


def _media(path: str, reported: str | None = None) -> bool:
    kind = reported or mimetypes.guess_type(path)[0] or "application/octet-stream"
    return not kind.startswith("text/") and kind != "application/json"


def _title(change: dict[str, Any]) -> str:
    source = (change.get("submission") or {}).get("source") or {}
    text = change.get("summary") or source.get("instruction")
    line = text.strip().splitlines()[0] if isinstance(text, str) and text.strip() else str(change["id"])
    return line if len(line) <= _TITLE else line[: _TITLE - 1] + "\u2026"


def _known(state: dict[str, Any]) -> dict[str, list[Picture]]:
    found: dict[str, list[Picture]] = {}

    def add(picture: Picture) -> None:
        found.setdefault(picture.path, []).append(picture)

    for change in state.get("changes") or []:
        title = _title(change)
        runs = change.get("runs") or []
        for index, run in enumerate(runs):
            number = len(runs) - index  # runs arrive newest first
            where = f"{title} · run {number}"
            numbers = {s["id"]: s["number"] for s in run.get("samples") or []}
            for output in run.get("outputs") or []:
                if _media(output["path"], output.get("media_type")):
                    sample = numbers.get(output["sample"])
                    label = where if sample is None else f"{where} · sample {sample}"
                    add(
                        Picture(
                            path=output["path"],
                            label=label,
                            kind="output",
                            change=change["id"],
                            run=run["id"],
                            sample=sample,
                        )
                    )
            for path in run.get("late_files") or []:
                if _media(path):
                    add(
                        Picture(
                            path=path, label=f"{where} · late file", kind="late", change=change["id"], run=run["id"]
                        )
                    )
        for companion in change.get("companions") or []:
            if companion["role"] == "reference_image":
                add(
                    Picture(path=companion["path"], label=f"{title} · reference", kind="reference", change=change["id"])
                )
    for workspace in state.get("workspaces") or []:
        for path in workspace.get("previews") or []:
            add(
                Picture(
                    path=path,
                    label=f"Workspace {workspace['id']} · {PurePath(path).name}",
                    kind="preview",
                    workspace=workspace["id"],
                )
            )
    return found


def resolve(state: dict[str, Any], sources: list[PictureSource]) -> list[Picture]:
    """Recover labels from the exact selected owner and role, without trusting the browser for evidence."""
    if not sources:
        return []
    known = _known(state)
    pictures: list[Picture] = []
    for source in dict.fromkeys(sources):
        matches = [p for p in known.get(source.path, []) if p.matches(source)]
        if len(matches) != 1:
            raise InvalidAction("Choose the picture again from this project's results, reference images or previews.")
        pictures.append(matches[0])
    seen = {p.label for p in pictures}
    if len(seen) == len(pictures):
        return pictures
    # A repeated label gets the file name, which is the same path's only other human-readable part.
    return [
        p
        if sum(q.label == p.label for q in pictures) == 1
        else p.model_copy(update={"label": f"{p.label} ({PurePath(p.path).name})"})
        for p in pictures
    ]
