"""An output's image is attributed to it only by its own file and digest, and a scored output with no image is
retained with its scores and identity (slice #239 task 240, S2.2, R4). Offline, on disposable run directories."""

import hashlib
from pathlib import Path

from attempt_store_support import create
from standalone_support import RUN_ID, file_of, lay_out, manifest, output, png, read, replica
from trellis_studio.attempt_store import AttemptStore, OutputToRetain, RetainedIdentity
from trellis_studio.engine_adapter import Finished, FinishedOutput, OutputIdentity


def finished(run_dir: Path) -> Finished:
    report = read(run_dir, 2)
    assert isinstance(report, Finished), report
    return report


def test_content_that_is_not_the_digested_file_leaves_that_output_without_an_image_and_its_neighbor_unchanged(
    tmp_path: Path,
) -> None:
    body = manifest([replica(0, [output(0, "9", 0, scores={"a": 0.1}), output(0, "9", 1, scores={"a": 0.2})])])
    run_dir = lay_out(tmp_path, body, [(0, "9", 0), (0, "9", 1)])
    (run_dir / "evaluations" / RUN_ID / file_of(0, "9", 1)).write_bytes(b"\x89PNG\r\n\x1a\nswapped-in-content")

    first, second = finished(run_dir).outputs

    assert isinstance(first, FinishedOutput) and first.image_path is not None
    assert first.image_path.read_bytes() == png(0, "9", 0)
    assert isinstance(second, FinishedOutput)
    assert (second.image_path, second.scores) == (None, {"a": 0.2})


def test_one_file_claimed_by_two_outputs_belongs_to_neither(tmp_path: Path) -> None:
    claimed = file_of(0, "9", 0)
    borrowed = output(0, "9", 1, scores={"a": 0.2}, file=claimed)
    borrowed["sha256"] = hashlib.sha256(png(0, "9", 0)).hexdigest()  # the digest agrees: only ownership is in doubt
    body = manifest([replica(0, [output(0, "9", 0, scores={"a": 0.1}), borrowed])])
    run_dir = lay_out(tmp_path, body, [(0, "9", 0)])

    outputs = finished(run_dir).outputs

    assert [(o.slot, o.image_path) for o in outputs if isinstance(o, FinishedOutput)] == [(0, None), (1, None)]


def test_a_scored_output_with_no_image_is_retained_with_its_scores_identity_and_an_unavailable_image(
    tmp_path: Path,
) -> None:
    store = AttemptStore(tmp_path / "git")
    attempt, _ = create(store, "v1")
    identity = RetainedIdentity(run_id=RUN_ID, replica_index=1, node_id="9", output_index=1)

    done = store.retain(attempt.attempt_id, "e1", [OutputToRetain("output-1", 1, {"a": 0.2}, None, None, identity)])

    assert done.result is not None
    kept = done.result.outputs[0]
    assert (kept.scores, kept.identity) == ({"a": 0.2}, identity)
    assert store.read_image(attempt.attempt_id, "output-1") is None


def test_the_adapter_names_the_producer_identity_of_each_output_it_reports(tmp_path: Path) -> None:
    body = manifest([replica(3, [output(3, "12", 4, scores={"a": 0.1})])])
    run_dir = lay_out(tmp_path, body, [(3, "12", 4)])

    (only,) = read(run_dir, 1).outputs  # type: ignore[union-attr]

    assert isinstance(only, FinishedOutput)
    assert only.identity == OutputIdentity(RUN_ID, 3, "12", 4)
