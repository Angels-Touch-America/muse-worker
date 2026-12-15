# Gildwings video engine (TASK-MUSE-022). ComfyUI + RunPod handler; models come from the network volume.
FROM runpod/worker-comfyui:5.10.0-base

RUN uv pip install "cloudinary>=1.36,<2" runpod requests

COPY extra_model_paths.yaml /comfyui/extra_model_paths.yaml
COPY handler.py postprocess.py /
COPY workflows /workflows

# The base image's /start.sh starts ComfyUI, then runs python -u /handler.py.
CMD ["/start.sh"]
