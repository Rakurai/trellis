"""A working-file conflict is classified the same under any operator locale (slice #182, R5), against real Git.

Git translates its messages when it has message catalogs and the operator's locale names a language. The Git on a test
machine may have no catalogs, so a `git` ahead of it on `PATH` runs the real Git and then, as gettext would, rewrites
the three messages the conflict produces into German whenever the environment it was started with selects a locale
other than C (`LC_ALL`, then `LC_MESSAGES`, then `LANG`, as POSIX orders them). Everything else is the real Git. A
studio that leaves the operator's locale in Git's environment sees German and misclassifies the conflict as a write
failure; one that pins the messages it parses does not.
"""

import shutil
from pathlib import Path

import pytest

from baseline_support import WORKFLOW_BYTES, BaselineProject, SubstituteEngine, open_studio
from conftest import git
from main_support import (
    accept,
    capture,
    commit_on_main,
    error_of,
    finished_result,
    review_of,
    reviewed_token,
    revision_commits,
)

GERMAN = {
    "Untracked working tree file '([^']*)' would be overwritten by merge\\.": (
        "Unversionierte Datei im Arbeitsverzeichnis '\\1' würde durch Merge überschrieben."
    ),
    "Entry '([^']*)' would be overwritten by merge\\. Cannot merge\\.": (
        "Eintrag '\\1' würde durch Merge überschrieben. Merge nicht möglich."
    ),
    "Entry '([^']*)' not uptodate\\. Cannot merge\\.": "Eintrag '\\1' ist nicht aktuell. Merge nicht möglich.",
}
SED_ARGS = " ".join(f'-e "s/{english}/{german}/"' for english, german in GERMAN.items())
TRANSLATING_GIT = """#!/bin/sh
errors=$(mktemp)
"{real}" "$@" 2>"$errors"
status=$?
locale="${{LC_ALL:-${{LC_MESSAGES:-${{LANG:-C}}}}}}"
case "$locale" in
  C|POSIX|C.*) cat "$errors" >&2 ;;
  *) sed -E {sed} "$errors" >&2 ;;
esac
rm -f "$errors"
exit $status
"""


@pytest.fixture
def german_git(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The operator runs a German locale, and the Git the studio finds on `PATH` speaks it."""
    real = shutil.which("git")
    assert real is not None
    directory = tmp_path / "german-git"
    directory.mkdir()
    script = directory / "git"
    script.write_text(TRANSLATING_GIT.format(real=real, sed=SED_ARGS))
    script.chmod(0o755)
    monkeypatch.setenv("PATH", f"{directory}:{Path(real).parent}:/usr/bin:/bin")
    monkeypatch.setenv("LANG", "de_DE.UTF-8")
    monkeypatch.setenv("LANGUAGE", "de")
    monkeypatch.delenv("LC_ALL", raising=False)
    monkeypatch.delenv("LC_MESSAGES", raising=False)


@pytest.mark.parametrize("working_file", ["untracked", "modified", "staged"])
def test_a_working_file_conflict_reports_the_same_cause_whatever_language_the_operators_git_speaks(
    baseline: BaselineProject, engine: SubstituteEngine, german_git: None, working_file: str
) -> None:
    if working_file != "untracked":
        commit_on_main(baseline.path, "workflow.json", "a workflow the operator committed\n")
    with open_studio(baseline.path, engine) as studio:
        _, attempt_id = finished_result(studio, baseline, engine)
        token = reviewed_token(studio, attempt_id)
        (baseline.path / "workflow.json").write_text("the operator's own edit\n")
        if working_file == "staged":
            git(baseline.path, "add", "workflow.json")
        before = capture(baseline.path)

        response = accept(studio, attempt_id, token)

        assert response.status_code == 409
        kind, message = error_of(response)
        assert kind == "working_tree_conflict"
        assert "workflow.json" in message
        assert capture(baseline.path) == before
        assert review_of(studio, attempt_id).json()["offer"] == {"kind": "acceptable"}
        assert revision_commits(baseline.path) == []

        if working_file == "staged":
            git(baseline.path, "reset", "-q", "--", "workflow.json")
        if working_file == "untracked":
            (baseline.path / "workflow.json").unlink()
        else:
            git(baseline.path, "checkout", "--", "workflow.json")
        assert accept(studio, attempt_id, token).status_code == 200
    assert (baseline.path / "workflow.json").read_bytes() == WORKFLOW_BYTES
