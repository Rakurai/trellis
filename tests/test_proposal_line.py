"""A proposal line per ref: creating one at a commit, and telling a fork-only version from an Integration one."""

import asyncio
from pathlib import Path

import pytest

from baseline_support import BaselineProject
from conftest import git
from fork_support import INTEGRATION_REF, fork_ref, refs_of
from proposal_support import FakeNodeTypes
from trellis_studio.proposal import CommitUnusable, ProposalStore
from trellis_studio.references import ReferenceStore


def store(project: Path, ref: str) -> ProposalStore:
    return ProposalStore(
        project, ReferenceStore(project / ".git" / "trellis-studio" / "references"), FakeNodeTypes(), ref
    )


def test_a_line_created_at_a_commit_points_at_it_and_moves_no_other_ref(baseline: BaselineProject) -> None:
    version = baseline.commit()
    newer = baseline.commit()
    before = refs_of(baseline.path)
    line = store(baseline.path, fork_ref("fabc"))

    asyncio.run(line.create_line_at(version))

    after = refs_of(baseline.path)
    assert after.pop(fork_ref("fabc")) == version
    assert after == before
    assert git(baseline.path, "rev-parse", INTEGRATION_REF) == newer
    assert asyncio.run(line.newest()) == version
    assert [entry.id for entry in asyncio.run(line.versions())][0] == version


def test_a_line_left_by_an_interrupted_request_is_completed_at_the_commit(baseline: BaselineProject) -> None:
    version = baseline.commit()
    newer = baseline.commit()
    git(baseline.path, "update-ref", fork_ref("fabc"), newer)

    asyncio.run(store(baseline.path, fork_ref("fabc")).create_line_at(version))

    assert git(baseline.path, "rev-parse", fork_ref("fabc")) == version


@pytest.mark.parametrize("commit", ["0" * 40, "nonsense", "HEAD"])
def test_a_commit_that_cannot_be_read_is_refused_and_nothing_is_written(baseline: BaselineProject, commit: str) -> None:
    baseline.commit()
    before = refs_of(baseline.path)

    with pytest.raises(CommitUnusable):
        asyncio.run(store(baseline.path, fork_ref("fabc")).create_line_at(commit))

    assert refs_of(baseline.path) == before


def test_a_commit_with_no_run_config_is_refused(baseline: BaselineProject) -> None:
    baseline.commit()
    tree = git(baseline.path, "hash-object", "-t", "tree", "-w", "--stdin") if False else git(
        baseline.path, "rev-parse", "HEAD^{tree}"
    )
    identity = ("-c", "user.name=t", "-c", "user.email=t@example.com")
    bare = git(baseline.path, *identity, "commit-tree", tree, "-m", "no run config")
    before = refs_of(baseline.path)

    with pytest.raises(CommitUnusable):
        asyncio.run(store(baseline.path, fork_ref("fabc")).create_line_at(bare))

    assert refs_of(baseline.path) == before


def test_a_version_is_only_on_a_fork_line_when_no_integration_version_reaches_it(baseline: BaselineProject) -> None:
    version = baseline.commit()
    asyncio.run(store(baseline.path, fork_ref("fabc")).create_line_at(version))
    identity = ("-c", "user.name=t", "-c", "user.email=t@example.com")
    child = git(
        baseline.path,
        *identity,
        "commit-tree",
        git(baseline.path, "rev-parse", f"{version}^{{tree}}"),
        "-p",
        version,
        "-m",
        "On the fork",
    )
    git(baseline.path, "update-ref", fork_ref("fabc"), child, version)
    integration = store(baseline.path, INTEGRATION_REF)

    assert asyncio.run(integration.only_on_a_fork_line(child)) is True
    assert asyncio.run(integration.only_on_a_fork_line(version)) is False
    assert asyncio.run(integration.only_on_a_fork_line("0" * 40)) is False
    assert asyncio.run(integration.only_on_a_fork_line("nonsense")) is False
