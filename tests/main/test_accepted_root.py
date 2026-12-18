"""Accepting the first result publishes the runnable target it was rendered from at the project root, and the same
project reopens from Studio and from the shell. Real routes and real Git; the substitute engine and the stand-in for the
installed `clo` are the only substitutes. No real render. Wire and file contracts are in `main_support` and
`accepted_root_support`.

Requirements are those of Trellis #309: R3 (the root holds the selected runnable target beside revision 1, unrelated
operator files untouched, no second history) and R4 (recovery and an independent check after temporary execution
storage is gone). A seed of zero is used throughout because a falsy seed is the value a careless publisher drops.
"""

import hashlib
import json

import pytest

from accepted_root_support import (
    OUTPUT_ROOT,
    STUDIO_FILES,
    cli_checks,
    drop_temporary_storage,
    launch_manifest_from,
    run_clo,
    target_definition,
    tree_files,
)
from baseline_support import (
    PNG,
    SLOT,
    WORKFLOW_BYTES,
    BaselineProject,
    SubstituteEngine,
    complete_run_config,
    open_studio,
)
from conftest import git
from main_support import (
    EVIDENCE_RECORD,
    accept,
    attempt_image,
    blob,
    capture,
    commit_on_main,
    error_of,
    finished_result,
    reviewed_token,
    revision_commits,
)
from substitute_engine import fake_png

REVISION = "/api/project/main/revisions/1"
SEED_ZERO = complete_run_config(budget={"seeds": [0], "output_count": 1})
IMPORTED_SETTINGS: dict[str, object] = {"run_timeout_s": 90}


def test_accepting_publishes_the_launched_target_at_the_root_beside_revision_one(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    engine.imported_platform_config(IMPORTED_SETTINGS)
    with open_studio(baseline.path, engine) as studio:
        version, attempt_id = finished_result(studio, baseline, engine, SEED_ZERO)
        (launch,) = engine.invocations()
        launched = target_definition(launch.target)
        accept(studio, attempt_id, reviewed_token(studio, attempt_id)).raise_for_status()
    tip = git(baseline.path, "rev-parse", "refs/heads/main")

    # Exactly the definition the launch ran, the approved bytes and the records: no scaffolding, no engine output.
    assert tree_files(baseline.path, tip) == set(launched) | STUDIO_FILES
    for name, content in launched.items():
        if name != "clo/manifest.json":
            assert blob(baseline.path, tip, name) == content, name
            assert (baseline.path / name).read_bytes() == content, name
    assert blob(baseline.path, tip, "source.json") == blob(baseline.path, tip, "workflow.json") == WORKFLOW_BYTES
    assert blob(baseline.path, tip, "run-config.json") == blob(baseline.path, version, "run-config.json")
    assert git(baseline.path, "status", "--porcelain", "--untracked-files=all") == ""

    # The seed of zero, the bound reference's bytes and the imported settings are those of the approved launch.
    goal = json.loads(blob(baseline.path, tip, "goal.yaml"))
    assert [pin["value"] for pin in goal["pinned_inputs"]] == [0]
    (binding,) = json.loads(blob(baseline.path, tip, "bindings.yaml"))["bindings"]
    assert (binding["slot"], binding["purpose"]) == (SLOT, "structure")
    assert blob(baseline.path, tip, binding["image"]) == PNG
    manifest = json.loads(blob(baseline.path, tip, "clo/manifest.json"))
    assert manifest == launch_manifest_from(launched)
    assert manifest["platform_config"] == {**IMPORTED_SETTINGS, "seed_replicas": 1}
    assert OUTPUT_ROOT not in manifest["platform_config"]

    # Nothing names the attempt's temporary storage.
    for name in tree_files(baseline.path, tip):
        content = blob(baseline.path, tip, name)
        assert str(launch.target).encode() not in content, name
        assert str(launch.run_dir).encode() not in content, name


def test_the_accepted_root_passes_the_installed_cli_check_and_holds_no_second_history(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    empty = run_clo(baseline.path, "scaffold-check")
    assert empty.code == 1 and json.loads(empty.stdout)["valid"] is False
    with open_studio(baseline.path, engine) as studio:
        _, attempt_id = finished_result(studio, baseline, engine, SEED_ZERO)
        (launch,) = engine.invocations()
        accept(studio, attempt_id, reviewed_token(studio, attempt_id)).raise_for_status()
        studio.get(REVISION).raise_for_status()
    assert len(cli_checks(baseline.path)) == 1, "Studio ran the CLI check itself"
    drop_temporary_storage(baseline.path, attempt_id, launch)
    before = capture(baseline.path)

    checked = run_clo(baseline.path, "scaffold-check")
    runs = run_clo(baseline.path, "runs")

    assert (checked.code, json.loads(checked.stdout)) == (0, {"valid": True, "errors": []})
    assert (runs.code, json.loads(runs.stdout)) == (0, [])
    assert capture(baseline.path) == before
    assert git(baseline.path, "for-each-ref", "--format=%(refname)", "refs/heads") == "refs/heads/main"
    assert engine.launch_count() == 1


def test_after_temporary_storage_is_gone_and_studio_restarts_the_revision_manifest_and_image_remain(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    with open_studio(baseline.path, engine) as studio:
        _, attempt_id = finished_result(studio, baseline, engine, SEED_ZERO)
        (launch,) = engine.invocations()
        produced = (launch.evaluation_dir / "manifest.json").read_bytes()
        revision = accept(studio, attempt_id, reviewed_token(studio, attempt_id)).json()
    drop_temporary_storage(baseline.path, attempt_id, launch)
    tip = git(baseline.path, "rev-parse", "refs/heads/main")
    root = capture(baseline.path)

    with open_studio(baseline.path, engine) as reopened:
        assert reopened.get(REVISION).json() == revision
        assert accept(reopened, attempt_id, "an-old-token").json() == revision
        image = reopened.get(f"/api/project/attempts/{attempt_id}/outputs/output-1/image")
        assert image.status_code == 200 and image.content == fake_png(0)
        assert [slot["image"]["kind"] for slot in reopened.get(REVISION).json()["outputs"]] == ["available"]
    assert capture(baseline.path) == root

    # What an operator can check from the shell, without Studio and without a render.
    retained = baseline.path / ".git" / "trellis-studio" / "attempts" / attempt_id / "manifest.json"
    assert retained.read_bytes() == produced
    manifest = json.loads(retained.read_text())
    goal = json.loads(blob(baseline.path, tip, "goal.yaml"))
    assert manifest["run_id"] == attempt_id == revision["source"]["attempt_id"]
    pinned = {f"{pin['node_id']}.{pin['key']}": pin["value"] for pin in goal["pinned_inputs"]}
    assert manifest["replicas"][0]["seeds"] == pinned
    (output,) = manifest["replicas"][0]["outputs"]
    recorded = json.loads(blob(baseline.path, tip, EVIDENCE_RECORD))["outputs"][0]["image"]["sha256"]
    retained_image = attempt_image(baseline.path, attempt_id).read_bytes()
    assert output["sha256"] == recorded == hashlib.sha256(retained_image).hexdigest()
    assert engine.launch_count() == 1
    assert len(revision_commits(baseline.path)) == 1


def test_acceptance_keeps_the_operators_files_and_writes_the_target_beside_them(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    operator = {
        "AGENTS.md": "operator guidance\n",
        ".gitignore": "operator-scratch/\n",
        "notes.txt": "operator notes\n",
        "input/operator-note.txt": "an operator file in the folder the target also uses\n",
    }
    (baseline.path / "input").mkdir()
    for name, content in operator.items():
        commit_on_main(baseline.path, name, content)
    with open_studio(baseline.path, engine) as studio:
        _, attempt_id = finished_result(studio, baseline, engine, SEED_ZERO)
        (launch,) = engine.invocations()
        accept(studio, attempt_id, reviewed_token(studio, attempt_id)).raise_for_status()
    tip = git(baseline.path, "rev-parse", "refs/heads/main")

    for name, content in operator.items():
        assert blob(baseline.path, tip, name) == content.encode(), name
        assert (baseline.path / name).read_text() == content, name
    assert tree_files(baseline.path, tip) == set(operator) | set(target_definition(launch.target)) | STUDIO_FILES
    assert git(baseline.path, "status", "--porcelain", "--untracked-files=all") == ""


@pytest.mark.parametrize("name", ["template.json", "clo/manifest.json"])
def test_an_operator_file_the_target_would_overwrite_refuses_acceptance_by_name_and_a_retry_succeeds(
    baseline: BaselineProject, engine: SubstituteEngine, name: str
) -> None:
    with open_studio(baseline.path, engine) as studio:
        _, attempt_id = finished_result(studio, baseline, engine, SEED_ZERO)
        token = reviewed_token(studio, attempt_id)
        (baseline.path / name).parent.mkdir(exist_ok=True)
        (baseline.path / name).write_text("the operator's own file\n")
        before = capture(baseline.path)

        refused = accept(studio, attempt_id, token)

        assert refused.status_code == 409
        kind, message = error_of(refused)
        assert kind == "working_tree_conflict" and name in message
        assert capture(baseline.path) == before
        assert revision_commits(baseline.path) == []

        (baseline.path / name).unlink()
        retried = accept(studio, attempt_id, token)

        assert retried.status_code == 200 and retried.json()["number"] == 1
    assert git(baseline.path, "status", "--porcelain", "--untracked-files=all") == ""


@pytest.mark.parametrize("name", ["template.json", "clo/manifest.json"])
def test_an_operator_file_committed_on_main_at_a_target_path_is_never_silently_replaced(
    baseline: BaselineProject, engine: SubstituteEngine, name: str
) -> None:
    """Unlike a working file, a committed one leaves a clean tree, so only the published tree can show the overwrite."""
    content = "the operator's committed file\n"
    (baseline.path / name).parent.mkdir(exist_ok=True)
    commit_on_main(baseline.path, name, content)
    with open_studio(baseline.path, engine) as studio:
        _, attempt_id = finished_result(studio, baseline, engine, SEED_ZERO)
        token = reviewed_token(studio, attempt_id)
        before = capture(baseline.path)

        refused = accept(studio, attempt_id, token)

        assert refused.status_code == 409
        assert name in error_of(refused)[1]
        assert capture(baseline.path) == before
        assert revision_commits(baseline.path) == []
    tip = git(baseline.path, "rev-parse", "refs/heads/main")
    assert blob(baseline.path, tip, name) == content.encode()
    assert (baseline.path / name).read_text() == content
    assert git(baseline.path, "status", "--porcelain", "--untracked-files=all") == ""


def test_an_unaccepted_result_publishes_nothing_of_its_target(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    marker = git(baseline.path, "rev-parse", "refs/heads/main")
    with open_studio(baseline.path, engine) as studio:
        finished_result(studio, baseline, engine, SEED_ZERO)
        assert studio.get("/api/studio").json()["project"]["main"] == {"kind": "empty", "revision_count": 0}
    assert git(baseline.path, "rev-parse", "refs/heads/main") == marker
    assert tree_files(baseline.path, marker) == {"trellis-project.json"}
    assert sorted(path.name for path in baseline.path.iterdir() if path.name != ".git") == ["trellis-project.json"]


def test_accepting_after_the_attempts_temporary_storage_is_removed_publishes_the_same_target(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    with open_studio(baseline.path, engine) as studio:
        _, attempt_id = finished_result(studio, baseline, engine, SEED_ZERO)
        (launch,) = engine.invocations()
        launched = target_definition(launch.target)
        token = reviewed_token(studio, attempt_id)
    drop_temporary_storage(baseline.path, attempt_id, launch)

    with open_studio(baseline.path, engine) as reopened:
        assert reviewed_token(reopened, attempt_id) == token
        accept(reopened, attempt_id, token).raise_for_status()
    tip = git(baseline.path, "rev-parse", "refs/heads/main")

    assert tree_files(baseline.path, tip) == set(launched) | STUDIO_FILES
    for name, content in launched.items():
        if name != "clo/manifest.json":
            assert blob(baseline.path, tip, name) == content, name
    assert json.loads(blob(baseline.path, tip, "clo/manifest.json")) == launch_manifest_from(launched)
    assert run_clo(baseline.path, "scaffold-check").code == 0
    assert engine.launch_count() == 1
