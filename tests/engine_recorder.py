"""A recording stand-in for `comfy-opt import` and `clo evaluate`, used only by the launch tests.

It runs as `<script> import SOURCE TARGET` or `<script> evaluate -d TARGET -o json`. It records what it was given in
the directory named by RECORDER_DIR (`import.json`, `evaluate.json`) and renders and scores nothing. `import` creates
TARGET as comfy-opt does, with the API-format `template.json` below, a scaffold `goal.yaml`, `clo/manifest.json` with
no platform config, `source.json` and an empty `input/`, and exits 1 when TARGET exists. With RECORDER_FAIL_IMPORT set
it prints that text to stderr and exits 1 before creating anything.
"""

import json
import os
import shutil
import sys
from pathlib import Path

TEMPLATE = {
    "3": {"class_type": "KSampler", "inputs": {"seed": 5, "steps": 20, "denoise": 1.0}},
    "4": {"class_type": "KSamplerAdvanced", "inputs": {"noise_seed": 9, "add_noise": "enable"}},
    "5": {"class_type": "RandomNoise", "inputs": {"Rand_Seed": 3, "noise_seed": ["3", 0]}},
    "6": {"class_type": "Other", "inputs": {"seed": True, "label": "seed"}},
    "10": {"class_type": "LoadImage", "inputs": {"image": "x.png"}},
    "12": {"class_type": "LoadImageMask", "inputs": {"image": "y.png"}},
    "9": {"class_type": "SaveImage", "inputs": {"images": ["3", 0]}},
}


def record(name: str, **extra: object) -> None:
    body = {"argv": sys.argv[1:], "cwd": os.getcwd(), **extra}
    Path(os.environ["RECORDER_DIR"], f"{name}.json").write_text(json.dumps(body))


def main() -> None:
    if sys.argv[1] == "import":
        source, target = Path(sys.argv[2]), Path(sys.argv[3])
        record("import", comfyui_url=os.environ.get("COMFYUI_URL"))
        if os.environ.get("RECORDER_FAIL_IMPORT"):
            sys.exit(os.environ["RECORDER_FAIL_IMPORT"])
        if target.exists():
            sys.exit("target exists")
        (target / "clo").mkdir(parents=True)
        (target / "input").mkdir()
        shutil.copyfile(source, target / "source.json")
        (target / "template.json").write_text(json.dumps(TEMPLATE))
        (target / "goal.yaml").write_text("task_type: text_to_image\naxes: []\n")
        (target / "clo" / "manifest.json").write_text(json.dumps({"id": target.name, "platform": "comfy-opt"}))
        print(json.dumps({"target": str(target), "commit": "0" * 40, "nodes": len(TEMPLATE), "findings": []}))
    else:
        record(
            "evaluate",
            run_id=os.environ.get("COMFY_OPT_RUN_ID"),
            comfyui_url=os.environ.get("COMFYUI_URL"),
            has_import_record=Path(os.environ["RECORDER_DIR"], "import.json").exists(),
        )


if __name__ == "__main__":
    main()
