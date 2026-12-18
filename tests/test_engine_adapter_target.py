"""The engine adapter builds each attempt's import target and launches the real commands.

The interface these tests fix, all in `trellis_studio.engine_adapter`:

- `EngineCommands(import_command, evaluate_command)`: the command prefixes that run `comfy-opt import` and
  `clo evaluate`. `EngineAdapter(commands, comfyui_address)` passes the address to both as `COMFYUI_URL`.
- `LaunchRequest(run_id, target_dir, run_dir, workflow, seed, bindings, goal)`. `workflow` is the approved UI-format
  bytes, `seed` the approval's seed, `bindings` `SlotBinding(slot, reference_file, purpose)` and `goal`
  `Goal(axes, required_elements, optional_elements, forbidden_elements)`. `target_dir` does not exist yet, and
  `run_dir` is the engine's output root.
- `launch` writes the workflow beside the target as `workflow.json` and imports it with
  `<import command> import <workflow.json> <target_dir>`. It then overwrites `goal.yaml` and writes `bindings.yaml`
  (both as JSON, which is YAML), copies each bound reference under `input/`, sets
  `platform_config.output_root` in `clo/manifest.json` to `run_dir` and `platform_config.seed_replicas` to 1 (the
  engine runs four when it is unset), keeps the manifest's other platform settings, and starts
  `<evaluate command> evaluate -d <target_dir> -o json` with `COMFY_OPT_RUN_ID` set to the run id.
- A successful import reports `seed_inputs` on stdout, a list of `{"node_id", "key"}` locations in the converted graph:
  every conventional or catalog-detected seed input that is not linked. The goal pins exactly those locations, in the
  reported order, to the approval's seed (zero included). An empty list pins nothing. A report without a list of
  well-formed locations, including stdout that is not a JSON object, raises `EngineUnavailable` whose message names
  `seed_inputs`, and starts nothing.
- A `platform_config` of null in the imported manifest is treated as omitted settings.
- A failed import raises `EngineUnavailable` and starts nothing. The engine's structured stderr message is carried;
  other output is dropped, and nothing the commands print is logged.

The stand-in commands are the substitute engine (`tests/substitute_engine.py`), given the template below as its
import's template: three seed inputs (`3.seed`, `4.noise_seed` and `5.Rand_Seed`, since comfy-opt compares seed keys
without regard to case), a connection under a seed key, a boolean under one and a non-seed input whose value is the
word seed. The substitute reports those locations as the importer would, unless a test sets the report.
"""

import asyncio
import json
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

import pytest

from baseline_support import SubstituteEngine
from trellis_studio.engine_adapter import (
    EngineAdapter,
    EngineUnavailable,
    Goal,
    LaunchRequest,
    SlotBinding,
)

ADDRESS = "http://127.0.0.1:8188"
WORKFLOW = (
    b'{ "nodes":[ {"id": 1, "type": "LoadImage", "title": "style_ref"},\r\n'
    b'{"id": 12, "type": "LoadImageMask"}, {"id": 2, "type": "SaveImage"} ],\r\n"links" : [],  "version":0.4 }  \r\n'
)
STYLE = b"\x89PNG\r\n\x1a\nstyle"
MASK = b"\x89PNG\r\n\x1a\nmask"
REPORTED_SEEDS = [
    {"node_id": "3", "key": "seed"},
    {"node_id": "4", "key": "noise_seed"},
    {"node_id": "5", "key": "Rand_Seed"},
]
TEMPLATE: dict[str, object] = {
    "3": {"class_type": "KSampler", "inputs": {"seed": 5, "steps": 20, "denoise": 1.0}},
    "4": {"class_type": "KSamplerAdvanced", "inputs": {"noise_seed": 9, "add_noise": "enable"}},
    "5": {"class_type": "RandomNoise", "inputs": {"Rand_Seed": 3, "noise_seed": ["3", 0]}},
    "6": {"class_type": "Other", "inputs": {"seed": True, "label": "seed"}},
    "10": {"class_type": "LoadImage", "inputs": {"image": "x.png"}},
    "12": {"class_type": "LoadImageMask", "inputs": {"image": "y.png"}},
    "9": {"class_type": "SaveImage", "inputs": {"images": ["3", 0]}},
}
STDERR_MARKER = "RUNNER-TEXT-52d1: /home/secret/private.safetensors"


def request(tmp_path: Path) -> LaunchRequest:
    (tmp_path / "style.png").write_bytes(STYLE)
    (tmp_path / "mask.png").write_bytes(MASK)
    return LaunchRequest(
        run_id="a" * 32,
        target_dir=tmp_path / "attempt" / "target",
        run_dir=tmp_path / "attempt" / "run",
        workflow=WORKFLOW,
        seed=1234,
        bindings=(
            SlotBinding("style_ref", tmp_path / "style.png", "structure"),
            SlotBinding("LoadImageMask 12", tmp_path / "mask.png", "mask"),
        ),
        goal=Goal(
            axes=("aesthetic", "adherence"),
            required_elements=("hat",),
            optional_elements=("scarf",),
            forbidden_elements=("watermark",),
        ),
    )


def adapter(engine: SubstituteEngine) -> EngineAdapter:
    return EngineAdapter(engine.commands, ADDRESS)


@pytest.fixture(autouse=True)
def engine_template(engine: SubstituteEngine) -> None:
    engine.template(TEMPLATE)
    engine.reported_seed_inputs(REPORTED_SEEDS)


def test_launch_imports_the_approved_workflow_into_a_new_target_and_writes_the_goal_with_the_seed_pinned_everywhere(
    tmp_path: Path, engine: SubstituteEngine
) -> None:
    asked = request(tmp_path)

    run = asyncio.run(adapter(engine).launch(asked))

    target = asked.target_dir
    (imported,) = engine.imports()
    assert imported.argv == ["import", str(target.parent / "workflow.json"), str(target)]
    assert imported.comfyui_url == ADDRESS
    assert (target / "source.json").read_bytes() == WORKFLOW
    assert json.loads((target / "goal.yaml").read_text()) == {
        "task_type": "text_to_image",
        "axes": [
            {"name": "aesthetic", "description": "aesthetic", "weight": 1},
            {"name": "adherence", "description": "adherence", "weight": 1},
        ],
        "pinned_inputs": [
            {"node_id": "3", "key": "seed", "value": 1234},
            {"node_id": "4", "key": "noise_seed", "value": 1234},
            {"node_id": "5", "key": "Rand_Seed", "value": 1234},
        ],
        "input_slots": [{"name": "style_ref", "node_id": "1"}, {"name": "LoadImageMask 12", "node_id": "12"}],
        "required_elements": [{"name": "hat"}],
        "optional_elements": [{"name": "scarf"}],
        "forbidden_elements": [{"name": "watermark"}],
    }
    assert run.run_id == asked.run_id
    assert run.run_dir == asked.run_dir


def test_launch_writes_the_bindings_and_copies_each_reference_under_the_targets_input_directory(
    tmp_path: Path, engine: SubstituteEngine
) -> None:
    asked = request(tmp_path)

    asyncio.run(adapter(engine).launch(asked))

    target = asked.target_dir
    bindings = json.loads((target / "bindings.yaml").read_text())["bindings"]
    assert [(b["slot"], b["purpose"]) for b in bindings] == [("style_ref", "structure"), ("LoadImageMask 12", "mask")]
    images = [b["image"] for b in bindings]
    assert len(set(images)) == 2
    for image in images:
        assert image.startswith("input/") and ".." not in image.split("/")
    assert [(target / image).read_bytes() for image in images] == [STYLE, MASK]
    assert all(set(b) == {"slot", "image", "purpose"} for b in bindings)


def test_launch_points_the_output_root_at_the_run_directory_and_requests_one_replica_when_the_import_sets_neither(
    tmp_path: Path, engine: SubstituteEngine
) -> None:
    """The engine runs four replicas when the count is unset, so the one render approved must be asked for."""
    asked = request(tmp_path)

    asyncio.run(adapter(engine).launch(asked))

    manifest = json.loads((asked.target_dir / "clo" / "manifest.json").read_text())
    assert manifest["platform_config"] == {"output_root": str(asked.run_dir), "seed_replicas": 1}
    assert manifest["platform"] == "comfy-opt"


def test_launch_pins_the_reported_catalog_identified_seed_input_that_has_no_conventional_key(
    tmp_path: Path, engine: SubstituteEngine
) -> None:
    engine.template({"5": {"class_type": "RandomNoise", "inputs": {"noise_value": 7}}, "9": TEMPLATE["9"]})
    engine.reported_seed_inputs([{"node_id": "5", "key": "noise_value"}])
    asked = request(tmp_path)

    asyncio.run(adapter(engine).launch(asked))

    target = asked.target_dir
    assert json.loads((target / "goal.yaml").read_text())["pinned_inputs"] == [
        {"node_id": "5", "key": "noise_value", "value": 1234}
    ]
    assert json.loads((target / "clo" / "manifest.json").read_text())["platform_config"]["seed_replicas"] == 1


def test_launch_pins_exactly_the_reported_locations_and_does_not_guess_at_a_seed_like_key_the_importer_left_out(
    tmp_path: Path, engine: SubstituteEngine
) -> None:
    engine.template(
        {
            "3": {"class_type": "KSampler", "inputs": {"seed": 5, "steps": 20}},
            "5": {"class_type": "RandomNoise", "inputs": {"noise_value": 7}},
            "7": {"class_type": "CustomSampler", "inputs": {"latent_seed": 8}},
            "9": TEMPLATE["9"],
        }
    )
    engine.reported_seed_inputs([{"node_id": "3", "key": "seed"}, {"node_id": "5", "key": "noise_value"}])
    asked = request(tmp_path)

    asyncio.run(adapter(engine).launch(asked))

    assert json.loads((asked.target_dir / "goal.yaml").read_text())["pinned_inputs"] == [
        {"node_id": "3", "key": "seed", "value": 1234},
        {"node_id": "5", "key": "noise_value", "value": 1234},
    ]


def test_launch_pins_only_what_is_reported_even_when_the_template_has_other_conventional_seed_keys(
    tmp_path: Path, engine: SubstituteEngine
) -> None:
    engine.reported_seed_inputs([{"node_id": "4", "key": "noise_seed"}])
    asked = request(tmp_path)

    asyncio.run(adapter(engine).launch(asked))

    assert json.loads((asked.target_dir / "goal.yaml").read_text())["pinned_inputs"] == [
        {"node_id": "4", "key": "noise_seed", "value": 1234}
    ]


def test_launch_pins_the_approved_seed_zero_at_each_reported_location(tmp_path: Path, engine: SubstituteEngine) -> None:
    asked = replace(request(tmp_path), seed=0)

    asyncio.run(adapter(engine).launch(asked))

    assert json.loads((asked.target_dir / "goal.yaml").read_text())["pinned_inputs"] == [
        {"node_id": "3", "key": "seed", "value": 0},
        {"node_id": "4", "key": "noise_seed", "value": 0},
        {"node_id": "5", "key": "Rand_Seed", "value": 0},
    ]


def test_an_explicit_empty_seed_report_pins_nothing_and_still_launches_one_replica(
    tmp_path: Path, engine: SubstituteEngine
) -> None:
    engine.reported_seed_inputs([])
    asked = request(tmp_path)

    asyncio.run(adapter(engine).launch(asked))

    assert json.loads((asked.target_dir / "goal.yaml").read_text())["pinned_inputs"] == []
    manifest = json.loads((asked.target_dir / "clo" / "manifest.json").read_text())
    assert manifest["platform_config"]["seed_replicas"] == 1
    assert engine.await_launches(1)[0].run_id == asked.run_id


def report_cases() -> list[Callable[[SubstituteEngine], None]]:
    return [
        lambda engine: engine.omit_seed_inputs(),
        lambda engine: engine.reported_seed_inputs(None),
        lambda engine: engine.reported_seed_inputs({"node_id": "3", "key": "seed"}),
        lambda engine: engine.reported_seed_inputs(["3.seed"]),
        lambda engine: engine.reported_seed_inputs([{"node_id": "3"}]),
        lambda engine: engine.reported_seed_inputs([{"key": "seed"}]),
        lambda engine: engine.reported_seed_inputs([{"node_id": 3, "key": "seed"}]),
        lambda engine: engine.reported_seed_inputs([{"node_id": "3", "key": None}]),
        lambda engine: engine.print_import_stdout(""),
        lambda engine: engine.print_import_stdout("imported 9 nodes"),
        lambda engine: engine.print_import_stdout("[]"),
    ]


@pytest.mark.parametrize("shape_report", report_cases(), ids=range(len(report_cases())))
def test_a_missing_or_malformed_seed_report_stops_before_evaluation_and_names_the_import_problem(
    tmp_path: Path, engine: SubstituteEngine, shape_report: Callable[[SubstituteEngine], None]
) -> None:
    shape_report(engine)
    asked = request(tmp_path)

    with pytest.raises(EngineUnavailable) as raised:
        asyncio.run(adapter(engine).launch(asked))

    assert "seed_inputs" in str(raised.value)
    assert engine.launch_count() == 0
    assert len(engine.imports()) == 1


def test_launch_treats_a_null_imported_platform_config_as_omitted_settings(
    tmp_path: Path, engine: SubstituteEngine
) -> None:
    engine.imported_platform_config(None)
    asked = request(tmp_path)

    asyncio.run(adapter(engine).launch(asked))

    manifest = json.loads((asked.target_dir / "clo" / "manifest.json").read_text())
    assert manifest["platform_config"] == {"output_root": str(asked.run_dir), "seed_replicas": 1}
    assert engine.await_launches(1)[0].run_id == asked.run_id


def test_launch_replaces_an_imported_replica_count_and_output_root_but_keeps_other_imported_platform_settings(
    tmp_path: Path, engine: SubstituteEngine
) -> None:
    engine.imported_platform_config({"output_root": "/imported/root", "seed_replicas": 4, "run_timeout_s": 90})
    asked = request(tmp_path)

    asyncio.run(adapter(engine).launch(asked))

    manifest = json.loads((asked.target_dir / "clo" / "manifest.json").read_text())
    assert manifest["platform_config"] == {
        "output_root": str(asked.run_dir),
        "seed_replicas": 1,
        "run_timeout_s": 90,
    }


def test_launch_starts_evaluate_on_the_target_with_the_run_id_and_the_address_after_the_import(
    tmp_path: Path, engine: SubstituteEngine
) -> None:
    asked = request(tmp_path)

    asyncio.run(adapter(engine).launch(asked))

    (started,) = engine.await_launches(1)
    assert started.argv == ["evaluate", "-d", str(asked.target_dir), "-o", "json"]
    assert started.run_id == asked.run_id
    assert started.comfyui_url == ADDRESS
    assert started.has_import_record is True


def test_a_failed_import_shows_the_engines_structured_message_without_this_attempts_paths_and_starts_nothing(
    tmp_path: Path, engine: SubstituteEngine
) -> None:
    asked = request(tmp_path)
    engine.fail_import(
        json.dumps(
            {
                "code": "bad_workflow",
                "message": f"Cannot read {asked.target_dir}: no nodes in /private/var/x/y",
                "details": {},
            }
        )
    )

    with pytest.raises(EngineUnavailable) as raised:
        asyncio.run(adapter(engine).launch(asked))

    assert str(raised.value) == "The render engine could not be started: Cannot read <path>: no nodes in <path>"
    assert engine.launch_count() == 0


def test_a_failed_import_without_a_structured_error_keeps_the_fixed_message(
    tmp_path: Path, engine: SubstituteEngine
) -> None:
    engine.fail_import(STDERR_MARKER)

    with pytest.raises(EngineUnavailable) as raised:
        asyncio.run(adapter(engine).launch(request(tmp_path)))

    assert STDERR_MARKER not in str(raised.value)
    assert engine.launch_count() == 0
