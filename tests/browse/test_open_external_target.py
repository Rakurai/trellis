"""Opening an Optimus target made outside Studio (slice #234, S1.1, R1), through real routes and real Git."""

from pathlib import Path

from fastapi.testclient import TestClient

from browse_support import RUNS, error_kind, open_target
from conftest import git, make_project
from optimus_target_support import COMMIT_IDENTITY, OLDER, RUN_BRANCH_PREFIX, observable_state, two_runs


def test_an_optimus_target_without_a_studio_marker_opens_and_nothing_in_it_changes_not_even_under_git(
    client: TestClient, tmp_path: Path
) -> None:
    target = two_runs(tmp_path / "lighthouse")
    before = observable_state(target.path)

    response = open_target(client, target)

    assert response.status_code == 200, response.text
    assert response.json()["name"] == "lighthouse"
    assert response.json()["path"] == str(target.path.resolve())
    assert client.get("/api/studio").json()["project"]["path"] == str(target.path.resolve())
    assert not (target.path / "trellis-project.json").exists()
    assert observable_state(target.path) == before


def test_an_unrelated_repository_with_ordinary_branches_is_still_refused_and_unchanged(
    client: TestClient, tmp_path: Path
) -> None:
    ordinary = tmp_path / "ordinary"
    ordinary.mkdir()
    git(ordinary, "init", "-b", "main")
    (ordinary / "README.md").write_text("an ordinary repository\n")
    git(ordinary, "add", "README.md")
    git(ordinary, *COMMIT_IDENTITY, "commit", "-m", "First")
    git(ordinary, "checkout", "-b", "feature/something")
    git(ordinary, *COMMIT_IDENTITY, "commit", "--allow-empty", "-m", "Work")
    before = observable_state(ordinary)

    response = open_target(client, ordinary)

    assert response.status_code == 422
    assert error_kind(response) == "not_a_trellis_project"
    assert observable_state(ordinary) == before
    assert client.get("/api/studio").json()["project"] is None


def test_a_run_branch_with_only_its_start_commit_is_not_a_target(client: TestClient, tmp_path: Path) -> None:
    lookalike = tmp_path / "lookalike"
    lookalike.mkdir()
    git(lookalike, "init", "-b", "main")
    (lookalike / "README.md").write_text("an ordinary repository\n")
    git(lookalike, "add", "README.md")
    git(lookalike, *COMMIT_IDENTITY, "commit", "-m", "First")
    git(lookalike, "checkout", "-b", f"{RUN_BRANCH_PREFIX}{OLDER}")
    git(lookalike, *COMMIT_IDENTITY, "commit", "--allow-empty", "-m", f"clo: start run {OLDER}")
    before = observable_state(lookalike)

    response = open_target(client, lookalike)

    assert response.status_code == 422
    assert error_kind(response) == "not_a_trellis_project"
    assert observable_state(lookalike) == before


def test_the_refusal_names_what_an_acceptable_target_is(client: TestClient, tmp_path: Path) -> None:
    plain = tmp_path / "plain"
    plain.mkdir()
    (plain / "notes.txt").write_text("keep me\n")

    response = open_target(client, plain)

    assert response.status_code == 422
    assert "Optimus" in response.json()["error"]["message"]


def test_a_studio_project_opens_as_before_and_has_no_run_threads(client: TestClient, tmp_path: Path) -> None:
    project = make_project(tmp_path / "studio-project")

    response = open_target(client, project)

    assert response.status_code == 200
    assert response.json()["main"] == {"kind": "empty", "revision_count": 0}
    assert client.get(RUNS).json() == {"runs": []}
    assert (project / ".git" / "trellis-studio.lock").exists()
