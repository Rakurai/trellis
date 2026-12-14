"""Ask the agent to modify a supplied UI workflow (4 tasks) and to draft one from a goal (4 tasks).
One SDK query per task, no tools, run concurrently. Validate each reply structurally and semantically."""
import asyncio, json, re, sys, os
from pathlib import Path
from claude_agent_sdk import query, ClaudeAgentOptions, AssistantMessage, TextBlock, ResultMessage
import ui_validate as V
HERE = Path(__file__).resolve().parent
OUT = Path("/Users/QTE2333/repos/trellis/plans/baseline-proposal/spike-results/session-recovery/workflows")
SUPPLIED = json.loads((OUT / "supplied_t2i_ui.json").read_text())
CFG = HERE / "cfg-workflows"; CFG.mkdir(exist_ok=True)

SYSTEM = ("You are the Studio Agent for a ComfyUI workflow tool. You write ComfyUI workflows in the UI (editor save) format: "
          "a JSON object with last_node_id, last_link_id, nodes, links, groups, config, extra, version. Reply with the complete "
          "workflow JSON in one ```json block and nothing else. Use only the node types in this installed-node list:\n" + V.catalog_text())
def types(doc): return [n["type"] for n in doc["nodes"]]
def node(doc, t): return [n for n in doc["nodes"] if n["type"] == t]
def edge(doc, a, b):  # exists a link from a node of type a to a node of type b
    ty = {n["id"]: n["type"] for n in doc["nodes"]}
    return any(ty.get(l[1]) == a and ty.get(l[3]) == b for l in doc["links"])

TASKS = {
 "modify-1-widgets": dict(kind="modify", prompt="Change the positive prompt to 'a red fox in snow, golden hour', set steps to 30, the sampler to dpmpp_2m, and the image size to 768x512. Change nothing else.",
    check=lambda d: (lambda ks, ln, ps: ks and ks[0]["widgets_values"][2:6][:1] == [30] and "dpmpp_2m" in ks[0]["widgets_values"] and ln and ln[0]["widgets_values"][:2] == [768, 512] and any("red fox" in str(n["widgets_values"]) for n in ps))(node(d,"KSampler"), node(d,"EmptyLatentImage"), node(d,"CLIPTextEncode")) and len(d["nodes"]) == 7),
 "modify-2-add-lora": dict(kind="modify", prompt="Insert a LoraLoader (lora_name 'style_a.safetensors', both strengths 0.8) between the checkpoint loader and everything that consumes its MODEL and CLIP outputs, so the sampler and both text encoders use the LoRA's outputs.",
    check=lambda d: len(node(d,"LoraLoader")) == 1 and edge(d,"CheckpointLoaderSimple","LoraLoader") and edge(d,"LoraLoader","KSampler") and edge(d,"LoraLoader","CLIPTextEncode") and not edge(d,"CheckpointLoaderSimple","KSampler") and not edge(d,"CheckpointLoaderSimple","CLIPTextEncode")),
 "modify-3-second-pass": dict(kind="modify", prompt="Add a second refinement pass: upscale the sampler's latent by 1.5 (LatentUpscaleBy, nearest-exact), run a second KSampler on it with denoise 0.5 and the same model and conditioning, and decode that second sampler's output instead of the first.",
    check=lambda d: len(node(d,"KSampler")) == 2 and len(node(d,"LatentUpscaleBy")) == 1 and edge(d,"KSampler","LatentUpscaleBy") and edge(d,"LatentUpscaleBy","KSampler") and edge(d,"KSampler","VAEDecode") and any(0.5 in n["widgets_values"] for n in node(d,"KSampler"))),
 "modify-4-preview-branch": dict(kind="modify", prompt="Also send the decoded image to a PreviewImage node (keep the SaveImage), and set the sampler seed to 42 with its control mode 'fixed'.",
    check=lambda d: len(node(d,"PreviewImage")) == 1 and edge(d,"VAEDecode","PreviewImage") and edge(d,"VAEDecode","SaveImage") and node(d,"KSampler")[0]["widgets_values"][:2] == [42, "fixed"]),
 "draft-1-txt2img": dict(kind="draft", prompt="Draft a workflow that generates a studio portrait photo of an elderly fisherman at 1024x1024 with checkpoint 'sdxl_base.safetensors', a positive and a negative prompt, and saves the image.",
    check=lambda d: all(len(node(d,t)) >= 1 for t in ("CheckpointLoaderSimple","KSampler","VAEDecode","SaveImage")) and len(node(d,"CLIPTextEncode")) == 2 and node(d,"EmptyLatentImage")[0]["widgets_values"][:2] == [1024, 1024]),
 "draft-2-img2img": dict(kind="draft", prompt="Draft an image-to-image workflow: load a reference image 'ref_palette.png', encode it to latent, resample it at denoise 0.6 with a prompt for 'watercolor harbor at dusk', decode and save.",
    check=lambda d: len(node(d,"LoadImage")) == 1 and edge(d,"LoadImage","VAEEncode") and edge(d,"VAEEncode","KSampler") and 0.6 in node(d,"KSampler")[0]["widgets_values"] and not node(d,"EmptyLatentImage")),
 "draft-3-lora": dict(kind="draft", prompt="Draft a text-to-image workflow with a LoraLoader ('detail_boost.safetensors', strength 0.7 for both) applied to both the sampler's model and the text encoders' clip, 832x1216, 25 steps, euler sampler, saved as 'trellis_draft'.",
    check=lambda d: edge(d,"LoraLoader","KSampler") and edge(d,"LoraLoader","CLIPTextEncode") and edge(d,"CheckpointLoaderSimple","LoraLoader") and node(d,"EmptyLatentImage")[0]["widgets_values"][:2] == [832, 1216] and 25 in node(d,"KSampler")[0]["widgets_values"]),
 "draft-4-hires": dict(kind="draft", prompt="Draft a hires-fix workflow: generate a 512x768 latent with a first KSampler (20 steps), upscale the latent by 2 with LatentUpscaleBy, refine with a second KSampler at denoise 0.45, decode and save.",
    check=lambda d: len(node(d,"KSampler")) == 2 and edge(d,"KSampler","LatentUpscaleBy") and edge(d,"LatentUpscaleBy","KSampler") and edge(d,"KSampler","VAEDecode")),
}
def extract(text):
    m = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, re.S)
    return json.loads(m.group(1) if m else text)

async def run(name, t):
    body = t["prompt"]
    if t["kind"] == "modify": body += "\n\nSupplied workflow:\n```json\n" + json.dumps(SUPPLIED) + "\n```"
    text, meta = "", {}
    opts = ClaudeAgentOptions(cwd=str(HERE / "proj"), tools=[], setting_sources=[], env={"CLAUDE_CONFIG_DIR": str(CFG)}, system_prompt=SYSTEM, max_turns=1)
    async for m in query(prompt=body, options=opts):
        if isinstance(m, AssistantMessage): text += "".join(b.text for b in m.content if isinstance(b, TextBlock))
        if isinstance(m, ResultMessage): meta = dict(cost=m.total_cost_usd, is_error=m.is_error)
    res = dict(task=name, kind=t["kind"], **meta, chars=len(text))
    (OUT / f"{name}.reply.txt").write_text(text)
    try:
        doc = extract(text); res["json"] = True
    except Exception as e:
        res.update(json=False, parse_error=str(e)[:100], importer_ok=False, editor_ok=False, task_ok=False); return res
    (OUT / f"{name}.json").write_text(json.dumps(doc, indent=1))
    errs = V.validate(doc)
    res["importer_errors"] = [m for l, m in errs if l == "importer"]; res["editor_errors"] = [m for l, m in errs if l == "editor"]
    res["importer_ok"] = not res["importer_errors"]; res["editor_ok"] = not errs
    try: res["task_ok"] = bool(t["check"](doc)) and not errs
    except Exception as e: res["task_ok"] = False; res["check_error"] = repr(e)[:100]
    return res

async def main():
    names = sys.argv[1:] or list(TASKS)
    results = await asyncio.gather(*(run(n, TASKS[n]) for n in names))
    (OUT / "results.json").write_text(json.dumps(results, indent=1))
    for r in results: print(json.dumps({k: v for k, v in r.items()}))
asyncio.run(main())
