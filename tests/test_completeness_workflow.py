"""Completeness conditions about the workflow: structure, installed node types and image input slots."""

import copy
from typing import Any

from run_config_support import (
    WORKFLOW_PATH,
    FakeSources,
    complete_config,
    judge,
    named,
    workflow_document,
)
from trellis_studio.completeness import ProblemCode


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


def test_an_image_input_slot_with_no_binding_is_named_by_its_title() -> None:
    config = complete_config()
    config.bindings = []

    assert named(judge(config)) == [(ProblemCode.SLOT_UNBOUND, "Structure")]


def test_a_binding_for_a_slot_the_workflow_does_not_have_is_named() -> None:
    config = complete_config()
    config.bindings[0].slot = "Elsewhere"

    assert named(judge(config)) == [
        (ProblemCode.BINDING_SLOT_UNKNOWN, "Elsewhere"),
        (ProblemCode.SLOT_UNBOUND, "Structure"),
    ]


def test_two_image_input_slots_with_one_name_are_ambiguous() -> None:
    document = workflow_document()
    _nodes(document).append(copy.deepcopy(_nodes(document)[0]) | {"id": 5, "outputs": []})

    result = judge(complete_config(), _sources(document))

    assert named(result) == [(ProblemCode.SLOT_NAME_AMBIGUOUS, "Structure")]

