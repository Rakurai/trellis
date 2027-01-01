"""Pictures an operator message may reference: known project images with stable paths and human labels.

Only managed outputs, late images, reference-image companions and workspace previews resolve. Any other path is
refused, and nothing here reads file content: the agent fetches an image on demand with read_attachment."""

import mimetypes
from pathlib import PurePath
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from trellis_studio.errors import InvalidAction

_TITLE = 40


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


def _is_image(path: str) -> bool:
    return (mimetypes.guess_type(path)[0] or "").startswith("image/")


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
                if (output.get("media_type") or mimetypes.guess_type(output["path"])[0] or "").startswith("image/"):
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
                if _is_image(path):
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


def resolve(state: dict[str, Any], paths: list[str | dict[str, Any]]) -> list[Picture]:
    """The pictures for `paths` in order, each once, labelled uniquely within the message."""
    if not paths:
        return []
    known = _known(state)
    pictures: list[Picture] = []
    for source in paths:
        path = source if isinstance(source, str) else source["path"]
        matches = known.get(path, [])
        if isinstance(source, dict):
            matches = [
                p
                for p in matches
                if (p.kind, p.change, p.run, p.workspace)
                == (source["kind"], source.get("change"), source.get("run"), source.get("workspace"))
            ]
        if len(matches) != 1:
            raise InvalidAction("Choose the picture again from this project's results, reference images or previews.")
        if matches[0] not in pictures:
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
