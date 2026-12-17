"""Only a regular retained file inside the attempt is read for a download (slice #266, R2): a link, a directory or a
named pipe in a slot's place, or a link in place of the outputs directory, is refused and never followed or waited on,
while the slot's neighbour stays usable."""

import os
import shutil
from collections.abc import Callable
from pathlib import Path

import pytest

from attempt_support import ATTEMPT, check, error_kind
from baseline_support import BaselineProject, SubstituteEngine, allow_outputs, batch_config, open_studio
from download_support import attempt_directory, downloads, finish_attempt, retained_file
from qualification_support import at_least
from substitute_engine import synthetic_png


def replace_with_link(file: Path, target: Path) -> None:
    file.unlink()
    file.symlink_to(target)


def replace_with_pipe(file: Path, _: Path) -> None:
    file.unlink()
    os.mkfifo(file)


def replace_with_directory(file: Path, _: Path) -> None:
    file.unlink()
    file.mkdir()


@pytest.mark.parametrize("replace", [replace_with_link, replace_with_pipe, replace_with_directory])
def test_a_link_a_pipe_or_a_directory_in_a_slots_place_is_refused_and_its_neighbour_downloads(
    replace: Callable[[Path, Path], None],
    baseline: BaselineProject,
    engine: SubstituteEngine,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    allow_outputs(2, monkeypatch, engine)
    engine.report(outputs=[{"png": "clean"}, {"png": "clean"}])
    version = baseline.commit(batch_config(check("floor", "aesthetic", at_least(0.5)), seeds=(11, 22)))
    outside = tmp_path / "outside.png"
    outside.write_bytes(synthetic_png(1, 1, "clean"))
    with open_studio(baseline.path, engine) as studio:
        attempt_id = finish_attempt(studio, engine, version)
        replace(retained_file(baseline.path, attempt_id, "output-1"), outside)
        offered = downloads(studio, attempt_id)
        direct = studio.get(f"{ATTEMPT}/{attempt_id}/outputs/output-1/download")
        neighbour = studio.get(offered["output-2"]["url"])

    assert offered["output-1"] == {"kind": "unavailable"}
    assert (direct.status_code, error_kind(direct)) == (422, "output_not_downloadable")
    assert outside.read_bytes() not in direct.content
    assert neighbour.content == synthetic_png(11, 1, "clean")


def test_a_link_in_place_of_the_outputs_directory_reaches_nothing_outside_the_attempt(
    baseline: BaselineProject, engine: SubstituteEngine, tmp_path: Path
) -> None:
    engine.report(outputs=[{"png": "clean"}])
    version = baseline.commit()
    elsewhere = tmp_path / "elsewhere"
    with open_studio(baseline.path, engine) as studio:
        attempt_id = finish_attempt(studio, engine, version)
        outputs = attempt_directory(baseline.path, attempt_id) / "outputs"
        shutil.copytree(outputs, elsewhere)
        shutil.rmtree(outputs)
        outputs.symlink_to(elsewhere, target_is_directory=True)
        offered = downloads(studio, attempt_id)
        direct = studio.get(f"{ATTEMPT}/{attempt_id}/outputs/output-1/download")

    assert offered["output-1"] == {"kind": "unavailable"}
    assert (direct.status_code, error_kind(direct)) == (422, "output_not_downloadable")
