"""The agent reads a project's stored workflow exactly, through the SDK's own tool boundary and the studio's real
project store. Synthetic workflows only; no engine runs, no model is called.
"""

import json
from typing import Any

import pytest

from baseline_support import REFERENCE, SLOT, BaselineProject, SubstituteEngine, complete_run_config, open_studio
from content_support import (
    LOAD_FILE,
    PROMPT,
    SAVE_PREFIX,
    appears_in,
    conversing,
    described,
    image_blocks,
    original_text,
)
from fake_agent import FakeAgent
from fork_support import refs_of
from main_support import plumb_revision

PAGE_CEILING = 1_000_000
"""The most characters one page may hold. A page is a bounded answer; the next page is one call away."""


def ask(reply: Any, version_id: str | None = None, offset: int | None = None) -> Any:
    return reply.call("read_workflow_text", {"version_id": version_id, "offset": offset})


def test_the_stored_text_comes_back_exactly_with_its_formatting_prompts_and_unicode(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    original = original_text()
    version = baseline.commit(workflow=original.encode())
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        reply = conversing(studio, agent)

        crossed = reply.call_through_sdk("read_workflow_text", {"version_id": None, "offset": None})

    assert crossed.is_error is False and image_blocks(crossed) == []
    page = described(crossed)
    assert page == {
        "kind": "workflow_text",
        "version_id": version,
        "text": original,
        "offset": 0,
        "next_offset": None,
        "total_characters": len(original),
    }
    stored_prompt = json.dumps(PROMPT, ensure_ascii=False)[1:-1]  # JSON stores the prompt's newline escaped
    assert "\r\n" in page["text"] and stored_prompt in page["text"] and '"widgets_values" : [' in page["text"]


def test_a_named_version_reads_its_own_text_and_the_newest_is_the_default(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    earlier, later = original_text("first prompt"), original_text("second prompt")
    first = baseline.commit(workflow=earlier.encode())
    second = baseline.commit(workflow=later.encode())
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        reply = conversing(studio, agent)

        default, named = ask(reply), ask(reply, first)

    assert (default.content["version_id"], default.content["text"]) == (second, later)
    assert (named.content["version_id"], named.content["text"]) == (first, earlier)


def test_a_long_workflow_arrives_in_pages_that_join_to_the_original_with_no_character_lost(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    long_prompt = "\u706f\u53f0\U0001f3ee caf\u00e9 " * 400_000
    original = original_text(long_prompt)
    baseline.commit(workflow=original.encode())
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        reply = conversing(studio, agent)

        pages = [ask(reply).content]
        while pages[-1]["next_offset"] is not None:
            pages.append(ask(reply, offset=pages[-1]["next_offset"]).content)
        middle = ask(reply, offset=1_234_567).content

    assert len(pages) >= 3
    assert all(len(page["text"]) <= PAGE_CEILING for page in pages)
    assert [page["offset"] for page in pages] == [sum(len(p["text"]) for p in pages[:n]) for n in range(len(pages))]
    assert all(page["next_offset"] == page["offset"] + len(page["text"]) for page in pages[:-1])
    assert {page["total_characters"] for page in pages} == {len(original)}
    assert "".join(page["text"] for page in pages) == original
    assert middle["offset"] == 1_234_567 and middle["text"] == original[1_234_567 : 1_234_567 + len(middle["text"])]


def test_a_workflow_summary_lists_every_widget_value_in_source_order_and_says_how_long_the_original_is(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    prompt = "x" * 5_000
    original = original_text(prompt)
    version = baseline.commit(workflow=original.encode())
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        reply = conversing(studio, agent)

        read = reply.call("read_proposal_version", {"version_id": version})

    assert read.refused is False
    summary: Any = read.content["workflow"]
    assert summary["original_characters"] == len(original)
    nodes = {node["id"]: node for node in summary["nodes"]}
    assert nodes["6"]["widget_values"] == [prompt]
    assert nodes["4"]["widget_values"] == [LOAD_FILE, "image"]
    assert nodes["3"]["widget_values"] == [156680625, "randomize", 20, 7.5, "euler", True]
    assert nodes["8"]["widget_values"] == [SAVE_PREFIX]


def test_the_summary_keeps_titles_links_slots_and_the_versions_checks_and_bindings_as_recorded(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    config = complete_run_config()
    version = baseline.commit(config, original_text().encode())
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        reply = conversing(studio, agent)

        read = reply.call("read_proposal_version", {"version_id": version})

    summary: Any = read.content["workflow"]
    assert summary["image_slots"] == [SLOT]
    assert {node["id"]: node["title"] for node in summary["nodes"]}["6"] == "Positive prompt"
    assert summary["links"] == [{"from_node": "4", "to_node": "8", "type": "IMAGE"}]
    run_config: Any = read.content["run_config"]
    assert run_config["evaluation"] == config["evaluation"]
    assert run_config["bindings"] == [{"reference_id": REFERENCE, "purpose": "structure", "slot": SLOT}]


def test_a_project_without_a_version_reads_as_none(baseline: BaselineProject, engine: SubstituteEngine) -> None:
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        reply = conversing(studio, agent)

        read = ask(reply)

    assert read.refused is False and read.content == {"kind": "none"}


@pytest.mark.parametrize(
    "offset", [-1, 10**9, "0", 1.5, True], ids=["negative", "past the end", "text", "fraction", "boolean"]
)
def test_an_offset_that_is_not_a_position_in_the_text_is_refused_in_words(
    baseline: BaselineProject, engine: SubstituteEngine, offset: object
) -> None:
    baseline.commit(workflow=original_text().encode())
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        reply = conversing(studio, agent)

        read = reply.call("read_workflow_text", {"version_id": None, "offset": offset})

    assert read.refused is True and read.content["reason"] == "invalid_input"
    assert str(read.content["message"]).endswith(".") and not appears_in(PROMPT, read.content)


def test_only_a_version_of_this_projects_proposal_can_be_read_whatever_name_is_given(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    version = baseline.commit(workflow=original_text().encode())
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        reply = conversing(studio, agent)
        main_tip = plumb_revision(baseline.path, number=1, attempt_id="a" * 32, version=version)
        outside = [
            "f" * 40,
            main_tip,
            "refs/heads/main",
            "HEAD",
            f"{version}:run-config.json",
            f"{version}^{{tree}}",
            "../../etc/passwd",
            "",
        ]

        refused = [ask(reply, name) for name in outside]
        wrong_type = reply.call("read_workflow_text", {"version_id": 7, "offset": None})

    for name, result in zip(outside, refused, strict=True):
        assert result.refused is True, name
        assert result.content["reason"] in ("not_found", "invalid_input"), name
        assert "evaluation" not in json.dumps(result.content), name
        assert not appears_in(PROMPT, result.content), name
    assert wrong_type.refused is True and wrong_type.content["reason"] == "invalid_input"


def test_reading_text_launches_nothing_and_changes_no_ref(baseline: BaselineProject, engine: SubstituteEngine) -> None:
    baseline.commit(workflow=original_text().encode())
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        reply = conversing(studio, agent)
        before = refs_of(baseline.path)

        ask(reply)
        reply.call("read_proposal_version", {"version_id": None})

        after = refs_of(baseline.path)

    assert after == before
    assert engine.launch_count() == 0
    assert not (baseline.path / ".git" / "trellis-studio" / "attempts").exists()
