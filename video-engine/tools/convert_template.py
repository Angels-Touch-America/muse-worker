"""Turn a ComfyUI UI-format workflow template into API format (the format ComfyUI's /prompt endpoint takes).

Only the nodes reachable backwards from one output node are kept, so a template that holds two alternative
graphs (Wan's "fp8" and "fp8 + 4-step LoRA" groups) yields just the one we want.

Widget names come from ComfyUI's own node definitions (nodes.py, comfy_extras/), read from source on 2026-12-11.
Run:  python convert_template.py SOURCE.json OUTPUT_NODE_ID OUT.json
"""
import json
import sys

# widgets_values order per node type; None marks a UI-only value (e.g. "control_after_generate", "upload").
WIDGETS = {
    "UNETLoader": ["unet_name", "weight_dtype"],
    "LoraLoaderModelOnly": ["lora_name", "strength_model"],
    "ModelSamplingSD3": ["shift"],
    "CLIPLoader": ["clip_name", "type", "device"],
    "CLIPTextEncode": ["text"],
    "VAELoader": ["vae_name"],
    "LoadImage": ["image", None],
    "WanFirstLastFrameToVideo": ["width", "height", "length", "batch_size"],
    "KSamplerAdvanced": ["add_noise", "noise_seed", None, "steps", "cfg", "sampler_name", "scheduler",
                         "start_at_step", "end_at_step", "return_with_leftover_noise"],
    "VAEDecode": [],
    "CreateVideo": ["fps"],
    "SaveVideo": ["filename_prefix", "format", "codec"],
}


def convert(ui, output_id):
    nodes = {n["id"]: n for n in ui["nodes"]}
    links = {l[0]: l for l in ui["links"]}  # [link_id, from_node, from_slot, to_node, to_slot, type]
    keep, stack = set(), [output_id]
    while stack:
        nid = stack.pop()
        if nid in keep:
            continue
        keep.add(nid)
        for inp in nodes[nid].get("inputs", []):
            if inp.get("link") is not None:
                stack.append(links[inp["link"]][1])
    api = {}
    for nid in sorted(keep):
        n = nodes[nid]
        t = n["type"]
        if t not in WIDGETS:
            raise SystemExit(f"node {nid}: no widget table for {t}; add it from ComfyUI's source first")
        inputs = {}
        names = WIDGETS[t]
        vals = n.get("widgets_values") or []
        if len(vals) != len(names):
            raise SystemExit(f"node {nid} {t}: {len(vals)} widget values, table has {len(names)}")
        for name, v in zip(names, vals):
            if name is not None:
                inputs[name] = v
        for inp in n.get("inputs", []):
            if inp.get("link") is not None:
                l = links[inp["link"]]
                inputs[inp["name"]] = [str(l[1]), l[2]]
        api[str(nid)] = {"class_type": t, "inputs": inputs, "_meta": {"title": n.get("title") or t}}
    return api


if __name__ == "__main__":
    src, out_id, dst = sys.argv[1], int(sys.argv[2]), sys.argv[3]
    api = convert(json.load(open(src, encoding="utf-8")), out_id)
    json.dump(api, open(dst, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    print(f"{len(api)} nodes -> {dst}")
