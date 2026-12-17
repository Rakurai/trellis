"""The agent reads what ComfyUI has installed as names only, through real routes with ComfyUI a fake at the HTTP
boundary and the Studio Agent runtime a fake. No real ComfyUI and no real agent call. The operation's wire contract is
in `comfyui_support`.
"""

import json
import logging
from typing import Any

import httpx
import pytest

from baseline_support import BaselineProject, SubstituteEngine, open_studio
from comfyui_support import (
    ADDRESS,
    PLANT_ARGV,
    PLANT_CATEGORY,
    PLANT_DESCRIPTION,
    PLANT_DIRECTORY,
    PLANT_DISPLAY,
    PLANT_ERROR,
    PLANT_MODULE,
    VERSION,
    FakeComfyUI,
    comfyui_inspector,
    node_entry,
    realistic,
    unreachable,
)
from fake_agent import FakeAgent
from fork_support import parent_send
from thread_support import THREAD
from trellis_studio.agent.prompt import render

BOTH: dict[str, object] = {"kind": None}
PLANTED = (
    PLANT_DESCRIPTION,
    PLANT_DISPLAY,
    PLANT_CATEGORY,
    PLANT_MODULE,
    PLANT_ERROR,
    PLANT_ARGV,
)
"""Each value planted in a field of what ComfyUI answers that is neither a name nor a version."""


def read(baseline: BaselineProject, engine: SubstituteEngine, fake: FakeComfyUI, arguments: object = BOTH) -> Any:
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent, resources=comfyui_inspector(fake)) as studio:
        assert parent_send(studio, "What is installed?").status_code == 202
        return agent.reply(1).call("list_installed_resources", arguments)


def refusal(content: dict[str, object]) -> tuple[object, object]:
    assert content["kind"] == "refused"
    return content["reason"], content["message"]


def test_the_agent_sees_each_node_type_and_model_by_its_name_as_comfyui_reports_it_with_its_subdirectory(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    result = read(baseline, engine, realistic())

    assert result.refused is False
    assert result.content == {
        "kind": "installed_resources",
        "comfyui_version": VERSION,
        "node_types": {"state": "listed", "names": ["KSampler", "LoadImage", "SaveImage"]},
        "models": {
            "state": "listed",
            "models": [
                {"folder": "checkpoints", "name": "flux-dev.safetensors"},
                {"folder": "checkpoints", "name": f"sd15/{PLANT_DIRECTORY}/realistic-v5.safetensors"},
                {"folder": "loras", "name": "style2.safetensors"},
                {"folder": "loras", "name": "styles/L\u00e9a portrait v2.safetensors"},
            ],
        },
    }
    shown = json.dumps(result.content)
    assert [marker for marker in PLANTED if marker in shown] == []


def test_the_reads_are_get_requests_for_the_catalogue_the_model_folders_and_the_version_only(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    fake = realistic()

    read(baseline, engine, fake)

    assert {request.method for request in fake.requests} == {"GET"}
    assert set(fake.paths) <= {
        "/object_info",
        "/models",
        "/models/checkpoints",
        "/models/loras",
        "/models/vae",
        "/system_stats",
    }
    assert {"/object_info", "/models/checkpoints", "/models/loras", "/system_stats"} <= set(fake.paths)


def test_two_files_that_differ_only_in_directory_are_two_names(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    files = ["a/x.safetensors", "b/x.safetensors", "x.safetensors", "y.safetensors"]
    fake = FakeComfyUI(folders={"checkpoints": files})

    result = read(baseline, engine, fake, {"kind": "models"})

    assert result.content["models"] == {
        "state": "listed",
        "models": [{"folder": "checkpoints", "name": name} for name in sorted(files)],
    }


def test_names_with_spaces_unicode_punctuation_and_length_are_listed_exactly_as_comfyui_reports_them(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    node_names = ["KSampler", "Efficient Loader (v2) \u2014 caf\u00e9", "\u7f8e\u3057\u3044 Loader", "x" * 150]
    model_names = ["My Model v2.safetensors", "dir/sub dir/\u7ffc \u00e9t\u00e9 [final].safetensors", "m" * 150]
    fake = FakeComfyUI(
        node_types={name: node_entry(name) for name in node_names},
        folders={"checkpoints": model_names, "odd folder": ["one.safetensors"]},
    )

    result = read(baseline, engine, fake)

    assert result.content["node_types"] == {"state": "listed", "names": sorted(node_names)}
    assert result.content["models"] == {
        "state": "listed",
        "models": sorted(
            [{"folder": "checkpoints", "name": name} for name in model_names]
            + [{"folder": "odd folder", "name": "one.safetensors"}],
            key=lambda model: (model["folder"], model["name"]),
        ),
    }


@pytest.mark.parametrize("entry", [7, None, {"name": "x"}], ids=["a number", "null", "an object"])
def test_a_model_folder_listing_with_an_entry_that_is_not_a_file_name_makes_models_unavailable_in_words(
    baseline: BaselineProject, engine: SubstituteEngine, entry: object
) -> None:
    fake = FakeComfyUI(
        node_types={"KSampler": node_entry("KSampler")}, folders={"checkpoints": ["good.safetensors", entry]}
    )

    result = read(baseline, engine, fake)

    models: Any = result.content["models"]
    assert set(models) == {"state", "message"} and models["state"] == "unavailable"
    assert isinstance(models["message"], str) and models["message"].endswith(".")
    assert result.content["node_types"] == {"state": "listed", "names": ["KSampler"]}


@pytest.mark.parametrize(
    "system",
    [
        pytest.param({"argv": [PLANT_ARGV]}, id="a ComfyUI that reports no version"),
        pytest.param({"comfyui_version": 3, "argv": [PLANT_ARGV]}, id="a version of the wrong type"),
    ],
)
def test_no_version_is_reported_where_comfyui_reports_no_text_for_one_and_lists_carry_none(
    baseline: BaselineProject, engine: SubstituteEngine, system: dict[str, object]
) -> None:
    fake = realistic()
    fake.system = system

    result = read(baseline, engine, fake)

    assert result.content["comfyui_version"] is None
    assert result.content["node_types"]["state"] == "listed" and result.content["models"]["state"] == "listed"
    assert [marker for marker in PLANTED if marker in json.dumps(result.content)] == []
    assert all(set(model) == {"folder", "name"} for model in result.content["models"]["models"])


@pytest.mark.parametrize(
    "reported", ["0.3.40", "v0.4 custom build / \u65e5\u672c\u8a9e", "1" * 40], ids=["numbered", "described", "long"]
)
def test_the_version_comfyui_reports_is_read_exactly_as_it_reported_it(
    baseline: BaselineProject, engine: SubstituteEngine, reported: str
) -> None:
    fake = realistic()
    fake.system = {"comfyui_version": reported, "argv": [PLANT_ARGV]}

    result = read(baseline, engine, fake)

    assert result.content["comfyui_version"] == reported
    assert PLANT_ARGV not in json.dumps(result.content)


def test_a_system_stats_that_cannot_be_read_leaves_the_version_unreported_and_the_lists_intact(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    fake = realistic()
    fake.answers["/system_stats"] = httpx.Response(500, text=PLANT_ERROR)

    result = read(baseline, engine, fake)

    assert result.content["comfyui_version"] is None
    assert result.content["node_types"]["state"] == "listed" and result.content["models"]["state"] == "listed"
    assert PLANT_ERROR not in json.dumps(result.content)


def test_a_comfyui_with_no_models_is_a_listed_empty_section_not_an_unavailable_one(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    fake = FakeComfyUI(node_types={"KSampler": node_entry("KSampler")}, folders={"checkpoints": [], "loras": []})

    result = read(baseline, engine, fake)

    assert result.content["models"] == {"state": "listed", "models": []}


@pytest.mark.parametrize(
    "answer",
    [
        pytest.param(unreachable, id="a connection that fails"),
        pytest.param(httpx.Response(503, text=PLANT_ERROR), id="an error status with text"),
        pytest.param(httpx.Response(200, content=("{" + PLANT_ERROR).encode()), id="a body that is not json"),
        pytest.param(httpx.Response(200, json=[PLANT_ERROR]), id="a catalogue that is a list"),
    ],
)
def test_when_comfyui_cannot_say_both_sections_are_unavailable_in_words_never_an_empty_list_and_the_project_carries_on(
    baseline: BaselineProject, engine: SubstituteEngine, caplog: pytest.LogCaptureFixture, answer: Any
) -> None:
    caplog.set_level(logging.DEBUG)
    fake = realistic()
    fake.answers["/object_info"] = answer
    fake.answers["/models"] = answer
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent, resources=comfyui_inspector(fake)) as studio:
        assert parent_send(studio, "What is installed?").status_code == 202
        reply = agent.reply(1)

        result = reply.call("list_installed_resources", BOTH)
        carried_on = reply.call("list_references")
        thread = studio.get(THREAD)

    assert result.refused is False
    for section in ("node_types", "models"):
        unavailable: Any = result.content[section]
        assert set(unavailable) == {"state", "message"} and unavailable["state"] == "unavailable"
        message = unavailable["message"]
        assert isinstance(message, str) and message.endswith(".") and " " in message
    shown = json.dumps(result.content)
    assert PLANT_ERROR not in shown and "comfy.test" not in shown and ADDRESS not in shown
    assert PLANT_ERROR not in caplog.text and "comfy.test" not in caplog.text
    assert carried_on.refused is False and thread.status_code == 200


def test_one_section_can_be_unavailable_while_the_other_is_listed_and_a_folder_that_fails_makes_models_unavailable(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    models_down = realistic()
    models_down.answers["/models"] = httpx.Response(500)
    folder_down = realistic()
    folder_down.answers["/models/loras"] = httpx.Response(500, text=PLANT_ERROR)
    nodes_down = realistic()
    nodes_down.answers["/object_info"] = unreachable

    first = read(baseline, engine, models_down)
    second = read(baseline, engine, folder_down)
    third = read(baseline, engine, nodes_down)

    assert first.content["node_types"]["state"] == "listed" and first.content["models"]["state"] == "unavailable"
    assert second.content["node_types"]["state"] == "listed"
    assert set(second.content["models"]) == {"state", "message"} and second.content["models"]["state"] == "unavailable"
    assert third.content["node_types"]["state"] == "unavailable" and third.content["models"]["state"] == "listed"
    assert "style2.safetensors" not in json.dumps(second.content)


def test_a_kind_reads_only_that_section_and_asks_comfyui_for_nothing_else(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    fake = realistic()

    models = read(baseline, engine, fake, {"kind": "models"})
    asked_for_models = set(fake.paths)
    fake.requests.clear()
    nodes = read(baseline, engine, fake, {"kind": "node_types"})

    assert set(models.content) == {"kind", "comfyui_version", "models"}
    assert "/object_info" not in asked_for_models
    assert set(nodes.content) == {"kind", "comfyui_version", "node_types"}
    assert not any(path.startswith("/models") for path in fake.paths)


@pytest.mark.parametrize(
    "arguments", [{"kind": "PLANT-kind"}, {"kind": 7}, {}, {"kind": None, "PLANT-extra": 1}, None]
)
def test_arguments_that_do_not_validate_are_refused_in_words_that_echo_nothing_the_agent_sent(
    baseline: BaselineProject, engine: SubstituteEngine, arguments: object
) -> None:
    fake = realistic()

    result = read(baseline, engine, fake, arguments)

    assert result.refused is True
    reason, message = refusal(result.content)
    assert reason == "invalid_input"
    assert isinstance(message, str) and message.endswith(".")
    assert "PLANT" not in json.dumps(result.content)
    assert fake.requests == []


@pytest.mark.parametrize("healthy", [True, False], ids=["healthy", "failing"])
def test_only_names_and_the_version_reach_the_agent_from_what_comfyui_answers(
    baseline: BaselineProject, engine: SubstituteEngine, caplog: pytest.LogCaptureFixture, healthy: bool
) -> None:
    caplog.set_level(logging.DEBUG)
    fake = FakeComfyUI(
        node_types={
            name: node_entry(
                name,
                display_name=PLANT_DISPLAY,
                description=PLANT_DESCRIPTION,
                category=PLANT_CATEGORY,
                python_module=PLANT_MODULE,
            )
            for name in ("KSampler", "LoadImage")
        },
        folders={
            "checkpoints": [f"{PLANT_DIRECTORY}/real.safetensors", "other.safetensors"],
            "loras": ["style.safetensors"],
        },
        system={"comfyui_version": VERSION, "argv": [PLANT_ARGV]},
    )
    if not healthy:
        for path in ("/object_info", "/models"):
            fake.answers[path] = httpx.Response(500, text=PLANT_ERROR)
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent, resources=comfyui_inspector(fake)) as studio:
        assert parent_send(studio, "What is installed?").status_code == 202
        result = agent.reply(1).call("list_installed_resources", BOTH)

    assert result.refused is False
    shown = json.dumps(result.content)
    assert [marker for marker in PLANTED if marker in shown] == []
    assert "PLANT-error" not in caplog.text and "PLANT-argv" not in caplog.text
    assert (f"{PLANT_DIRECTORY}/real.safetensors" in shown) is healthy


def test_the_operation_logs_its_name_and_counts_and_nothing_comfyui_or_the_agent_said(
    baseline: BaselineProject, engine: SubstituteEngine, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)

    read(baseline, engine, realistic())

    assert any("list_installed_resources" in record.getMessage() for record in caplog.records)
    for text in (*PLANTED, "KSampler", "flux-dev", ADDRESS):
        assert text not in caplog.text, text


def test_the_prompt_says_an_unavailable_answer_is_not_an_empty_one_and_that_names_are_as_comfyui_reports_them() -> None:
    instructions = render()

    assert "list_installed_resources" in instructions
    assert "subdirector" in instructions
    assert "unavailable" in instructions
