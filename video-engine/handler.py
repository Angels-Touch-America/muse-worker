"""Gildwings video engine: RunPod serverless handler (TASK-MUSE-022).

Runs inside runpod/worker-comfyui's base image, which starts ComfyUI on 127.0.0.1:8188 and then this file.
Models live on the RunPod network volume (/runpod-volume/models, see extra_model_paths.yaml).

Input (job["input"]):
  task          "flf2v" (default) | "workflow"
  prompt        what happens in the clip (flf2v)
  negative      optional negative prompt (flf2v)
  first_image   URL of the first frame (flf2v)
  last_image    URL of the last frame; defaults to first_image, which makes a loop (flf2v)
  width, height multiples of 16, default 640x640; length frames (4n+1), default 81; seed optional
  workflow      a ComfyUI API-format workflow (task "workflow"); images: [{"name", "url"}] to upload first
  post          optional {"square": 540, "fps": 24, "format": "mp4"|"webm"}
  folder        Cloudinary folder, default "gildwings/video-engine"

Output: {"url", "loop_difference", "width", "height", "frames", "fps", "seconds"}
Credentials come only from the endpoint's environment (CLOUDINARY_CLOUD_NAME, CLOUDINARY_API_KEY,
CLOUDINARY_API_SECRET). Nothing secret is logged or returned.
"""
import copy
import json
import os
import random
import tempfile
import time
import uuid

import requests
import runpod

import postprocess

COMFY = "http://127.0.0.1:8188"
HERE = os.path.dirname(os.path.abspath(__file__))
WORKFLOWS = os.path.join(HERE, "workflows")
OUTPUT_DIR = "/comfyui/output"
MAX_WAIT_S = int(os.environ.get("MAX_WAIT_S", "1500"))

# Node ids in workflows/wan22_flf2v_4step.json (built by tools/convert_template.py from ComfyUI's own template).
WAN = {"positive": "6", "negative": "7", "start": "68", "end": "62", "flf": "67",
       "sampler_a": "57", "fps": "60", "save": "61"}
DEFAULT_NEGATIVE = ("blurry, low quality, distorted face, extra fingers, deformed hands, flicker, jitter, "
                    "text, watermark, subtitles, camera shake, zoom, cut")


def wait_for_comfy(timeout=180):
    end = time.time() + timeout
    while time.time() < end:
        try:
            if requests.get(f"{COMFY}/system_stats", timeout=5).ok:
                return
        except requests.RequestException:
            pass
        time.sleep(1)
    raise RuntimeError("ComfyUI did not start")


def upload_from_url(url, name):
    r = requests.get(url, timeout=60)
    r.raise_for_status()
    files = {"image": (name, r.content, "application/octet-stream")}
    up = requests.post(f"{COMFY}/upload/image", files=files, data={"overwrite": "true"}, timeout=60)
    up.raise_for_status()
    return up.json()["name"]


def build_flf2v(inp):
    with open(os.path.join(WORKFLOWS, "wan22_flf2v_4step.json"), encoding="utf-8") as f:
        wf = json.load(f)
    first = inp.get("first_image")
    if not first or not inp.get("prompt"):
        raise ValueError("flf2v needs prompt and first_image")
    tag = uuid.uuid4().hex[:8]
    wf[WAN["start"]]["inputs"]["image"] = upload_from_url(first, f"first_{tag}.png")
    wf[WAN["end"]]["inputs"]["image"] = upload_from_url(inp.get("last_image") or first, f"last_{tag}.png")
    wf[WAN["positive"]]["inputs"]["text"] = inp["prompt"]
    wf[WAN["negative"]]["inputs"]["text"] = inp.get("negative") or DEFAULT_NEGATIVE
    flf = wf[WAN["flf"]]["inputs"]
    flf["width"], flf["height"] = int(inp.get("width", 640)), int(inp.get("height", 640))
    flf["length"] = int(inp.get("length", 81))
    if flf["width"] % 16 or flf["height"] % 16 or (flf["length"] - 1) % 4:
        raise ValueError("width and height must be multiples of 16, and length must be 4n+1")
    wf[WAN["sampler_a"]]["inputs"]["noise_seed"] = int(inp.get("seed", random.randrange(2**48)))
    wf[WAN["save"]]["inputs"]["filename_prefix"] = f"gw/{tag}"
    return wf


def run_workflow(wf):
    r = requests.post(f"{COMFY}/prompt", json={"prompt": wf, "client_id": "gildwings"}, timeout=30)
    if not r.ok:
        raise RuntimeError(f"ComfyUI rejected the workflow: {r.text[:1500]}")
    pid = r.json()["prompt_id"]
    end = time.time() + MAX_WAIT_S
    while time.time() < end:
        h = requests.get(f"{COMFY}/history/{pid}", timeout=30).json().get(pid)
        if h:
            st = h.get("status", {})
            if st.get("status_str") == "error":
                msgs = [m for m in st.get("messages", []) if m and m[0] == "execution_error"]
                raise RuntimeError(f"ComfyUI error: {json.dumps(msgs)[:1500]}")
            if st.get("completed"):
                return h["outputs"]
        time.sleep(2)
    raise TimeoutError("render took longer than MAX_WAIT_S")


def output_files(outputs):
    """Every file a save node wrote, wherever ComfyUI lists it (images, videos, gifs, animated...)."""
    found = []
    for node_out in outputs.values():
        for items in node_out.values():
            if not isinstance(items, list):
                continue
            for it in items:
                if isinstance(it, dict) and it.get("filename") and it.get("type", "output") == "output":
                    found.append(os.path.join(OUTPUT_DIR, it.get("subfolder", ""), it["filename"]))
    return [f for f in found if os.path.exists(f)]


def upload(path, folder):
    import cloudinary
    import cloudinary.uploader
    cloudinary.config(cloud_name=os.environ.get("CLOUDINARY_CLOUD_NAME"),
                      api_key=os.environ.get("CLOUDINARY_API_KEY"),
                      api_secret=os.environ.get("CLOUDINARY_API_SECRET"), secure=True)
    is_video = path.lower().endswith((".mp4", ".webm", ".mov"))
    res = cloudinary.uploader.upload_large(path, resource_type="video" if is_video else "image", folder=folder)
    return res["secure_url"]


def handler(job):
    t0 = time.time()
    inp = job.get("input") or {}
    try:
        wait_for_comfy()
        task = inp.get("task", "flf2v")
        if task == "flf2v":
            wf = build_flf2v(inp)
        elif task == "workflow":
            wf = copy.deepcopy(inp["workflow"])
            for im in inp.get("images", []):
                upload_from_url(im["url"], im["name"])
        else:
            raise ValueError(f"unknown task {task!r}")
        files = output_files(run_workflow(wf))
        if not files:
            raise RuntimeError("the workflow finished but saved no file")
        src = files[0]
        result = {}
        if src.lower().endswith((".mp4", ".webm", ".mov")):
            result["loop_difference"] = round(postprocess.loop_difference(src), 2)
            post = inp.get("post")
            if post:
                fmt = post.get("format", "mp4")
                dst = os.path.join(tempfile.mkdtemp(), f"final.{fmt}")
                src = postprocess.finish(src, dst, square=post.get("square"), fps=post.get("fps"), fmt=fmt)
            result.update(postprocess.probe(src))
        result["url"] = upload(src, inp.get("folder", "gildwings/video-engine"))
        result["seconds"] = round(time.time() - t0, 1)
        return result
    except Exception as e:  # RunPod marks the job FAILED when "error" is returned
        return {"error": f"{type(e).__name__}: {e}"[:2000], "seconds": round(time.time() - t0, 1)}


if __name__ == "__main__":
    runpod.serverless.start({"handler": handler})
