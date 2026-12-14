"""Structural validator for UI-format ComfyUI workflows (nodes, links array, widget arrays).

Errors carry a level: 'importer' = would be rejected or mis-converted by comfy-opt's UI import
(read from its workflow_format.py: id/type, link entries, connected inputs, widget-value arity,
known node types); 'editor' = the ComfyUI editor would likely load it wrongly or lose wiring
(link table and node slot lists disagree, missing pos/outputs)."""
import json

# Core-node catalog standing in for /object_info. conn = connection inputs in slot order,
# widgets = widget names in order (a name ending '*' has a control_after_generate companion value).
CATALOG = {
 "CheckpointLoaderSimple": dict(conn=[], widgets=["ckpt_name"], out=[("MODEL","MODEL"),("CLIP","CLIP"),("VAE","VAE")]),
 "CLIPTextEncode": dict(conn=[("clip","CLIP")], widgets=["text"], out=[("CONDITIONING","CONDITIONING")]),
 "EmptyLatentImage": dict(conn=[], widgets=["width","height","batch_size"], out=[("LATENT","LATENT")]),
 "KSampler": dict(conn=[("model","MODEL"),("positive","CONDITIONING"),("negative","CONDITIONING"),("latent_image","LATENT")],
                  widgets=["seed*","steps","cfg","sampler_name","scheduler","denoise"], out=[("LATENT","LATENT")]),
 "VAEDecode": dict(conn=[("samples","LATENT"),("vae","VAE")], widgets=[], out=[("IMAGE","IMAGE")]),
 "VAEEncode": dict(conn=[("pixels","IMAGE"),("vae","VAE")], widgets=[], out=[("LATENT","LATENT")]),
 "SaveImage": dict(conn=[("images","IMAGE")], widgets=["filename_prefix"], out=[]),
 "PreviewImage": dict(conn=[("images","IMAGE")], widgets=[], out=[]),
 "LoadImage": dict(conn=[], widgets=["image","upload"], out=[("IMAGE","IMAGE"),("MASK","MASK")]),
 "LoraLoader": dict(conn=[("model","MODEL"),("clip","CLIP")], widgets=["lora_name","strength_model","strength_clip"], out=[("MODEL","MODEL"),("CLIP","CLIP")]),
 "LatentUpscaleBy": dict(conn=[("samples","LATENT")], widgets=["upscale_method","scale_by"], out=[("LATENT","LATENT")]),
}
def catalog_text():
    lines = []
    for t, s in CATALOG.items():
        lines.append(f"- {t}: connection inputs {[n+':'+ty for n,ty in s['conn']]}; widgets (in order) {[w.rstrip('*')+(' (control_after_generate)' if w.endswith('*') else '') for w in s['widgets']]}; outputs {[n+':'+ty for n,ty in s['out']]}")
    return "\n".join(lines)

def validate(doc):
    errs = []   # (level, message)
    def E(level, msg): errs.append((level, msg))
    if not isinstance(doc, dict): return [("importer", "document is not an object")]
    nodes, links = doc.get("nodes"), doc.get("links")
    if not isinstance(nodes, list): return [("importer", "nodes missing or not a list")]
    if not isinstance(links, list): E("importer", "links missing or not a list"); links = []
    by_id = {}
    for n in nodes:
        if not isinstance(n, dict) or "id" not in n or "type" not in n: E("importer", f"node without id/type: {str(n)[:60]}"); continue
        if n["id"] in by_id: E("importer", f"duplicate node id {n['id']}")
        by_id[n["id"]] = n
    link_tbl = {}
    for i, l in enumerate(links):
        if not (isinstance(l, list) and len(l) == 6): E("importer", f"links[{i}] is not a 6-element array: {str(l)[:60]}"); continue
        link_tbl[l[0]] = l
    # per node
    for nid, n in by_id.items():
        spec = CATALOG.get(n["type"])
        if spec is None: E("importer", f"node {nid}: type {n['type']!r} not in the supplied catalog"); continue
        vals = n.get("widgets_values") or []
        if not isinstance(vals, list): E("importer", f"node {nid}: widgets_values not a list"); vals = []
        expected = sum(2 if w.endswith("*") else 1 for w in spec["widgets"])
        if len(vals) != expected: E("importer", f"node {nid} {n['type']}: {len(vals)} widget values, expected {expected}")
        for key in ("pos", "inputs", "outputs"):
            if key not in n: E("editor", f"node {nid}: missing {key}")
        if "pos" in n and not (isinstance(n["pos"], list) and len(n["pos"]) == 2): E("editor", f"node {nid}: pos malformed")
        outs = n.get("outputs") or []
        if len(outs) != len(spec["out"]): E("editor", f"node {nid}: {len(outs)} outputs, expected {len(spec['out'])}")
        ins = {i.get("name"): i for i in (n.get("inputs") or []) if isinstance(i, dict)}
        for name, ty in spec["conn"]:
            i = ins.get(name)
            if i is None or i.get("link") is None: E("importer", f"node {nid} {n['type']}: required input {name!r} not connected")
            elif i["link"] not in link_tbl: E("importer", f"node {nid}: input {name!r} points at missing link {i['link']}")
    # per link
    for lid, (_, o, os_, t, ts, ty) in link_tbl.items():
        on, tn = by_id.get(o), by_id.get(t)
        if on is None or tn is None: E("importer", f"link {lid}: endpoint node missing ({o}->{t})"); continue
        osp, tsp = CATALOG.get(on["type"]), CATALOG.get(tn["type"])
        if not osp or not tsp: continue
        if not (isinstance(os_, int) and 0 <= os_ < len(osp["out"])): E("importer", f"link {lid}: origin slot {os_} invalid on {on['type']}"); continue
        if osp["out"][os_][1] != ty: E("editor", f"link {lid}: declared type {ty} vs origin output {osp['out'][os_][1]}")
        tins = [i for i in (tn.get("inputs") or []) if isinstance(i, dict) and i.get("link") is not None]
        holder = next((i for i in (tn.get("inputs") or []) if isinstance(i, dict) and i.get("link") == lid), None)
        if holder is None: E("importer", f"link {lid}: target node {t} has no input holding it"); continue
        want = dict(tsp["conn"]).get(holder.get("name"))
        if want is None: E("importer", f"link {lid}: target input {holder.get('name')!r} is not a connection input of {tn['type']}")
        elif want != osp["out"][os_][1]: E("importer", f"link {lid}: type mismatch {osp['out'][os_][1]} -> {holder.get('name')}:{want}")
        if not any(lid in (o2.get("links") or []) for o2 in [(on.get("outputs") or [{}] * (os_ + 1))[os_]] if isinstance(o2, dict)):
            E("editor", f"link {lid}: origin node {o} output {os_} does not list it in links")
        # target slot index should point at the holder
        tl = tn.get("inputs") or []
        if not (isinstance(ts, int) and ts < len(tl) and isinstance(tl[ts], dict) and tl[ts].get("link") == lid): E("editor", f"link {lid}: target slot {ts} does not hold it")
    # reverse: output.links entries must exist
    for nid, n in by_id.items():
        for o in n.get("outputs") or []:
            for lid in (o.get("links") or []) if isinstance(o, dict) else []:
                if lid not in link_tbl: E("editor", f"node {nid}: output lists unknown link {lid}")
    if nodes and isinstance(doc.get("last_node_id"), int) and doc["last_node_id"] < max(by_id): E("editor", "last_node_id below max node id")
    if link_tbl and isinstance(doc.get("last_link_id"), int) and doc["last_link_id"] < max(link_tbl): E("editor", "last_link_id below max link id")
    # cycle check
    adj = {}
    for _, o, _, t, _, _ in link_tbl.values(): adj.setdefault(o, []).append(t)
    state = {}
    def cyc(x):
        state[x] = 1
        for y in adj.get(x, []):
            if state.get(y) == 1 or (y not in state and cyc(y)): return True
        state[x] = 2; return False
    if any(x not in state and cyc(x) for x in list(adj)): E("importer", "graph has a cycle")
    return errs
