"""Completeness conditions about the workflow: structure, installed node types and image input slots."""

import copy
from typing import Any

import pytest

from run_config_support import (
    INSTALLED,
    REFERENCE_ID,
    WORKFLOW_PATH,
    FakeSources,
    complete_config,
    judge,
    named,
    workflow_document,
)
from trellis_studio.completeness import NodeTypesInstalled, NodeTypesUnavailable, ProblemCode
from trellis_studio.run_config import ReferenceBinding


def _nodes(document: dict[str, object]) -> list[dict[str, Any]]:
    nodes = document["nodes"]
    assert isinstance(nodes, list)
    return nodes


def _sources(document: dict[str, object]) -> FakeSources:
    return FakeSources(workflows={WORKFLOW_PATH: document})


def test_a_link_whose_node_does_not_exist_is_named() -> None:
    document = workflow_document()
    _nodes(document)[1]["id"] = 9

    result = judge(complete_config(), _sources(document))

    assert (ProblemCode.LINK_UNRESOLVED, "link 1") in named(result)
    assert not result.complete


def test_a_node_input_that_points_at_a_link_that_does_not_exist_is_named() -> None:
    document = workflow_document()
    _nodes(document)[1]["inputs"][0]["link"] = 7

    result = judge(complete_config(), _sources(document))

    assert named(result) == [(ProblemCode.LINK_UNRESOLVED, "node 8 input images")]


def test_a_node_type_that_is_not_installed_is_named_once() -> None:
    document = workflow_document()
    _nodes(document).append(copy.deepcopy(_nodes(document)[0]) | {"id": 5, "title": "Other"})
    _nodes(document).append(copy.deepcopy(_nodes(document)[0]) | {"id": 6, "title": "Another"})
    sources = FakeSources(workflows={WORKFLOW_PATH: document}, node_types=NodeTypesInstalled(INSTALLED - {"LoadImage"}))
    config = complete_config()
    config.bindings += [
        ReferenceBinding(reference_id=REFERENCE_ID, purpose="palette", slot="Other"),
        ReferenceBinding(reference_id=REFERENCE_ID, purpose="pose", slot="Another"),
    ]

    result = judge(config, sources)

    assert named(result) == [(ProblemCode.NODE_TYPE_NOT_INSTALLED, "LoadImage")]


def test_node_types_the_provider_could_not_report_are_unavailable_and_never_all_missing() -> None:
    result = judge(complete_config(), FakeSources(node_types=NodeTypesUnavailable()))

    assert named(result) == [(ProblemCode.NODE_TYPES_UNAVAILABLE, "node types")]
    assert not result.complete


def test_unavailable_node_types_are_explained_as_having_no_configured_source_and_not_as_a_fault() -> None:
    result = judge(complete_config(), FakeSources(node_types=NodeTypesUnavailable()))

    assert [problem.message for problem in result.problems] == [
        "No source of installed node types is configured, so this version cannot be checked against them."
    ]


def test_a_provider_that_says_why_it_cannot_report_has_that_reason_shown_in_place_of_the_no_source_wording() -> None:
    reason = "ComfyUI at http://comfy.test:8188 could not be reached to check the workflow."

    result = judge(complete_config(), FakeSources(node_types=NodeTypesUnavailable(reason=reason)))

    assert named(result) == [(ProblemCode.NODE_TYPES_UNAVAILABLE, "node types")]
    assert [problem.message for problem in result.problems] == [reason]


def test_a_workflow_with_no_output_node_is_named() -> None:
    document = workflow_document()
    document["nodes"] = _nodes(document)[:1]
    document["links"] = []
    _nodes(document)[0]["outputs"][0]["links"] = []

    result = judge(complete_config(), _sources(document))

    assert named(result) == [(ProblemCode.NO_OUTPUT_NODE, "workflow")]


def test_a_missing_workflow_file_is_the_only_workflow_problem_and_slot_checks_are_not_guessed() -> None:
    result = judge(complete_config(), FakeSources(workflows={}))

    assert named(result) == [(ProblemCode.WORKFLOW_UNREADABLE, WORKFLOW_PATH)]


@pytest.mark.parametrize("document", [[], "nodes", {"nodes": 1, "links": []}, {"nodes": []}])
def test_a_document_that_is_not_a_ui_format_workflow_is_unreadable(document: object) -> None:
    result = judge(complete_config(), FakeSources(workflows={WORKFLOW_PATH: document}))

    assert named(result) == [(ProblemCode.WORKFLOW_UNREADABLE, WORKFLOW_PATH)]


def test_an_image_input_slot_with_no_binding_is_named_by_its_title() -> None:
    config = complete_config()
    config.bindings = []

    assert named(judge(config)) == [(ProblemCode.SLOT_UNBOUND, "Structure")]


def test_an_untitled_image_input_slot_is_named_by_its_type_and_id() -> None:
    document = workflow_document()
    del _nodes(document)[0]["title"]
    config = complete_config()

    result = judge(config, _sources(document))

    assert named(result) == [
        (ProblemCode.BINDING_SLOT_UNKNOWN, "Structure"),
        (ProblemCode.SLOT_UNBOUND, "LoadImage 4"),
    ]


def test_a_binding_for_a_slot_the_workflow_does_not_have_is_named() -> None:
    config = complete_config()
    config.bindings[0].slot = "Elsewhere"

    assert named(judge(config)) == [
        (ProblemCode.BINDING_SLOT_UNKNOWN, "Elsewhere"),
        (ProblemCode.SLOT_UNBOUND, "Structure"),
    ]


def test_a_binding_to_a_reference_that_does_not_exist_is_named() -> None:
    result = judge(complete_config(), FakeSources(references=()))

    assert named(result) == [(ProblemCode.REFERENCE_MISSING, REFERENCE_ID)]


def test_two_image_input_slots_with_one_name_are_ambiguous() -> None:
    document = workflow_document()
    _nodes(document).append(copy.deepcopy(_nodes(document)[0]) | {"id": 5, "outputs": []})

    result = judge(complete_config(), _sources(document))

    assert named(result) == [(ProblemCode.SLOT_NAME_AMBIGUOUS, "Structure")]


def test_a_workflow_with_no_image_input_needs_no_binding() -> None:
    document = workflow_document()
    document["nodes"] = _nodes(document)[1:]
    document["links"] = []
    _nodes(document)[0]["inputs"][0]["link"] = None
    config = complete_config()
    config.bindings = []

    assert named(judge(config, _sources(document))) == []
