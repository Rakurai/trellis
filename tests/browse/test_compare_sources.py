"""Comparison of workflow sources: real-style edits, ambiguity, and safe reading (slice #252, task #253, R3 and R6).

Wire contract: `browse_compare_support`. The expected edits are stated from the inputs each commit was written with.
Safe reading is exercised on the source reader directly with offline bytes; nothing executes and nothing is written.
"""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from browse_compare_support import (
    START_INPUTS,
    SURFACE,
    TEMPLATE,
    compare_target,
    comparison_url,
    measured_baseline,
    record,
)
from browse_support import open_listed
from optimus_target_support import OLDER, PRIMARY_METRIC
from trellis_studio.workflow_sources import SourceMissing, SourceUnreadable, summarize_edits

DEEP = "[" * 40 + "]" * 40


def _template(inputs: dict[str, object]) -> str:
    graph = {
        "3": {"class_type": "KSampler", "inputs": inputs},
        "4": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": "model.safetensors"}},
    }
    return json.dumps(graph, indent=2) + "\n"


def test_a_modified_sampler_surface_an_added_template_input_and_a_removed_connection_are_each_reported(
    client: TestClient, tmp_path: Path
) -> None:
    target = compare_target(tmp_path / "target")
    measured_baseline(target, OLDER, {PRIMARY_METRIC: 0.4})
    wired = START_INPUTS | {"model": ["4", 0]}
    first = record(target, OLDER, 1, files={TEMPLATE: _template(wired)})
    second = record(
        target,
        OLDER,
        2,
        inputs={"steps": 30, "cfg": 7.0, "denoise": 1.0},
        files={TEMPLATE: _template(START_INPUTS | {"scheduler": "karras"})},
    )
    run = open_listed(client, target)[target.branch(OLDER)]

    body = client.get(comparison_url(run, second)).json()

    node = {"node": "3", "class_type": "KSampler"}
    assert body["base"]["commit"] == first
    assert body["edits"] == {
        "status": "available",
        "changes": [
            node | {"input": "model", "change": "removed", "before": ["4", 0], "after": None},
            node | {"input": "scheduler", "change": "added", "before": None, "after": "karras"},
            node | {"input": "steps", "change": "changed", "before": 20, "after": 30},
        ],
    }
    assert '-      "model": [' in body["diff"]["text"] and "+  steps: 30" in body["diff"]["text"]


def test_a_record_whose_identity_lines_disagree_leaves_the_parent_unresolved_instead_of_being_skipped(
    client: TestClient, tmp_path: Path
) -> None:
    target = compare_target(tmp_path / "target")
    measured_baseline(target, OLDER, {PRIMARY_METRIC: 0.4})
    record(target, OLDER, 1, inputs={"steps": 21, "cfg": 7.0, "denoise": 1.0})
    record(target, OLDER, 2, inputs={"steps": 24, "cfg": 7.0, "denoise": 1.0}, hypothesis="CLO-Outcome: revise")
    third = record(target, OLDER, 3, inputs={"steps": 26, "cfg": 7.0, "denoise": 1.0})
    run = open_listed(client, target)[target.branch(OLDER)]

    body = client.get(comparison_url(run, third)).json()

    assert body["base"] == {"status": "unavailable", "reason": "unresolved_parent"}
    assert body["edits"] == {"status": "unavailable", "reason": "base_missing"}


def _sources(template: str | bytes, surface: str | bytes | None = "'3':\n  steps: 20\n") -> dict[str, bytes | None]:
    def encoded(text: str | bytes | None) -> bytes | None:
        return text.encode() if isinstance(text, str) else text

    return {TEMPLATE: encoded(template), SURFACE: encoded(surface)}


GOOD_TEMPLATE = _template(START_INPUTS)


@pytest.mark.parametrize(
    "surface",
    [
        "'3':\n  steps: 20\n  steps: 21\n",
        "'3':\n  steps: 20\n'3':\n  cfg: 7\n",
        "'3': &a\n  steps: 20\n'4': *a\n",
        "'3':\n  steps: !!python/object/apply:os.system ['true']\n",
        "'3':\n  steps: !!str 20\n",
        "'3':\n  steps: .nan\n",
        "'3':\n  when: 2020-01-01\n",
        "- steps\n",
        "",
        "'3':\n  a: " + DEEP + "\n",
        "'3':\n  steps: 20\n---\n'4':\n  x: 1\n",
        "'3':\n  steps: " + "x" * 300_000 + "\n",
    ],
    ids=[
        "duplicate-input",
        "duplicate-node",
        "alias",
        "python-tag",
        "explicit-str-tag",
        "nan",
        "timestamp",
        "not-a-mapping",
        "empty",
        "too-deep",
        "two-documents",
        "too-large",
    ],
)
def test_a_surface_that_is_unsafe_or_unsupported_is_refused_not_interpreted(surface: str) -> None:
    with pytest.raises(SourceUnreadable):
        summarize_edits(_sources(GOOD_TEMPLATE, "'3':\n  steps: 20\n"), _sources(GOOD_TEMPLATE, surface))


@pytest.mark.parametrize(
    "template",
    [
        '{"3": {"class_type": "KSampler", "inputs": {}}, "3": {"class_type": "KSampler", "inputs": {}}}',
        '{"3": {"class_type": "KSampler", "inputs": {"cfg": NaN}}}',
        '{"3": {"class_type": "KSampler", "inputs": {"cfg": [' + DEEP + "]}}}",
        '{"3": {"class_type": 3, "inputs": {}}}',
        '{"3": {"class_type": "KSampler", "inputs": []}}',
        '{"3": ["KSampler"]}',
        "[" + " " * 300_000 + "]",
        '{"3": {"class_type": "KSampler", "inputs": {}}',
    ],
    ids=[
        "duplicate-node",
        "nan",
        "too-deep",
        "class-not-text",
        "inputs-not-object",
        "node-not-object",
        "too-large",
        "truncated",
    ],
)
def test_a_template_that_is_unsafe_or_unsupported_is_refused(template: str) -> None:
    with pytest.raises(SourceUnreadable):
        summarize_edits(_sources(GOOD_TEMPLATE), _sources(template))


def test_a_source_one_revision_lacks_is_missing_and_an_unreadable_one_outranks_it() -> None:
    with pytest.raises(SourceMissing):
        summarize_edits(_sources(GOOD_TEMPLATE), _sources(GOOD_TEMPLATE, None))
    with pytest.raises(SourceUnreadable):
        summarize_edits(_sources(GOOD_TEMPLATE), _sources("{not json", None))


def test_a_surface_deletion_and_a_template_edit_stand_even_when_the_other_source_still_states_the_input() -> None:
    base = _sources(_template(START_INPUTS), "'3':\n  steps: 20\n  cfg: 7.0\n")
    selected = _sources(_template(START_INPUTS | {"cfg": 9.0}), "'3':\n  steps: 20\n")

    changes = summarize_edits(base, selected)

    assert [(c.input, c.change, c.before, c.after) for c in changes] == [
        ("cfg", "changed", 7.0, 9.0),
        ("cfg", "removed", 7.0, None),
    ]
