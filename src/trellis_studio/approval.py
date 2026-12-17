"""Approving a run config: the one operation that starts a render, composed from the run config reading, the engine
adapter and the attempt store."""

import asyncio
import logging
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, Field

from trellis_studio import retained_download
from trellis_studio.attempt_store import (
    Attempt,
    AttemptState,
    AttemptStore,
    Binding,
    BranchHasActiveAttempt,
    EngineRun,
    OutputRecord,
    OutputToRetain,
    RetainedDetection,
    RetainedIdentity,
    RetainedResult,
    SlotStatus,
    UnscoredOutputToRetain,
    attempt_failed,
    may_run_again,
)
from trellis_studio.completeness import ProblemCode
from trellis_studio.conversation_position import ConversationPosition, RecordCounted, conversation_position
from trellis_studio.engine_adapter import (
    PIPELINE_EVALUATOR_KIND,
    PLACEHOLDER_EVALUATOR_KIND,
    Check,
    EndedWithoutOutput,
    EngineAdapter,
    EngineUnavailable,
    EvaluationFailed,
    Finished,
    FinishedOutput,
    Interrupted,
    LaunchedRun,
    LaunchRequest,
    MalformedReport,
    NotYetReported,
    Output,
    OutputIdentity,
    ProcessIdentity,
    RenderFailed,
    Running,
    SlotBinding,
)
from trellis_studio.errors import ErrorKind, StudioError
from trellis_studio.explanations import Explanation, explanation_text
from trellis_studio.project_store import INTEGRATION_BRANCH, HeldProject
from trellis_studio.proposal import Incomplete, ProposalStore, Ready, Unreadable, VersionView
from trellis_studio.qualification import Cause, MissingSlot, PresentSlot, Verdict, qualify
from trellis_studio.references import ReferenceStore
from trellis_studio.retained_download import DownloadListing, Refusal, VerifiedImage
from trellis_studio.run_config import Check as ConfiguredCheck
from trellis_studio.run_config import CheckKind, RunConfig
from trellis_studio.run_config_view import OUTPUT_CAPACITY_EXCEEDED, AttemptRef, RunConfigProblem, RunConfigView

logger = logging.getLogger("trellis_studio")


class Progress(BaseModel):
    completed: int
    total: int


class AvailableImage(BaseModel):
    kind: Literal["available"] = "available"
    url: str


class UnavailableImage(BaseModel):
    kind: Literal["unavailable"] = "unavailable"


SlotImage = AvailableImage | UnavailableImage


class ScoredSlot(BaseModel):
    slot_id: str
    index: int
    status: Literal[SlotStatus.SCORED]
    scores: dict[str, float]
    image: SlotImage


class EvaluationFailedWithImageSlot(BaseModel):
    slot_id: str
    index: int
    status: Literal[SlotStatus.EVALUATION_FAILED_WITH_IMAGE]
    image: SlotImage


class EvaluationFailedWithoutImageSlot(BaseModel):
    slot_id: str
    index: int
    status: Literal[SlotStatus.EVALUATION_FAILED_WITHOUT_IMAGE]


class RenderFailedSlot(BaseModel):
    slot_id: str
    index: int
    status: Literal[SlotStatus.RENDER_FAILED]


class MissingOutputSlot(BaseModel):
    slot_id: str
    index: int
    status: Literal[SlotStatus.MISSING]


ResultSlot = Annotated[
    ScoredSlot
    | EvaluationFailedWithImageSlot
    | EvaluationFailedWithoutImageSlot
    | RenderFailedSlot
    | MissingOutputSlot,
    Field(discriminator="status"),
]


class CheckVerdictView(BaseModel):
    check_id: str
    label: str
    kind: Literal["required", "optional"]
    scope: Literal["per_output", "aggregate"]
    slot_id: str | None
    verdict: Verdict


class ReasonView(BaseModel):
    check_id: str
    label: str
    slot_id: str | None
    cause: Cause


class QualificationView(BaseModel):
    qualifies: bool
    reasons: list[ReasonView]


class PlaceholderEvidence(BaseModel):
    kind: Literal["placeholder"] = "placeholder"


class UnrecordedEvidence(BaseModel):
    kind: Literal["unrecorded"] = "unrecorded"


class MeasuredEvidence(BaseModel):
    kind: Literal["measured"] = "measured"


class UnjudgedEvidence(BaseModel):
    kind: Literal["unjudged"] = "unjudged"


class UnfamiliarEvidence(BaseModel):
    kind: Literal["unfamiliar"] = "unfamiliar"


Evidence = Annotated[
    PlaceholderEvidence | UnrecordedEvidence | MeasuredEvidence | UnjudgedEvidence | UnfamiliarEvidence,
    Field(discriminator="kind"),
]


class ResultView(BaseModel):
    evaluation_version: str
    evidence: Evidence
    slots: list[ResultSlot]
    verdicts: list[CheckVerdictView]
    qualification: QualificationView
    conversation_position: ConversationPosition


class ExplanationView(BaseModel):
    code: Explanation
    text: str


class AttemptView(BaseModel):
    attempt_id: str
    state: AttemptState
    run_config_version: str
    seeds: list[int]
    output_count: int
    bindings: list[Binding]
    progress: Progress | None
    link: str
    result: ResultView | None
    failed: bool
    conversation_position: ConversationPosition
    can_fork: bool
    explanation: ExplanationView | None


@dataclass(frozen=True)
class _Current:
    """The version approval is judging: its run config and the completeness problems it still has."""

    version: str
    config: RunConfig
    problems: list[RunConfigProblem]


_Position = ConversationPosition | StudioError


class ApprovalService:
    """The approval order: an existing attempt, the current version, completeness, capacity, then launch."""

    def __init__(
        self,
        held: HeldProject,
        adapter: EngineAdapter,
        proposal: ProposalStore,
        references: ReferenceStore,
        thread: RecordCounted,
    ) -> None:
        self._held = held
        self._adapter = adapter
        self._proposal = proposal
        self._references = references
        self._thread = thread
        self._store = AttemptStore(Path(held.view.path) / ".git")

    async def view(self) -> RunConfigView:
        """The current proposal version and every reason it cannot be approved yet."""
        current = await self._current()
        problems = [*current.problems, *self._capacity_problems(current.config)]
        chain = await asyncio.to_thread(self._store.for_version, current.version)
        latest = chain[-1] if chain else None
        can_run_again = False
        if latest is not None:
            # Read the latest through the engine's report so a stale "running" never hides or offers the action.
            await self._attempt_view(latest)
            reconciled = await asyncio.to_thread(self._store.read, latest.attempt_id)
            can_run_again = reconciled is not None and may_run_again(reconciled) and not problems
        attempt_id = latest.attempt_id if latest is not None else None
        return RunConfigView(
            branch=INTEGRATION_BRANCH,
            version=current.version,
            complete=not current.problems,
            problems=problems,
            render_count=current.config.budget.output_count,
            can_approve=not problems and attempt_id is None,
            attempt_id=attempt_id,
            attempts=[AttemptRef(attempt_id=a.attempt_id, link=f"/results/{a.attempt_id}") for a in chain],
            can_run_again=can_run_again,
        )

    async def approve(self, version: str, *, confirmed: bool) -> AttemptView:
        started = time.monotonic()
        logger.info("approval started version=%s", version)
        try:
            attempt = await self._approve(version, await self._position(), confirmed)
        except StudioError as error:
            elapsed = time.monotonic() - started
            logger.warning("approval failed version=%s kind=%s duration=%.3fs", version, error.kind.value, elapsed)
            raise
        except Exception:
            elapsed = time.monotonic() - started
            logger.exception("approval failed version=%s kind=unexpected duration=%.3fs", version, elapsed)
            raise
        logger.info(
            "approval completed version=%s attempt=%s duration=%.3fs",
            version,
            attempt.attempt_id,
            time.monotonic() - started,
        )
        return await self._attempt_view(attempt)

    async def run_again(self, attempt_id: str, *, confirmed: bool) -> AttemptView:
        """Record and launch one new attempt after a failed or interrupted one, or answer the one already recorded."""
        started = time.monotonic()
        logger.info("run again started attempt=%s", attempt_id)
        try:
            attempt = await self._run_again(attempt_id, await self._position(), confirmed)
        except StudioError as error:
            elapsed = time.monotonic() - started
            logger.warning(
                "run again failed attempt=%s kind=%s duration=%.3fs", attempt_id, error.kind.value, elapsed
            )
            raise
        except Exception:
            elapsed = time.monotonic() - started
            logger.exception("run again failed attempt=%s kind=unexpected duration=%.3fs", attempt_id, elapsed)
            raise
        logger.info(
            "run again completed attempt=%s new_attempt=%s duration=%.3fs",
            attempt_id,
            attempt.attempt_id,
            time.monotonic() - started,
        )
        return await self._attempt_view(attempt)

    async def attempt(self, attempt_id: str) -> AttemptView:
        found = await asyncio.to_thread(self._store.read, attempt_id)
        if found is None:
            raise StudioError(ErrorKind.ATTEMPT_NOT_FOUND, "There is no attempt with that identifier.")
        return await self._attempt_view(found)

    async def output_image(self, attempt_id: str, slot_id: str) -> bytes:
        """The retained bytes of one output; the engine's directory is never read."""
        found = await asyncio.to_thread(self._store.read, attempt_id)
        if found is None:
            raise StudioError(ErrorKind.ATTEMPT_NOT_FOUND, "There is no attempt with that identifier.")
        content = await asyncio.to_thread(self._store.read_image, attempt_id, slot_id)
        if content is None:
            raise StudioError(ErrorKind.OUTPUT_NOT_FOUND, "That attempt has no such output.")
        return content

    async def _recorded_attempt(self, attempt_id: str) -> Attempt:
        """The attempt whose record names the requested identifier; a record naming another is no such attempt."""
        found = await asyncio.to_thread(self._store.read, attempt_id)
        if found is None or found.attempt_id != attempt_id:
            raise StudioError(ErrorKind.ATTEMPT_NOT_FOUND, "There is no attempt with that identifier.")
        return found

    async def downloads(self, attempt_id: str) -> DownloadListing:
        """What the operator may save from an attempt, each slot judged now by its retained file alone."""
        found = await self._recorded_attempt(attempt_id)
        return await asyncio.to_thread(retained_download.listing, self._store, found)

    async def download(self, attempt_id: str, slot_id: str, expected_sha256: str | None) -> VerifiedImage:
        """The checked bytes of one recorded output, unchanged, or the declared reason there are none to save."""
        found = await self._recorded_attempt(attempt_id)
        output = retained_download.find_slot(found, slot_id)
        outcome = (
            output
            if isinstance(output, Refusal)
            else await asyncio.to_thread(retained_download.verify, self._store, found, output, expected_sha256)
        )
        # Only a slot the record names is logged; a requested name that matched nothing is arbitrary input.
        logged_slot = "-" if isinstance(output, Refusal) else output.slot_id
        logger.info(
            "download attempt=%s slot=%s outcome=%s", attempt_id, logged_slot, getattr(outcome, "value", "saved")
        )
        match outcome:
            case VerifiedImage():
                return outcome
            case Refusal.NOT_FOUND:
                raise StudioError(ErrorKind.OUTPUT_NOT_FOUND, "That attempt has no such output.")
            case Refusal.CHANGED:
                raise StudioError(ErrorKind.OUTPUT_CHANGED, "That image has changed since it was listed.")
            case Refusal.NOT_DOWNLOADABLE | Refusal.AMBIGUOUS:
                raise StudioError(ErrorKind.OUTPUT_NOT_DOWNLOADABLE, "That image cannot be saved safely.")

    async def _current(self) -> "_Current":
        """The newest version, judged by the proposal store's one completeness rule."""
        newest = await self._proposal.newest()
        if newest is None:
            raise StudioError(ErrorKind.RUN_CONFIG_MISSING, "There is no proposal yet.")
        return await self._judged(await self._proposal.version(newest))

    async def _judged(self, version: VersionView) -> "_Current":
        readiness = version.readiness
        if isinstance(readiness, Unreadable) or version.run_config is None:
            message = readiness.message if isinstance(readiness, Unreadable) else "The run config cannot be read."
            raise StudioError(ErrorKind.RUN_CONFIG_INVALID, message)
        problems: list[RunConfigProblem] = []
        if isinstance(readiness, Incomplete):
            for problem in readiness.problems:
                if problem.code is ProblemCode.NODE_TYPES_UNAVAILABLE:
                    raise StudioError(ErrorKind.COMFYUI_UNREACHABLE, problem.message)
                problems.append(RunConfigProblem(kind=problem.code.value, message=problem.message))
        elif not isinstance(readiness, Ready):
            raise AssertionError("Readiness is ready, incomplete or unreadable.")
        return _Current(version.id, version.run_config, problems)

    async def _refuse_fork_only(self, version: str) -> None:
        """Refuse a version that exists only on a fork's line: a fork is idle and has no execution path."""
        if await self._proposal.only_on_a_fork_line(version):
            raise StudioError(
                ErrorKind.FORK_IS_IDLE,
                "That version belongs to a fork, which is idle and cannot run. Approve a version on the main line.",
            )

    async def _approve(self, version: str, position: "_Position", confirmed: bool) -> Attempt:
        await self._refuse_fork_only(version)
        existing = await asyncio.to_thread(self._store.for_version, version)
        if existing:
            return existing[0]
        _require_confirmation(confirmed)
        newest = await self._newest(version)
        return await self._judge_and_launch(newest, position, rerun_of=None)

    async def _run_again(self, attempt_id: str, position: "_Position", confirmed: bool) -> Attempt:
        found = await asyncio.to_thread(self._store.read, attempt_id)
        if found is None:
            raise StudioError(ErrorKind.ATTEMPT_NOT_FOUND, "There is no attempt with that identifier.")
        await self._reconcile_running()
        attempt = await asyncio.to_thread(self._store.read, attempt_id)
        if attempt is None:
            raise StudioError(ErrorKind.ATTEMPT_NOT_FOUND, "There is no attempt with that identifier.")
        await self._refuse_fork_only(attempt.run_config_version)
        successor = await asyncio.to_thread(self._store.successor, attempt_id)
        if successor is not None:
            return successor
        _require_confirmation(confirmed)
        newest = await self._newest(attempt.run_config_version)
        if attempt.state is AttemptState.RUNNING:
            raise StudioError(
                ErrorKind.BRANCH_HAS_ACTIVE_ATTEMPT,
                "That attempt is still running. Run it again if it fails or is interrupted.",
            )
        if not may_run_again(attempt):
            raise StudioError(
                ErrorKind.ATTEMPT_NOT_FAILED,
                "That attempt finished successfully, so there is nothing to run again.",
            )
        return await self._judge_and_launch(newest, position, rerun_of=attempt_id)

    async def _position(self) -> _Position:
        """The conversation position as the request arrives. An unreadable thread is held, not raised, because only a
        request that would launch fails for it."""
        try:
            return await conversation_position(self._thread)
        except StudioError as error:
            return error

    async def _newest(self, version: str) -> str:
        """The proposal's newest version, which must be the one named."""
        newest = await self._proposal.newest()
        if newest is None:
            raise StudioError(ErrorKind.RUN_CONFIG_MISSING, "There is no proposal yet.")
        if newest != version:
            raise StudioError(
                ErrorKind.VERSION_NOT_CURRENT,
                "That is not the current version of the run config. Review the current version and approve it instead.",
            )
        return newest

    async def _judge_and_launch(self, newest: str, position: "_Position", *, rerun_of: str | None) -> Attempt:
        current = await self._judged(await self._proposal.version(newest))
        if current.problems:
            raise StudioError(
                ErrorKind.RUN_CONFIG_INCOMPLETE,
                "The run config is not complete: " + " ".join(problem.message for problem in current.problems),
            )
        capacity = self._capacity_problems(current.config)
        if capacity:
            raise StudioError(ErrorKind.OUTPUT_CAPACITY_EXCEEDED, capacity[0].message)
        if isinstance(position, StudioError):
            raise position
        return await self._launch(current, position, rerun_of)

    async def _reconcile_running(self) -> None:
        """Retain a finished or dead engine's result for every attempt still recorded as running on the branch."""
        for running in await asyncio.to_thread(self._store.active_on, INTEGRATION_BRANCH):
            await self._attempt_view(running)

    async def _launch(self, current: "_Current", position: ConversationPosition, rerun_of: str | None) -> Attempt:
        await self._refuse_fork_only(current.version)
        config = current.config
        evaluation, budget = config.evaluation, config.budget
        workflow = await self._proposal.workflow_bytes(current.version)
        if budget.output_count is None or workflow is None:
            raise AssertionError("A complete run config declares an output count and a workflow.")
        bindings = [Binding(slot=b.slot, reference=b.reference_id, purpose=b.purpose) for b in config.bindings]
        seeds, output_count = list(budget.seeds), budget.output_count
        slot_bindings = []
        for binding in bindings:
            file = await asyncio.to_thread(self._references.media_file, binding.reference)
            slot_bindings.append(SlotBinding(binding.slot, file, binding.purpose))
        loop = asyncio.get_running_loop()
        # A finished engine releases the branch only once its result is retained, so retain it before deciding.
        await self._reconcile_running()

        def launch(attempt_id: str) -> EngineRun:
            request = LaunchRequest(
                run_id=attempt_id,
                target_dir=self._store.target_directory(attempt_id),
                run_dir=self._store.run_directory(attempt_id),
                workflow=workflow,
                seed=seeds[0],  # the adapter's capacity is one output
                bindings=tuple(slot_bindings),
                checks=tuple(Check(check.id, check.measure) for check in evaluation.checks),
            )
            run = asyncio.run_coroutine_threadsafe(self._adapter.launch(request), loop).result()
            return EngineRun(
                run_id=run.run_id,
                run_directory=str(run.run_dir),
                process_id=run.process.pid,
                process_started_at=run.process.started_at,
            )

        try:
            if rerun_of is None:
                attempt, _ = await asyncio.to_thread(
                    self._store.create_or_get,
                    branch=INTEGRATION_BRANCH,
                    run_config_version=current.version,
                    seeds=seeds,
                    output_count=output_count,
                    bindings=bindings,
                    launch=launch,
                    conversation_position=position,
                )
            else:
                attempt, _ = await asyncio.to_thread(
                    self._store.rerun,
                    rerun_of,
                    branch=INTEGRATION_BRANCH,
                    run_config_version=current.version,
                    seeds=seeds,
                    output_count=output_count,
                    bindings=bindings,
                    launch=launch,
                    conversation_position=position,
                )
        except BranchHasActiveAttempt as error:
            raise StudioError(
                ErrorKind.BRANCH_HAS_ACTIVE_ATTEMPT,
                "Another approved run is still running on this branch. Run again when it has finished.",
            ) from error
        except EngineUnavailable as error:
            raise StudioError(ErrorKind.ENGINE_UNAVAILABLE, str(error)) from None
        return attempt

    def _capacity_problems(self, config: RunConfig) -> list[RunConfigProblem]:
        declared = config.budget.output_count
        if declared is None or declared <= self._adapter.capacity:
            return []
        return [
            RunConfigProblem(
                kind=OUTPUT_CAPACITY_EXCEEDED,
                message=f"The run config declares {declared} outputs but the engine supports {self._adapter.capacity} "
                "per approval.",
            )
        ]

    async def _attempt_view(self, attempt: Attempt) -> AttemptView:
        """The view derived from the authoritative source: a complete attempt from its record alone, a running one
        from the engine's report, which on a finished report is retained first."""
        progress = None
        if attempt.state is AttemptState.RUNNING:
            run = LaunchedRun(
                attempt.engine.run_id,
                Path(attempt.engine.run_directory),
                ProcessIdentity(attempt.engine.process_id, attempt.engine.process_started_at),
            )
            try:
                report = await self._adapter.read(run, attempt.output_count)
                if isinstance(report, Finished | EndedWithoutOutput | Interrupted):
                    declared = await self._declared_evaluation_version(attempt)
                    attempt = await asyncio.to_thread(self._retain, attempt, report, declared)
            except (MalformedReport, OSError) as error:
                logger.error("engine report unusable attempt=%s error=%s", attempt.attempt_id, error)
                raise StudioError(
                    ErrorKind.ENGINE_REPORT_MALFORMED, "The render engine's report could not be read."
                ) from None
            if isinstance(report, Running):
                progress = Progress(completed=report.completed, total=report.total)
            elif isinstance(report, NotYetReported):
                progress = Progress(completed=0, total=attempt.output_count)
        return AttemptView(
            attempt_id=attempt.attempt_id,
            state=attempt.state,
            run_config_version=attempt.run_config_version,
            seeds=attempt.seeds,
            output_count=attempt.output_count,
            bindings=attempt.bindings,
            progress=progress,
            link=f"/results/{attempt.attempt_id}",
            result=await self._result_view(attempt),
            failed=attempt_failed(attempt),
            conversation_position=attempt.conversation_position,
            can_fork=attempt.result is not None,
            explanation=_explanation_view(attempt),
        )

    async def _result_view(self, attempt: Attempt) -> ResultView | None:
        """The retained result with its verdicts, derived from the checks of the run config version the attempt was
        approved at (never the branch tip), so a later edit cannot change what an attempt concluded."""
        if attempt.result is None:
            return None
        evaluation = (await self._proposal.run_config(attempt.run_config_version)).evaluation
        readable = await asyncio.to_thread(self._readable_images, attempt)
        return result_view(attempt, evaluation.checks, readable)

    def _readable_images(self, attempt: Attempt) -> set[str]:
        """The slots whose retained image the store can read now."""
        if attempt.result is None:
            return set()
        return {
            output.slot_id
            for output in attempt.result.outputs
            if self._store.read_image(attempt.attempt_id, output.slot_id) is not None
        }

    def _retain(
        self, attempt: Attempt, report: Finished | EndedWithoutOutput | Interrupted, declared_version: str
    ) -> Attempt:
        """Retain one slot per declared output: the listed outputs by their status, every other index as missing. A run
        that ended without usable output, and an interrupted one, has every slot missing under the evaluation version
        its run config declared."""
        count = attempt.output_count
        listed: dict[int, Output] = {}
        evaluation_version = declared_version
        aggregates = None
        evaluator_kind = None
        explanation = report.explanation
        if isinstance(report, Finished):
            aggregates = report.aggregates
            evaluator_kind = report.evaluator_kind
            for output in report.outputs:
                if not 0 <= output.slot < count or output.slot in listed:
                    raise MalformedReport("manifest.json")
                listed[output.slot] = output
        outputs: list[OutputToRetain | UnscoredOutputToRetain] = []
        for position in range(count):
            slot_id, index = f"output-{position + 1}", position + 1
            match listed.get(position):
                case FinishedOutput() as scored:
                    identity = _retained_identity(scored.identity)
                    detections = (
                        None
                        if scored.detections is None
                        else tuple(RetainedDetection(d.element, d.evidence) for d in scored.detections)
                    )
                    outputs.append(
                        OutputToRetain(slot_id, index, scored.scores, scored.image_path, detections, identity)
                    )
                case EvaluationFailed(image_path=None) as failed:
                    outputs.append(
                        UnscoredOutputToRetain(
                            slot_id,
                            index,
                            SlotStatus.EVALUATION_FAILED_WITHOUT_IMAGE,
                            identity=_retained_identity(failed.identity),
                        )
                    )
                case EvaluationFailed(image_path=path) as failed:
                    outputs.append(
                        UnscoredOutputToRetain(
                            slot_id,
                            index,
                            SlotStatus.EVALUATION_FAILED_WITH_IMAGE,
                            path,
                            _retained_identity(failed.identity),
                        )
                    )
                case RenderFailed() as failed:
                    outputs.append(
                        UnscoredOutputToRetain(
                            slot_id, index, SlotStatus.RENDER_FAILED, identity=_retained_identity(failed.identity)
                        )
                    )
                case _:
                    outputs.append(UnscoredOutputToRetain(slot_id, index, SlotStatus.MISSING))
        if isinstance(report, Interrupted):
            retained = self._store.interrupt(
                attempt.attempt_id, evaluation_version, outputs, explanation=explanation, evaluator_kind=evaluator_kind
            )
            logger.warning("attempt interrupted attempt=%s kept_outputs=%d", attempt.attempt_id, len(listed))
            return retained
        return self._store.retain(
            attempt.attempt_id, evaluation_version, outputs, aggregates, explanation, evaluator_kind
        )

    async def _declared_evaluation_version(self, attempt: Attempt) -> str:
        return (await self._proposal.run_config(attempt.run_config_version)).evaluation.version


def _retained_identity(identity: OutputIdentity | None) -> RetainedIdentity | None:
    if identity is None:
        return None
    return RetainedIdentity(
        run_id=identity.run_id,
        replica_index=identity.replica_index,
        node_id=identity.node_id,
        output_index=identity.output_index,
    )


def _require_confirmation(confirmed: bool) -> None:
    """A request that would start a render needs the operator's confirmation, judged before anything else."""
    if not confirmed:
        raise StudioError(
            ErrorKind.REAL_RENDER_NOT_CONFIRMED,
            "This run makes one real render through comfy-opt and ComfyUI, "
            "so it needs your confirmation before it starts.",
        )


def _explanation_view(attempt: Attempt) -> ExplanationView | None:
    """The explanation retained with the result, in the fixed words for its code; None when the result has none."""
    if attempt.result is None or attempt.result.explanation is None:
        return None
    return ExplanationView(code=attempt.result.explanation, text=explanation_text(attempt.result.explanation))


def slot_view(attempt_id: str, output: OutputRecord, readable: set[str]) -> ResultSlot:
    image: SlotImage = (
        AvailableImage(url=f"/api/project/attempts/{attempt_id}/outputs/{output.slot_id}/image")
        if output.slot_id in readable
        else UnavailableImage()
    )
    slot_id, index = output.slot_id, output.index
    match output.status:
        case SlotStatus.SCORED:
            if output.scores is None:
                raise AssertionError("A scored slot has scores.")
            return ScoredSlot(slot_id=slot_id, index=index, status=output.status, scores=output.scores, image=image)
        case SlotStatus.EVALUATION_FAILED_WITH_IMAGE:
            return EvaluationFailedWithImageSlot(slot_id=slot_id, index=index, status=output.status, image=image)
        case SlotStatus.EVALUATION_FAILED_WITHOUT_IMAGE:
            return EvaluationFailedWithoutImageSlot(slot_id=slot_id, index=index, status=output.status)
        case SlotStatus.RENDER_FAILED:
            return RenderFailedSlot(slot_id=slot_id, index=index, status=output.status)
        case SlotStatus.MISSING:
            return MissingOutputSlot(slot_id=slot_id, index=index, status=output.status)


def _evidence(result: RetainedResult) -> Evidence:
    """The evidence kind read from the retained evaluator kind and slot statuses, never from a re-score."""
    kind = result.evaluator_kind
    if kind is None:
        return UnrecordedEvidence()
    if kind == PLACEHOLDER_EVALUATOR_KIND:
        return PlaceholderEvidence()
    if kind != PIPELINE_EVALUATOR_KIND:
        return UnfamiliarEvidence()
    if any(output.status is SlotStatus.SCORED for output in result.outputs):
        return MeasuredEvidence()
    return UnjudgedEvidence()


def result_view(attempt: Attempt, checks: list[ConfiguredCheck], readable: set[str]) -> ResultView:
    result = attempt.result
    if result is None:
        raise AssertionError("Only a complete attempt has a result.")
    evidence = _evidence(result)
    # Placeholder, unjudged and unfamiliar scores are not a judgment Trellis can read: feed qualification no evidence.
    judged = evidence.kind in ("measured", "unrecorded")
    slots = [
        PresentSlot(
            output.slot_id,
            output.scores,
            None if output.detections is None else frozenset(d.element for d in output.detections),
        )
        if output.status is SlotStatus.SCORED and output.scores is not None and judged
        else MissingSlot(output.slot_id)
        for output in result.outputs
    ]
    qualification = qualify(checks, slots, result.aggregates if judged else None)
    by_id = {check.id: check for check in checks}
    return ResultView(
        evaluation_version=result.evaluation_version,
        evidence=evidence,
        slots=[slot_view(attempt.attempt_id, output, readable) for output in result.outputs],
        verdicts=[
            CheckVerdictView(
                check_id=v.check_id,
                label=by_id[v.check_id].label,
                kind="required" if by_id[v.check_id].kind is CheckKind.REQUIRED else "optional",
                scope=by_id[v.check_id].scope.value,
                slot_id=v.slot_id,
                verdict=v.verdict,
            )
            for v in qualification.verdicts
        ],
        conversation_position=attempt.conversation_position,
        qualification=QualificationView(
            qualifies=qualification.qualifies,
            reasons=[
                ReasonView(check_id=r.check_id, label=by_id[r.check_id].label, slot_id=r.slot_id, cause=r.cause)
                for r in qualification.reasons
            ],
        ),
    )
