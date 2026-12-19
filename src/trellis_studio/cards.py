"""Cards: the commits Optimus made on a branch, read with plain Git, and the images their renders left outside it.

A commit is a card only if its trailer paragraph says `CLO-Outcome` is `measured`, `unscored` or `abandoned`; the
setup commit, hand commits and old-format commits are not cards. The parser follows Optimus's own message format.
"""

import json
import re
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from pydantic import AwareDatetime, BaseModel

from trellis_studio.errors import ErrorKind, StudioError
from trellis_studio.git_support import run_git
from trellis_studio.recorded_evidence import RecordedResult
from trellis_studio.retained_image import (
    AvailableImage,
    ExperimentImage,
    OutputEvidence,
    UnavailableImage,
    evidence_of,
    read_output_record,
    unavailable,
)

DIFF_LIMIT = 1 << 20
TITLE_LIMIT = 140
INTEGRATION_DIFF_LIMIT = 40 * 1024
_TRAILER = re.compile(r"^(CLO-[\w-]+):\s*(.+)$")
_SECTION = re.compile(r"^(Request|Hypothesis|Result|Lesson):\s*$")
_ESCAPED = re.compile(r"^(\\+)((?:Request|Hypothesis|Result|Lesson):\s*)$")
_SECTIONS = ("Request", "Hypothesis", "Result", "Lesson")
_METRICS = re.compile(r"```clo-metrics\s*\n(.*?)\n```", re.DOTALL)
_SHA = re.compile(r"[0-9a-f]{40}")
_OUTCOMES = ("measured", "unscored", "abandoned")


class Abandoned(BaseModel):
    reason: str
    stage: str | None
    attempts: int | None


class CardOutput(OutputEvidence):
    image: ExperimentImage


class Card(BaseModel):
    sha: str
    parent: str | None
    time: AwareDatetime
    title: str
    outcome: Literal["measured", "unscored", "abandoned"]
    request: str
    """What was asked for, in full; empty for a try the builder chose itself."""
    hypothesis: str
    result: str
    lesson: str
    metrics: dict[str, float]
    constraints: dict[str, str]
    eligible: bool
    abandoned: Abandoned | None
    outputs: list[CardOutput]
    images_unavailable: UnavailableImage | None
    """Why a card that should have images has none to show; the card's change and scores are still read."""


class CardDetail(Card):
    diff: str
    diff_truncated: bool
    goal_yaml: str | None


class CardPage(BaseModel):
    cards: list[Card]
    """Oldest to newest, ending at the newest card of the page."""
    has_older: bool


@dataclass(frozen=True)
class _Commit:
    sha: str
    parent: str | None
    time: datetime
    message: str


def _split(message: str) -> tuple[list[str], list[str], str]:
    """Narrative lines, the last paragraph made only of `CLO-` lines, and the text after it."""
    lines = message.splitlines()
    index = len(lines)
    while index > 1:
        while index > 1 and not lines[index - 1].strip():
            index -= 1
        stop = index
        while index > 1 and lines[index - 1].strip():
            index -= 1
        paragraph = lines[index:stop]
        if paragraph and all(_TRAILER.match(line) for line in paragraph):
            return lines[1:index], paragraph, "\n".join(lines[stop:])
    return lines[1:], [], ""


def _trailers(message: str) -> tuple[dict[str, str], dict[str, str]]:
    """The trailers by name, and the `CLO-Constraint: name=status` ones apart."""
    trailers: dict[str, str] = {}
    constraints: dict[str, str] = {}
    for line in _split(message)[1]:
        name, _, value = line.partition(":")
        if name == "CLO-Constraint":
            constraint, _, status = value.strip().partition("=")
            constraints[constraint.strip()] = status.strip()
        else:
            trailers[name] = value.strip()
    return trailers, constraints


def _sections(narrative: list[str]) -> dict[str, str]:
    sections: dict[str, list[str]] = {}
    current: str | None = None
    for line in narrative:
        header = _SECTION.match(line)
        if header and (current is None or _SECTIONS.index(header.group(1)) > _SECTIONS.index(current)):
            current = header.group(1)
            sections[current] = []
        elif current is not None:
            sections[current].append(line[1:] if _ESCAPED.match(line) else line)
    return {name: "\n".join(lines).strip() for name, lines in sections.items()}


def _images(project: Path, sha: str, output_dir: str | None) -> tuple[list[CardOutput], UnavailableImage | None]:
    record = read_output_record(project, output_dir)
    if not isinstance(record, RecordedResult):
        return [], unavailable(record)
    outputs = []
    for number, output in enumerate(record.outputs):
        image: ExperimentImage = (
            AvailableImage(url=f"/api/project/cards/{sha}/images/{number}")
            if isinstance(output.image, Path)
            else unavailable(output.image)
        )
        outputs.append(CardOutput(**evidence_of(output).model_dump(), image=image))
    return outputs, None


def _is_card(commit: _Commit) -> bool:
    return _trailers(commit.message)[0].get("CLO-Outcome") in _OUTCOMES


def _title(subject: str, sections: dict[str, str]) -> str:
    """The subject without the engine's prefix. The engine cuts it at 60 characters, so a cut one is replaced by the
    first line of the section it came from."""
    title = re.sub(r"^clo-(change|exp|abandoned|integrate): ", "", subject)
    for name in ("Request", "Hypothesis"):
        line = sections.get(name, "").partition("\n")[0]
        if title and line.startswith(title):
            return line if len(line) <= TITLE_LIMIT else line[:TITLE_LIMIT].rsplit(" ", 1)[0] + "…"
    return title


def _parse(project: Path, commit: _Commit) -> Card | None:
    trailers, constraints = _trailers(commit.message)
    outcome = trailers.get("CLO-Outcome")
    if outcome not in _OUTCOMES:
        return None
    narrative, _, after = _split(commit.message)
    sections = _sections(narrative)
    envelope = _METRICS.search(after)
    try:
        metrics = {k: float(v) for k, v in json.loads(envelope.group(1))["metrics_after"].items()} if envelope else {}
    except (ValueError, KeyError, TypeError, AttributeError):
        metrics = {}
    subject = commit.message.splitlines()[0] if commit.message else ""
    abandoned = None
    outputs: list[CardOutput] = []
    missing: UnavailableImage | None = None
    if outcome == "abandoned":
        attempts = trailers.get("CLO-Attempts", "")
        abandoned = Abandoned(
            reason=trailers.get("CLO-Abandoned", ""),
            stage=trailers.get("CLO-Stage"),
            attempts=int(attempts) if attempts.isdigit() else None,
        )
    else:
        outputs, missing = _images(project, commit.sha, trailers.get("CLO-Output-Dir"))
    return Card(
        sha=commit.sha,
        parent=commit.parent,
        time=commit.time,
        title=_title(subject, sections),
        outcome=outcome,  # type: ignore[arg-type]  # narrowed by the membership test above
        request=sections.get("Request", ""),
        hypothesis=sections.get("Hypothesis", ""),
        result=sections.get("Result", ""),
        lesson=sections.get("Lesson", ""),
        metrics=metrics,
        constraints=constraints,
        eligible=outcome == "measured" and all(status == "passed" for status in constraints.values()),
        abandoned=abandoned,
        outputs=outputs,
        images_unavailable=missing,
    )


class Cards:
    """Reads one project's cards. Every method blocks on Git: call it off the event loop."""

    def __init__(self, project: Path) -> None:
        self._project = project

    def _log(self, *arguments: str) -> list[_Commit]:
        out = run_git(self._project, "log", "--first-parent", "-z", "--format=%H%x1f%P%x1f%ct%x1f%B", *arguments)
        commits = []
        for record in out.stdout.decode().split("\0"):
            if record.strip():
                sha, parents, seconds, message = record.lstrip("\n").split("\x1f", 3)
                first_parent = parents.split()[0] if parents else None
                commits.append(_Commit(sha, first_parent, datetime.fromtimestamp(int(seconds), UTC), message))
        return commits

    def page(self, branch: str, before: str | None, limit: int) -> CardPage:
        """Only the page's own cards read their images, which are digest-checked each time."""
        found = [commit for commit in self._log(f"refs/heads/{branch}") if _is_card(commit)]
        if before is not None:
            older = [commit.sha for commit in found]
            found = found[older.index(before) + 1 :] if before in older else []
        cards = [card for commit in found[:limit] if (card := _parse(self._project, commit))]
        return CardPage(cards=cards[::-1], has_older=len(found) > limit)

    def since(self, base: str, branch: str) -> Iterator[Card]:
        """The cards `branch` has that `base` does not, newest first, each read when it is asked for."""
        return (card for commit in self._log(f"{base}..refs/heads/{branch}") if (card := _parse(self._project, commit)))

    def workflow_difference(self, base_branch: str, sha: str) -> tuple[str, bool]:
        """How `workflow.json` at card `sha` differs from where its branch left `base_branch`, cut at
        `INTEGRATION_DIFF_LIMIT` bytes; the flag says it was cut."""
        base = run_git(self._project, "merge-base", f"refs/heads/{base_branch}", sha, check=False)
        if base.returncode != 0:
            return "", False
        diff = run_git(self._project, "diff", "--no-color", base.stdout.decode().strip(), sha, "--", "workflow.json")
        return diff.stdout[:INTEGRATION_DIFF_LIMIT].decode(errors="replace"), len(diff.stdout) > INTEGRATION_DIFF_LIMIT

    def one(self, sha: str) -> Card:
        if not _SHA.fullmatch(sha):
            raise StudioError(ErrorKind.CARD_NOT_FOUND, "There is no card with that identifier.")
        found = run_git(self._project, "cat-file", "-e", f"{sha}^{{commit}}", check=False)
        card = None
        if found.returncode == 0:
            card = next((_parse(self._project, commit) for commit in self._log("-1", sha)), None)
        if card is None:
            raise StudioError(ErrorKind.CARD_NOT_FOUND, "There is no card with that identifier.")
        return card

    def detail(self, sha: str) -> CardDetail:
        card = self.one(sha)
        diff = run_git(self._project, "diff", "--no-color", f"{sha}^", sha, check=False).stdout
        shown = diff[:DIFF_LIMIT].decode(errors="replace")
        goal = self.file(sha, "goal.yaml")
        return CardDetail(**card.model_dump(), diff=shown, diff_truncated=len(diff) > DIFF_LIMIT, goal_yaml=goal)

    def image(self, sha: str, number: int) -> bytes:
        """The PNG of one output of a card, digest-checked by the record reader, or output_not_found."""
        self.one(sha)
        directory = _trailers(self._log("-1", sha)[0].message)[0].get("CLO-Output-Dir")
        record = read_output_record(self._project, directory)
        outputs = record.outputs if isinstance(record, RecordedResult) else ()
        image = outputs[number].image if 0 <= number < len(outputs) else None
        if not isinstance(image, Path):
            raise StudioError(ErrorKind.OUTPUT_NOT_FOUND, "That image is not available.")
        return image.read_bytes()

    def file(self, rev: str, path: str) -> str | None:
        shown = run_git(self._project, "show", f"{rev}:{path}", check=False)
        return shown.stdout.decode(errors="replace") if shown.returncode == 0 else None

    def count_after(self, base: str, branch: str) -> int:
        """How many commits `branch` has that `base` does not."""
        counted = run_git(self._project, "rev-list", "--count", f"{base}..refs/heads/{branch}", check=False)
        return int(counted.stdout) if counted.returncode == 0 else 0
