"""The committed example run config matches `docs/model.md` and is judged complete by the rule."""

import json
from collections.abc import Callable, Collection
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

import trellis_studio
from run_config_support import judge, named
from trellis_studio.completeness import (
    NodeTypeAvailability,
    NodeTypesInstalled,
    ProblemCode,
    WorkflowFound,
    WorkflowNotFound,
    WorkflowRead,
)
from trellis_studio.run_config import CheckKind, CheckScope, Direction, RunConfig, ScoreThreshold

EXAMPLE = Path(trellis_studio.__file__).parent / "examples" / "baseline"
INSTALLED = frozenset(
    {"CheckpointLoaderSimple", "CLIPTextEncode", "LoadImage", "VAEEncode", "KSampler", "VAEDecode", "SaveImage"}
)


@dataclass
class ExampleSources:
    """The example directory stands in for the project repository root."""

    references: Collection[str]
    overrides: dict[str, object] = field(default_factory=dict)

    async def read_workflow(self, path: str) -> WorkflowRead:
        if path in self.overrides:
            return WorkflowFound(self.overrides[path])
        file = EXAMPLE / path
        return WorkflowFound(json.loads(file.read_text())) if file.is_file() else WorkflowNotFound()

    async def installed_node_types(self) -> NodeTypeAvailability:
        return NodeTypesInstalled(INSTALLED)

    async def reference_ids(self) -> Collection[str]:
        return self.references


def _example() -> RunConfig:
    return RunConfig.model_validate_json((EXAMPLE / "run-config.json").read_text())


def _sources(config: RunConfig) -> ExampleSources:
    return ExampleSources([b.reference_id for b in config.bindings])


def _document(config: RunConfig) -> dict[str, Any]:
    document: dict[str, Any] = json.loads((EXAMPLE / config.workflow.path).read_text())
    return document


def test_the_committed_example_is_judged_complete() -> None:
    config = _example()

    result = judge(config, _sources(config))

    assert result.problems == []
    assert result.complete


def test_the_example_covers_what_the_contract_names() -> None:
    config = _example()
    document = _document(config)
    checks = config.evaluation.checks

    assert isinstance(document["nodes"], list)
    assert isinstance(document["links"], list)
    assert config.bindings
    assert {check.kind for check in checks} == {CheckKind.REQUIRED, CheckKind.OPTIONAL_TARGET}
    assert {check.scope for check in checks} == {CheckScope.PER_OUTPUT, CheckScope.AGGREGATE}
    assert {t.direction for c in checks if isinstance(t := c.threshold, ScoreThreshold)} == {
        Direction.AT_LEAST,
        Direction.AT_MOST,
    }
    assert config.budget.seeds
    assert config.budget.output_count is not None


def _without_bindings(config: RunConfig, _: dict[str, Any]) -> None:
    config.bindings = []


def _without_seeds(config: RunConfig, _: dict[str, Any]) -> None:
    config.budget.seeds = []


def _without_required_checks(config: RunConfig, _: dict[str, Any]) -> None:
    config.evaluation.checks = [c for c in config.evaluation.checks if c.kind != CheckKind.REQUIRED]


def _without_per_output_checks(config: RunConfig, _: dict[str, Any]) -> None:
    config.evaluation.checks = [c for c in config.evaluation.checks if c.scope != CheckScope.PER_OUTPUT]


def _with_a_link_to_a_missing_node(_: RunConfig, document: dict[str, Any]) -> None:
    document["links"][0][3] = 999


@pytest.mark.parametrize(
    ("remove", "expected"),
    [
        (_without_bindings, ProblemCode.SLOT_UNBOUND),
        (_without_seeds, ProblemCode.SEEDS_MISSING),
        (_without_required_checks, ProblemCode.NO_REQUIRED_CHECK),
        (_without_per_output_checks, ProblemCode.OUTPUT_UNSCORED),
        (_with_a_link_to_a_missing_node, ProblemCode.LINK_UNRESOLVED),
    ],
)
def test_each_missing_piece_is_named_when_removed_from_the_example(
    remove: Callable[[RunConfig, dict[str, Any]], None], expected: ProblemCode
) -> None:
    config = _example()
    document = _document(config)
    remove(config, document)
    sources = _sources(config)
    sources.overrides[config.workflow.path] = document

    result = judge(config, sources)

    assert expected in {code for code, _ in named(result)}
    assert not result.complete
