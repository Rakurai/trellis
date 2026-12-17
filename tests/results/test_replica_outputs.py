"""Reading a producer's retained outputs across replicas (slice #239, S2.1 and S2.2, R4), offline, through
`EngineAdapter.read` on a disposable run directory in the producer's layout (`standalone_support`).

Interface these tests fix, in `trellis_studio.engine_adapter`; anything else is the implementor's choice:

- `Finished.outputs` lists every output slot of every replica, in replica order then the manifest's order within a
  replica; `slot` is the zero-based position in that list, and `expected_outputs` is the total across replicas.
- `FinishedOutput.image_path` is `None` when the output's own file is unusable (outside the evidence directory, not a
  file, gone). The output keeps its scores. An unusable file never fails the report and never changes another output.
- An output whose identity does not belong where it sits (another run, another replica, or one identity twice in a
  replica) is `MissingOutput`: its file and scores are not attributed to any slot. Neighbors are untouched.
- An evaluator `kind` the adapter has not seen is not a reason to refuse: the report is `Finished` with that kind.
- A wrong run, an unknown layout version, repeated replica indices or a count that is not the approved one are an
  unsupported enclosing structure: `Interrupted(RESULT_UNRECOGNIZED)` once the process is gone, `MalformedReport`
  while it lives. The producer's free text is never read or carried.
"""

import os
from pathlib import Path
from typing import Any

import pytest

from standalone_support import DIAGNOSTIC, RUN_ID, file_of, lay_out, manifest, output, png, read, replica
from trellis_studio.engine_adapter import (
    EvaluationFailed,
    Finished,
    FinishedOutput,
    Interrupted,
    MalformedReport,
    MissingOutput,
)
from trellis_studio.explanations import Explanation

IDENTITIES = [(0, "9", 0), (0, "9", 1), (0, "12", 0), (1, "9", 0), (1, "9", 1), (1, "12", 0)]


def two_replicas(**overrides: Any) -> dict[str, Any]:
    """Replicas 0 and 1, each with node 9 outputs 0 and 1 and node 12 output 0. `overrides` maps an identity tuple to
    the output record replacing the conventional one."""
    def record(identity: tuple[int, str, int]) -> dict[str, Any]:
        key = f"r{identity[0]}n{identity[1]}i{identity[2]}"
        replacement = overrides.get(key)
        scores = score_of(IDENTITIES.index(identity))
        return replacement if replacement is not None else output(*identity, scores=scores)

    return manifest([replica(0, [record(i) for i in IDENTITIES[:3]]), replica(1, [record(i) for i in IDENTITIES[3:]])])


def finished(run_dir: Path, expected: int = 6) -> Finished:
    report = read(run_dir, expected)
    assert isinstance(report, Finished), report
    return report


def score_of(index: int) -> dict[str, float]:
    return {"aesthetic": 0.1 * (index + 1)}


def bytes_of(run_dir: Path, out: object) -> bytes | None:
    assert isinstance(out, FinishedOutput)
    return None if out.image_path is None else out.image_path.read_bytes()


def test_every_identity_resolves_to_its_own_image_and_scores_across_replicas_that_repeat_node_and_output_indices(
    tmp_path: Path,
) -> None:
    run_dir = lay_out(tmp_path, two_replicas(), IDENTITIES)

    report = finished(run_dir)

    assert [o.slot for o in report.outputs] == [0, 1, 2, 3, 4, 5]
    for position, identity in enumerate(IDENTITIES):
        out = report.outputs[position]
        assert isinstance(out, FinishedOutput)
        assert bytes_of(run_dir, out) == png(*identity)
        assert out.scores == score_of(position)
    assert report.evaluator_kind == "pipeline"


def test_a_missing_slot_stays_explicit_between_verified_neighbors(tmp_path: Path) -> None:
    gone = output(1, "9", 0, status="missing", file=None)
    run_dir = lay_out(tmp_path, two_replicas(r1n9i0=gone), [i for i in IDENTITIES if i != (1, "9", 0)])

    report = finished(run_dir)

    assert report.outputs[3] == MissingOutput(slot=3)
    for position in (0, 1, 2, 4, 5):
        assert bytes_of(run_dir, report.outputs[position]) == png(*IDENTITIES[position])


@pytest.mark.parametrize("unsafe", ["outside", "absolute", "symlink", "gone", "directory"])
def test_one_unusable_file_leaves_that_output_without_an_image_and_every_other_output_unchanged(
    tmp_path: Path, unsafe: str
) -> None:
    victim = (0, "9", 1)
    outside = tmp_path / "outside.png"
    outside.write_bytes(b"\x89PNG\r\n\x1a\nnot-this-runs-evidence")
    file: str = {
        "outside": "../../../outside.png",
        "absolute": str(outside),
        "symlink": file_of(*victim),
        "gone": "outputs/replica-0/9-1/vanished.png",
        "directory": "outputs/replica-0/9-1",
    }[unsafe]
    run_dir = lay_out(
        tmp_path,
        two_replicas(r0n9i1=output(*victim, scores=score_of(1), file=file)),
        [i for i in IDENTITIES if i != victim or unsafe == "directory"],
    )
    if unsafe == "symlink":
        link = run_dir / "evaluations" / RUN_ID / file_of(*victim)
        link.parent.mkdir(parents=True, exist_ok=True)
        os.symlink(outside, link)

    report = finished(run_dir)

    isolated = report.outputs[1]
    assert isinstance(isolated, FinishedOutput)
    assert not isolated.image_path  # `image_path` becomes `Path | None`; the type is the implementation's to widen
    assert (isolated.slot, isolated.scores) == (1, score_of(1))
    for position in (0, 2, 3, 4, 5):
        assert bytes_of(run_dir, report.outputs[position]) == png(*IDENTITIES[position])


@pytest.mark.parametrize(
    "change",
    ["another run's identity", "another replica's identity"],
)
def test_an_output_whose_identity_does_not_belong_is_a_missing_slot_and_never_borrows_or_hides_a_neighbor(
    tmp_path: Path, change: str
) -> None:
    victim = (0, "9", 1)
    wrong = (
        output(*victim, scores=score_of(1), run_id="another-run")
        if change.startswith("another run")
        else output(1, "9", 1, scores=score_of(1), file=file_of(*victim))
    )
    run_dir = lay_out(tmp_path, two_replicas(r0n9i1=wrong), IDENTITIES)

    report = finished(run_dir)

    assert report.outputs[1] == MissingOutput(slot=1)
    for position in (0, 2, 3, 4, 5):
        assert bytes_of(run_dir, report.outputs[position]) == png(*IDENTITIES[position])


def test_one_identity_reported_twice_in_a_replica_is_ambiguous_so_both_are_missing_and_the_other_replica_is_untouched(
    tmp_path: Path,
) -> None:
    twice = manifest(
        [
            replica(0, [output(0, "9", 0), output(0, "9", 0), output(0, "12", 0)]),
            replica(1, [output(1, "9", 0), output(1, "9", 1), output(1, "12", 0)]),
        ]
    )
    run_dir = lay_out(tmp_path, twice, IDENTITIES)

    report = finished(run_dir)

    assert report.outputs[0:2] == (MissingOutput(slot=0), MissingOutput(slot=1))
    for position in (2, 3, 4, 5):
        assert bytes_of(run_dir, report.outputs[position]) == png(*IDENTITIES[position])


@pytest.mark.parametrize("kind", ["pipeline", "clip-aesthetic-9", "stub"])
def test_an_evaluator_label_alone_never_refuses_a_run_whose_artifacts_are_laid_out_and_verified(
    tmp_path: Path, kind: str
) -> None:
    body = manifest([replica(0, [output(0, "9", 0, scores=score_of(0))])], kind=kind)
    run_dir = lay_out(tmp_path, body, [(0, "9", 0)])

    report = finished(run_dir, expected=1)

    assert bytes_of(run_dir, report.outputs[0]) == png(0, "9", 0)
    assert report.evaluator_kind == kind


def test_an_unjudged_pipeline_run_keeps_every_image_as_a_failed_evaluation_with_no_aggregates(tmp_path: Path) -> None:
    missing = [{"kind": "analyst_not_configured", "target": None}]
    unjudged = manifest(
        [
            replica(0, [output(0, "9", 0, status="evaluator_failed_with_image", missing=missing)]),
            replica(1, [output(1, "9", 0, status="evaluator_failed_with_image", missing=missing)]),
        ],
        aggregates={},
        analyst_skipped={"reason": "analyst_not_configured", "variable": None},
        missing_evidence={"analyst_not_configured": 2},
    )
    run_dir = lay_out(tmp_path, unjudged, [(0, "9", 0), (1, "9", 0)])

    report = finished(run_dir, expected=2)

    assert report.aggregates == {}
    assert report.explanation is None
    kept = [(o.slot, o.image_path) for o in report.outputs if isinstance(o, EvaluationFailed)]
    assert [(slot, path.read_bytes() if path else None) for slot, path in kept] == [
        (0, png(0, "9", 0)),
        (1, png(1, "9", 0)),
    ]


@pytest.mark.parametrize(
    "change",
    ["another run", "unknown layout version", "repeated replica index", "fewer outputs than approved"],
)
def test_an_unsupported_enclosing_structure_is_refused_and_no_output_is_kept_while_gone_or_live(
    tmp_path: Path, change: str
) -> None:
    body = two_replicas()
    match change:
        case "another run":
            body["run_id"] = "another-run"
        case "unknown layout version":
            body["layout_version"] = 2
        case "repeated replica index":
            body["replicas"][1]["replica_index"] = 0
        case "fewer outputs than approved":
            body["replicas"][1]["outputs"].pop()
    run_dir = lay_out(tmp_path, body, IDENTITIES)

    assert read(run_dir, 6, alive=False) == Interrupted(explanation=Explanation.RESULT_UNRECOGNIZED)
    with pytest.raises(MalformedReport):
        read(run_dir, 6, alive=True)


def test_the_producers_free_text_never_reaches_a_report(tmp_path: Path) -> None:
    run_dir = lay_out(tmp_path, two_replicas(), IDENTITIES)

    assert DIAGNOSTIC not in repr(finished(run_dir))
