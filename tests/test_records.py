"""Cards read from `clo history` and `clo show`, replayed by the fake `clo` from the contract fixtures."""

import json
from collections.abc import Callable
from pathlib import Path

import pytest

from clo_support import FakeClo
from conftest import git, make_project
from fake_agent import FakeAgent
from studio_server import Studio
from trellis_studio.errors import ErrorKind, StudioError
from trellis_studio.records import Records

StartServer = Callable[..., Studio]

SETUP = "0a1b2c3d4e5f60718293a4b5c6d7e8f901234567"
CHANGE = "5c7e9a1b3d5f70829a4c6e8f0b2d4f6a8c0e1b3d"
ADOPTION = "2b4d6f8a0c2e4a6c8e0b1d3f5a7c9e1b3d5f7a9c"
MAIN_CARDS = "/api/project/branches/main/records"


def started(start_server: StartServer, tmp_path: Path) -> tuple[Studio, Path]:
    project = make_project(tmp_path / "project")
    return start_server(project, FakeAgent()), project


def history_calls(fake_clo: FakeClo) -> list[list[str]]:
    """The arguments of each `clo history` call, in order."""
    return [[str(argument) for argument in call["argv"]] for call in fake_clo.calls(command="history")]  # type: ignore[attr-defined]


def change_record(fake_clo: FakeClo, **replaced: object) -> None:
    """Optimus's change record for `CHANGE` with some keys replaced, as `clo show` would return it."""
    record = json.loads((Path(__file__).parent / "fixtures/caller/record-change.json").read_text())
    for key, value in replaced.items():
        if value is None:
            del record[key]
        else:
            record[key] = value
    fake_clo.script(show={CHANGE: {"record": record}})


def test_a_branch_lists_the_cards_clo_history_returns_and_a_commit_clo_did_not_write_is_not_one(
    start_server: StartServer, tmp_path: Path, fake_clo: FakeClo
) -> None:
    studio, project = started(start_server, tmp_path)
    (project / "notes.txt").write_text("by hand")
    git(project, "add", "notes.txt")
    git(project, "-c", "user.name=t", "-c", "user.email=t@e", "commit", "-m", "Add notes\n\nCLO-Outcome: measured")

    page = studio.http.get(MAIN_CARDS).json()

    assert [(card["kind"], card["commit"]) for card in page["cards"]] == [
        ("project_setup", SETUP),
        ("change", CHANGE),
        ("adoption", ADOPTION),
    ]
    setup, change, adoption = page["cards"]
    assert (setup["project_name"], setup["platform"]) == ("lighthouse-images", "example-image")
    assert change["request"].startswith("Match the second-stage latent size to the first stage")
    assert (adoption["optimization_id"], adoption["state"]) == ("opt-4", "applied")
    assert page["next_before"] is None
    asked = history_calls(fake_clo)
    assert len(asked) == 1 and "main" in asked[0]


def test_pages_come_newest_first_and_page_back_by_next_before_without_a_card_twice(
    start_server: StartServer, tmp_path: Path, fake_clo: FakeClo
) -> None:
    studio, _ = started(start_server, tmp_path)

    newest = studio.http.get(MAIN_CARDS, params={"limit": 2}).json()
    older = studio.http.get(MAIN_CARDS, params={"limit": 2, "before": newest["next_before"]}).json()

    assert [card["commit"] for card in newest["cards"]] == [CHANGE, ADOPTION]
    assert newest["next_before"] == CHANGE
    assert [card["commit"] for card in older["cards"]] == [SETUP]
    assert older["next_before"] is None
    asked = history_calls(fake_clo)
    assert "--before" not in asked[0]
    assert asked[1][asked[1].index("--before") + 1] == CHANGE


def test_a_card_that_cannot_be_read_says_so_and_the_other_cards_still_show(
    start_server: StartServer, tmp_path: Path, fake_clo: FakeClo
) -> None:
    studio, _ = started(start_server, tmp_path)
    cards = json.loads((Path(__file__).parent / "fixtures/caller/history-cards.json").read_text())
    del cards["cards"][1]["time"]
    fake_clo.script(history=cards)

    page = studio.http.get(MAIN_CARDS).json()

    assert [(card["commit"], card["status"]) for card in page["cards"]] == [
        (SETUP, "card"),
        (CHANGE, "unreadable"),
        (ADOPTION, "card"),
    ]
    assert "time" in page["cards"][1]["message"]


def test_opening_a_change_card_shows_what_the_record_view_holds(start_server: StartServer, tmp_path: Path) -> None:
    studio, _ = started(start_server, tmp_path)

    detail = studio.http.get(f"/api/project/records/{CHANGE}").json()

    assert detail["request"]["instruction"].startswith("Match the second-stage latent size")
    assert detail["request"]["context"] == "The reference image shows the intended lighthouse composition."
    assert detail["hypothesis"] is None
    assert detail["intervention"] == "Set the second-stage latent size to 1024x1024 and wire in the reference image."
    assert detail["diff"]["patch"] == "-seed 1\n+seed 2\n"
    questions = [question["question_id"] for question in detail["rubric"]["questions"]]
    assert questions[:2] == ["q-duration", "q-warning-count"]
    assert [output["output_id"] for output in detail["outputs"]] == ["output-1", "output-2"]
    assert detail["summaries"][1] == {
        "summary_id": "s-lighthouse-fraction",
        "value": 0,
        "total": 2,
        "available": 1,
        "missing": 1,
    }
    assert detail["lesson"].startswith("The first attempt failed on mismatched latent sizes.")
    assert detail["measurement_status"] == "measured"


def test_an_answer_of_false_empty_or_unavailable_stays_what_optimus_recorded(
    start_server: StartServer, tmp_path: Path
) -> None:
    studio, _ = started(start_server, tmp_path)

    observations = studio.http.get(f"/api/project/records/{CHANGE}").json()["observations"]

    answers = {(o["question_id"], o["subject"].get("output_id")): o for o in observations}
    false = answers["q-subject-present", "output-1"]
    assert (false["availability"], false["value"]) == ("available", False)
    missing = answers["q-subject-present", "output-2"]
    assert missing["availability"] == "unavailable"
    assert missing["value"] is None
    assert missing["reason"] == "The analyst endpoint returned no answer for this image."
    empty = answers["q-caption", "output-2"]
    assert (empty["availability"], empty["value"]) == ("available", "")
    zero = answers["q-warning-count", None]
    assert (zero["availability"], zero["value"]) == ("available", 0)


def test_an_unscored_card_is_shown_as_recorded_with_its_reason_and_no_number(
    start_server: StartServer, tmp_path: Path, fake_clo: FakeClo
) -> None:
    studio, _ = started(start_server, tmp_path)
    change_record(
        fake_clo,
        measurement_status="unscored",
        summaries=[],
        lesson=None,
        lesson_absent_reason="No requested measurement succeeded.",
    )

    detail = studio.http.get(f"/api/project/records/{CHANGE}").json()

    assert detail["measurement_status"] == "unscored"
    assert detail["summaries"] == []
    assert detail["lesson"] is None
    assert detail["lesson_absent_reason"] == "No requested measurement succeeded."
    assert not {"score", "rank", "verdict", "best"} & detail.keys()


def test_a_record_optimus_refuses_is_reported_in_its_own_words(start_server: StartServer, tmp_path: Path) -> None:
    studio, _ = started(start_server, tmp_path)
    elsewhere = "9" * 40

    refused = studio.http.get(f"/api/project/records/{elsewhere}")

    assert refused.status_code == 422
    error = refused.json()["error"]
    assert (error["kind"], error["message"]) == ("record_refused", f"{elsewhere} is not a commit Optimus wrote.")
    assert (error["optimus"]["code"], error["optimus"]["category"]) == ("NOT_A_RECORD", "refusal")


class StubOptimus:
    """An `Optimus` whose read commands return a fixed document, whatever its shape."""

    def __init__(self, document: object) -> None:
        self.document = document

    def history(self, project: Path, branch: str, limit: int, before: str | None) -> object:
        return self.document

    def show(self, project: Path, ref: str, view: str) -> object:
        return self.document


def test_a_history_document_without_a_list_of_cards_is_refused_not_shown_as_an_empty_branch(tmp_path: Path) -> None:
    for document in ({"next_before": None}, {"cards": None}, ["not", "an", "object"]):
        with pytest.raises(StudioError) as refused:
            Records(StubOptimus(document), tmp_path).page("main", None, 10)  # type: ignore[arg-type]
        assert refused.value.kind == ErrorKind.RECORD_REFUSED


def test_a_show_document_that_is_not_an_object_is_refused_not_a_server_error(tmp_path: Path) -> None:
    with pytest.raises(StudioError) as refused:
        Records(StubOptimus(["not", "an", "object"]), tmp_path).detail(CHANGE)  # type: ignore[arg-type]
    assert refused.value.kind == ErrorKind.RECORD_REFUSED
