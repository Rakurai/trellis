"""Progress parsing, tested against stderr text written out by hand from the captured format."""

from trellis.clo import latest_progress, parse_progress_line

START = (
    '{"run_id":"run-20261208-174506","experiment_id":null,"phase":"start",'
    '"message":"Starting optimization: primary_metric=field_f1"}'
)
BASELINE = (
    '{"run_id":"run-20261208-174506","experiment_id":null,"phase":"baseline",'
    "\"message\":\"Baseline evaluation: metrics={'field_f1': 1.0}\"}"
)
WARNING = (
    "/opt/optimus/src/clo/role_runner.py:253: ExperimentalWarning: [SKILLS] Skill is "
    "experimental and may change or be removed in future versions without notice."
)
ERROR_OBJECT = '{"code":"transient_halt","message":"transient call failure","details":null}'


def test_progress_line_yields_phase_and_message() -> None:
    event = parse_progress_line(BASELINE)
    assert event is not None
    assert event.run_id == "run-20261208-174506"
    assert event.experiment_id is None
    assert event.phase == "baseline"
    assert event.message == "Baseline evaluation: metrics={'field_f1': 1.0}"


def test_lines_that_are_not_progress_events_are_ignored() -> None:
    assert parse_progress_line(WARNING) is None
    assert parse_progress_line('  skill = Skill(name=prefix, description="x", content="")') is None
    assert parse_progress_line(ERROR_OBJECT) is None
    assert parse_progress_line(START[:40]) is None
    assert parse_progress_line("") is None


def test_latest_progress_is_the_last_event_among_interleaved_noise() -> None:
    text = f"{START}\n{WARNING}\n{BASELINE}\nnot json\n"
    event = latest_progress(text)
    assert event is not None
    assert event.phase == "baseline"


def test_latest_progress_ignores_a_truncated_final_line() -> None:
    event = latest_progress(f"{START}\n{BASELINE[:50]}")
    assert event is not None
    assert event.phase == "start"


def test_latest_progress_is_none_without_events() -> None:
    assert latest_progress(WARNING + "\n") is None
    assert latest_progress("") is None
