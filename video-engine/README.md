# Gildwings video engine (TASK-MUSE-022)

Gildwings' own video model on ATA's RunPod: **Wan 2.2 14B first-last-frame** (Apache 2.0) with the 4-step speed LoRAs,
run by ComfyUI inside a RunPod serverless worker. Give it a first frame and a last frame (or one image for a clip that
loops) and a prompt; it returns a Cloudinary link, the loop score and the clip's size and frame count.

This is a **separate endpoint**. It does not touch `muse-render` (endpoint `7zs5tni5rgwbnp`) or `worker.py`.

## What's in here

| File | What |
|---|---|
| `handler.py` | RunPod handler: uploads the frames to ComfyUI, runs the workflow, post-processes, uploads to Cloudinary |
| `postprocess.py` | ffmpeg: loop check (first vs last frame), square crop, frame rate, mp4/webm encode |
| `workflows/wan22_flf2v_4step.json` | the ComfyUI graph, API format, made by `tools/convert_template.py` from ComfyUI's own "Wan 2.2 14B First-Last Frame to Video" template (Comfy-Org/workflow_templates `6f24181`, its 4-step LoRA group) |
| `models.txt`, `download_models.sh` | the model files (about 34 GB) and the one-time download onto the network volume |
| `Dockerfile` | `runpod/worker-comfyui:5.10.0-base` + this handler |
| `tests/` | CPU tests (`python -m unittest tests.test_engine`) — post-processing with real ffmpeg, the graph wiring |

**Not yet tested on a GPU.** The graph was converted by hand-checked tables from ComfyUI's source; the first real render
is the test. Speed reference from the same ComfyUI template: about 71–108 s for 81 frames at 640×640 on an RTX 4090 with
the 4-step LoRAs, about 513–536 s without them. At RunPod's L40S serverless price ($1.89/hour) that is roughly
**4–6 cents per 5-second clip** if the L40S runs at about the same speed; we measure it on the first run.

## Setup (DM, about 30 minutes, once)

Nothing here needs a key typed into chat. Keys go into RunPod's own settings screens.

1. **Network volume.** RunPod → Storage → New Network Volume: name `gildwings-models`, **50 GB**, in a data center that
   lists L40S for serverless. (About $3.50/month at $0.07/GB.)
2. **Download the models once.** Deploy a cheap Pod (any GPU, or CPU) with that volume attached, open its terminal and run:
   ```
   git clone https://github.com/Angels-Touch-America/muse-worker && cd muse-worker && git checkout gildwings-video-engine
   bash video-engine/download_models.sh /workspace
   ```
   When it prints the total size (about 34 GB), stop and delete the Pod. The files stay on the volume.
3. **Image.** GitHub → muse-worker → Actions → "Video engine" → Run workflow with *Push* ticked. It pushes
   `dmacx2x/ata-video-engine:v1` using the Docker Hub secrets the repo already has.
4. **Endpoint.** RunPod → Serverless → New Endpoint → custom image `dmacx2x/ata-video-engine:v1`:
   - name `gildwings-video`, GPU **L40S (48 GB)**, max workers **1**, active workers **0**, idle timeout **30 s**,
     execution timeout **1800 s**, attach network volume `gildwings-models`, container disk 20 GB;
   - environment variables `CLOUDINARY_CLOUD_NAME`, `CLOUDINARY_API_KEY`, `CLOUDINARY_API_SECRET` — the same values the
     muse-render endpoint already uses (copy them in RunPod; don't paste them anywhere else).
5. Tell Claude the **endpoint id** (not a secret). Claude adds it to ATA Connect's allowed endpoints list (a registry
   change you approve), then runs the 3 Angel test clips.

## A test job

```json
{"input": {
  "task": "flf2v",
  "prompt": "Same woman, head-and-shoulders portrait, camera locked off. She breathes slowly, blinks once, a soft content smile. Subtle natural motion.",
  "first_image": "https://…/angel-anchor-wide.png",
  "width": 720, "height": 720, "length": 81,
  "post": {"square": 540, "fps": 24, "format": "mp4"},
  "folder": "gildwings/angel-ai/test"
}}
```

`loop_difference` in the answer is 0–255; under about 6 means the last frame matches the first closely enough to loop
without a visible jump (we will tune this on real clips).

## Later (not built yet)

- LTX-2.x first-last-frame as a second engine (ATA qualifies for its free licence: under $10M revenue, confirmed by DM
  2026-12-11), to compare speed and face consistency.
- FLUX.2 [klein] 4B (Apache 2.0) to widen Angel's portrait (outpaint) before the re-shoot.
- Clips longer than 5 s: more frames per pass, or two passes joined on a shared middle frame.
- The Gildwings side: send first/last frames from `lib/muse/providers/runpod.js`, the `wan-runpod` row's endpoint id,
  and the Avatar clip template in Studio.
