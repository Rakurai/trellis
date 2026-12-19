"""Cards read from real Git history that the fake `clo` wrote: which commits are cards, and what each shows."""

from pathlib import Path

import pytest

from clo_support import FakeClo, optimize, start_project
from conftest import git
from fake_clo import PNG
from trellis_studio.cards import Cards
from trellis_studio.errors import StudioError


@pytest.fixture
def project(tmp_path: Path) -> Path:
    return start_project(tmp_path / "project")


def test_only_commits_whose_trailers_name_an_outcome_are_cards(project: Path) -> None:
    (project / "notes.txt").write_text("by hand")
    git(project, "add", "notes.txt")
    git(project, "-c", "user.name=t", "-c", "user.email=t@e", "commit", "-m", "Add notes\n\nCLO-Run: not-a-card")
    optimize(project, "main", "--instruction", "Make it red")

    page = Cards(project).page("main", None, 20)

    assert [card.title for card in page.cards] == ["Make it red"]
    assert page.cards[0].parent == git(project, "rev-parse", "HEAD~1")


def test_an_abandoned_try_is_a_card_with_its_reason_and_stage_and_no_images(project: Path, fake_clo: FakeClo) -> None:
    fake_clo.script(optimize=[{"do": "abandon", "reason": "repairs_exhausted", "stage": "render"}])
    optimize(project, "main", "--experiment")

    card = Cards(project).page("main", None, 20).cards[0]

    assert card.outcome == "abandoned" and not card.eligible
    assert card.abandoned is not None
    assert (card.abandoned.reason, card.abandoned.stage) == ("repairs_exhausted", "render")
    assert card.outputs == [] and card.images_unavailable is None


def test_a_measured_card_shows_its_metrics_checks_and_the_image_its_trailer_names(project: Path) -> None:
    optimize(project, "main", "--instruction", "Make it red")
    cards = Cards(project)

    card = cards.page("main", None, 20).cards[0]

    assert card.metrics == {"weighted_blend": 0.5} and card.eligible
    assert [(o.scores, [c.name for c in o.checks]) for o in card.outputs] == [({"weighted_blend": 0.5}, ["subject"])]
    assert card.outputs[0].image.status == "available"
    assert cards.image(card.sha, 0) == PNG


def test_a_failed_constraint_makes_a_card_ineligible(project: Path, fake_clo: FakeClo) -> None:
    fake_clo.script(optimize=[{"do": "commit", "constraints": {"safety": "failed", "style": "passed"}}])
    optimize(project, "main", "--experiment")

    card = Cards(project).page("main", None, 20).cards[0]

    assert (card.eligible, card.constraints) == (False, {"safety": "failed", "style": "passed"})


@pytest.mark.parametrize("damage", ["changed", "removed"])
def test_an_image_that_does_not_match_its_record_is_unavailable_with_the_reason_and_the_card_still_reads(
    project: Path, damage: str
) -> None:
    optimize(project, "main", "--instruction", "Make it red")
    image = next((project / "clo/output").rglob("image.png"))
    image.write_bytes(b"other") if damage == "changed" else image.unlink()
    cards = Cards(project)

    card = cards.page("main", None, 20).cards[0]

    assert card.title == "Make it red"
    unavailable = card.outputs[0].image
    assert unavailable.status == "unavailable" and unavailable.reason == (
        "identity_mismatch" if damage == "changed" else "missing_file"
    )
    with pytest.raises(StudioError):
        cards.image(card.sha, 0)


def test_a_card_whose_render_directory_is_gone_reads_with_the_reason_images_are_unavailable(
    project: Path, fake_clo: FakeClo
) -> None:
    fake_clo.script(optimize=[{"do": "commit", "no_image": True}])
    optimize(project, "main", "--experiment")

    card = Cards(project).page("main", None, 20).cards[0]

    assert card.images_unavailable is not None and card.images_unavailable.reason == "not_recorded"


def test_a_page_ends_at_the_newest_card_and_older_ones_follow_a_before_cursor(project: Path) -> None:
    for number in range(3):
        optimize(project, "main", "--instruction", f"Change {number}")
    cards = Cards(project)

    newest = cards.page("main", None, 2)
    older = cards.page("main", newest.cards[0].sha, 2)

    assert ([c.title for c in newest.cards], newest.has_older) == (["Change 1", "Change 2"], True)
    assert ([c.title for c in older.cards], older.has_older) == (["Change 0"], False)


def test_a_card_detail_carries_its_diff_and_the_goal_it_was_judged_on(project: Path, tmp_path: Path) -> None:
    goal = tmp_path / "goal.yaml"
    goal.write_text("axes: []\n")
    optimize(project, "main", "--instruction", "Add a goal", "--file", f"goal.yaml={goal}")
    cards = Cards(project)

    detail = cards.detail(cards.page("main", None, 20).cards[0].sha)

    assert "+axes: []" in detail.diff and not detail.diff_truncated and detail.goal_yaml == "axes: []\n"


@pytest.mark.parametrize("sha", ["--output=/tmp/x", "main", "0" * 40])
def test_a_card_lookup_refuses_anything_that_is_not_the_sha_of_a_card(project: Path, sha: str) -> None:
    with pytest.raises(StudioError):
        Cards(project).one(sha)
